"""Translator output rules — spec 002. Code decides whether a translation may be spoken."""
import pytest

from app.services.translator_rules import check_translation, clean_romaji


def test_ac002_4_a_good_translation_has_no_problems():
    assert check_translation("Berapa harganya?", "いくらですか。", source="id", target="ja") == []
    assert check_translation("いらっしゃいませ", "Selamat datang", source="ja", target="id") == []


@pytest.mark.parametrize("out", [None, "", "   "])
def test_ac002_4_nothing_is_a_problem(out):
    assert check_translation("Halo", out, source="id", target="ja")


def test_ac002_4_an_echo_is_a_problem():
    assert check_translation("Thanks a lot!", " thanks a lot! ", source="en", target="ja")


def test_ac002_2_japanese_target_needs_japanese_script():
    assert check_translation("Thanks", "Terima kasih", source="en", target="ja")
    # Latin proper nouns inside Japanese are fine.
    assert check_translation("Is there Wi-Fi?", "Wi-Fiはありますか。", source="en", target="ja") == []


def test_ac002_2_id_or_en_target_must_not_keep_japanese_script():
    assert check_translation("新宿駅です", "Ini 新宿駅", source="ja", target="id")
    assert check_translation("新宿駅です", "This is Shinjuku Station.", source="ja", target="en") == []


def test_ac002_6_romaji_only_accompanies_japanese_output():
    assert clean_romaji("Ikura desu ka", "ja") == "Ikura desu ka"
    assert clean_romaji("Selamat datang", "id") is None
    assert clean_romaji("  ", "ja") is None
    assert clean_romaji("いくら desu ka", "ja") is None  # not romaji — the client shows none
