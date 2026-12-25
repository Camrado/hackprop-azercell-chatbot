import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, getReport, sendMessage } from "../src/api/client";

afterEach(() => vi.unstubAllGlobals());

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("api client", () => {
  it("first message sends the fixture, later ones the session id", async () => {
    const f = mockFetch(200, { session_id: "s_1", reply: "ok", sources: [], account: null, quote: null, lang: "az", latency_ms: 5 });
    await sendMessage("salam", { fixture: "split" });
    await sendMessage("bəli", { sessionId: "s_1" });
    const bodies = f.mock.calls.map((c) => JSON.parse(String((c as unknown as [string, RequestInit])[1].body)));
    expect(bodies[0]).toEqual({ fixture: "split", message: "salam" });
    expect(bodies[1]).toEqual({ session_id: "s_1", message: "bəli" });
    expect((f.mock.calls[0] as unknown as [string])[0]).toBe("/ui/message");
  });

  it("maps a server error body to ApiError with its kind", async () => {
    mockFetch(503, { error: "practice_unavailable", message: "Demo üçün məşq rejimi lazımdır" });
    await expect(getReport("s_1")).rejects.toMatchObject({ kind: "practice_unavailable", status: 503 });
  });

  it("network failure becomes ApiError('network')", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    const err = await sendMessage("x", { fixture: "standard" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).kind).toBe("network");
  });
});
