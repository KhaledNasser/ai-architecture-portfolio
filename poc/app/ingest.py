"""Ingestion Service (A1-A9) as a CLI.

  python -m app.ingest            # upsert changed documents into the live collection
  python -m app.ingest --reindex  # re-embed everything into a NEW collection, then switch alias

Documents are Markdown/text with a front-matter header (see data/docs). In production A2/A3/A4
are a PDF parser, small Arabic OCR and an in-region vision model; the PoC ingests their text
output and demonstrates the quality gate that routes bad OCR to human review (A5).
"""
from __future__ import annotations

import argparse
import json
import re
import time
import uuid
from pathlib import Path

from qdrant_client import models

from .config import settings
from .guard import mask_pii

_VALID = re.compile(r"[\u0600-\u06FFA-Za-z0-9\s.,:;!?()%/\-–'\"«»،؛؟]")


def parse_front_matter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError("missing front matter")
    meta = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    return meta, m.group(2)


def valid_char_ratio(text: str) -> float:
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return 0.0
    return sum(bool(_VALID.match(c)) for c in chars) / len(chars)


def chunk(meta: dict, body: str) -> list[dict]:
    """A7: clause-aware for contracts, per page/section for brochures and policies."""
    if meta["doc_type"] == "contract":
        parts = re.split(r"\n(?=(?:المادة|Clause|##)\s)", body)
    elif "<!-- page" in body:
        parts = re.split(r"\n(?=<!-- page \d+ -->)", body)
    else:
        parts = re.split(r"\n(?=##\s)", body)
    out = []
    for i, p in enumerate(x.strip() for x in parts):
        if not p:
            continue
        page = re.search(r"<!-- page (\d+) -->", p)
        text = re.sub(r"<!-- page \d+ -->", "", p).strip()
        heading = text.splitlines()[0].lstrip("# ").strip()
        out.append({"section": heading[:80], "page": int(page.group(1)) if page else i + 1,
                    # contextual header: the chunk carries its document title
                    "text": f"[{meta['title']}] {text}"})
    return out


def load_docs(folder: Path) -> list[tuple[dict, str]]:
    return [parse_front_matter(p.read_text(encoding="utf-8"))
            for p in sorted(folder.glob("*.md"))]


def _point_id(doc_id: str, version: str, idx: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{doc_id}|{version}|{idx}"))


def ingest(qdrant, embedder, collection: str, docs: list[tuple[dict, str]]) -> dict:
    review, indexed = [], 0
    for meta, body in docs:
        ratio = 1.0
        if meta.get("source") == "scanned_ocr":                    # A3 output quality gate
            ratio = valid_char_ratio(body)
            if ratio < settings.ocr_valid_threshold:
                # Production: send to the in-region vision model (A4) first; then A5.
                review.append({"doc_id": meta["doc_id"], "valid_ratio": round(ratio, 3),
                               "route": "vision_model -> human_review", "ts": time.time()})
                continue
        body = mask_pii(body)                                       # hash-on-write
        chunks = chunk(meta, body)
        vectors = embedder.embed_docs([c["text"] for c in chunks])
        points = [models.PointStruct(
            id=_point_id(meta["doc_id"], meta["version"], i), vector=v,
            payload={"doc_id": meta["doc_id"], "version": meta["version"], "title": meta["title"],
                     "doc_type": meta["doc_type"], "visibility": meta["visibility"],
                     "customer_id": meta.get("customer_id") or None, "lang": meta.get("lang", "ar"),
                     "parse_method": meta.get("source", "native_text"), "ocr_valid_ratio": round(ratio, 3),
                     "embed_model": embedder.name, **c})
            for i, (c, v) in enumerate(zip(chunks, vectors))]
        qdrant.upsert(collection, points=points)
        # A9 index sync: remove chunks of older versions of this document
        qdrant.delete(collection, points_selector=models.FilterSelector(filter=models.Filter(
            must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=meta["doc_id"]))],
            must_not=[models.FieldCondition(key="version", match=models.MatchValue(value=meta["version"]))])))
        indexed += len(points)
    (settings.data_dir / "review_queue.json").write_text(json.dumps(review, indent=2), encoding="utf-8")
    return {"chunks_indexed": indexed, "sent_to_review": [r["doc_id"] for r in review]}


def _current_collection(qdrant) -> str | None:
    for a in qdrant.get_aliases().aliases:
        if a.alias_name == settings.collection_alias:
            return a.collection_name
    return None


def ensure_collection(qdrant, name: str, dim: int) -> None:
    if not qdrant.collection_exists(name):
        qdrant.create_collection(name, vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE))
        if settings.qdrant_url:  # payload indexes (server mode)
            for f in ("doc_id", "customer_id", "visibility", "version"):
                qdrant.create_payload_index(name, f, models.PayloadSchemaType.KEYWORD)


def switch_alias(qdrant, new: str, old: str | None) -> None:
    ops = []
    if old:
        ops.append(models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=settings.collection_alias)))
    ops.append(models.CreateAliasOperation(create_alias=models.CreateAlias(
        collection_name=new, alias_name=settings.collection_alias)))
    qdrant.update_collection_aliases(change_aliases_operations=ops)


def run(reindex: bool, qdrant=None, embedder=None) -> dict:
    from .retrieval import Embedder, client
    qdrant = qdrant or client()
    embedder = embedder or Embedder()
    docs = load_docs(settings.data_dir / "docs")
    current = _current_collection(qdrant)
    if current and not reindex:
        return ingest(qdrant, embedder, current, docs)
    n = int(current.rsplit("_v", 1)[1]) + 1 if current else 1
    new = f"docs_v{n}"
    ensure_collection(qdrant, new, embedder.dim)
    result = ingest(qdrant, embedder, new, docs)
    switch_alias(qdrant, new, current)                 # zero-downtime switch
    if current:
        qdrant.delete_collection(current)
    return {**result, "collection": new, "alias": settings.collection_alias}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reindex", action="store_true")
    print(json.dumps(run(ap.parse_args().reindex), ensure_ascii=False, indent=2))
