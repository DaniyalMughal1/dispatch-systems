import { afterEach, describe, expect, it, vi } from "vitest";

import { apiRequest } from "@/lib/api/client";
import { ApiError, NetworkUnavailableError } from "@/lib/api/errors";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiRequest", () => {
  it("returns the parsed body on a 2xx response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: "ok" }), { status: 200 })),
    );
    await expect(apiRequest("/healthz")).resolves.toEqual({ status: "ok" });
  });

  it("throws a well-formed ApiError for a non-2xx envelope response", async () => {
    const envelope = {
      error: { code: "SCHEDULE_COMMAND_INVALID", message: "bad", correlation_id: "abc-123", details: null },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify(envelope), { status: 422 }))),
    );

    const rejection = apiRequest("/v1/schedules/generate");
    await expect(rejection).rejects.toBeInstanceOf(ApiError);
    await expect(rejection).rejects.toMatchObject({ code: "SCHEDULE_COMMAND_INVALID", correlationId: "abc-123" });
  });

  it("throws NetworkUnavailableError for a network failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("network down")),
    );
    await expect(apiRequest("/healthz")).rejects.toBeInstanceOf(NetworkUnavailableError);
  });
});
