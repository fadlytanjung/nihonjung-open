"""Multimodal kanji extraction from card materials (doc 21 §1.4).

The owner's kanji materials are page bitmaps — image cards (CETTA flashcards) today, but the
same applies to a kanji PDF. The parser/chunk/embed flow still runs on them (so the text lands
in the vector store), but readings/meaning/mnemonic and the compound table are locked in the
bitmap. Here we send the raw bytes straight to Gemini (multimodal) via `LLMProvider.structured`
(ADR-015 — still LangChain `with_structured_output`, no OCR step, no raw REST) and get typed
fields back. Facts are transcribed from the material only (the prompt forbids inventing
readings, doc 21 §1.2); the single exception is `meaning_en`/`gloss_en`, a literal English
rendering of the card's Indonesian gloss (doc 21 §6 precedence — refined later by KANJIDIC2).

Image and PDF go through one `media` content block (langchain-google-genai accepts base64 data
+ mime_type for both). Best-effort: a non-kanji page yields an empty `kanji` list, and the
caller never fails an ingest because extraction failed.
"""
import base64
import logging

from app.prompts import render
from app.providers.llm import LLMProvider, usage_from_raw
from app.schemas.content import KanjiCardExtraction

log = logging.getLogger(__name__)


async def extract_kanji_card(
    file_bytes: bytes, *, mime: str
) -> tuple[KanjiCardExtraction, tuple[int, int]]:
    """Send the material (image or PDF) to Gemini; return extraction + token usage."""
    from langchain_core.messages import HumanMessage

    model = LLMProvider.structured(KanjiCardExtraction, include_raw=True)
    msg = HumanMessage(content=[
        {"type": "text", "text": render("kanji_card")},
        {"type": "media", "mime_type": mime, "data": base64.b64encode(file_bytes).decode("ascii")},
    ])
    result = await model.ainvoke([msg])
    parsed = result.get("parsed") if isinstance(result, dict) else result
    in_tok, out_tok = usage_from_raw(result.get("raw")) if isinstance(result, dict) else (0, 0)
    if parsed is None:
        return KanjiCardExtraction(kanji=[]), (in_tok, out_tok)
    # keep only entries with a single real glyph (guards against blank/garbled extractions)
    kept = [k for k in parsed.kanji if k.char and len(k.char.strip()) == 1]
    log.info("kanji-card extraction: %d glyph(s) [%s]", len(kept), "".join(k.char for k in kept))
    return KanjiCardExtraction(kanji=kept), (in_tok, out_tok)
