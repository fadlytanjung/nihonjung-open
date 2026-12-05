"""Chunk the IR into our ChunkPayload (ADR-014). Parser-agnostic: consumes only IR Blocks.

Groups blocks by heading section + a char budget; tables are atomic chunks. Emits
content-stable point ids (re-ingesting the same file+range overwrites in place), doc-order
prev/next links, and char offsets so passages can be merged back from the store.
"""
import uuid

from app.schemas.ir import ParsedDocument
from app.schemas.vector import ChunkPayload

CHUNK_NS = uuid.UUID("7b9d2c14-0000-4000-8000-000000000001")
MAX_CHARS = 1400


def chunk_point_id(key: str, lang: str, idx: int, text: str) -> str:
    # content-stable AND language-scoped: re-ingesting overwrites in place; id/en are distinct
    return str(uuid.uuid5(CHUNK_NS, f"{key}:{lang}:{idx}:{text}"))


def chunk_document(doc: ParsedDocument, *, source, lang: str = "id") -> list[tuple[str, ChunkPayload]]:
    raw_chunks: list[dict] = []
    buf: list = []  # list[Block]

    def flush():
        if not buf:
            return
        text = "\n".join(b.text for b in buf if b.text).strip()
        if not text:
            buf.clear()
            return
        first = buf[0]
        table = next((b for b in buf if b.type == "table"), None)
        raw_chunks.append({
            "text": text,
            "md": "\n\n".join(b.md or b.text for b in buf),
            "page": first.page,
            "section_path": list(first.section_path),
            "content_type": first.type if first.type in ("table", "heading") else "text",
            "block_types": sorted({b.type for b in buf}),
            "bbox": [bb.model_dump() for b in buf for bb in b.bbox],
            "table_html": table.table_html if table else None,
            "table_csv": table.table_csv if table else None,
        })
        buf.clear()

    for b in doc.blocks:
        if buf and b.section_path != buf[0].section_path:  # section change -> boundary
            flush()
        if b.type == "table":  # atomic
            flush()
            buf.append(b)
            flush()
            continue
        buf.append(b)
        if sum(len(x.text) for x in buf) >= MAX_CHARS:
            flush()
    flush()

    key = source.cache_key or str(source.id)
    ids = [chunk_point_id(key, lang, i, c["text"]) for i, c in enumerate(raw_chunks)]
    out: list[tuple[str, ChunkPayload]] = []
    offset = 0
    for i, c in enumerate(raw_chunks):
        char_start = offset
        offset += len(c["text"]) + 1
        out.append((ids[i], ChunkPayload(
            source_id=str(source.id), owner_id=str(source.owner_id), visibility=source.visibility,
            file_name=source.file_name, original_name=source.original_name, lesson=source.lesson,
            jlpt=source.jlpt, content_type=c["content_type"], block_types=c["block_types"],
            lang=lang, text=c["text"], md=c["md"],
            table_html=c["table_html"], table_csv=c["table_csv"], page=c["page"],
            section_path=c["section_path"], chunk_index=i,
            prev_chunk_id=ids[i - 1] if i > 0 else None,
            next_chunk_id=ids[i + 1] if i < len(raw_chunks) - 1 else None,
            char_start=char_start, char_end=offset - 1, bbox=c["bbox"], parser=doc.parser,
        )))
    return out
