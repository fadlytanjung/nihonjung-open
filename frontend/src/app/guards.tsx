import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useMe } from "@/entities/user/useMe";
import { FullScreenSpinner } from "@/shared/ui/Spinner";
import { useAuthStore } from "@/store/authStore";

export function RequireAuth() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);
  const location = useLocation();

  // Auth bootstrap happens at RootGate before protected routes render.
  if (!accessToken || !user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  return <Outlet />;
}

export function RequireRole({ role }: { role: "admin" | "learner" }) {
  const user = useAuthStore((s) => s.user);

  if (!user) return <FullScreenSpinner />;
  if (user.role !== role) return <Navigate to="/" replace />;

  return <Outlet />;
}

/** Exam practice (spec 005, AC-005-1): only for users with `/me.exam_access` (admins always).
 * Everyone else is sent home; the server answers 403 `exam_not_enabled` regardless. */
export function RequireExamAccess() {
  const { data: me, isLoading } = useMe();
  if (isLoading && !me) return <FullScreenSpinner />;
  if (!me?.exam_access) return <Navigate to="/" replace />;
  return <Outlet />;
}
