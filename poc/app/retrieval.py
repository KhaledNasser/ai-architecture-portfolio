"""Shared Embedding Service (pinned model) + Qdrant (alias, payload filters) + re-ranker."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from qdrant_client import QdrantClient, models

from .config import settings

log = logging.getLogger("retrieval")


class SearchUnavailable(Exception):
    pass


class Embedder:
    """Pinned embedding model. Its name is stored on every chunk (embed_model)."""

    def __init__(self, name: str = settings.embed_model):
        from fastembed import TextEmbedding
        self.name = name
        self.model = TextEmbedding(name)
        self.e5 = "e5" in name.lower()  # E5 models expect query:/passage: prefixes

    def embed_docs(self, texts: list[str]) -> list[list[float]]:
        texts = [f"passage: {t}" if self.e5 else t for t in texts]
        return [v.tolist() for v in self.model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self.model.embed([f"query: {text}" if self.e5 else text]))).tolist()

    @property
    def dim(self) -> int:
        return len(self.embed_query("x"))


class Reranker:
    """Cross-encoder; if it can't load, degrade to vector order (P4) and say so in the trace."""

    def __init__(self, name: str = settings.rerank_model):
        self.name = name
        try:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            self.model = TextCrossEncoder(name)
        except Exception as e:  # pragma: no cover
            log.warning("reranker unavailable, using vector order: %s", e)
            self.model = None

    def rerank(self, query: str, hits: list[dict]) -> list[dict]:
        if not self.model or not hits:
            return hits
        scores = list(self.model.rerank(query, [h["text"] for h in hits]))
        for h, s in zip(hits, scores):
            h["rerank_score"] = float(s)
        return sorted(hits, key=lambda h: h["rerank_score"], reverse=True)


def client() -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    return QdrantClient(path=str(settings.data_dir / "qdrant"))


@dataclass
class Retriever:
    qdrant: QdrantClient
    embedder: Embedder
    reranker: Reranker
    simulate_down: bool = False

    def healthy(self) -> bool:
        if self.simulate_down:
            return False
        try:
            self.qdrant.get_aliases()
            return True
        except Exception:
            return False

    def search(self, query: str, flt: models.Filter, k: int = settings.top_k) -> list[dict]:
        if self.simulate_down:
            raise SearchUnavailable("simulated Qdrant outage")
        try:
            vec = self.embedder.embed_query(query)
            pts = self.qdrant.query_points(settings.collection_alias, query=vec, query_filter=flt,
                                           limit=k, with_payload=True).points
        except Exception as e:
            raise SearchUnavailable(str(e)) from e
        return [{**p.payload, "vector_score": p.score} for p in pts]
