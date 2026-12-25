# Section C — Data, Context Engineering & Capacity Sizing

## C1. Data: chunking, metadata sync, model pinning

| Concern | Design | Evidence |
|---|---|---|
| Parsing | Tiered: parser → small Arabic OCR → 85% valid-character gate → in-region vision model → human review | ADR-0003; PoC routes the corrupted scan CT-1003 to review |
| Chunking | Clause-aware for contracts (one clause per chunk), one page per brochure; each chunk carries its document title (contextual header) | PoC: 17 chunks from 4 documents |
| Hash-on-write | National ID, IBAN, phone → stable hashed tokens before indexing | PoC test: raw values absent from Qdrant |
| Metadata per chunk | `doc_id, version, title, doc_type, visibility, customer_id, page, section, parse_method, ocr_valid_ratio, embed_model` | Drives filtering, deletion and audits |
| Sync | New version upserts, then deletes chunks of older versions; deleting a document removes all its chunks (PDPL erasure) | `app/ingest.py` |
| Model pinning | One embedding model (`multilingual-e5-large`, vX) at both ends; its name is stored on every chunk. A change re-embeds into `docs_v{N+1}` and switches the alias: no downtime, no mixed vectors | ADR-0002; PoC alias `docs → docs_v1` |

## C2. Context engineering (multi-turn)

- **SQL history (D3):** `conversations(id, role, subject_id, summary, summarized_upto, status)`, `turns(conversation_id, speaker, text_masked, rewritten_query, intent, sources, model_used, latency_ms)`, `handoffs(...)`. Messages are stored masked.
- **Hybrid compaction (ADR-0005):** last 8 exchanges verbatim; older turns over ~3,000 tokens are summarised by the small model, pinning the active customer, contract and open request. Runs in the background after the answer.
- **Query rewriting:** intent + standalone query + sub-queries in **one** small-model call (D-14). The raw transcript is never embedded. PoC E03: "How many preventive visits per year?" → *"How many preventive maintenance visits per year are included in my maintenance contract?"*

## C3. Hop-by-hop P95 latency budget (first answer token < 2 s)

| Hop | PoC measured (Run 5, laptop CPU, median) | Production budget (P95) | How |
|---|---|---|---|
| B1–B2 channel + gateway | < 5 ms | 30 ms | In-region edge |
| First visible feedback (status event) | 0.1 ms | < 300 ms end-to-end | Sent before any model call |
| B3 rules + B4 guard ∥ router (C1/C2) | 393 ms | 600 ms | Parallel calls on GroqCloud KSA |
| B5–B6 embed + Qdrant search | 452 ms (CPU) | 60 ms | S1 on GPU; filtered HNSW |
| B7 re-rank (10 passages) | 2,186 ms (CPU) | 60 ms | S2 on GPU (ADR-0006) |
| B8–B9 mask + LLM to first token | ~420 ms | 700 ms | GPT-OSS 120B, low reasoning effort |
| B10 first sentence released | ~100 ms | 200 ms | Sentence buffer |
| **First answer token** | **3,327 ms median** | **≈ 1.65 s ≤ 2 s ✅** | Verified by pre-prod load test (D-23) |
| Short-circuit replies | 34–337 ms | < 1 s ✅ | No RAG, no large model |

## C4. Outage fallbacks

| Failure | Detection | Behaviour | PoC |
|---|---|---|---|
| GroqCloud down / slow | G2: 15 s probes, live errors, P95 | Circuit breaker → M4 Qwen 14B (vLLM, DR site); alert | ✅ toggle |
| All LLMs down | Gateway raises | Fixed reply + offer hand-off | ✅ |
| Qdrant down | Health check / search error | Token-free "search unavailable" reply; small talk and CRM still work | ✅ toggle |
| GPU node (S1/S2) down | Service error | Re-rank skipped → vector order (flagged); embeddings fail over to a CPU replica | ✅ (re-rank) |
| Guard model down | Gateway raises | Rules-only guard, logged (fail-open on the model layer only; rules always on) | ✅ |
| CRM down | Tool timeout 800 ms | "I can't check that right now" + hand-off | Design |

## C5. Capacity & cost sizing

**Volume (confirmed assumptions):** 30,000 customer conversations/month × 6 messages, ~40% short-circuited; 100 agents (50 concurrent) × 40 document questions/day; 5,000 documents (~100,000 chunks), ~100 changes/week.

