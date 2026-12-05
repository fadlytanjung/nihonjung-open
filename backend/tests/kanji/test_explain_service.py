"""KanjiExplainService flow with a scripted model — spec 001. No network, no database."""
import uuid
from types import SimpleNamespace

import pytest

from app import prompts
from app.core.errors import AppError
from app.providers.llm import LLMProvider
from app.schemas.kanji import (
    PROMPT_VERSION,
    ExplainIn,
    KanjiExplainDraft,
    SampleSentenceOut,
    SampleWordOut,
)
from app.services.kanji_explain_service import KanjiExplainService

UID = uuid.uuid4()
GUIDE = (
    "This kanji is read in two ways and you will meet both early on. When it stands alone it "
    "is read with the native reading, and when it is part of a longer word it usually takes "
    "the borrowed reading. You can hear the difference in the sample words below, so listen to "
    "each one and repeat it."
)


def good(**kw) -> KanjiExplainDraft:
    base = dict(
        headline="👉 Right",
        meaning_summary="This kanji means the right side, the opposite of the left. 👉",
        mnemonic="Imagine a hand that is pointing to the right while you wave with the other. ✋",
        reading_guide=GUIDE,
        sample_words=[SampleWordOut(surface="右手", reading="みぎて", romaji="migite", gloss="right hand")],
        sample_sentences=[SampleSentenceOut(ja="右を見てください。", furigana="みぎをみてください。",
                                            romaji="Migi o mite kudasai", gloss="Please look to the right.")],
    )
    base.update(kw)
    return KanjiExplainDraft(**base)


LEAKED = good(mnemonic="Gambar tangan yang menunjuk ke arah kanan dan tidak ke kiri.")


class ScriptedModel:
    """Stands in for `LLMProvider.structured(...)`: returns the queued drafts in order."""

    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.prompts: list[str] = []

    async def ainvoke(self, prompt):
        self.prompts.append(prompt)
        raw = SimpleNamespace(usage_metadata={"input_tokens": 100, "output_tokens": 50})
        return {"raw": raw, "parsed": self.drafts.pop(0), "parsing_error": None}


class Content:
    def __init__(self):
        self.persisted = None

    async def get_kanji(self, char):
        if char != "右":
            return None
        return SimpleNamespace(char="右", on_yomi=["ウ", "ユウ"], kun_yomi=["みぎ"], meaning_id="Kanan",
                               meaning_en="right", strokes=5,
                               mnemonic="Gambar tangan yang menunjuk ke arah kanan.")

    async def vocab_for_kanji(self, char, *, limit=5):
        return [SimpleNamespace(surface="右手", reading="みぎて", gloss_id="Tangan kanan",
                                gloss_en="right hand", lesson=8)]

    async def add_explain_examples(self, char, **kw):
        self.persisted = kw


class Quota:
    def __init__(self):
        self.recorded = []

    async def pre_check(self, uid, kind):
        return {}

    async def record_tokens(self, uid, i, o, **kw):
        self.recorded.append((i, o, kw["meta"]["attempts"]))


class Cache:
    def __init__(self):
        self.rows = {}

    async def get(self, uid, key):
        return self.rows.get(key)

    async def put(self, uid, key, payload, ttl):
        self.rows[key] = payload


@pytest.fixture
def svc(monkeypatch):
    def make(drafts):
        model = ScriptedModel(drafts)
        monkeypatch.setattr(LLMProvider, "structured", classmethod(lambda cls, schema, **kw: model))
        settings = SimpleNamespace(gemini_model="test-model", explain_cache_ttl_seconds=60)
        s = KanjiExplainService(Content(), Quota(), Cache(), settings)
        return s, model

    return make


async def test_ac001_1_a_good_lesson_is_returned_and_cached(svc):
    s, model = svc([good()])
    out = await s.explain(UID, "右", ui_lang="en")
    assert out.headline == "👉 Right" and out.cached is False
    assert len(model.prompts) == 1
    assert list(s.cache.rows) == [f"kanji_explain:右:en:{PROMPT_VERSION}"]
    again = await s.explain(UID, "右", ui_lang="en")
    assert again.cached is True and len(model.prompts) == 1


async def test_ac001_5_6_readings_come_from_the_row_not_the_model(svc):
    s, _ = svc([good()])
    out = await s.explain(UID, "右", ui_lang="en")
    assert out.reading_hint == "訓 みぎ · 音 ウ, ユウ"
    assert out.speak_text == "みぎ"
    assert out.strokes == 5 and out.grounded is True


async def test_ac001_3_a_leaked_lesson_gets_one_corrective_retry(svc):
    s, model = svc([LEAKED, good()])
    out = await s.explain(UID, "右", ui_lang="en")
    assert "Imagine" in out.mnemonic
    assert len(model.prompts) == 2
    assert "previous lesson was rejected" in model.prompts[1] and "mnemonic" in model.prompts[1]
    assert s.quota.recorded == [(200, 100, 2)]  # both attempts are metered


async def test_ac001_1_a_lesson_that_fails_twice_is_503_and_never_cached(svc):
    s, model = svc([LEAKED, LEAKED])
    with pytest.raises(AppError) as err:
        await s.explain(UID, "右", ui_lang="en")
    assert err.value.status == 503 and err.value.code == "service_unavailable"
    assert len(model.prompts) == 2
    assert s.cache.rows == {} and s.content.persisted is None
    assert s.quota.recorded == [(200, 100, 2)]  # spent tokens are still metered


async def test_ac001_1_unparseable_output_is_retried_then_503(svc):
    s, _ = svc([None, None])
    with pytest.raises(AppError) as err:
        await s.explain(UID, "右", ui_lang="en")
    assert err.value.status == 503 and s.cache.rows == {}


async def test_ac001_4_the_prompt_never_shows_the_other_language_gloss_as_a_gloss(svc):
    s, model = svc([good()])
    await s.explain(UID, "右", ui_lang="en")
    assert '"gloss": "right hand"' in model.prompts[0]
    assert "Tangan kanan" not in model.prompts[0]


async def test_ac001_4_only_checked_examples_are_written_back(svc):
    s, _ = svc([good(sample_words=[
        SampleWordOut(surface="右手", reading="みぎて", romaji="migite", gloss="Tangan kanan"),
    ])])
    await s.explain(UID, "右", ui_lang="en")
    assert s.content.persisted["sample_words"][0].gloss == "right hand"  # repaired from the library


async def test_unknown_kanji_is_404(svc):
    s, _ = svc([good()])
    with pytest.raises(AppError) as err:
        await s.explain(UID, "無", ui_lang="en")
    assert err.value.status == 404


def test_ac001_8_ui_lang_is_id_or_en_only():
    assert ExplainIn(ui_lang="id").ui_lang == "id"
    with pytest.raises(ValueError):
        ExplainIn(ui_lang="ja")


def test_prompt_front_matter_is_stripped_and_matches_the_cache_version():
    assert PROMPT_VERSION == f"kanji_explain_v{prompts.meta('kanji_explain')['version']}"
    assert prompts.meta("kanji_explain")["output_schema"].endswith("KanjiExplainDraft")
    body = prompts.render("kanji_explain", char="右", on_yomi="ウ", kun_yomi="みぎ", meaning="right",
                          mnemonic_source="none", compounds_json="[]", rag_excerpt="none", ui_lang="en",
                          ui_lang_name="English", headline_example="✋ Hand", correction="")
    assert not body.startswith("---") and "output_schema" not in body
