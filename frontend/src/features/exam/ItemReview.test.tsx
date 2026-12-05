// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useLang } from "@/shared/i18n";

import { ItemReview, type ReviewData } from "./ItemReview";

vi.mock("@/shared/i18n", async (load) => ({ ...(await load<typeof import("@/shared/i18n")>()), useLang: vi.fn() }));
const lang = vi.mocked(useLang);

afterEach(cleanup);

const item: ReviewData = {
  heading: "1. もんだい1 · 漢字読み",
  prompt: "あしたは [[火曜日]]です。",
  build: null,
  passage: null,
  audio: null,
  options: ["かようび", "かようひ", "大曜日"],
  answer: 0,
  choice: 1,
  correct: false,
  explanation: "{火曜日|かようび} (kayoubi) = Selasa.",
  explanation_en: "{火曜日|かようび} (kayoubi) = Tuesday.",
  reading: {
    prompt: { ruby: "あしたは [[{火曜日|かようび}]]です。", romaji: "ashita wa kayoubi desu.", meaning_id: "Besok hari Selasa.", meaning_en: "Tomorrow is Tuesday." },
    sentence: null,
    passage: null,
    ask: null,
    options: [
      { ruby: "かようび", romaji: "kayoubi", meaning_id: "Selasa", meaning_en: "Tuesday" },
      { ruby: "かようひ", romaji: "kayouhi", meaning_id: null, meaning_en: null },
      null,
    ],
    script: null,
  },
};

describe("a readable review (spec 005)", () => {
  it("AC-005-15: kanji carry furigana and every sentence and choice has its romaji", () => {
    lang.mockReturnValue("id");
    const { container } = render(<ItemReview d={item} />);
    const rubies = [...container.querySelectorAll("ruby")];
    expect(rubies.map((r) => r.querySelector("rt")?.textContent)).toContain("かようび");
    expect(screen.getByText("ashita wa kayoubi desu.")).toBeTruthy();
    expect(screen.getByText("kayouhi")).toBeTruthy();
    expect(screen.getByText("大曜日")).toBeTruthy(); // a look-alike is shown without a reading
    expect(screen.getByText("jawabanmu")).toBeTruthy();
    expect(screen.getByText("benar")).toBeTruthy();
  });

  it("AC-005-14: the explanation follows the app language", () => {
    lang.mockReturnValue("en");
    const { container } = render(<ItemReview d={item} />);
    expect(container.querySelector('p[lang="en"]')?.textContent).toContain("Tuesday");
    cleanup();
    lang.mockReturnValue("id");
    const id = render(<ItemReview d={item} />);
    expect(id.container.querySelector('p[lang="id"]')?.textContent).toContain("Selasa");
  });

  it("AC-005-17: the question and its choices carry a translation in the app language", () => {
    lang.mockReturnValue("id");
    render(<ItemReview d={item} />);
    expect(screen.getByText("Besok hari Selasa.")).toBeTruthy();
    expect(screen.getByText("Selasa", { selector: '[lang="id"] span' })).toBeTruthy();
    expect(screen.queryByText("Tomorrow is Tuesday.")).toBeNull();
    cleanup();
    lang.mockReturnValue("en");
    render(<ItemReview d={{ ...item, passage: "やまださんへ\n\nまえに", reading: { ...item.reading!, passage: {
      ruby: "やまださんへ\n\nまえに", romaji: "yamada-san e\n\nmae ni", meaning_id: "Untuk Yamada-san\n\nsebelum", meaning_en: "To Yamada-san\n\nbefore",
    } } }} />);
    expect(screen.getByText("Tomorrow is Tuesday.")).toBeTruthy();
    expect(screen.getByText("To Yamada-san")).toBeTruthy();   // a passage translates line by line
    expect(screen.getByText("before")).toBeTruthy();
  });

  it("AC-005-19: a choice note shows the readings of the word it names", () => {
    lang.mockReturnValue("id");
    const reading = { ...item.reading!, options: [
      item.reading!.options![0],
      { ruby: "かようひ", romaji: "kayouhi", meaning_id: "Bacaan kata lain: {午前|ごぜん} = pagi", meaning_en: "Another word's reading: {午前|ごぜん} = A.M." },
      { ruby: "大曜日", romaji: null, meaning_id: "Bukan kata: 大 mirip 火.", meaning_en: "Not a word: 大 looks like 火." },
    ] };
    const { container } = render(<ItemReview d={{ ...item, reading }} />);
    const rts = [...container.querySelectorAll('[lang="id"] rt')].map((r) => r.textContent);
    expect(rts).toContain("ごぜん");
    expect(screen.getByText("Bukan kata: 大 mirip 火.")).toBeTruthy();   // a look-alike: its note, no reading
  });
});

