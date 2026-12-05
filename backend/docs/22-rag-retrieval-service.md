# backend/22 — RAG Retrieval Service

> Grounded answering for the tutor (F7) and grammar Q&A: embed the query → filtered pgvector
> search (`chunks`, ADR-018) → **expand hits to their section window** using the mergeable store (ADR-014) →
> grounded generation with a strict cite-or-refuse contract. Powers `POST /tutor/ask`
> ([`10-api-contract.md`](10-api-contract.md) §5) and seeds drill/feedback context.

---

## 1. Flow

```mermaid
sequenceDiagram
    participant H as tutor handler
    participant R as RagService
    participant E as EmbeddingProvider
    participant Q as VectorRepo - pgvector
    participant G as LLMProvider - Gemini

    H->>R: ask question, ui_lang, lesson?, owner_id
    R->>E: embed question - multilingual
    E-->>R: vector 1536
    R->>Q: search with visibility/owner filter, topK=8
    Q-->>R: precise chunk hits
    R->>Q: expand_neighbors per hit - merge-back
    Q-->>R: section windows - coherent context
    R->>R: dedupe + budget context, build grounded prompt
    R->>G: generate, answer in ui_lang, cite or refuse
    G-->>R: answer + citations + usage
    R-->>H: answer, citations, examples, grounded flag
```

The key step is **neighbor/section expansion**: search ranks precise chunks well, but a
truncated fragment grounds poorly — so each hit is grown to its section window from the
store ([`09-vector-store-pgvector.md`](09-vector-store-pgvector.md) §3.5) before
prompting. No source-file re-read (ADR-014).

---

## 2. Service

```python
# app/services/rag_service.py
from app.providers.embeddings import EmbeddingProvider
from app.providers.llm import LLMProvider
from app.repositories.vector_repo import VectorRepo

class RagService:
    def __init__(self, embed: EmbeddingProvider, llm: LLMProvider, vectors: VectorRepo):
        self.embed, self.llm, self.vectors = embed, llm, vectors

    async def ask(self, *, question: str, owner_id: str, ui_lang: str,
                  lesson: int | None = None, grammar_point: str | None = None) -> "TutorAnswer":
        vec = await self.embed.embed_query(question)
        hits = await self.vectors.search(vec, owner_id=owner_id, top_k=8,
                                         lesson=lesson, grammar_point=grammar_point)
        if not hits:
            return self._fallback(ui_lang)                       # nothing retrieved → honest no

        windows = await self._expand_and_dedupe(hits, radius=1)  # merge-back (ADR-014)
        context = self._budget(windows, max_tokens=3000)
        if not context:
            return self._fallback(ui_lang)

        answer = await self.llm.generate_grounded(
            question=question, context=context, ui_lang=ui_lang,
            system=GROUNDED_SYSTEM)                              # cite-or-refuse contract
        if answer.refused:
            return self._fallback(ui_lang)
        return TutorAnswer(answer=answer.text, citations=self._citations(context),
                           examples=answer.examples, grounded=True)

    async def _expand_and_dedupe(self, hits, *, radius: int):
        seen, windows = set(), []
        for h in hits:
            key = (h.payload["source_id"], tuple(h.payload.get("section_path", [])))
            if key in seen:                                      # same section already expanded
                continue
            seen.add(key)
            windows.append({"text": await self.vectors.expand_neighbors(h, radius=radius),
                            "payload": h.payload, "score": h.score})
        return windows
```

- **Dedupe by `(source_id, section_path)`** — multiple hits in one section collapse to one
  window (no repeated context, fewer tokens).
- **`_budget`** trims windows to a token ceiling, keeping highest-scored first.

---

## 3. Grounding contract (the prompt)

`app/prompts/tutor_grounded.md` (versioned, [`23-gemini-model-router-and-prompts.md`](23-gemini-model-router-and-prompts.md)):

```text
You are a Japanese (JLPT N4) tutor grounded ONLY in the provided CONTEXT from the learner's
own materials.
Rules:
- Answer ONLY from CONTEXT. If the answer is not in CONTEXT, reply exactly with the
  NOT_IN_MATERIALS sentinel and nothing else.
- Answer in {ui_lang} (id or en). Keep Japanese examples in Japanese with furigana.
- Cite the source for each claim by referring to its file and page from CONTEXT metadata.
- Never invent grammar, readings, or vocabulary not present in CONTEXT.

CONTEXT:
{context_blocks}   # each: [file p.{page} · lesson {lesson} · section {section_path}] + md

QUESTION: {question}
```

- The model emits `NOT_IN_MATERIALS` → service returns the **fallback** (`grounded=false`),
  never a hallucination (F7 AC).
- Citations are built from the **payload** of the windows used (`file_name`, `page`,
  `lesson`, `source_id`) — deterministic, not model-authored.

---

## 4. Citations & examples

```python
def _citations(self, context) -> list[Citation]:
    seen, out = set(), []
    for w in context:
        p = w["payload"]; key = (p["source_id"], p.get("page"))
        if key in seen: continue
        seen.add(key)
        out.append(Citation(source_id=p["source_id"], file_name=p["file_name"],
                            page=p.get("page"), lesson=p.get("lesson")))
    return out
```

Japanese examples in the answer are post-processed to attach furigana (server-side, from
`ref_furigana` / kuroshiro) so the client always has ruby available.

---

## 5. Model routing & cost

- Embedding: `gemini-embedding-001` (query, 1536d) — cheap.
- Generation: **Flash** by default; **Pro** when the request flags deep contrastive grammar;
  routing in [`23-gemini-model-router-and-prompts.md`](23-gemini-model-router-and-prompts.md).
- Token usage from the generate call is recorded by the quota middleware
  ([`12-security-and-quota.md`](12-security-and-quota.md)); retrieval itself is not separately metered.
- **Caching:** identical (question, filter) embeddings + answers may be cached briefly to cut
  repeat cost (data architecture scalability note).

---

## 6. Reuse beyond the tutor
The same retrieval (search + expand) seeds:
- **Lesson generation** ([`39-content-generation-pipeline.md`](39-content-generation-pipeline.md)) — pull the grammar
  point's section as generation context.
- **Tutor persona** ([`47-realtime-tutor-agent.md`](47-realtime-tutor-agent.md)) — lesson
  vocab/grammar windows seed the tutor prompt.
- **Reader define** — the source section behind a tapped word.

## 7. Acceptance criteria (trace F7 / story 3-3)
| AC | Test |
|----|------|
| Grounded, cited answer in ui_lang | `test_rag_grounded_cited` (eval set) |
| Out-of-corpus → fallback, no hallucination | `test_rag_fallback` |
| Visibility filter always applied | `test_rag_search_filter` |
| Hit expanded to coherent section window | `test_rag_neighbor_expansion` |

## 8. Open questions / to verify
- Expansion radius / section-vs-neighbor default per query type (tune on eval set).
- Reranking hits before expansion (cross-encoder) if recall@k is insufficient.
- Cache TTL for repeated queries.

> Next: [`23-gemini-model-router-and-prompts.md`](23-gemini-model-router-and-prompts.md).
