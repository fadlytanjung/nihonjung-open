/** Lesson-player facade over shared feedback + TTS. */

import {
  feedbackCorrect,
  feedbackTap,
  feedbackWrong,
} from "@/shared/lib/feedback";

export {
  feedbackTap as lessonTap,
  feedbackCorrect as lessonCorrect,
  feedbackWrong as lessonWrong,
  feedbackComplete as lessonComplete,
} from "@/shared/lib/feedback";

export { speakJa, canSpeakJa } from "./tts";

/** @deprecated use lessonTap / lessonCorrect / lessonWrong */
export function haptic(pattern: number | number[] = 25): void {
  if (Array.isArray(pattern)) feedbackWrong();
  else if (pattern >= 20) feedbackCorrect();
  else feedbackTap();
}
