"""Controlled vocabularies for evidence.

The string values are mirrored verbatim in SQLite CHECK constraints
(database/migrations.py). tests/unit/test_vocabulary.py asserts the two layers
agree, so a value added here without a migration fails the suite.
"""

from __future__ import annotations

from enum import StrEnum

from ..errors import EvidenceViolation


class Confidence(StrEnum):
    DOCUMENTED = "documented"
    OBSERVED = "observed"
    REPORTED = "reported"
    HYPOTHESIS = "hypothesis"
    UNVERIFIED = "unverified"


class Result(StrEnum):
    CONFIRMED_WORKING = "confirmed_working"
    COMMUNITY_REPORTED = "community_reported"
    PARTIALLY_WORKING = "partially_working"
    BROKEN = "broken"
    UNKNOWN = "unknown"
    NOT_TESTED = "not_tested"


class ReproStatus(StrEnum):
    REPRODUCED = "reproduced"
    NOT_REPRODUCED = "not_reproduced"
    NOT_ATTEMPTED = "not_attempted"
    DOC_ONLY = "doc_only"
    NONE = "none"


class Layer(StrEnum):
    """Which system layer an observation exercised.

    Layers are never merged: a private-server game working (APP_BACKEND) says
    nothing about platform entitlement (ENTITLEMENT).
    """

    SYSTEM = "system"
    DEVICE_SESSION = "device_session"
    PLATFORM_INIT = "platform_init"
    ENTITLEMENT = "entitlement"
    APP_BACKEND = "app_backend"
    STORE_UI = "store_ui"


class Reliability(StrEnum):
    HIGH = "high"
    MEDIUM_HIGH = "medium_high"
    MEDIUM = "medium"
    LOW_MEDIUM = "low_medium"
    LOW = "low"


def parse_enum[E: StrEnum](enum_cls: type[E], value: object, field: str) -> E:
    """Convert a raw value to an enum member or raise EvidenceViolation."""
    try:
        return enum_cls(value)
    except ValueError as exc:
        allowed = ", ".join(member.value for member in enum_cls)
        raise EvidenceViolation(
            f"{field} must be one of [{allowed}]: {value!r}"
        ) from exc
