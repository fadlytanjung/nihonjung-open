import { describe, expect, it } from "vitest";

import { applyCandidate, localCandidates, toReading, trailingKana, withoutChar } from "./ime";

describe("trailingKana", () => {
  it("AC-003-2: is the run of kana at the end of the field", () => {
    expect(trailingKana("わたしはがくせい")).toBe("わたしはがくせい");
    expect(trailingKana("こーひー")).toBe("こーひー");
  });

  it("AC-003-6: starts after the last chosen candidate", () => {
    expect(trailingKana("わたしは学生です")).toBe("です");
    expect(trailingKana("コーヒーをのみ")).toBe("をのみ");
  });

  it("AC-003-5: is empty for an unfinished romaji letter, a kanji ending, or nothing", () => {
    expect(trailingKana("がくs")).toBe("");
    expect(trailingKana("学生")).toBe("");
    expect(trailingKana("")).toBe("");
    expect(trailingKana("がくせい ")).toBe("");
  });

  it("is capped so a long sentence sends a short query", () => {
    expect(trailingKana("あ".repeat(40))).toHaveLength(24);
  });
});

describe("localCandidates", () => {
  it("AC-003-1: offers the katakana form without a request", () => {
    expect(localCandidates("こーひー")).toEqual([{ surface: "コーヒー", reading: "こーひー", replace: 4 }]);
  });

  it("offers nothing when there is no kana to convert", () => {
    expect(localCandidates("")).toEqual([]);
    expect(localCandidates("ー")).toEqual([]);
  });
});

describe("applyCandidate", () => {
  it("AC-003-3: replaces only the kana the candidate stands for", () => {
    expect(applyCandidate("わたしはがくせい", { surface: "学生", reading: "がくせい", replace: 4 })).toBe("わたしは学生");
    expect(applyCandidate("こーひー", { surface: "コーヒー", reading: "こーひー", replace: 4 })).toBe("コーヒー");
  });

  it("AC-003-4: a completion replaces what was typed so far", () => {
    expect(applyCandidate("がくせ", { surface: "学生", reading: "がくせい", replace: 3 })).toBe("学生");
  });

  it("never removes more than the field holds", () => {
    expect(applyCandidate("せい", { surface: "学生", reading: "がくせい", replace: 9 })).toBe("学生");
  });
});

describe("toReading", () => {
  const nani = { surface: "何", reading: "なに", replace: 2 };
  const kata = { surface: "シ", reading: "し", replace: 1 };

  it("AC-003-10: a chosen kanji or katakana is submitted as the reading it stands for", () => {
    expect(toReading("何", [nani])).toBe("なに");
    expect(toReading("シ", [kata])).toBe("し");
    expect(toReading("うかが", [])).toBe("うかが");
  });

  it("leaves text alone when the chosen word was edited away", () => {
    expect(toReading("なん", [nani])).toBe("なん");
  });

  it("replaces the longest surface first", () => {
    const hitori = { surface: "一人", reading: "ひとり", replace: 3 };
    const hito = { surface: "人", reading: "ひと", replace: 2 };
    expect(toReading("一人", [hito, hitori])).toBe("ひとり");
  });
});

describe("withoutChar", () => {
  it("AC-003-9: never offers a word containing the kanji on the card", () => {
    const list = [
      { surface: "伺", reading: "うかが", replace: 3 },
      { surface: "伺います", reading: "うかがいます", replace: 3 },
      { surface: "ウカガ", reading: "うかが", replace: 3 },
    ];
    expect(withoutChar(list, "伺").map((c) => c.surface)).toEqual(["ウカガ"]);
    expect(withoutChar(list, undefined)).toHaveLength(3);
  });
});
