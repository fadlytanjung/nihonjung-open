import { useCallback, useEffect, useMemo, useRef } from "react";

import { startPcmStream, type PcmStream } from "@/shared/audio/pcmStream";

/**
 * Mic capture for a single translator turn. `start` opens the mic and streams PCM via the given
 * sender; `stop` releases it. We fully stop the mic between turns (rather than gating) so the
 * phone never transcribes its own TTS playback.
 */
export function useTurnMic() {
  const pcmRef = useRef<PcmStream | null>(null);

  const stop = useCallback(async () => {
    const pcm = pcmRef.current;
    pcmRef.current = null;
    await pcm?.stop().catch(() => {});
  }, []);

  const start = useCallback(
    async (send: (base64: string, durationMs: number) => void): Promise<"ok" | "not-allowed" | "error"> => {
      if (pcmRef.current) return "ok";
      try {
        pcmRef.current = await startPcmStream(send);
        return "ok";
      } catch (e) {
        return e instanceof Error && e.message === "not-allowed" ? "not-allowed" : "error";
      }
    },
    [],
  );

  useEffect(() => () => void pcmRef.current?.stop().catch(() => {}), []);

  // Stable identity so consumers can safely list it in effect deps.
  return useMemo(() => ({ start, stop }), [start, stop]);
}
