# Review of the first real live session (2026-11-16, 14:36 UTC)

The owner's feedback after trying the live engine: *"It is like the classic version but without the
tap. We want it like ChatGPT voice. It works but is not smooth, and it loses the context of the
question."* Evidence used: the stored transcript of that session (`sessions.transcript`), the
recap it produced, the side-analysis trace the owner pasted, and the owner's recording of a
ChatGPT voice conversation (48 s).

## What the session shows

| Time | Learner (as transcribed) | Tutor | What went wrong |
|---|---|---|---|
| 14:36:10 | — | こんばんは。どこにすんでいますか? | Opens with a question from a fixed list |
| 14:36:18 | `Con banh wa. Watashi wa fadori desu. Malaysia ni sundeimasu.` | マレーシアは、どんなところですか? | The learner spoke Japanese; the transcript is romanised and mis-heard |
| 14:36:27 | `どんな ところ ? What What is 面倒 な ところ ?` | "What kind of place?" You can say 「マレーシアは、あついところです」. Try saying it! | Asked what the question meant; got a sentence to repeat instead of the question again |
| 14:36:47 | はい、はい。えー、私は、クアラルンプールに住んでいます。 | そうですか。お仕事は、何をしていますか? | "そうですか" + next list question: nothing about Kuala Lumpur |
| 14:37:00 | 私は、えー、AIエンジニアです。 | すごいですね。どんなことがおもしろいですか? | — |
| 14:37:08 | どんなこと? | "What's interesting… **[cut off]** | The learner's listening sounds interrupted the explanation |
| 14:37:21 | `Ja. Oh, hi hi. Äh es ist sehr äh high skill job. How to say it?` | You can say 「むずかしいしごとです」. Try saying it! | Transcribed as **German** |
| 14:37:30 | はい、難しい仕事です。 | なるほど。趣味は何ですか? | **The thread is dropped**: "what is interesting about it?" was never answered; the tutor moves to the next list item |
| 14:37:42 | `Äh, so mir war Oh, ich war ähm` | そうですか。どんな映画を見ますか? | German again; the tutor evidently heard "movies" in the audio |

The recap then listed wins that did not happen ("Successfully asked about my hometown") and
corrections of things that were not mistakes (`Con banh wa → Konnichiwa`, `fadori → furansu-jin`).

## What the ChatGPT recording does differently

English, about a job change. The assistant's turns are short (2–5 s). Its gaps are **not** short
— about 1 s, and about 3 s after the longest user turn. What makes it feel natural is the
manner: it acknowledges what was said in the user's own terms ("Right. So you've already accepted
the new offer, yeah?"), asks about the *same* thing, uses listening sounds ("Hmm") and natural
fillers, and never changes the subject on its own.

## Causes and fixes

| # | Cause | Fix in this pass |
|---|---|---|
| 1 | The instruction I wrote was the classic drill carried over: "react in a few words and ask exactly ONE question", plus a goal list "in order". That produces an interview | Instruction v2 (`tutor_live.md`): react to the specific thing they said, add something of your own or follow up on the same topic, do not ask a question every turn, vary openings, topics are suggestions and never a checklist |
| 2 | Nothing told the tutor that its own question stays open through a "what does that mean?" or "how do I say…" detour | A "keep the thread" section: explain, then ask the same question again; after helping with a phrase, continue where you were |
| 3 | Every small slip stopped the conversation for a repeat-after-me | Small slips are recast inside the reaction; an explicit correction only when the meaning changes or the slip repeats |
| 4 | 1.5 s of silence before the tutor may answer a beginner | 1.0 s (0.9 / 0.8 at higher levels). Measured reply after speech end: 2.07 s → 1.47 s. The cost: a thinking pause over a second can be taken as the end of the turn |
| 5 | Listening sounds interrupted the tutor | Interruption detection set to low sensitivity; the instruction says a listening sound is not a turn |
| 6 | The transcriber guesses the language and guessed German and romanised text | **Not fixable in configuration**: the language setting is rejected on the developer API ("only supported in Gemini Enterprise Agent Platform mode"). The tutor hears the audio itself, so its replies are unaffected; what is affected is the caption of your words and anything analysed from it |
| 7 | Corrections were generated from that bad transcript | A correction is shown and kept for the recap only if it is about Japanese the learner actually said; names and mis-heard romanised words are dropped. The transcript's stray spaces between Japanese words are removed |
| 8 | The recap never saw the conversation — only goal names and correction themes | The recap prompt now receives the transcript and must be able to point to a line for every win (both engines) |

## Replay of the same conversation with the new instruction

The learner's lines from the session, sent as text to both Live models
(`backend/evals/reports/spikes/2026-11-16T1445*`, `…T1446*`). `gemini-3.1-flash-live-preview`:

| Learner | Tutor, new instruction |
|---|---|
| こんばんは。わたしは ブディです。マレーシアに すんでいます。 | ブディさん、こんばんは。マレーシアに住んでいるんですね。いいですね! |
| どんなところ？ What does どんなところ mean? | Oh, that means "What kind of place is it?". So, where you live, どんなところですか? |
| はい、えー、わたしは クアラルンプールに すんでいます。 | クアラルンプールですか!にぎやかですね。暑いですか? |
| わたしは AIエンジニアです。 | へえ、AIエンジニアなんですね!すごいですね。お仕事、おもしろいですか? |
| どんなこと？ | おー、"What kind of things?". For your job, どんなことをしますか? |
| It is a very high skill job. How do I say it? | You can say 「とてもむずかしい仕事です」。 Give it a try! で、どんなことをしますか? |
| はい、むずかしい しごとです。 | そうなんですね。大変ですね。でも、やりがいがありますね! |
| えいがを みるのが すきです。 | へえ、映画が好きなんですね!どんな映画をよく見ますか? |

It reacts to the content, explains and re-asks the same question, and returns to its open
question after the "how do I say" detour. It is one replay of one conversation as text, not a
measurement; some lines are above the beginner ceiling (やりがい).

## Still not like ChatGPT voice, and why

- **Your words on screen may still be wrong** (cause 6). The fix is to transcribe the learner's
  audio ourselves beside the model, with the language fixed — a follow-up.
- ~~The quarter-second before it stops when you interrupt.~~ **Built 2026-11-17:** the browser
  now lowers the tutor to 20 % about 120 ms after it hears you start talking
  (`shared/audio/speechGate.ts`, tested), then the server's `interrupted` stops it; if the server
  does not confirm within 0.9 s (a cough, a listening sound) the volume comes back. Verified in a
  scripted browser run with the real model; not yet heard on a real device.
- ~~A thinking pause over a second ends your turn.~~ **Fixed 2026-11-17** (owner: "when I stop to
  think, the AI carries on"): the relay now decides when the turn ends — 2.6 s of patience after a
  short word, 1.6 s after a full sentence (`tutor_turns.py`). Smoke test with the real model: 「はい、
  えーと」 + 2.2 s silence + 「わたしは エンジニアです」 was one turn; reply 2.1 s after the last word.
- **Voice character.** ChatGPT's voice has fillers and laughter built in; this model's `Kore`
  voice is clearer and plainer. `gemini-3.8-live` may sound more natural but ignored steering
  notes in the spike; worth an A/B by ear, which only you can do: set `TUTOR_LIVE_MODEL`.
