import { readFile } from "node:fs/promises";
import path from "node:path";

import type { ChallengePayload, DayPayload, EnvelopePayload } from "./contract";

/** Read the precomputed engine output at build/render time (never fetched by the browser twice). */
async function read<T>(name: string): Promise<T> {
  const file = path.join(process.cwd(), "public", "data", name);
  return JSON.parse(await readFile(file, "utf8")) as T;
}

export async function loadDemoData() {
  const [day, challenge, envelope, geometry] = await Promise.all([
    read<DayPayload>("toronto-day.json"),
    read<ChallengePayload>("challenge-morning.json"),
    read<EnvelopePayload>("envelope.json"),
    read<{ legs: Record<string, string> }>("geometry.json"),
  ]);
  return { day, challenge, envelope, geometry: geometry.legs };
}

/** UTC epoch of a local wall-clock time on a date in a time zone. */
export function localEpoch(isoDate: string, hhmm: string, timeZone: string): number {
  const [y, m, d] = isoDate.split("-").map(Number) as [number, number, number];
  const [hh, mm] = hhmm.split(":").map(Number) as [number, number];
  const guess = Date.UTC(y, m - 1, d, hh, mm) / 1000;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(guess * 1000));
  const localH = Number(parts.find((p) => p.type === "hour")!.value);
  const localM = Number(parts.find((p) => p.type === "minute")!.value);
  const offsetMinutes = localH * 60 + localM - (hh * 60 + mm);
  return guess - offsetMinutes * 60;
}
