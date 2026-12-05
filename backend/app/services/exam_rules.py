"""Distractor rules for derived exam items (spec 005, AC-005-4). Pure — no I/O, no model.

漢字読み distractors are the reading with one plausible slip (dakuten, small っ, long vowel,
small ゃゅょ) — the mistakes the real N5 options are built from. 表記 distractors swap one
kanji for a look-alike. A derived item is kept only when three distinct distractors exist.
"""
import random
from collections.abc import Iterable, Sequence
from typing import TypeVar

T = TypeVar("T")

_DAKUTEN_GROUPS = (
    "かが", "きぎ", "くぐ", "けげ", "こご", "さざ", "しじ", "すず", "せぜ", "そぞ", "ただ", "てで", "とど",
    "はばぱ", "ひびぴ", "ふぶぷ", "へべぺ", "ほぼぽ",
)
_DAKUTEN = {c: [o for o in g if o != c] for g in _DAKUTEN_GROUPS for c in g}
_GEMINATE_BEFORE = set("かきくけこさしすせそたちつてとぱぴぷぺぽ")
_O_ROW = set("おこそとのほもよろをごぞどぼぽ")
_U_ROW = set("うくすつぬふむゆるぐずづぶぷ")
_E_ROW = set("えけせてねへめれげぜでべぺ")
_I_ROW = set("いきしちにひみりぎじびぴ")
_SMALL_BIG = {"ゃ": "や", "ゅ": "ゆ", "ょ": "よ"}
_SMALL = set("ゃゅょっ")

# Look-alike kanji. Every character maps to the others in its group.
_LOOK_ALIKE_GROUPS = (
    "人入八", "大犬太天夫", "木本休体末未", "日目白百自", "土士王", "千干", "午牛", "右石左古",
    "力刀万方", "円内丹", "学字子", "校交", "気汽", "間聞問門開", "読続", "語話", "先洗", "生年",
    "外夕多", "雨両", "長帳", "毎海母", "何荷河", "見貝買", "今会合", "東車", "書昼", "電雷", "前首",
    "後役", "新親", "小少", "上止", "口回四", "金全", "水氷永", "半羊", "早草", "名各", "出山",
    "来米", "男町田", "女安", "川州", "花化", "空究", "北比", "国図", "飲飯", "食良", "立位",
    "店広", "高京", "近遠", "友反", "父文", "足走", "手毛", "時持寺待",
)
_LOOK_ALIKE: dict[str, list[str]] = {}
for _g in _LOOK_ALIKE_GROUPS:
    for _c in _g:
        _LOOK_ALIKE.setdefault(_c, []).extend(o for o in _g if o != _c and o not in _LOOK_ALIKE.get(_c, []))

LOOK_ALIKE_CHARS: frozenset[str] = frozenset(_LOOK_ALIKE)  # kanji a 表記 distractor can use


def _is_hiragana(s: str) -> bool:
    return bool(s) and all("ぁ" <= ch <= "ゖ" for ch in s)


def _well_formed(s: str) -> bool:
    return (
        _is_hiragana(s)
        and s[0] not in _SMALL
        and s[-1] != "っ"
        and "っっ" not in s
        and not any(a in _SMALL and b in _SMALL for a, b in zip(s, s[1:], strict=False))
    )


def _tagged_variants(reading: str) -> list[tuple[str, str]]:
    """Every one-slip variant of `reading` with the slip that made it, in a stable order."""
    r = reading
    out: list[tuple[str, str]] = []
    for i, ch in enumerate(r):
        prev = r[i - 1] if i else ""
        for alt in _DAKUTEN.get(ch, []):                               # dakuten / handakuten
            out.append((r[:i] + alt + r[i + 1:], "voicing"))
        if ch == "っ":                                                  # small っ removed / undone
            out += [(r[:i] + r[i + 1:], "small_tsu"), (r[:i] + "く" + r[i + 1:], "small_tsu"),
                    (r[:i] + "つ" + r[i + 1:], "small_tsu")]
        if i and ch in _GEMINATE_BEFORE and prev not in _SMALL and prev not in "んあいうえおー":
            out.append((r[:i] + "っ" + r[i:], "small_tsu"))             # small っ inserted
        if i and ch == "う" and (prev in _O_ROW or prev in _U_ROW or prev in "ゅょ"):
            out.append((r[:i] + r[i + 1:], "long_vowel"))                # long vowel shortened
        if i and ch == "い" and (prev in _E_ROW or prev in _I_ROW):
            out.append((r[:i] + r[i + 1:], "long_vowel"))
        if i and ch == "お" and prev in _O_ROW:
            out.append((r[:i] + r[i + 1:], "long_vowel"))
        nxt = r[i + 1] if i + 1 < len(r) else ""
        inner = nxt != "" and ch not in "いうお"                          # never at the word end
        if inner and (ch in _O_ROW or ch in "ょゅ") and nxt not in ("う", "お"):
            out.append((r[:i + 1] + "う" + r[i + 1:], "long_vowel"))     # long vowel added
        if inner and ch in _I_ROW and nxt not in ("い", "ゃ", "ゅ", "ょ"):
            out.append((r[:i + 1] + "い" + r[i + 1:], "long_vowel"))
        if ch in _SMALL_BIG:                                            # small ゃゅょ ↔ big
            out.append((r[:i] + _SMALL_BIG[ch] + r[i + 1:], "small_kana"))
    return out


