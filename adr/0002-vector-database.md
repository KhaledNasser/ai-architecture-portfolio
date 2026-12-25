# ADR-0002: Vector database

**Status:** Accepted · **Date:** 2026-12-19 · **Principles:** P1, P5 · Supersedes the Session 1 PostgreSQL + pgvector choice

## Context
We must filter every search by customer or agent scope, re-embed without downtime when the embedding model changes, delete all chunks of a document on request (PDPL), and keep data in-Kingdom.

## Options
| Option | Pros | Cons |
|---|---|---|
| A. PostgreSQL + pgvector | One database we already know | Filtered ANN at scale needs tuning; no built-in alias swap |
| B. Managed vector SaaS | No ops | Usually hosted outside KSA; residency risk |
| C. **Self-hosted Qdrant** | Fast payload filters, collection aliases, delete-by-filter, in-country | We operate it |

## Decision
Option C. One collection per tenant and app, queried through an alias; payload fields `customer_id`, `client_ids`, `doc_id`, `version`, `visibility` (public / private) are indexed.

## Consequences
- Re-embedding writes a new collection, then the alias switches: no downtime, no mixed model versions.
- A Qdrant health check drives the token-free fallback in the Query Service (P4).
- Ops effort: backups and snapshots scheduled by Airflow.
