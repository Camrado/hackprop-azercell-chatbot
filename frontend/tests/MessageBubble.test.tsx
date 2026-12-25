import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MessageBubble } from "../src/components/MessageBubble";
import type { ChatMessage } from "../src/types";

afterEach(cleanup);

describe("MessageBubble", () => {
  it("a failed message says so next to the message and offers a retry", () => {
    const m: ChatMessage = { id: 3, role: "user", text: "3 GB al", failed: true };
    const onRetry = vi.fn();
    render(<MessageBubble message={m} lang="az" onOpenSource={() => {}} onRetry={onRetry} />);
    expect(screen.getByRole("alert").textContent).toContain("Göndərilmədi");
    fireEvent.click(screen.getByRole("button", { name: "Yenidən cəhd et" }));
    expect(onRetry).toHaveBeenCalledWith(m);
  });

  it("no retry button while another request is running", () => {
    render(<MessageBubble message={{ id: 1, role: "user", text: "x", failed: true }} lang="az" onOpenSource={() => {}} />);
    expect(screen.queryByRole("button", { name: "Yenidən cəhd et" })).toBeNull();
  });
});
