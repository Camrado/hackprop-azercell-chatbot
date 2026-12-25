import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SourceChips } from "../src/components/SourceChips";
import { SourceDrawer } from "../src/components/SourceDrawer";
import type { Source } from "../src/types";

afterEach(cleanup);
const sources: Source[] = [
  { code: "NET-01", title: "3 GB əlavə internet", text: "3 GB internet paketi 28 gün üçün 9 AZN-dir.", page: 4 },
  { code: "HP-05", title: "Bölünmüş ödəniş", text: "Əvvəlcə mobil balans.", page: null },
];

describe("SourceChips", () => {
  it("renders one chip per code with the title on hover", () => {
    render(<SourceChips sources={sources} lang="az" onOpen={() => {}} />);
    const chip = screen.getByRole("button", { name: "NET-01 mənbəsini aç" });
    expect(chip.textContent).toBe("NET-01");
    expect(chip.getAttribute("title")).toBe("3 GB əlavə internet");
    expect(screen.getAllByRole("button")).toHaveLength(2);
  });

  it("clicking a chip opens that source", () => {
    const onOpen = vi.fn();
    render(<SourceChips sources={sources} lang="az" onOpen={onOpen} />);
    fireEvent.click(screen.getByRole("button", { name: "HP-05 mənbəsini aç" }));
    expect(onOpen).toHaveBeenCalledWith(sources[1]);
  });

  it("renders nothing without sources", () => {
    const { container } = render(<SourceChips sources={[]} lang="az" onOpen={() => {}} />);
    expect(container.innerHTML).toBe("");
  });
});

describe("SourceDrawer", () => {
  it("shows title, text and page; Escape plays the exit, then closes and returns focus", () => {
    vi.useFakeTimers();
    try {
      const opener = document.createElement("button");
      document.body.appendChild(opener);
      opener.focus();
      const onClose = vi.fn();
      const { rerender } = render(<SourceDrawer source={sources[0] ?? null} lang="az" onClose={onClose} />);
      expect(screen.getByRole("dialog").textContent).toContain("9 AZN");
      expect(screen.getByText("Bilik bazası, səhifə 4")).toBeTruthy();
      expect(document.activeElement?.getAttribute("aria-label")).toBe("Bağla"); // focus moved in
      fireEvent.keyDown(window, { key: "Escape" });
      expect(onClose).not.toHaveBeenCalled(); // exit animation first
      act(() => { vi.advanceTimersByTime(200); });
      expect(onClose).toHaveBeenCalledTimes(1);
      rerender(<SourceDrawer source={null} lang="az" onClose={onClose} />);
      expect(document.activeElement).toBe(opener); // focus back to the chip
      opener.remove();
    } finally {
      vi.useRealTimers();
    }
  });
});
