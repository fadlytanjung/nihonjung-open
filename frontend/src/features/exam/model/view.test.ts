import { describe, expect, it } from "vitest";

import type { ExamSession, HistoryItem } from "@/entities/exam/types";

import {
  answerText,
  explanationIn,
  jaLines,
  meaningIn,
  plainText,
  rightCount,
  transcriptReading,
  rubyRuns,
  share,
  audioKey,
  canPlay,
  clock,
  likelihoodPercent,
  msLeft,
  openSimulation,
  phase,
  rangeBar,
  underlineRuns,
  unanswered,
} from "./view";

const section = (n: number, state: "pending" | "open" | "closed", minutes = 20) => ({
  n, id: `s${n}`, title: "", minutes, state, deadline: null, closed_at: null,
});
const session = (over: Partial<ExamSession>): ExamSession => ({
  id: "s", mode: "simulation", scope: null, status: "open", set_version: "n5-a-1", created_at: "",
  submitted_at: null, server_now: "", sections: [], shortfall: [], items: [], result: null, ...over,
});

describe("exam view (spec 005)", () => {
  it("AC-005-10: the range bar places range, estimate and pass mark on 0–max", () => {
    const b = rangeBar({ estimate: 60, low: 48, high: 72, max: 120, pass_mark: 38 });
    expect(b.left).toBeCloseTo(40);
    expect(b.width).toBeCloseTo(20);
    expect(b.estimate).toBeCloseTo(50);
    expect(b.mark).toBeCloseTo((38 / 120) * 100);
    expect(b.safe).toBe(true);
    expect(rangeBar({ estimate: 40, low: 30, high: 50, max: 120, pass_mark: 38 }).safe).toBe(false);
  });

  it("AC-005-10: likelihood is a whole percentage, clamped", () => {
    expect(likelihoodPercent(0.934)).toBe(93);
    expect(likelihoodPercent(1.2)).toBe(100);
    expect(likelihoodPercent(-1)).toBe(0);
  });

  it("AC-005-5: resume finds the newest unfinished mock exam only", () => {
    const h = (mode: "simulation" | "practice", status: "open" | "submitted", id: string): HistoryItem => ({
      id, mode, status, scope: null, created_at: "", submitted_at: null, scores: null, answered: 0, total: 0,
    });
    expect(openSimulation([h("practice", "open", "a"), h("simulation", "open", "b")])?.id).toBe("b");
    expect(openSimulation([h("simulation", "submitted", "c")])).toBeUndefined();
  });

  it("underlined runs come from [[…]] markup", () => {
    expect(underlineRuns("あしたは [[火曜日]]です。")).toEqual([
      { text: "あしたは ", underline: false },
      { text: "火曜日", underline: true },
      { text: "です。", underline: false },
    ]);
    expect(underlineRuns("[[川]]")).toEqual([{ text: "川", underline: true }]);
  });

  it("AC-005-5: time left uses the server clock offset and never goes below zero", () => {
    const deadline = "2026-12-02T09:20:00Z";
    const now = Date.parse("2026-12-02T09:00:00Z");
    expect(msLeft(deadline, now, 0)).toBe(20 * 60_000);
    expect(msLeft(deadline, now, 60_000)).toBe(19 * 60_000);   // server is a minute ahead
    expect(msLeft(deadline, now + 3_600_000, 0)).toBe(0);
    expect(msLeft(null, now, 0)).toBeNull();
    expect(clock(61_000)).toBe("01:01");
    expect(clock(1)).toBe("00:01");
  });

  it("AC-005-5: between sections the learner is on a break until the next part starts", () => {
    expect(phase(session({ sections: [section(1, "open"), section(2, "pending", 40)] }))).toEqual({ kind: "section", n: 1 });
    expect(phase(session({ sections: [section(1, "closed"), section(2, "pending", 40)] }))).toEqual({
      kind: "break", done: 1, next: 2, minutes: 40,
    });
    expect(phase(session({ status: "submitted" }))).toEqual({ kind: "result" });
  });

  it("AC-005-6: a choukai clip plays once in the mock exam and freely in practice", () => {
    expect(canPlay("simulation", false)).toBe(true);
    expect(canPlay("simulation", true)).toBe(false);
    expect(canPlay("practice", true)).toBe(true);
    expect(audioKey("abc", 3)).toBe("exam:abc:3:played");
  });

  it("AC-005-5: unanswered counts blank choices", () => {
    expect(unanswered([{ choice: null }, { choice: 0 }, { choice: null }])).toBe(2);
  });

  it("AC-005-13: practice feedback names the key by number and text", () => {
    expect(answerText({ answer: 1, options: ["かよび", "かようび", "がようび"] })).toBe("2. かようび");
  });

  it("AC-005-8: right count and share sum the per-mondai breakdown", () => {
    const r = {
      scores: { language: null, listening: null, total: null }, passed: null, weakest: [], items: [],
      by_mondai: [{ mondai: "moji_1", title: "", correct: 3, total: 4 }, { mondai: "moji_2", title: "", correct: 1, total: 4 }],
    };
    expect(rightCount(r)).toEqual({ correct: 4, total: 8 });
    expect(share(4, 8)).toBe(50);
    expect(share(0, 0)).toBe(0);
  });

  it("AC-005-15: ruby markup gives readings over kanji and keeps underlines", () => {
    expect(rubyRuns("あしたは [[{火曜日|かようび}]]です。")).toEqual([
      { text: "あしたは ", underline: false },
      { text: "火曜日", reading: "かようび", underline: true },
      { text: "です。", underline: false },
    ]);
    expect(rubyRuns("{食|た}べます")).toEqual([
      { text: "食", reading: "た", underline: false },
      { text: "べます", underline: false },
    ]);
    expect(rubyRuns("[[あの {人|ひと}は]]")).toEqual([
      { text: "あの ", underline: true },
      { text: "人", reading: "ひと", underline: true },
      { text: "は", underline: true },
    ]);
    expect(rubyRuns("かな だけ")).toEqual([{ text: "かな だけ", underline: false }]);
  });

  it("AC-005-14: the explanation follows the app language, English falling back to Indonesian", () => {
    const fb = { explanation: "Selasa", explanation_en: "Tuesday" };
    expect(explanationIn("en", fb)).toEqual({ text: "Tuesday", lang: "en" });
    expect(explanationIn("id", fb)).toEqual({ text: "Selasa", lang: "id" });
    expect(explanationIn("en", { explanation: "Selasa", explanation_en: null })).toEqual({ text: "Selasa", lang: "id" });
  });

  it("AC-005-15: the plain text of a reading drops the readings and keeps underlines", () => {
    expect(plainText("あしたは [[{火曜日|かようび}]]です。")).toBe("あしたは [[火曜日]]です。");
    expect(plainText("{男|おとこ}の{人|ひと}")).toBe("男の人");
  });

  it("AC-005-15: every transcript line finds its reading, spoken choices included", () => {
    const reading = {
      prompt: null, sentence: null, passage: null,
      ask: { ruby: "{何|なに}を {買|か}いますか。", romaji: "nani o kaimasu ka.", meaning_id: null, meaning_en: null },
      options: [{ ruby: "はい、どうぞ。", romaji: "hai, douzo.", meaning_id: "Ya, silakan.", meaning_en: "Yes, go ahead." }, null],
      script: [{ ruby: "この ペン、ちょっと かりても いいですか。", romaji: "kono pen, chotto karite mo ii desu ka.", meaning_id: null, meaning_en: null }],
    };
    expect(transcriptReading(reading, "この ペン、ちょっと かりても いいですか。", 0)?.romaji).toBe("kono pen, chotto karite mo ii desu ka.");
    expect(transcriptReading(reading, "何を 買いますか。", 3)?.ruby).toBe("{何|なに}を {買|か}いますか。");
    expect(transcriptReading(reading, "いち、はい、どうぞ。", 1)).toEqual({
      ruby: "いち、はい、どうぞ。", romaji: "ichi, hai, douzo.", meaning_id: "1. Ya, silakan.", meaning_en: "1. Yes, go ahead.",
    });
    expect(transcriptReading(reading, "に、ほかの こたえ。", 2)).toBeNull();
    expect(transcriptReading(null, "x", 0)).toBeNull();
  });

  it("AC-005-17: a translation follows the app language, falling back to the other one", () => {
    const jt = { ruby: "あした", romaji: "ashita", meaning_id: "besok", meaning_en: "tomorrow" };
    expect(meaningIn("en", jt)).toEqual({ text: "tomorrow", lang: "en" });
    expect(meaningIn("id", jt)).toEqual({ text: "besok", lang: "id" });
    expect(meaningIn("id", { ...jt, meaning_id: null })).toEqual({ text: "tomorrow", lang: "en" });
    expect(meaningIn("en", { ...jt, meaning_id: null, meaning_en: null })).toBeNull();
  });

  it("AC-005-17: a passage reads line by line — Japanese, romaji, translation — and keeps its blanks", () => {
    const passage = {
      ruby: "やまださんへ\n\n{前|まえ}に [1]。", romaji: "yamada-san e\n\nmae ni [1].",
      meaning_id: "Untuk Yamada-san\n\nSebelum [1].", meaning_en: "To Yamada-san\n\nBefore [1].",
    };
    expect(jaLines(passage, "en")).toEqual({
      lang: "en",
      lines: [
        { ruby: "やまださんへ", romaji: "yamada-san e", meaning: "To Yamada-san" },
        { ruby: "", romaji: "", meaning: "" },
        { ruby: "{前|まえ}に [1]。", romaji: "mae ni [1].", meaning: "Before [1]." },
      ],
    });
    expect(jaLines({ ruby: "あ\nい", romaji: "a i", meaning_id: null, meaning_en: null }, "id")).toEqual({
      lang: "id", lines: [{ ruby: "あ\nい", romaji: "a i", meaning: null }],   // romaji that does not line up: one block
    });
    expect(jaLines({ ruby: "あ", romaji: null, meaning_id: "a", meaning_en: null }, "en").lines).toEqual([
      { ruby: "あ", romaji: null, meaning: "a" },
    ]);
  });
});
