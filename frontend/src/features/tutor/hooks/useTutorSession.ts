import { useCallback, useEffect, useRef, useState } from "react";

import {
  openTutorWs,
  type TutorServerMsg,
  type TutorWsHandle,
} from "@/shared/api/tutorWs";
import { startPcmStream, type PcmStream } from "@/shared/audio/pcmStream";
import { createTutorPlayer, type TutorPlayer } from "@/features/tutor/audio/queuePlayer";
import { tlog } from "@/features/tutor/lib/tutorLog";
import type {
  Correction,
  EntryChoice,
  Pace,
  Recap,
  Scaffold,
  TutorStatus,
  TutorTurn,
} from "@/features/tutor/model/types";

/**
 * Orchestrates one AI Tutor session: the WS, a CONTINUOUS mic, a gapless clause player, and
 * barge-in. The tutor speaks first; the learner can talk any time — including over the tutor (the
 * server detects it, sends `barge_in`, and we flush playback instantly).
 */
export function useTutorSession(uiLang: "id" | "en", engine?: "classic") {
  const [status, setStatus] = useState<TutorStatus>("idle");
  const [turns, setTurns] = useState<TutorTurn[]>([]);
  const [live, setLive] = useState<{ turnId: string; text: string } | null>(null);
  const [partial, setPartial] = useState("");
  const [recording, setRecording] = useState(false); // tap-to-talk: mic is on ONLY while true
  const [scaffold, setScaffold] = useState<Scaffold | null>(null);
  const [correction, setCorrection] = useState<{ value: Correction; n: number } | null>(null);
  const [pace, setPace] = useState<{ dir: Pace; n: number } | null>(null);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [quotaExceeded, setQuotaExceeded] = useState<"audio" | "tokens" | null>(null);
  const [recap, setRecap] = useState<Recap | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0); // seconds since the conversation started
  const [capSecs, setCapSecs] = useState(180); // session countdown cap (server-authored, 3 min)

  const wsRef = useRef<TutorWsHandle | null>(null);
  const micRef = useRef<PcmStream | null>(null);
  const playerRef = useRef<TutorPlayer | null>(null);
  const startedAtRef = useRef<number | null>(null);
  const endedRef = useRef(false);
  const nonce = useRef(0);
  const lastChunkAtRef = useRef(0); // when the mic last produced PCM — drives the dead-mic watchdog
  const getPlayer = (): TutorPlayer => (playerRef.current ??= createTutorPlayer());

  const stopMic = useCallback(() => {
    if (micRef.current) tlog("mic: stop");
    void micRef.current?.stop().catch(() => {});
    micRef.current = null;
  }, []);

  const handlerRef = useRef<(m: TutorServerMsg) => void>(() => {});
  handlerRef.current = (m) => {
    switch (m.type) {
      case "session_started":
        if (typeof m.session_secs === "number" && m.session_secs > 0) setCapSecs(m.session_secs);
        setStatus("listening");
        break;
      case "stt_partial":
        setPartial(m.text);
        break;
      case "learner_final":
        stopMic(); // server committed (VAD auto-stop or our commit) → release the mic
        setRecording(false);
        setTurns((t) => [...t, { id: m.turn_id, role: "learner", text: m.text }]);
        setPartial("");
        setScaffold(null); // a fresh utterance clears the last hint
        setCorrection(null); // ...and the previous turn's correction (it stayed up until now to read)
        setStatus("thinking");
        break;
      case "learner_meta": // server-authored romaji + English for the learner line ("Did you mean")
        setTurns((t) =>
          t.map((turn) =>
            turn.id === m.turn_id ? { ...turn, romaji: m.romaji ?? null, replyEn: m.en ?? null } : turn,
          ),
        );
        break;
      case "tutor_caption":
        if (!m.is_final) {
          setStatus("speaking");
          setLive((l) => ({
            turnId: m.turn_id,
            text: (l && l.turnId === m.turn_id ? l.text : "") + m.delta,
          }));
        } else {
          const text = m.text ?? "";
          if (text) setTurns((t) => [...t, { id: m.turn_id, role: "tutor", text, romaji: m.reply_romaji ?? null, replyEn: m.reply_en ?? null }]);
          setLive(null);
        }
        break;
      case "audio_start":
        // The tutor started talking — if the learner was somehow still recording, release the mic
        // so it's clearly the tutor's turn (their audio is already queued server-side).
        if (recording) {
          stopMic();
          setRecording(false);
        }
        setStatus("speaking");
        break;
      case "audio_end":
        setStatus("listening");
        break;
      case "barge_in":
        getPlayer().flush(); // STOP the tutor's voice now
        setLive(null);
        setStatus("listening");
        break;
      case "scaffold":
        setScaffold({ want: m.want, sayJa: m.say_ja, romaji: m.romaji });
        break;
      case "correction":
        setCorrection({
          value: { original: m.original, fixed: m.fixed, note: m.note, tag: m.tag },
          n: (nonce.current += 1),
        });
        break;
      case "pace":
        setPace({ dir: m.direction, n: (nonce.current += 1) });
        break;
      case "quota":
        setRemaining(m.remaining_audio_seconds);
        break;
      case "quota_exceeded":
        // A daily cap (voice or usage) was hit mid-session → show the end modal (TutorPage). The
        // mic is already disabled server-side; the learner ends via the modal's one button.
        setQuotaExceeded(m.kind);
        break;
      case "recap":
        setRecap({
          wins: m.wins ?? [],
          improve: m.improve ?? [],
          tip: m.tip ?? "",
          minutes: m.minutes,
          corrections: (m.corrections ?? []).map((c) => ({
            original: c.original, fixed: c.fixed, note: c.note, tag: c.tag,
          })),
        });
        setStatus("recap");
        break;
      case "session_end":
        stopMic();
        setLive(null);
        // The recap (sent just before) always wins — even on a quota end we show the wrap-up, not the
        // full blocked card. "blocked" is only for a quota end with no recap (e.g. nothing practiced).
        setStatus((s) => (s === "recap" ? "recap" : m.reason === "quota" ? "blocked" : "idle"));
        break;
      case "error":
        stopMic();
        if (m.code === "quota_exceeded" || m.code === "quota") setStatus("blocked");
        else {
          setError(m.code);
          setStatus("error");
        }
        break;
    }
  };

  const start = useCallback(
    async (choice: EntryChoice) => {
      if (wsRef.current) return;
      endedRef.current = false;
      setError(null);
      setStatus("connecting");
      startedAtRef.current = Date.now();
      setElapsed(0);
      getPlayer().unlock(); // inside the Start tap → iOS autoplay allowed
      wsRef.current = openTutorWs(
        {
          scenarioId: choice.scenarioId,
          lesson: choice.lesson ?? null,
          uiLang,
          selfReport: choice.selfReport ?? null,
          engine,
        },
        {
          onMessage: (m) => handlerRef.current(m),
          onAudio: (buf) => getPlayer().enqueue(buf),
          onClose: () => {
            wsRef.current = null;
            // A server-initiated close (countdown/quota) is NOT an error — only flag error if we
            // were mid-conversation with no terminal state reached. "idle" (a clean session_end) and
            // recap/blocked all stay as-is.
            if (!endedRef.current) {
              setStatus((s) => (s === "blocked" || s === "recap" || s === "idle" ? s : "error"));
            }
          },
        },
      );
      // Tap-to-talk: the mic is NOT opened here. The learner taps the button to speak, so the
      // tutor never records its own voice (the always-on mic was the "2-3 people" root cause).
    },
    [uiLang],
  );

  /** Tap the mic: start recording → speak → tap again (or VAD auto-stops on silence) → commit. */
  const toggleRecording = useCallback(async () => {
    if (recording) {
      wsRef.current?.commit(); // tap-again → commit now (don't wait for the silence timer)
      stopMic();
      setRecording(false);
      setStatus("thinking");
      return;
    }
    if (status !== "listening") return; // only the learner's turn
    const player = getPlayer();
    player.unlock(); // user gesture → lets the reply autoplay on iOS
    // Stop any residual tutor audio BEFORE opening the mic. `audio_end` flips us to "listening"
    // while the client may still be playing the tail; opening the mic over it makes STT hear the
    // tutor's own voice → no silence → no commit → the recording sticks. Flushing here guarantees
    // the mic only ever records the learner (and can never hang waiting on playback to drain).
    player.flush();
    setError(null);
    lastChunkAtRef.current = Date.now(); // grace window for the dead-mic watchdog below
    try {
      tlog("mic: start");
      micRef.current = await startPcmStream((b64, ms) => {
        lastChunkAtRef.current = Date.now();
        wsRef.current?.sendAudio(b64, ms);
      });
      setRecording(true);
    } catch (e) {
      setError(e instanceof Error && e.message === "not-allowed" ? "not-allowed" : "mic");
      setStatus("error");
    }
  }, [recording, status, stopMic]);

  /** "Don't know what to say?" — ask the tutor to encourage + suggest a phrase. */
  const requestHint = useCallback(() => {
    if (status === "listening") wsRef.current?.hint();
  }, [status]);

  const end = useCallback(() => {
    endedRef.current = true;
    wsRef.current?.end();
    stopMic();
  }, [stopMic]);

  /** Tear everything down and return to the entry sheet (used after recap / on error). */
  const reset = useCallback(() => {
    endedRef.current = true;
    wsRef.current?.close();
    wsRef.current = null;
    stopMic();
    setRecording(false);
    playerRef.current?.flush();
    startedAtRef.current = null;
    setElapsed(0);
    setTurns([]);
    setLive(null);
    setPartial("");
    setScaffold(null);
    setCorrection(null);
    setPace(null);
    setRecap(null);
    setError(null);
    setRemaining(null);
    setQuotaExceeded(null);
    setStatus("idle");
  }, [stopMic]);

  // Live conversation timer (counts up while the session is active) — drives the header clock and
  // "how long" in the recap.
  useEffect(() => {
    if (status === "idle" || status === "recap" || status === "blocked") return;
    const id = window.setInterval(() => {
      if (startedAtRef.current) setElapsed(Math.floor((Date.now() - startedAtRef.current) / 1000));
    }, 1000);
    return () => window.clearInterval(id);
  }, [status]);

  // Watchdog: never let recording stick. If a final hasn't landed in time (STT hiccup / VAD missed
  // the end), force a commit and move on so the mic button can't get visually stuck.
  useEffect(() => {
    if (!recording) return;
    const id = window.setTimeout(() => {
      wsRef.current?.commit();
      stopMic();
      setRecording(false);
      setStatus("thinking");
    }, 15_000);
    return () => window.clearTimeout(id);
  }, [recording, stopMic]);

  // Dead-mic watchdog: while recording, the worklet should emit PCM ~every 128ms. If nothing has
  // come for a few seconds, the mic graph is dead (the "tap and talk, not recognizing" bug) — don't
  // sit there silently; drop the recording back to "listening" so a fresh tap rebuilds the node.
  useEffect(() => {
    if (!recording) return;
    const id = window.setInterval(() => {
      if (Date.now() - lastChunkAtRef.current > 3000) {
        // eslint-disable-next-line no-console
        console.warn("[tutor] mic produced no audio for 3s — resetting; tap to try again");
        stopMic();
        setRecording(false);
        setStatus("listening"); // a fresh tap rebuilds the worklet node
      }
    }, 1000);
    return () => window.clearInterval(id);
  }, [recording, stopMic]);

  // Watchdog: a committed turn should produce a reply within a couple of seconds (the tutor goes to
  // "speaking" on its first clause). If we're stuck on "thinking" far past that — e.g. a commit that
  // transcribed to nothing — recover to "listening" so the mic isn't dead and the learner can just
  // try again, instead of being stranded on "Thinking…".
  useEffect(() => {
    if (status !== "thinking") return;
    const id = window.setTimeout(() => {
      setStatus((s) => (s === "thinking" ? "listening" : s));
    }, 10_000);
    return () => window.clearTimeout(id);
  }, [status]);

  useEffect(
    () => () => {
      endedRef.current = true;
      wsRef.current?.end();
      wsRef.current?.close();
      void micRef.current?.stop().catch(() => {});
      void playerRef.current?.close();
    },
    [],
  );

  // 3-min countdown (server-authored cap): the session ends when this hits 0 even if the learner
  // stays quiet — the server enforces it (sends `session_end` reason "time"); this is just the UI.
  const remainingSecs = Math.max(0, capSecs - elapsed);

  return {
    status, turns, live, partial, scaffold, correction, pace, remaining, recap, error, recording,
    elapsed, capSecs, remainingSecs, quotaExceeded, start, end, reset, toggleRecording, requestHint,
  };
}
