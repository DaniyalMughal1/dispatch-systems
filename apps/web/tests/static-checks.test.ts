import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

const SRC_ROOT = path.resolve(__dirname, "..", "src");

function walk(dir: string): string[] {
  const entries = readdirSync(dir);
  const files: string[] = [];
  for (const entry of entries) {
    const full = path.join(dir, entry);
    if (statSync(full).isDirectory()) {
      files.push(...walk(full));
    } else if (/\.(ts|tsx)$/.test(entry)) {
      files.push(full);
    }
  }
  return files;
}

const sourceFiles = walk(SRC_ROOT).filter((f) => !f.endsWith("lib/api/types.ts"));

describe("static checks (docs/specs/frontend.md section 18, test-list items 22-24)", () => {
  it("no raw scheduling/business-rule implementation in the frontend", () => {
    // No local IV/HC constant tables or CSV column-parsing logic -- the only scheduling-domain
    // vocabulary allowed in apps/web is the small, explicit label lookup tables under lib/labels/
    // that map an already-backend-produced code to a static string.
    const forbiddenPatterns = [/\bIV[1-9]\b/, /\bHC1[0-3]\b/, /required_driver_qualifications\s*=\s*new Set/];
    for (const file of sourceFiles) {
      const content = readFileSync(file, "utf-8");
      for (const pattern of forbiddenPatterns) {
        expect(content, `${file} matched forbidden pattern ${pattern}`).not.toMatch(pattern);
      }
    }
  });

  it("the API client is the only normal HTTP boundary used by UI components", () => {
    // The server-side proxy route handler is the one other fetch() site: it runs on the Next.js
    // server, never in the browser (docs/specs/access-control.md section 18).
    const allowedFiles = new Set([
      path.join(SRC_ROOT, "lib", "api", "client.ts"),
      path.join(SRC_ROOT, "app", "api", "[...path]", "route.ts"),
    ]);
    for (const file of sourceFiles) {
      if (allowedFiles.has(file)) continue;
      const content = readFileSync(file, "utf-8");
      expect(content, `${file} calls fetch() directly`).not.toMatch(/\bfetch\(/);
    }
  });

  it("no Google/provider browser calls", () => {
    for (const file of sourceFiles) {
      const content = readFileSync(file, "utf-8");
      expect(content).not.toMatch(/googleapis/i);
      expect(content).not.toMatch(/maps\.googleapis\.com/i);
      expect(content).not.toMatch(/AIza[0-9A-Za-z_-]{10,}/); // Google API key shape
    }
  });

  it("no browser-storage persistence of operational data (docs/specs/proposal-history.md section 12)", () => {
    // A persisted proposal is recovered after refresh by re-fetching it from the backend by the
    // id in the URL -- never by mirroring proposal payloads into localStorage/sessionStorage.
    // Comments may (and do) mention these APIs to say they are not used; only code counts.
    const stripComments = (source: string) => source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    for (const file of sourceFiles) {
      const content = stripComments(readFileSync(file, "utf-8"));
      expect(content, `${file} uses localStorage`).not.toMatch(/\blocalStorage\b/);
      expect(content, `${file} uses sessionStorage`).not.toMatch(/\bsessionStorage\b/);
      expect(content, `${file} uses IndexedDB`).not.toMatch(/\bindexedDB\b/);
    }
  });

  it("the backend credential never reaches browser code (docs/specs/access-control.md section 18)", () => {
    const serverOnly = path.join(SRC_ROOT, "app", "api", "[...path]", "route.ts");
    for (const file of sourceFiles) {
      const content = readFileSync(file, "utf-8");
      expect(content, `${file} exposes a public token variable`).not.toMatch(/NEXT_PUBLIC_[A-Z_]*(TOKEN|SECRET|KEY)/);
      if (file === serverOnly) continue;
      expect(content, `${file} reads the API credential`).not.toMatch(/DISPATCH_API_BEARER_TOKEN/);
      expect(content, `${file} sets an Authorization header in browser code`).not.toMatch(/["']authorization["']\s*:/i);
      expect(content, `${file} builds a Bearer header in browser code`).not.toMatch(/Bearer\s/);
    }
  });

  it("no dangerouslySetInnerHTML anywhere in the frontend", () => {
    for (const file of sourceFiles) {
      const content = readFileSync(file, "utf-8");
      expect(content, `${file} uses dangerouslySetInnerHTML`).not.toMatch(/dangerouslySetInnerHTML/);
    }
  });
});
