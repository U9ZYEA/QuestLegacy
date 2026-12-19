"""Field-level validators shared by research records and seed loaders."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date

from ..errors import EvidenceViolation, MalformedInputError

ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def require_id(value: object, field: str) -> str:
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise EvidenceViolation(f"{field} must match {ID_PATTERN.pattern}: {value!r}")
    return value


def require_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceViolation(f"{field} must be non-empty text")
    return value


def optional_text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise EvidenceViolation(f"{field} must be text or null: {value!r}")
    return value


def require_iso_date(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise EvidenceViolation(f"{field} must be an ISO date string: {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise EvidenceViolation(
            f"{field} must be an ISO date (YYYY-MM-DD): {value!r}"
        ) from exc
    return value


def check_fields(
    data: object, allowed: frozenset[str], context: str
) -> Mapping[str, object]:
    """Reject non-mappings, unknown fields, and return the mapping typed."""
    if not isinstance(data, Mapping):
        raise MalformedInputError(
            f"{context}: expected an object, got {type(data).__name__}"
        )
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise MalformedInputError(
            f"{context}: unknown field(s): {', '.join(map(str, unknown))}"
        )
    return data


def required(data: Mapping[str, object], key: str, context: str) -> object:
    if key not in data:
        raise MalformedInputError(f"{context}: missing required field {key!r}")
    return data[key]
