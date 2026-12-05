// Google OAuth — authorization-code redirect flow (mirrors the klinikvoice reference).
// The browser only (1) redirects to Google's consent screen and (2) reads the ?code on
// redirect-back. The code is exchanged for tokens by OUR backend (it holds the client secret).

const GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth";
const SCOPES = ["openid", "email", "profile"].join(" ");
const STATE_KEY = "nj_oauth_state";

export function redirectUri(): string {
  return import.meta.env.VITE_GOOGLE_REDIRECT_URI || `${window.location.origin}/`;
}

/** Send the browser to Google's consent screen. */
export function startGoogleSignIn(): void {
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID;
  if (!clientId) throw new Error("VITE_GOOGLE_CLIENT_ID is not set");

  const state = crypto.randomUUID();
  sessionStorage.setItem(STATE_KEY, state);

  const params = new URLSearchParams({
    client_id: clientId,
    redirect_uri: redirectUri(),
    response_type: "code",
    scope: SCOPES,
    prompt: "select_account",
    state,
  });
  window.location.assign(`${GOOGLE_AUTH}?${params.toString()}`);
}

/** Read & validate the ?code=&state= Google appended on redirect-back. */
export function readGoogleCallback(): { code: string } | { error: string } | null {
  const url = new URL(window.location.href);
  const error = url.searchParams.get("error");
  const code = url.searchParams.get("code");
  const state = url.searchParams.get("state");
  if (!error && !code) return null;

  // Clean the query so a reload doesn't re-trigger the exchange.
  window.history.replaceState({}, "", url.pathname);

  if (error) return { error };
  const expected = sessionStorage.getItem(STATE_KEY);
  sessionStorage.removeItem(STATE_KEY);
  if (!state || state !== expected) return { error: "state_mismatch" };
  return { code: code! };
}
