import { TalkButton } from "@/features/translator/components/TalkButton";
import type { Side, TurnStatus } from "@/features/translator/model/types";

interface TalkDockProps {
  uiLang: "id" | "en";
  status: TurnStatus;
  activeSide: Side | null;
  hint: string;
  youLabel: string;
  onTalk: (side: Side) => void;
  onStop: () => void;
}

/** The two big tap-to-talk buttons (You / 相手) + a one-line status hint. */
export function TalkDock({ uiLang, status, activeSide, hint, youLabel, onTalk, onStop }: TalkDockProps) {
  const busy = status === "thinking" || status === "speaking" || status === "connecting";
  const loadingSide = status === "connecting" ? activeSide : null;
  return (
    <div className="flex flex-col gap-2 pt-2">
      <div className="flex gap-3">
        <TalkButton
          side="user"
          label={youLabel}
          sublabel={uiLang === "id" ? "ID" : "EN"}
          active={activeSide === "user" && status === "listening"}
          listening={activeSide === "user" && status === "listening"}
          loading={loadingSide === "user"}
          disabled={busy || (status === "listening" && activeSide !== "user")}
          onTalk={() => onTalk("user")}
          onStop={onStop}
        />
        <TalkButton
          side="counterpart"
          label="相手"
          sublabel="日本語"
          active={activeSide === "counterpart" && status === "listening"}
          listening={activeSide === "counterpart" && status === "listening"}
          loading={loadingSide === "counterpart"}
          disabled={busy || (status === "listening" && activeSide !== "counterpart")}
          onTalk={() => onTalk("counterpart")}
          onStop={onStop}
        />
      </div>
      <p className="text-center text-xs text-text-muted">{hint}</p>
    </div>
  );
}
