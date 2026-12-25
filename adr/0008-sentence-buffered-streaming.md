# ADR-0008: Sentence-buffered streaming with an output guard

**Status:** Accepted · **Date:** 2026-12-19 · **Principles:** P1, P2, P4

## Context
Users judge speed by the first thing they see: around 5 s with no visible response "feels broken". Streaming tokens gives fast feedback, but a guard can't check an answer the customer has already seen.

## Options
| Option | Speed | Safety |
|---|---|---|
| A. Wait for the full answer, then scan | Slow (full P95 ~4–6 s of silence) | Full |
| B. Stream raw tokens | Fastest | Output guard cannot act before display |
| C. **Status messages immediately; stream sentence by sentence, scanning each before release** | Feedback < 300 ms; text starts ~1 sentence later | Every customer-visible sentence is scanned |

## Decision
Option C for customers: "typing" → "searching your documents" → "writing" status events, then sentences released only after the output guard masks PII. Agent-assist mode streams raw (internal users; the final draft is approved by a human before it reaches a customer). The answer is held until the model's first words show it is not `NO_ANSWER`.

## Consequences
- Latency targets are split: first visible feedback P95 < 300 ms (measured 0.1–0.2 ms server-side), first answer token P95 < 2 s.
