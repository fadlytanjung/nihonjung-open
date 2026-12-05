import { motion } from "motion/react";
import { useEffect, useState } from "react";

import type { DueCard } from "@/entities/card/types";
import { KanaInput } from "@/features/kanji/components/KanaInput";
import { MasteryPetalsFromState } from "@/features/kanji/components/MasteryPetals";
import { VoiceMicIcon } from "@/features/kanji/components/VoiceMicIcon";
import { useSpeechRecall } from "@/features/kanji/hooks/useSpeechRecall";
import { feedbackTap } from "@/shared/lib/feedback";
import { toReading, type ImeCandidate } from "@/shared/lib/ime";
import { t, useLang } from "@/shared/i18n";
import { Button3D } from "@/shared/ui/Button3D";
import { Card } from "@/shared/ui/Card";

interface RecallPanelProps {
  card: DueCard;
  index: number;
  total: number;
  answer: string;
  onAnswerChange: (v: string) => void;
  /** `reading` is the field's text with any picked candidate turned back into kana. */
  onCheck: (reading: string) => void;
  onVoiceResult: (transcript: string) => void;
  onSkip: () => void;
  checking?: boolean;
  voiceHint?: string | null;
}

export function RecallPanel({
  card,
  index,
  total,
  answer,
  onAnswerChange,
  onCheck,
  onVoiceResult,
  onSkip,
  checking,
  voiceHint,
}: RecallPanelProps) {
  // Voice recall is one tap: speak → VAD auto-stops → transcript auto-submits into check → reveal.
  // Bias the recognizer toward this card's own readings so short kana ("いま") isn't misheard
  // ("マ") — it nudges recognition, it can't fake a correct answer (see backend provider).
  const keyterms = [
    ...card.back.on_yomi,
    ...card.back.kun_yomi,
    card.back.primary_reading ?? "",
    card.back.char,
  ].filter(Boolean);
  const speech = useSpeechRecall(onVoiceResult, keyterms);
  const lang = useLang();

  // Candidates picked from the bar on this card. The answer is a reading, so a picked 何 is
  // submitted as なに (spec 003, AC-003-10).
  const [picks, setPicks] = useState<ImeCandidate[]>([]);
  useEffect(() => setPicks([]), [card.id]);
  useEffect(() => {
    if (!answer) setPicks([]);
  }, [answer]);
  const submit = () => onCheck(toReading(answer, picks));

  const sttErrorMsg = speech.error
    ? speech.error === "not-allowed"
      ? t(lang, "recall.sttDenied")
      : speech.error === "no-speech"
        ? t(lang, "recall.sttNoSpeech")
        : speech.error === "quota"
          ? t(lang, "recall.sttQuota")
          : t(lang, "recall.sttError")
    : null;

  return (
    <motion.div
      initial={{ opacity: 0, y: 16, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: -10, scale: 0.97 }}
      transition={{ type: "spring", stiffness: 360, damping: 30 }}
    >
    <Card elevated padding="lg" className="flex min-h-[280px] flex-col items-center justify-between gap-4 text-center">
      <div className="flex w-full items-center justify-between text-sm font-semibold text-text-muted">
        <span>
          {index + 1} / {total}
        </span>
        <span className="font-display text-xs uppercase tracking-wide">
          {speech.listening
            ? (speech.partial || t(lang, "recall.listening"))
            : speech.processing
              ? t(lang, "recall.processing")
              : t(lang, "recall.prompt")}
        </span>
      </div>

      <div className="flex flex-col items-center gap-3 py-2">
        <p className="font-jp text-[clamp(4rem,18vw,5.5rem)] font-bold leading-none text-text">
          {card.front.char}
        </p>
        <MasteryPetalsFromState fsrsState={card.fsrs_state} />
      </div>

      {speech.listening && (
        <p className="sr-only" role="status" aria-live="assertive">
          {t(lang, "recall.listenLive")}
        </p>
      )}

      <div className="w-full space-y-3">
        {(voiceHint ?? sttErrorMsg) && (
          <p className="rounded-[var(--radius-lg)] bg-warning/10 px-3 py-2 text-sm text-text" role="alert">
            {voiceHint ?? sttErrorMsg}
          </p>
        )}
        <KanaInput
          value={answer}
          onChange={onAnswerChange}
          onSubmit={submit}
          disabled={checking}
          cardChar={card.front.char}
          onPick={(c) => setPicks((p) => [...p, c])}
        />
        <div className="flex items-stretch gap-2">
          {speech.supported && (
            <Button3D
              variant="voice"
              aria-label={speech.listening ? t(lang, "recall.stop") : t(lang, "recall.speak")}
              aria-pressed={speech.listening}
              disabled={checking || speech.processing}
              onClick={() => { feedbackTap(); speech.listening ? speech.stop() : void speech.start(); }}
              className="!w-14 !flex-none !px-0"
            >
              <VoiceMicIcon
                listening={speech.listening}
                processing={speech.processing}
                className="size-6"
              />
            </Button3D>
          )}
          {/* Disabled only while a check is in flight — never on empty input — so the 3D
              edge doesn't appear/disappear as you type (stable height, no CLS). An empty
              Check is a no-op in the session hook. */}
          <Button3D className="flex-1" onClick={() => { feedbackTap(); submit(); }} disabled={checking}>
            {t(lang, "recall.check")}
          </Button3D>
        </div>
        <button
          type="button"
          className="text-sm font-medium text-text-muted underline-offset-2 hover:underline"
          onClick={() => { feedbackTap(); onSkip(); }}
          disabled={checking}
        >
          {t(lang, "recall.dontKnow")}
        </button>
      </div>
    </Card>
    </motion.div>
  );
}
