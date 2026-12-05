import { Navigate, useLocation } from "react-router-dom";

import { AuthShell } from "@/app/layout/AuthShell";
import { GoogleSignInButton } from "@/features/auth/components/GoogleSignInButton";
import { MascotJun } from "@/features/auth/components/MascotJun";
import { useAuthStore } from "@/store/authStore";

export function LoginPage() {
  const authed = useAuthStore((s) => !!s.accessToken && !!s.user);
  const location = useLocation() as { state?: { error?: string; from?: string } };

  if (authed) {
    const dest = location.state?.from ?? "/";
    return <Navigate to={dest} replace />;
  }

  return (
    <AuthShell className="items-center justify-center text-center">
      <div className="flex w-full max-w-sm flex-col items-center gap-6">
        <MascotJun />

        <div className="space-y-2">
          <h1 className="font-display text-3xl font-extrabold tracking-tight text-text">
            NihonJung <span aria-hidden>🇯🇵</span>
          </h1>
          <p className="text-base text-text-muted">
            Japanese for travel &amp; life
          </p>
          <p className="jp text-sm text-text-muted">旅 · 仕事 · 暮らしのための日本語</p>
        </div>

        <div className="w-full space-y-3 pt-2">
          <GoogleSignInButton />
          {location.state?.error && (
            <p className="text-sm text-error" role="alert">
              Sign-in failed. Please try again.
            </p>
          )}
        </div>

        <p className="text-xs text-text-muted">invite-only · allowlist</p>
      </div>
    </AuthShell>
  );
}
