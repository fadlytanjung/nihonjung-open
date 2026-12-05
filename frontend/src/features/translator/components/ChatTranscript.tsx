import { useEffect, useRef } from "react";

import { ProcessingDots } from "@/features/translator/components/ProcessingDots";
import { TurnBubble } from "@/features/translator/components/TurnBubble";
import type { TranslatorTurn, TurnStatus } from "@/features/translator/model/types";

interface ChatTranscriptProps {
  turns: TranslatorTurn[];
  partial: string;
  status: TurnStatus;
  emptyHint: string;
  thinkingLabel: string;
  onReplay: (turn: TranslatorTurn) => void;
}

/** Scrolling bubble log (newest at the bottom), with the live partial + thinking loader. */
export function ChatTranscript({
  turns,
  partial,
  status,
  emptyHint,
  thinkingLabel,
  onReplay,
}: ChatTranscriptProps) {
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, partial, status]);

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto rounded-2xl bg-surface-2 px-3 py-3"
      aria-live="polite"
      aria-label="Conversation"
    >
      {turns.length === 0 && status !== "thinking" && (
        <p className="m-auto max-w-[16rem] text-center text-sm text-text-muted">{emptyHint}</p>
      )}
      {turns.map((turn) => (
        <TurnBubble key={turn.id} turn={turn} onReplay={() => onReplay(turn)} />
      ))}
      {partial && (
        <div className="max-w-[86%] self-start rounded-2xl rounded-bl-md border border-border bg-surface/70 px-4 py-2.5">
          <p className="text-lg leading-snug text-text-muted">{partial}</p>
        </div>
      )}
      {status === "thinking" && <ProcessingDots label={thinkingLabel} />}
      <div ref={endRef} />
    </div>
  );
}
