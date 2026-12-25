"""Identity (mock IdP) and role-based policy profiles (ADR-0004)."""
from __future__ import annotations

from dataclasses import dataclass, field

from qdrant_client import models


@dataclass(frozen=True)
class User:
    token: str
    role: str                     # "customer" | "agent"
    subject_id: str               # customer id or agent id
    display: str
    clients: tuple[str, ...] = field(default_factory=tuple)  # agents only


# Mock identity provider: bearer token -> user. Replace with SSO/OTP in production.
USERS = {
    "cust-a": User("cust-a", "customer", "C-1001", "Customer A (fictional)"),
    "cust-b": User("cust-b", "customer", "C-1002", "Customer B (fictional)"),
    "agent-1": User("agent-1", "agent", "A-01", "Agent 1", clients=("C-1001",)),
}


@dataclass(frozen=True)
class PolicyProfile:
    name: str
    tools: tuple[str, ...]
    sentence_buffered: bool       # customers: scan each sentence before release
    llm_guard: bool
    handoff_queue: str


PROFILES = {
    "customer": PolicyProfile("customer", ("get_contract_status",), True, True, "agent_queue"),
    "agent": PolicyProfile("agent", ("get_contract_status",), False, True, "legal_queue"),
}


def authenticate(token: str | None) -> User:
    user = USERS.get((token or "").removeprefix("Bearer ").strip())
    if not user:
        raise PermissionError("unknown or missing token")
    return user


def allowed_customers(user: User) -> tuple[str, ...]:
    return (user.subject_id,) if user.role == "customer" else user.clients


def retrieval_filter(user: User) -> models.Filter:
    """Every search is scoped: own/assigned customers' private docs OR public docs."""
    return models.Filter(should=[
        models.FieldCondition(key="customer_id", match=models.MatchAny(any=list(allowed_customers(user)))),
        models.FieldCondition(key="visibility", match=models.MatchValue(value="public")),
    ])


def chunk_allowed(user: User, payload: dict) -> bool:
    """Defence in depth: re-check every retrieved chunk after the vector DB filter."""
    return payload.get("visibility") == "public" or payload.get("customer_id") in allowed_customers(user)
