import { useCallback, useEffect, useRef, useState } from "react";

import {
  openTranslatorWs,
  type InterpretationMsg,
  type TranslatorServerMsg,
  type TranslatorWsHandle,
  type TurnRecordWire,
} from "@/shared/api/translatorWs";
import { fetchTranslatorHistory } from "@/features/translator/historyApi";
import { useTurnMic } from "@/features/translator/hooks/useTurnMic";
import type { Side, TranslatorTurn, TurnStatus } from "@/features/translator/model/types";
import { playMp3, playUrl, unlockAudio } from "@/shared/audio/player";

function toTurn(m: InterpretationMsg, side: Side): TranslatorTurn {
  return {
    id: m.turn_id,
    side,
    sourceLang: m.source_lang,
    sourceText: m.source_text,
    targetLang: m.target_lang,
    translatedText: m.translated_text,
    romaji: m.romaji,
  };
}

/** Map a checkpoint-replayed turn (resume/history) to a bubble. */
function recordToTurn(r: TurnRecordWire): TranslatorTurn {
  return {
    id: r.turn_id,
    side: r.speaker === "counterpart" ? "counterpart" : "user",
    sourceLang: r.source_lang,
    sourceText: r.source_text,
    targetLang: r.target_lang,
    translatedText: r.translated_text,
    romaji: r.romaji,
    audioUrl: r.audio_url ?? null,
  };
}

/**
 * Orchestrates the two-way voice translator. The WS connects **lazily** — only when the user
 * first taps a side to talk — so simply opening the tab never shows a connection error. Each turn
 * declares its own language (tap-to-talk, two-sided).
 */
