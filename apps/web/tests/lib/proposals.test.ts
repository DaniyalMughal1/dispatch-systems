import { afterEach, describe, expect, it, vi } from "vitest";

import { getProposal, listProposals } from "@/lib/api/proposals";

afterEach(() => {
  vi.unstubAllGlobals();
});

function stubFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("proposal retrieval client (docs/specs/proposal-history.md section 12)", () => {
  it("listProposals issues a bounded GET with the default limit and no filter", async () => {
    const fetchMock = stubFetch({ proposals: [], limit: 50, truncated: false });
    await listProposals();
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/schedules?limit=50", undefined);
  });

  it("listProposals forwards operating_day and limit", async () => {
    const fetchMock = stubFetch({ proposals: [], limit: 10, truncated: false });
    await listProposals({ operatingDay: "2026-09-01", limit: 10 });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/schedules?limit=10&operating_day=2026-09-01",
      undefined,
    );
  });

  it("getProposal issues a plain GET by id -- never a POST, never a generate/simulate path", async () => {
    const fetchMock = stubFetch({ proposal_id: "x" });
    await getProposal("22222222-2222-2222-2222-222222222222");
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/schedules/22222222-2222-2222-2222-222222222222");
    expect(init).toBeUndefined();
    expect(url).not.toMatch(/generate|simulate|compare/);
  });

  it("getProposal encodes the id so a malformed link cannot alter the path", async () => {
    const fetchMock = stubFetch({});
    await getProposal("../generate");
    expect(fetchMock.mock.calls[0]![0]).toBe("/api/v1/schedules/..%2Fgenerate");
  });
});
