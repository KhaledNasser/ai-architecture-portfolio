# Section A — Framing, Governance & ADRs

## A1. Problem and scope

A KSA company holds its customer knowledge in digital PDFs, scanned Arabic contracts and image-heavy brochures. Customers wait for staff to find answers; staff search files by hand and escalate routine clause questions to Legal. The **Arabic Document & Brochure Assistant** serves two audiences from **one RAG pipeline with two policy profiles**:

| Mode | Users | Channel | Can see | Human-in-the-loop |
|---|---|---|---|---|
| **Customer mode** | Authenticated customers | Website chat, WhatsApp | Their own contracts + public brochures and policies | Hands off to a human agent with full context |
| **Agent-assist mode** | Sales / support agents | Internal web app (SSO) | Contracts of their assigned clients | Agent reviews hand-offs; drafts are approved before sending |

**Functional requirements**

| ID | Requirement |
|---|---|
| FR1 | Answer questions grounded only in the approved knowledge base, citing document, version and page |
| FR2 | Detect intent and short-circuit praise, profanity, small talk and out-of-scope questions without calling RAG or the LLM |
| FR3 | Hand off to a human agent on request, on low confidence, or on sensitive intents (complaint, dispute, cancellation, pricing exceptions) |
| FR4 | Support multi-turn conversations (follow-ups, corrections) |
| FR5 | Ingest digital, scanned Arabic and image-heavy documents; keep only the current version searchable |
| FR6 | Read-only lookups of customer facts (contract status, renewal date) through the CRM |

**Out of scope (non-goals):** legal interpretation of clauses, any write action (refunds, contract edits, CRM updates), training our own LLM on Day 1.

## A2. Business goals

| ID | Goal | Target | Measured by |
|---|---|---|---|
| G1 | Raise customer satisfaction on document questions | CSAT from 60% to 80% within 6 months | Post-chat rating |
| G2 | Resolve routine questions without a human | ≥ 60% containment of in-scope questions, with no CSAT drop | Hand-off rate |
| G3 | Cut agent handling time | −40% average handling time on document questions | Agent-assist logs |
| G4 | Free the Legal team | −50% routine clause escalations | Legal ticket volume |
| G5 | Zero privacy incidents | 0 PDPL breaches or cross-client disclosures | Red-team results, incident log |

*Baselines for G2–G4 are measured during the first PoC month.*

## A3. Ranked non-functional requirements

| Rank | NFR | Target | Why it ranks here |
|---|---|---|---|
| 1 | **Privacy & compliance** | In-Kingdom processing; 0 cross-client leaks; PDPL rights honoured | Hard constraint: PDPL applies, and SDAIA's 2026 draft amendments propose explicit in-Kingdom storage |
| 2 | **Accuracy & groundedness** | Faithfulness ≥ 95%; "I don't know" ≥ 90% on unanswerable | A customer-facing bot speaks for the company; a wrong policy answer becomes the company's commitment |
| 3 | **Availability** | 99.9% chat entry; graceful degradation | A known brand must never show an error; it degrades to fallback or hand-off |
| 4 | **Latency** | First visible feedback P95 < 300 ms; short-circuit replies P95 < 1 s; first answer token P95 < 2 s; token gap 10–50 ms; full answer P95 < 6 s, P99 < 30 s | Faster than a human agent; no silent wait past ~5 s. Sub-1 s first token is not reachable with a reasoning model plus guard and retrieval, so feedback is shown first |
| 5 | **Scalability** | Stateless services scale horizontally to 10× PoC load | Large volume expected after the PoC |
| 6 | **Cost** | Cost per resolved conversation tracked against a budget (sized in Section C) | Must stay sellable |
| 7 | **Maintainability & evolvability** | Swap a model or provider without changing business logic | Enforced as a principle (P5) even though it loses trade-offs |

**How the ranking decides conflicts:** privacy beats latency (we mask PII and scan output even if it adds ~300 ms); accuracy beats containment (hand off rather than guess); availability beats latency (fixed fallback reply rather than waiting on a slow component); scalability is designed in but not pre-provisioned, so it does not fight cost ("design for scale, deploy for the PoC").

## A4. Architecture principles

