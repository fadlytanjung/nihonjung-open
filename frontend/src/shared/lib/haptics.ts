/** Light tactile feedback via the Vibration API (supported on Android Chrome, ignored elsewhere). */
export function haptic(pattern: "tap" | "success" | "error" = "tap"): void {
  if (typeof navigator === "undefined" || !navigator.vibrate) return;
  switch (pattern) {
    case "tap":
      navigator.vibrate(8);
      break;
    case "success":
      navigator.vibrate([12, 40, 18]);
      break;
    case "error":
      navigator.vibrate([18, 30, 18, 30, 40]);
      break;
  }
}
