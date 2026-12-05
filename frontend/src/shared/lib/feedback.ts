/** App-wide tactile + audio feedback. iPhone has no Vibration API — short SFX carry the feel. */

import { haptic } from "@/shared/lib/haptics";
import { playSfx, primeAudio } from "@/shared/lib/sfx";

export function feedbackTap(): void {
  primeAudio();
  haptic("tap");
  playSfx("tap");
}

export function feedbackCorrect(): void {
  primeAudio();
  haptic("success");
  playSfx("correct");
}

export function feedbackWrong(): void {
  primeAudio();
  haptic("error");
  playSfx("wrong");
}

export function feedbackComplete(): void {
  primeAudio();
  haptic("success");
  playSfx("complete");
}

/** Daily streak earned — warm ember burst (distinct from lesson complete). */
export function feedbackStreak(): void {
  primeAudio();
  haptic("success");
  playSfx("streak");
}
