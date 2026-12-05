"""LlamaParse adapter: native JSON <-> our IR.

REST flow: POST /api/v1/parsing/upload -> poll /job/{id} -> GET /job/{id}/result/json.
Docs: https://developers.llamaindex.ai/llamaparse/parse/getting_started/

The `to_ir` method is the ONLY place that knows LlamaParse's payload shape (it tolerates
variants: `bbox` list vs `bBox` object, `level` vs `lvl`). Downstream sees only the IR.
"""
import asyncio
import logging
import re

import httpx

from app.models import Source
from app.schemas.ir import BBox, Block, ParsedDocument

log = logging.getLogger(__name__)

PARAMS_VERSION = 1
DEFAULT_PARAMS = {"parse_mode": "parse_page_with_agent", "result_type": "json"}
SKIP_TYPES = {"header", "footer", "page_number"}
# normalize LlamaParse item types -> IR block types
TYPE_MAP = {"text": "paragraph", "heading": "heading", "list": "list",
            "table": "table", "image": "image"}
_STRIP = re.compile(r"</?mark>|</?u>|</?sub>|==")


class LlamaParseError(RuntimeError):
    pass


def _clean(s: str) -> str:
    return _STRIP.sub("", s or "").strip()


def pages_from_result(native: dict) -> list[dict]:
    if isinstance(native.get("pages"), list):
        return native["pages"]
    items = native.get("items")
    if isinstance(items, dict) and isinstance(items.get("pages"), list):
        return items["pages"]
    return []


class LlamaParseProvider:
    name = "llamaparse"
    version: str | None

    def __init__(self, api_key: str, base_url: str):
        self.base = base_url.rstrip("/")
        self.version = DEFAULT_PARAMS["parse_mode"]
        self.headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}

    def build_params(self, target_pages: str | None) -> dict:
        params = dict(DEFAULT_PARAMS, _params_version=PARAMS_VERSION)
        if target_pages:
            params["target_pages"] = target_pages
        return params

    async def parse(self, file_bytes: bytes, *, filename: str, mime: str, params: dict,
                    poll_interval: float = 3.0, timeout_s: float = 600.0) -> tuple[dict, str]:
        upload = {k: str(v) for k, v in params.items() if not k.startswith("_")}
        async with httpx.AsyncClient(timeout=120.0) as client:
            r = await client.post(f"{self.base}/api/v1/parsing/upload", headers=self.headers,
                                  files={"file": (filename, file_bytes, mime)}, data=upload)
            if r.status_code >= 300:
                raise LlamaParseError(f"upload failed {r.status_code}: {r.text[:300]}")
            job_id = r.json()["id"]
            log.info("llamaparse job %s submitted (%s)", job_id, filename)

            waited = 0.0
            while True:
                s = await client.get(f"{self.base}/api/v1/parsing/job/{job_id}", headers=self.headers)
                status = s.json().get("status", "").upper()
                if status in ("SUCCESS", "PARTIAL_SUCCESS"):
                    break
                if status in ("ERROR", "FAILED", "CANCELLED"):
                    raise LlamaParseError(f"job {job_id} status={status}")
                if waited >= timeout_s:
                    raise LlamaParseError(f"job {job_id} timed out after {timeout_s}s")
                await asyncio.sleep(poll_interval)
                waited += poll_interval

            res = await client.get(f"{self.base}/api/v1/parsing/job/{job_id}/result/json", headers=self.headers)
            if res.status_code >= 300:
                raise LlamaParseError(f"result fetch failed {res.status_code}: {res.text[:300]}")
            return res.json(), job_id

    def page_count(self, native: dict) -> int:
        return len(pages_from_result(native))

    def to_ir(self, native: dict, *, source: Source, page_offset: int = 0) -> ParsedDocument:
        pages = pages_from_result(native)
        section: list[str] = []
        blocks: list[Block] = []
        order = 0
        for page in pages:
            raw_no = page.get("page") or page.get("page_number")
            page_no = (raw_no + page_offset) if isinstance(raw_no, int) else raw_no
            items = page.get("items")
            if not items:  # no structured items -> one paragraph from the page md/text
                txt = _clean(page.get("md") or page.get("text") or "")
                items = [{"type": "text", "md": txt, "value": txt}] if txt else []
            for it in items:
                itype = (it.get("type") or "text").lower()
                if itype in SKIP_TYPES:
                    continue
                text = _clean(it.get("value") or it.get("md") or it.get("text") or "")
                if not text:
                    continue
                btype = TYPE_MAP.get(itype, "paragraph")
                level = it.get("level") or it.get("lvl")
                if btype == "heading":
                    section = section[: max(0, (level or 1) - 1)] + [text]
                blocks.append(Block(
                    order=order, page=page_no, type=btype, text=text,
                    md=_clean(it.get("md") or "") or text, level=level,
                    section_path=list(section), bbox=_bboxes(it, page_no),
                    table_html=it.get("html"), table_csv=it.get("csv"),
                ))
                order += 1
        return ParsedDocument(source_id=str(source.id), parser=self.name,
                              parser_version=self.version, page_count=len(pages), blocks=blocks)


def _bboxes(item: dict, page_no) -> list[BBox]:
    raw = item.get("bbox") or item.get("bBox")
    boxes = raw if isinstance(raw, list) else ([raw] if isinstance(raw, dict) else [])
    return [
        BBox(page=page_no, x=b.get("x"), y=b.get("y"), w=b.get("w"), h=b.get("h"),
             label=b.get("label"), confidence=b.get("confidence"))
        for b in boxes if isinstance(b, dict)
    ]
