# AI Architecture Portfolio

My coursework and capstone for the **AI Architecture Design** course with **Eng. Sameh Amin**.

This repo follows the course session by session. It records the design decisions I made, the reasons behind them, and how they add up to a final system architecture.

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

## Session Progress

| Session | Mini assignment | Deliverables |
|---------|-----------------|--------------|
| 1 | **Governance pack**: architecture principles, ADRs, ARB checklist, and an automated guardrail | [Wiki page](docs/01-governance-pack.md) · [Architecture diagram](diagrams/01-marketing-ai-governance.drawio) |
| 2 | **Use-case flow view**: homepage recommendations for a returning user | [Notes](docs/02-homepage-recommendations.md) · [Data-flow diagram](diagrams/02-homepage-recommendations-flow.drawio) · [Sequence diagram](diagrams/02-homepage-recommendations-sequence.drawio) |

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

## Repository Structure

| Folder | Contents |
|--------|----------|
| [`docs/`](docs/) | Session notes, one file per session (`01-governance-pack.md`, `02-homepage-recommendations.md`, …) |
| [`diagrams/`](diagrams/) | Architecture diagrams, as exported PNG/SVG plus the editable source files |
| [`adr/`](adr/) | Architecture Decision Records, one per decision (`0001-model-hosting.md`, …) |
| [`capstone/`](capstone/) | Final architecture document (PDF) and presentation slides |

## How to Read This Repo

1. **Start with the scenario and assumptions** above for context.
2. **Follow `docs/` in order** to see how the design developed over the sessions.
3. **Check `adr/`** for the reasoning and trade-offs behind each major decision.
4. **Look at `diagrams/`** for the visual architecture.
5. **Finish with `capstone/`** for the complete final design.