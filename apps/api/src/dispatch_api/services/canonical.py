"""Internal canonical serialization utility (docs/specs/scheduling-api.md section 13).

Extracted verbatim from fingerprint.py's own canonicalization logic so there is exactly one
canonical serialization definition, shared by fingerprint.py and dispatch_api.api.persistence.
Not exported from dispatch_api.services.__init__ -- no external caller needs it yet; internal
callers import this module directly.
"""

import hashlib
import json
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from enum import Enum


def canonicalize(value: object) -> object:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [canonicalize(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((canonicalize(v) for v in value), key=str)
    if isinstance(value, dict):
        return {
            str(canonicalize(k)): canonicalize(v)
            for k, v in sorted(value.items(), key=lambda kv: str(canonicalize(kv[0])))
        }
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: canonicalize(getattr(value, f.name)) for f in fields(value)}
    return value


def canonical_json(value: object) -> str:
    return json.dumps(canonicalize(value), sort_keys=True, separators=(",", ":"))


def sha256_hex(payload: object) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
