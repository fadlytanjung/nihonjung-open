#!/usr/bin/env node
/**
 * E2E: language is server-authoritative + pushed live over the notifications WebSocket (doc 35).
 *
 * This is a headless stand-in for the real PWA's notification client — it speaks the SAME wire
 * protocol (`start` frame auth, `connected` catch-up, `user.preferences_changed` frames) so it
 * validates the actual data flow without a browser/Playwright. It asserts the *state changes* the
 * UI relies on:
 *
 *   1. Open WS as "device B" (the start handshake).
 *   2. PATCH /me {ui_lang} as "device A" (a language switch on another device).
 *   3. Device B receives a live `user.preferences_changed` frame with the new ui_lang.
 *   4. GET /me reflects the new ui_lang (server is the source of truth).
 *   5. A FRESH WS connect replays the change via `connected.unread` (offline catch-up).
 *
 * Requires the api running (e.g. `make dev`) and a dev token. Run via scripts/e2e/run.sh, or:
 *   NJ_TOKEN=... API_BASE=http://localhost:8080/api/v1 node scripts/e2e/notif_lang_e2e.mjs
 */

const API_BASE = process.env.API_BASE || "http://localhost:8080/api/v1";
const WS_URL = API_BASE.replace(/^http/, "ws") + "/notifications/stream";
const TOKEN = process.env.NJ_TOKEN;
const FRAME_TIMEOUT_MS = 8000;

if (!TOKEN) {
  console.error("NJ_TOKEN is required (mint with scripts/mint_dev_token.py)");
  process.exit(2);
}

const auth = { Authorization: `Bearer ${TOKEN}`, "Content-Type": "application/json" };
let failures = 0;
const log = (...a) => console.log("   ", ...a);
function check(name, cond, detail = "") {
  console.log(`${cond ? "✅ PASS" : "❌ FAIL"}  ${name}${detail ? "  — " + detail : ""}`);
  if (!cond) failures++;
}

async function getMe() {
  const r = await fetch(`${API_BASE}/me`, { headers: auth });
  if (!r.ok) throw new Error(`GET /me -> ${r.status}`);
  return r.json();
}

async function patchLang(ui_lang) {
  const r = await fetch(`${API_BASE}/me`, {
    method: "PATCH",
    headers: auth,
    body: JSON.stringify({ ui_lang }),
  });
  if (!r.ok) throw new Error(`PATCH /me -> ${r.status}`);
  return r.json();
}

/** Open a WS, do the start handshake, resolve with helpers to await frames + the catch-up payload. */
function connect(label) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(WS_URL);
    const frames = [];
    const waiters = [];
    let connectedUnread = null;

    const deliver = (msg) => {
      frames.push(msg);
      for (let i = waiters.length - 1; i >= 0; i--) {
        if (waiters[i].pred(msg)) {
          clearTimeout(waiters[i].timer);
          waiters[i].resolve(msg);
          waiters.splice(i, 1);
        }
      }
    };

    ws.addEventListener("open", () => ws.send(JSON.stringify({ type: "start", access_token: TOKEN })));
    ws.addEventListener("error", (e) => reject(new Error(`[${label}] ws error: ${e.message || e}`)));
    ws.addEventListener("message", (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.type === "connected") {
        connectedUnread = msg.unread || [];
        resolve({
          ws,
          unread: () => connectedUnread,
          waitFor: (pred, ms = FRAME_TIMEOUT_MS) =>
            new Promise((res, rej) => {
              const hit = frames.find(pred);
              if (hit) return res(hit);
              const timer = setTimeout(() => rej(new Error(`[${label}] timed out waiting for frame`)), ms);
              waiters.push({ pred, resolve: res, timer });
            }),
          close: () => ws.close(),
        });
      } else {
        deliver(msg);
      }
    });
  });
}

const isPrefChange = (lang) => (m) =>
  m.type === "user.preferences_changed" && m.notification?.data?.ui_lang === lang;

async function main() {
  console.log(`\n=== Language sync e2e ===\nAPI: ${API_BASE}\n`);

  const me0 = await getMe();
  const start = me0.ui_lang === "id" ? "id" : "en";
  const target = start === "id" ? "en" : "id";
  log(`current server ui_lang = "${start}", will switch to "${target}" then back`);

  // Device B subscribes to the live stream.
  const devB = await connect("deviceB");
  check("deviceB WS connected (start handshake accepted)", true);

  // Device A switches the language.
  log(`\n[device A] PATCH /me { ui_lang: "${target}" }`);
  const patched = await patchLang(target);
  check("PATCH /me returns the new ui_lang", patched.ui_lang === target, `got "${patched.ui_lang}"`);

  // Device B should get it live.
  const frame = await devB.waitFor(isPrefChange(target)).catch((e) => { log(e.message); return null; });
  check("deviceB received live user.preferences_changed", !!frame, frame ? `ui_lang="${frame.notification.data.ui_lang}"` : "no frame");
  if (frame) check("frame priority is 'sync'", frame.notification.priority === "sync");

  // Server is the source of truth.
  const me1 = await getMe();
  check("GET /me now reflects the new ui_lang", me1.ui_lang === target, `got "${me1.ui_lang}"`);

  // Switch back so the run is idempotent + assert the reverse direction too.
  log(`\n[device A] PATCH /me { ui_lang: "${start}" } (restore)`);
  await patchLang(start);
  const frameBack = await devB.waitFor(isPrefChange(start)).catch(() => null);
  check("deviceB received the reverse switch live", !!frameBack);
  const me2 = await getMe();
  check("GET /me restored to original ui_lang", me2.ui_lang === start, `got "${me2.ui_lang}"`);

  devB.close();

  // Offline catch-up: a fresh device connecting later replays unread sync events.
  const devC = await connect("deviceC");
  const unread = devC.unread();
  const hasCatchup = unread.some((n) => n.type === "user.preferences_changed");
  check("fresh connect replays preference changes via connected.unread (catch-up)", hasCatchup,
    `unread=${unread.length}`);
  devC.close();

  console.log(`\n=== ${failures === 0 ? "ALL PASSED" : failures + " CHECK(S) FAILED"} ===\n`);
  process.exit(failures === 0 ? 0 : 1);
}

main().catch((e) => {
  console.error("e2e crashed:", e);
  process.exit(1);
});
