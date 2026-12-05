"""The exam bank (spec 005, AC-005-4). Pure — the repository hands in rows, this builds items.

Three sources, never invented at request time:
1. curated set A (`app/data/exam/n5_set_a.json`);
2. `vocab` of N5 sources → 漢字読み (moji_1) and 表記 (moji_2) with rule-made distractors;
3. N5 `exercises` → `mcq`/`fill_blank` grammar as 文法形式 (bunpou_1), `build_sentence` as
   文の組み立て (bunpou_2).

Every item's options are shuffled once, by its id, so an item looks the same in every session.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.schemas.exam import (
    AudioOut,
    Build,
    CuratedSet,
    ExamItem,
    ExerciseRow,
    ItemFeedback,
    ItemOut,
    ItemReading,
    JaText,
    ScriptLine,
    VocabRow,
)
from app.services.exam_layout import MONDAI, MONDAI_BY_ID, SECTION_BY_ID, mondai_of_section
from app.services.exam_notes import NotesContext, annotate
from app.services.exam_reading import (
    align,
    has_kanji,
    kana_only,
    sentence_romaji,
    spell,
    token_readings,
    word,
)
from app.services.exam_rules import (
    pick_distractors,
    reading_distractors,
    seeded_shuffle,
    written_variants,
)
from app.utils.kana import kana_to_romaji

PRACTICE_SECTION_SIZE = 15
PRACTICE_MONDAI_SIZE = 10

_KANJI = re.compile(r"[一-鿿々]")
_SURFACE = re.compile(r"^[一-鿿々ぁ-ゖ]{1,6}$")
_READING = re.compile(r"^[ぁ-ゖ]{1,10}$")
_PUNCT = re.compile(r"^[。、？！?!.,]+$")
_SPACING = re.compile(r"[\s　。、？！?!.,]")
_SPOKEN_NUMBER = ("いち", "に", "さん", "よん")


@dataclass
class Bank:
    set_version: str
    pools: dict[str, list[ExamItem]] = field(default_factory=dict)
    by_id: dict[str, ExamItem] = field(default_factory=dict)


# ── derived from vocab ───────────────────────────────────────────────────────────────────────
def derive_vocab_items(rows: Iterable[VocabRow]) -> list[ExamItem]:
    usable = [
        r for r in rows
        if _SURFACE.match(r.surface) and _KANJI.search(r.surface) and _READING.match(r.reading)
    ]
    readings_of: dict[str, set[str]] = defaultdict(set)
    surfaces_of: dict[str, set[str]] = defaultdict(set)
    for r in usable:
        readings_of[r.surface].add(r.reading)
        surfaces_of[r.reading].add(r.surface)
    pool = sorted({r.reading for r in usable})
    out: list[ExamItem] = []
    seen: set[tuple[str, str]] = set()
    for r in usable:
        if (r.surface, r.reading) in seen:
            continue
        seen.add((r.surface, r.reading))
        ruby, roma = align(r.surface, r.reading), kana_to_romaji(r.reading)
        gloss_id = f" = {r.gloss_id}" if r.gloss_id else ""
        gloss_en = f" = {r.gloss_en}" if r.gloss_en else ""
        yomi_id = f"v:{r.id}:yomi"
        wrong = reading_distractors(
            r.reading, pool=pool, exclude=readings_of[r.surface] - {r.reading}, seed=yomi_id
        )
        if wrong:
            options = [r.reading, *wrong]
            out.append(ExamItem(
                id=yomi_id, mondai="moji_1", source="vocab", prompt=f"[[{r.surface}]]",
                options=options, answer=0,
                explanation=f"{ruby} ({roma}){gloss_id}. Pilihan lain adalah salah baca "
                            "(tenten, っ kecil, bunyi panjang) atau bacaan kata lain.",
                explanation_en=f"{ruby} ({roma}){gloss_en}. The other choices are misreadings "
                               "(voicing marks, small っ, long vowels) or readings of other words.",
                reading=ItemReading(prompt=_meant(word(r.surface, r.reading, underline=True), r),
                                    options=[_meant(kana_only(o), r) if k == 0 else kana_only(o)
                                             for k, o in enumerate(options)]),
            ))
        hyouki_id = f"v:{r.id}:hyouki"
        written = pick_distractors(r.surface, written_variants(r.surface, r.reading, surfaces_of), seed=hyouki_id)
        if written:
            out.append(ExamItem(
                id=hyouki_id, mondai="moji_2", source="vocab", prompt=f"[[{r.reading}]]",
                options=[r.surface, *written], answer=0,
                explanation=f"{r.reading} ({roma}) ditulis {ruby}{gloss_id}. "
                            "Pilihan lain memakai kanji yang mirip bentuknya.",
                explanation_en=f"{r.reading} ({roma}) is written {ruby}{gloss_en}. "
                               "The other choices use kanji that look alike.",
                reading=ItemReading(prompt=_meant(kana_only(r.reading, underline=True), r),
                                    options=[_meant(word(r.surface, r.reading), r), *([None] * len(written))]),
            ))
    return out


# ── mapped from exercises ────────────────────────────────────────────────────────────────────
def _meant(text: JaText | None, row: VocabRow) -> JaText | None:
    """A vocab text with the row's own meaning in both languages (AC-005-17)."""
    if text is None:
        return None
    return text.model_copy(update={"meaning_id": row.gloss_id or None, "meaning_en": row.gloss_en or None})


