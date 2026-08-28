# Dispatch Systems CodeRouter memory

`AGENTS.md` is the compact context index. The cited source documents remain authoritative and
must be read when relevant. Never copy their contents here or create a competing policy layer.

- Active stage: Phase 3D. Slice 1 (SO1) and Slice 2 (SO2) are implemented; no further objective or
  later-stage work is authorized without a new approved spec.
- Existing scheduling foundation: typed models, IV1-IV9 validation, travel abstraction,
  HC1-HC13, `evaluate_pairing_sequence`, and the deterministic CP-SAT optimizer.
- Agent-ready architecture: later UI/API/connectors/future MCP tools call shared typed application
  services; simulation is side-effect-free; consequential actions require proposal-bound human
  approval and audit; connectors stay outside the deterministic core; external-agent access is
  post-MVP.
- Low-risk docs, tests, and mechanical work may use Qwen through OpenRouter.
- Planning, review, high-risk implementation, and protected decisions use Claude.
- OpenAI is reserved for supervisory or approval reasoning when explicitly forced and supported.
- Stop for every condition listed in `AGENTS.md` and `docs/DEVELOPMENT_WORKFLOW.md`.
