# backend/23 — Gemini Model Router & Prompts

> The accuracy-first model tiering (ADR-002): a task → model router, structured-output
> helpers, versioned prompt templates, token accounting, and retry/fallback. All LLM access
> goes through the `LLMProvider` interface ([`25-providers-and-integrations.md`](25-providers-and-integrations.md))
> so models are swappable.

> **Decision delta (ADR-015 — implemented):** the concrete `LLMProvider` is built on
> **LangChain `ChatGoogleGenerativeAI`** (not raw Gemini REST). Use
> `LLMProvider.structured(Schema)` → `with_structured_output` for **type-safe Pydantic**
> output; multi-step flows are **LangGraph** graphs over these models. **Embeddings** use the
> typed `google-genai` SDK. The raw-`httpx` router/retry code shown below is illustrative of
> the *routing logic* — the transport is LangChain. See `app/llm.py`.

---

## 1. Model tiering (ADR-002)

| Task | Model | Why |
|------|-------|-----|
| RAG answers, grammar explain, feedback synthesis | **Gemini 3 Flash** | strong, token-efficient workhorse |
| Hard contrastive grammar, nuanced correction | **Gemini 3 Pro** | depth/reliability where it matters |
| Furigana validation, gloss, tagging, classification | **Gemini 3.1 Flash-Lite** | high-volume cheap structured tasks |
| Embeddings | **gemini-embedding-001** | multilingual, MRL 1536 |
| Voice + translator | **Gemini Live native audio** | real-time STT+LLM+TTS |

```python
# app/providers/llm.py — task→model routing
from enum import StrEnum

class Task(StrEnum):
    RAG = "rag"; GRAMMAR_DEEP = "grammar_deep"; FEEDBACK = "feedback"
    MNEMONIC = "mnemonic"; GLOSS = "gloss"; FURIGANA_CHECK = "furigana_check"; DRILL = "drill"

ROUTE = {
    Task.RAG: "flash", Task.FEEDBACK: "flash", Task.MNEMONIC: "flash", Task.DRILL: "flash",
    Task.GRAMMAR_DEEP: "pro",
    Task.GLOSS: "flash_lite", Task.FURIGANA_CHECK: "flash_lite",
}

class GeminiLLM:
    def __init__(self, client, settings):
        self.client = client
        self.models = {"flash": settings.gemini_model_flash, "pro": settings.gemini_model_pro,
                       "flash_lite": settings.gemini_model_flash_lite}

    def _model_for(self, task: Task, *, escalate: bool = False) -> str:
        tier = ROUTE[task]
        if escalate and tier == "flash":            # callers may bump a hard request to Pro
            tier = "pro"
        return self.models[tier]
```

---

## 2. Generation + structured output

```python
    async def generate_grounded(self, *, question, context, ui_lang, system, escalate=False):
        model = self._model_for(Task.RAG, escalate=escalate)
        resp = await self._call(model, system=system,
                                contents=_render(question, context, ui_lang))
        text = resp.text.strip()
        if text == "NOT_IN_MATERIALS":
            return GenResult(text="", refused=True, usage=resp.usage)
        return GenResult(text=text, refused=False, examples=_extract_examples(text),
                         usage=resp.usage)

    async def structured(self, task: Task, *, schema: dict, system: str, content: str):
        """JSON-schema-constrained output for feedback/drills/gloss."""
        model = self._model_for(task)
        return await self._call(model, system=system, contents=content,
                                response_mime_type="application/json", response_schema=schema)
```

- **Structured output** (feedback errors, drill items, gloss) uses response-schema
  constraints so we parse reliable JSON, not free text.
- `GenResult.usage` carries input/output token counts → fed to the quota usage-writer
  ([`12-security-and-quota.md`](12-security-and-quota.md)).

---

## 3. Versioned prompts

Prompts live in `app/prompts/*.md`, loaded at startup and **versioned** (a hash recorded with
generated content so we can trace which prompt produced a mnemonic/feedback):

```
app/prompts/
├── tutor_grounded.md        # RAG cite-or-refuse (doc 22 §3)
├── feedback.md              # speaking session → errors/suggestions JSON
├── mnemonic.md              # radical-based kanji mnemonic
├── kanji_explain.md         # grounded kanji explain (doc 31) — LangGraph generate node
├── drill_grade.md           # grade a free-text drill vs rubric
├── drill_generate.md        # generate exam-style drills
├── gloss_en.md              # ID gloss → EN gloss (Flash-Lite)
└── translate.md             # interpreter config (doc 17)
```

```python
# app/prompts/__init__.py
from pathlib import Path
import hashlib
_P = Path(__file__).parent
def load(name: str) -> tuple[str, str]:
    text = (_P / f"{name}.md").read_text()
    return text, hashlib.sha256(text.encode()).hexdigest()[:12]   # (template, version)
```

---

## 4. Retries, timeouts, fallback

```python
    async def _call(self, model, **kw):
        for attempt in range(3):
            try:
                return await asyncio.wait_for(self.client.generate(model=model, **kw), timeout=30)
            except (TimeoutError, TransientUpstreamError) as e:
                if attempt == 2:
                    raise AppError("upstream_unavailable", 502, "LLM unavailable") from e
                await asyncio.sleep(0.5 * 2 ** attempt + random.random() * 0.2)  # jittered backoff
```

- **2 retries** with jittered exponential backoff; on exhaustion → `502 upstream_unavailable`
  (handlers render a safe message).
- **Flash→Pro fallback** is opt-in per call (`escalate=True`) for hard paths, not automatic,
  to keep cost predictable.
- **Provider abstraction:** a preview/GA model swap is a config + `ROUTE` change; no handler
  edits (ADR-002).

---

## 5. Token accounting & the global ceiling
Every `GenResult.usage` is written to `usage_daily` with an `est_cost_usd` from a price table
keyed by model. A **global soft daily ceiling** (project-wide) degrades routing to Flash-only
and alerts if breached — defense in depth beyond per-user quotas
([`12-security-and-quota.md`](12-security-and-quota.md) §5).

## 6. Open questions / to verify
- Confirm Gemini 3.x model IDs + structured-output (response_schema) API in the pinned SDK.
- Pricing table values at build time (vision docs assume May 2026).
- Whether mnemonic/feedback should default Flash or Flash-Lite (quality vs cost A/B).

> Next: [`24-srs-fsrs-service.md`](24-srs-fsrs-service.md).