def map_exercise_items(rows: Iterable[ExerciseRow]) -> list[ExamItem]:
    out: list[ExamItem] = []
    for row in rows:
        try:
            item = _map_one(row)
        except (KeyError, IndexError, TypeError, ValueError, ValidationError):
            item = None  # malformed rows are dropped, never shown
        if item is not None:
            out.append(item)
    return out


def _explanations(row: ExerciseRow, first: list[str]) -> tuple[str, str]:
    """(Indonesian, English) explanation of a mapped exercise: what `first` says and the row's own
    English note (AC-005-14). The sentence's meaning sits under the complete sentence (AC-005-17)."""
    en_lines = first + [x for x in (row.explanation_en,) if x]
    return ("\n".join(first) or "Lihat kalimat lengkap dan artinya di atas.",
            "\n".join(en_lines) or "See the complete sentence and its meaning above.")


def _sentence(row: ExerciseRow, ruby: str, romaji: str | None) -> JaText:
    """The complete sentence of a mapped exercise with the row's meaning (AC-005-15, 17)."""
    c = row.content
    return JaText(ruby=ruby, romaji=romaji, meaning_id=c.get("meaning_id") or None,
                  meaning_en=c.get("meaning_en") or None)


def _map_one(row: ExerciseRow) -> ExamItem | None:
    c, g = row.content, row.grading
    if row.type in ("mcq", "fill_blank") and row.skill == "grammar":
        tokens = [str(t) for t in c["tokens"]]
        blank = int(c["blank_index"])
        prompt = _blank_prompt(c["ja"], tokens, blank)
        options = [str(o["id"]) for o in c["options"]]
        if prompt is None:
            return None
        reads = token_readings(tokens, c.get("token_romaji") or [])
        marks = [r.ruby if r else t for r, t in zip(reads, tokens, strict=True)]
        explanation, explanation_en = _explanations(row, [])
        reading = ItemReading(
            prompt=JaText(ruby=spell(c["ja"], tokens, marks, blank=blank) or prompt),
            sentence=_sentence(row, spell(c["ja"], tokens, marks) or c["ja"],
                               c.get("romaji") or sentence_romaji(reads)),
            options=[reads[blank] if o == tokens[blank] else kana_only(o, particle=True) for o in options],
        )
        return ExamItem(id=f"x:{row.id}", mondai="bunpou_1", source="exercise", prompt=prompt,
                        options=options, answer=int(g["answer"]), explanation=explanation,
                        explanation_en=explanation_en, reading=reading)
    if row.type == "build_sentence":
        return _build_item(row)
    return None


def _blank_prompt(ja: str, tokens: Sequence[str], blank: int) -> str | None:
    """`ja` with the blank token replaced by （　　）, keeping the sentence's own spacing."""
    pos, spans = 0, []
    for tok in tokens:
        k = ja.find(tok, pos)
        if k < 0:
            return None
        spans.append((k, k + len(tok)))
        pos = k + len(tok)
    if not 0 <= blank < len(spans):
        return None
    a, b = spans[blank]
    return ja[:a] + "（　　）" + ja[b:]


