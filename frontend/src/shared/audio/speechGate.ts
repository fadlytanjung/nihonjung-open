/**
 * "Is the learner talking right now?" from the open microphone, frame by frame — fast enough to
 * lower the tutor's voice the moment they start (spec 004c, design §5.3), before the server's
 * `interrupted` event arrives about a quarter of a second later.
 *
 * Pure and Node-testable. The mic signal is already echo-cancelled; what is left of the tutor's
 * own voice sat at room-noise level in spike S1 (about -56 dBFS), so a frame counts as speech
 * only if it is well above an adaptive noise floor AND above an absolute level. A false positive
 * costs little: the tutor dips in volume and comes back.
 */
export function frameDb(pcm: Int16Array): number {
  let sum = 0;
  for (let i = 0; i < pcm.length; i++) sum += pcm[i] * pcm[i];
  const rms = Math.sqrt(sum / Math.max(1, pcm.length)) / 32768;
  return rms > 0 ? 20 * Math.log10(rms) : -120;
}

export interface SpeechGateOptions {
  /** How far above the noise floor a frame must be. */
  marginDb?: number;
  /** Never call anything quieter than this speech, whatever the floor. */
  minSpeechDb?: number;
  /** Consecutive loud frames before "speech" (40 ms frames → 3 = 120 ms). */
  minFrames?: number;
  /** Consecutive quiet frames before "quiet". */
  hangFrames?: number;
  /** Lowest the floor may go: noise suppression can produce digital silence. */
  floorMinDb?: number;
}

export interface SpeechGate {
  /** Feed one frame's level. Returns a transition, or null when nothing changed. */
  push(db: number): "speech" | "quiet" | null;
  readonly speaking: boolean;
  readonly floorDb: number;
}

export function createSpeechGate({
  marginDb = 12,
  minSpeechDb = -45,
  minFrames = 3,
  hangFrames = 8,
  floorMinDb = -70,
}: SpeechGateOptions = {}): SpeechGate {
  let floor = -60;
  let above = 0;
  let below = 0;
  let speaking = false;
  return {
    get speaking() {
      return speaking;
    },
    get floorDb() {
      return floor;
    },
    push(db) {
      const loud = db > Math.max(floor + marginDb, minSpeechDb);
      if (loud) {
        above += 1;
        below = 0;
      } else {
        below += 1;
        above = 0;
        // Track the room only while it is quiet: follow it down fast, up slowly.
        floor = Math.max(floorMinDb, floor + (db - floor) * (db < floor ? 0.2 : 0.02));
      }
      if (!speaking && above >= minFrames) {
        speaking = true;
        return "speech";
      }
      if (speaking && below >= hangFrames) {
        speaking = false;
        return "quiet";
      }
      return null;
    },
  };
}
