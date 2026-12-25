import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { LoginForm, LOGIN_ERROR } from "../src/admin/LoginModal";
import { Overview } from "../src/admin/views/Overview";
import { DuplicateBadge } from "../src/admin/views/Purchases";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Admin login", () => {
  it("shows the error for wrong credentials and does not call onSuccess", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: "invalid_credentials" }), { status: 401 })));
    const onSuccess = vi.fn();
    render(<LoginForm onClose={() => {}} onSuccess={onSuccess} />);
    fireEvent.change(screen.getByLabelText("İstifadəçi adı"), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText("Şifrə"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: "Daxil ol" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe(LOGIN_ERROR));
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it("calls onSuccess on 200 and Escape closes the modal", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 })));
    const onSuccess = vi.fn(), onClose = vi.fn();
    render(<LoginForm onClose={onClose} onSuccess={onSuccess} />);
    fireEvent.change(screen.getByLabelText("İstifadəçi adı"), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText("Şifrə"), { target: { value: "ok" } });
    fireEvent.click(screen.getByRole("button", { name: "Daxil ol" }));
    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});

describe("Overview", () => {
  const data = {
    turns: 12, sessions: 4, p50_ms: 900, p95_ms: 4100, max_ms: 5000, llm_pct: 80, fast_path_pct: 20, fallback_pct: 0, errors: 0,
    cost_usd: 1.5, cost_today_usd: 0.5, cost_unknown_turns: 0, tokens: { in: 1, out: 1, cache_read: 1 },
    model_live: "m", llm_profile: "fast", commit: "abc", hourly: [{ hour: 1766127600, turns: 12, p95_ms: 4100 }], top_intents: [], top_sources: [],
  };
  it("the messages tile opens the conversations; no budget maximum or 3-second metric", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(data), { status: 200 })));
    const go = vi.fn();
    const { container } = render(<Overview onUnauthorized={() => {}} go={go} />);
    fireEvent.click(await screen.findByRole("button", { name: /Mesajlar/ }));
    expect(go).toHaveBeenCalledWith("conversations");
    expect(screen.getByText("$1.50")).toBeTruthy();
    expect(container.textContent).not.toMatch(/25|3 saniyə|3 s(?!ə)/);
  });
});

describe("DuplicateBadge", () => {
  it("is green at 0 and red above", () => {
    const { rerender } = render(<DuplicateBadge n={0} />);
    expect(screen.getByTestId("dup-badge").className).toContain("adm-badge--ok");
    expect(screen.getByTestId("dup-badge").textContent).toBe("Təkrar ödəniş: 0");
    rerender(<DuplicateBadge n={2} />);
    expect(screen.getByTestId("dup-badge").className).toContain("adm-badge--bad");
  });
});
