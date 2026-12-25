"""LLM Gateway: provider adapters, task routing, circuit breaker, failover (ADR-0001).

Business code calls `gateway.complete(task, ...)` / `gateway.stream(task, ...)` and never
names a provider. Both providers speak the OpenAI-compatible chat API, so one adapter class
serves Groq and Ollama with different base URLs.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import AsyncIterator

import httpx

from .config import settings

log = logging.getLogger("gateway")


class ProviderDown(Exception):
    pass


def _is_outage(e: Exception) -> bool:
    """Client errors (400/401/404...) are bugs or config, not outages: don't trip the breaker."""
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        return code == 429 or code >= 500
    return True


@dataclass
class CircuitBreaker:
    threshold: int = 3          # consecutive failures before opening
    cooldown_s: float = 30.0    # time before a half-open retry
    failures: int = 0
    opened_at: float | None = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if time.monotonic() - self.opened_at >= self.cooldown_s:
            return True  # half-open: let one request probe
        return False

    def success(self) -> None:
        self.failures, self.opened_at = 0, None

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = time.monotonic()

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        return "half-open" if self.allow() else "open"


@dataclass
class Provider:
    name: str
    base_url: str
    api_key: str
    models: dict[str, str]                 # task -> model id
    extra: dict[str, dict] = field(default_factory=dict)  # task -> extra request params
    timeout_s: float = 30.0
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)
    simulate_down: bool = False

    def headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def body(self, task: str, messages: list[dict], max_tokens: int, stream: bool, json_mode: bool) -> dict:
        b = {"model": self.models[task], "messages": messages, "max_tokens": max_tokens,
             "temperature": 0.1, "stream": stream}
        if json_mode:
            b["response_format"] = {"type": "json_object"}
        b.update(self.extra.get(task, {}))
        return b


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    latency_ms: float
    failover: bool


class LLMGateway:
    def __init__(self, providers: list[Provider]):
        self.providers = providers
        self.client = httpx.AsyncClient()

    def _candidates(self, task: str) -> list[Provider]:
        return [p for p in self.providers if task in p.models]

    async def complete(self, task: str, messages: list[dict], max_tokens: int = 400,
                       json_mode: bool = False) -> LLMResult:
        errors = []
        for i, p in enumerate(self._candidates(task)):
            if p.simulate_down or not p.breaker.allow():
                errors.append(f"{p.name}: unavailable")
                continue
            t0 = time.perf_counter()
            try:
                r = await self.client.post(f"{p.base_url}/chat/completions", headers=p.headers(),
                                           json=p.body(task, messages, max_tokens, False, json_mode),
                                           timeout=p.timeout_s)
                if r.status_code == 400 and json_mode:  # model may not support JSON mode: retry plain
                    r = await self.client.post(f"{p.base_url}/chat/completions", headers=p.headers(),
                                               json=p.body(task, messages, max_tokens, False, False),
                                               timeout=p.timeout_s)
                r.raise_for_status()
                text = r.json()["choices"][0]["message"].get("content") or ""
                p.breaker.success()
                return LLMResult(text, p.name, p.models[task], (time.perf_counter() - t0) * 1000, i > 0)
            except Exception as e:
                if _is_outage(e):          # network, timeout, 5xx, 429 -> count towards the breaker
                    p.breaker.failure()
                errors.append(f"{p.name}: {type(e).__name__}")
                log.warning("provider %s failed for %s: %s", p.name, task, e)
        raise ProviderDown("; ".join(errors) or f"no provider for task {task}")

    async def stream(self, task: str, messages: list[dict], max_tokens: int = 600
                     ) -> AsyncIterator[tuple[str, dict]]:
        """Yields (delta_text, meta). meta is set on the first yield."""
        errors = []
        for i, p in enumerate(self._candidates(task)):
            if p.simulate_down or not p.breaker.allow():
                errors.append(f"{p.name}: unavailable")
                continue
            meta = {"provider": p.name, "model": p.models[task], "failover": i > 0}
            started = False
            try:
                async with self.client.stream("POST", f"{p.base_url}/chat/completions",
                                              headers=p.headers(),
                                              json=p.body(task, messages, max_tokens, True, False),
                                              timeout=p.timeout_s) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
                        if delta:
                            started = True
                            yield delta, meta
                p.breaker.success()
                return
            except Exception as e:
                if _is_outage(e):
                    p.breaker.failure()
                errors.append(f"{p.name}: {type(e).__name__}")
                log.warning("provider %s stream failed: %s", p.name, e)
                if started:  # never splice two models' answers together
                    raise ProviderDown(f"{p.name} failed mid-stream") from e
        raise ProviderDown("; ".join(errors) or f"no provider for task {task}")

    def health(self) -> dict:
        return {p.name: {"breaker": p.breaker.state, "simulated_down": p.simulate_down,
                         "tasks": p.models} for p in self.providers}

    def set_simulated_down(self, name: str, down: bool) -> None:
        for p in self.providers:
            if p.name == name:
                p.simulate_down = down or not (p.api_key or p.name != "groq")
                if not down:
                    p.breaker.success()


def build_gateway() -> LLMGateway:
    low = {"reasoning_effort": "low"}  # GPT-OSS reasoning models: keep time-to-first-token down
    groq = Provider(
        name="groq", base_url=settings.groq_base_url, api_key=settings.groq_api_key,
        models={"answer": settings.model_answer, "small": settings.model_small,
                "guard": settings.model_guard},
        extra={"answer": low, "small": low, "guard": low}, timeout_s=20)
    ollama = Provider(
        name="ollama", base_url=settings.ollama_base_url, api_key="",
        models={"answer": settings.ollama_model, "small": settings.ollama_model,
                "judge": settings.judge_model}, timeout_s=120)
    if not settings.groq_api_key:
        groq.simulate_down = True  # no key: run fully local
    return LLMGateway([groq, ollama])
