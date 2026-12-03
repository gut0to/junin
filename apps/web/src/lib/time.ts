/**
 * Date helpers. The server stores UTC; the UI shows and edits wall-clock time
 * in the workspace timezone (default America/Sao_Paulo), independent of the
 * device timezone.
 */

export const DEFAULT_TZ = "America/Sao_Paulo";

function parts(date: Date, timeZone: string): Record<string, number> {
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  const out: Record<string, number> = {};
  for (const p of fmt.formatToParts(date)) {
    if (p.type !== "literal") out[p.type] = Number(p.value);
  }
  return out;
}

/** Offset (ms) of `timeZone` at instant `date`: local wall clock minus UTC. */
export function tzOffsetMs(date: Date, timeZone: string): number {
  const p = parts(date, timeZone);
  const asUtc = Date.UTC(p.year ?? 0, (p.month ?? 1) - 1, p.day ?? 1, p.hour ?? 0, p.minute ?? 0, p.second ?? 0);
  return asUtc - Math.floor(date.getTime() / 1000) * 1000;
}

/** Convert a wall-clock date ("YYYY-MM-DD") + time ("HH:MM") in `timeZone` to a UTC ISO string. */
export function zonedToUtcIso(day: string, time: string, timeZone: string): string {
  const [y, m, d] = day.split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  if (!y || !m || !d || hh === undefined || mm === undefined || Number.isNaN(hh) || Number.isNaN(mm)) {
    throw new Error("Data ou hora inválida.");
  }
  const guess = Date.UTC(y, m - 1, d, hh, mm);
  // Two candidates handle DST transitions. A wall time that does not exist
  // (spring-forward gap) resolves forward, like Python's zoneinfo with fold=0.
  const first = guess - tzOffsetMs(new Date(guess), timeZone);
  const second = guess - tzOffsetMs(new Date(first), timeZone);
  const matches = (ts: number) => {
    const p = parts(new Date(ts), timeZone);
    return p.hour === hh && p.minute === mm && p.day === d;
  };
  const ts = matches(second) ? second : first;
  return new Date(ts).toISOString();
}

/** Wall-clock pieces ("YYYY-MM-DD", "HH:MM") of an instant in `timeZone`. */
export function utcToZoned(iso: string, timeZone: string): { day: string; time: string } {
  const p = parts(new Date(iso), timeZone);
  const pad = (n: number | undefined) => String(n ?? 0).padStart(2, "0");
  return { day: `${p.year}-${pad(p.month)}-${pad(p.day)}`, time: `${pad(p.hour)}:${pad(p.minute)}` };
}

export function todayIn(timeZone: string, now: Date = new Date()): string {
  return utcToZoned(now.toISOString(), timeZone).day;
}

export function addDays(day: string, n: number): string {
  const [y, m, d] = day.split("-").map(Number);
  const dt = new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, (d ?? 1) + n));
  return dt.toISOString().slice(0, 10);
}

/** Monday-based start of week for a "YYYY-MM-DD" day. */
export function startOfWeek(day: string): string {
  const [y, m, d] = day.split("-").map(Number);
  const dow = new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1)).getUTCDay();
  return addDays(day, -((dow + 6) % 7));
}

export function startOfMonth(day: string): string {
  return `${day.slice(0, 7)}-01`;
}

export function daysInMonth(day: string): number {
  const [y, m] = day.split("-").map(Number);
  return new Date(Date.UTC(y ?? 1970, m ?? 1, 0)).getUTCDate();
}

export function formatDateTime(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("pt-BR", { timeZone, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

export function formatTime(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("pt-BR", { timeZone, hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

/** Format a calendar date ("YYYY-MM-DD") without shifting it through a timezone. */
export function formatDay(day: string | null | undefined, opts: Intl.DateTimeFormatOptions = { day: "2-digit", month: "short" }): string {
  if (!day) return "";
  const [y, m, d] = day.slice(0, 10).split("-").map(Number);
  return new Intl.DateTimeFormat("pt-BR", { ...opts, timeZone: "UTC" }).format(new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1)));
}

export function formatLongDay(day: string): string {
  return formatDay(day, { weekday: "long", day: "numeric", month: "long" });
}

export function relativeFromNow(iso: string, now: Date = new Date()): string {
  const diff = new Date(iso).getTime() - now.getTime();
  const rtf = new Intl.RelativeTimeFormat("pt-BR", { numeric: "auto" });
  const abs = Math.abs(diff);
  if (abs < 60_000) return "agora";
  if (abs < 3_600_000) return rtf.format(Math.round(diff / 60_000), "minute");
  if (abs < 86_400_000) return rtf.format(Math.round(diff / 3_600_000), "hour");
  return rtf.format(Math.round(diff / 86_400_000), "day");
}

/** Due label for a task-like item that has either a date or a datetime. */
export function dueLabel(item: { due_at?: string | null; due_date?: string | null }, timeZone: string): string {
  if (item.due_at) return formatDateTime(item.due_at, timeZone);
  if (item.due_date) return formatDay(item.due_date);
  return "";
}

export const TIMEZONES = [
  "America/Sao_Paulo",
  "America/Manaus",
  "America/Belem",
  "America/Fortaleza",
  "America/Recife",
  "America/Bahia",
  "America/Cuiaba",
  "America/Campo_Grande",
  "America/Porto_Velho",
  "America/Boa_Vista",
  "America/Rio_Branco",
  "America/Noronha",
  "UTC",
  "Europe/Lisbon",
  "America/New_York",
];
