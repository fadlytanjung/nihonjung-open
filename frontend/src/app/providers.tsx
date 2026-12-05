import type { ReactNode } from "react";
import { useEffect } from "react";
import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";

import { meQueryKey } from "@/entities/user/useMe";
import { registerQuotaExceededHandler } from "@/shared/api/client";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, retry: 1 },
  },
});

function QuotaRefreshBridge() {
  const qc = useQueryClient();
  useEffect(() => {
    registerQuotaExceededHandler(() => {
      void qc.invalidateQueries({ queryKey: meQueryKey });
    });
  }, [qc]);
  return null;
}

interface AppProvidersProps {
  children: ReactNode;
}

/** Root providers — QueryClient, i18n, MotionConfig land here as slices grow. */
export function AppProviders({ children }: AppProvidersProps) {
  return (
    <QueryClientProvider client={queryClient}>
      <QuotaRefreshBridge />
      {children}
    </QueryClientProvider>
  );
}
