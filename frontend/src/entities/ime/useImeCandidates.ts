import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { fetchImeCandidates } from "@/entities/ime/api";
import { localCandidates, trailingKana, type ImeCandidate } from "@/shared/lib/ime";

const DEBOUNCE_MS = 150;

/**
 * Candidates for the text at the end of a kana field (spec 003): the katakana spelling at
 * once, then the library's kanji words after a short pause in typing. A failed or slow request
 * just means fewer candidates — typing is never blocked.
 */
export function useImeCandidates(value: string, enabled = true): ImeCandidate[] {
  const kana = enabled ? trailingKana(value) : "";
  const [settled, setSettled] = useState(kana);

  useEffect(() => {
    const id = window.setTimeout(() => setSettled(kana), DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [kana]);

  const { data } = useQuery({
    queryKey: ["ime", "candidates", settled],
    queryFn: () => fetchImeCandidates(settled),
    enabled: settled.length > 0,
    staleTime: 10 * 60_000,
    retry: false,
    placeholderData: keepPreviousData,
  });

  return useMemo(() => {
    if (!kana) return [];
    // Server rows describe `settled`; only use them while that is still what is typed.
    const remote = settled === kana ? (data?.items ?? []) : [];
    const local = localCandidates(kana);
    const seen = new Set(remote.map((c) => c.surface));
    return [...remote, ...local.filter((c) => !seen.has(c.surface))];
  }, [kana, settled, data]);
}
