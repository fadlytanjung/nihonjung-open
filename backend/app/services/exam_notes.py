"""Notes on the choices of kanji and particle questions (spec 005, AC-005-19). Pure.

A note says why a choice is what it is, in both languages, and sits in the choice's
`JaText.meaning_*`: a wrong reading names its slip (from the distractor rules) or the word it
belongs to (vocab table); a look-alike spelling names the swapped kanji (kanji table); a particle
or grammar form says what it does (glossary in the repository). Nothing here calls a model. A
note already on a choice (written into the curated seed) is kept.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from app.schemas.exam import ExamItem, GlossEntry, JaText, KanjiRow, VocabRow
from app.services.exam_reading import align, has_kanji, kana_only, word
from app.services.exam_rules import slip_kind

Note = tuple[str, str]  # (Indonesian, English)

_NOT_THIS: Note = ("Bukan bacaan kata ini.", "Not this word's reading.")
_GRAMMAR_MONDAI = ("bunpou_1", "bunpou_3")


@dataclass(frozen=True)
class NotesContext:
    words_by_reading: Mapping[str, list[VocabRow]] = field(default_factory=dict)
    words_by_surface: Mapping[str, VocabRow] = field(default_factory=dict)
    kanji: Mapping[str, KanjiRow] = field(default_factory=dict)
    glossary: Mapping[str, GlossEntry] = field(default_factory=dict)


def notes_context(vocab: Iterable[VocabRow], kanji: Iterable[KanjiRow], glossary: Mapping[str, GlossEntry]) -> NotesContext:
    by_reading: dict[str, list[VocabRow]] = {}
    by_surface: dict[str, VocabRow] = {}
    for v in vocab:
        if v.surface not in by_surface:
            by_surface[v.surface] = v
        same = by_reading.setdefault(v.reading, [])
        if all(w.surface != v.surface for w in same):
            same.append(v)
    return NotesContext(by_reading, by_surface, {k.char: k for k in kanji}, dict(glossary))


def _words(rows: list[VocabRow], lang: str) -> str:
    parts = []
    for v in rows[:2]:
        gloss = v.gloss_id if lang == "id" else v.gloss_en
        parts.append(f"{align(v.surface, v.reading)} = {gloss}" if gloss else align(v.surface, v.reading))
    return "; ".join(parts)


def reading_note(key: str, option: str, ctx: NotesContext) -> Note:
    """Why `option` is not the reading `key` (漢字読み)."""
    words = ctx.words_by_reading.get(option)
    if words:
        return (f"Bacaan kata lain: {_words(words, 'id')}", f"Another word's reading: {_words(words, 'en')}")
    kind = slip_kind(key, option)
    return _slip_note(kind, *_diff(key, option)) if kind else _NOT_THIS


def _diff(key: str, option: str) -> tuple[str, str]:
    """(what the option has, what the key has) at the first kana where they part; "" for none."""
    i = next((k for k, (a, b) in enumerate(zip(key, option, strict=False)) if a != b), min(len(key), len(option)))
    got = option[i] if len(option) >= len(key) and i < len(option) else ""
    want = key[i] if len(key) >= len(option) and i < len(key) else ""
    return got, want


def _slip_note(kind: str, got: str, want: str) -> Note:
    """A slip named by the kana that slipped (AC-005-19)."""
    if kind == "voicing":
        return (f"Salah baca: {got} seharusnya {want} (tenten/maru).", f"Misreading: {got} should be {want} (voicing mark).")
    if kind == "small_kana":
        return (f"Salah baca: {got} seharusnya {want} kecil.", f"Misreading: {got} should be a small {want}.")
    if kind == "small_tsu":
        if got and want:
            return (f"Salah baca: {got} seharusnya っ kecil (bunyi ganda).", f"Misreading: {got} should be a small っ (double consonant).")
        if want:
            return ("Salah baca: っ kecil (bunyi ganda) hilang.", "Misreading: the small っ (double consonant) is missing.")
        return ("Salah baca: kata ini tanpa っ kecil.", "Misreading: this word has no small っ.")
    if want:
        return (f"Salah baca: bunyi panjang {want} hilang.", f"Misreading: the long vowel {want} is missing.")
    return (f"Salah baca: kata ini tanpa bunyi panjang {got}.", f"Misreading: this word has no long vowel {got}.")


def _kanji_label(c: str, ctx: NotesContext, lang: str) -> str:
    k = ctx.kanji.get(c)
    if k is None:
        return c
    reads = [r for r in (k.on_yomi[:1] + tuple(x.replace(".", "").strip("-") for x in k.kun_yomi[:1])) if r]
    meaning = k.meaning_id if lang == "id" else k.meaning_en
    label = f"{c} ({'・'.join(reads)})" if reads else c
    return f"{label} = {meaning}" if meaning else label


def look_alike_note(key: str, option: str, ctx: NotesContext) -> Note:
    """What `option` is when it swaps kanji of the spelling `key` (表記)."""
    if len(key) != len(option):
        return ("Bukan kata: kanji mirip bentuk.", "Not a word: look-alike kanji.")
    swaps = [(o, k) for o, k in zip(option, key, strict=True) if o != k]
    ids = [f"{_kanji_label(o, ctx, 'id')}, mirip {k}" if ctx.kanji.get(o) and ctx.kanji[o].meaning_id
           else f"{o} mirip {k}" for o, k in swaps]
    ens = [f"{_kanji_label(o, ctx, 'en')}, looks like {k}" if ctx.kanji.get(o) and ctx.kanji[o].meaning_en
           else f"{o} looks like {k}" for o, k in swaps]
    if len(swaps) == 1:
        return (f"Bukan kata: {ids[0]}.", f"Not a word: {ens[0]}.")
    return ("Bukan kata. " + " ".join(f"{x}." for x in ids), "Not a word. " + " ".join(f"{x}." for x in ens))


def _with(text: JaText, note: Note) -> JaText:
    return text.model_copy(update={"meaning_id": note[0], "meaning_en": note[1]})


def _choice(item: ExamItem, k: int, current: JaText | None, ctx: NotesContext) -> JaText | None:
    if current is not None and (current.meaning_id or current.meaning_en):
        return current                                            # a seed note wins
    opt, key = item.options[k], item.options[item.answer]
    if item.mondai == "moji_1":
        if k == item.answer or current is None:
            return current
        return _with(current, reading_note(key, opt, ctx))
    if item.mondai == "moji_2":
        if k == item.answer:
            return current
        other = ctx.words_by_surface.get(opt)
        if other is not None:
            gid, gen = other.gloss_id, other.gloss_en
            ruby = align(other.surface, other.reading)
            return _with(word(other.surface, other.reading),
                         (f"Kata lain: {ruby}" + (f" = {gid}" if gid else ""), f"Another word: {ruby}" + (f" = {gen}" if gen else "")))
        return JaText(ruby=opt, romaji=None, meaning_id=look_alike_note(key, opt, ctx)[0],
                      meaning_en=look_alike_note(key, opt, ctx)[1])
    if item.mondai in _GRAMMAR_MONDAI:
        entry = ctx.glossary.get(opt)
        if entry is None:
            return current
        base = current
        if base is None:
            base = word(opt, entry.reading) if entry.reading and has_kanji(opt) else kana_only(opt, particle=True)
        return _with(base, (entry.id, entry.en)) if base is not None else None
    return current


def annotate(item: ExamItem, ctx: NotesContext) -> ExamItem:
    """`item` with a note on every choice the rules or the data can explain (AC-005-19)."""
    r = item.reading
    if r is None or item.mondai not in ("moji_1", "moji_2", *_GRAMMAR_MONDAI):
        return item
    options = r.options or [None] * len(item.options)
    noted = [_choice(item, k, o, ctx) for k, o in enumerate(options)]
    if noted == options:
        return item
    return item.model_copy(update={"reading": r.model_copy(update={"options": noted})})
