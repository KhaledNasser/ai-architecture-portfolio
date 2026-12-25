# ADR-0005: Hybrid chat memory

**Status:** Accepted · **Date:** 2026-12-19 · **Principles:** P2, P4

## Context
Conversations range from one-line questions to long sessions about one contract. Sending the full transcript wastes tokens, grows the KV-cache and eventually overflows the context; summarising too early distorts meaning.

## Options
| Option | Pros | Cons |
|---|---|---|
| A. Full transcript | Nothing lost | Cost and latency grow every turn; overflow |
| B. Sliding window only | Bounded | Forgets the contract discussed 10 turns ago |
| C. Summarise everything | Small | Loses exact wording on short chats |
| D. **Hybrid** | Bounded and keeps key facts | Summary step costs one small-model call |

## Decision
Option D: last 8 turns verbatim; once older history exceeds ~3,000 tokens, the small model compacts it into a running summary that always pins the active customer, contract and open request. Turns are stored in the SQL Chatbot DB by `conversation_id`. Every message is rewritten into a standalone query before retrieval; the raw transcript is never embedded.

## Consequences
- Prompt size and KV-cache stay bounded (supports Section C sizing).
- On hand-off, the human agent receives the summary plus the last 8 turns.
