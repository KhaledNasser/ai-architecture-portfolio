# ADR-0003: Tiered document parsing

**Status:** Accepted · **Date:** 2026-12-19 · **Principles:** P1, P2

## Context
Sources are digital PDFs, scanned Arabic contracts (stamps, signatures, poor scans) and image-heavy brochures. Open-source Arabic OCR is weak; a vision model is accurate but costly; bad parsing means wrong answers ("garbage in, garbage out").

## Options
| Option | Pros | Cons |
|---|---|---|
| A. Open-source OCR for everything | Cheap | Corrupts Arabic; broken retrieval |
| B. Vision model for everything | Accurate | Highest cost; sends every page to a processor |
| C. **Tiered with a quality gate** | Cost only where needed; humans as last resort | More moving parts |

## Decision
Option C: detect native vs scanned → standard parser for native text → small Arabic OCR for scans → if fewer than 85% of characters are valid Arabic/English/digits/punctuation, an in-region vision model under a DPA → if still failing, the human review queue. Brochure images are described by the vision model.

## Consequences
- Parse method and confidence are stored on every chunk for audit.
- The human-review rate is a KPI; corrections become training data for a future in-house OCR model (deferred, trained pod-per-run).
