import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef } from "react";

import { isAudioExhausted, isTokensExhausted, tokenGenkiFraction } from "@/entities/user/quota";
import { fetchMe, type MeQuota, type MeResponse } from "@/lib/authApi";

export const meQueryKey = ["me"] as const;

export function useMe() {
  return useQuery({
    queryKey: meQueryKey,
    queryFn: fetchMe,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    placeholderData: keepPreviousData,
  });
}

export interface QuotaSnapshot {
  me: MeResponse | undefined;
  quota: MeQuota | undefined;
  photoUrl: string | null;
  refreshPhoto: () => void;
  tokensExhausted: boolean;
  audioExhausted: boolean;
  tokenGenki: number;
  isLoading: boolean;
  error: Error | null;
}

/** @deprecated Use useQuota().photoUrl — kept so call sites can migrate gradually. */
export function usePhotoUrl() {
  const { photoUrl, refreshPhoto, isLoading, me } = useQuota();
  return { photoUrl, refreshPhoto, photoLoading: isLoading && !me };
}

/** Derived quota flags for gating metered UI (genki / come-back-tomorrow). */
export function useQuota(): QuotaSnapshot {
  const qc = useQueryClient();
  const { data: me, isLoading, error } = useMe();
  const lastRefresh = useRef(0);
  const refreshPhoto = useCallback(() => {
    const now = Date.now();
    if (now - lastRefresh.current < 10_000) return;
    lastRefresh.current = now;
    void qc.invalidateQueries({ queryKey: meQueryKey });
  }, [qc]);
  const quota = me?.quota;
  return {
    me,
    quota,
    photoUrl: me?.photo_url ?? null,
    refreshPhoto,
    tokensExhausted: quota ? isTokensExhausted(quota) : false,
    audioExhausted: quota ? isAudioExhausted(quota) : false,
    tokenGenki: quota ? tokenGenkiFraction(quota) : 1,
    isLoading,
    error: error ?? null,
  };
}

/** Call after a 429 quota_exceeded so meters + gates refresh immediately. */
export function useInvalidateMe() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: meQueryKey });
}
