import { apiFetch } from "@/shared/api/client";

export interface DayActivity {
  date: string; // local calendar date, ISO yyyy-mm-dd
  active: boolean;
}

export interface DashboardData {
  streak: number;
  streak_state: "active" | "at_risk" | "broken";
  streak_best: number;
  daily_goal: number;
  cards_done_today: number;
  total_xp: number;
  xp_today: number;
  week: DayActivity[]; // Mon→Sun of the current local week
}

export function fetchDashboard(): Promise<DashboardData> {
  return apiFetch<DashboardData>("/dashboard");
}
