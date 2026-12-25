"""SQL Chatbot DB (SQLite in the PoC): turns by conversation_id, hybrid compaction (ADR-0005),
and the human hand-off queue (HITL)."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, owner_token TEXT, role TEXT, subject_id TEXT, created REAL,
  summary TEXT DEFAULT '', summarized_upto INTEGER DEFAULT 0, status TEXT DEFAULT 'bot',
  consecutive_no_answer INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT, ts REAL, speaker TEXT,
  text_masked TEXT, rewritten_query TEXT, intent TEXT, sources TEXT, model_used TEXT,
  latency_ms REAL);
CREATE TABLE IF NOT EXISTS handoffs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT, customer_id TEXT, created REAL,
  reason TEXT, queue TEXT, summary TEXT, status TEXT DEFAULT 'open', draft TEXT, approved_by TEXT);
"""


def _db_path():
    return settings.data_dir / "chat.db"


@contextmanager
def db():
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.executescript(SCHEMA)


def create_conversation(owner_token: str, role: str, subject_id: str) -> str:
    cid = uuid.uuid4().hex[:12]
    with db() as con:
        con.execute("INSERT INTO conversations (id, owner_token, role, subject_id, created) VALUES (?,?,?,?,?)",
                    (cid, owner_token, role, subject_id, time.time()))
    return cid


def get_conversation(cid: str) -> dict | None:
    with db() as con:
        r = con.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
    return dict(r) if r else None


def add_turn(cid: str, speaker: str, text: str, **kw) -> None:
    with db() as con:
        con.execute("""INSERT INTO turns (conversation_id, ts, speaker, text_masked, rewritten_query,
                       intent, sources, model_used, latency_ms) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (cid, time.time(), speaker, text, kw.get("rewritten_query"), kw.get("intent"),
                     json.dumps(kw.get("sources") or []), kw.get("model_used"), kw.get("latency_ms")))


def turns(cid: str) -> list[dict]:
    with db() as con:
        rows = con.execute("SELECT * FROM turns WHERE conversation_id=? ORDER BY id", (cid,)).fetchall()
    return [dict(r) for r in rows]


def context(cid: str) -> tuple[str, list[dict]]:
    """Returns (running summary, last N exchanges as chat messages)."""
    conv = get_conversation(cid) or {}
    rows = [t for t in turns(cid) if t["id"] > conv.get("summarized_upto", 0)]
    recent = rows[-settings.history_exchanges * 2:]
    msgs = [{"role": "user" if t["speaker"] == "user" else "assistant", "content": t["text_masked"]}
            for t in recent]
    return conv.get("summary", ""), msgs


def compaction_due(cid: str) -> list[dict]:
    """Older turns (beyond the window) whose size passes the token threshold (~4 chars/token)."""
    conv = get_conversation(cid) or {}
    rows = [t for t in turns(cid) if t["id"] > conv.get("summarized_upto", 0)]
    older = rows[:-settings.history_exchanges * 2] if len(rows) > settings.history_exchanges * 2 else []
    size = sum(len(t["text_masked"]) for t in older) / 4
    return older if size >= settings.summary_token_threshold else []


def save_summary(cid: str, summary: str, upto_id: int) -> None:
    with db() as con:
        con.execute("UPDATE conversations SET summary=?, summarized_upto=? WHERE id=?", (summary, upto_id, cid))


def bump_no_answer(cid: str, reset: bool = False) -> int:
    with db() as con:
        if reset:
            con.execute("UPDATE conversations SET consecutive_no_answer=0 WHERE id=?", (cid,))
            return 0
        con.execute("UPDATE conversations SET consecutive_no_answer=consecutive_no_answer+1 WHERE id=?", (cid,))
        return con.execute("SELECT consecutive_no_answer FROM conversations WHERE id=?", (cid,)).fetchone()[0]


def create_handoff(cid: str, customer_id: str, reason: str, queue: str) -> int:
    summary, recent = context(cid)
    transcript = "\n".join(f"{m['role']}: {m['content']}" for m in recent)
    with db() as con:
        con.execute("UPDATE conversations SET status='human' WHERE id=?", (cid,))
        cur = con.execute("""INSERT INTO handoffs (conversation_id, customer_id, created, reason, queue, summary)
                             VALUES (?,?,?,?,?,?)""",
                          (cid, customer_id, time.time(), reason, queue,
                           (summary + "\n" if summary else "") + transcript))
        return cur.lastrowid


def open_handoffs(customer_ids: tuple[str, ...]) -> list[dict]:
    q = ",".join("?" * len(customer_ids)) or "''"
    with db() as con:
        rows = con.execute(f"SELECT * FROM handoffs WHERE status='open' AND customer_id IN ({q}) ORDER BY id DESC",
                           customer_ids).fetchall()
    return [dict(r) for r in rows]


def get_handoff(hid: int) -> dict | None:
    with db() as con:
        r = con.execute("SELECT * FROM handoffs WHERE id=?", (hid,)).fetchone()
    return dict(r) if r else None


def approve_handoff(hid: int, text: str, agent_id: str) -> None:
    h = get_handoff(hid)
    with db() as con:
        con.execute("UPDATE handoffs SET status='answered', draft=?, approved_by=? WHERE id=?", (text, agent_id, hid))
        con.execute("UPDATE conversations SET status='bot' WHERE id=?", (h["conversation_id"],))
    add_turn(h["conversation_id"], "agent", text)
