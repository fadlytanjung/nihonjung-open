"""hanzi-writer stroke-data fetch — public CDN, cached into our catalog (doc 45).

A thin async wrapper over the hanzi-writer-data CDN. Used by `KanjiStrokeService` to lazily fill
the `kanji_strokes` catalog on a cache miss: a glyph the CDN has is fetched once, stored, and
served from our DB thereafter (no runtime browser→CDN call). Best-effort — a 404 (the CDN lacks
the glyph, e.g. a Japanese kokuji) or any network error yields None, and the caller falls back to
a KanjiVG-seeded row or a 404.
"""
from __future__ import annotations

import logging
import urllib.parse

import httpx

log = logging.getLogger(__name__)

_CDN = "https://cdn.jsdelivr.net/npm/hanzi-writer-data@2.0"


async def fetch_stroke_data(char: str) -> dict | None:
    """Return the hanzi-writer character JSON (`{strokes, medians, radStrokes?}`) or None.

    None means "not available / fetch failed" — never raises, so a CDN gap or outage degrades to
    the catalog's other sources or a 404 rather than failing the request.
    """
    url = f"{_CDN}/{urllib.parse.quote(char)}.json"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        data = resp.json()
    except Exception:  # noqa: BLE001 — a CDN miss/outage degrades to None, never breaks the request
        log.warning("hanzi-writer fetch failed for %r", char, exc_info=True)
        return None
    if not isinstance(data, dict) or "strokes" not in data or "medians" not in data:
        return None
    return data
