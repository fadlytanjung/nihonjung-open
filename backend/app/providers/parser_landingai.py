"""Landing AI ADE adapter: native JSON <-> our IR (ADR-013).

A second `ParserProvider` alongside LlamaParse, selected by `PARSER_PROVIDER=landingai` — used
when the LlamaParse quota is exhausted. It changes ONLY this adapter: the IR, chunker, and
vector schema are untouched (the vector schema is ours, not the parser's).

ADE returns layout *chunks* (each with a `type`, `markdown`, and normalized `grounding.box`)
plus a per-page `splits` list and a `metadata` block. We map each chunk into an IR `Block`.
`to_ir` is the ONLY place that knows ADE's payload shape (the `<a id=…>` anchors and the
`<::…::>` figure/logo wrappers it embeds in markdown). Downstream sees only the IR.
Native sample: `data/raw/sample_landingai_parse.json`.
"""
import logging
import re

from landingai_ade import AsyncLandingAIADE

from app.models import Source
from app.schemas.ir import BBox, Block, ParsedDocument
from app.utils.japanese import has_japanese

log = logging.getLogger(__name__)

PARAMS_VERSION = 1
DEFAULT_MODEL = "dpt-2"

# ADE chunk type -> IR block type. Unknown types fall back to "paragraph".
TYPE_MAP = {
    "text": "paragraph", "paragraph": "paragraph", "caption": "paragraph",
    "list": "list", "list_item": "list",
    "title": "heading", "section_header": "heading", "heading": "heading",
    "table": "table",
    "figure": "image", "chart": "image", "image": "image", "picture": "image",
}
# noise we never embed: branding, running headers/footers, key-value/form furniture
SKIP_TYPES = {"logo", "page_header", "page_footer", "page_number", "marginalia",
              "key_value", "form", "checkbox"}
HEADING_LEVEL = {"title": 1, "section_header": 2, "heading": 2}

# ADE embeds these in the markdown of every chunk; strip them to recover plain text.
_ANCHOR = re.compile(r"<a\s+id=['\"][^'\"]*['\"]\s*>\s*</a>")          # <a id='uuid'></a>
_WRAP = re.compile(r"<::(.*?)::>", re.DOTALL)                          # <::figure/logo desc::>
_WRAP_LABEL = re.compile(r"^(?:transcription of the content|logo|chart|figure|image)\s*:\s*",
                         re.IGNORECASE)
_WRAP_TRAIL = re.compile(r"\s*:\s*(?:figure|chart|image|logo)\s*$", re.IGNORECASE)


class LandingAIError(RuntimeError):
    pass


def _unwrap(m: re.Match) -> str:
    inner = _WRAP_LABEL.sub("", m.group(1).strip())
    return _WRAP_TRAIL.sub("", inner).strip()


def _clean(md: str) -> str:
    s = _ANCHOR.sub("", md or "")
    s = _WRAP.sub(_unwrap, s)
    return s.strip()


def page_count_from_result(native: dict) -> int:
    meta = native.get("metadata") or {}
    if isinstance(meta.get("page_count"), int):
        return meta["page_count"]
    splits = native.get("splits")
    return len(splits) if isinstance(splits, list) else 0


class LandingAIProvider:
    name = "landingai"
    version: str | None

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL):
        if not api_key:
            raise LandingAIError("LANDING_AI_API_KEY is not set")
        self.model = model
        self.version = model
        self._client = AsyncLandingAIADE(apikey=api_key)

    def build_params(self, target_pages: str | None) -> dict:
        # artifact is pre-sliced upstream, so ADE always sees the whole (sliced) doc; the parser
        # name + model make this hash distinct from LlamaParse's, so switching = a clean cache miss.
        return {"_parser": self.name, "model": self.model, "_params_version": PARAMS_VERSION}

    async def parse(self, file_bytes: bytes, *, filename: str, mime: str, params: dict) -> tuple[dict, str]:
        resp = await self._client.parse(
            document=(filename, file_bytes, mime), model=self.model, split="page")
        native = resp.model_dump(mode="json")
        job_id = ((native.get("metadata") or {}).get("job_id")) or ""
        log.info("landingai parsed %s (job %s, %d pages)",
                 filename, job_id, page_count_from_result(native))
        return native, job_id

    def page_count(self, native: dict) -> int:
        return page_count_from_result(native)

    def to_ir(self, native: dict, *, source: Source, page_offset: int = 0) -> ParsedDocument:
        grounding = native.get("grounding") or {}
        section: list[str] = []
        blocks: list[Block] = []
        order = 0
        for ch in native.get("chunks") or []:
            itype = (ch.get("type") or "text").lower()
            if itype in SKIP_TYPES:
                continue
            text = _clean(ch.get("markdown") or "")
            if not text:
                continue
            btype = TYPE_MAP.get(itype, "paragraph")
            # ADE figure/chart chunks are often English auto-descriptions of artwork; keep one
            # only when it actually carries Japanese (e.g. a textbook figure with embedded kana).
            if btype == "image" and not has_japanese(text):
                continue
            level = HEADING_LEVEL.get(itype)
            if btype == "heading":
                section = section[: max(0, (level or 1) - 1)] + [text]
            blocks.append(Block(
                order=order, page=_page_no(ch, page_offset), type=btype, text=text,
                md=text, level=level, section_path=list(section),
                bbox=_bbox(ch, grounding, page_offset),
            ))
            order += 1
        return ParsedDocument(source_id=str(source.id), parser=self.name,
                              parser_version=self.version,
                              page_count=page_count_from_result(native), blocks=blocks)


def _page_no(chunk: dict, page_offset: int) -> int | None:
    raw = (chunk.get("grounding") or {}).get("page")
    if not isinstance(raw, int):
        return None
    return raw + 1 + page_offset  # ADE pages are 0-based; restore 1-based + original offset


def _bbox(chunk: dict, grounding: dict, page_offset: int) -> list[BBox]:
    box = (chunk.get("grounding") or {}).get("box")
    if not isinstance(box, dict):
        return []
    left, top = box.get("left"), box.get("top")
    right, bottom = box.get("right"), box.get("bottom")
    if left is None or top is None or right is None or bottom is None:
        return []
    g = grounding.get(chunk.get("id")) if isinstance(grounding, dict) else None
    return [BBox(
        page=_page_no(chunk, page_offset), x=left, y=top,
        w=right - left, h=bottom - top, label=(chunk.get("type") or None),
        confidence=(g.get("confidence") if isinstance(g, dict) else None),
    )]
