// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fetchImeCandidates } from "@/entities/ime/api";
import { toReading, type ImeCandidate } from "@/shared/lib/ime";

import { KanaInput } from "./KanaInput";

vi.mock("@/entities/ime/api", () => ({ fetchImeCandidates: vi.fn() }));
const api = vi.mocked(fetchImeCandidates);

/** The recall field as `RecallPanel` uses it: picks are remembered and Check submits the reading. */
function Harness({ onCheck }: { onCheck: (reading: string) => void }) {
  const [value, setValue] = useState("");
  const [picks, setPicks] = useState<ImeCandidate[]>([]);
  return (
    <QueryClientProvider client={new QueryClient()}>
      <KanaInput
        value={value}
        onChange={setValue}
        onSubmit={() => onCheck(toReading(value, picks))}
        cardChar="伺"
        onPick={(c) => setPicks((p) => [...p, c])}
      />
    </QueryClientProvider>
  );
}

const field = () => screen.getByRole("textbox") as HTMLInputElement;

describe("KanaInput (kanji recall) candidate bar", () => {
  beforeEach(() => {
    api.mockReset();
    api.mockImplementation(async (q) => ({
      items:
        q === "なに"
          ? [{ surface: "何", reading: "なに", replace: 2 }]
          : q === "うかが"
            ? [
                { surface: "伺", reading: "うかが", replace: 3 },
                { surface: "伺います", reading: "うかがいます", replace: 3 },
              ]
            : [],
    }));
  });
  afterEach(cleanup);

  it("AC-003-1/2: typing a reading offers its kanji and its katakana above the field", async () => {
    const user = userEvent.setup();
    render(<Harness onCheck={() => {}} />);
    await user.type(field(), "nani");
    expect(field().value).toBe("なに");
    expect(await screen.findByRole("button", { name: "何" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "ナニ" })).toBeTruthy();
  });

  it("AC-003-10: a picked kanji shows in the field but is checked as its reading", async () => {
    const user = userEvent.setup();
    const onCheck = vi.fn();
    render(<Harness onCheck={onCheck} />);
    await user.type(field(), "nani");
    await user.click(await screen.findByRole("button", { name: "何" }));
    expect(field().value).toBe("何");
    await user.keyboard("{Enter}");
    expect(onCheck).toHaveBeenCalledWith("なに");
  });

  it("AC-003-9: the kanji on the card is never offered, only the katakana spelling", async () => {
    const user = userEvent.setup();
    render(<Harness onCheck={() => {}} />);
    await user.type(field(), "ukaga");
    expect(await screen.findByRole("button", { name: "ウカガ" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "伺" })).toBeNull();
    expect(screen.queryByRole("button", { name: "伺います" })).toBeNull();
  });
});
