# dispatchs.ca — interactive demo

A public, no-account demonstration of the Dispatch Systems engine on synthetic data:

* **Dispatch a Day**: a 50-trip synthetic Toronto day on a map with one timeline lane per vehicle,
  typed what-if edits, proposal comparison, and every assignment's hard-constraint facts.
* **You vs. CP-SAT**: dispatch ten trips by hand; the repository's own Python validator checks
  every move in the browser (Pyodide), then the solver's proven optimum is revealed.
* **The Envelope**: 21 recorded benchmark runs showing where the exact solver proves optimality
  within its 30 s guard and where it does not.

Every plan on the site was produced by the real engine. The scope and rules are in
[`docs/specs/public-demo.md`](../../docs/specs/public-demo.md).

## Run locally

Needs Node.js 20+ and pnpm. No API key and no backend are required.

```bash
cd apps/site
pnpm install
pnpm dev            # http://localhost:3000
```

Production build:

```bash
pnpm build && pnpm start
```

Checks: `pnpm typecheck`, `pnpm lint`, `pnpm test`.

## What is precomputed and what is live

| Part | Where it runs | Needs a backend? |
|---|---|---|
| Original day, 50 recorded what-ifs, challenge optimum, Envelope | Engine output committed in `public/data/` | No |
| Challenge validation | Python validator in the browser (Pyodide from jsDelivr) | No |
| Custom what-if edits | `apps/api/demo_site/server.py` | Yes, optional |

Without `NEXT_PUBLIC_DEMO_API_URL` the site is fully functional in recorded mode and says so.

## Regenerate the data

The data is generated from the engine, never edited by hand:

```bash
cd apps/api
uv sync
PYTHONPATH=. uv run python -m demo_site.build          # ~5 minutes; writes apps/site/public/{data,engine}
PYTHONPATH=. uv run python -m demo_site.envelope verify # optional: re-runs the two headline Envelope results
uv run pytest tests/demo_site                           # re-validates everything the site shows
```

Routing data is already recorded in `apps/api/demo_site/data/`. To re-record it from OpenStreetMap
(only needed when places change), run a local OSRM router with Docker:

```bash
mkdir -p ~/.cache/dispatch-demo/osrm && cd ~/.cache/dispatch-demo/osrm
curl -LO https://download.bbbike.org/osm/bbbike/Toronto/Toronto.osm.pbf
IMG=ghcr.io/project-osrm/osrm-backend:v6.0.0
docker run --rm -v "$PWD:/data" $IMG osrm-extract -p /opt/car.lua /data/Toronto.osm.pbf
docker run --rm -v "$PWD:/data" $IMG osrm-partition /data/Toronto.osrm
docker run --rm -v "$PWD:/data" $IMG osrm-customize /data/Toronto.osrm
docker run -d --name dispatch-osrm -p 127.0.0.1:5055:5000 -v "$PWD:/data" $IMG osrm-routed --algorithm mld --max-table-size 2000 /data/Toronto.osrm
cd -  # back to apps/api
PYTHONPATH=. uv run python -m demo_site.record stops    --osrm http://127.0.0.1:5055
PYTHONPATH=. uv run python -m demo_site.record geometry --osrm http://127.0.0.1:5055
```

## Deploy the website on Vercel

The site is a static Next.js app; no server functions run in production.

1. Import the GitHub repository in Vercel.
2. **Root Directory:** `apps/site`. Framework preset: Next.js (detected).
3. **Install command:** `pnpm install` · **Build command:** `pnpm build` · Output: default.
4. Node.js version: 20.x or newer.
5. Environment variables: none required. Optional ones are listed in [`.env.example`](.env.example);
   all are public `NEXT_PUBLIC_*` values, never secrets. Set `NEXT_PUBLIC_SITE_URL=https://dispatchs.ca`.
6. Add the `dispatchs.ca` domain in Vercel's project settings.

`/capture` (the README animation storyboard) returns 404 unless `NEXT_PUBLIC_ENABLE_CAPTURE=1`, which
should stay unset in production.

Vercel's Hobby plan is limited to personal, non-commercial use. A site promoting a product may need
the Pro plan ($20 per user per month). Cloudflare Pages is a free static alternative.

## The live solver (optional, separate backend)

`apps/api/demo_site/server.py` is a small FastAPI app: one POST endpoint, no database, no
credentials, no Google provider. It should run as a container, not as a Vercel function:

