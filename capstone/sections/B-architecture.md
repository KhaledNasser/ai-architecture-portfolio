# Section B — End-to-End Architecture & C4 Diagrams

The three views share one naming scheme (A = ingestion, B/C = query path, S = shared models, D = data stores, M = language models, G = gateway, P/H/T/F = policy, hand-off, tools, fallbacks). The same IDs appear in the ADRs and in the PoC code.

## B1. C1 — System context

![C1 context](../../diagrams/C1-context.png)

Customers (web chat, WhatsApp) and agents (agent console) use **one assistant**; admins and Data Engineering feed it documents. Every dependency except WhatsApp sits inside the in-Kingdom boundary: GroqCloud's KSA region, the in-country GPU site, and an in-region vision provider, each under a DPA. WhatsApp is marked as an open PDPL risk (D-19): web chat launches first.

## B2. C2 — Service deployment

![C2 deployment](../../diagrams/C2-deployment.png)

| Band | Deployable unit | Scales by | State |
|---|---|---|---|
| ① Channels & edge | B1a–c channels, **B2 API VPN Gateway** (OTP/SSO, role + scope in JWT, rate limits) | Replicas | None |
| ② **Query (RAG) Service** | B3–B11, C1–C2, P1 policy profiles, H1 hand-off, T1 tools, F1 fallbacks | Horizontal autoscale on CPU / requests | None (history in D3) |
| ③ **LLM Gateway & models** | G1 router + adapters, G2 health + circuit breaker; M1–M3 on GroqCloud KSA; M4 Qwen on vLLM at the DR site | Gateway replicas; vLLM warm replica ≥ 1 | None |
| ④ **Shared model & data** | S1 embedding + S2 re-rank on one GPU node (ADR-0006); D1 object storage; D2 Qdrant (alias); D3 PostgreSQL chat DB; Airflow; observability | GPU node; Qdrant replicas | All state |
| ⑤ **Ingestion Service** | A1–A9 on a CPU worker pool behind a job queue | Workers scale out for backlogs | None |

## B3. C3 — Dual path (offline ingestion vs online inference)

![C3 dual path](../../diagrams/C3-dual-path.png)

**Path A** turns documents into searchable chunks without anyone waiting: tiered parsing with an 85% quality gate, hash-on-write, clause/page chunking, versioned upserts and an alias switch. **Path B** answers while the user waits; every early exit (short-circuit, block, account fact, hand-off, outage) avoids the expensive steps, and each hop carries its measured PoC time and production target.

## B4. Component naming (used in every view, ADR and the PoC)

| ID | Component | PoC file |
|---|---|---|
| B1a–c | Web chat · WhatsApp · Agent console | `app/static/index.html` |
| B2 | API VPN Gateway (auth, scope) | `app/api.py`, `app/policy.py` |
| B3 / C2 | Intent gate / query rewriter (one call) | `app/intent.py` |
| B4 / B10 | Input / output safeguard | `app/guard.py` |
| C1, D3 | Context builder, chat DB, hand-off queue (H1) | `app/memory.py` |
| B5–B7, S1–S2, D2 | Embedding, retrieval, re-rank, Qdrant | `app/retrieval.py` |
| B8–B9, B11 | Masking, generation, response | `app/rag.py` |
| G1–G2, M1–M4 | LLM Gateway and models | `app/gateway.py` |
| A1–A9, D1 | Ingestion and object storage | `app/ingest.py` |
| P1, T1 | Policy profiles, tool contracts | `app/policy.py`, `app/tools.py` |

## B5. Day-1 over-engineering check

| Component | Day 1? | Reason / trigger to add |
|---|---|---|
| Query and Ingestion as separate services | **Yes** | Load profiles differ (3 GB of models, launch backlog vs light queries); started as a modular monolith in Session 4 and extracted ingestion first |
| LLM Gateway with failover | **Yes** | Cheap (one stateless service); the PoC shows failover working and it is the agent hook for Round 2 |
| GPU embedding + re-rank node | **Yes** | Measured: CPU re-rank alone took 2 s, breaking the 2 s first-token target |
| WhatsApp channel | **Deferred** | Launch on web chat; add after consent text and a PDPL transfer assessment (D-19) |
| Self-hosted primary LLM | **Deferred** | GroqCloud KSA meets residency; add when monthly API spend exceeds dedicated GPU cost or a client requires on-premises hosting |
| In-house Arabic OCR model | **Deferred** | When the human-review rate stays above 10% for two months with 5,000+ corrected pages; trains pod-per-run |
| LoRA-tuned router | **Deferred** | Only if production intent accuracy drops below the 90% gate (ADR-0007) |
| Kafka / Flink streaming | **Not needed** | Documents arrive by upload; Airflow batches are enough |
| Write-capable tools | **Not needed** | Read-only by design (P3); writes need Round 2 approval hooks (Section E) |
