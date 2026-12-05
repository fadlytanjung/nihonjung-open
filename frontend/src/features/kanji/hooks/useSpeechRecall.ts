import { useCallback, useEffect, useRef, useState } from "react";

import { pcmStreamSupported } from "@/shared/audio/pcmStream";
import { startSttStream, type SttStreamHandle } from "@/shared/api/sttStream";

export type SpeechError = "not-allowed" | "no-speech" | "quota" | "other";
export type SpeechPhase = "idle" | "recording" | "processing";

const MAX_STREAM_SECS = 30;

/**
 * Realtime spoken recall (ja). One tap opens a streaming mic: talk and the server's VAD
 * auto-commits when you pause → `onResult(transcript)` fires and the mic closes. Tap again to
 * stop early. Hard-capped at {@link MAX_STREAM_SECS}s. Transcription is decoupled from checking —
 * the caller decides what to do with the transcript (kanji recall posts it to `/srs/check`).
 */
export function useSpeechRecall(
  onResult: (transcript: string) => void,
  keyterms?: string[],
) {
  const [phase, setPhase] = useState<SpeechPhase>("idle");
  const [error, setError] = useState<SpeechError | null>(null);
  const [partial, setPartial] = useState("");
  const handleRef = useRef<SttStreamHandle | null>(null);
  const watchdogRef = useRef<number | null>(null);
  const onResultRef = useRef(onResult);
  const keytermsRef = useRef(keyterms);
  onResultRef.current = onResult;
  keytermsRef.current = keyterms;

  const supported = pcmStreamSupported();

  const clearWatchdog = () => {
    if (watchdogRef.current !== null) {
      window.clearTimeout(watchdogRef.current);
      watchdogRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      clearWatchdog();
      handleRef.current?.cancel();
      handleRef.current = null;
    };
  }, []);

  const settle = useCallback((err: SpeechError | null, transcript?: string) => {
    clearWatchdog();
    handleRef.current = null;
    setPhase("idle");
    setPartial("");
    if (err) setError(err);
    else if (transcript) onResultRef.current(transcript);
  }, []);

  const stop = useCallback(() => {
    if (phase !== "recording") return;
    setPhase("processing");
    handleRef.current?.stop();
  }, [phase]);

  const start = useCallback(async () => {
    if (phase !== "idle") return;
    setError(null);
    setPartial("");
    setPhase("recording");
    try {
      const handle = await startSttStream(
        { language: "ja", maxDurationSecs: MAX_STREAM_SECS, keyterms: keytermsRef.current },
        {
          onPartial: (t) => setPartial(t),
          onFinal: (t) => settle(null, t),
          onError: (code) => settle(code === "no-speech" || code === "quota" || code === "not-allowed" ? code : "other"),
        },
      );
      handleRef.current = handle;
      // Safety net: if the server timer/socket ever stalls, flush then abort.
      watchdogRef.current = window.setTimeout(() => {
        handleRef.current?.stop();
        watchdogRef.current = window.setTimeout(() => settle("other"), 4000);
      }, (MAX_STREAM_SECS + 1) * 1000);
    } catch {
      // Mic-denied / unauthenticated already surfaced via onError; just reset phase.
      setPhase("idle");
    }
  }, [phase, settle]);

  return {
    start,
    stop,
    listening: phase === "recording",
    processing: phase === "processing",
    supported,
    error,
    partial,
  };
}
