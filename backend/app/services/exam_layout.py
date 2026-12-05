"""The JLPT N5 layout (spec 005): sections, mondai, official item counts. Pure constants.

Counts follow the current N5 test (jlpt.jp, sections and number of questions, 2020 timing):
文字・語彙 21 items in 20 min, 文法・読解 22 in 40 min, 聴解 24 in 30 min. `group` is the scoring
group used by `exam_scoring`: 言語知識・読解 = moji + bunpou + dokkai, 聴解 = choukai.
"""
from dataclasses import dataclass
from typing import Literal

SectionId = Literal["moji", "bunpou", "choukai"]
Group = Literal["moji", "bunpou", "dokkai", "choukai"]


@dataclass(frozen=True)
class Section:
    n: int
    id: SectionId
    title: str
    minutes: int


@dataclass(frozen=True)
class Mondai:
    id: str
    section: SectionId
    group: Group
    title: str
    kind: str
    instruction: str
    count: int  # official number of items in one test


SECTIONS: tuple[Section, ...] = (
    Section(1, "moji", "言語知識（文字・語彙）", 20),
    Section(2, "bunpou", "言語知識（文法）・読解", 40),
    Section(3, "choukai", "聴解", 30),
)
SECTION_BY_ID = {s.id: s for s in SECTIONS}

_CHOUKAI_12 = "はじめに しつもんを 聞いて ください。それから 話を 聞いて、いちばん いい ものを 一つ えらんで ください。"

MONDAI: tuple[Mondai, ...] = (
    Mondai("moji_1", "moji", "moji", "もんだい1", "漢字読み", "＿＿＿の ことばは ひらがなで どう かきますか。", 7),
    Mondai("moji_2", "moji", "moji", "もんだい2", "表記", "＿＿＿の ことばは どう かきますか。", 5),
    Mondai("moji_3", "moji", "moji", "もんだい3", "文脈規定", "（　　）に なにを いれますか。", 6),
    Mondai("moji_4", "moji", "moji", "もんだい4", "言い換え類義",
           "＿＿＿の ぶんと だいたい おなじ いみの ぶんが あります。", 3),
    Mondai("bunpou_1", "bunpou", "bunpou", "もんだい1", "文法形式", "（　　）に 何を 入れますか。", 9),
    Mondai("bunpou_2", "bunpou", "bunpou", "もんだい2", "文の組み立て", "★に 入る ものは どれですか。", 4),
    Mondai("bunpou_3", "bunpou", "bunpou", "もんだい3", "文章の文法",
           "[1]から[4]に 何を 入れますか。ぶんしょうの いみを かんがえて、いちばん いい ものを えらんで ください。", 4),
    Mondai("dokkai_4", "bunpou", "dokkai", "もんだい4", "内容理解（短文）",
           "つぎの ぶんしょうを 読んで、しつもんに こたえて ください。", 2),
    Mondai("dokkai_5", "bunpou", "dokkai", "もんだい5", "内容理解（中文）",
           "つぎの ぶんしょうを 読んで、しつもんに こたえて ください。", 2),
    Mondai("dokkai_6", "bunpou", "dokkai", "もんだい6", "情報検索", "右の ページを 見て、しつもんに こたえて ください。", 1),
    Mondai("choukai_1", "choukai", "choukai", "もんだい1", "課題理解", _CHOUKAI_12, 7),
    Mondai("choukai_2", "choukai", "choukai", "もんだい2", "ポイント理解", _CHOUKAI_12, 6),
    Mondai("choukai_3", "choukai", "choukai", "もんだい3", "発話表現",
           "ぶんを 聞いて ください。➡の 人は 何と 言いますか。1から3の 中から、いちばん いい ものを 一つ えらんで ください。", 5),
    Mondai("choukai_4", "choukai", "choukai", "もんだい4", "即時応答",
           "ぶんを 聞いて、1から3の 中から、いちばん いい ものを 一つ えらんで ください。", 6),
)
MONDAI_BY_ID = {m.id: m for m in MONDAI}
AUDIO_ONLY_OPTIONS = frozenset({"choukai_3", "choukai_4"})


def mondai_of_section(section: SectionId) -> list[Mondai]:
    return [m for m in MONDAI if m.section == section]
