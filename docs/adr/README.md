# Decisions (ADRs)

NihonJung's decisions were recorded before anycrew as sections of two files. They stay there;
this page is the index. **New** decisions are one file each in this folder from
`ADR-template.md`, numbered from ADR-020 (backend/shared) so numbers never collide.

| ADR | Decision | Status | Where |
|---|---|---|---|
| [anycrew-001](ADR-001-architecture-style.md) | Architecture style: layered (`routers → services → repositories / providers`) | Proposed — describes the existing code; owner to accept | this folder |
| 001 | Qdrant Cloud for vectors | Superseded by 018 | [`backend/docs/02`](../../backend/docs/02-tech-stack-and-decisions.md) |
| 002 | Accuracy-first Gemini tiering | Accepted | 〃 |
| 003 | One container image, two entrypoints | Accepted | 〃 |
| 004 | Voice is always proxied through the API | Accepted | 〃 |
| 005 | FSRS, server-authoritative, offline-optimistic | Accepted | 〃 |
| 006 | `snake_case` wire, UUIDv7 keys | Accepted | 〃 |
| 007 | Google identity path | Accepted | 〃 |
| 008 | Furigana regenerated deterministically | Accepted | 〃 |
| 009 | Single vector store, tenant filter on every read | Accepted | 〃 |
| 010 | Feature-sliced frontend, contract-typed | Accepted | 〃 |
| 011 | Live translator reuses the voice proxy, ungrounded | Accepted | 〃 |
| 012 | Region `asia-southeast1` | Accepted | 〃 |
| 013 | Parser-agnostic ingestion via our IR | Accepted | 〃 |
| 014 | Chunks are self-contained and mergeable | Accepted | 〃 |
| 015 | All LLM access through `providers/llm.py` | Accepted | 〃 |
| 016 | Per-language records via translation at ingest | Accepted | 〃 |
| 017 | Source files in GCS; one secret = the env | Accepted | 〃 |
| 018 | Vectors in Postgres (pgvector) | Accepted | 〃 |
| 019 | Voice on Google Cloud Speech | Accepted | 〃 |
| [020](ADR-020-tutor-speech-to-speech.md) | AI Tutor voice loop on a speech-to-speech model, relayed through our server (supersedes 011 for the tutor, amends 015) | Accepted in principle, conditional on spikes | this folder |
| F1–F8 | Frontend decisions | Accepted | [`frontend/docs/01`](../../frontend/docs/01-architecture-and-decisions.md) |
