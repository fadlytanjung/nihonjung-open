import { useCallback, useEffect, useRef, useState } from "react";

import {
  checkProduction,
  recallSkip,
} from "@/entities/card/api";
import { KANJI_SESSION_LIMIT } from "@/entities/card/sessionLimit";
import type { DueCard, FsrsRating } from "@/entities/card/types";
import { useBootstrapDeck, useDueCards, useReviewMutation } from "@/entities/card/useDueCards";
import type { RecallOutcome, ReviewPhase } from "@/features/kanji/model/types";
import { useRecallHistoryStore } from "@/features/kanji/store/recallHistoryStore";
import { useKanjiSmartOrder } from "@/entities/user/useKanjiSmartOrder";
import { useKanjiSessionState } from "@/features/kanji/store/sessionStateStore";
import { useQuota } from "@/entities/user/useMe";
import { feedbackComplete, feedbackCorrect, feedbackTap, feedbackWrong } from "@/shared/lib/feedback";
import { normalizeSpeechAnswer } from "@/shared/lib/speechAnswer";
import { t } from "@/shared/i18n";
import { useAuthStore } from "@/store/authStore";

function queueFingerprint(items: DueCard[]): string {
  return items.map((i) => i.id).join(",");
}

export function useReviewSession() {
  const { smartOrder, isLoading: prefsLoading } = useKanjiSmartOrder();
  const { tokensExhausted } = useQuota();
  const effectiveSmartOrder = smartOrder && !tokensExhausted;
  const { data, isLoading, isFetching, error, refetch } = useDueCards(
    KANJI_SESSION_LIMIT,
    effectiveSmartOrder,
    !prefsLoading,
  );
  const bootstrap = useBootstrapDeck();
  const review = useReviewMutation();
  const recordHistory = useRecallHistoryStore((s) => s.record);
  const sessionStore = useKanjiSessionState();

  const [queue, setQueue] = useState<DueCard[]>([]);
  const [index, setIndex] = useState(0);
  const [phase, setPhase] = useState<ReviewPhase>("recall");
  const [answer, setAnswer] = useState("");
  const [outcome, setOutcome] = useState<RecallOutcome | null>(null);
  const [productionCorrect, setProductionCorrect] = useState<boolean | null>(null);
  const [feedback, setFeedback] = useState<"idle" | "correct" | "wrong">("idle");
  const [studyOpen, setStudyOpen] = useState(false);
  const [checking, setChecking] = useState(false);
  const [voiceHint, setVoiceHint] = useState<string | null>(null);
  const [lastCheckMode, setLastCheckMode] = useState<"production" | "spoken">("production");
  const uiLang = useAuthStore((s) => s.user?.ui_lang ?? "en");

  // done + completedCount live in a module-level Zustand store so navigating
  // away and back preserves the "session complete" screen until the user
  // explicitly restarts.
  const done = sessionStore.done;
  const completedCount = sessionStore.completedCount;

  const bootstrappedRef = useRef(false);
  const queueKeyRef = useRef(sessionStore.queueKey);

  useEffect(() => {
    if (!data?.items) return;

    // Brand-new / still-empty deck: the bootstrap effect below mints cards and a refetch
    // follows. Stay empty meanwhile (no sticky flag) and let the deck fill in.
    if (data.deck_size === 0) {
      setQueue([]);
      return;
    }

    const stored = useKanjiSessionState.getState();

    // Preserve a *real* session-complete summary (the user actually reviewed cards this session)
    // across navigation/refetch until they restart. A merely-empty due set is NOT sticky — it's
    // driven live by `!current` below — so a transient empty response can never strand the user
    // on an empty screen while the server still has due cards waiting.
    if (stored.done && stored.completedCount > 0) return;

    if (data.items.length === 0) {
      // Nothing due right now → caught-up empty state (rendered from `!current`, no flag).
      setQueue([]);
      return;
    }

    // Stable session identity: the server's frozen session id when present (personalized),
    // else a fingerprint of the card ids (plain /due fallback). Using the session id means a
    // hard reload restores the SAME set and resumes at the server-tracked position.
    const key = data.session?.id ?? queueFingerprint(data.items);

    // We have due cards → load them. `begin` clears any leftover/stale `done` so the cards
    // actually render (the bug: a stale done hid a freshly-due deck).
    setQueue(data.items);
    const resuming = !stored.done && stored.queueKey === key;
    if (resuming) {
      // Same queue mid-session — restore in-memory position, clamped to the length.
      const safeIndex = Math.min(stored.index, data.items.length - 1);
      queueKeyRef.current = key;
      setIndex(safeIndex);
      sessionStore.begin(safeIndex, key);
    } else {
      // New session (or a hard reload): resume at the server-reported completed count so the
      // learner lands on the next unreviewed card, not card 1.
      const startIndex = data.session
        ? Math.min(Math.max(0, data.session.completed), data.items.length - 1)
        : 0;
      queueKeyRef.current = key;
      setIndex(startIndex);
      sessionStore.begin(startIndex, key);
      setPhase("recall");
      setAnswer("");
      setOutcome(null);
      setProductionCorrect(null);
      setFeedback("idle");
      setStudyOpen(false);
      setVoiceHint(null);
    }
  }, [data?.items, done]);

  useEffect(() => {
    if (bootstrappedRef.current || isLoading || !data) return;
    if (data.deck_size === 0) {
      bootstrappedRef.current = true;
      bootstrap.mutate(KANJI_SESSION_LIMIT);
    }
  }, [isLoading, data?.deck_size, bootstrap.mutate]);

  const current = queue[index] ?? null;

  // "Preparing" = the deck is empty but we're still trying to fill it: the initial fetch, the
  // one-time bootstrap mint, or the refetch that follows it. We surface this as loading so the
  // user sees a spinner (not a misleading "no cards" empty state) until cards actually arrive.
  // Once bootstrap has settled and the deck is *still* empty (e.g. no source material yet), we
  // stop preparing and fall through to a real empty state.
  const bootstrapSettled = bootstrap.isSuccess || bootstrap.isError;
  const deckEmpty = (data?.deck_size ?? 0) === 0;
  const preparing = bootstrap.isPending || (deckEmpty && (!bootstrapSettled || isFetching));

  const reveal = useCallback(
    (o: RecallOutcome, answerText: string | null, correct: boolean | null) => {
      if (!current) return;
      setOutcome(o);
      setProductionCorrect(correct);
      setPhase("reveal");
      setFeedback(o === "correct" ? "correct" : o === "wrong" ? "wrong" : "idle");
      if (o === "correct") feedbackCorrect();
      else if (o === "wrong") feedbackWrong();
      else feedbackTap();
      recordHistory({
        card_id: current.id,
        kanji_char: current.back.char,
        outcome: o,
        answer_text: answerText,
      });
      setStudyOpen(true);
    },
    [current, recordHistory],
  );

  const check = useCallback(
    async (answerOverride?: string, mode: "production" | "spoken" = "production") => {
      if (!current || checking) return;
      const submitted = (answerOverride ?? answer).trim();
      if (!submitted) return;
      if (answerOverride !== undefined) setAnswer(answerOverride);
      setLastCheckMode(mode);
      setVoiceHint(null);
      setChecking(true);
      try {
        const result = await checkProduction({
          card_id: current.id,
          answer: submitted,
          mode,
        });
        reveal(result.correct ? "correct" : "wrong", submitted, result.correct);
      } catch {
        reveal("wrong", submitted, false);
      } finally {
        setChecking(false);
      }
    },
    [answer, checking, current, reveal],
  );

  /** Voice recall: STT transcript → romaji→kana normalize (rejecting an echoed prompt kanji)
      → check via `/srs/check` (mode=spoken). Transcription is decoupled from checking. */
  const submitVoice = useCallback(
    (transcript: string) => {
      if (!current) return;
      const parsed = normalizeSpeechAnswer(transcript, current.front.char);
      if (!parsed.ok) {
        const key = parsed.reason === "echoed_kanji" ? "recall.sttEcho" : "recall.sttEmpty";
        setVoiceHint(
          t(uiLang, key, parsed.heard ? { heard: parsed.heard } : undefined),
        );
        return;
      }
      void check(parsed.answer, "spoken");
    },
    [check, current, uiLang],
  );

  const skip = useCallback(async () => {
    if (!current || checking) return;
    setChecking(true);
    try {
      await recallSkip({
        card_id: current.id,
        reviewed_at: new Date().toISOString(),
      });
    } catch {
      /* still reveal locally */
    } finally {
      setChecking(false);
    }
    reveal("skipped", null, null);
  }, [checking, current, reveal]);

  const rate = useCallback(
    async (rating: FsrsRating) => {
      if (!current || review.isPending) return;
      setFeedback(rating >= 3 ? "correct" : "wrong");
      await review.mutateAsync({
        card_id: current.id,
        rating,
        reviewed_at: new Date().toISOString(),
        mode: lastCheckMode,
        spoken_reading: lastCheckMode === "spoken" ? answer || undefined : undefined,
        production_answer: lastCheckMode === "production" && outcome !== "skipped" ? answer || undefined : undefined,
        production_correct: productionCorrect ?? undefined,
      });
      window.setTimeout(() => {
        setFeedback("idle");
        setPhase("recall");
        setAnswer("");
        setOutcome(null);
        setProductionCorrect(null);
        setStudyOpen(false);
        if (index + 1 >= queue.length) {
          sessionStore.setDone(queue.length, queueKeyRef.current);
          feedbackComplete();
          void refetch();
        } else {
          const next = index + 1;
          setIndex(next);
          sessionStore.setProgress(next, queueKeyRef.current);
        }
      }, rating >= 3 ? 420 : 650);
    },
    [answer, current, index, lastCheckMode, outcome, productionCorrect, queue.length, refetch, review, sessionStore],
  );

  const restart = useCallback(() => {
    queueKeyRef.current = "";
    sessionStore.reset();
    setIndex(0);
    setPhase("recall");
    setAnswer("");
    setOutcome(null);
    setProductionCorrect(null);
    setStudyOpen(false);
    setVoiceHint(null);
    void refetch();
  }, [refetch, sessionStore]);

  const setAnswerClearingHint = useCallback((v: string) => {
    setVoiceHint(null);
    setAnswer(v);
  }, []);

  return {
    current,
    index,
    total: queue.length,
    phase,
    answer,
    setAnswer: setAnswerClearingHint,
    outcome,
    feedback,
    done,
    completedCount,
    isLoading: isLoading || preparing,
    error,
    check,
    submitVoice,
    skip,
    checking,
    rate,
    studyOpen,
    setStudyOpen,
    ratingPending: review.isPending,
    deckSize: data?.deck_size ?? 0,
    totalDue: data?.total_due ?? 0,
    remainingInSession: Math.max(0, queue.length - index),
    voiceHint,
    restart,
  };
}
