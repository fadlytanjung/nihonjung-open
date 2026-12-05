"""KANJIDIC2 parsing (doc 21 §4 / scripts.load_kanjidic)."""
from scripts.load_kanjidic import parse_kanjidic

# A two-character document written for this test in the KANJIDIC2 XML layout (element names
# only; it is not an excerpt of the KANJIDIC2 file). 人 exercises the affix kun marker and the
# "first stroke_count wins" rule; 勉 exercises the okurigana dot and several English meanings.
XML = """<?xml version="1.0" encoding="UTF-8"?>
<kanjidic2>
  <character>
    <literal>人</literal>
    <misc><stroke_count>2</stroke_count><stroke_count>3</stroke_count></misc>
    <reading_meaning><rmgroup>
      <reading r_type="ja_on">ジン</reading>
      <reading r_type="ja_on">ニン</reading>
      <reading r_type="ja_kun">ひと</reading>
      <reading r_type="ja_kun">-り</reading>
      <meaning>person</meaning>
      <meaning m_lang="fr">personne</meaning>
    </rmgroup></reading_meaning>
  </character>
  <character>
    <literal>勉</literal>
    <misc><stroke_count>10</stroke_count></misc>
    <reading_meaning><rmgroup>
      <reading r_type="ja_on">ベン</reading>
      <reading r_type="ja_kun">つと.める</reading>
      <meaning>exertion</meaning>
      <meaning>effort</meaning>
    </rmgroup></reading_meaning>
  </character>
</kanjidic2>""".encode("utf-8")


def test_parses_readings_meaning_strokes():
    t = parse_kanjidic(XML)
    assert t["人"]["on_yomi"] == ["ジン", "ニン"]
    assert t["人"]["meaning_en"] == "person"  # first English, French ignored
    assert t["人"]["strokes"] == 2  # first stroke_count wins


def test_strips_affix_markers_keeps_okurigana_dot():
    t = parse_kanjidic(XML)
    assert t["人"]["kun_yomi"] == ["ひと", "り"]      # "-り" → "り"
    assert t["勉"]["kun_yomi"] == ["つと.める"]        # okurigana dot preserved


def test_only_english_meanings_used():
    t = parse_kanjidic(XML)
    assert t["勉"]["meaning_en"] == "exertion"  # first of multiple English meanings
