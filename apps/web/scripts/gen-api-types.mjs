// Regenerates src/lib/api/types.ts from the backend's static openapi.json export
// (docs/specs/frontend.md section 7). Deterministic: no live server, no network call. Shells out
// to the openapi-typescript CLI directly rather than its JS API, to avoid depending on that
// package's internal (non-guaranteed-stable) module layout.
//
// Usage: pnpm gen:api-types
// (regenerate apps/api/openapi.json first: `cd apps/api && uv run --no-sync python
// scripts/export_openapi.py`)

import { fileURLToPath } from "node:url";
import path from "node:path";
import { spawnSync } from "node:child_process";

const here = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(here, "..");
const specPath = path.resolve(webRoot, "..", "api", "openapi.json");
const outPath = path.resolve(webRoot, "src", "lib", "api", "types.ts");
const cliPath = path.resolve(webRoot, "node_modules", ".bin", "openapi-typescript");

const result = spawnSync(cliPath, [specPath, "-o", outPath], {
  cwd: webRoot,
  stdio: "inherit",
});

if (result.status !== 0) {
  process.exit(result.status ?? 1);
}

console.log(`wrote ${outPath}`);
