export function pct(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined ? "—" : `${value.toFixed(digits)}%`;
}

export function num(value: number | null | undefined, unit = "", digits = 1): string {
  return value === null || value === undefined ? "—" : `${value.toFixed(digits)}${unit}`;
}

export function ago(ts: number | null | undefined, now = Date.now() / 1000): string {
  if (!ts) return "never";
  const s = Math.max(0, Math.round(now - ts));
  if (s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export function clock(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function dateTime(ts: number): string {
  return new Date(ts * 1000).toLocaleString([], {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function weekday(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString([], { weekday: "short" });
}

export function signed(value: number): string {
  return `${value > 0 ? "+" : value < 0 ? "−" : "±"}${Math.abs(value).toFixed(1)}`;
}

export const SOURCE_LABEL = {
  live: "Live forecast",
  cached: "Cached forecast",
  predicted: "Local prediction",
  static: "No forecast",
} as const;

/** Litres in Indian style: 4,52,300 L, or "4.5 lakh L" for big numbers. */
export function litres(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1e7) return `${(value / 1e7).toFixed(1)} crore L`;
  if (abs >= 1e5) return `${(value / 1e5).toFixed(1)} lakh L`;
  return `${Math.round(value).toLocaleString("en-IN")} L`;
}

export function monthLabel(month: string): string {
  return new Date(`${month}-01T00:00:00`).toLocaleDateString([], { month: "short", year: "2-digit" });
}
