import { useQuery } from "@tanstack/react-query";

import { fetchKanjiStudy } from "@/entities/kanji/api";

export function useKanjiStudy(char: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["kanji", "study", char],
    queryFn: () => fetchKanjiStudy(char!),
    enabled: Boolean(char && enabled),
    staleTime: 60_000,
  });
}
