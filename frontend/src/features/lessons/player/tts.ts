/** Speak a JA string with the browser's built-in TTS (no backend audio asset needed). */

export function speakJa(text: string): void {
  if (!text || typeof window === "undefined" || !("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "ja-JP";
    u.rate = 0.95;
    const ja = window.speechSynthesis.getVoices().find((v) => v.lang?.toLowerCase().startsWith("ja"));
    if (ja) u.voice = ja;
    window.speechSynthesis.speak(u);
  } catch {
    /* TTS is a nice-to-have */
  }
}

export function canSpeakJa(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}