def _build_item(row: ExerciseRow) -> ExamItem | None:
    tokens = [str(t) for t in row.content["tokens"]]
    order = [int(k) for k in row.grading["order"]]
    if sorted(order) != list(range(len(tokens))):
        return None
    seq = [tokens[k] for k in order]
    reference = row.content.get("translation_id")  # the Japanese sentence the order should spell
    if reference and _SPACING.sub("", str(reference)) != _SPACING.sub("", "".join(seq)):
        return None  # key and sentence disagree (wrong order, missing particle): never shown
    all_reads = token_readings(tokens, row.content.get("token_romaji") or [])
    reads = [all_reads[k] for k in order]
    punct = ""
    while seq and _PUNCT.match(seq[-1]):
        punct = seq.pop() + punct
        reads.pop()
    end = punct or "。"
    if len(seq) < 4:
        return None
    if len(seq) == 4:
        pre, slots, post, slot_reads = "", seq, end, reads
    else:
        pre, slots, post, slot_reads = "".join(seq[:-5]), seq[-5:-1], seq[-1] + end, reads[-5:-1]
    if len(set(slots)) != 4 or any(_PUNCT.match(s) for s in slots):
        return None
    item_id = f"x:{row.id}"
    star = seeded_shuffle([0, 1, 2, 3], f"star:{item_id}")[0]
    marks = [r.ruby if r else t for r, t in zip(reads, seq, strict=True)]
    star_read = slot_reads[star]
    star_mark = star_read.ruby if star_read is not None else slots[star]
    sentence = (spell(str(reference), seq, marks) if reference else None) or "".join(marks) + end
    explanation, explanation_en = _explanations(row, [f"★ = {star_mark}"])
    return ExamItem(id=item_id, mondai="bunpou_2", source="exercise", build=Build(pre=pre, post=post, star=star),
                    options=slots, answer=star, explanation=explanation, explanation_en=explanation_en,
                    reading=ItemReading(sentence=_sentence(row, sentence, sentence_romaji(reads)),
                                        options=list(slot_reads)))


# ── the bank ─────────────────────────────────────────────────────────────────────────────────
def build_bank(
    curated: CuratedSet, derived: Iterable[ExamItem], mapped: Iterable[ExamItem], *, notes: NotesContext | None = None
) -> Bank:
    bank = Bank(set_version=curated.set_version, pools={m.id: [] for m in MONDAI})
    for item in (*curated.items, *derived, *mapped):
        if item.id in bank.by_id:
            continue
        shuffled = _shuffle_options(annotate(item, notes) if notes is not None else item)
        bank.by_id[item.id] = shuffled
        bank.pools[item.mondai].append(shuffled)
    return bank


def _shuffle_options(item: ExamItem) -> ExamItem:
    order = seeded_shuffle(list(range(len(item.options))), f"opts:{item.id}")
    update: dict[str, Any] = {"options": [item.options[k] for k in order], "answer": order.index(item.answer)}
    r = item.reading
    if r is not None and r.options is not None:
        update["reading"] = r.model_copy(update={"options": [r.options[k] for k in order]})
    return item.model_copy(update=update)


def draw(bank: Bank, *, scope: str, seed: str) -> tuple[list[ExamItem], list[dict[str, Any]]]:
    """Items for a session and the shortfall per mondai. `scope` is `simulation`, a section id
    (`moji`/`bunpou`/`choukai`) or a mondai id. Items come out in the official order."""
    if scope == "simulation":
        wanted = {m.id: m.count for m in MONDAI}
    elif scope in SECTION_BY_ID:
        ms = mondai_of_section(scope)  # type: ignore[arg-type]
        total = sum(m.count for m in ms)
        wanted = {m.id: max(1, round(PRACTICE_SECTION_SIZE * m.count / total)) for m in ms}
    elif scope in MONDAI_BY_ID:
        wanted = {scope: min(PRACTICE_MONDAI_SIZE, len(bank.pools.get(scope, [])))}
    else:
        raise ValueError(f"unknown scope {scope}")
    items: list[ExamItem] = []
    shortfall: list[dict[str, Any]] = []
    for m in MONDAI:
        if m.id not in wanted:
            continue
        picked = _pick(bank.pools.get(m.id, []), wanted[m.id], seed=f"{seed}:{m.id}")
        items += picked
        if len(picked) < wanted[m.id]:
            shortfall.append({"mondai": m.id, "wanted": wanted[m.id], "served": len(picked)})
    return items, shortfall


