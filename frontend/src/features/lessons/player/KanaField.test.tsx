// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fetchImeCandidates } from "@/entities/ime/api";

import { KanaField } from "./KanaField";

vi.mock("@/entities/ime/api", () => ({ fetchImeCandidates: vi.fn() }));
const api = vi.mocked(fetchImeCandidates);

function Harness({ candidates }: { candidates?: boolean }) {
  const [value, setValue] = useState("");
  return (
    <QueryClientProvider client={new QueryClient()}>
      <KanaField value={value} onChange={setValue} placeholder="type" candidates={candidates} />
    </QueryClientProvider>
  );
}

const field = () => screen.getByPlaceholderText("type") as HTMLInputElement;

describe("KanaField candidate bar", () => {
  beforeEach(() => {
    api.mockReset();
    api.mockImplementation(async (q) => ({
      items: q.endsWith("がくせい") ? [{ surface: "学生", reading: "がくせい", replace: 4 }] : [],
    }));
  });
  afterEach(cleanup);

  it("AC-003-1/3: romaji becomes hiragana and the katakana candidate replaces it", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.type(field(), "ko-hi-");
    expect(field().value).toBe("こーひー");
    await user.click(await screen.findByRole("button", { name: "コーヒー" }));
    expect(field().value).toBe("コーヒー");
    expect(document.activeElement).toBe(field()); // focus stays so typing continues
  });

  it("AC-003-2/3/6: a library word replaces only its kana, then candidates start over", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.type(field(), "watashihagakusei");
    expect(field().value).toBe("わたしはがくせい");
    await user.click(await screen.findByRole("button", { name: "学生" }));
    expect(field().value).toBe("わたしは学生");
    expect(screen.queryAllByRole("button")).toHaveLength(0);

    await user.type(field(), "desu");
    expect(field().value).toBe("わたしは学生です");
    await screen.findByRole("button", { name: "デス" });
    await waitFor(() => expect(api).toHaveBeenLastCalledWith("です")); // only the new kana
  });

  it("AC-003-5: an unfinished romaji letter shows no candidates, and the bar keeps its place", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.type(field(), "gakus");
    expect(field().value).toBe("がくs");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(screen.getByRole("group")).toBeTruthy();
  });

  it("a failed lookup still offers katakana and never blocks typing", async () => {
    api.mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    render(<Harness />);
    await user.type(field(), "basu");
    expect(field().value).toBe("ばす");
    expect(await screen.findByRole("button", { name: "バス" })).toBeTruthy();
  });

  it("candidates={false} renders the bare field and makes no request", async () => {
    const user = userEvent.setup();
    render(<Harness candidates={false} />);
    await user.type(field(), "gakusei");
    expect(screen.queryByRole("group")).toBeNull();
    expect(api).not.toHaveBeenCalled();
  });
});
