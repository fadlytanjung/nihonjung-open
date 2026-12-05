"""Parser provider interface (ADR-013).

A parser does two things: (1) turn raw bytes into its **native** JSON (which we cache as-is in
`raw_parses`), and (2) **map** that native JSON into our parser-agnostic IR
([`schemas/ir.py`]). Everything downstream consumes only the IR, so a new parser = a new
adapter implementing this Protocol — the IR, chunker, and vector schema never change.
"""
from typing import Protocol

from app.models import Source
from app.schemas.ir import ParsedDocument


class ParserProvider(Protocol):
    name: str
    version: str | None

    def build_params(self, target_pages: str | None) -> dict:
        """Parser options; a hash of these is part of the dev cache key."""
        ...

    async def parse(self, file_bytes: bytes, *, filename: str, mime: str, params: dict) -> tuple[dict, str]:
        """Return (native_json, job_id). native_json is stored verbatim in raw_parses."""
        ...

    def page_count(self, native: dict) -> int:
        """Number of pages in the native result (read before to_ir, for the raw_parses row)."""
        ...

    def to_ir(self, native: dict, *, source: Source, page_offset: int = 0) -> ParsedDocument:
        """Map this parser's native JSON into our IR."""
        ...
