const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function parts(iso: string): [number, number, number] {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return [y, m, d];
}

/** "Sep 14" this year, "Sep 14, 2025" otherwise. */
export function shortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = parts(iso);
  const thisYear = new Date().getFullYear();
  return `${MONTHS[m - 1]} ${d}${y !== thisYear ? `, ${y}` : ""}`;
}

export function monthLabel(month: string | null | undefined): string {
  if (!month) return "";
  const [y, m] = month.split("-").map(Number);
  return `${MONTHS[m - 1]} ${y}`;
}

export function todayISO(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function daysSince(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const [y, m, d] = parts(iso);
  const then = Date.UTC(y, m - 1, d);
  const [ty, tm, td] = parts(todayISO());
  return Math.round((Date.UTC(ty, tm - 1, td) - then) / 86_400_000);
}

export function ago(iso: string | null | undefined): string {
  const days = daysSince(iso);
  if (days === null) return "—";
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 60) return `${days} days ago`;
  return `${Math.round(days / 30)} months ago`;
}

export const pct = (n: number, of: number) => (of ? Math.round((100 * n) / of) : 0);
export const plural = (n: number, word: string, many = word + "s") => `${n} ${n === 1 ? word : many}`;
