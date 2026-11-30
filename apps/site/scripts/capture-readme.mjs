// Records the README animation from the /capture storyboard, frame by frame.
//
//   NEXT_PUBLIC_ENABLE_CAPTURE=1 pnpm dev        # in another terminal
//   pnpm capture:readme                           # writes docs/assets/readme/dispatchs-demo.*
//
// Each frame is one deterministic state of two recorded engine proposals; the script waits for
// the map to finish rendering before every screenshot, then encodes MP4, GIF and a PNG still with
// ffmpeg (must be on PATH). Uses the installed Google Chrome (Playwright "chrome" channel).
import { execFileSync } from "node:child_process";
import { mkdir, rm, stat } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const site = path.resolve(here, "..");
const out = path.resolve(site, "../../docs/assets/readme");
const frames = path.resolve(site, "captures/readme-frames");
const base = process.env.CAPTURE_URL ?? "http://localhost:3000";
const FPS = Number(process.env.CAPTURE_FPS ?? 25);
const DURATION = 20;

await rm(frames, { recursive: true, force: true });
await mkdir(frames, { recursive: true });
await mkdir(out, { recursive: true });

const browser = await chromium.launch({
  channel: process.env.CAPTURE_CHANNEL ?? "chrome",
  headless: true,
  args: ["--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--use-angle=metal"],
});
const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
await page.goto(`${base}/capture`, { waitUntil: "networkidle" });
await page.waitForFunction(() => window.__dispatchMap?.loaded() && typeof window.__setFrame === "function", null, {
  timeout: 60_000,
});

async function settle() {
  await page.evaluate(
    () =>
      new Promise((resolve) => {
        const map = window.__dispatchMap;
        const done = () => resolve(undefined);
        const timer = setTimeout(done, 2500);
        requestAnimationFrame(() =>
          requestAnimationFrame(() => {
            if (map.loaded() && map.areTilesLoaded()) {
              clearTimeout(timer);
              requestAnimationFrame(done);
            } else {
              map.once("idle", () => {
                clearTimeout(timer);
                requestAnimationFrame(done);
              });
            }
          }),
        );
      }),
  );
}

const total = FPS * DURATION;
for (let i = 0; i < total; i++) {
  await page.evaluate((t) => window.__setFrame(t), i / FPS);
  await settle();
  await page.screenshot({ path: path.join(frames, `f${String(i).padStart(4, "0")}.png`) });
  if (i % FPS === 0) process.stdout.write(`\r${i / FPS}s / ${DURATION}s`);
}
process.stdout.write("\n");
await browser.close();

const input = path.join(frames, "f%04d.png");
const mp4 = path.join(out, "dispatchs-demo.mp4");
const gif = path.join(out, "dispatchs-demo.gif");
const png = path.join(out, "dispatchs-demo.png");
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", input, "-c:v", "libx264", "-preset", "slow", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", mp4]);
execFileSync("ffmpeg", [
  "-y", "-loglevel", "error", "-framerate", String(FPS), "-i", input,
  "-vf", "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
  "-loop", "0", gif,
]);
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(frames, `f${String(FPS * 10).padStart(4, "0")}.png`), "-compression_level", "9", png]);
for (const file of [mp4, gif, png]) console.log(`${path.relative(site, file)}  ${((await stat(file)).size / 1024).toFixed(0)} KB`);
