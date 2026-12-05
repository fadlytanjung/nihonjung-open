// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RequireExamAccess } from "@/app/guards";
import { TabBar } from "@/app/layout/TabBar";
import { useMe } from "@/entities/user/useMe";

vi.mock("@/entities/user/useMe", () => ({ useMe: vi.fn() }));
const me = vi.mocked(useMe);
const as = (exam_access: boolean | undefined, isLoading = false) =>
  me.mockReturnValue({ data: exam_access === undefined ? undefined : { exam_access }, isLoading } as ReturnType<typeof useMe>);

afterEach(cleanup);

describe("exam access in the client (spec 005)", () => {
  it("AC-005-1: the nav shows no exam entry without access", () => {
    as(false);
    render(<MemoryRouter><TabBar /></MemoryRouter>);
    expect(screen.queryByRole("link", { name: /exam|ujian/i })).toBeNull();
  });

  it("AC-005-1: the nav shows the exam entry with access", () => {
    as(true);
    render(<MemoryRouter><TabBar /></MemoryRouter>);
    expect(screen.getByRole("link", { name: /exam|ujian/i }).getAttribute("href")).toBe("/exam");
  });

  it("AC-005-1: /exam redirects home without access and renders with it", () => {
    const tree = (
      <MemoryRouter initialEntries={["/exam"]}>
        <Routes>
          <Route path="/" element={<p>home</p>} />
          <Route element={<RequireExamAccess />}>
            <Route path="/exam" element={<p>exam page</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );
    as(false);
    render(tree);
    expect(screen.getByText("home")).toBeTruthy();
    cleanup();
    as(true);
    render(tree);
    expect(screen.getByText("exam page")).toBeTruthy();
  });
});
