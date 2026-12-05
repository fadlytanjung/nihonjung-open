import { BookOpen, PenLine } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import type { DueCard } from "@/entities/card/types";
import type { VocabStudyRow } from "@/entities/kanji/api";
import { KanjiExplainTab } from "@/features/kanji/components/KanjiExplainTab";
import { ReadingLines } from "@/features/kanji/components/ReadingLines";
import { SoundPlayButton } from "@/features/kanji/components/SoundPlayButton";
import { useKanjiAudio } from "@/features/kanji/hooks/useKanjiAudio";
import { useKanjiExplain } from "@/features/kanji/hooks/useKanjiExplain";
import { useKanjiStudy } from "@/features/kanji/hooks/useKanjiStudy";
import { animateStrokes, mountStrokeWriter } from "@/features/kanji/hooks/useStrokeWriter";
import { t } from "@/shared/i18n";
import { kanaWithRomaji } from "@/shared/lib/romaji";
import { Button3D } from "@/shared/ui/Button3D";
import { Sheet } from "@/shared/ui/Sheet";
import { cn } from "@/shared/lib/cn";

const MAX_SAMPLES = 3;

type TabId = "learn" | "explain";

interface KanjiStudyModalProps {
  open: boolean;
  onClose: () => void;
  card: DueCard;
  uiLang: string;
  tokensExhausted?: boolean;
  audioExhausted?: boolean;
}

