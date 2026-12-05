"""The TTS particle-pronunciation heuristic (おなまえは → onamae WA, not ha)."""
from app.utils.japanese import to_spoken


def test_particle_ha_becomes_wa():
    # topic particle は before ？ / 。 / space → わ
    assert to_spoken("おなまえは？") == "おなまえわ？"
    assert to_spoken("わたしは がくせいです。") == "わたしわ がくせいです。"
    # greetings end in は read "wa" → correctly converted
    assert to_spoken("こんばんは。") == "こんばんわ。"


def test_word_internal_ha_is_left_alone():
    # は inside a word read "ha" must NOT change
    assert to_spoken("はい、そうです。") == "はい、そうです。"
    assert to_spoken("はなが すきです。") == "はなが すきです。"


def test_direction_particle_he_becomes_e():
    assert to_spoken("がっこうへ いきます。") == "がっこうえ いきます。"


def test_no_japanese_unchanged():
    assert to_spoken("No worries!") == "No worries!"
    assert to_spoken("") == ""