def reading_variants(reading: str) -> list[str]:
    """Readings one plausible slip away from `reading`, in a stable order, without the reading."""
    return _unique(v for v, _ in _tagged_variants(reading) if v != reading and _well_formed(v))


def slip_kind(reading: str, variant: str) -> str | None:
    """Which slip turns `reading` into `variant` (AC-005-19): voicing, small_tsu, long_vowel or
    small_kana; None when no single slip does (another word, or the reading itself)."""
    if variant == reading:
        return None
    return next((kind for v, kind in _tagged_variants(reading) if v == variant), None)


def written_variants(surface: str, reading: str, known: dict[str, set[str]]) -> list[str]:
    """`surface` with one kanji swapped for a look-alike. Drops any variant that is another
    known spelling of the same reading (会う/合う), because choosing it would not be wrong."""
    valid = known.get(reading, set())
    slots = [(i, _LOOK_ALIKE[ch]) for i, ch in enumerate(surface) if ch in _LOOK_ALIKE]
    out = [surface[:i] + alt + surface[i + 1:] for i, alts in slots for alt in alts]
    for a, (i, alts_i) in enumerate(slots):                              # then two swaps (牛役 for 午後)
        for j, alts_j in slots[a + 1:]:
            for x in alts_i:
                for y in alts_j:
                    chars = list(surface)
                    chars[i], chars[j] = x, y
                    out.append("".join(chars))
    return _unique(v for v in out if v != surface and v not in valid)


def seeded_shuffle(xs: Sequence[T], seed: str) -> list[T]:
    """A permutation of `xs` that depends only on `seed` (stable across runs and machines)."""
    out = list(xs)
    random.Random(f"exam:{seed}").shuffle(out)  # noqa: S311 — layout only, not security
    return out


def pick_distractors(answer: str, candidates: Iterable[str], *, seed: str, n: int = 3) -> list[str]:
    """`n` distinct candidates other than `answer`, chosen by `seed`; [] when there are fewer."""
    pool = _unique(c for c in candidates if c != answer)
    if len(pool) < n:
        return []
    return seeded_shuffle(pool, seed)[:n]


def reading_distractors(
    reading: str, *, pool: Sequence[str], exclude: set[str], seed: str
) -> list[str]:
    """Three wrong readings for a 漢字読み item: kana slips first; when there are fewer than three,
    the most similar readings of other words (same length, shared kana) fill the gap, as the real
    test mixes both. A word with no slip at all gives no item: random words make it too easy.
    `exclude` holds other valid readings of the same word. [] when three cannot be found."""
    bad = exclude | {reading}
    slips = [v for v in reading_variants(reading) if v not in bad]
    if not slips:
        return []
    picked = seeded_shuffle(slips, seed)[:3]
    if len(picked) < 3:
        others = _unique(
            p for p in pool if p not in bad and p not in picked and len(p) == len(reading) and _is_hiragana(p)
        )
        need = 3 - len(picked)
        ranked = sorted(others, key=lambda p: (-_similarity(reading, p), p))
        similar = [p for p in ranked if _similarity(reading, p) > 0][:_FILLER_SHORTLIST]
        if len(similar) < need:  # nothing alike: the least-bad strangers, still by rank
            similar += [p for p in ranked if p not in similar][: need - len(similar)]
        picked += seeded_shuffle(similar, f"{seed}:pool")[:need]
    return picked if len(picked) == 3 else []


_FILLER_SHORTLIST = 6


def _similarity(a: str, b: str) -> int:
    """Shared first kana counts most, then the last kana, then kana in the same place."""
    same_place = sum(x == y for x, y in zip(a, b, strict=False))
    return 3 * (a[:1] == b[:1]) + 2 * (a[-1:] == b[-1:]) + same_place


def _unique(xs: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out
