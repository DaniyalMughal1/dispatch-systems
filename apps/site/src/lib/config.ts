/**
 * Public, build-time configuration. Every value is optional; with none set the site runs entirely
 * from precomputed engine output and open map tiles. See apps/site/.env.example.
 */

/** Base URL of the live demo solver (apps/api/demo_site/server.py). Unset = precomputed only. */
export const DEMO_API_URL = (process.env.NEXT_PUBLIC_DEMO_API_URL ?? "").replace(/\/$/, "");

/** A full MapLibre style URL. When set it replaces the built-in dark style entirely. */
export const MAP_STYLE_URL = process.env.NEXT_PUBLIC_MAP_STYLE_URL ?? "";

/** TileJSON URL of an OpenMapTiles-schema vector source for the built-in style. */
export const MAP_TILES_URL =
  process.env.NEXT_PUBLIC_MAP_TILES_URL ?? "https://tiles.openfreemap.org/planet";

/** Glyph (font) URL template for map labels. */
export const MAP_GLYPHS_URL =
  process.env.NEXT_PUBLIC_MAP_GLYPHS_URL ?? "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";

/** Extra attribution for a tile source whose TileJSON does not carry its own (OpenFreeMap's does). */
export const MAP_ATTRIBUTION = process.env.NEXT_PUBLIC_MAP_ATTRIBUTION ?? "";

/** Pyodide distribution used to run the real Python validator in the browser for the challenge. */
export const PYODIDE_INDEX_URL =
  process.env.NEXT_PUBLIC_PYODIDE_INDEX_URL ?? "https://cdn.jsdelivr.net/pyodide/v0.27.8/full/";

export const REPO_URL =
  process.env.NEXT_PUBLIC_REPO_URL ?? "https://github.com/DaniyalMughal1/dispatch-systems";

export function repoBlob(path: string): string {
  return `${REPO_URL}/blob/main/${path}`;
}
