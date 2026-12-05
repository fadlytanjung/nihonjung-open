import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { tlog } from "@/features/tutor/lib/tutorLog";
import { initialLiveState, liveReducer } from "@/features/tutor/model/liveState";
import type { EntryChoice } from "@/features/tutor/model/types";
import { openTutorLiveWs, type TutorLiveHandle, type TutorLiveMsg } from "@/shared/api/tutorLiveWs";
import { createPcmPlayer, duplexSupported, startCapture, type Capture, type PcmPlayer } from "@/shared/audio/duplex";
import { createSpeechGate, frameDb } from "@/shared/audio/speechGate";

/** If the server has not confirmed an interruption this long after we ducked, it was not one. */
const UNDUCK_AFTER_MS = 900;

/**
 * A live tutor session (spec 004c): the mic is open for the whole session, the tutor's audio
 * streams in and can be cut by simply talking. State lives in `liveReducer` (tested); this hook
 * wires the socket, the microphone and the player to it.
 */
export function useTutorLiveSession(uiLang: "id" | "en") {
  const [state, dispatch] = useReducer(liveReducer, initialLiveState);
  const [muted, setMuted] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const wsRef = useRef<TutorLiveHandle | null>(null);
  const captureRef = useRef<Capture | null>(null);
  const playerRef = useRef<PcmPlayer | null>(null);
  const audioTurnRef = useRef<string | null>(null); // the tutor line whose audio is arriving
  const startedAtRef = useRef(0);
  const unduckTimerRef = useRef<number | null>(null);

  const unduck = useCallback(() => {
    if (unduckTimerRef.current !== null) window.clearTimeout(unduckTimerRef.current);
    unduckTimerRef.current = null;
    playerRef.current?.unduck();
  }, []);

  /** Mic frame → server, and → the local speech gate that ducks the tutor the instant you talk. */
  const makeFrameHandler = useCallback(() => {
    const gate = createSpeechGate();
    return (pcm: ArrayBuffer) => {
      wsRef.current?.sendAudio(pcm);
      const change = gate.push(frameDb(new Int16Array(pcm)));
      const player = playerRef.current;
      if (change === "speech" && player?.isPlaying()) {
        tlog("duck: learner speech while the tutor talks", `floor ${gate.floorDb.toFixed(0)} dB`);
        player.duck();
        if (unduckTimerRef.current !== null) window.clearTimeout(unduckTimerRef.current);
        // Not confirmed by the server (a cough, a listening sound) → back to full volume.
        unduckTimerRef.current = window.setTimeout(() => {
          unduckTimerRef.current = null;
          playerRef.current?.unduck();
        }, UNDUCK_AFTER_MS);
      }
    };
  }, []);

  const releaseAudio = useCallback(() => {
    if (unduckTimerRef.current !== null) window.clearTimeout(unduckTimerRef.current);
    unduckTimerRef.current = null;
    captureRef.current?.stop();
    captureRef.current = null;
    playerRef.current?.close();
    playerRef.current = null;
    audioTurnRef.current = null;
  }, []);

  const onMessage = useCallback(
    (m: TutorLiveMsg) => {
      const player = playerRef.current;
      if (m.type === "audio_start") {
        audioTurnRef.current = m.turn_id;
        unduck(); // a new line always starts at full volume
      }
      if (m.type === "audio_end") player?.endTurn(m.turn_id);
      if (m.type === "interrupted") {
        // Stop the tutor's voice now, and tell the server how much of the line was really heard.
        const cut = player?.clear();
        if (cut) wsRef.current?.playback(cut.turnId, cut.playedMs, false);
        audioTurnRef.current = null;
        unduck();
      }
      if (m.type === "session_end" || m.type === "recap" || m.type === "error") releaseAudio();
      dispatch(m);
    },
    [releaseAudio, unduck],
  );

  const start = useCallback(
    async (choice: EntryChoice) => {
      if (!duplexSupported()) {
        dispatch({ type: "local/error", code: "unsupported" });
        return;
      }
      dispatch({ type: "local/connecting" });
      setMuted(false);
      setElapsed(0);
      // Created inside the Start tap so iOS allows the player to make sound.
      const player = createPcmPlayer();
      playerRef.current = player;
      player.onDrained = (turnId, playedMs) => wsRef.current?.playback(turnId, playedMs, true);
      try {
        captureRef.current = await startCapture(makeFrameHandler());
      } catch (e) {
        releaseAudio();
        dispatch({ type: "local/error", code: e instanceof Error ? e.message : "mic-error" });
        return;
      }
      startedAtRef.current = Date.now();
      wsRef.current = openTutorLiveWs(
        { scenarioId: choice.scenarioId, lesson: choice.lesson ?? null, uiLang, selfReport: choice.selfReport ?? null },
        {
          onMessage,
          onAudio: (pcm) => {
            if (audioTurnRef.current) playerRef.current?.enqueue(audioTurnRef.current, pcm);
          },
          onClose: () => {
            wsRef.current = null;
            releaseAudio();
            dispatch({ type: "local/closed" });
          },
        },
      );
    },
    [makeFrameHandler, onMessage, releaseAudio, uiLang],
  );

  const end = useCallback(() => {
    // Silence the tutor at once; the server answers with the recap and closes.
    playerRef.current?.clear();
    captureRef.current?.setMuted(true);
    wsRef.current?.end();
  }, []);

  const toggleMute = useCallback(() => {
    setMuted((m) => {
      const next = !m;
      captureRef.current?.setMuted(next); // stops frames at the source…
      wsRef.current?.mute(next); // …and tells the server, which also drops any in flight
      return next;
    });
  }, []);

  const requestHint = useCallback(() => wsRef.current?.hint(), []);

  const reset = useCallback(() => {
    wsRef.current?.close();
    wsRef.current = null;
    releaseAudio();
    dispatch({ type: "local/reset" });
  }, [releaseAudio]);

  // Countdown, from the server's session length.
  const live = state.status === "live";
  useEffect(() => {
    if (!live) return;
    const id = window.setInterval(() => setElapsed(Math.floor((Date.now() - startedAtRef.current) / 1000)), 500);
    return () => window.clearInterval(id);
  }, [live]);

  // Leaving the page ends the session and frees the microphone.
  useEffect(
    () => () => {
      wsRef.current?.close();
      releaseAudio();
    },
    [releaseAudio],
  );

  return {
    ...state,
    muted,
    remainingSecs: Math.max(0, state.sessionSecs - elapsed),
    start,
    end,
    toggleMute,
    requestHint,
    reset,
  };
}
