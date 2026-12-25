"""Read-only tool contracts with RBAC (Section E). The CRM is mocked by data/crm.json."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, asdict

from .config import settings
from .policy import PROFILES, User, allowed_customers

audit = logging.getLogger("audit")


@dataclass(frozen=True)
class ToolContract:
    name: str
    version: str
    description: str
    input_schema: dict
    output_schema: dict
    read_only: bool
    allowed_roles: tuple[str, ...]
    scope_rule: str
    timeout_ms: int
    requires_approval: bool = False   # HITL hook: writes wait for a human decision
    enabled: bool = True              # declared-but-disabled contracts are Round 2 hooks
    idempotency_key: str | None = None


TOOLS = {
    "get_contract_status": ToolContract(
        name="get_contract_status", version="1.0",
        description="Return contract status, renewal date and outstanding balance for one customer.",
        input_schema={"type": "object", "properties": {"customer_id": {"type": "string"}},
                      "required": ["customer_id"]},
        output_schema={"type": "object", "properties": {
            "customer_id": {"type": "string"}, "contract_status": {"type": "string"},
            "renewal_date": {"type": "string"}, "outstanding_sar": {"type": "number"}}},
        read_only=True, allowed_roles=("customer", "agent"),
        scope_rule="customer: own id only; agent: assigned clients only", timeout_ms=800),
    # Round 2 (agentic) hook: declared now so the contract, RBAC and approval rules are reviewed
    # before any agent can call it. Disabled in the PoC; see capstone Section E.
    "create_warranty_claim": ToolContract(
        name="create_warranty_claim", version="0.1",
        description="Draft a warranty claim for one customer's product; it is only submitted after a human approves.",
        input_schema={"type": "object", "properties": {
            "customer_id": {"type": "string"}, "invoice_number": {"type": "string"},
            "product": {"type": "string"}, "issue": {"type": "string", "maxLength": 500},
            "preferred_visit_window": {"type": "string"}},
            "required": ["customer_id", "invoice_number", "product", "issue"]},
        output_schema={"type": "object", "properties": {
            "claim_id": {"type": "string"}, "status": {"enum": ["pending_approval", "submitted", "rejected"]}}},
        read_only=False, allowed_roles=("customer", "agent"),
        scope_rule="customer: own id only; agent: assigned clients only; warranty must be in force per POL-01",
        timeout_ms=2000, requires_approval=True, enabled=False,
        idempotency_key="customer_id+invoice_number+product"),
}


class ToolDenied(Exception):
    pass


def call_tool(user: User, name: str, args: dict) -> dict:
    contract = TOOLS.get(name)
    if contract and not contract.enabled:
        raise ToolDenied(f"{name} is declared for Round 2 and not enabled")
    if contract and not contract.read_only:
        raise ToolDenied("write tools require the Round 2 approval workflow")
    if not contract or name not in PROFILES[user.role].tools or user.role not in contract.allowed_roles:
        raise ToolDenied(f"{user.role} may not call {name}")
    cid = args.get("customer_id")
    if cid not in allowed_customers(user):
        audit.warning("DENY tool=%s user=%s customer=%s", name, user.subject_id, cid)
        raise ToolDenied("customer outside your scope")
    crm = json.loads((settings.data_dir / "crm.json").read_text(encoding="utf-8"))
    audit.info("ALLOW tool=%s user=%s customer=%s", name, user.subject_id, cid)
    return {"customer_id": cid, **crm[cid]}


def list_contracts() -> list[dict]:
    return [asdict(t) for t in TOOLS.values()]