def _pick(pool: list[ExamItem], wanted: int, *, seed: str) -> list[ExamItem]:
    """Whole passage groups only; about half curated when other sources exist."""
    def units(items: list[ExamItem]) -> list[list[ExamItem]]:
        groups: dict[str, list[ExamItem]] = {}
        for it in items:
            groups.setdefault(it.group or it.id, []).append(it)
        return seeded_shuffle([sorted(g, key=lambda i: i.id) for g in groups.values()], seed)

    curated = units([i for i in pool if i.source == "curated"])
    others = units([i for i in pool if i.source != "curated"])
    target_curated = wanted if not others else math.ceil(wanted / 2)
    chosen: list[list[ExamItem]] = []
    served = 0

    def take(candidates: list[list[ExamItem]], limit: int) -> None:
        nonlocal served
        for u in list(candidates):
            if served >= limit:
                return
            if served + len(u) <= limit or served == 0:
                chosen.append(u)
                candidates.remove(u)
                served += len(u)

    take(curated, target_curated)
    take(others, wanted)
    take(curated, wanted)
    return [it for u in seeded_shuffle(chosen, f"{seed}:order") for it in u]


# ── what the client sees ─────────────────────────────────────────────────────────────────────
def audio_lines(item: ExamItem) -> list[ScriptLine]:
    """The spoken lines of a choukai item, in playing order: the script, the question again
    (mondai 1–2, as in the real test), then the options when they are audio-only."""
    if item.script is None:
        return []
    lines = list(item.script)
    if item.ask and item.mondai in ("choukai_1", "choukai_2"):
        lines.append(ScriptLine(speaker="N", text=item.ask))
    if item.audio_options:
        lines += [ScriptLine(speaker="N", text=f"{_SPOKEN_NUMBER[k]}、{opt}") for k, opt in enumerate(item.options)]
    return lines


def feedback_for(item: ExamItem, choice: int | None) -> ItemFeedback:
    return ItemFeedback(correct=choice == item.answer, answer=item.answer, explanation=item.explanation,
                        explanation_en=item.explanation_en, options=list(item.options), reading=item.reading)


def _seen(item: ExamItem, prompt: str | None = None) -> tuple[Any, ...]:
    """What the learner saw of an item, options in any order (`prompt` stands in for its own)."""
    script = tuple(line.text for line in item.script) if item.script else None
    shown = item.prompt if prompt is None else prompt
    return (shown, item.passage, item.ask, item.build, item.table, script, tuple(sorted(item.options)))


def complete_from_bank(stored: ExamItem, current: ExamItem | None) -> ExamItem:
    """AC-005-16/18: a stored copy shows the bank's current readings, translations and
    explanations — only when the bank's item with the same id shows the same text. Option
    readings follow the stored option order."""
    if current is None or current.id != stored.id:
        return stored
    reading = current.reading
    if _seen(current) != _seen(stored):
        earlier = stored.prompt in current.previous_prompts and _seen(current, stored.prompt) == _seen(stored)
        if not earlier or stored.prompt is None:
            return stored
        if reading is not None:                    # AC-005-20: the question line stays as it was shown
            line = JaText(ruby=stored.prompt) if not has_kanji(stored.prompt) else None
            reading = reading.model_copy(update={"prompt": line})
    if reading is not None and reading.options is not None:
        by_text = dict(zip(current.options, reading.options, strict=True))
        reading = reading.model_copy(update={"options": [by_text.get(o) for o in stored.options]})
    return stored.model_copy(update={
        "explanation": current.explanation, "explanation_en": current.explanation_en, "reading": reading,
    })


def to_item_out(item: ExamItem, *, index: int, choice: int | None, feedback: ItemFeedback | None) -> ItemOut:
    m = MONDAI_BY_ID[item.mondai]
    lines = audio_lines(item)
    return ItemOut(
        index=index, section=SECTION_BY_ID[m.section].n, mondai=m.id, mondai_title=m.title, kind=m.kind,
        instruction=m.instruction, prompt=item.prompt, passage=item.passage, group=item.group,
        table=item.table, build=item.build,
        options=None if item.audio_options else list(item.options), option_count=len(item.options),
        audio=AudioOut(lines=len(lines), transcript=lines) if lines else None,
        choice=choice, feedback=feedback,
    )
