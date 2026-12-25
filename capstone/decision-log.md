# Decision log

Every design and build decision for the capstone, in order, with its evidence. ADRs hold the full reasoning for the bigger ones.

| ID | Date | Decision | Why / evidence | Ref |
|---|---|---|---|---|
| D-01 | 12-13 | Domain: Arabic Scanned-Document & Brochure Q&A | Strongest existing work (Sessions 4–5, SDD); listed capstone domain | — |
| D-02 | 12-19 | Serve customers and agents from one pipeline with two role-based policy profiles | Avoids two drifting bots; one place for access rules | ADR-0004 |
| D-03 | 12-19 | NFR ranking: privacy > accuracy > availability > latency > scalability > cost > maintainability | KSA PDPL; customer-facing answers are company commitments | Section A |
| D-04 | 12-19 | Split latency targets: feedback < 300 ms, short-circuit < 1 s, first token < 2 s, full P95 < 6 s, P99 < 30 s | Reasoning models' first token ~1.2 s on benchmarks; sub-1 s not reachable with guard + retrieval | Section A |
| D-05 | 12-19 | Sentence-buffered streaming for customers | Output guard must act before text is shown | ADR-0008 |
| D-06 | 12-19 | PoC LLMs: GroqCloud primary, local Ollama failover | Same GPT-OSS models as the design; failover demonstrable live | ADR-0001 |
| D-07 | 12-19 | PoC UI is a FastAPI-served page, not Streamlit | Fewer heavy dependencies on Python 3.14; same SDD API contract | `poc/` |
| D-08 | 12-20 | Router prompt: precise intent definitions + AR/EN few-shot examples | Run 1: contract-term questions misrouted to the CRM | EVAL_LOG Run 1 |
| D-09 | 12-20 | Normalise `【】` citations to `[]` | Run 1: GPT-OSS citation style broke source matching | EVAL_LOG Run 1 |
| D-10 | 12-20 | Record per-hop latency in every eval run | Needed evidence to locate the slow hop | EVAL_LOG Run 1 |
| D-11 | 12-20 | PoC: re-rank 10 candidates with `bge-reranker-v2-m3-int8` (model part reverted by D-20) | Run 2: CPU re-ranker 1.9–2.7 s (~60% of the wait) | EVAL_LOG Run 2 |
| D-12 | 12-20 | Production: re-ranker on the GPU model server with embeddings | Projected first token ~1.2 s | ADR-0006 |
| D-13 | 12-20 | Small tasks on GroqCloud GPT-OSS 20B; guard on GPT-OSS-Safeguard 20B; vLLM Qwen as failover | Removes Day-1 GPU + LoRA work; guard is a different model from the generator | ADR-0007 |
| D-14 | 12-19 | Intent + query rewrite in one call, run in parallel with the guard | Saves a round trip; measured 0.2–0.9 s combined | ADR-0007 |
| D-15 | 12-19 | Re-check every retrieved chunk against the user's scope after the vector filter | Defence in depth for P1 | `poc/app/rag.py` |
| D-16 | 12-19 | Two "I don't know" answers in a row trigger a human hand-off | P3: don't loop a frustrated customer | `poc/app/rag.py` |
| D-17 | 12-20 | Only outages (timeouts, 5xx, 429) trip the circuit breaker; client errors don't | A config error must not knock out a whole provider | `poc/app/gateway.py` |
| D-18 | 12-19 | Eval judge is a different model family (Qwen) from the generator (GPT-OSS) | Avoids self-grading bias | `poc/evals/` |
| D-19 | 12-20 | **Open risk:** the WhatsApp channel passes message content through Meta's platform | Needs customer consent and a PDPL transfer assessment before launch; web chat is unaffected | Section A checklist |
| D-20 | 12-20 | Revert the re-ranker to `jina-reranker-v2-base-multilingual`, keep 10 candidates | Run 3: int8 bge-m3 re-ranker 5.6–7.4 s, ~3× slower per passage on this CPU; quality unchanged | EVAL_LOG Run 3 |
| D-21 | 12-20 | Every model swap must be measured by an eval run before acceptance | Run 3 disproved a "smaller = faster" assumption | EVAL_LOG Run 3 |
| D-22 | 12-20 | Eval answer checks are case/space-insensitive; inspect failing answers before changing the system | Run 4: E03 answered "Four … [CT-1001 p2]" correctly but failed a lower-case check | EVAL_LOG Run 4 |
| D-23 | 12-20 | Eval warm-up request; report median + P95; latency SLO proven by pre-prod load test on target hardware, not on a laptop | Run 4: same step varied 0.8–3.2 s; cold start 3.2 s | EVAL_LOG Run 4 |
| D-24 | 12-20 | Run 5 is the PoC baseline; K stays configurable and is set by Recall@K in production, not CPU timing | Run 5: all gates pass; re-rank time didn't scale with K on CPU | EVAL_LOG Run 5 |
| D-25 | 12-20 | Expected peak ≈ 2 answers/s; 20/s is the 10× design target | Derived from confirmed volumes | Section C5 |
| D-26 | 12-20 | GroqCloud enterprise / committed-capacity contract needed; gateway enforces token-rate limits | Developer tier 250K TPM < ~380K TPM at realistic peak | Section C6 |
| D-27 | 12-20 | Failover = Qwen 2.5 14B AWQ int4 on one 48 GB GPU, ≥ 1 warm replica (option A) | ~50 concurrent requests ≈ 8 answers/s, 4× realistic peak; GPUs dominate cost | Section C5 |
| D-28 | 12-20 | First Round 2 agent action: raise a warranty claim; contract declared now, disabled, approval-required | Low risk, common, backed by POL-01/BRO-01, exercises every write hook | Section E |
| D-29 | 12-20 | Re-run the eval suite after every change to tools, policy, prompts or models; ship only on RELEASE PASS (Run 6 confirmed D-28 caused no regression) | Regression gate; Run 6 showed no quality change and steadier latency (P95 3.7 s vs 4.7 s) | EVAL_LOG Run 6 |
