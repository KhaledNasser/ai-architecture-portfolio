"""Query Service API (FastAPI). Run:  uvicorn app.api:app --port 8000"""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import memory
from .gateway import build_gateway
from .policy import USERS, User, allowed_customers, authenticate
from .rag import QueryService
from .tools import list_contracts

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
STATE: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .retrieval import Embedder, Reranker, Retriever, client
    memory.init()
    STATE["gateway"] = build_gateway()
    STATE["retriever"] = Retriever(client(), Embedder(), Reranker())
    STATE["svc"] = QueryService(STATE["gateway"], STATE["retriever"])
    yield
    await STATE["gateway"].client.aclose()


app = FastAPI(title="Arabic Document & Brochure Assistant (PoC)", version="0.1", lifespan=lifespan)


def current_user(authorization: str | None = Header(default=None)) -> User:
    try:
        return authenticate(authorization)
    except PermissionError:
        raise HTTPException(401, "unauthorized")


class NewMessage(BaseModel):
    text: str
    client_id: str | None = None  # agent-assist: which assigned client the agent is working on


class Approve(BaseModel):
    text: str


class Simulate(BaseModel):
    groq_down: bool = False
    qdrant_down: bool = False


@app.get("/")
def ui():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/v1/users")
def users():
    return [{"token": u.token, "role": u.role, "display": u.display, "clients": u.clients} for u in USERS.values()]


@app.post("/v1/conversations")
def new_conversation(user: User = Depends(current_user)):
    return {"conversation_id": memory.create_conversation(user.token, user.role, user.subject_id)}


def _own(cid: str, user: User) -> dict:
    conv = memory.get_conversation(cid)
    if not conv or conv["owner_token"] != user.token:
        raise HTTPException(404, "conversation not found")
    return conv


@app.post("/v1/conversations/{cid}/messages")
async def post_message(cid: str, body: NewMessage, user: User = Depends(current_user)):
    _own(cid, user)
    if body.client_id and body.client_id not in allowed_customers(user):
        raise HTTPException(403, "client outside your scope")

    async def events():
        async for e in STATE["svc"].handle(user, cid, body.text, body.client_id):
            yield f"data: {json.dumps(e, ensure_ascii=False)}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/v1/conversations/{cid}")
def get_conversation(cid: str, user: User = Depends(current_user)):
    conv = _own(cid, user)
    return {"conversation": conv, "turns": memory.turns(cid)}


@app.get("/v1/handoffs")
def handoffs(user: User = Depends(current_user)):
    if user.role != "agent":
        raise HTTPException(403, "agents only")
    return memory.open_handoffs(allowed_customers(user))


def _handoff_for(hid: int, user: User) -> dict:
    h = memory.get_handoff(hid)
    if user.role != "agent" or not h or h["customer_id"] not in allowed_customers(user):
        raise HTTPException(404, "hand-off not found")
    return h


@app.post("/v1/handoffs/{hid}/draft")
async def draft(hid: int, user: User = Depends(current_user)):
    return await STATE["svc"].draft_for_handoff(user, _handoff_for(hid, user))


@app.post("/v1/handoffs/{hid}/approve")
def approve(hid: int, body: Approve, user: User = Depends(current_user)):
    _handoff_for(hid, user)
    memory.approve_handoff(hid, body.text, user.subject_id)  # human approval gate
    return {"status": "sent"}


@app.get("/v1/tools")
def tools():
    return list_contracts()


@app.get("/v1/health")
def health():
    return {"llm_gateway": STATE["gateway"].health(), "vector_db_healthy": STATE["retriever"].healthy()}


@app.post("/v1/admin/simulate")
def simulate(body: Simulate):
    """Demo only: inject outages to show failover (P4). Not exposed in production."""
    STATE["gateway"].set_simulated_down("groq", body.groq_down)
    STATE["retriever"].simulate_down = body.qdrant_down
    return health()
