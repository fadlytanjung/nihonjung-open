import { useQuery } from "@tanstack/react-query";

import { fetchKanjiExplain } from "@/entities/kanji/api";

export function useKanjiExplain(char: string | null, uiLang: string, enabled: boolean) {
  return useQuery({
    queryKey: ["kanji", "explain", char, uiLang],
    queryFn: () => fetchKanjiExplain(char!, uiLang),
    enabled: Boolean(char && enabled),
    staleTime: 5 * 60_000,
    // The server already retried the model once; one more client attempt covers a blip
    // without spending tokens three more times on a lesson that keeps failing.
    retry: 1,
  });
}
