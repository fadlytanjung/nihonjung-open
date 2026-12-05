"""KanjiVG → hanzi-writer stroke conversion (doc 45)."""
from scripts.kanjivg import kanjivg_to_hanzi, kanjivg_url

# Minimal KanjiVG-shaped SVG: a top horizontal stroke + a vertical downstroke, plus a stroke-number
# <text> label (which must NOT be counted as a stroke).
SVG = """<svg viewBox="0 0 109 109">
<g><path id="kvg:00001-s1" d="M 20 30 L 90 30"/>
<path id="kvg:00001-s2" d="M 54 20 L 54 95"/></g>
<g id="kvg:StrokeNumbers"><text x="10" y="30">1</text></g>
</svg>"""


def test_stroke_count_excludes_text_labels():
    data = kanjivg_to_hanzi(SVG)
    assert len(data["strokes"]) == 2  # the <text> stroke-number is not a stroke
    assert len(data["medians"]) == 2


def test_outlines_are_closed_fillable_paths():
    data = kanjivg_to_hanzi(SVG)
    assert all(s.startswith("M ") and s.endswith(" Z") for s in data["strokes"])


def test_horizontal_stroke_maps_to_y_up_top_band():
    data = kanjivg_to_hanzi(SVG)
    # KanjiVG y=30 (near top, y-down) → high y in hanzi-writer's y-up box: 1024*(109-30)/109 ≈ 742.
    ys = [p[1] for p in data["medians"][0]]
    assert all(700 < y < 800 for y in ys)


def test_coords_stay_within_padded_box():
    data = kanjivg_to_hanzi(SVG)
    for med in data["medians"]:
        for x, y in med:
            assert -50 <= x <= 1074
            assert -50 <= y <= 1074


def test_vertical_stroke_runs_top_to_bottom():
    data = kanjivg_to_hanzi(SVG)
    ys = [p[1] for p in data["medians"][1]]  # the vertical downstroke
    assert ys[0] > ys[-1]  # writing order: starts high (top), ends low (bottom) in y-up coords


def test_url_is_zero_padded_lowercase_hex():
    assert kanjivg_url("働").endswith("/050cd.svg")
    assert kanjivg_url("南").endswith("/05357.svg")


def test_empty_svg_raises():
    import pytest

    with pytest.raises(ValueError):
        kanjivg_to_hanzi("<svg viewBox='0 0 109 109'></svg>")
