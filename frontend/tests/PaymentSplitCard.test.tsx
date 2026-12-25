import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PaymentSplitCard } from "../src/components/PaymentSplitCard";
import { formatAzn } from "../src/format";
import type { Quote } from "../src/types";

afterEach(cleanup);
const split: Quote = { pack_id: "NET-01", gb: 3, days: 28, price_q: 900, mobile_q: 600, wallet_q: 300 };

describe("PaymentSplitCard", () => {
  it("shows the pack, validity, price and both parts of the split", () => {
    render(<PaymentSplitCard quote={split} lang="az" onConfirm={() => {}} onDecline={() => {}} disabled={false} resolved={false} />);
    expect(screen.getByText("3 GB · 28 gün")).toBeTruthy();
    expect(screen.getByTestId("price").textContent).toBe("9,00 AZN");
    expect(screen.getByTestId("mobile").textContent).toBe("6,00 AZN");
    expect(screen.getByTestId("wallet").textContent).toBe("3,00 AZN");
    expect(screen.getByText(/Avtomatik yenilənir/)).toBeTruthy();
  });

  it("buttons call their handlers once each", () => {
    const onConfirm = vi.fn(), onDecline = vi.fn();
    render(<PaymentSplitCard quote={split} lang="az" onConfirm={onConfirm} onDecline={onDecline} disabled={false} resolved={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Təsdiq et" }));
    fireEvent.click(screen.getByRole("button", { name: "İmtina" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onDecline).toHaveBeenCalledTimes(1);
  });

  it("buttons are disabled while a request is in flight", () => {
    const onConfirm = vi.fn();
    render(<PaymentSplitCard quote={split} lang="az" onConfirm={onConfirm} onDecline={() => {}} disabled resolved={false} />);
    const btn = screen.getByRole("button", { name: "Təsdiq et" }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    fireEvent.click(btn);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("a resolved offer has no buttons at all", () => {
    render(<PaymentSplitCard quote={split} lang="az" onConfirm={() => {}} onDecline={() => {}} disabled={false} resolved />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("Bu təklif artıq aktual deyil")).toBeTruthy();
  });

  it("a resolved offer shows what the account says happened", () => {
    const { rerender } = render(<PaymentSplitCard quote={split} lang="az" onConfirm={() => {}} onDecline={() => {}}
                                                  disabled={false} resolved outcome="accepted" />);
    expect(screen.getByText("Aktivləşdirildi")).toBeTruthy();
    rerender(<PaymentSplitCard quote={split} lang="az" onConfirm={() => {}} onDecline={() => {}} disabled={false}
                               resolved outcome="not_charged" />);
    expect(screen.getByText("Təklif bağlandı — ödəniş edilmədi")).toBeTruthy();
  });

  it("wallet-only purchase: the mobile part is 0,00", () => {
    render(<PaymentSplitCard quote={{ ...split, pack_id: "NET-02", gb: 6, price_q: 1200, mobile_q: 0, wallet_q: 1200 }}
                             lang="az" onConfirm={() => {}} onDecline={() => {}} disabled={false} resolved={false} />);
    expect(screen.getByTestId("mobile").textContent).toBe("0,00 AZN");
    expect(screen.getByTestId("wallet").textContent).toBe("12,00 AZN");
  });
});

describe("formatAzn", () => {
  it("uses a decimal comma except in English", () => {
    expect(formatAzn(399)).toBe("3,99 AZN");
    expect(formatAzn(15)).toBe("0,15 AZN");
    expect(formatAzn(1200, "en")).toBe("12.00 AZN");
  });
});
