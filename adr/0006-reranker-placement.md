# ADR-0006: Re-ranker placement

**Status:** Accepted · **Date:** 2026-12-20 · **Principles:** P2, P4 · **Evidence:** `poc/evals/EVAL_LOG.md` Run 2

## Context
Retrieval returns candidate chunks; a cross-encoder re-ranks them so the LLM sees the best 5. In PoC Run 2 the multilingual cross-encoder on a laptop CPU took **1.9–2.7 s for 20 passages**, about 60% of the time to first token (target P95 < 2 s). Accuracy ranks above latency, so dropping the re-ranker is not acceptable.

## Options
| Option | Latency | Accuracy | Cost |
|---|---|---|---|
| A. Drop the re-ranker | Best | Worse ordering, more "I don't know" | None |
| B. CPU re-ranker, fewer candidates (10) + int8 model | ~2× faster | Small drop, verified by the eval gate | None |
| C. **Re-ranker on the GPU model server, next to the embedding model** | ~30–50 ms | Full | Shares the GPU already sized for embeddings |
| D. Hosted re-rank API | Fast | Full | Data leaves our control (P1) |

## Decision
**Production: C.** The Shared Embedding Service becomes the **Shared Embedding & Re-rank Service** on one in-country GPU node; both models stay pinned and versioned. **PoC: B**, 10 candidates with `jina-reranker-v2-base-multilingual`. The int8 `bge-reranker-v2-m3` was tried and rejected: ~3× slower per passage on the laptop CPU (EVAL_LOG Run 3, D-20). The PoC numbers confirm a CPU re-ranker cannot meet the 2 s target at any candidate count worth having, which is why production uses C.

## Consequences
- Projected production time to first token ≈ 0.6 s guard/router + 0.05 s embed/search + 0.05 s re-rank + 0.5 s LLM ≈ **1.2 s**, inside the 2 s target.
- If the GPU node fails, the Query Service falls back to vector order (no re-rank) and flags it in the trace (P4).
