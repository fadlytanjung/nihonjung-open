"""Ingestion orchestration (non-blocking).

Flow:  upload -> (slice PDF page range) -> store artifact in GCS
       -> ParserProvider.parse -> native JSON (cached in raw_parses)
       -> ParserProvider.to_ir -> ParsedDocument (IR)
       -> chunk_document (source lang) [+ translate to each target lang]
       -> embed -> VectorRepo.upsert  (one `chunks` row per chunk per language, ADR-018)

`reindex_source` replays the same IR -> embed path from the cached parse only (doc 09 §6).

The vector schema (ChunkPayload) is fixed; only the parser adapter knows the native format.
"""

import asyncio
import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import get_settings
from app.db.session import session_scope
from app.jobs.pipeline.chunk import chunk_document
from app.jobs.pipeline.kanji_card import extract_kanji_card
from app.jobs.pipeline.pdf import slice_pdf
from app.jobs.pipeline.translate import translate_payloads
from app.models import RawParse, Source
from app.providers.llm import Embeddings
from app.providers.parser import ParserProvider
from app.providers.parser_landingai import LandingAIProvider
from app.providers.parser_llamaparse import LlamaParseProvider
from app.providers.storage import GcsStorage
from app.repositories.content_repo import ContentRepo
from app.repositories.source_repo import SourceRepo
from app.repositories.vector_repo import VectorRepo
from app.schemas.vector import ChunkPayload
from app.services.admin_realtime import emit_source_status
from app.services.quota_service import QuotaService
from app.utils.japanese import extract_kanji

log = logging.getLogger(__name__)

_ingest_sem: asyncio.Semaphore | None = None


def _get_ingest_semaphore() -> asyncio.Semaphore:
    """Limit parallel ingest jobs so embedding calls don't stampede Gemini (429)."""
    global _ingest_sem
    if _ingest_sem is None:
        n = max(1, get_settings().ingest_max_concurrent)
        _ingest_sem = asyncio.Semaphore(n)
    return _ingest_sem


ALLOWED_PDF = {"application/pdf"}
ALLOWED_IMAGE = {"image/png", "image/jpeg", "image/jpg", "image/webp"}


class IngestValidationError(ValueError):
    pass


def _gcs_key(src: Source) -> str:
    """Object key for the source's stored artifact; raises if it was never uploaded."""
    if not src.gcs_path:
        raise RuntimeError(f"source {src.id} has no gcs_path (artifact not stored)")
    return src.gcs_path.replace(f"gs://{get_settings().gcs_bucket}/", "")


def _cache_key(original_name: str, page_start: int | None, page_end: int | None) -> str:
    p = Path(original_name)
    if page_start and page_end:
        return f"{p.stem}_page_{page_start}_to_page_{page_end}{p.suffix}"
    return original_name


def _params_hash(params: dict) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]


def _parser() -> ParserProvider:
    s = get_settings()
    if s.parser_provider == "landingai":
        return LandingAIProvider(s.landing_ai_api_key, s.landing_ai_model)
    return LlamaParseProvider(s.llama_cloud_api_key, s.llama_base_url)


def _parser_for_cache(raw: RawParse) -> ParserProvider:
    """The adapter whose params produced this cached parse. It is built offline, so a rebuild can
    never reach a parser API, and a LandingAI parse is never read by the LlamaParse adapter."""
    s = get_settings()
    candidates: list[ParserProvider] = [LlamaParseProvider(s.llama_cloud_api_key, s.llama_base_url)]
    if s.landing_ai_api_key:
        candidates.append(LandingAIProvider(s.landing_ai_api_key, s.landing_ai_model))
    for p in candidates:
        if _params_hash(p.build_params(None)) == raw.params_hash:
            return p
    raise LookupError(f"no parser adapter matches cached parse {raw.id} (params {raw.params_hash})")


@dataclass
class _Indexed:
    chunks: list[tuple[str, ChunkPayload]]  # source-language chunks (the kanji scan reads these)
    total: int                              # vectors written, all languages
    page_count: int
    embed_tokens: int
    translate_in: int
    translate_out: int


