# AI Architecture Portfolio

My coursework and capstone for the **AI Architecture Design**.

This repo follows the course session by session. It records the design decisions I made, the reasons behind them, and how they add up to a final system architecture.

📘 **Solution Design Document:** [SDD Arabic Document and Brochure QA Assistant.docx](SDD%20Arabic%20Document%20and%20Brochure%20QA%20Assistant.docx) · [Markdown version](SDD%20Arabic%20Document%20and%20Brochure%20QA%20Assistant.md)

## Scenario

**Marketing Automation with AI & Agents.** A company engages customers through WhatsApp and its website. AI agents answer customer queries in real time and generate personalized marketing campaigns based on each customer's history and preferences. A scoring agent rates every campaign: high-scoring, low-risk campaigns are sent automatically, while low-scoring or high-risk ones are escalated to a human marketer for review. Human decisions are fed back to improve the agents.

## Assumptions

- Customers interact through WhatsApp and the website; first-time users sign up and give consent.
- Personal data is subject to PDPL, and payments are subject to PCI requirements.
- Identifiable customer data must stay in-region; external AI services only receive masked data.
- Identity/payment data and analytics data are stored separately.
- Chat replies must be real-time; campaign generation can run in scheduled batches.
- From Session 2 onward, designs follow the course's To-Be baseline architecture (Kafka, Flink, Airflow, CDP, Feast, Qdrant). Qdrant replaces the PostgreSQL vector extension chosen in Session 1.
- Homepage recommendations target an assumed P95 latency of 300 ms.
- The RAG assistant (Session 4) serves internal sales and support agents; the LLM (GPT-OSS 120B) is called via API, and any cloud vision service must offer in-region hosting under a data processing agreement.
- From Session 5, all LLM calls go through an internal LLM Gateway; the primary and failover models run in two data centers in different regions of the same country.

## Session Progress

| Session | Mini assignment | Deliverables |
|---------|-----------------|--------------|
| 1 | **Governance pack**: architecture principles, ADRs, ARB checklist, and an automated guardrail | [Wiki page](docs/01-governance-pack.md) · [Architecture diagram](diagrams/01-marketing-ai-governance.drawio) |
| 2 | **Use-case flow view**: homepage recommendations for a returning user | [Notes](docs/02-homepage-recommendations.md) · [Data-flow diagram](diagrams/02-homepage-recommendations-flow.drawio) · [Sequence diagram](diagrams/02-homepage-recommendations-sequence.drawio) |
| 4 | **End-to-end RAG chatbot**: Arabic scanned-document and brochure Q&A | [Notes](docs/04-arabic-doc-rag.md) · [Architecture diagram](diagrams/04-arabic-doc-rag.drawio) |
| 5 | **Service deployment & multi-turn context engineering** | [Notes](docs/05-deployment-architecture.md) · [Deployment + Evaluation diagram](diagrams/05-deployment-architecture-v2.drawio) · [Context view](diagrams/00-context-view.drawio) · [As-is view](diagrams/00-as-is-view.drawio) |

### Session 1: Governance Pack

Defines the rules the system must follow before it is built.

- **4 architecture principles**, each linked to a business goal: transparency by design, data stays in our control, risk-based human oversight, and security proportional to data sensitivity.
- **3 ADRs**: hybrid LLM access (self-hosted for identifiable data, API for masked data), PostgreSQL with a vector extension, and real-time chat with batched campaigns.
- **ARB checklist** covering security, privacy (PDPL), evals, cost, and human oversight.
- **Automated guardrail**: a CI check that blocks configuration changes violating the principles.

### Session 2: Homepage Recommendations Flow

Traces one personalization use case through the baseline architecture, separating the real-time request path from the background ingestion and batch path.

- **Two diagram versions**: a color-coded data-flow view (real-time in blue, background in orange, gaps in red) and a sequence view with one lifeline per system.
- **Options compared**: precomputed top-K vs. a live Qdrant vector query, judged on latency, cost, operational DB load, and freshness.
- **Decision: hybrid.** The first visit of the day serves a precomputed top-K list stored in the online Feature Store; later visits run a live two-tower retrieval in Qdrant plus ranking. The operational E-commerce DB is never queried on the real-time path.
- **Over-engineering check**: clickstream events and Flink session features are missing from the baseline; the online Feature Store is reused instead of adding a new store; campaign, churn, sentiment, and LLM components are not needed for this flow.
- **Latency budget**: about 40 ms for a first visit and 170 ms for a later visit, within the 300 ms P95 target.

