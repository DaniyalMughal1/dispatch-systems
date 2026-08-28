"""Deterministic content-identity fingerprints (docs/specs/application-services.md section
10). SHA-256 over an explicit canonical serialization -- never Python's hash()/repr()/pickle,
none of which are guaranteed stable across processes or Python versions.

These are content-identity digests, NOT a security mechanism: not a signature, not tamper
evidence, not authentication, not authorization. No cryptographic signing or persistence is
added here.

Canonicalization itself lives in dispatch_api.services.canonical (docs/specs/scheduling-api.md
section 13) -- shared verbatim with dispatch_api.api.persistence so there is exactly one
canonical serialization definition, not two.
"""

from dispatch_api.models import SchedulingRequest, SchedulingResult

from .canonical import canonicalize, sha256_hex

FINGERPRINT_SCHEMA_VERSION = "v1"
"""Explicit internal version for the canonicalization format itself -- included in every
fingerprint's preimage so a future canonicalization change can never silently produce a
fingerprint that claims the same semantics as an old one. Distinct from any public
command/result contract-version concern (declined -- docs/specs/application-services.md
decision D7)."""

OBJECTIVE_SET_IDENTIFIER = "dispatch-scheduling-so1-so2-v1"
"""Truthfully identifies the current, only accepted objective set (SO1 maximum scheduled
trips, SO2 minimum appointment lateness -- no SO3). Changing the accepted objective semantics
later requires a new identifier, never silently reusing this one."""


def compute_input_fingerprint(
    request: SchedulingRequest,
    *,
    fingerprint_schema_version: str = FINGERPRINT_SCHEMA_VERSION,
) -> str:
    """Fingerprints the exact canonical SchedulingRequest content only -- independent of
    correlation_id and generated_at (neither is ever passed in here), stable across processes
    and dict/set iteration order.

    Limitation, stated honestly: this does NOT represent a complete external "data version".
    It does not include a persisted routing snapshot, provider cache contents, vendor
    response provenance, or external database versioning -- none of that infrastructure
    exists yet. It fingerprints exactly what its name says: the SchedulingRequest content
    supplied to this service, nothing more.
    """
    payload = {
        "fingerprint_schema_version": fingerprint_schema_version,
        "request": canonicalize(request),
    }
    return sha256_hex(payload)


def compute_proposal_fingerprint(
    input_fingerprint: str,
    result: SchedulingResult,
    *,
    objective_set: str = OBJECTIVE_SET_IDENTIFIER,
    fingerprint_schema_version: str = FINGERPRINT_SCHEMA_VERSION,
) -> str:
    """Fingerprints the exact proposed scheduling outcome: schema version + input_fingerprint
    + objective-set identifier + canonical SchedulingResult content. Deliberately excludes
    correlation_id, generated_at, and any transient logging metadata -- the same request
    producing the same schedule under the same objective semantics always yields the same
    proposal fingerprint; any changed assignment, timing, or exception changes it.

    Not a signature, not tamper evidence, not authentication, not authorization -- a content-
    identity digest only.
    """
    payload = {
        "fingerprint_schema_version": fingerprint_schema_version,
        "input_fingerprint": input_fingerprint,
        "objective_set": objective_set,
        "result": canonicalize(result),
    }
    return sha256_hex(payload)
