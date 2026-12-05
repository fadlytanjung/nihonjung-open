import { useAuthStore } from "@/store/authStore";

const BASE = import.meta.env.VITE_API_BASE_URL;

/** Set once from AppProviders so 429 quota responses refresh `/me` meters. */
let onQuotaExceeded: (() => void) | null = null;

export function registerQuotaExceededHandler(fn: () => void): void {
  onQuotaExceeded = fn;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: unknown; request_id: string };
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
  static async from(res: Response): Promise<ApiError> {
    try {
      const b = (await res.json()) as ApiErrorBody;
      return new ApiError(b.error.code, b.error.message, res.status);
    } catch {
      return new ApiError("service_unavailable", res.statusText, res.status);
    }
  }
}

export const isQuotaError = (e: unknown): e is ApiError =>
  e instanceof ApiError && e.code === "quota_exceeded";

async function throwIfNotOk(res: Response): Promise<void> {
  if (res.ok) return;
  const err = await ApiError.from(res);
  if (isQuotaError(err)) onQuotaExceeded?.();
  throw err;
}

/** Plain POST (no auth) for the unauthenticated auth endpoints. */
export async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw await ApiError.from(res);
  return res.json() as Promise<T>;
}

// Single-flight refresh: a burst of 401s collapses into one /auth/refresh call.
let refreshing: Promise<boolean> | null = null;

async function tryRefresh(): Promise<boolean> {
  refreshing ??= (async () => {
    const { refreshToken, setTokens, clear } = useAuthStore.getState();
    if (!refreshToken) return false;
    try {
      const res = await fetch(BASE + "/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!res.ok) {
        clear();
        return false;
      }
      const data = (await res.json()) as { access_token: string; refresh_token: string };
      setTokens(data.access_token, data.refresh_token);
      return true;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

/** Authenticated fetch: injects Bearer access token, refreshes once on 401. */
export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  retry = true,
): Promise<T> {
  const { accessToken } = useAuthStore.getState();
  const res = await fetch(BASE + path, {
    ...init,
    headers: {
      // Don't set Content-Type for FormData — the browser adds the multipart boundary.
      ...(init.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...init.headers,
    },
  });
  if (res.status === 401 && retry) {
    const ok = await tryRefresh();
    if (ok) return apiFetch<T>(path, init, false);
    useAuthStore.getState().clear();
    throw new ApiError("unauthenticated", "Session expired", 401);
  }
  if (!res.ok) await throwIfNotOk(res);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/** Authenticated fetch returning raw bytes (e.g. TTS audio). */
export async function apiFetchBlob(
  path: string,
  init: RequestInit = {},
  retry = true,
): Promise<Blob> {
  const { accessToken } = useAuthStore.getState();
  const res = await fetch(BASE + path, {
    ...init,
    headers: {
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...init.headers,
    },
  });
  if (res.status === 401 && retry) {
    const ok = await tryRefresh();
    if (ok) return apiFetchBlob(path, init, false);
    useAuthStore.getState().clear();
    throw new ApiError("unauthenticated", "Session expired", 401);
  }
  if (!res.ok) await throwIfNotOk(res);
  return res.blob();
}
