"""Persistence layer for the api stage (docs/specs/scheduling-api.md section 7).

Kept independent of HTTP DTOs, domain models, and application-service types -- storage shape is
its own concern, never fused with another layer's.
"""
