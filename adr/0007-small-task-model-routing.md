# ADR-0007: Small-task model routing

**Status:** Accepted · **Date:** 2026-12-20 · **Supersedes:** the Session 5 "small Qwen + LoRA adapters on vLLM" choice · **Principles:** P4, P5

## Context
Intent detection, query rewriting, conversation summaries and the input guard run on every message. Session 5 planned a self-hosted small Qwen with LoRA adapters. Since then: GroqCloud serves GPT-OSS 20B in-Kingdom (Dammam) at ~1,000 tokens/s, and offers GPT-OSS-Safeguard 20B, a model trained for safety classification. Llama 3.1 8B on Groq was deprecated in August 2026.

## Options
| Option | Pros | Cons |
|---|---|---|
| A. Self-hosted small Qwen + LoRA (vLLM) | Full control | Always-on GPU and ops for a PoC-scale load; adapters to train |
| B. **GroqCloud GPT-OSS 20B (router) + GPT-OSS-Safeguard 20B (guard); vLLM Qwen as failover** | No fixed GPU cost; measured 0.2–0.9 s for guard + router in parallel | Depends on one provider for the fast path (mitigated by failover) |

## Decision
Option B. Intent detection and query rewriting are **one call** (saves a round trip); the guard model runs **in parallel** with it. The guard is a **different model** from the answer generator.

## Consequences
- Validated in PoC: intent accuracy 100% on the golden set after prompt fix D-08.
- Removes LoRA training from Day 1; LoRA stays an option if Arabic intent accuracy drops in production.
