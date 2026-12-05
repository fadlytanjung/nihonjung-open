declare module "hanzi-writer" {
  export interface CharacterJson {
    strokes: string[];
    medians: number[][][];
    radStrokes?: number[];
  }

  export default class HanziWriter {
    static create(
      element: HTMLElement,
      character: string,
      options?: Record<string, unknown>,
    ): HanziWriter;
    animateCharacter(): Promise<void>;
    showOutline(): void;
    showCharacter(): void;
    hideCharacter(): void;
    quiz(): void;
  }
}
