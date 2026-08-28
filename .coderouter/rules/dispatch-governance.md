---
description: Dispatch Systems governing rules and human-stop boundary
alwaysApply: true
---

Before planning or editing, read `AGENTS.md` and every authoritative source it identifies as
relevant to the task. The source documents win over this routing rule.

Do not edit files until the feature has passed the approval gate in
`docs/DEVELOPMENT_WORKFLOW.md`. Stop and ask a human before architecture, product-scope, spec,
public-API/domain-contract, dependency, safety/autonomy, build-stage, HC1-HC13, solver-objective,
feasibility, or scheduler-strategy changes. Do not reinterpret a protected change as mechanical.

Do not begin Phase 3D solver work as part of CodeRouter setup. Do not autonomously perform any
transportation operation. Never put scheduling or hard-constraint decisions in an LLM path.

Do not create a separate UI, API, connector, or agent decision path. Later callers use shared typed
application services around the deterministic core. Simulation must be side-effect-free;
consequential execution requires explicit human approval for the exact proposal plus a structured
audit trail. Vendor connectors remain boundary adapters. External API/MCP access is post-MVP and
requires authentication and scoped authorization first.

Use only explicitly approved paths. Prefer small, inspectable changes. Run the four backend checks
listed in `AGENTS.md` before claiming success. A passing check does not waive a human stop.
