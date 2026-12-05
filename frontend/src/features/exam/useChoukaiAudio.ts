import { useCallback, useEffect, useRef, useState } from "react";

import { examApi } from "@/entities/exam/api";
import type { ExamItemView, ExamMode } from "@/entities/exam/types";

import { audioKey, canPlay } from "./model/view";

export type AudioState = "idle" | "loading" | "playing" | "played" | "failed";

const GAP_MS = 600;

/**
 * Plays a choukai item's lines in order (spec 005, AC-005-6). In the mock exam the clip plays
 * once (remembered for this browser session, so a reload does not grant a second listen); practice
 * can replay. Any failed line → "failed", and the caller shows the transcript instead.
 */
export function useChoukaiAudio(sessionId: string, item: ExamItemView | undefined, mode: ExamMode) {
  const key = item ? audioKey(sessionId, item.index) : "";
  const [state, setState] = useState<AudioState>(() => (key && sessionStorage.getItem(key) ? "played" : "idle"));
  const stop = useRef<() => void>(() => {});

  useEffect(() => {
    setState(key && sessionStorage.getItem(key) ? "played" : "idle");
    return () => stop.current();
  }, [key]);

  const play = useCallback(async () => {
    if (!item?.audio || !canPlay(mode, state === "played") || state === "loading" || state === "playing") return;
    setState("loading");
    let urls: string[] = [];
    try {
      const blobs = await Promise.all(
        Array.from({ length: item.audio.lines }, (_, line) => examApi.audio(sessionId, item.index, line)),
      );
      urls = blobs.map((b) => URL.createObjectURL(b));
    } catch {
      setState("failed");
      return;
    }
    if (mode === "simulation") sessionStorage.setItem(key, "1");
    setState("playing");
    let cancelled = false;
    const audio = new Audio();
    stop.current = () => {
      cancelled = true;
      audio.pause();
      urls.forEach((u) => URL.revokeObjectURL(u));
    };
    try {
      for (const url of urls) {
        if (cancelled) return;
        audio.src = url;
        await audio.play();
        await new Promise<void>((resolve) => {
          audio.onended = () => resolve();
          audio.onerror = () => resolve();
        });
        await new Promise((r) => setTimeout(r, GAP_MS));
      }
      if (!cancelled) setState("played");
    } catch {
      if (!cancelled) setState("failed");
    } finally {
      urls.forEach((u) => URL.revokeObjectURL(u));
    }
  }, [item, key, mode, sessionId, state]);

  return { state, play, canReplay: canPlay(mode, true) && mode === "practice" };
}
