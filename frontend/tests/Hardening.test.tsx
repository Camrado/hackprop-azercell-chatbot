import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Root } from "../src/Root";
import { LoginForm } from "../src/admin/LoginModal";
import { Stale, State, useData } from "../src/admin/views/common";
import { SourceDrawer } from "../src/components/SourceDrawer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const FIXTURES = [{ name: "split", label: "Bölünmüş ödəniş", description: "d" }, { name: "low", label: "Az vəsait", description: "d" }];
const reply = (sid: string, text: string) => ({
  session_id: sid, reply: text, sources: [], lang: "az", latency_ms: 5,
  account: { tariff: "DM-05", tariff_name: "T", line_status: "active", roaming_active: false, mobile_q: 600, wallet_q: 500, packs: [], last_receipt: null },
  quote: { pack_id: "NET-01", gb: 3, days: 28, price_q: 900, mobile_q: 600, wallet_q: 300 },
});

/** /ui/message answers only when the test says so. */
function server() {
  const waiting: ((r: Response) => void)[] = [];
  const bodies: Record<string, string>[] = [];
  vi.stubGlobal("fetch", vi.fn((path: string, init?: RequestInit) => {
    if (path === "/ui/fixtures") return Promise.resolve(json(FIXTURES));
    if (path === "/ui/message") { bodies.push(JSON.parse(String(init?.body))); return new Promise<Response>((r) => waiting.push(r)); }
    if (path === "/admin/api/me") return Promise.resolve(json({ ok: true }));
    return Promise.resolve(json({}, 500));
  }));
  return { bodies, answer: async (r: Response) => { await act(async () => { waiting.shift()?.(r); await Promise.resolve(); }); } };
}
const type = (text: string) => {
  fireEvent.change(screen.getByLabelText("Sualınızı yazın…"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Göndər" }));
};

beforeEach(() => history.replaceState(null, "", "/"));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("switching the test account while a reply is on its way", () => {
  it("drops the old account's reply and starts the next message on the new account", async () => {
    const s = server();
    render(<Root />);
    const picker = await screen.findByLabelText("Test hesabı");
    type("3 GB al");
    fireEvent.change(picker, { target: { value: "low" } });
    await s.answer(json(reply("s_old", "köhnə təklif")));
    expect(screen.queryByText("köhnə təklif")).toBeNull();
    expect(screen.queryByRole("button", { name: "Təsdiq et" })).toBeNull();
    type("salam"); // not stuck on the dropped request, and not sent into the old session
    expect(s.bodies[1]).toEqual({ fixture: "low", message: "salam" });
  });
});

describe("confirming", () => {
  it("many clicks before the next render send one message", async () => {
    const s = server();
    render(<Root />);
    type("3 GB al");
    await s.answer(json(reply("s_1", "təklif")));
    const yes = screen.getByRole("button", { name: "Təsdiq et" });
    act(() => { for (let i = 0; i < 10; i++) yes.click(); });
    expect(s.bodies.map((b) => b.message)).toEqual(["3 GB al", "Bəli, təsdiq edirəm"]);
  });
});

describe("the conversation and the admin panel", () => {
  it("keeps the conversation while the admin panel is open", async () => {
    const s = server();
    render(<Root />);
    type("3 GB al");
    await s.answer(json(reply("s_1", "təklif mətni")));
    fireEvent.click(await screen.findByRole("button", { name: "Admin" }));
    await screen.findByRole("heading", { name: "Ümumi baxış" });
    expect(document.title).toBe("Ümumi baxış · İdarə paneli");
    expect(screen.queryByRole("button", { name: "Təsdiq et" })).toBeNull(); // hidden, not reachable
    fireEvent.click(screen.getByRole("button", { name: "Söhbətə qayıt" }));
    expect(screen.getByText("təklif mətni")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Təsdiq et" })).toBeTruthy();
    expect(document.title).toBe("HackProp köməkçisi");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Admin" }));
  });
});

describe("focus", () => {
  it("confirming an offer moves focus to the message box", async () => {
    const s = server();
    render(<Root />);
    type("3 GB al");
    await s.answer(json(reply("s_1", "təklif")));
    const yes = screen.getByRole("button", { name: "Təsdiq et" });
    yes.focus();
    fireEvent.click(yes);
    expect(document.activeElement).toBe(screen.getByLabelText("Sualınızı yazın…"));
  });

  it("Tab cannot leave the source drawer", () => {
    render(<><button type="button">arxa</button><SourceDrawer source={{ code: "NET-01", title: "t", text: "x", page: 1 }} lang="az" onClose={() => {}} /></>);
    const close = screen.getByRole("button", { name: "Bağla" });
    expect(fireEvent.keyDown(window, { key: "Tab" })).toBe(false); // default prevented
    expect(document.activeElement).toBe(close);
    screen.getByRole("button", { name: "arxa" }).focus();
    fireEvent.keyDown(window, { key: "Tab" });
    expect(document.activeElement).toBe(close);
  });

  it("closing the login returns focus to the button that opened it", () => {
    const opener = document.createElement("button");
    document.body.appendChild(opener);
    opener.focus();
    const { unmount } = render(<LoginForm onClose={() => {}} onSuccess={() => {}} />);
    expect(document.activeElement).toBe(screen.getByLabelText("İstifadəçi adı"));
    unmount();
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
});

describe("admin errors", () => {
  it("a server failure at login is not reported as a wrong password", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    render(<LoginForm onClose={() => {}} onSuccess={() => {}} />);
    fireEvent.submit(screen.getByRole("dialog"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Serverə qoşulmaq mümkün olmadı"));
  });

  function View({ load, filter }: { load: (f: string) => Promise<string>; filter: string }) {
    const q = useData(() => load(filter), () => {}, 0, [filter]);
    return <><Stale q={q} />{q.data === null ? <State error={q.error} onRetry={q.reload} /> : <p>{q.data}</p>}<button type="button" onClick={q.reload}>yenilə</button></>;
  }

  it("a failed refresh keeps the data, says it is old, and recovers on retry", async () => {
    const load = vi.fn<(f: string) => Promise<string>>().mockResolvedValueOnce("A1").mockRejectedValueOnce(new Error("x")).mockResolvedValueOnce("A2");
    render(<View load={load} filter="a" />);
    await screen.findByText("A1");
    fireEvent.click(screen.getByText("yenilə"));
    expect((await screen.findByRole("status")).textContent).toContain("Məlumat yenilənmir");
    expect(screen.getByText("A1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Yenidən cəhd et" }));
    await screen.findByText("A2");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("never shows one filter's rows under another filter", async () => {
    const load = vi.fn<(f: string) => Promise<string>>().mockResolvedValueOnce("A1").mockRejectedValueOnce(new Error("x"));
    const { rerender } = render(<View load={load} filter="a" />);
    await screen.findByText("A1");
    rerender(<View load={load} filter="b" />);
    await screen.findByRole("alert");
    expect(screen.queryByText("A1")).toBeNull();
  });

  it("ignores a slow answer for a filter that is no longer selected", async () => {
    let slow: (v: string) => void = () => {};
    const load = (f: string) => f === "a" ? new Promise<string>((r) => { slow = r; }) : Promise.resolve("B1");
    const { rerender } = render(<View load={load} filter="a" />);
    rerender(<View load={load} filter="b" />);
    await screen.findByText("B1");
    await act(async () => { slow("A1"); await Promise.resolve(); });
    expect(screen.getByText("B1")).toBeTruthy();
  });
});
