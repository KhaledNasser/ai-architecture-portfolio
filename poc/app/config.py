"""Typed settings loaded once from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    model_answer: str = os.getenv("MODEL_ANSWER", "openai/gpt-oss-120b")
    model_small: str = os.getenv("MODEL_SMALL", "openai/gpt-oss-20b")
    model_guard: str = os.getenv("MODEL_GUARD", "openai/gpt-oss-safeguard-20b")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    judge_model: str = os.getenv("JUDGE_MODEL", "qwen2.5:7b")
    embed_model: str = os.getenv("EMBED_MODEL", "intfloat/multilingual-e5-large")
    rerank_model: str = os.getenv("RERANK_MODEL", "jinaai/jina-reranker-v2-base-multilingual")
    top_k: int = int(os.getenv("TOP_K", "10"))
    top_n: int = int(os.getenv("TOP_N", "5"))
    history_exchanges: int = int(os.getenv("HISTORY_EXCHANGES", "8"))
    summary_token_threshold: int = int(os.getenv("SUMMARY_TOKEN_THRESHOLD", "3000"))
    ocr_valid_threshold: float = float(os.getenv("OCR_VALID_THRESHOLD", "0.85"))
    llm_guard_enabled: bool = _bool("LLM_GUARD_ENABLED", True)
    qdrant_url: str = os.getenv("QDRANT_URL", "")
    data_dir: Path = field(default_factory=lambda: ROOT / "data")
    collection_alias: str = "docs"


settings = Settings()
