"""Candidate lookup for the typing bar — spec 003. Pure: which readings to look up, how to rank."""
from app.services.ime_service import ImeRow, completion_prefixes, lookup_keys, rank


def test_ac003_2_lookup_keys_are_the_suffixes_longest_first():
    assert lookup_keys("わたしはがくせい")[:3] == ["わたしはがくせい", "たしはがくせい", "しはがくせい"]
    assert "がくせい" in lookup_keys("わたしはがくせい")


def test_ac003_8_single_kana_suffixes_are_not_looked_up():
    assert lookup_keys("がくせい")[-1] == "せい"  # never the bare "い"
    assert lookup_keys("ひ") == ["ひ"]  # …unless one kana is the whole query


def test_keys_are_hiragana_whatever_was_typed():
    assert lookup_keys("コーヒー")[0] == "こーひー"
    assert lookup_keys("  ") == []


def test_ac003_2_exact_matches_rank_longest_first_and_carry_replace():
    rows = [ImeRow("生", "せい"), ImeRow("学生", "がくせい")]
    out = rank("わたしはがくせい", rows, prefix_rows=[])
    assert [(c.surface, c.replace) for c in out] == [("学生", 4), ("生", 2)]


def test_ac003_4_prefix_completions_come_after_exact_matches():
    out = rank("がく", [ImeRow("学", "がく")], prefix_rows=[ImeRow("学生", "がくせい"), ImeRow("学校", "がっこう")])
    assert [(c.surface, c.replace) for c in out] == [("学", 2), ("学生", 2)]  # がっこう does not start with がく


def test_same_reading_offers_every_word_once():
    rows = [ImeRow("暑い", "あつい"), ImeRow("熱い", "あつい"), ImeRow("暑い", "あつい")]
    assert [c.surface for c in rank("あつい", rows, prefix_rows=[])] == ["暑い", "熱い"]


def test_pure_kana_rows_and_marked_readings():
    rows = [ImeRow("あつい", "あつい"), ImeRow("円い", "まる.い"), ImeRow("~人", "~にん")]
    assert rank("あつい", rows, prefix_rows=[]) == []  # nothing to convert
    assert [(c.surface, c.replace) for c in rank("まるい", rows, prefix_rows=[])] == [("円い", 3)]
    assert [(c.surface, c.replace) for c in rank("さんにん", rows, prefix_rows=[])] == [("人", 2)]


def test_katakana_library_readings_match_typed_hiragana():
    assert [c.surface for c in rank("えん", [ImeRow("円", "エン")], prefix_rows=[])] == ["円"]


def test_at_most_eight():
    rows = [ImeRow(f"語{i}", "ご") for i in range(20)]
    assert len(rank("ご", rows, prefix_rows=[])) == 8


def test_shorter_tail_matches_do_not_crowd_out_the_longest():
    rows = [ImeRow("学生", "がくせい")] + [ImeRow(k, "せい") for k in "星正世城晴"]
    out = rank("がくせい", rows, prefix_rows=[])
    assert out[0].surface == "学生" and len(out) == 4  # 学生 + three shorter tails


def test_ac003_4_completions_work_on_the_tail_of_a_sentence():
    out = rank("わたしはがくせ", [], prefix_rows=[ImeRow("学生", "がくせい"), ImeRow("癖", "くせ")])
    assert [(c.surface, c.replace) for c in out] == [("学生", 3)]


def test_completion_prefixes_need_three_kana_unless_they_are_the_whole_query():
    assert completion_prefixes("がく") == ["がく"]
    assert completion_prefixes("あがく") == ["あがく"]  # "がく" inside a longer run is too short
    assert completion_prefixes("わたしはがくせ")[-1] == "がくせ"
    assert completion_prefixes("あ") == []