| Derived load | Value |
|---|---|
| Document answers / month | ≈ 108k customer + 88k agent ≈ **200k** |
| Realistic peak | ≈ **2 document answers/s** (peak hour, 100 agents active) |
| Design target (NFR5: 10× headroom) | **20 answers/s** |

**Compute sizing**

| Component | Sizing | Rationale |
|---|---|---|
| Query Service | 2–10 pods (2 vCPU / 4 GiB), autoscaled | I/O-bound; most time is waiting on models |
| S1 + S2 GPU node | 1 × 24 GB GPU; ~45 ms GPU time per answer (embed + 10-pair re-rank) | 2/s ≈ 9% busy; 20/s ≈ 90% → add a 2nd GPU before the 10× target |
| Ingestion | 4–8 CPU workers; embedding batches go to S1 at night | 100k chunks ≈ minutes on GPU vs hours on CPU |
| Qdrant | 100k × 1,024-dim float32 ≈ 0.4 GB + index ≈ 1 GB RAM; 2 replicas | Tiny; replicas for availability |
| PostgreSQL (D3) | ≈ 0.4 GB/month of turns; 12-month retention ≈ 5 GB | Retention job in Airflow |

**KV-cache budget for the failover model (option A: Qwen 2.5 14B, 48 layers, 8 KV heads, head size 128)**

```latex
\text{KV per token} = 2 \times 48 \times 8 \times 128 \times 2\,\text{bytes} \approx 0.19\,\text{MB}
```

One request ≈ 3,000 prompt + 500 output tokens ≈ **0.67 GB** of KV-cache.

| Option | Weights | KV room on one 48 GB GPU (90% usable) | Concurrent requests |
|---|---|---|---|
| FP16 | ~29.5 GB | ~13.5 GB | ~20 |
| **AWQ int4 (chosen)** | ~9.5 GB | ~33.5 GB | **~50** |

At ~6 s per failover answer, ~50 concurrent ≈ **8 answers/s**: 4× the realistic peak, so one GPU covers a Groq outage at normal load; above that the gateway queues and offers hand-off (P4). Prompt caps (top-5 chunks, 8-exchange window, 500 output tokens, per-model concurrency limit) are what keep this budget true.

**Token cost (GroqCloud list prices)**

| Call per document answer | Tokens in / out | Cost |
|---|---|---|
| Answer, GPT-OSS 120B ($0.15 / $0.60 per M) | 2,900 / 250 | $0.00059 |
| Router, GPT-OSS 20B ($0.075 / $0.30 per M) | 900 / 80 | $0.00009 |
| Guard, Safeguard 20B ($0.075 / $0.30 per M) | 400 / 50 | $0.00005 |
| **Total** | | **≈ $0.0007** |

≈ 200k answers × $0.0007 ≈ **$145/month** in tokens (plus short-circuit router calls, < $10).

**Monthly cost model**

```latex
C_{\text{month}} = \underbrace{\$145}_{\text{tokens}} + 730\,h \times (R_{\text{GPU-embed}} + R_{\text{GPU-failover}}) + C_{\text{CPU, storage, ops}}
```

`R` = hourly GPU rates from an in-Kingdom provider quote (to be filled in). **GPUs, not tokens, dominate the bill**, which is why the failover uses int4 Qwen 14B on one GPU (option A) and the embedding GPU is shared by both paths. KPI: cost per resolved conversation = C_month ÷ conversations resolved without hand-off, tracked in LangFuse.

## C6. Sizing findings that changed the design

- **D-25:** the 20 answers/s figure is the 10× design target, not the expected peak (≈ 2/s from the confirmed volumes).
- **D-26:** GroqCloud's developer tier allows 250K tokens/min and 1K requests/min for GPT-OSS 120B; at ~3,150 tokens per answer, the realistic peak alone (~2/s ≈ 380K tokens/min) exceeds it. Production needs an **enterprise / committed-capacity contract with GroqCloud KSA**, and the gateway enforces token-rate limits with queueing.
- **D-27:** failover = Qwen 2.5 14B, AWQ int4, on one 48 GB GPU at the DR site, ≥ 1 warm replica (option A); upgrade path to ~32B if outage-time quality proves insufficient in evals.
