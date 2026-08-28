"""Inbound/outbound adapters that translate external schemas into canonical typed models.

Connectors stay outside the deterministic core (docs/ARCHITECTURE.md's "Existing-system
connectors" principle) — vendor-specific fields, row/column concepts, and parsing errors never
enter the optimizer, constraints, validator, explanations, or application services.
"""
