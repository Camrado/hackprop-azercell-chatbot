import type { Lang, Receipt } from "./types";
import { formatAzn, formatBaku } from "./format";
import { strings } from "./i18n";
import { packName } from "./packs";

/** Rows of the downloadable receipt; every value comes from the account service's receipt. */
export function receiptRows(r: Receipt, at: number, lang: Lang): [string, string][] {
  const t = strings(lang);
  return [
    [t.receiptPack, packName(String(r.pack_id ?? ""))],
    ...(r.days ? [[t.receiptTerm, t.days(r.days)] as [string, string]] : []),
    [t.fromMobile, formatAzn(Number(r.paid_mobile_q ?? 0), lang)],
    [t.fromWallet, formatAzn(Number(r.paid_wallet_q ?? 0), lang)],
    [t.receiptDate, formatBaku(at, { year: true })],
    [t.receiptId, String(r.receipt_id ?? "")],
  ];
}

const W = 720, PAD = 48, ROW = 52, SCALE = 2;

/** Draws the receipt as a PNG and saves it. Runs in the browser only; nothing is uploaded. */
export async function downloadReceipt(r: Receipt, at: number, lang: Lang): Promise<void> {
  const t = strings(lang);
  const rows = receiptRows(r, at, lang);
  const font = (weight: number, px: number) => `${weight} ${px}px Onest, system-ui, sans-serif`;
  await Promise.all([document.fonts.load(font(400, 20), "Ləğv ə"), document.fonts.load(font(700, 20), "Qəbz ə")]);
  const H = 236 + rows.length * ROW + 76;
  const c = document.createElement("canvas");
  c.width = W * SCALE; c.height = H * SCALE;
  const g = c.getContext("2d");
  if (!g) throw new Error("canvas unavailable");
  g.scale(SCALE, SCALE);
  const text = (s: string, x: number, y: number, f: string, color: string, align: CanvasTextAlign = "left") => {
    g.font = f; g.fillStyle = color; g.textAlign = align; g.fillText(s, x, y);
  };
  g.fillStyle = "#ffffff"; g.fillRect(0, 0, W, H);
  g.fillStyle = "#5c2483"; g.fillRect(0, 0, W, 188);
  text(t.receiptTitle, PAD, 72, font(700, 30), "#ffffff");
  text(t.appTitle, PAD, 104, font(400, 18), "#cbc5df");
  text(formatAzn(Number(r.price_q ?? 0), lang), PAD, 158, font(700, 40), "#ffffff");
  rows.forEach(([k, v], i) => {
    const y = 240 + i * ROW;
    text(k, PAD, y, font(400, 20), "#55485f");
    text(v, W - PAD, y, font(700, 20), "#1b0a28", "right");
    g.fillStyle = "#e3dde9"; g.fillRect(PAD, y + 18, W - 2 * PAD, 1);
  });
  text(t.receiptTestNote, PAD, H - 40, font(400, 17), "#6d6177");
  const blob = await new Promise<Blob | null>((res) => c.toBlob(res, "image/png"));
  if (!blob) throw new Error("png failed");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = `hackprop-qebz-${String(r.receipt_id ?? "alis")}.png`;
  document.body.appendChild(a); a.click(); a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
