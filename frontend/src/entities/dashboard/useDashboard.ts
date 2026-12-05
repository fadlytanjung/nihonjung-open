import { useQuery } from "@tanstack/react-query";

import { fetchDashboard } from "@/entities/dashboard/api";

export const dashboardQueryKey = ["dashboard"] as const;

export function useDashboard() {
  return useQuery({
    queryKey: dashboardQueryKey,
    queryFn: fetchDashboard,
    staleTime: 10_000,
    refetchOnWindowFocus: true,
    // Re-fetch whenever the profile/streak UI mounts so a freshly-earned streak shows at once.
    refetchOnMount: "always",
  });
}
