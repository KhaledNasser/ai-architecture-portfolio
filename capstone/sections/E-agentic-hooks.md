# Section E — Agentic-Ready Extension Hooks (prep for Round 2)

**First agent action (D-28): raise a warranty claim.** It is common, low-risk, backed by our warranty documents (POL-01, BRO-01), and it is a *write*, so it exercises every approval hook. The agent will check the warranty in the documents, collect the invoice number, draft the claim, and wait for a human before anything is submitted.

![Agentic hooks](../../diagrams/E-agentic-hooks.png)

## E1. Read-only tool contracts with RBAC (exists today)

Every tool is a versioned contract in one registry (`poc/app/tools.py`, exposed at `GET /v1/tools`):

| Field | `get_contract_status` (live) | `create_warranty_claim` (declared for Round 2) |
|---|---|---|
| Version | 1.0 | 0.1 |
| Input / output | JSON Schema | JSON Schema (customer, invoice, product, issue ≤ 500 chars, visit window → claim_id, status) |
| `read_only` | true | **false** |
| `allowed_roles` | customer, agent | customer, agent |
| `scope_rule` | customer: own id · agent: assigned clients | same + warranty must be in force per POL-01 |
| `requires_approval` | false | **true** |
| `enabled` | true | **false** (PoC refuses it; test `test_round2_write_tool_is_declared_but_blocked`) |
| Idempotency key | — | customer_id + invoice_number + product |
| Timeout | 800 ms | 2,000 ms |

**Enforcement is in code, not in the prompt:** `call_tool` checks the role's profile, the contract's roles and the caller's scope on every call, writes an audit line (ALLOW/DENY), and refuses any write tool outside the approval workflow. Tool arguments are validated against the schema and **never taken from retrieved document text** (indirect-injection defence).

## E2. LLM Gateway abstraction (exists today)

Agents get models only through G1, never directly. Round 2 adds to the existing adapters:
- **Tool-calling** normalised across providers (OpenAI-compatible `tools` on both Groq and vLLM).
- **Per-agent budgets:** max 5 steps, token and cost ceilings per run, separate rate limits from customer chat.
- **Routing:** planner on GPT-OSS 120B, cheap steps on GPT-OSS 20B; failover to Qwen unchanged (G2).

Swapping or adding a model stays an adapter change (P5).

## E3. State and human-in-the-loop approval hooks

**State (D3):** a new `agent_runs` table next to `conversations` and `handoffs`: `run_id, conversation_id, user, plan, step, tool_calls (args + results), status, approver, timestamps`. The run is checkpointed after every step, so it can pause for a human and resume after a restart.

**State machine:** `PLANNED → AWAITING_APPROVAL → APPROVED → EXECUTED`, with `REJECTED` (reason logged), `EXPIRED` (24 h, customer told) and `FAILED` (→ hand-off). No write tool can run unless the run is `APPROVED` by a named human.

**Approval queue (H1), already working in the PoC:** a hand-off creates a queue item → the agent clicks **Draft with AI** → edits → **Approve & send**; nothing reaches the customer before approval. Round 2 generalises the same queue and endpoint pattern (`/v1/handoffs/{id}/approve` → `/v1/approvals/{id}`) to approve **tool calls**, showing the agent the exact arguments, the documents that justified them, and the policy checks.

**Safety rails carried over from Sections A and D:** read-only by default; allow-listed tools per profile; scope re-checked on every call; idempotency keys prevent duplicate claims; every step traced in LangFuse; a kill switch in the gateway disables all agent tool-calling without touching chat.

## E4. What Round 2 needs to add

| Item | Effort | Depends on |
|---|---|---|
| Planner/executor agent loop with the 5-step budget | Medium | G1 tool-calling |
| `agent_runs` table + approval endpoints | Small | D3, H1 (exist) |
| Enable `create_warranty_claim` against a ticketing/CRM write API | Small | Contract already reviewed |
| Agent evals: task success, wrong-tool rate, approval-rejection rate, unsafe-call attempts | Medium | Eval runner (exists) |
