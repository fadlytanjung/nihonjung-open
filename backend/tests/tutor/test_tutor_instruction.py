"""The live tutor's instruction, cues, notes and "what was heard" — spec 004c. Pure."""
from app import prompts
from app.services import tutor_instruction as ti


def _ins(**kw):
    base = dict(ui_lang="en", level="beginner", goals=["name", "where from"], weak=["particle_wo"], vocab=["えいが", "しごと"])
    base.update(kw)
    return ti.build_instruction(**base)


def test_ac004c_4_instruction_carries_the_teaching_policy_for_the_learners_language():
    en, idn = _ins(), _ins(ui_lang="id")
    assert "Their own language is\nEnglish" in en.replace(" English", "\nEnglish") or "English" in en
    assert "Indonesian" in idn and "Indonesian" not in en
    assert "Try saying it!" in en and "Coba ucapkan lagi" in idn  # the correction example is localized
    assert "never a Japanese explanation" in en
    # the conversation rules that the 2026-11-16 session showed were missing
    assert "STILL OPEN" in en and "Do not ask a question every turn" in en
    assert 'Never "correct" their name' in en
    assert "name → where from" in en and "particle_wo" in en and "えいが" in en
    assert "JLPT" in en and "[Lesson system]" in en
    assert not en.startswith("---")  # front matter never reaches the model


def test_instruction_follows_the_level_and_survives_empty_inputs():
    assert _ins(level="beginner") != _ins(level="confident")
    bare = ti.build_instruction(ui_lang="xx", level="beginner", goals=[], weak=[], vocab=[])
    assert "English" in bare and "free conversation" in bare


def test_prompt_file_has_front_matter():
    assert prompts.meta("tutor_live")["id"] == "tutor_live"


def test_silence_window_is_longer_for_beginners():
    assert ti.silence_ms("beginner") > ti.silence_ms("developing") > ti.silence_ms("confident")
    assert ti.silence_ms("unknown") == ti.silence_ms("beginner")


def test_ac004c_9_10_cues_are_marked_as_system_and_in_the_learners_language():
    for cue in (ti.greeting_cue("こんにちは"), ti.checkin_cue("id"), ti.hint_cue("en"), ti.wrapup_cue("en")):
        assert cue.startswith(ti.SYSTEM)
    assert "こんにちは" in ti.greeting_cue("こんにちは")
    assert "Indonesian" in ti.checkin_cue("id") and "English" in ti.hint_cue("en")


def test_ac004c_6_what_the_learner_heard_is_cut_at_a_boundary():
    line = "そうですか。いいですね。しゅみは なんですか。"
    assert ti.truncate_heard(line, 0, 4000) == ""
    assert ti.truncate_heard(line, 4000, 4000) == line
    assert ti.truncate_heard(line, 9999, 4000) == line
    assert ti.truncate_heard(line, 1300, 4000) == "そうですか。"
    assert ti.truncate_heard(line, 2600, 4000) == "そうですか。いいですね。"
    assert ti.truncate_heard(line, 100, 0) == ""


def test_ac004c_6_cut_off_note_says_what_was_heard():
    assert "«そうですか。»" in ti.cut_off_note("そうですか。")
    assert "before the learner heard any" in ti.cut_off_note("  ")


def test_transcript_spacing_is_removed_between_japanese_words_only():
    assert ti.clean_transcript("私 は 、 えー 、 AI エンジニア です 。") == "私は、えー、AI エンジニアです。"
    assert ti.clean_transcript("  How do I  say it? ") == "How do I say it?"
    assert ti.clean_transcript("どんな ところ ? What is it") == "どんなところ ? What is it"


def test_only_corrections_about_japanese_the_learner_said_are_kept():
    said = "Con banh wa. Watashi wa fadori desu. きのう えいがを みます。"
    corrections = [
        {"original": "Con banh wa", "fixed": "Konnichiwa", "note": "n", "tag": "greeting"},       # mis-heard, not Japanese
        {"original": "fadori", "fixed": "furansu-jin", "note": "n", "tag": "nationality"},         # their name
        {"original": "えいがを みます", "fixed": "えいがを みました", "note": "past", "tag": "verb_form"},  # real
        {"original": "たべます", "fixed": "たべました", "note": "n", "tag": "verb_form"},              # never said
        {"original": "えいがを みます", "fixed": "えいがをみます", "note": "n", "tag": "x"},             # no change
    ]
    kept = ti.usable_corrections(corrections, said)
    assert [c["tag"] for c in kept] == ["verb_form"] and kept[0]["fixed"] == "えいがを みました"
    assert ti.usable_corrections(corrections, "") == []
