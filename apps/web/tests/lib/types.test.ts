import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/types";

describe("generated OpenAPI types (test-list item 26)", () => {
  it("compile and a minimal literal of a generated shape can be constructed", () => {
    // pnpm typecheck passing is the primary assertion (a broken/empty generation fails
    // typechecking); this runtime construction additionally catches a silently-empty generation
    // even if nothing else in the app referenced this exact type yet.
    const health: components["schemas"]["HealthResponseDTO"] = { status: "ok" };
    expect(health.status).toBe("ok");
  });
});
