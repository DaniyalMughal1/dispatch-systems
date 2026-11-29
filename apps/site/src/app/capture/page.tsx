import type { Metadata } from "next";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { notFound } from "next/navigation";

import { ReadmeCapture } from "@/components/capture/ReadmeCapture";
import type { ProposalJson } from "@/lib/contract";
import { loadDemoData } from "@/lib/data";

export const metadata: Metadata = { title: "Capture", robots: { index: false, follow: false } };

/** Storyboard for the README animation. Off unless NEXT_PUBLIC_ENABLE_CAPTURE=1 (local only). */
export default async function CapturePage() {
  if (process.env.NEXT_PUBLIC_ENABLE_CAPTURE !== "1") notFound();
  const { day, geometry } = await loadDemoData();
  const whatIf = JSON.parse(
    await readFile(path.join(process.cwd(), "public", "data", "what-if", "vehicle-w3-off-1100.json"), "utf8"),
  ) as ProposalJson;
  const focus = whatIf.comparison?.changes.find((c) => c.codes.includes("scheduled_to_unscheduled"))?.trip ?? "T20R";
  return <ReadmeCapture day={day} whatIf={whatIf} geometry={geometry} focusTrip={focus} />;
}