async def _index_document(
    src: Source, parser: ParserProvider, native: dict, vector: VectorRepo,
) -> _Indexed:
    """native parse -> IR -> chunks (source lang) [+ translations] -> embed -> replace this source's
    vectors. Shared by ingestion and the rebuild (`reindex_source`)."""
    is_pdf_range = src.mime_type in ALLOWED_PDF and bool(src.page_start) and bool(src.page_end)
    page_offset = (src.page_start - 1) if is_pdf_range and src.page_start else 0
    doc = parser.to_ir(native, source=src, page_offset=page_offset)
    src_lang = src.source_lang or "id"
    chunks = chunk_document(doc, source=src, lang=src_lang)
    if not chunks:
        raise RuntimeError("no chunks produced")
    all_chunks = list(chunks)
    translate_in, translate_out = 0, 0
    for tgt in (src.translate_to or []):
        if tgt and tgt != src_lang:
            translated, (in_tok, out_tok) = await translate_payloads(
                chunks, source=src, src_lang=src_lang, tgt_lang=tgt)
            all_chunks += translated
            translate_in += in_tok
            translate_out += out_tok

    embed_texts = [p.text for _, p in all_chunks]
    vectors = await Embeddings.embed_documents(embed_texts)
    await vector.delete_source(str(src.id))
    await vector.upsert([(cid, v, payload) for (cid, payload), v in zip(all_chunks, vectors)])
    return _Indexed(
        chunks=chunks, total=len(all_chunks), page_count=doc.page_count,
        embed_tokens=sum(len(t) // 4 for t in embed_texts),
        translate_in=translate_in, translate_out=translate_out,
    )


async def reindex_source(source_id: uuid.UUID) -> int:
    """Rebuild one source's vectors from its cached parse (doc 09 §6). **Never calls a parser**;
    skips the kanji-card pass and quota metering (that content is already in Postgres). Returns
    the vectors written; raises LookupError when there is no cached parse to replay."""
    vector = VectorRepo()
    try:
        async with session_scope() as session:
            src = await SourceRepo(session).get(source_id)
            if src is None:
                raise LookupError(f"source {source_id} not found")
            raw = await session.get(RawParse, src.raw_parse_id) if src.raw_parse_id else None
            if raw is None:
                raise LookupError(f"source {source_id} has no cached parse (raw_parse_id is null)")
            res = await _index_document(src, _parser_for_cache(raw), raw.raw_json, vector)
            src.chunk_count = res.total
            await session.commit()
            return res.total
    finally:
        await vector.close()


async def _meter_user_id(src: Source, repo: SourceRepo, settings) -> uuid.UUID:
    """Bill ingest against the admin who uploaded the original, else the dev owner."""
    if src.parent_source_id:
        parent = await repo.get(src.parent_source_id)
        if parent and parent.kind == "original":
            return parent.owner_id
    return uuid.UUID(settings.dev_owner_id)


async def prepare_source(*, file_bytes: bytes, original_name: str, mime: str,
                         page_start: int | None, page_end: int | None, lesson: int | None,
                         source_lang: str | None = None,
                         translate_to: list[str] | None = None,
                         parent_source_id: uuid.UUID | None = None,
                         jlpt: str | None = None) -> tuple[uuid.UUID, bool]:
    """Stage an upload. Returns (source_id, should_ingest); should_ingest is False when an
    identical file was already fully ingested (content-level idempotency)."""
    settings = get_settings()
    if mime not in ALLOWED_PDF | ALLOWED_IMAGE:
        raise IngestValidationError(f"unsupported type {mime!r} (allowed: pdf, png, jpg, webp)")
    if mime in ALLOWED_IMAGE and (page_start or page_end):
        raise IngestValidationError("page ranges are not supported for image uploads")
    if bool(page_start) ^ bool(page_end):
        raise IngestValidationError("provide both page_start and page_end, or neither")
    if page_start and page_end and page_start > page_end:
        raise IngestValidationError("page_start must be <= page_end")

    ckey = _cache_key(original_name, page_start, page_end)
    is_pdf_range = mime in ALLOWED_PDF and bool(page_start) and bool(page_end)
    # the stored artifact is the sliced PDF (page range) or the file as-is
    artifact = slice_pdf(file_bytes, page_start or 1, page_end or 1) if is_pdf_range else file_bytes
    file_hash = hashlib.sha256(artifact).hexdigest()
    src_lang = source_lang or settings.default_source_lang
    targets = translate_to or []

    async with session_scope() as session:
        repo = SourceRepo(session)
        # full idempotency: identical bytes + same ingest params already done -> reuse, do nothing
        dup = await repo.find_ready_duplicate(file_hash, src_lang, targets, lesson)
        if dup is not None:
            log.info("duplicate upload %r -> reusing source %s; skipping ingestion",
                     original_name, dup.id)
            return dup.id, False

        src = Source(
            id=uuid.uuid4(),
            kind="material",
            parent_source_id=parent_source_id,
            file_name=ckey,
            original_name=original_name,
            mime_type=mime,
            file_hash=file_hash,
            page_start=page_start,
            page_end=page_end,
            cache_key=ckey,
            lesson=lesson,
            jlpt=jlpt,
            owner_id=uuid.UUID(settings.dev_owner_id),
            visibility="shared",
            source_lang=src_lang,
            translate_to=targets,
            status="pending",
        )
        from datetime import datetime

        date_prefix = datetime.now().strftime("%Y_%m_%d")
        src.gcs_path = await GcsStorage().upload(f"sources/{date_prefix}/{ckey}", artifact, mime)
        await repo.add(src)
        await session.commit()
        await emit_source_status(src)
        return src.id, True


async def run_ingestion(source_id: uuid.UUID) -> None:
    parser, vector = _parser(), VectorRepo()
    try:
        async with _get_ingest_semaphore():
            await _run_ingestion_inner(source_id, parser, vector)
    except Exception as e:  # noqa: BLE001 — record failure, re-runnable
        log.exception("ingest failed for %s", source_id)
        async with session_scope() as session:
            src = await SourceRepo(session).get(source_id)
            if src:
                src.status, src.error = "failed", str(e)[:1000]
                await session.commit()
                await emit_source_status(src)
    finally:
        await vector.close()


async def _run_ingestion_inner(
    source_id: uuid.UUID, parser: ParserProvider, vector: VectorRepo,
) -> None:
    try:
        async with session_scope() as session:
            repo = SourceRepo(session)
            src = await repo.get(source_id)
            if src is None:
                return
            src.status = "parsing"
            await session.commit()
            await emit_source_status(src)

            params = parser.build_params(None)  # artifact is pre-sliced -> no target_pages
            phash = _params_hash(params)

            # 1) dev cache (native parser JSON) — content-addressed by file_hash + params hash, so
            #    files that merely share a name (Ame.png in two folders) never collide.
            cached = await repo.raw_by_file_hash(src.file_hash, phash)
            if cached:
                log.info("cache HIT for %s (skipping parser)", src.original_name)
                native, raw_id, src.cache_hit = cached.raw_json, cached.id, True
            else:
                log.info("cache MISS for %s -> calling parser", src.original_name)
                # Download artifact from GCS
                gcs = GcsStorage()
                artifact = await gcs.download(_gcs_key(src))
                native, job_id = await parser.parse(
                    artifact, filename=src.cache_key or src.original_name, mime=src.mime_type, params=params)
                raw_id = (await repo.add_raw(RawParse(
                    id=uuid.uuid4(), cache_key=src.cache_key, file_hash=src.file_hash,
                    file_name=src.original_name, page_start=src.page_start, page_end=src.page_end,
                    params_hash=phash, llama_job_id=job_id,
                    page_count=parser.page_count(native), raw_json=native))).id

            # 2) native -> IR -> chunks (source lang) [+ translations] -> embed -> upsert
            indexed = await _index_document(src, parser, native, vector)
            chunks = indexed.chunks
            embed_tokens, translate_in, translate_out = (
                indexed.embed_tokens, indexed.translate_in, indexed.translate_out)

            # 2b) record which kanji appear here. For a PDF (lesson corpus) that's the Unicode scan
            #     over the chunk text. For an image CARD we deliberately DON'T scan: a card's OCR is
            #     full of incidental glyphs (labels like 訓読み, branding, compound/example kanji)
            #     that would swamp the table — the card's real target is the headword the multimodal
            #     pass returns (2c). Readings/radicals are enriched later (KANJIDIC2, doc 21);
            #     stroke counts are backfilled from KanjiVG via `scripts/backfill_kanji_strokes.py`.
            content_repo = ContentRepo(session)
            kanji = set().union(*(extract_kanji(f"{p.text}\n{p.md}") for _, p in chunks))
            if src.mime_type in ALLOWED_PDF:
                n_kanji = await content_repo.record_kanji(kanji, source_id=src.id, lesson=src.lesson)
                log.info("recorded %d kanji from %s", n_kanji, src.original_name)

            # 2c) read readings/meaning/mnemonic + the compound table locked in the page bitmap via
            #     a multimodal LLM call, then MERGE into kanji (+ fill vocab). Runs for every image
            #     (cards), and for a PDF only when it actually contains kanji. Best-effort — a
            #     non-card page or model hiccup must not fail the ingest (vectors are already stored).
            kanji_in, kanji_out = 0, 0
            if src.mime_type in ALLOWED_IMAGE or (src.mime_type in ALLOWED_PDF and kanji):
                try:
                    # Download artifact from GCS for kanji extraction
                    gcs = GcsStorage()
                    artifact = await gcs.download(_gcs_key(src))
                    extraction, (kanji_in, kanji_out) = await extract_kanji_card(
                        artifact, mime=src.mime_type)
                    if extraction.kanji:
                        n_enriched = await content_repo.upsert_kanji_from_card(
                            extraction.kanji, source_id=src.id, lesson=src.lesson)
                        log.info("enriched %d kanji [%s] from %s", n_enriched,
                                 "".join(k.char for k in extraction.kanji), src.original_name)
                except Exception as e:  # noqa: BLE001 — enrichment is best-effort
                    log.warning("kanji-card extraction failed for %s: %s", src.original_name, e)

            total_in = embed_tokens + translate_in + kanji_in
            total_out = translate_out + kanji_out
            if total_in or total_out:
                settings = get_settings()
                meter_uid = await _meter_user_id(src, repo, settings)
                await QuotaService(session, settings).record_tokens(
                    meter_uid,
                    total_in,
                    total_out,
                    operation="material_ingest",
                    model=settings.gemini_model,
                    meta={"source_id": str(src.id)},
                )

            # 3) finalize
            src.status, src.chunk_count = "ready", indexed.total
            src.page_count, src.raw_parse_id = indexed.page_count, raw_id
            src.ingested_at = datetime.now(timezone.utc)
            await session.commit()
            await emit_source_status(src)
            log.info("ingest done: source=%s chunks=%d langs=%s cache_hit=%s",
                     src.id, indexed.total, [src.source_lang or "id", *src.translate_to], src.cache_hit)
    except Exception:
        raise
