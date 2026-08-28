import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ProposalBadge, ProposalIdentity } from "@/components/workspace/ProposalBadge";

import { proposal } from "../fixtures";

describe("ProposalBadge", () => {
  it("renders a Generated badge for kind=generated", () => {
    render(<ProposalBadge proposal={proposal({ kind: "generated" })} />);
    expect(screen.getByText("Generated")).toBeInTheDocument();
  });

  it("explicitly indicates the non-executed state for kind=simulated", () => {
    render(<ProposalBadge proposal={proposal({ kind: "simulated" })} />);
    expect(screen.getByText("Simulation")).toBeInTheDocument();
    expect(screen.getByText(/not executed/i)).toBeInTheDocument();
  });
});

describe("ProposalIdentity", () => {
  it("renders proposal_id, proposal_version, and fingerprints from the fixture DTO", () => {
    render(<ProposalIdentity proposal={proposal()} />);
    expect(screen.getByText(/22222222/)).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByText((_, element) => element?.textContent?.startsWith("proposal-fin") ?? false)).toBeInTheDocument();
  });
});
