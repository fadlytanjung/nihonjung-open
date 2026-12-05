"""Seed the `kana` master table with hiragana + katakana (gojūon + dakuten/handakuten + yōon).

Canonical, finite reference data — generated deterministically, never parsed or LLM-produced.
Katakana is derived from hiragana by the fixed +0x60 codepoint offset (あ U+3042 -> ア U+30A2),
which holds for every standard kana including small ゃゅょ and ん/を. Idempotent: re-running
upserts the same rows.

Run:  make seed-kana   (or)   uv run python -m scripts.seed_kana
"""
import asyncio

from sqlalchemy.dialects.postgresql import insert

from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Kana

# (char, romaji) per gojūon row — hiragana only; katakana derived below.
_GOJUON: dict[str, list[tuple[str, str]]] = {
    "a": [("あ", "a"), ("い", "i"), ("う", "u"), ("え", "e"), ("お", "o")],
    "k": [("か", "ka"), ("き", "ki"), ("く", "ku"), ("け", "ke"), ("こ", "ko")],
    "s": [("さ", "sa"), ("し", "shi"), ("す", "su"), ("せ", "se"), ("そ", "so")],
    "t": [("た", "ta"), ("ち", "chi"), ("つ", "tsu"), ("て", "te"), ("と", "to")],
    "n": [("な", "na"), ("に", "ni"), ("ぬ", "nu"), ("ね", "ne"), ("の", "no")],
    "h": [("は", "ha"), ("ひ", "hi"), ("ふ", "fu"), ("へ", "he"), ("ほ", "ho")],
    "m": [("ま", "ma"), ("み", "mi"), ("む", "mu"), ("め", "me"), ("も", "mo")],
    "y": [("や", "ya"), ("ゆ", "yu"), ("よ", "yo")],
    "r": [("ら", "ra"), ("り", "ri"), ("る", "ru"), ("れ", "re"), ("ろ", "ro")],
    "w": [("わ", "wa"), ("を", "wo")],
    "nn": [("ん", "n")],
}
_DAKUTEN: dict[str, list[tuple[str, str]]] = {
    "g": [("が", "ga"), ("ぎ", "gi"), ("ぐ", "gu"), ("げ", "ge"), ("ご", "go")],
    "z": [("ざ", "za"), ("じ", "ji"), ("ず", "zu"), ("ぜ", "ze"), ("ぞ", "zo")],
    "d": [("だ", "da"), ("ぢ", "ji"), ("づ", "zu"), ("で", "de"), ("ど", "do")],
    "b": [("ば", "ba"), ("び", "bi"), ("ぶ", "bu"), ("べ", "be"), ("ぼ", "bo")],
}
_HANDAKUTEN: dict[str, list[tuple[str, str]]] = {
    "p": [("ぱ", "pa"), ("ぴ", "pi"), ("ぷ", "pu"), ("ぺ", "pe"), ("ぽ", "po")],
}
_YOON: dict[str, list[tuple[str, str]]] = {
    "k": [("きゃ", "kya"), ("きゅ", "kyu"), ("きょ", "kyo")],
    "s": [("しゃ", "sha"), ("しゅ", "shu"), ("しょ", "sho")],
    "t": [("ちゃ", "cha"), ("ちゅ", "chu"), ("ちょ", "cho")],
    "n": [("にゃ", "nya"), ("にゅ", "nyu"), ("にょ", "nyo")],
    "h": [("ひゃ", "hya"), ("ひゅ", "hyu"), ("ひょ", "hyo")],
    "m": [("みゃ", "mya"), ("みゅ", "myu"), ("みょ", "myo")],
    "r": [("りゃ", "rya"), ("りゅ", "ryu"), ("りょ", "ryo")],
    "g": [("ぎゃ", "gya"), ("ぎゅ", "gyu"), ("ぎょ", "gyo")],
    "z": [("じゃ", "ja"), ("じゅ", "ju"), ("じょ", "jo")],
    "b": [("びゃ", "bya"), ("びゅ", "byu"), ("びょ", "byo")],
    "p": [("ぴゃ", "pya"), ("ぴゅ", "pyu"), ("ぴょ", "pyo")],
}
_GROUPS = [("gojuon", _GOJUON), ("dakuten", _DAKUTEN),
           ("handakuten", _HANDAKUTEN), ("yoon", _YOON)]


def _to_katakana(s: str) -> str:
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s)


def build_rows() -> list[dict]:
    rows: list[dict] = []
    order = 0
    for kind in ("hiragana", "katakana"):
        for kana_type, groups in _GROUPS:
            for row_label, pairs in groups.items():
                for hira_char, romaji in pairs:
                    char = hira_char if kind == "hiragana" else _to_katakana(hira_char)
                    rows.append(dict(char=char, kind=kind, romaji=romaji,
                                     row=row_label, type=kana_type, sort_order=order))
                    order += 1
    return rows


async def main() -> None:
    rows = build_rows()
    init_engine()
    async with session_scope() as session:
        stmt = insert(Kana).values(rows)
        await session.execute(stmt.on_conflict_do_update(
            index_elements=["char"],
            set_={"kind": stmt.excluded.kind, "romaji": stmt.excluded.romaji,
                  "row": stmt.excluded.row, "type": stmt.excluded.type,
                  "sort_order": stmt.excluded.sort_order}))
        await session.commit()
    await dispose_engine()
    h = sum(1 for r in rows if r["kind"] == "hiragana")
    print(f"seeded {len(rows)} kana ({h} hiragana + {len(rows) - h} katakana)")


if __name__ == "__main__":
    asyncio.run(main())
