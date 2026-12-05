"""Translate chunks to another language via the LLM (ADR-015), so we can store per-language
records and filter retrieval by `lang`.

Per-chunk translation (each chunk ~1400 chars) keeps every call well within the model's
context — we never translate a whole document in one invoke. Japanese is preserved; only the
source-language prose/glosses are translated.
"""
import asyncio
import logging

from pydantic import BaseModel

from app.prompts import render
from app.providers.llm import LLMProvider, usage_from_raw
from app.schemas.vector import ChunkPayload

log = logging.getLogger(__name__)


class _Translated(BaseModel):
    text: str
    md: str


async def translate_payloads(
    payloads: list[tuple[str, ChunkPayload]], *, source, src_lang: str, tgt_lang: str,
    concurrency: int = 6,
) -> tuple[list[tuple[str, ChunkPayload]], tuple[int, int]]:
    from app.jobs.pipeline.chunk import chunk_point_id

    model = LLMProvider.structured(_Translated, include_raw=True)
    instr = render("ingest_translate", src=src_lang, tgt=tgt_lang)  # prompt from app/prompts/*.md
    sem = asyncio.Semaphore(concurrency)

    async def _tr(p: ChunkPayload) -> tuple[str, str, tuple[int, int]]:
        async with sem:
            prompt = f"{instr}\n\n=== text ===\n{p.text}\n\n=== md ===\n{p.md}"
            try:
                result = await model.ainvoke(prompt)
                parsed = result.get("parsed") if isinstance(result, dict) else result
                in_tok, out_tok = (
                    usage_from_raw(result.get("raw")) if isinstance(result, dict) else (0, 0)
                )
                if parsed is None:
                    return p.text, p.md, (in_tok, out_tok)
                return (parsed.text or p.text), (parsed.md or p.md), (in_tok, out_tok)
            except Exception as e:  # noqa: BLE001 — keep original on failure
                log.warning("translate failed (chunk %s -> %s): %s", p.chunk_index, tgt_lang, e)
                return p.text, p.md, (0, 0)

    translated = await asyncio.gather(*[_tr(p) for _, p in payloads])
    total_in = sum(t[2][0] for t in translated)
    total_out = sum(t[2][1] for t in translated)
    key = source.cache_key or str(source.id)
    n = len(payloads)
    ids = [chunk_point_id(key, tgt_lang, i, translated[i][0]) for i in range(n)]
    out: list[tuple[str, ChunkPayload]] = []
    for i, (_, p) in enumerate(payloads):
        t_text, t_md, _ = translated[i]
        out.append((ids[i], p.model_copy(update={
            "lang": tgt_lang, "text": t_text, "md": t_md,
            "prev_chunk_id": ids[i - 1] if i > 0 else None,
            "next_chunk_id": ids[i + 1] if i < n - 1 else None,
        })))
    log.info("translated %d chunks %s -> %s", n, src_lang, tgt_lang)
    return out, (total_in, total_out)
