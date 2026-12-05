"""Unified LLM access — the single entry point for all model calls (ADR-015).

- **Chat / structured output** go through LangChain (`ChatGoogleGenerativeAI`), which is what
  LangGraph nodes consume. Always prefer `LLMProvider.structured(Schema)` for type-safe output;
  never hand-parse a raw Gemini REST response.
- **Embeddings** use the typed `google-genai` SDK (not raw curl).
"""
import asyncio
import math
import time
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.core.config import get_settings
from app.utils.gemini_retry import with_gemini_retry

T = TypeVar("T", bound=BaseModel)

_genai_client: genai.Client | None = None
_chat_models: dict = {}
_embed_mutex: asyncio.Lock | None = None
_last_embed_finished_at: float = 0.0


def _get_embed_lock() -> asyncio.Lock:
    """Serialize every Gemini embed call (documents + query) to avoid 429 bursts."""
    global _embed_mutex
    if _embed_mutex is None:
        _embed_mutex = asyncio.Lock()
    return _embed_mutex


async def _pace_embed_calls() -> None:
    """Minimum gap between successful embed HTTP calls (batch endpoint RPM is tight)."""
    global _last_embed_finished_at
    s = get_settings()
    gap = s.embed_min_interval_seconds
    if gap <= 0:
        return
    wait = gap - (time.monotonic() - _last_embed_finished_at)
    if wait > 0:
        await asyncio.sleep(wait)


def _mark_embed_finished() -> None:
    global _last_embed_finished_at
    _last_embed_finished_at = time.monotonic()


def genai_client() -> genai.Client:
    global _genai_client
    if _genai_client is None:
        _genai_client = genai.Client(api_key=get_settings().gemini_api_key)
    return _genai_client


class LLMProvider:
    """LangChain-backed chat models (used by LangGraph nodes)."""

    @classmethod
    def chat(cls, *, temperature: float = 0.0, streaming: bool = False, model: str | None = None):
        from langchain_google_genai import ChatGoogleGenerativeAI

        s = get_settings()
        model = model or s.gemini_model  # per-call override (e.g. a stronger translator model)
        key = f"{model}_t{temperature}_s{streaming}"
        if key not in _chat_models:
            _chat_models[key] = ChatGoogleGenerativeAI(
                model=model, google_api_key=s.gemini_api_key,
                temperature=temperature, streaming=streaming,
            )
        return _chat_models[key]

    @classmethod
    def structured(
        cls, schema: type[T], *, temperature: float = 0.0, include_raw: bool = False,
        model: str | None = None,
    ):
        """A chat model bound to a Pydantic schema -> type-safe output.

        `include_raw=True` makes `ainvoke` return `{"raw", "parsed", "parsing_error"}`; read
        `raw.usage_metadata` for real token counts to feed the usage ledger (doc 29). `model`
        overrides `gemini_model` for this call (the translator uses a stronger model for nuance).
        """
        return cls.chat(temperature=temperature, streaming=False, model=model).with_structured_output(
            schema, include_raw=include_raw
        )


def usage_from_raw(raw: object) -> tuple[int, int]:
    """Extract (input_tokens, output_tokens) from a LangChain AIMessage's usage_metadata."""
    meta = getattr(raw, "usage_metadata", None) or {}
    return int(meta.get("input_tokens", 0) or 0), int(meta.get("output_tokens", 0) or 0)


def is_rate_limited(exc: BaseException) -> bool:
    """True when a provider error is a 429 / quota-exhaustion (Gemini `RESOURCE_EXHAUSTED`).

    Lets callers map an upstream rate-limit/billing block to a clean 503 instead of leaking a raw
    500 stack trace. Matches on the error text since the concrete type varies across the
    langchain-google-genai / google-genai layers (ChatGoogleGenerativeAIError vs ClientError)."""
    text = str(exc) + str(getattr(exc, "__cause__", "") or "")
    return "RESOURCE_EXHAUSTED" in text or "429" in text or "rate limit" in text.lower()


def _l2_normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class Embeddings:
    """Gemini embeddings via the typed google-genai SDK (cosine-normalized).

    Note: embed_content() on the AI Studio path always hits ``:batchEmbedContents``, which has
    its own requests-per-minute quota — not the headline RPM/TPM on the AI Studio dashboard.
    """

    @staticmethod
    async def _embed_batch(contents: list[str], *, task_type: str) -> list[list[float]]:
        """One batchEmbedContents request. Caller must hold ``_get_embed_lock()``."""
        s = get_settings()

        async def _call():
            await _pace_embed_calls()
            return await genai_client().aio.models.embed_content(
                model=s.gemini_embed_model,
                contents=contents,
                config=types.EmbedContentConfig(
                    output_dimensionality=s.vector_dim,
                    task_type=task_type,
                ),
            )

        try:
            r = await with_gemini_retry(
                _call,
                max_attempts=s.embed_max_retries,
                max_delay_seconds=s.embed_retry_max_delay_seconds,
            )
        finally:
            _mark_embed_finished()

        if not r.embeddings:
            return []
        return [_l2_normalize(e.values) for e in r.embeddings if e.values]

    @staticmethod
    async def embed_documents(texts: list[str], *, batch: int | None = None) -> list[list[float]]:
        s = get_settings()
        size = batch if batch is not None else s.embed_batch_size
        out: list[list[float]] = []
        async with _get_embed_lock():
            for i in range(0, len(texts), size):
                chunk = [t[:8000] for t in texts[i : i + size]]
                out.extend(await Embeddings._embed_batch(chunk, task_type="RETRIEVAL_DOCUMENT"))
                if i + size < len(texts) and s.embed_batch_delay_seconds > 0:
                    await asyncio.sleep(s.embed_batch_delay_seconds)
        return out

    @staticmethod
    async def embed_query(text: str) -> list[float]:
        async with _get_embed_lock():
            vecs = await Embeddings._embed_batch([text], task_type="RETRIEVAL_QUERY")
        return vecs[0] if vecs else []
