import type HanziWriter from "hanzi-writer";

import { apiFetch } from "@/shared/api/client";

type CharacterJson = {
  strokes: string[];
  medians: number[][][];
  radStrokes?: number[];
};

// Wire shape of GET /kanji/:char/strokes (snake_case, mapped to hanzi-writer's CharacterJson here).
type StrokesResponse = {
  char: string;
  strokes: string[];
  medians: number[][][];
  rad_strokes?: number[] | null;
  source: string;
};

const SIZE = 200;

// Stroke data comes from our owned catalog (backend/docs/45), not the public CDN: the api serves
// it from the DB and lazily caches CDN hits / KanjiVG-seeded kokuji. A 404 throws → the caller
// falls back to the static glyph.
async function loadCharJson(char: string): Promise<CharacterJson> {
  const r = await apiFetch<StrokesResponse>(`/kanji/${encodeURIComponent(char)}/strokes`);
  return { strokes: r.strokes, medians: r.medians, radStrokes: r.rad_strokes ?? undefined };
}

export async function mountStrokeWriter(
  el: HTMLElement,
  char: string,
): Promise<HanziWriter> {
  const { default: HanziWriterCtor } = await import("hanzi-writer");
  el.innerHTML = "";

  const charData = await loadCharJson(char);

  return HanziWriterCtor.create(el, char, {
    width: SIZE,
    height: SIZE,
    padding: 14,
    strokeAnimationSpeed: 1,
    delayBetweenStrokes: 220,
    showOutline: true,
    strokeColor: "#5061E6", // primary indigo — strokes pop against the faint outline
    outlineColor: "#CBD5E1", // faint slate guide; the dark text color read as one heavy/bold glyph
    radicalColor: "#5061E6", // same indigo — one consistent pen color while writing
    charDataLoader: (
      c: string,
      onLoad: (data: CharacterJson) => void,
      onError?: (err?: unknown) => void,
    ) => {
      if (c === char) {
        onLoad(charData);
        return;
      }
      loadCharJson(c)
        .then(onLoad)
        .catch((err) => onError?.(err));
    },
  });
}

export async function animateStrokes(writer: HanziWriter): Promise<void> {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduceMotion) {
    await writer.showOutline();
    await writer.showCharacter();
    return;
  }
  await writer.animateCharacter();
}
