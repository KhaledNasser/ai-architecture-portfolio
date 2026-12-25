# ADR-0004: One pipeline, two policy profiles

**Status:** Accepted · **Date:** 2026-12-19 · **Principles:** P1, P3, P5

## Context
The assistant serves customers (website, WhatsApp) and internal agents (agent-assist). Both need the same retrieval quality, but they differ in what they may see, which tools they may call and how strict the guardrails are.

## Options
| Option | Pros | Cons |
|---|---|---|
| A. Two separate bots | Simple isolation | Duplicated pipeline, evals and fixes; drift between them |
| B. **One Query Service, role-based policy profiles** | One pipeline to test and improve; access rules in one place | Policy must be tested for every role |

## Decision
Option B. The caller's role (from the JWT) selects a **policy profile**:

| Setting | Customer profile | Agent profile |
|---|---|---|
| Retrieval filter | `customer_id = me` OR `visibility = public` | `client_id IN my_clients` OR `visibility = public` |
| Tools | `get_my_contract_status` | `get_client_status`, `search_contracts` |
| Guardrails | Strict: no internal notes, no PII echo, formal tone | Standard: may show masked identifiers |
| Hand-off | To agent queue | To Legal queue |

## Consequences
- Cross-client and cross-customer red-team cases run for both profiles in the release gate.
- New audiences (e.g. partners) become a new profile, not a new bot.
