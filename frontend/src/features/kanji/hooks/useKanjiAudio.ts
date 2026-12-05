import { useCallback, useEffect, useRef, useState } from "react";

import { fetchKanjiSpeak } from "@/entities/card/api";
import { createClipPlayer, type ClipPlayer } from "@/features/kanji/lib/clipPlayer";

/**
 * Reading playback for one kanji's study sheet. Ordering, caching and error handling live in
 * `createClipPlayer` (tested there); this hook only wires it to `fetch` and `<audio>`.
 * `failed` is true after the last request could not be fetched or played, so the sheet can
 * say so — there is deliberately no substitute sound (spec 001, AC-001-12).
 */
export function useKanjiAudio(char: string) {
  const [playingKey, setPlayingKey] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const playerRef = useRef<ClipPlayer | null>(null);

  useEffect(() => {
    const player = createClipPlayer<string>({
      fetchClip: async (text) => URL.createObjectURL(await fetchKanjiSpeak(char, text)),
      startClip: async (url, onEnd) => {
        const audio = new Audio(url);
        audio.onended = onEnd;
        await audio.play();
        return {
          stop: () => {
            audio.onended = null;
            audio.pause();
          },
        };
      },
      onChange: setPlayingKey,
      onError: () => setFailed(true),
      releaseClip: (url) => URL.revokeObjectURL(url),
    });
    playerRef.current = player;
    setPlayingKey(null);
    setFailed(false);
    return () => {
      player.dispose();
      playerRef.current = null;
    };
  }, [char]);

  const play = useCallback((text: string, key: string) => {
    setFailed(false);
    return playerRef.current?.play(text, key) ?? Promise.resolve();
  }, []);

  const stop = useCallback(() => playerRef.current?.stop(), []);

  const isPlaying = useCallback((key: string) => playingKey === key, [playingKey]);

  return { play, stop, isPlaying, playingKey, failed };
}