export function useTranslatorSession(
  uiLang: "id" | "en",
  speakTarget = true,
  initialThreadId?: string,
) {
  const [turns, setTurns] = useState<TranslatorTurn[]>([]);
  const [partial, setPartial] = useState("");
  const [status, setStatus] = useState<TurnStatus>("idle");
  const [remaining, setRemaining] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeSide, setActiveSide] = useState<Side | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(initialThreadId ?? null);

  const wsRef = useRef<TranslatorWsHandle | null>(null);
  const connectedRef = useRef(false); // session_started received and socket open
  const connectingRef = useRef(false);
  const endedRef = useRef(false);
  const sideRef = useRef<Side>("user");
  const pendingSideRef = useRef<Side | null>(null);
  const sessionIdRef = useRef<string | undefined>(initialThreadId);
  const audioByTurn = useRef<Map<string, ArrayBuffer>>(new Map());
  const pendingAudioTurn = useRef<string | null>(null);
  const mic = useTurnMic();

  const startTurn = useCallback(
    (side: Side) => {
      pendingSideRef.current = null;
      sideRef.current = side;
      setActiveSide(side);
      setError(null);
      setPartial("");
      setStatus("listening");
      // Always pass the *current* uiLang so a mid-session language switch governs this turn —
      // the user side speaks uiLang; the counterpart (ja) translates back into uiLang.
      wsRef.current?.turnStart(side === "counterpart" ? "ja" : uiLang, uiLang);
    },
    [uiLang],
  );

  // Stable message handler kept in a ref so the WS always calls the freshest closure.
  const handlerRef = useRef<(m: TranslatorServerMsg) => void>(() => {});
  handlerRef.current = (m) => {
    switch (m.type) {
      case "session_started":
        connectedRef.current = true;
        connectingRef.current = false;
        sessionIdRef.current = m.session_id;
        setSessionId(m.session_id);
        if (m.transcript?.length) setTurns(m.transcript.map(recordToTurn));
        if (pendingSideRef.current) startTurn(pendingSideRef.current);
        else setStatus("idle");
        break;
      case "ready":
        void mic
          .start((b64, ms) => wsRef.current?.sendAudio(b64, ms))
          .then((r) => {
            if (r !== "ok") {
              setError(r === "not-allowed" ? "not-allowed" : "mic");
              setStatus("error");
            }
          });
        break;
      case "partial":
        setPartial(m.source_text);
        break;
      case "interpretation":
        void mic.stop();
        setPartial("");
        setActiveSide(null);
        setTurns((t) => [...t, toTurn(m, sideRef.current)]);
        setStatus(speakTarget ? "thinking" : "idle");
        if (speakTarget) pendingAudioTurn.current = m.turn_id;
        break;
      case "audio_start":
        setStatus("speaking");
        break;
      case "audio_end":
        setStatus("idle");
        break;
      case "turn_end":
        // The turn produced nothing usable (silence / unrecognized) — reset so we don't hang.
        void mic.stop();
        setPartial("");
        setActiveSide(null);
        setStatus("idle");
        break;
      case "quota":
        setRemaining(m.remaining_audio_seconds);
        break;
      case "session_end":
        setStatus(m.reason === "quota" ? "blocked" : "idle");
        break;
      case "error":
        void mic.stop();
        setActiveSide(null);
        if (m.code === "quota_exceeded" || m.code === "quota") {
          setStatus("blocked");
        } else if (m.code === "stt_error" || m.code === "translate_failed") {
          // Transient mid-conversation hiccup (speech not recognised, or the translation was
          // rejected server-side and dropped — spec 002) — just let them try the turn again.
          setPartial("");
          setStatus("idle");
        } else {
          setError(m.code);
          setStatus("error");
        }
        break;
    }
  };

  const connect = useCallback(() => {
    if (wsRef.current || connectingRef.current) return;
    connectingRef.current = true;
    endedRef.current = false;
    wsRef.current = openTranslatorWs(
      { uiLang, speakTarget, sessionId: sessionIdRef.current },
      {
        onMessage: (m) => handlerRef.current(m),
        onTargetAudio: (buf) => {
          const id = pendingAudioTurn.current;
          if (id) audioByTurn.current.set(id, buf);
          void playMp3(buf);
        },
        onClose: () => {
          wsRef.current = null;
          connectedRef.current = false;
          connectingRef.current = false;
          pendingSideRef.current = null;
          // A drop we didn't ask for, mid-use → surface a calm retry (handled by the page).
          if (!endedRef.current) {
            setActiveSide(null);
            setStatus((s) => (s === "blocked" ? s : "error"));
          }
        },
      },
    );
  }, [uiLang, speakTarget]);

  const talk = useCallback(
    (side: Side) => {
      if (status !== "idle" && status !== "error") return;
      // Unlock audio *now*, inside the tap gesture, so the spoken translation that arrives later
      // (async) can autoplay on iOS — otherwise iPhone blocks it and the user must tap the bubble.
      unlockAudio();
      pendingSideRef.current = side;
      setActiveSide(side); // light up the tapped button while connecting/listening
      if (connectedRef.current && wsRef.current) {
        startTurn(side);
      } else {
        setError(null);
        setStatus("connecting");
        connect();
      }
    },
    [status, connect, startTurn],
  );

  const stop = useCallback(() => {
    if (status !== "listening") return;
    setStatus("thinking");
    wsRef.current?.turnStop();
  }, [status]);

  const reconnect = useCallback(() => {
    setError(null);
    setStatus("idle");
  }, []);

  /** Start a brand-new conversation: drop the current thread so the next tap-to-talk mints a
      fresh one. (The page also clears the `?t` URL param.) */
  const newConversation = useCallback(() => {
    endedRef.current = true;
    wsRef.current?.end();
    wsRef.current?.close();
    wsRef.current = null;
    connectedRef.current = false;
    connectingRef.current = false;
    pendingSideRef.current = null;
    sessionIdRef.current = undefined;
    void mic.stop();
    setTurns([]);
    setPartial("");
    setActiveSide(null);
    setError(null);
    setRemaining(null);
    setSessionId(null);
    setStatus("idle");
  }, [mic]);

  const replay = useCallback((turn: TranslatorTurn) => {
    // Live turn → play the buffer we already received over the WS. History turn (no buffer) →
    // stream the stored clip from its signed GCS URL. Either way it's a user tap, so iOS allows it.
    const buf = audioByTurn.current.get(turn.id);
    if (buf) void playMp3(buf);
    else if (turn.audioUrl) void playUrl(turn.audioUrl);
  }, []);

  // Resuming a thread (URL has an id) → load its past conversation over REST (token-refresh safe,
  // survives a hard reload). The WS itself stays lazy: it connects only when the user taps to talk,
  // and resumes the same thread so new turns append to this history.
  useEffect(() => {
    if (!initialThreadId) return;
    let cancelled = false;
    void fetchTranslatorHistory(initialThreadId)
      .then((h) => {
        if (!cancelled && h.turns?.length) setTurns(h.turns.map(recordToTurn));
      })
      .catch(() => {
        /* unknown/empty thread → just start fresh */
      });
    return () => {
      cancelled = true;
    };
  }, [initialThreadId]);

  // Watchdog: never let a turn hang. If an active state lingers past its limit (server stall,
  // a lost final, etc.), fall back to idle so the buttons come alive again.
  useEffect(() => {
    if (status !== "listening" && status !== "thinking" && status !== "speaking") return;
    const limitMs = status === "listening" ? 45_000 : status === "thinking" ? 30_000 : 20_000;
    const id = window.setTimeout(() => {
      if (status === "listening") wsRef.current?.turnStop(); // let the server finalize/close the turn
      void mic.stop();
      setActiveSide(null);
      setPartial("");
      setStatus("idle");
    }, limitMs);
    return () => window.clearTimeout(id);
  }, [status, mic]);

  useEffect(
    () => () => {
      endedRef.current = true;
      wsRef.current?.end();
      wsRef.current?.close();
      void mic.stop();
    },
    [mic],
  );

  return {
    turns, partial, status, remaining, error, activeSide, sessionId,
    talk, stop, reconnect, replay, newConversation,
  };
}
