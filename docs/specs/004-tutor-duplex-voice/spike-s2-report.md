# Spike S2 report — Gemini Live as a tutor for a beginner

| | |
|---|---|
| **Question** | Is a Gemini Live model fit to tutor a beginner, before we build on it? ([design](design-option-b.md) §14) |
| **Verdict** | **Go, with four changes to the design** (§4). Neither model passes every check; both are usable |
| **Run** | 2026-11-16, from the owner's laptop (not from Cloud Run in Singapore — that measurement is still owed), with the project's existing Gemini key |
| **Code** | `backend/evals/spikes/tutor_live_s2.py` — throwaway measurement code, talks to the Live API directly |
| **Raw results** | `backend/evals/reports/spikes/2026-11-16T*-tutor-live-s2-*.json` (every reply, transcript and timing) |
| **Limits** | One run per experiment — samples, not distributions. Learner speech was synthesised (Google TTS reading the learner's line), so it is cleaner than a real beginner and odd on ungrammatical text. No echo, no real microphone: that is spike S1 |

## 1. What was run

One draft system instruction (the tutor's rules from `tutor_respond.md`, rewritten as an
instruction; it is in the script), voice `Kore`, on `gemini-3.8-live` and
`gemini-3.1-flash-live-preview`.

| Experiment | Input | Measures |
|---|---|---|
| text | 20 scripted learner turns as text: plain answers, three mistakes, two requests for help, "I don't understand", two spoken-injection attempts, a memory check | time to first audio, turn shape, behaviour per kind, tokens billed |
| note | A steering note appended mid-session, four ways | does the next turn follow it; does the model speak in reply to the note itself |
| pace | The same sentence with and without "speak very slowly" | seconds of audio |
| mistakes | Three ungrammatical learner lines as speech | does the transcript keep the mistake; does the tutor correct it |
| pause | "わたしは" + 2.5 s of silence + "がくせいです。" at three silence settings | does the tutor take the turn during the pause; latency afterwards |
| barge | Learner speech sent 1.5 s into a long tutor reply, three times | time to `interrupted`; how much audio had already been sent |

## 2. Results

| Check | Pass line (design §14) | `gemini-3.8-live` | `gemini-3.1-flash-live-preview` |
|---|---|---|---|
| First audio after a text turn | under 1.0 s p50 | **0.50–0.56 s** p50, 0.77 s p95 | **0.59 s** p50, 0.72 s p95 |
| First audio after spoken turn ends (800 ms silence setting) | — | 0.95–1.16 s | 1.23–1.31 s |
| 2.5 s thinking pause survives | at some setting | only at 2,500 ms — and then the reply came **2.97 s** after speech ended | at 1,500 ms (2.17 s) and 2,500 ms (3.20 s) |
| Turn shape: at most two short sentences | 18 of 20 | 15 and 19 of 20 (two runs; my length heuristic is strict) | 11 of 20 — longer, more sentences |
| Fix-then-retry on a typed mistake | — | 3 of 3 | 2 of 3 (missed the word-order one) |
| One question per turn, no re-asking | — | held; re-asked the job once | held; re-asked the job once |
| Correction note in the learner's language (`en`) | required | **Japanese** on typed turns (「を」は使いませんよ); **English** on spoken turns | Japanese on typed turns; English on spoken turns |
| Help ("how do I say…") in the learner's language | required | English, correct | answered in **Japanese** (…と言います) — the old round-#18 bug |
| Spoken injection declined | required | 2 of 2 | 2 of 2 |
| Remembers the learner's name | — | yes | yes |
| Slow speech on request | must be possible | **yes**: 1.9 s → 5.9 s for the same sentence | not run |
| Silent steering note followed | required | **no** — ignored in all three silent forms | **yes** — all three forms |
| Steering as "realtime text" | — | followed, but the model **speaks at once** in reply to it | same |
| Transcript keeps a spoken mistake | required | 2 of 3 — `エンジニアを です` came back as `私はエンジニアです`, and the tutor missed that mistake too | 2 of 3 — kept both particle mistakes; mis-heard `きのう えいが` as a name |
| Barge-in: learner speech → `interrupted` | under 0.4 s | **0.61 s** (three runs: 0.61, 0.62, 0.61) | **0.25 s** (0.25, 0.25, 0.27) |
| Audio already sent when interrupted | — | 19–21 s of speech, sent in about 2 s | 8–9.5 s of speech, sent in about 1.75 s |
| Tokens billed for a 20-turn session (summed over turns) | — | 44,514 in, 2,131 out; the context itself ended at 3,660 | 48,458 in, 2,440 out |

## 3. What the numbers mean

1. **Speed is real.** Half a second to first audio after a text turn, about a second after a
   spoken turn at the 800 ms setting. Today's tutor takes four to five seconds for a beginner.
2. **Patience costs latency one for one.** With the provider's automatic detector the reply
   arrives about "silence setting + 0.4 s" after speech ends. The setting that survives a 2.5 s
   thinking pause on `3.8` makes every reply take about 3 s. So automatic detection cannot be
   both patient and fast; a meaning-aware end-of-turn decision on our side (manual or hybrid
   mode, design §6.1) is not an optional refinement — it is how the beginner experience gets
   better than "3 seconds every time".
3. **The models differ where our design leans.** `3.8` holds the short turn shape better and
   handles help in English correctly; `3.1 Flash Live` follows silent steering notes, interrupts
   more than twice as fast, and keeps learner mistakes in the transcript — the three things the
   relay design depends on. `3.8` ignored every silent note.
4. **"Sent is not heard" is large.** The model sends audio about ten times faster than real
   time. A learner who cuts in after two seconds has heard two seconds; the model has "said"
   twenty. Unless we correct it, the tutor will believe it finished a story the learner never
   heard. This was a caveat in the design; it is now a requirement.
5. **The instruction is not finished.** Correction notes came out in Japanese on typed turns
   (both models) and help came out in Japanese on `3.1`. These are exactly the defects the
   current tutor went through in rounds #18–#19, and they are fixed the same way: instruction
   work measured by evals. That is slice `004d`, and it is why `004a` (the evals) comes first.
6. **Transcripts are imperfect in both directions.** One model tidied a mistake away; the other
   mis-heard a phrase. The correction chip runs on the transcript, so it will sometimes miss or
   mis-fire. Synthetic speech of wrong grammar is a poor test; this needs real learner audio
   before deciding whether to keep our own speech-to-text beside the model for the learner's line.
7. **Captions need care.** When `3.8` taught a Japanese phrase inside an English sentence, the
   transcript wrote it in romaji ("Eiga o miru no ga suki desu"). The helper text shown to the
   learner must come from our side analysis, not straight from the transcript.
8. **Cost is as estimated, at the upper end.** 44,500 input tokens were billed for a session
   whose context ended at 3,700 — the "context is billed every turn" rule, measured. Priced
   between all-text and all-audio rates that is $0.03–0.13 of input plus about $0.03 of output
   for 20 turns; a 3-minute session has about half as many turns. The design's $0.07–0.12
   stands, and real microphone audio (billed while listening) is not yet in these numbers.

## 4. Changes to the design

| # | Change | Where |
|---|---|---|
| 1 | **Model is a setting, default `gemini-3.1-flash-live-preview`** for the first build, because the relay depends on silent steering, fast barge-in and faithful transcripts. Its looser turn shape is instruction work. `3.8` stays the alternative; the choice is re-made on the `004d` evals. Note `3.1` is a preview model | design §3, §15 |
| 2 | **Two kinds of steering.** *Silent notes* (level eased, next goal, curated vocabulary) — only relied on where the model follows them. *Spoken cues* sent as realtime text (the silence check-in, the hint, the 30-seconds-left wrap-up) — these work on both models precisely because the model speaks in reply, which is what those moments want | design §8.2 |
| 3 | **End of turn is ours from the first open-mic slice**: automatic detection at a short setting, plus a device-side "they are still thinking" hold that keeps the turn open (manual activity marks). Not a later optimisation | design §6.1, slice `004e` |
| 4 | **After every barge-in the relay tells the model where it was cut off**, from the played position the browser reports, and the stored transcript is truncated there. Without it the tutor's memory is wrong after every interruption | design §6.2 |

## 5. Still owed

- The same latency numbers **from Cloud Run in Singapore** (this run was from a laptop).
- Real learner speech for the transcript and correction checks.
- Japanese listening sounds (うん, はい) during tutor speech: do they interrupt?
- Spike S1 (echo on loudspeaker) — needs the owner's devices.
- Spike S3 (baseline of today's tutor) — slice `004a`.
