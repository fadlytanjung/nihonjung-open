import { BrainCircuit, Flame, LogOut, Sparkles, Volume2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { useDashboard } from "@/entities/dashboard/useDashboard";
import { OverviewIcons, OverviewStat, OverviewStatsGrid, overviewTone } from "@/features/dashboard/OverviewStats";
import { useQuota } from "@/entities/user/useMe";
import type { UsageBreakdownItem } from "@/lib/authApi";
import { useOnboardingStep } from "@/entities/user/useOnboarding";
import { t as i18nT } from "@/shared/i18n";
import { logout } from "@/lib/authApi";
import { QuotaBlockedCard } from "@/shared/ui/QuotaBlockedCard";
import { Avatar } from "@/shared/ui/Avatar";
import { Button3D } from "@/shared/ui/Button3D";
import { Card } from "@/shared/ui/Card";
import { Skeleton } from "@/shared/ui/Skeleton";
import { PageIntro } from "@/shared/ui/PageIntro";
import { cn } from "@/shared/lib/cn";
import { useAuthStore } from "@/store/authStore";

function fmtNum(n: number): string {
  if (n >= 1000) {
    const k = n / 1000;
    return `${k % 1 === 0 ? k : k.toFixed(1)}k`;
  }
  return String(n);
}

function fmtSeconds(s: number): string {
  if (s >= 60) return `${Math.round(s / 60)}m`;
  return `${s}s`;
}

/** Today's local calendar date as YYYY-MM-DD (to highlight the current weekday). */
function localISODate(): string {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

// Mon→Sun single-letter labels matching the backend's week order.
const DAY_LETTERS = {
  en: ["M", "T", "W", "T", "F", "S", "S"],
  id: ["S", "S", "R", "K", "J", "S", "M"],
} as const;

const STREAK_TONE = {
  // Active = warm fire (orange→amber→yellow gradient on the big flame; warm tint on the dots).
  active: { text: "text-[#F57600]", flame: "text-[#FF9D00]", badge: "bg-[#FF9D00]/12", dot: "bg-[#FF9D00]/18 text-[#FF7A00]" },
  at_risk: { text: "text-warning", flame: "text-warning", badge: "bg-warning/10", dot: "bg-warning/15 text-warning" },
  broken: { text: "text-text-muted", flame: "text-text-muted", badge: "bg-surface-2", dot: "bg-surface-2 text-text-muted" },
} as const;

const OPERATION_LABELS = {
  en: {
    content_generation: "Content generation",
    exercise_improve: "Exercise improve",
    material_ingest: "Material ingest",
    kanji_explain: "Kanji explain",
    kanji_due_rank: "Kanji ranking",
    translator: "Translator",
    translator_tts: "Translator voice",
    translator_stt: "Translator listen",
    stt_stream: "Speaking listen",
    tts_speak: "Speaking voice",
    llm: "Other AI",
  },
  id: {
    content_generation: "Generasi konten",
    exercise_improve: "Perbaikan latihan",
    material_ingest: "Unggah materi",
    kanji_explain: "Penjelasan kanji",
    kanji_due_rank: "Peringkat kanji",
    translator: "Penerjemah",
    translator_tts: "Suara penerjemah",
    translator_stt: "Dengar penerjemah",
    stt_stream: "Dengar berbicara",
    tts_speak: "Suara berbicara",
    llm: "AI lainnya",
  },
} as const;

const COPY = {
  en: {
    today: "Today's usage", tokens: "AI tokens", audio: "Voice audio",
    logout: "Log out", madeBy: "Made with love by",
    streak: "Daily streak", streakBest: "Best", streakGoal: "Goal",
    streakActive: "On fire", streakAtRisk: "At risk — review today!", streakBroken: "Broken",
    cardsToday: "cards today", overview: "Overview", xpToday: "today",
    weekLabel: "This week",
  },
  id: {
    today: "Pemakaian hari ini", tokens: "Token AI", audio: "Audio suara",
    logout: "Keluar", madeBy: "Dibuat dengan cinta oleh",
    streak: "Streak harian", streakBest: "Terbaik", streakGoal: "Target",
    streakActive: "Semangat", streakAtRisk: "Hampir habis — ulang hari ini!", streakBroken: "Putus",
    cardsToday: "kartu hari ini", overview: "Ringkasan", xpToday: "hari ini",
    weekLabel: "Minggu ini",
  },
};

interface MeterProps {
  icon: React.ReactNode;
  label: string;
  used: number;
  limit: number;
  format: (n: number) => string;
  tone: { chip: string; bar: string };
  exhausted?: boolean;
  animate: boolean;
}

function operationLabel(lang: "en" | "id", op: string): string {
  const labels = OPERATION_LABELS[lang];
  return labels[op as keyof typeof labels] ?? labels.llm;
}

function BreakdownRows({
  items,
  format,
  lang,
}: {
  items: UsageBreakdownItem[];
  format: (n: number) => string;
  lang: "en" | "id";
}) {
  if (!items.length) return null;
  return (
    <ul className="mt-1.5 space-y-0.5 pl-9">
      {items.map((item) => (
        <li key={item.operation} className="flex justify-between text-xs text-text-muted">
          <span>{operationLabel(lang, item.operation)}</span>
          <span className="tabular-nums">{format(item.tokens || item.audio_seconds)}</span>
        </li>
      ))}
    </ul>
  );
}

function Meter({ icon, label, used, limit, format, tone, exhausted, animate }: MeterProps) {
  const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  return (
    <div>
      <div className="flex items-center justify-between text-sm">
        <span className="flex items-center gap-2 font-semibold text-text">
          <span className={cn("grid size-7 place-items-center rounded-full", tone.chip)} aria-hidden>
            {icon}
          </span>
          {label}
        </span>
        <span className={cn("tabular-nums", exhausted ? "font-bold text-error" : "text-text-muted")}>
          {format(used)} <span className="opacity-60">/ {format(limit)}</span>
        </span>
      </div>
      <div
        className="mt-2 h-2.5 overflow-hidden rounded-full bg-surface-2"
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label}
      >
        <div
          className={cn(
            "h-full rounded-full transition-[width] duration-700 ease-out",
            exhausted ? "bg-error" : tone.bar,
          )}
          style={{ width: animate ? `${pct}%` : "0%" }}
        />
      </div>
    </div>
  );
}

export function DashboardPage() {
  const user = useAuthStore((s) => s.user);
  const { me, quota, tokensExhausted, audioExhausted, isLoading, error, photoUrl, refreshPhoto } = useQuota();
  const { data: dash, isLoading: dashLoading } = useDashboard();
  const [animate, setAnimate] = useState(false);

  useEffect(() => {
    const t = window.setTimeout(() => setAnimate(true), 80);
    return () => window.clearTimeout(t);
  }, []);

  // The streak celebration is now global + server-driven (AppShell renders it from the
  // notification stream's `streak.earned` frame) so it fires on any screen the moment the day is
  // earned — this page just renders the streak card below.

  const lang = user?.ui_lang === "id" ? "id" : "en";
  const t = COPY[lang];
  const isAdmin = (me?.role ?? user?.role) === "admin";
  const profileIntro = useOnboardingStep("profile");
  const displayName = user?.display_name ?? user?.email?.split("@")[0] ?? "friend";
  return (
    <div className="flex flex-col gap-5 py-4">
      <section className="flex items-center gap-4">
        <Avatar src={photoUrl} name={displayName} size={64} className="shadow-card" onPhotoError={refreshPhoto} />
        <div className="min-w-0">
          <h1 className="truncate font-display text-xl font-extrabold text-text">{displayName}</h1>
          {user?.email && <p className="truncate text-sm text-text-muted">{user.email}</p>}
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-bold capitalize text-primary">
              {me?.role ?? user?.role ?? "learner"}
            </span>
            {(me?.role ?? user?.role) === "admin" && (
              <Link
                to="/admin"
                className="rounded-full bg-accent/10 px-2 py-0.5 text-xs font-bold text-accent hover:bg-accent/20"
              >
                ⚙ Dashboard
              </Link>
            )}
          </div>
        </div>
      </section>

      {profileIntro.show && (
        <PageIntro
          icon={<Sparkles className="size-5" aria-hidden />}
          title={i18nT(lang, "intro.profile.title")}
          description={i18nT(lang, "intro.profile.desc")}
          onClose={profileIntro.dismiss}
        />
      )}

      {(tokensExhausted || audioExhausted) && (
        <QuotaBlockedCard kind={tokensExhausted ? "tokens" : "audio"} compact />
      )}

      {!dash && dashLoading && (
        <Card elevated padding="lg" className="space-y-3">
          <Skeleton className="h-4 w-28" />
          <div className="flex items-center gap-4">
            <Skeleton className="size-20 rounded-2xl" />
            <Skeleton className="h-8 flex-1" />
          </div>
          <div className="flex justify-between gap-1">
            {Array.from({ length: 7 }).map((_, i) => (
              <Skeleton key={i} className="size-8 rounded-full" />
            ))}
          </div>
        </Card>
      )}

      {dash && (() => {
        const tone = STREAK_TONE[dash.streak_state];
        const streakTone =
          dash.streak_state === "active" ? overviewTone.streakActive
            : dash.streak_state === "at_risk" ? overviewTone.streakAtRisk
            : overviewTone.streakBroken;
        const todayIso = localISODate();
        const dayLetters = DAY_LETTERS[lang];
        const totalXp = dash.total_xp ?? 0;
        const xpToday = dash.xp_today ?? 0;
        const streakStatus = t[
          dash.streak_state === "active" ? "streakActive"
            : dash.streak_state === "at_risk" ? "streakAtRisk"
            : "streakBroken"
        ];
        const dayWord = lang === "id" ? "hari" : "days";
        return (
          <Card elevated padding="lg">
            <p className="font-display text-xs font-extrabold uppercase tracking-wider text-text-muted">
              {t.overview}
            </p>

            <div className="mt-4">
            <OverviewStatsGrid>
              <OverviewStat
                icon={OverviewIcons.streak(dash.streak_state)}
                tone={streakTone}
                value={`${dash.streak} ${dayWord}`}
                sublabel={streakStatus}
              />
              <OverviewStat
                icon={<OverviewIcons.xp />}
                tone={overviewTone.xp}
                value={`${fmtNum(totalXp)} XP`}
                sublabel={xpToday > 0 ? `+${xpToday} XP ${t.xpToday}` : undefined}
                ariaLabel={`${fmtNum(totalXp)} experience points`}
              />
              <OverviewStat
                icon={<OverviewIcons.record />}
                tone={overviewTone.record}
                value={`${dash.streak_best} ${t.streakBest}`}
                sublabel={lang === "id" ? "Rekor streak" : "Streak record"}
              />
              <OverviewStat
                icon={<OverviewIcons.daily />}
                tone={overviewTone.daily}
                value={`${dash.cards_done_today} / ${dash.daily_goal}`}
                sublabel={t.cardsToday}
              />
            </OverviewStatsGrid>
            </div>

            <p className="mt-5 font-display text-xs font-extrabold uppercase tracking-wider text-text-muted">
              {t.weekLabel}
            </p>
            <div className="mt-2 flex justify-between gap-1">
              {dash.week.map((d, i) => {
                const isToday = d.date === todayIso;
                return (
                  <div key={d.date} className="flex flex-1 flex-col items-center gap-1.5">
                    <span className="text-[0.65rem] font-bold uppercase text-text-muted">
                      {dayLetters[i]}
                    </span>
                    <span
                      className={cn(
                        "grid size-8 place-items-center rounded-full transition-colors",
                        d.active ? tone.dot : "bg-surface-2 text-text-muted/40",
                        isToday && "ring-2 ring-[#FF7A00]/20 ring-offset-1 ring-offset-surface",
                      )}
                      aria-label={d.active ? "active" : "rest"}
                    >
                      {d.active ? (
                        <Flame className="size-4" fill="currentColor" strokeWidth={1.5} aria-hidden />
                      ) : (
                        <span className="size-1.5 rounded-full bg-current" aria-hidden />
                      )}
                    </span>
                  </div>
                );
              })}
            </div>
          </Card>
        );
      })()}

      <Card elevated padding="lg" className="space-y-4">
        <p className="font-display text-sm font-extrabold uppercase tracking-wide text-text-muted">
          {t.today}
        </p>
        {quota && !isLoading ? (
          <>
            <div>
              <Meter
                icon={<BrainCircuit className="size-4 text-primary" />}
                label={t.tokens}
                used={quota.tokens_used_today}
                limit={quota.daily_token_limit}
                format={fmtNum}
                tone={{ chip: "bg-primary/10", bar: "bg-gradient-to-r from-primary to-success" }}
                exhausted={tokensExhausted}
                animate={animate}
              />
              {isAdmin && (
                <BreakdownRows
                  items={(quota.breakdown ?? []).filter((b) => b.tokens > 0)}
                  format={fmtNum}
                  lang={lang}
                />
              )}
            </div>
            <div>
              <Meter
                icon={<Volume2 className="size-4 text-voice" />}
                label={t.audio}
                used={quota.audio_seconds_used_today}
                limit={quota.daily_audio_limit_seconds}
                format={fmtSeconds}
                tone={{ chip: "bg-voice/10", bar: "bg-gradient-to-r from-voice to-secondary" }}
                exhausted={audioExhausted}
                animate={animate}
              />
              {isAdmin && (
                <BreakdownRows
                  items={(quota.breakdown ?? []).filter((b) => b.audio_seconds > 0)}
                  format={fmtSeconds}
                  lang={lang}
                />
              )}
            </div>
          </>
        ) : (
          <div className="space-y-3">
            <div className="h-2.5 animate-pulse rounded-full bg-surface-2" />
            <div className="h-2.5 animate-pulse rounded-full bg-surface-2" />
          </div>
        )}
      </Card>

      {error && (
        <p className="text-sm text-error" role="alert">
          {String(error)}
        </p>
      )}

      <Button3D
        variant="accent"
        className="mt-1 flex items-center justify-center gap-2"
        onClick={async () => {
          await logout();
          window.location.assign("/login");
        }}
      >
        <LogOut className="size-4" aria-hidden />
        {t.logout}
      </Button3D>

      <footer className="mt-2 flex flex-col items-center gap-1 text-center text-xs text-text-muted">
        <span className="font-medium">v{__APP_VERSION__}</span>
        <span>
          {t.madeBy}{" "}
          <a
            href="https://fjung.vercel.app"
            target="_blank"
            rel="noreferrer"
            className="font-semibold text-primary underline-offset-2 hover:underline"
          >
            fjung
          </a>{" "}
          <span aria-hidden>❤️</span>
        </span>
      </footer>
    </div>
  );
}