| ID | Principle | Statement | Serves |
|---|---|---|---|
| P1 | **Privacy by design, in-Kingdom by default** | Personal data never leaves KSA; fields users never need are hashed on write; the rest is masked before any model sees it | G5, NFR1 |
| P2 | **Grounded or silent** | Answer only from approved documents with citations; otherwise say so or hand off | G1, NFR2 |
| P3 | **Risk-based human oversight** | The bot handles low-risk, high-confidence questions; humans own sensitive intents, low confidence and any action with consequences | G1, G4, NFR2 |
| P4 | **Degrade, never fail** | Every dependency has a fallback (static reply, backup model, hand-off) and a health check | NFR3, NFR4 |
| P5 | **Replaceable by contract** | Every model, store and tool sits behind a versioned interface (LLM Gateway, Embedding Service, tool contracts) | NFR5–7, Round 2 agents |

## A5. Architecture decisions (ADR summary)

Full records are in [`adr/`](../../adr/).

| ADR | Decision | Main trade-off accepted |
|---|---|---|
| [0001](../../adr/0001-llm-hosting-and-gateway.md) | GPT-OSS 120B on GroqCloud's in-Kingdom region as primary; Qwen on in-country vLLM as failover; all calls through an internal LLM Gateway | One extra hop and service to run, in exchange for failover and provider independence |
| [0002](../../adr/0002-vector-database.md) | Self-hosted Qdrant with payload filters and collection aliases | We operate it ourselves instead of a managed (out-of-country) service |
| [0003](../../adr/0003-tiered-document-parsing.md) | Tiered parsing: parser → small Arabic OCR → in-region vision model → human review | More moving parts than one OCR engine, but pays for expensive parsing only when needed |
| [0004](../../adr/0004-one-pipeline-two-policy-profiles.md) | One Query Service serving both modes via role-based policy profiles | Policy logic must be tested per role, but no duplicated pipeline |
| [0005](../../adr/0005-hybrid-chat-memory.md) | Hybrid chat memory: last 8 turns verbatim + running summary in SQL | Summaries can lose detail, so key entities are pinned |
| [0006](../../adr/0006-reranker-placement.md) | Re-ranker on the in-country GPU model server, next to embeddings | One GPU node to run; measured CPU re-rank cost 2 s in the PoC |
| [0007](../../adr/0007-small-task-model-routing.md) | Router and guard on GroqCloud GPT-OSS 20B / Safeguard 20B; vLLM Qwen as failover | One provider on the fast path, mitigated by failover |
| [0008](../../adr/0008-sentence-buffered-streaming.md) | Status events first, then sentence-buffered streaming with an output guard | Text appears ~1 sentence later than raw streaming |

All decisions, including smaller build choices and eval-driven fixes, are in the [decision log](../decision-log.md).

## A6. ARB & PDPL compliance checklist

Each item needs evidence; any "No" blocks go-live.

| Area | Check | Evidence |
|---|---|---|
| Lawful basis | Customer consent or contract basis recorded for processing chat and contract data | Consent records, privacy notice (Arabic + English) |
| Purpose & minimisation | National ID, IBAN and phone hashed on write; only needed fields reach the pipeline | Ingestion config, sample chunks |
| Data residency | All storage, embeddings and model inference in-Kingdom; any processor under a DPA | Hosting map, DPAs (vision provider, GroqCloud KSA) |
| WhatsApp channel | Customer consent for the channel; transfer assessment for content processed by Meta (open risk D-19) | Consent text, legal assessment |
| Access control | Retrieval filtered by customer ID or agent's client list; tested with cross-client red-team cases | Policy profiles, red-team report |
| Data-subject rights | Access, correction and deletion propagate to object storage, Qdrant chunks and chat history | Deletion runbook, test log |
| Retention | Chat history retention period set by Legal and enforced by a scheduled job | Airflow job, policy |
| Breach response | SDAIA notified within 72 hours via the National Data Governance Portal; affected people without undue delay | Incident runbook |
| Records & DPIA | Record of processing and impact assessment completed; controller registered where required | DPIA, register entry |
| Security | NCA Essential Cybersecurity Controls applied; VPN for internal systems; TLS 1.2+ everywhere | Security survey sign-off |
| AI quality | Release gate passed (faithfulness, groundedness, safeguard block rate) | Eval report |
| Human oversight | Hand-off path tested; agents can see sources and override | Hand-off test cases |
| Cost | Monthly budget and per-conversation cost alerts configured | Dashboard |
