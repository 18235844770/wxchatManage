export function addDays(iso: string, days: number): string {
  const [year, month, day] = iso.split("-").map(Number);
  if (!year || !month || !day) return iso;
  const date = new Date(Date.UTC(year, month - 1, day));
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function toHalfOpen(start: string, endInclusive: string): { start: string; end: string } {
  return { start, end: addDays(endInclusive, 1) };
}

export function localDate(ms: number, timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(ms));
}

export function reportPeriod(kind: string, anchor: string): { start: string; end: string } {
  const [year, month] = anchor.split("-").map(Number);
  if (kind === "weekly") return { start: anchor, end: addDays(anchor, 7) };
  if (kind === "monthly") {
    const start = `${year}-${String(month).padStart(2, "0")}-01`;
    const end = month === 12 ? `${year + 1}-01-01` : `${year}-${String(month + 1).padStart(2, "0")}-01`;
    return { start, end };
  }
  if (kind === "yearly") return { start: `${year}-01-01`, end: `${year + 1}-01-01` };
  return { start: anchor, end: addDays(anchor, 1) };
}

export function highlight(text: string, query: string): { text: string; hit: boolean }[] {
  if (!query) return [{ text, hit: false }];
  const lower = text.toLowerCase();
  const needle = query.toLowerCase();
  const parts: { text: string; hit: boolean }[] = [];
  let from = 0;
  let index = lower.indexOf(needle);
  while (index !== -1) {
    if (index > from) parts.push({ text: text.slice(from, index), hit: false });
    parts.push({ text: text.slice(index, index + query.length), hit: true });
    from = index + query.length;
    index = lower.indexOf(needle, from);
  }
  if (from < text.length || parts.length === 0) parts.push({ text: text.slice(from), hit: false });
  return parts.filter((part) => part.text.length > 0);
}