### Session 4: Arabic Scanned-Document & Brochure Q&A (RAG)

Designs a RAG assistant that answers internal agents' questions from digital PDFs, scanned Arabic contracts, and image-heavy brochures, with the offline ingestion path and online inference path drawn separately.

- **Parsing, chunking, and sync**: tiered parsing (standard parser → small Arabic OCR → in-region cloud vision model when fewer than 85% of characters are valid → human review), clause-aware chunks for contracts and per-page chunks for brochures, and versioned metadata so updates replace old chunks and deletions remove them.
- **Embedding and retrieval**: multi-worker CPU embedding behind a job queue, one pinned multilingual Arabic embedding model at both ends, and retrieve 20 → re-rank → top 5, tuned on an evaluation set.
- **Cost control and harness**: an intent gate routes small talk to static replies and database facts to a read-only CRM API; one safeguard scans input and output; Qdrant results are filtered to each agent's clients; PII is masked before the LLM.
- **Feasibility**: start as a modular monolith and extract ingestion first; push back on "100% OCR accuracy with no human review" with a measurable review-rate KPI and an in-house OCR model trained on human corrections.
- **Bonus**: a five-rule admin guardrail config covering tone, grounding with an "I don't know" fallback, forbidden topics, privacy, and read-only tool boundaries.

### Session 5: Service Deployment & Multi-Turn Context Engineering

Turns the Session 4 pipelines into a deployable service architecture, and documents it all in a full Solution Design Document.

- **Service split**: an Ingestion Service and a Query (RAG) Service, plus a Shared Embedding Service used by both; object storage, Qdrant (queried through an alias, so re-embedding needs no downtime), and a SQL Chatbot DB keyed by `conversation_id`.
- **LLM Gateway**: provider adapters, health checks every 15 s and a circuit breaker that fails over from GPT-OSS 120B (data center A) to Qwen on vLLM (data center B), with alerts to on-call; a small Qwen base with LoRA adapters handles intent, query rewriting and summaries.
- **Four-perspective review**: security (hash-on-write upstream plus runtime masking, in-country hosting), performance (VRAM = weights + KV-cache, bounded by top-5 chunks, the history window, output and concurrency caps; warm vLLM replicas and batching), availability (token-free fallback when Qdrant is down, gateway failover), and evolution (future apps reuse services, not databases).
- **Context engineering**: last 8 turns verbatim plus a running summary; every follow-up rewritten into a standalone query, compound questions split, and ambiguity resolved by a clarification question and cross-encoder re-ranking.
- **Evaluation sheet**: an offline quality gate run nightly by Airflow, plus human review and monthly business KPIs.
- **Day-1 deferrals**: in-house Arabic OCR (trained pod-per-run, scale to zero) and a self-hosted LLM cluster, each with a business trigger.
- **SDD**: problem, goals, as-is process, principles and decisions, context, components, deployment, data and operation viewpoints, following the course SDD template.

## Repository Structure

| Folder | Contents |
|--------|----------|
| *(root)* | `README.md` and the Solution Design Document (`.docx` and `.md`) |
| [`docs/`](docs/) | Session notes, one file per session (`01-governance-pack.md`, `02-homepage-recommendations.md`, `04-arabic-doc-rag.md`, `05-deployment-architecture.md`, …) |
| [`diagrams/`](diagrams/) | Architecture diagrams, as exported PNG/SVG plus the editable source files |
| [`adr/`](adr/) | Architecture Decision Records, one per decision (`0001-model-hosting.md`, …) |
| [`capstone/`](capstone/) | Final architecture document (PDF) and presentation slides |

## How to Read This Repo

1. **Start with the scenario and assumptions** above for context, or read the **SDD** for the complete design in one document.
2. **Follow `docs/` in order** to see how the design developed over the sessions.
3. **Check `adr/`** for the reasoning and trade-offs behind each major decision.
4. **Look at `diagrams/`** for the visual architecture.
5. **Finish with `capstone/`** for the complete final design.