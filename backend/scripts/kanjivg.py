"""KanjiVG → hanzi-writer stroke-data conversion (doc 45).

KanjiVG ships one SVG per glyph (109×109 viewBox, y-down, brush *centerlines*). hanzi-writer wants,
per stroke, a filled *outline* path plus centerline *median* points, in a ~1024 y-up box. We:
  1. flatten each KanjiVG stroke path to a polyline (its centerline),
  2. transform KanjiVG(109, y-down) → hanzi-writer(1024, y-up),
  3. sample the centerline → `medians[i]` (drives the writer's animation + reveal mask),
  4. buffer the centerline by a fixed half-width → the filled `strokes[i]` outline.

Radical strokes aren't derived (our writer paints one pen colour), so `radStrokes` is omitted.

Dev-only tooling: needs `svgpathtools` + `shapely` (the `dev` dependency group); never imported by
the running app.
"""
from __future__ import annotations

import re

from shapely.geometry import LineString
from svgpathtools import parse_path

_KVG = 109.0                 # KanjiVG viewBox is "0 0 109 109"
_BOX = 1024.0                # hanzi-writer data box
_SCALE = _BOX / _KVG
_PATH_D = re.compile(r'<path[^>]*\bd="([^"]+)"')

DEFAULT_HALF_WIDTH = 58.0    # stroke half-width in the 1024 box (~116 wide, near MMH strokes)
DEFAULT_SIMPLIFY = 2.0       # Douglas-Peucker tolerance to trim buffered-outline vertices


def _tx(pt: complex) -> tuple[float, float]:
    """KanjiVG point (y-down) → hanzi-writer data point (y-up)."""
    return (pt.real * _SCALE, _SCALE * (_KVG - pt.imag))


def _flatten(d: str, *, step: float = 6.0) -> list[tuple[float, float]]:
    """Sample a stroke path's centerline to a polyline (points in hanzi-writer space)."""
    path = parse_path(d)
    length = path.length()
    if length == 0:
        return [_tx(path.point(0.0))]
    n = max(2, min(400, int(length / (step / _SCALE))))
    out: list[tuple[float, float]] = []
    for i in range(n + 1):
        t = 0.0 if i == 0 else 1.0 if i == n else path.ilength(length * i / n)
        out.append(_tx(path.point(t)))
    return out


def _median(points: list[tuple[float, float]], *, n: int = 12) -> list[list[int]]:
    """Down-sample a centerline polyline to ~n integer points, dropping repeats."""
    if len(points) > n:
        points = [points[round(i * (len(points) - 1) / n)] for i in range(n + 1)]
    rounded = [[round(x), round(y)] for x, y in points]
    deduped = [rounded[0]]
    for p in rounded[1:]:
        if p != deduped[-1]:
            deduped.append(p)
    return deduped


def _outline(points: list[tuple[float, float]], *, half_width: float, simplify_tol: float) -> str:
    """Buffer a centerline into a closed, fillable stroke outline → an SVG path `d` string."""
    shape = LineString(points).buffer(half_width, cap_style="round", join_style="round")
    if simplify_tol:
        shape = shape.simplify(simplify_tol, preserve_topology=True)
    poly = max(shape.geoms, key=lambda g: g.area) if shape.geom_type == "MultiPolygon" else shape
    coords = list(poly.exterior.coords)
    return "M " + " L ".join(f"{round(x)} {round(y)}" for x, y in coords) + " Z"


def kanjivg_to_hanzi(
    svg: str,
    *,
    half_width: float = DEFAULT_HALF_WIDTH,
    simplify_tol: float = DEFAULT_SIMPLIFY,
) -> dict:
    """Convert one KanjiVG SVG to hanzi-writer `{strokes, medians}`. Raises ValueError if the SVG
    has no stroke paths."""
    strokes: list[str] = []
    medians: list[list[list[int]]] = []
    for d in _PATH_D.findall(svg):
        pts = _flatten(d)
        medians.append(_median(pts))
        strokes.append(_outline(pts, half_width=half_width, simplify_tol=simplify_tol))
    if not strokes:
        raise ValueError("no stroke paths found in SVG")
    return {"strokes": strokes, "medians": medians}


def kanjivg_url(char: str) -> str:
    """jsdelivr URL for a glyph's KanjiVG SVG (filename = zero-padded lowercase hex codepoint)."""
    return f"https://cdn.jsdelivr.net/gh/KanjiVG/kanjivg@master/kanji/{ord(char):05x}.svg"
