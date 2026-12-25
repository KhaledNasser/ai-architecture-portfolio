# ADR-0001: LLM hosting and the LLM Gateway

**Status:** Accepted · **Date:** 2026-12-19 · **Principles:** P1, P4, P5

## Context
The assistant needs a strong Arabic/English model for answers and a cheap model for intent, query rewriting and summaries. All processing must stay in-Kingdom (PDPL), the bot must keep answering if a provider fails, and we expect to change models as better ones appear.

## Options
| Option | Pros | Cons |
|---|---|---|
| A. Call one cloud API directly | Fastest to build | Single point of failure; provider lock-in; residency depends on that provider |
| B. Self-host everything on our GPUs | Full control | High fixed GPU cost and ops effort for a PoC |
| C. **In-Kingdom API primary + self-hosted failover, behind an internal gateway** | Low fixed cost, failover, swap providers via adapters | One more service to run; adds a few ms per call |

## Decision
Option C. GPT-OSS 120B on GroqCloud's in-Kingdom region (Dammam) is primary. Qwen (large) on vLLM in a second in-country data center is the failover. A small Qwen base on vLLM with LoRA adapters serves intent, rewrite and summary. Every call goes through the **LLM Gateway** (provider adapters, health checks every 15 s, circuit breaker, task routing, token and concurrency caps).

## Consequences
- Business logic never names a provider, so a swap is a new adapter (P5).
- Residency must be confirmed contractually for GroqCloud KSA, and a DPA signed.
- vLLM keeps at least one warm replica, because loading weights takes minutes.
- The gateway is the natural model interface for Round 2 agents.
