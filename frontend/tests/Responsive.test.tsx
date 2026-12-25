import { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { AccountStrip } from "../src/components/AccountStrip";
import { HourChart } from "../src/admin/views/Overview";
import { formatBaku, formatCount } from "../src/format";
import type { Account } from "../src/types";

afterEach(cleanup);
const account: Account = { tariff: "DM-05", tariff_name: "T", line_status: "active", roaming_active: false, mobile_q: 600, wallet_q: 500, packs: [], last_receipt: null };

describe("AccountStrip", () => {
  it("shows both balances, and what a yes would leave while an offer is open", () => {
    const onOpen = vi.fn();
    const props = { ref_: createRef<HTMLButtonElement>(), account, lang: "az" as const, open: false, onOpen };
    const { rerender } = render(<AccountStrip {...props} quote={null} />);
    const strip = screen.getByRole("button");
    expect(strip.textContent).toContain("Mobil balans6,00 AZN");
    expect(strip.textContent).not.toContain("Təsdiqdən sonra");
    rerender(<AccountStrip {...props} quote={{ pack_id: "NET-01", gb: 3, days: 28, price_q: 900, mobile_q: 600, wallet_q: 300 }} />);
    expect(strip.textContent).toContain("Təsdiqdən sonra: 0,00 AZN");
    expect(strip.textContent).toContain("Təsdiqdən sonra: 2,00 AZN");
    fireEvent.click(strip);
    expect(onOpen).toHaveBeenCalledTimes(1);
  });
});

describe("HourChart", () => {
  it("every value is also in a table, and tapping an hour reads it out", () => {
    const { container } = render(<HourChart hourly={[{ hour: 1766127600, turns: 12, p95_ms: 4100 }, { hour: 1766131200, turns: 5, p95_ms: 900 }]} />);
    expect(screen.getAllByRole("row")).toHaveLength(3);
    const read = container.querySelector(".adm-hours__read");
    expect(read?.textContent).toBe("12:00 · 5 mesaj · p95 900 ms"); // latest hour by default
    fireEvent.pointerDown(container.querySelectorAll(".adm-hours__col")[0] as Element);
    expect(read?.textContent).toBe("11:00 · 12 mesaj · p95 4,1 s");
  });
});

describe("formats", () => {
  it("dates are day first in Baku time; thousands never use a comma", () => {
    const t = Date.UTC(2026, 11, 19, 20, 30, 5);
    expect(formatBaku(t, { year: true })).toBe("20.12.2026 00:30");
    expect(formatBaku(t, { seconds: true })).toBe("20.12 00:30:05");
    expect([999, 182000, 1234567].map(formatCount)).toEqual(["999", "182\u00a0000", "1\u00a0234\u00a0567"]);
  });
});