export function KanjiStudyModal({
  open,
  onClose,
  card,
  uiLang,
  tokensExhausted = false,
  audioExhausted = false,
}: KanjiStudyModalProps) {
  const char = card.back.char;
  const [tab, setTab] = useState<TabId>("learn");
  const study = useKanjiStudy(char, open);
  const explain = useKanjiExplain(char, uiLang, open && !tokensExhausted);
  const audio = useKanjiAudio(char);
  const strokeRef = useRef<HTMLDivElement>(null);
  const writerRef = useRef<Awaited<ReturnType<typeof mountStrokeWriter>> | null>(null);
  const [strokeFailed, setStrokeFailed] = useState(false);

  const stopAudio = audio.stop;
  const handleClose = useCallback(() => {
    stopAudio();
    onClose();
  }, [onClose, stopAudio]);

  useEffect(() => {
    if (open) setTab("learn");
  }, [open, char]);

  useEffect(() => {
    if (tokensExhausted && tab === "explain") setTab("learn");
  }, [tokensExhausted, tab]);

  // The card's primary reading, from the kanji row — never the explain call's text, so the
  // button says the same thing before and after the lesson loads (spec 001, AC-001-13).
  const speakText =
    study.data?.primary_reading ??
    card.back.primary_reading ??
    card.back.kun_yomi[0] ??
    card.back.on_yomi[0] ??
    "";

  const samples = useMemo((): VocabStudyRow[] => {
    // The library can hold the same word once per lesson (伺います ×3); show it once — the row
    // key below is surface+reading, and duplicate keys made React warn and reuse rows.
    const seen = new Set<string>();
    const unique = (study.data?.rows ?? []).filter((r) => {
      const id = `${r.surface}|${r.reading}`;
      if (r.locked || seen.has(id)) return false;
      seen.add(id);
      return true;
    });
    return unique.slice(0, MAX_SAMPLES);
  }, [study.data?.rows]);

  useLayoutEffect(() => {
    if (!open || tab !== "learn" || !strokeRef.current) return;
    let cancelled = false;
    const el = strokeRef.current;
    setStrokeFailed(false);

    mountStrokeWriter(el, char)
      .then(async (w) => {
        if (cancelled) {
          // Cleanup ran before the async mount finished — remove the SVG it appended.
          el.innerHTML = "";
          return;
        }
        writerRef.current = w;
        await animateStrokes(w);
      })
      .catch(() => {
        if (!cancelled) {
          setStrokeFailed(true);
          writerRef.current = null;
          el.innerHTML = "";
        }
      });

    return () => {
      cancelled = true;
      writerRef.current = null;
      el.innerHTML = "";
    };
  }, [open, char, tab]);

  const replayStrokes = () => {
    const w = writerRef.current;
    if (w) void animateStrokes(w);
  };

  const playSample = (key: string, text: string) => {
    if (audioExhausted || !text.trim()) return;
    void audio.play(text, key);
  };

  const tabs: { id: TabId; label: string; icon: typeof PenLine; disabled?: boolean }[] = [
    { id: "learn", label: t(uiLang, "study.tabLearn"), icon: PenLine },
    {
      id: "explain",
      label: t(uiLang, "study.tabExplain"),
      icon: BookOpen,
      disabled: tokensExhausted,
    },
  ];

  return (
    <Sheet open={open} onClose={handleClose} hideHeader className="pb-2">
      <div className="flex flex-col gap-3">
        <div className="flex gap-1 rounded-[var(--radius-lg)] bg-surface-2 p-1" role="tablist">
          {tabs.map(({ id, label, icon: Icon, disabled }) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              disabled={disabled}
              title={disabled ? t(uiLang, "quota.smartOrderOff") : undefined}
              className={cn(
                "flex flex-1 items-center justify-center gap-1.5 rounded-md py-2 text-xs font-semibold transition-colors",
                disabled && "cursor-not-allowed opacity-40",
                tab === id
                  ? "bg-primary text-cream shadow-sm"
                  : "text-text-muted hover:text-text",
              )}
              onClick={() => !disabled && setTab(id)}
            >
              <Icon className="size-3.5" aria-hidden />
              {label}
            </button>
          ))}
        </div>

        {tab === "learn" && (
          <>
            <div className="flex flex-col items-center gap-2">
              <div
                className="flex items-center justify-center rounded-[var(--radius-xl)] border-2 border-primary/20 bg-gradient-to-br from-primary/10 via-surface to-voice/10 shadow-sm"
                style={{ width: 200, height: 200 }}
                aria-label={`Stroke order for ${char}`}
              >
                {strokeFailed ? (
                  <span className="font-jp text-7xl font-bold text-text">{char}</span>
                ) : (
                  <div ref={strokeRef} style={{ width: 200, height: 200 }} />
                )}
              </div>
              <ReadingLines
                onYomi={study.data?.on_yomi ?? card.back.on_yomi}
                kunYomi={study.data?.kun_yomi ?? card.back.kun_yomi}
                highlight={speakText}
                uiLang={uiLang}
              />
              <div className="flex flex-wrap items-center justify-center gap-2">
                {study.data?.strokes != null && (
                  <p className="text-[0.6875rem] font-medium text-text-muted">
                    {study.data.strokes} strokes
                  </p>
                )}
                {!strokeFailed && (
                  <button
                    type="button"
                    className="text-xs font-semibold text-primary underline-offset-2 hover:underline"
                    onClick={replayStrokes}
                  >
                    {uiLang === "id" ? "Ulangi animasi" : "Replay strokes"}
                  </button>
                )}
                <SoundPlayButton
                  active={audio.isPlaying("primary")}
                  disabled={audioExhausted || !speakText.trim()}
                  label={
                    speakText.trim() ? `Play reading ${speakText}` : t(uiLang, "study.noReading")
                  }
                  onClick={() => playSample("primary", speakText)}
                />
              </div>
            </div>

            {audio.failed && (
              <p role="alert" className="text-center text-sm text-error">
                {t(uiLang, "study.audioFailed")}
              </p>
            )}

            <div className="flex flex-col gap-2">
              {study.isLoading && samples.length === 0 && (
                <p className="text-center text-sm text-text-muted">{t(uiLang, "study.loadingSamples")}</p>
              )}
              {samples.map((row) => {
                const key = `vocab-${row.surface}-${row.reading}`;
                const reading = row.reading || row.furigana || speakText;
                return (
                  <div
                    key={key}
                    className="flex w-full items-center gap-3 rounded-[var(--radius-lg)] border border-border bg-surface px-3 py-3"
                  >
                    <SoundPlayButton
                      active={audio.isPlaying(key)}
                      disabled={audioExhausted}
                      label={`Play ${row.surface}`}
                      onClick={() => playSample(key, reading)}
                    />
                    <div className="min-w-0 flex-1">
                      <p className="text-base font-semibold text-text">
                        <span className="jp text-text-muted">
                          {kanaWithRomaji(row.furigana ?? row.reading)}
                        </span>{" "}
                        <span className="jp">{row.surface}</span>
                      </p>
                      <p className="text-xs text-text-muted">
                        {(uiLang === "id" ? row.gloss_id : row.gloss_en) ??
                          row.gloss_en ??
                          row.gloss_id ??
                          ""}
                      </p>
                    </div>
                  </div>
                );
              })}
              {!study.isLoading && samples.length === 0 && (
                <p className="text-center text-sm text-text-muted">
                  {uiLang === "id"
                    ? "Belum ada contoh kata — lihat tab Penjelasan."
                    : "No sample words yet — see Explain tab."}
                </p>
              )}
            </div>
          </>
        )}

        {tab === "explain" && (
          <KanjiExplainTab
            data={explain.data}
            isLoading={explain.isLoading}
            uiLang={uiLang}
            blocked={tokensExhausted}
            isError={explain.isError}
            onRetry={() => void explain.refetch()}
          />
        )}

        <Button3D className="w-full" onClick={handleClose}>
          {t(uiLang, "common.close")}
        </Button3D>
      </div>
    </Sheet>
  );
}
