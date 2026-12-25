/** Display names of the three purchasable packs (codes come from the knowledge base). */
const NAMES: Record<string, string> = { "NET-09": "Həftəlik 2 GB", "NET-01": "3 GB", "NET-02": "6 GB" };

export function packName(id: string, fallback = id): string {
  return NAMES[id] ?? fallback;
}
