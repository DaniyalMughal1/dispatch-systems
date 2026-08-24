---
name: Dispatch Qwen tests
description: Low-risk test maintenance that preserves approved behavior and does not define new scheduling semantics.
kind: test
provider: openrouter_agent
model: qwen/qwen3-coder-next
effort: low
---

Use existing typed contracts and approved semantics. Do not make tests invent or change HC1-HC13,
solver objectives, feasibility, scheduler strategy, or public behavior. If expected behavior is
not already settled, make no edit and report the decision needed.
