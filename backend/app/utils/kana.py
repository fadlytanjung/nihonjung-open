"""Kana ↔ romaji, pure and dependency-free (spec 005, AC-005-15).

Wapuro-style Hepburn, as the exercise data writes it: long vowels are spelled out (benkyou, oosaka,
koohii), っ doubles the next consonant (っち → tch), ん before a vowel or y is written n'. The
reverse direction turns a token's romaji back into hiragana so the kana in the token can anchor
the reading of its kanji; it accepts macrons (ō → ou) and ignores spaces, hyphens and
apostrophes. Sentence romaji with particles spelled as spoken needs word classes, so whole
sentences come from the data, not from here.
"""
from app.utils.japanese import to_hiragana

_BASE: dict[str, str] = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o",
    "か": "ka", "き": "ki", "く": "ku", "け": "ke", "こ": "ko",
    "が": "ga", "ぎ": "gi", "ぐ": "gu", "げ": "ge", "ご": "go",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so",
    "ざ": "za", "じ": "ji", "ず": "zu", "ぜ": "ze", "ぞ": "zo",
    "た": "ta", "ち": "chi", "つ": "tsu", "て": "te", "と": "to",
    "だ": "da", "ぢ": "ji", "づ": "zu", "で": "de", "ど": "do",
    "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
    "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho",
    "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po",
    "ま": "ma", "み": "mi", "む": "mu", "め": "me", "も": "mo",
    "や": "ya", "ゆ": "yu", "よ": "yo",
    "ら": "ra", "り": "ri", "る": "ru", "れ": "re", "ろ": "ro",
    "わ": "wa", "を": "o", "ん": "n", "ゔ": "vu",
    "ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o",
}
_YOON_STEM = {"き": "k", "ぎ": "g", "し": "sh", "じ": "j", "ち": "ch", "ぢ": "j", "に": "n",
              "ひ": "h", "び": "b", "ぴ": "p", "み": "m", "り": "r"}
_COMBO: dict[str, str] = {
    **{k + small: (stem + vowel if stem in ("sh", "ch", "j") else stem + "y" + vowel)
       for k, stem in _YOON_STEM.items() for small, vowel in (("ゃ", "a"), ("ゅ", "u"), ("ょ", "o"))},
    # loanword sounds (katakana is read through to_hiragana first)
    "ふぁ": "fa", "ふぃ": "fi", "ふぇ": "fe", "ふぉ": "fo", "てぃ": "ti", "でぃ": "di",
    "とぅ": "tu", "どぅ": "du", "うぃ": "wi", "うぇ": "we", "うぉ": "wo",
    "しぇ": "she", "じぇ": "je", "ちぇ": "che", "ゔぁ": "va", "ゔぃ": "vi", "ゔぇ": "ve", "ゔぉ": "vo",
}
_PUNCT = {"。": ".", "、": ",", "？": "?", "！": "!", "　": " ", "・": " ", "「": '"', "」": '"'}
_PARTICLE = {"は": "wa", "へ": "e", "を": "o"}
_VOWELS = "aeiou"


def _syllable(hira: str, i: int) -> tuple[str, int] | None:
    """(romaji, length) of the kana syllable at `i`, or None when `i` is not a kana syllable."""
    pair = hira[i:i + 2]
    if pair in _COMBO:
        return _COMBO[pair], 2
    ch = hira[i:i + 1]
    return (_BASE[ch], 1) if ch in _BASE else None


def kana_to_romaji(text: str, *, particle: bool = False) -> str:
    """Romaji for kana text. `particle=True` reads a lone は/へ/を as spoken (wa/e/o)."""
    hira = to_hiragana(text or "")
    if particle and hira in _PARTICLE:
        return _PARTICLE[hira]
    out: list[str] = []
    i = 0
    while i < len(hira):
        ch = hira[i]
        if ch == "っ":
            nxt = _syllable(hira, i + 1)
            if nxt is not None:
                out.append("t" if nxt[0].startswith("ch") else nxt[0][0])
            i += 1
            continue
        if ch == "ー":
            last = next((c for c in reversed("".join(out)) if c in _VOWELS), "")
            out.append(last)
            i += 1
            continue
        syl = _syllable(hira, i)
        if syl is None:
            out.append(_PUNCT.get(ch, ch))
            i += 1
            continue
        roma, size = syl
        if ch == "ん":
            nxt = _syllable(hira, i + 1)
            if nxt is not None and (nxt[0][0] in _VOWELS or nxt[0][0] == "y"):
                roma = "n'"
        out.append(roma)
        i += size
    return "".join(out)


# romaji → hiragana: the canonical kana for each spelling (じ not ぢ, ず not づ, お not を)
_REVERSE: dict[str, str] = {}
for _k, _r in [*_BASE.items(), *_COMBO.items()]:
    if _k in ("ぢ", "づ", "を", "ん") or _k in "ぁぃぅぇぉ":
        continue
    _REVERSE.setdefault(_r, _k)
_MACRON = str.maketrans({"ā": "aa", "ī": "ii", "ū": "uu", "ē": "ee", "ō": "ou"})


def romaji_to_hiragana(romaji: str) -> str | None:
    """Hiragana for a romaji word or phrase (spaces, hyphens and apostrophes dropped), or None
    when it is not romanised Japanese."""
    s = "".join(c for c in (romaji or "").lower().translate(_MACRON) if c not in " -‐")
    if not s.replace("'", ""):
        return None
    out: list[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "'":
            i += 1
            continue
        if c == "n" and (i + 1 == len(s) or s[i + 1] not in _VOWELS + "y"):
            out.append("ん")
            i += 1
            continue
        if s.startswith("tch", i):
            out.append("っ")
            i += 1
            continue
        if i + 1 < len(s) and c == s[i + 1] and c not in _VOWELS and c != "n":
            out.append("っ")
            i += 1
            continue
        if i + 1 == len(s) and c in "kstp":  # a word cut right after a small っ (降っ → "fut")
            out.append("っ")
            i += 1
            continue
        for size in (3, 2, 1):
            if s[i:i + size] in _REVERSE:
                out.append(_REVERSE[s[i:i + size]])
                i += size
                break
        else:
            return None
    return "".join(out)
