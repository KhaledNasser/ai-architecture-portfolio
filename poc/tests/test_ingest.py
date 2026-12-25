from app.config import settings
from app.ingest import chunk, load_docs, valid_char_ratio


def test_ocr_gate_routes_garbage_to_review():
    docs = {m["doc_id"]: (m, b) for m, b in load_docs(settings.data_dir / "docs")}
    assert valid_char_ratio(docs["CT-1003"][1]) < settings.ocr_valid_threshold
    assert valid_char_ratio(docs["CT-1001"][1]) > 0.95


def test_contract_chunked_by_clause():
    docs = {m["doc_id"]: (m, b) for m, b in load_docs(settings.data_dir / "docs")}
    parts = chunk(*docs["CT-1001"])
    assert len(parts) == 6 and parts[2]["section"].startswith("المادة 3")


def test_brochure_chunked_by_page():
    docs = {m["doc_id"]: (m, b) for m, b in load_docs(settings.data_dir / "docs")}
    assert [p["page"] for p in chunk(*docs["BRO-01"])] == [1, 2, 3]
