// Screenshots of every experience at four widths, plus a scripted walkthrough video.
//
//   pnpm dev          # or pnpm build && pnpm start, in another terminal
//   pnpm capture:screens
//
// Writes captures/screens/*.png and captures/walkthrough.mp4 (both git-ignored). Uses the
// installed Google Chrome (Playwright "chrome" channel) and ffmpeg for the video conversion.
import { execFileSync } from "node:child_process";
import { mkdir, readdir, rename, rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const site = path.resolve(here, "..");
const outDir = path.resolve(site, "captures");
const screens = path.join(outDir, "screens");
const base = process.env.CAPTURE_URL ?? "http://localhost:3000";
await mkdir(screens, { recursive: true });

const browser = await chromium.launch({
  channel: process.env.CAPTURE_CHANNEL ?? "chrome",
  headless: true,
  args: ["--ignore-gpu-blocklist", "--use-angle=metal"],
});

const devices = [
  { name: "desktop", width: 1440, height: 900, scale: 2 },
  { name: "laptop", width: 1280, height: 800, scale: 2 },
  { name: "tablet", width: 768, height: 1024, scale: 2 },
  { name: "mobile", width: 390, height: 844, scale: 3, mobile: true },
];

async function mapIdle(page) {
  await page
    .waitForFunction(() => document.querySelectorAll(".maplibregl-canvas").length > 0, null, { timeout: 30_000 })
    .catch(() => undefined);
  await page.waitForTimeout(2500);
}

for (const d of devices) {
  const context = await browser.newContext({
    viewport: { width: d.width, height: d.height },
    deviceScaleFactor: d.scale,
    isMobile: Boolean(d.mobile),
    hasTouch: Boolean(d.mobile),
  });
  const page = await context.newPage();
  await page.goto(base, { waitUntil: "networkidle" });
  await mapIdle(page);
  await page.screenshot({ path: path.join(screens, `${d.name}-1-intro.png`) });
  for (const [i, id] of ["dispatch-a-day", "challenge", "envelope", "architecture"].entries()) {
    await page.locator(`#${id}`).scrollIntoViewIfNeeded();
    await page.evaluate((anchor) => document.getElementById(anchor)?.scrollIntoView({ block: "start" }), id);
    await page.waitForTimeout(id === "challenge" ? 6000 : 2500);
    await page.screenshot({ path: path.join(screens, `${d.name}-${i + 2}-${id}.png`) });
  }
  await context.close();
  console.log(`screens: ${d.name}`);
}

// ---- Walkthrough video ------------------------------------------------------------------------
const videoDir = path.join(outDir, "video-tmp");
await rm(videoDir, { recursive: true, force: true });
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  recordVideo: { dir: videoDir, size: { width: 1440, height: 900 } },
});
const page = await context.newPage();
const pause = (ms) => page.waitForTimeout(ms);
const smooth = (id) =>
  page.evaluate((anchor) => document.getElementById(anchor)?.scrollIntoView({ behavior: "smooth", block: "start" }), id);

await page.goto(base, { waitUntil: "networkidle" });
await mapIdle(page);
await pause(2500);
await smooth("dispatch-a-day");
await pause(2500);
// Select a vehicle lane, then one of its trips.
await page.locator("svg text", { hasText: /^W1$/ }).first().click();
await pause(2500);
await page.locator("svg text", { hasText: /^T03$/ }).first().click({ force: true }).catch(() => undefined);
await pause(3000);
// Constraints, then a recorded what-if.
await page.getByRole("tab", { name: "Constraints" }).click();
await pause(2500);
await page.getByRole("tab", { name: "What if" }).click();
await pause(1200);
await page.getByRole("radio", { name: /Vehicle availability/ }).click();
await pause(800);
await page.getByRole("button", { name: /W3 goes off the road at 11:00/ }).click();
await pause(3500);
await page.getByRole("button", { name: "Original", exact: true }).click();
await pause(1800);
await page.getByRole("button", { name: "What-if", exact: true }).click();
await pause(1800);
// Challenge.
await smooth("challenge");
await page.waitForFunction(() => document.body.innerText.includes("in your browser"), null, { timeout: 60_000 });
await pause(1500);
const assign = async (trip, van) => {
  await page.getByRole("button", { name: new RegExp(`^${trip}\\b`) }).first().click();
  await pause(500);
  await page.getByRole("button", { name: `Assign ${trip} here` }).nth(van).click();
  await pause(1000);
};
await assign("C1", 1);
await assign("C3", 1);
await assign("C2", 1); // a wheelchair rider on a standard van: the validator objects
await pause(2500);
await page.getByRole("button", { name: "Reset" }).click();
await assign("C2", 0);
await assign("C1", 1);
await assign("C4", 2);
await pause(1500);
await page.getByRole("button", { name: /Reveal CP-SAT/ }).click();
await pause(3500);
// Envelope.
await smooth("envelope");
await pause(2500);
await page.getByRole("button", { name: "Before profile selector" }).click();
await pause(2200);
await page.getByRole("button", { name: "Shipped selector" }).click();
await pause(1500);
await page.getByRole("button", { name: /Manhattan 20\/4/ }).first().click();
await pause(2500);
await smooth("architecture");
await pause(3000);
await context.close();
await browser.close();

const [webm] = (await readdir(videoDir)).filter((f) => f.endsWith(".webm"));
const mp4 = path.join(outDir, "walkthrough.mp4");
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(videoDir, webm), "-c:v", "libx264", "-crf", "23", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", mp4]);
await rename(path.join(videoDir, webm), path.join(outDir, "walkthrough.webm")).catch(() => undefined);
await rm(videoDir, { recursive: true, force: true });
console.log(`walkthrough: ${path.relative(site, mp4)}`);
