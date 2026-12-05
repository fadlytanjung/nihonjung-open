import { useMutation, useQueryClient } from "@tanstack/react-query";

import { meQueryKey, useMe } from "@/entities/user/useMe";
import { markOnboarding, type MeResponse } from "@/lib/authApi";

export interface OnboardingStep {
  /** Show the step only once `/me` has loaded and the user hasn't dismissed it. */
  show: boolean;
  /** Persist the dismissal server-side (optimistic) so it never reappears on any device. */
  dismiss: () => void;
}

/**
 * Server-backed first-run UI gate, keyed by a stable step id (e.g. "profile" / "kanji" /
 * "translator"). Replaces the old per-device localStorage in PageIntro: the dismissed state lives
 * in the user's `onboarding` map (`/me`), so an intro shown once on phone stays hidden on desktop.
 * Open-ended by design — a future "next next next" tour can reuse the same map with its own keys.
 */
export function useOnboardingStep(key: string): OnboardingStep {
  const qc = useQueryClient();
  const { data: me } = useMe();

  const dismiss = useMutation({
    mutationFn: () => markOnboarding({ [key]: true }),
    onMutate: async () => {
      // Optimistic: flip the key in the cached /me so the banner closes instantly.
      await qc.cancelQueries({ queryKey: meQueryKey });
      const prev = qc.getQueryData<MeResponse>(meQueryKey);
      if (prev) {
        qc.setQueryData<MeResponse>(meQueryKey, {
          ...prev,
          onboarding: { ...prev.onboarding, [key]: true },
        });
      }
      return { prev };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) qc.setQueryData(meQueryKey, ctx.prev); // roll back on failure
    },
    onSuccess: (fresh) => qc.setQueryData(meQueryKey, fresh),
  });

  return {
    // Wait for /me before deciding, so a returning user never gets a flash of the intro.
    show: me !== undefined && !me.onboarding?.[key],
    dismiss: () => dismiss.mutate(),
  };
}
