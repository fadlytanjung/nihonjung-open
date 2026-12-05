import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, Check, Lock, Play } from "lucide-react";

import type { ChapterNode } from "@/entities/lessons/types";
import { t, useLang, type Lang } from "@/shared/i18n";
import { Button3D } from "@/shared/ui/Button3D";
import { Sheet } from "@/shared/ui/Sheet";
import { Skeleton } from "@/shared/ui/Skeleton";
import { cn } from "@/shared/lib/cn";

import { useLessonsPath } from "./hooks";

/** Strip a redundant "Bab 1 ·" / "Chapter 1 ·" prefix when the node label already carries the number. */
function chapterNodeTitle(lang: Lang, node: ChapterNode): string {
  const label = t(lang, "lessons.chapterNo", { n: node.chapter_no });
  const raw = (lang === "id" ? node.title_id : node.title_en || node.title_id)?.trim();
  if (!raw) return label;
  const stripped = raw.replace(/^(Bab|Chapter)\s*\d+\s*[·—\-]\s*/i, "").trim();
  return stripped ? `${label} · ${stripped}` : label;
}

/** The learning path — a vertical trail of Chapter (Bab) nodes (FE 31). One node per chapter with
 * segmented part progress; tapping the current node opens a start popover (no accidental launch). */
export function LessonsPathPage() {
  const lang = useLang();
  const { data, isLoading, error } = useLessonsPath();
  const [picked, setPicked] = useState<ChapterNode | null>(null);
  const online = typeof navigator === "undefined" || navigator.onLine;

  if (isLoading) {
    return (
      <div className="space-y-4 py-6">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="mx-auto h-24 w-full max-w-sm rounded-[var(--radius-lg)]" />
        ))}
      </div>
    );
  }

  const chapters = data?.chapters ?? [];
  if (error && chapters.length === 0) {
    return <PathEmpty />;
  }
  if (chapters.length === 0) return <PathEmpty />;

  return (
    <div className="py-4">
      {!online && (
        <p className="mb-3 rounded-[var(--radius-md)] bg-surface-2 px-3 py-2 text-center text-sm text-text-muted">
          ⚠ {t(lang, "lessons.offline")}
        </p>
      )}
      <ol className="flex flex-col items-stretch gap-3">
        {chapters.map((c) => (
          <LessonNode key={c.chapter_id} node={c} onPick={() => setPicked(c)} />
        ))}
      </ol>
      <StartLessonSheet node={picked} onClose={() => setPicked(null)} />
    </div>
  );
}

function LessonNode({ node, onPick }: { node: ChapterNode; onPick: () => void }) {
  const lang = useLang();
  const locked = node.state === "locked";
  const done = node.state === "done";
  const title = chapterNodeTitle(lang, node);

  return (
    <li>
      <button
        type="button"
        onClick={onPick}
        aria-disabled={locked && node.parts_total === 0}
        className={cn(
          "flex w-full items-center gap-3 rounded-[var(--radius-lg)] border p-4 text-left transition-colors",
          done && "border-success/40 bg-success/5",
          node.state === "active" && "border-primary bg-surface shadow-[var(--shadow-card)]",
          locked && "border-border bg-surface-2 opacity-70",
        )}
      >
        <span
          className={cn(
            "flex size-12 shrink-0 items-center justify-center rounded-full",
            done && "bg-success text-white",
            node.state === "active" && "bg-primary text-white",
            locked && "bg-border text-text-muted",
          )}
          aria-hidden
        >
          {done ? <Check className="size-6" /> : locked ? <Lock className="size-5" /> : <Play className="size-6" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-bold text-text">{title}</span>
          {node.parts_total > 0 ? (
            <PartPips total={node.parts_total} done={node.completed_parts} />
          ) : (
            <span className="text-xs text-text-muted">{t(lang, "lessons.empty.title")}</span>
          )}
        </span>
        {node.state !== "locked" && node.xp > 0 && (
          <span className="shrink-0 text-xs font-semibold text-text-muted">+{node.xp} XP</span>
        )}
      </button>
    </li>
  );
}

function PartPips({ total, done }: { total: number; done: number }) {
  const lang = useLang();
  return (
    <span className="mt-1 flex items-center gap-1.5">
      {Array.from({ length: total }).map((_, i) => (
        <span
          key={i}
          className={cn("h-1.5 w-5 rounded-full", i < done ? "bg-success" : "bg-border")}
          aria-hidden
        />
      ))}
      <span className="ml-1 text-xs text-text-muted">
        {t(lang, "lessons.parts", { done, total })}
      </span>
    </span>
  );
}

function StartLessonSheet({ node, onClose }: { node: ChapterNode | null; onClose: () => void }) {
  const lang = useLang();
  const navigate = useNavigate();
  if (!node) return null;
  const locked = node.state === "locked";
  const title = chapterNodeTitle(lang, node);
  const remaining = Math.max(node.total - node.completed, 0);

  return (
    <Sheet open={!!node} onClose={onClose} hideHeader>
      {locked ? (
        <div className="space-y-3 px-1 pb-2 text-center">
          <p className="text-lg font-bold text-text">🔒 {t(lang, "lessons.locked.title")}</p>
          <p className="text-sm text-text-muted">{t(lang, "lessons.locked.body")}</p>
          <Button3D variant="ghost" className="w-full" onClick={onClose}>
            {t(lang, "lessons.locked.ok")}
          </Button3D>
        </div>
      ) : (
        <div className="space-y-3 px-1 pb-2">
          <div className="flex items-center gap-2 text-text">
            <BookOpen className="size-5 text-primary" aria-hidden />
            <span className="font-bold">{title}</span>
          </div>
          <p className="text-sm text-text-muted">
            {t(lang, "lessons.popover.count", { count: remaining, xp: Math.max(remaining * 10, 0) })}
          </p>
          {node.completed_parts > 0 && (
            <p className="text-xs text-text-muted">
              {t(lang, "lessons.parts", { done: node.completed_parts, total: node.parts_total })}
            </p>
          )}
          <Button3D
            className="w-full"
            onClick={() => navigate(`/learn/${node.chapter_id}`)}
          >
            {node.state === "done" ? t(lang, "lessons.replay") : t(lang, "lessons.start")}
          </Button3D>
        </div>
      )}
    </Sheet>
  );
}

function PathEmpty() {
  const lang = useLang();
  return (
    <div className="flex flex-col items-center gap-3 py-16 text-center">
      <BookOpen className="size-12 text-text-muted" aria-hidden />
      <p className="text-lg font-bold text-text">{t(lang, "lessons.empty.title")}</p>
      <p className="text-sm text-text-muted">{t(lang, "lessons.empty.body")}</p>
    </div>
  );
}
