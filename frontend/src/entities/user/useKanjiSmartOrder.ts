import { useMutation, useQueryClient } from "@tanstack/react-query";

import { meQueryKey, useMe } from "@/entities/user/useMe";
import { patchPreferences, type MeResponse } from "@/lib/authApi";

export const KANJI_SMART_ORDER_PREF = "kanji_smart_order";

function readSmartOrder(me: MeResponse | undefined): boolean {
  return me?.preferences?.[KANJI_SMART_ORDER_PREF] === true;
}

/** Server-backed kanji smart-order toggle — synced via `/me` on every device. */
export function useKanjiSmartOrder() {
  const qc = useQueryClient();
  const { data: me, isLoading } = useMe();
  const smartOrder = readSmartOrder(me);

  const save = useMutation({
    mutationFn: (enabled: boolean) =>
      patchPreferences({ [KANJI_SMART_ORDER_PREF]: enabled }),
    onMutate: async (enabled) => {
      await qc.cancelQueries({ queryKey: meQueryKey });
      const prev = qc.getQueryData<MeResponse>(meQueryKey);
      if (prev) {
        qc.setQueryData<MeResponse>(meQueryKey, {
          ...prev,
          preferences: { ...prev.preferences, [KANJI_SMART_ORDER_PREF]: enabled },
        });
      }
      return { prev };
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.prev) qc.setQueryData(meQueryKey, ctx.prev);
    },
    onSuccess: (fresh) => qc.setQueryData(meQueryKey, fresh),
  });

  return {
    smartOrder,
    isLoading,
    setSmartOrder: (enabled: boolean) => save.mutate(enabled),
    toggleSmartOrder: () => save.mutate(!smartOrder),
    saving: save.isPending,
  };
}
