import { useCallback, useEffect, useRef, useState } from "react";

import { startSttStream, type SttStreamHandle } from "@/shared/api/sttStream";
import { pcmStreamSupported } from "@/shared/audio/pcmStream";

export type SpeechPhase = "idle" | "recording" | "processing";

const MAX_STREAM_SECS = 30;

/**
 * One-tap streaming mic (ja) for speak_repeat: the server's VAD auto-commits on a pause →
 * `onResult(transcript)` and the mic closes; tap again to stop early. Built directly on the shared
 * STT/PCM primitives (no cross-feature import), mirroring the kanji recall flow.
 */
export function useSpeech(onResult: (transcript: string) => void) {
  const [phase, setPhase] = useState<SpeechPhase>("idle");
  const [partial, setPartial] = useState("");
  const handleRef = useRef<SttStreamHandle | null>(null);
  const watchdogRef = useRef<number | null>(null);
  const onResultRef = useRef(onResult);
  onResultRef.current = onResult;

  const supported = pcmStreamSupported();

  const clearWatchdog = () => {
    if (watchdogRef.current !== null) {
      window.clearTimeout(watchdogRef.current);
      watchdogRef.current = null;
    }
  };

  useEffect(() => () => {
    clearWatchdog();
    handleRef.current?.cancel();
    handleRef.current = null;
  }, []);

  const settle = useCallback((transcript?: string) => {
    clearWatchdog();
    handleRef.current = null;
    setPhase("idle");
    setPartial("");
    if (transcript) onResultRef.current(transcript);
  }, []);

  const stop = useCallback(() => {
    setPhase((p) => (p === "recording" ? "processing" : p));
    handleRef.current?.stop();
  }, []);

  const start = useCallback(async () => {
    if (phase !== "idle") return;
    setPartial("");
    setPhase("recording");
    try {
      handleRef.current = await startSttStream(
        { language: "ja", maxDurationSecs: MAX_STREAM_SECS },
        {
          onPartial: (tr) => setPartial(tr),
          onFinal: (tr) => settle(tr),
          onError: () => settle(),
        },
      );
      watchdogRef.current = window.setTimeout(() => {
        handleRef.current?.stop();
        watchdogRef.current = window.setTimeout(() => settle(), 4000);
      }, (MAX_STREAM_SECS + 1) * 1000);
    } catch {
      setPhase("idle");
    }
  }, [phase, settle]);

  return {
    start,
    stop,
    listening: phase === "recording",
    processing: phase === "processing",
    supported,
    partial,
  };
}