* OR-Tools is a native CPU-bound library. Locally, `ortools` (59 MB), `pandas` (35 MB) and `numpy`
  (16 MB) dominate an environment of about 200 MB. That is close to serverless bundle limits, and it
  has not been tested on Vercel.
* The process solves the baseline once at start-up (about 3 s). Each edit is then solved twice,
  once to read solver diagnostics and once through the product pipeline. On the build machine
  (Apple M5) the recorded pipeline took 1.6–6.2 s per edit, median 2.4 s, so a live answer takes
  about 3–13 s. Expect slower on a small cloud CPU. Diagnostics are process-global, so run one
  solve per process (`DEMO_MAX_CONCURRENT=1`) and scale with instances.

A container definition is in [`apps/api/Dockerfile.demo`](../api/Dockerfile.demo). A scale-to-zero
host such as Google Cloud Run fits: concurrency 1, 1 vCPU, 1 GiB, max instances 2–3, request timeout
120 s. Then set `NEXT_PUBLIC_DEMO_API_URL` on Vercel and `DEMO_ALLOWED_ORIGINS=https://dispatchs.ca`
(plus `DEMO_TRUST_PROXY=1` behind a proxy) on the solver.

| Variable | Default | Meaning |
|---|---|---|
| `DEMO_ALLOWED_ORIGINS` | `http://localhost:3000` | Comma-separated CORS origins |
| `DEMO_MAX_CONCURRENT` | `1` | Solves at once per process |
| `DEMO_QUEUE_SECONDS` | `15` | Wait for a free slot before answering 503 BUSY |
| `DEMO_RATE_BURST` / `DEMO_RATE_SECONDS` | `6` / `20` | Per-client token bucket |
| `DEMO_CACHE_SIZE` | `256` | Cached results, keyed by input fingerprint |
| `DEMO_TRUST_PROXY` | unset | Use the first `X-Forwarded-For` address as the client |

**Platform note, measured 2026-11-29.** The container (Linux, aarch64, OR-Tools 9.15.6755) was
given the same input as a recorded what-if (the input fingerprints matched). It returned the same
proven objective values, 47 trips and zero lateness, but a different optimal assignment from the
macOS build machine: 33 trips were on different vehicles. CP-SAT's determinism holds on one
platform, not across operating-system builds. So a live answer can differ from the recorded one
for the same edit; both are labelled with where they were solved.

For heavier public traffic, put Cloudflare Turnstile and a shared rate limiter (for example Upstash)
in front; both have free tiers.

## Maps, routing and their terms

* **Tiles:** [OpenFreeMap](https://openfreemap.org) vector tiles (OpenMapTiles schema). No key,
  commercial use allowed, attribution shown on the map. No SLA; for guaranteed service, host a
  [Protomaps](https://protomaps.com) PMTiles extract (for example on Cloudflare R2) and set
  `NEXT_PUBLIC_MAP_TILES_URL`, or set `NEXT_PUBLIC_MAP_STYLE_URL` to any MapLibre style.
* **Travel times and road geometry:** a self-hosted OSRM router over the BBBike Toronto extract
  (ODbL, © OpenStreetMap contributors), recorded once. The site never calls a routing service.
* **Google Maps Platform is not used.** Its terms forbid showing Routes content on a non-Google map
  and storing it; see [`docs/GOOGLE_ROUTES_TERMS_REVIEW.md`](../../docs/GOOGLE_ROUTES_TERMS_REVIEW.md).
* **Pyodide** is loaded from jsDelivr (`NEXT_PUBLIC_PYODIDE_INDEX_URL` can point elsewhere).

## Expected monthly cost

| Setup | Cost |
|---|---|
| Recorded mode only (Vercel Hobby or Cloudflare Pages, OpenFreeMap) | $0, or $20 on Vercel Pro if commercial |
| Plus live solver on Cloud Run (scale to zero, about 500 solves a day at a few seconds each) | About $0–5 by arithmetic within Cloud Run's free tier (180,000 vCPU-seconds a month in Tier 1 regions; Toronto and Montreal are Tier 2) |
| Plus live solver on a flat VPS instead | About €17–36 a month (Hetzner, EU) |

Prices were checked on 2026-11-28 and change; check the providers before committing.

## Assets

`pnpm capture:readme` records the README animation from `/capture` (needs
`NEXT_PUBLIC_ENABLE_CAPTURE=1`, installed Chrome and ffmpeg). `pnpm capture:screens` writes
screenshots at four widths and a walkthrough video to `captures/` (git-ignored).
