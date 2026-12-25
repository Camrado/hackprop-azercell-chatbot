import { describe, expect, it } from "vitest";
import { receiptRows } from "../src/receipt";

describe("receipt", () => {
  it("takes every value from the account service's receipt", () => {
    const rows = receiptRows({ receipt_id: "p_1", pack_id: "NET-01", days: 28, price_q: 900, paid_mobile_q: 600, paid_wallet_q: 300 },
                             Date.UTC(2026, 11, 19, 15, 0), "az");
    expect(rows.slice(0, 4).map(([, v]) => v)).toEqual(["3 GB", "28 gün", "6,00 AZN", "3,00 AZN"]);
    expect(rows[4]?.[1]).toContain("19:00");
    expect(rows[5]?.[1]).toBe("p_1");
  });
});
