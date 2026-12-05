"""Unit tests for merge-back stitching (doc 40) — pure, no vector store."""
from app.services.merge_back_service import stitch


def _chunk(idx, page, md, section=None, content_type="text", table_html=None):
    return {
        "chunk_index": idx, "page": page, "md": md,
        "section_path": section or [], "content_type": content_type,
        "table_html": table_html, "file_name": "Bab2.pdf",
    }


def test_stitch_orders_by_page_then_chunk_index():
    # Deliberately out of order in the input.
    payloads = [
        _chunk(2, 17, "## kosakata", section=["2. 言葉"]),
        _chunk(0, 16, "Bab 2"),
        _chunk(1, 16, "これは何ですか"),
    ]
    md, blocks = stitch(payloads)
    # Document order restored: page 16 (chunk 0,1) then page 17 (chunk 2).
    assert [b.chunk_index for b in blocks] == [0, 1, 2]
    assert md.index("Bab 2") < md.index("これは何ですか") < md.index("kosakata")
    assert "--- page 16 ---" in md and "--- page 17 ---" in md


def test_stitch_emits_section_heading_on_change():
    md, _ = stitch([
        _chunk(0, 1, "intro"),
        _chunk(1, 1, "| これ | ini |", section=["2. 言葉"], content_type="table"),
    ])
    assert "## 2. 言葉" in md


def test_stitch_skips_empty_md_but_keeps_block():
    md, blocks = stitch([_chunk(0, 1, ""), _chunk(1, 1, "real")])
    assert len(blocks) == 2          # both blocks preserved for the structural view
    assert "real" in md              # empty md not joined into the markdown


def test_stitch_handles_missing_page():
    md, blocks = stitch([_chunk(0, None, "a"), _chunk(1, 2, "b")])
    assert [b.chunk_index for b in blocks] == [0, 1]   # None page sorts first, deterministic
    assert "a" in md and "b" in md
