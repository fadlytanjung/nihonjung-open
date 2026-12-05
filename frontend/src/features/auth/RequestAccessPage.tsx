import { Link } from "react-router-dom";

import { AuthShell } from "@/app/layout/AuthShell";
import { Button } from "@/shared/ui/Button";
import { MascotJun } from "@/features/auth/components/MascotJun";

export function RequestAccessPage() {
  return (
    <AuthShell className="items-center justify-center text-center">
      <div className="flex w-full max-w-sm flex-col items-center gap-6">
        <MascotJun size="sm" />

        <div className="space-y-2">
          <h1 className="font-display text-2xl font-extrabold text-text">
            Ask for access
          </h1>
          <p className="text-base text-text-muted">
            NihonJung is invite-only. Your Google account isn&apos;t on the allowlist yet —
            reach out to the owner to get added.
          </p>
        </div>

        <Link to="/login" className="w-full">
          <Button variant="ghost" size="lg" className="w-full">
            Back to sign in
          </Button>
        </Link>
      </div>
    </AuthShell>
  );
}
