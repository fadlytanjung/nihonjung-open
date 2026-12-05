import { lazy, Suspense, useEffect, useState } from "react";
import { createBrowserRouter, Navigate, Outlet, useNavigate } from "react-router-dom";

import { AppShell } from "@/app/layout/AppShell";
import { RequireAuth, RequireExamAccess, RequireRole } from "@/app/guards";
import { exchangeGoogleCode } from "@/lib/authApi";
import { readGoogleCallback, redirectUri } from "@/lib/googleOauth";
import { LoginPage } from "@/features/auth/LoginPage";
import { RequestAccessPage } from "@/features/auth/RequestAccessPage";
import { RouteError } from "@/shared/ui/RouteError";
import { FullScreenSpinner } from "@/shared/ui/Spinner";
import { useAuthStore } from "@/store/authStore";

const DashboardPage = lazy(() =>
  import("@/pages/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);
const KanjiPage = lazy(() =>
  import("@/pages/KanjiPage").then((m) => ({ default: m.KanjiPage })),
);
const PlaceholderPage = lazy(() =>
  import("@/pages/PlaceholderPage").then((m) => ({ default: m.PlaceholderPage })),
);
const TranslatorPage = lazy(() =>
  import("@/features/translator").then((m) => ({ default: m.TranslatorPage })),
);
const TutorPage = lazy(() =>
  import("@/features/tutor").then((m) => ({ default: m.TutorPage })),
);
const AdminShell = lazy(() =>
  import("@/features/admin/AdminShell").then((m) => ({ default: m.AdminShell })),
);
const UploadsPage = lazy(() =>
  import("@/features/admin/UploadsPage").then((m) => ({ default: m.UploadsPage })),
);
const MaterialsPage = lazy(() =>
  import("@/features/admin/MaterialsPage").then((m) => ({ default: m.MaterialsPage })),
);
const ChaptersPage = lazy(() =>
  import("@/features/admin/ChaptersPage").then((m) => ({ default: m.ChaptersPage })),
);
const ChapterDetailPage = lazy(() =>
  import("@/features/admin/ChapterDetailPage").then((m) => ({ default: m.ChapterDetailPage })),
);
const ReportsPage = lazy(() =>
  import("@/features/admin/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
const TutorAccessPage = lazy(() =>
  import("@/features/admin/TutorAccessPage").then((m) => ({ default: m.TutorAccessPage })),
);
const ExamAccessPage = lazy(() =>
  import("@/features/admin/ExamAccessPage").then((m) => ({ default: m.ExamAccessPage })),
);
const UsagePage = lazy(() =>
  import("@/features/admin/UsagePage").then((m) => ({ default: m.UsagePage })),
);
const ExamRunnerPage = lazy(() =>
  import("@/features/exam/ExamRunnerPage").then((m) => ({ default: m.ExamRunnerPage })),
);
const ExamReviewPage = lazy(() =>
  import("@/features/exam/ExamReviewPage").then((m) => ({ default: m.ExamReviewPage })),
);
const ExamHomePage = lazy(() =>
  import("@/features/exam/ExamHomePage").then((m) => ({ default: m.ExamHomePage })),
);
const LessonsPathPage = lazy(() =>
  import("@/features/lessons/LessonsPathPage").then((m) => ({ default: m.LessonsPathPage })),
);
const LessonPlayer = lazy(() =>
  import("@/features/lessons/player/LessonPlayer").then((m) => ({ default: m.LessonPlayer })),
);

/**
 * Google OAuth redirect_uri lands on `/`. Exchange the code before rendering
 * protected routes; show a spinner while the exchange is in flight.
 */
function OAuthBootstrap() {
  const setAuth = useAuthStore((s) => s.setAuth);
  const navigate = useNavigate();
  const [phase, setPhase] = useState<"checking" | "ready">("checking");

  useEffect(() => {
    const cb = readGoogleCallback();
    if (cb && "code" in cb) {
      exchangeGoogleCode(cb.code, redirectUri())
        .then((r) =>
          setAuth({ accessToken: r.access_token, refreshToken: r.refresh_token, user: r.user }),
        )
        .catch((e) => {
          const msg = String(e);
          if (msg.includes("forbidden") || msg.includes("not_allowed")) {
            navigate("/request-access", { replace: true });
          } else {
            navigate("/login", { replace: true, state: { error: msg } });
          }
        })
        .finally(() => setPhase("ready"));
      return;
    }
    if (cb && "error" in cb) {
      navigate("/login", { replace: true, state: { error: cb.error } });
    }
    setPhase("ready");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (phase === "checking") return <FullScreenSpinner />;
  return <Outlet />;
}

export const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  { path: "/request-access", element: <RequestAccessPage /> },
  {
    path: "/",
    element: <OAuthBootstrap />,
    children: [
      {
        element: <RequireAuth />,
        children: [
          {
            // Admin console: desktop, outside the mobile AppShell, admin-only (server enforces too).
            element: <RequireRole role="admin" />,
            children: [
              {
                path: "admin",
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <AdminShell />
                  </Suspense>
                ),
                children: [
                  { index: true, element: <Navigate to="/admin/usage" replace /> },
                  {
                    path: "usage",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><UsagePage /></Suspense>
                    ),
                  },
                  {
                    path: "tutor-access",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><TutorAccessPage /></Suspense>
                    ),
                  },
                  {
                    path: "exam-access",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><ExamAccessPage /></Suspense>
                    ),
                  },
                  {
                    path: "uploads",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><UploadsPage /></Suspense>
                    ),
                  },
                  {
                    path: "materials",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><MaterialsPage /></Suspense>
                    ),
                  },
                  {
                    path: "chapters",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><ChaptersPage /></Suspense>
                    ),
                  },
                  {
                    path: "chapters/:chapterId",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><ChapterDetailPage /></Suspense>
                    ),
                  },
                  {
                    path: "reports",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}><ReportsPage /></Suspense>
                    ),
                  },
                ],
              },
            ],
          },
          {
            // Lesson player: full-screen immersive runner (its own header), OUTSIDE the AppShell
            // tab-bar chrome (FE 32 §1).
            path: "learn/:chapterId",
            element: (
              <Suspense fallback={<FullScreenSpinner />}>
                <LessonPlayer />
              </Suspense>
            ),
          },
          {
            // Exam runner (spec 005): full-screen like the lesson player, outside the tab bar.
            element: <RequireExamAccess />,
            children: [
              {
                path: "exam/run/:sessionId",
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <ExamRunnerPage />
                  </Suspense>
                ),
              },
            ],
          },
          {
            element: <AppShell />,
            errorElement: <RouteError />,
            children: [
              {
                index: true,
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <DashboardPage />
                  </Suspense>
                ),
              },
              {
                path: "learn",
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <LessonsPathPage />
                  </Suspense>
                ),
              },
              {
                path: "tutor",
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <TutorPage />
                  </Suspense>
                ),
              },
              {
                path: "translator",
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <TranslatorPage />
                  </Suspense>
                ),
              },
              {
                // Exam practice (spec 005): visible only with `/me.exam_access`.
                element: <RequireExamAccess />,
                children: [
                  {
                    path: "exam",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}>
                        <ExamHomePage />
                      </Suspense>
                    ),
                  },
                  {
                    path: "exam/review",
                    element: (
                      <Suspense fallback={<FullScreenSpinner />}>
                        <ExamReviewPage />
                      </Suspense>
                    ),
                  },
                ],
              },
              {
                path: "kanji",
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <KanjiPage />
                  </Suspense>
                ),
              },
              {
                path: "grammar",
                element: (
                  <Suspense fallback={<FullScreenSpinner />}>
                    <PlaceholderPage
                      titleKey="nav.learn"
                      descKey="placeholder.learnDesc"
                      requiresTokens
                    />
                  </Suspense>
                ),
              },
            ],
          },
        ],
      },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);
