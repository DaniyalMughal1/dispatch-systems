/** The server-side /api proxy (docs/specs/access-control.md section 18): attaches the backend
 * credential from the server environment, forwards method/path/query/body/relevant headers,
 * passes the backend's status/body/headers back unchanged, and never lets the token reach the
 * browser. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "@/app/api/[...path]/route";

const TOKEN = "dsk_test-token-never-shown-to-browser";

function context(path: string[]) {
  return { params: Promise.resolve({ path }) };
}

function stubUpstream(status = 200, body: BodyInit | null = JSON.stringify({ ok: true }), headers: Record<string, string> = {}) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(body, { status, headers }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  vi.stubEnv("DISPATCH_API_BEARER_TOKEN", TOKEN);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("/api proxy", () => {
  it("forwards a GET with the bearer credential attached server-side", async () => {
    const fetchMock = stubUpstream(200, JSON.stringify({ proposals: [] }), { "content-type": "application/json", "correlation-id": "corr-1" });

    const response = await GET(
      new Request("http://ui.local/api/v1/schedules?limit=5", { headers: { "correlation-id": "corr-1" } }),
      context(["v1", "schedules"]),
    );

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe("http://localhost:8000/v1/schedules?limit=5");
    const headers = init.headers as Headers;
    expect(headers.get("authorization")).toBe(`Bearer ${TOKEN}`);
    expect(headers.get("correlation-id")).toBe("corr-1");
    expect(init.method).toBe("GET");
    expect(init.body).toBeUndefined();

    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ proposals: [] });
    expect(response.headers.get("correlation-id")).toBe("corr-1");
    expect(response.headers.get("authorization")).toBeNull();
    expect(JSON.stringify([...response.headers.entries()])).not.toContain(TOKEN);
  });

  it("forwards a POST body, content type, and idempotency key; passes the backend status back", async () => {
    const fetchMock = stubUpstream(201, JSON.stringify({ proposal_id: "x" }), { "content-type": "application/json" });

    const response = await POST(
      new Request("http://ui.local/api/v1/schedules/abc/approve", {
        method: "POST",
        headers: { "content-type": "application/json", "idempotency-key": "k-1", cookie: "session=browser-only" },
        body: JSON.stringify({ expected_proposal_fingerprint: "a", expected_input_fingerprint: "b", note: null }),
      }),
      context(["v1", "schedules", "abc", "approve"]),
    );

    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe("http://localhost:8000/v1/schedules/abc/approve");
    const headers = init.headers as Headers;
    expect(headers.get("idempotency-key")).toBe("k-1");
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("cookie")).toBeNull(); // browser-side headers are never forwarded
    expect(headers.get("authorization")).toBe(`Bearer ${TOKEN}`);
    expect(init.method).toBe("POST");
    expect(init.body).toBeDefined();
    expect(response.status).toBe(201);
    expect(await response.json()).toEqual({ proposal_id: "x" });
  });

  it("passes binary export responses and Content-Disposition through unchanged", async () => {
    const zip = new Uint8Array([0x50, 0x4b, 0x03, 0x04]);
    stubUpstream(200, zip, {
      "content-type": "application/zip",
      "content-disposition": 'attachment; filename="dispatch-schedule-abc.zip"',
    });

    const response = await POST(
      new Request("http://ui.local/api/v1/schedules/abc/exports", { method: "POST", body: "{}", headers: { "content-type": "application/json" } }),
      context(["v1", "schedules", "abc", "exports"]),
    );

    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toBe("application/zip");
    expect(response.headers.get("content-disposition")).toContain("dispatch-schedule-abc.zip");
    expect(new Uint8Array(await response.arrayBuffer())).toEqual(zip);
  });

  it("passes a backend 401 through with WWW-Authenticate, never retrying or inventing a session", async () => {
    const fetchMock = stubUpstream(401, JSON.stringify({ error: { code: "UNAUTHENTICATED", message: "authentication required", correlation_id: "c", details: null } }), {
      "content-type": "application/json",
      "www-authenticate": "Bearer",
    });
    const response = await GET(new Request("http://ui.local/api/v1/schedules"), context(["v1", "schedules"]));
    expect(response.status).toBe(401);
    expect(response.headers.get("www-authenticate")).toBe("Bearer");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("returns a typed 503 envelope when no credential is configured and never calls the backend", async () => {
    vi.stubEnv("DISPATCH_API_BEARER_TOKEN", "");
    const fetchMock = stubUpstream();
    const response = await GET(new Request("http://ui.local/api/v1/schedules"), context(["v1", "schedules"]));
    expect(response.status).toBe(503);
    expect((await response.json()).error.code).toBe("UI_API_CREDENTIAL_NOT_CONFIGURED");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("encodes path segments so a crafted path cannot escape the backend prefix", async () => {
    const fetchMock = stubUpstream();
    await GET(new Request("http://ui.local/api/v1/schedules/..%2Fadmin"), context(["v1", "schedules", "../admin"]));
    expect(String(fetchMock.mock.calls[0]![0])).toBe("http://localhost:8000/v1/schedules/..%2Fadmin");
  });
});
