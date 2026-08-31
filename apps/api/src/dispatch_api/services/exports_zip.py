"""Deterministic ZIP bundle assembly (docs/specs/exports.md section 10a).

zipfile embeds per-entry timestamps/permissions by default, sourced from wall-clock time unless
explicitly overridden -- that would break byte-identical idempotent replay (docs/specs/exports.md
section 11). This module never lets that happen: every entry's ZipInfo is constructed explicitly,
using the one `generated_at` value threaded through the whole export build, never
datetime.now(UTC).
"""

import zipfile
from datetime import datetime
from io import BytesIO

_MEMBER_ORDER = ("schedule.csv", "exceptions.csv", "manifest.json")
_READABLE_FILE_EXTERNAL_ATTR = 0o644 << 16


def build_export_zip(
    *,
    generated_at: datetime,
    schedule_csv_bytes: bytes,
    exceptions_csv_bytes: bytes,
    manifest_json_bytes: bytes,
) -> bytes:
    """Always schedule.csv, exceptions.csv, manifest.json, in that fixed member order. Every
    entry gets an explicit ZipInfo with a date_time derived from generated_at (never the
    wall-clock/filesystem-metadata default), a fixed external_attr, and ZIP_STORED (no
    compression -- removes any cross-platform/cross-zlib-version compressed-byte risk for these
    small files; simplicity over marginal size savings). Same generated_at + same three input
    byte strings always produces byte-identical ZIP output."""
    date_time = (
        generated_at.year,
        generated_at.month,
        generated_at.day,
        generated_at.hour,
        generated_at.minute,
        generated_at.second,
    )
    contents = dict(
        zip(
            _MEMBER_ORDER,
            (schedule_csv_bytes, exceptions_csv_bytes, manifest_json_bytes),
            strict=True,
        )
    )

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, mode="w") as archive:
        for filename in _MEMBER_ORDER:
            info = zipfile.ZipInfo(filename=filename, date_time=date_time)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = _READABLE_FILE_EXTERNAL_ATTR
            archive.writestr(info, contents[filename])
    return buffer.getvalue()
