/** Presentation formatting. The demo's operating day is in America/Toronto. */

export const TIMEZONE = "America/Toronto";

const clock = new Intl.DateTimeFormat("en-CA", {
  timeZone: TIMEZONE,
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

export function hhmm(epoch: number): string {
  return clock.format(new Date(epoch * 1000));
}

export function windowLabel(window: [number, number] | null | undefined): string {
  if (!window) return "none";
  return `${hhmm(window[0])}–${hhmm(window[1])}`;
}

/** "1 h 05 min", "12 min", "45 s" */
export function duration(seconds: number): string {
  const s = Math.round(Math.abs(seconds));
  if (s < 60) return `${s} s`;
  const minutes = Math.round(s / 60);
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m === 0 ? `${h} h` : `${h} h ${String(m).padStart(2, "0")} min`;
}

export function signedMinutes(seconds: number): string {
  if (seconds === 0) return "0 min";
  const minutes = Math.round(seconds / 60);
  if (minutes === 0) return `${seconds > 0 ? "+" : "−"}${Math.abs(seconds)} s`;
  return `${minutes > 0 ? "+" : "−"}${Math.abs(minutes)} min`;
}

export function km(meters: number): string {
  return `${(meters / 1000).toFixed(meters < 10000 ? 1 : 0)} km`;
}

export function seconds(value: number): string {
  if (value < 0.01) return "<0.01 s";
  if (value < 10) return `${value.toFixed(2)} s`;
  return `${value.toFixed(1)} s`;
}

export function signed(n: number): string {
  if (n === 0) return "±0";
  return n > 0 ? `+${n}` : `−${Math.abs(n)}`;
}

export function percent(value: number | null): string {
  return value === null ? "–" : `${value.toFixed(1)}%`;
}

export function shortHash(hash: string): string {
  return hash.slice(0, 12);
}

export function dayLabel(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number) as [number, number, number];
  return new Intl.DateTimeFormat("en-CA", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(y, m - 1, d)));
}
