import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

// NOTE: This seed stores tokens in localStorage and sends the refresh token in the JSON
// body (the flow chosen for nihonjung). frontend/docs/07 describes an in-memory access token
// + HttpOnly refresh cookie model — revisit if we harden later.

export interface AuthUser {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
  ui_lang: string;
  photo_url?: string | null;
}

interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  user: AuthUser | null;
  setAuth: (d: { accessToken: string; refreshToken: string; user: AuthUser }) => void;
  setTokens: (accessToken: string, refreshToken: string) => void;
  setUser: (user: AuthUser) => void;
  clear: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      setAuth: ({ accessToken, refreshToken, user }) =>
        set({ accessToken, refreshToken, user }),
      setTokens: (accessToken, refreshToken) => set({ accessToken, refreshToken }),
      setUser: (user) => set({ user }),
      clear: () => set({ accessToken: null, refreshToken: null, user: null }),
    }),
    {
      name: "nihonjung-auth",
      storage: createJSONStorage(() => localStorage),
      // Signed GCS avatar URLs expire — persisting them causes blank avatars on remount.
      partialize: ({ accessToken, refreshToken, user }) => ({
        accessToken,
        refreshToken,
        user: user
          ? {
              id: user.id,
              email: user.email,
              display_name: user.display_name,
              role: user.role,
              ui_lang: user.ui_lang,
            }
          : null,
      }),
    },
  ),
);
