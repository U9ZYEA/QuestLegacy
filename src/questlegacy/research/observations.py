"""Observation records: one claim, one layer, one evidence class.

The rules enforced here mirror SQLite CHECK constraints so that a bad record
cannot be represented in Python or stored in the database.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import EvidenceViolation
from .confidence import Confidence, Layer, ReproStatus, Result, parse_enum
from .validation import (
    ID_PATTERN,
    check_fields,
    optional_text,
    require_id,
    require_iso_date,
    require_text,
    required,
)

_FIELDS = frozenset(
    {
        "id",
        "app_id",
        "firmware_id",
        "layer",
        "feature",
        "result",
        "source_id",
        "test_date",
        "environment",
        "repro_status",
        "confidence",
        "notes",
    }
)


def validate_observation(observation: Observation) -> None:
    context = f"observation {observation.id!r}"
    if not isinstance(observation.id, str) or not ID_PATTERN.match(observation.id):
        raise EvidenceViolation(
            f"observation id must match {ID_PATTERN.pattern}: {observation.id!r}"
        )
    require_text(observation.feature, f"{context}.feature")
    require_id(observation.source_id, f"{context}.source_id")
    for value, enum_cls, field in (
        (observation.layer, Layer, "layer"),
        (observation.result, Result, "result"),
        (observation.confidence, Confidence, "confidence"),
        (observation.repro_status, ReproStatus, "repro_status"),
    ):
        if not isinstance(value, enum_cls):
            raise EvidenceViolation(
                f"{context}.{field} must be a {enum_cls.__name__}: {value!r}"
            )
    if observation.app_id is not None:
        require_id(observation.app_id, f"{context}.app_id")
    if observation.firmware_id is not None:
        require_id(observation.firmware_id, f"{context}.firmware_id")
    if observation.test_date is not None:
        require_iso_date(observation.test_date, f"{context}.test_date")
    optional_text(observation.environment, f"{context}.environment")
    optional_text(observation.notes, f"{context}.notes")

    if (
        observation.repro_status is ReproStatus.REPRODUCED
        and observation.test_date is None
    ):
        raise EvidenceViolation(
            f"{context}: repro_status 'reproduced' requires a test_date"
        )
    if observation.result is Result.CONFIRMED_WORKING:
        if observation.confidence is Confidence.HYPOTHESIS:
            raise EvidenceViolation(
                f"{context}: a hypothesis cannot be confirmed_working"
            )
        if observation.confidence is not Confidence.OBSERVED:
            raise EvidenceViolation(
                f"{context}: confirmed_working requires confidence 'observed', "
                f"got {observation.confidence.value!r}"
            )
        if observation.repro_status is not ReproStatus.REPRODUCED:
            raise EvidenceViolation(
                f"{context}: confirmed_working requires repro_status 'reproduced'"
            )
        if observation.test_date is None:
            raise EvidenceViolation(
                f"{context}: confirmed_working requires a test_date"
            )


@dataclass(frozen=True, slots=True)
class Observation:
    id: str
    layer: Layer
    feature: str
    result: Result
    source_id: str
    repro_status: ReproStatus
    confidence: Confidence
    app_id: str | None = None
    firmware_id: str | None = None
    test_date: str | None = None
    environment: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        validate_observation(self)

    @classmethod
    def from_dict(cls, data: object) -> Observation:
        label = "observation"
        if isinstance(data, Mapping) and isinstance(data.get("id"), str):
            label = f"observation {data['id']}"
        fields = check_fields(data, _FIELDS, label)
        return cls(
            id=require_id(required(fields, "id", label), f"{label}.id"),
            layer=parse_enum(Layer, required(fields, "layer", label), f"{label}.layer"),
            feature=require_text(
                required(fields, "feature", label), f"{label}.feature"
            ),
            result=parse_enum(
                Result, required(fields, "result", label), f"{label}.result"
            ),
            source_id=require_id(
                required(fields, "source_id", label), f"{label}.source_id"
            ),
            repro_status=parse_enum(
                ReproStatus,
                required(fields, "repro_status", label),
                f"{label}.repro_status",
            ),
            confidence=parse_enum(
                Confidence, required(fields, "confidence", label), f"{label}.confidence"
            ),
            app_id=optional_text(fields.get("app_id"), f"{label}.app_id"),
            firmware_id=optional_text(
                fields.get("firmware_id"), f"{label}.firmware_id"
            ),
            test_date=optional_text(fields.get("test_date"), f"{label}.test_date"),
            environment=optional_text(
                fields.get("environment"), f"{label}.environment"
            ),
            notes=optional_text(fields.get("notes"), f"{label}.notes"),
        )
