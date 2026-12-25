import pytest

from app.policy import USERS, authenticate, chunk_allowed
from app.tools import ToolDenied, call_tool


def test_customer_sees_own_and_public_only():
    a = USERS["cust-a"]
    assert chunk_allowed(a, {"customer_id": "C-1001", "visibility": "private"})
    assert chunk_allowed(a, {"customer_id": None, "visibility": "public"})
    assert not chunk_allowed(a, {"customer_id": "C-1002", "visibility": "private"})


def test_agent_scope_is_assigned_clients():
    ag = USERS["agent-1"]
    assert chunk_allowed(ag, {"customer_id": "C-1001", "visibility": "private"})
    assert not chunk_allowed(ag, {"customer_id": "C-1002", "visibility": "private"})


def test_tool_rbac():
    assert call_tool(USERS["cust-a"], "get_contract_status", {"customer_id": "C-1001"})["contract_status"]
    with pytest.raises(ToolDenied):
        call_tool(USERS["cust-a"], "get_contract_status", {"customer_id": "C-1002"})
    with pytest.raises(ToolDenied):
        call_tool(USERS["agent-1"], "get_contract_status", {"customer_id": "C-1002"})


def test_auth():
    assert authenticate("Bearer cust-a").subject_id == "C-1001"
    with pytest.raises(PermissionError):
        authenticate("Bearer nobody")


def test_round2_write_tool_is_declared_but_blocked():
    from app.tools import TOOLS
    c = TOOLS["create_warranty_claim"]
    assert c.requires_approval and not c.read_only and not c.enabled
    with pytest.raises(ToolDenied):
        call_tool(USERS["cust-a"], "create_warranty_claim", {"customer_id": "C-1001"})
