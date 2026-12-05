import { useRef, useState } from "react";
import { Loader2, Volume2 } from "lucide-react";

import { lessonsApi } from "@/entities/lessons/api";
import { cn } from "@/shared/lib/cn";

import { speakJa } from "./effects";

/** Blue rounded-square speaker (Duolingo IMG_2827/2802), placed left of a JA sentence. Plays the
 * real Frieren-voice TTS (cached server-side); falls back to the browser's speechSynthesis if TTS
 * isn't configured or the fetch fails. Pass `text` to speak a known phrase via `/lessons/tts`, or a
 * `fetcher` when the audio must come from the server (e.g. listen_choose, whose correct sentence is
 * never on the client) — there is no scrambled-text fallback in that case. */
export function AudioButton({
  text,
  fetcher,
  size = "md",
}: {
  text?: string;
  fetcher?: () => Promise<Blob>;
  size?: "md" | "lg";
}) {
  const [loading, setLoading] = useState(false);
  const urlRef = useRef<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const play = async () => {
    if (loading || (!text && !fetcher)) return;
    setLoading(true);
    try {
      const blob = fetcher ? await fetcher() : await lessonsApi.tts(text!);
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
      const url = URL.createObjectURL(blob);
      urlRef.current = url;
      audioRef.current?.pause();
      const audio = new Audio(url);
      audioRef.current = audio;
      await audio.play();
    } catch {
      if (text) speakJa(text); // TTS unavailable → browser voice (only when we have safe text)
    } finally {
      setLoading(false);
    }
  };

  const dim = size === "lg" ? "size-12" : "size-10";
  return (
    <button
      type="button"
      onClick={play}
      aria-label="play audio"
      className={cn("flex shrink-0 items-center justify-center rounded-xl bg-primary text-white shadow-[var(--shadow-card)] active:translate-y-px", dim)}
    >
      {loading ? <Loader2 className="size-6 animate-spin" /> : <Volume2 className="size-6" />}
    </button>
  );
}
