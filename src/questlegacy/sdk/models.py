"""Models for release-train SDK versions and documented API entries."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from ..errors import EvidenceViolation
from ..research.confidence import Confidence, parse_enum
from ..research.validation import (
    ID_PATTERN,
    check_fields,
    optional_text,
    require_id,
    require_iso_date,
    require_text,
    required,
)

SDK_CONFIDENCES = frozenset(
    {Confidence.DOCUMENTED, Confidence.OBSERVED, Confidence.REPORTED}
)

_TRAIN_NUMERIC = re.compile(r"^[vV]?(\d+(?:\.\d+)*)$")


class ApiKind(StrEnum):
    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"
    FIELD = "field"
    PROPERTY = "property"
    ENUM_VALUE = "enum_value"
    TYPE = "type"
    MESSAGE_TYPE = "message_type"
    ENDPOINT = "endpoint"
    PARAMETER = "parameter"


class ApiStatus(StrEnum):
    DOCUMENTED = "documented"
    ADDED = "added"
    DEPRECATED = "deprecated"
    REMOVED = "removed"
    CHANGED = "changed"
    KNOWN_ISSUE = "known_issue"


def normalize_release_train(value: str) -> str:
    """Map CLI tokens such as "31" or "V31" to the registry's "v31" form."""
    token = value.strip()
    match = _TRAIN_NUMERIC.match(token)
    if match:
        return f"v{match.group(1)}"
    return token


def _validate_sdk_confidence(value: object, field: str) -> Confidence:
    if not isinstance(value, Confidence):
        raise EvidenceViolation(f"{field} must be a Confidence member: {value!r}")
    if value not in SDK_CONFIDENCES:
        allowed = ", ".join(member.value for member in sorted(SDK_CONFIDENCES))
        raise EvidenceViolation(
            f"{field} must be one of [{allowed}]: {value.value!r}; "
            "hypothesis and unverified rows are not accepted in the SDK registry"
        )
    return value


def _validate_id(value: object, field: str) -> str:
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise EvidenceViolation(f"{field} must match {ID_PATTERN.pattern}: {value!r}")
    return value


@dataclass(frozen=True, slots=True)
class SdkVersion:
    id: str
    release_train: str
    component: str
    version_label: str
    source_id: str
    confidence: Confidence
    internal_version: str | None = None
    release_date: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        context = f"sdk_version {self.id!r}"
        _validate_id(self.id, f"{context}.id")
        require_text(self.release_train, f"{context}.release_train")
        require_text(self.component, f"{context}.component")
        require_text(self.version_label, f"{context}.version_label")
        require_id(self.source_id, f"{context}.source_id")
        _validate_sdk_confidence(self.confidence, f"{context}.confidence")
        optional_text(self.internal_version, f"{context}.internal_version")
        optional_text(self.notes, f"{context}.notes")
        if self.release_date is not None:
            require_iso_date(self.release_date, f"{context}.release_date")

    @classmethod
    def from_dict(cls, data: object) -> SdkVersion:
        label = "sdk_version"
        if isinstance(data, Mapping) and isinstance(data.get("id"), str):
            label = f"sdk_version {data['id']}"
        fields = check_fields(
            data,
            frozenset(
                {
                    "id",
                    "release_train",
                    "component",
                    "version_label",
                    "internal_version",
                    "release_date",
                    "source_id",
                    "confidence",
                    "notes",
                }
            ),
            label,
        )
        return cls(
            id=require_id(required(fields, "id", label), f"{label}.id"),
            release_train=normalize_release_train(
                require_text(
                    required(fields, "release_train", label),
                    f"{label}.release_train",
                )
            ),
            component=require_text(
                required(fields, "component", label), f"{label}.component"
            ),
            version_label=require_text(
                required(fields, "version_label", label), f"{label}.version_label"
            ),
            source_id=require_id(
                required(fields, "source_id", label), f"{label}.source_id"
            ),
            confidence=parse_enum(
                Confidence,
                required(fields, "confidence", label),
                f"{label}.confidence",
            ),
            internal_version=optional_text(
                fields.get("internal_version"), f"{label}.internal_version"
            ),
            release_date=optional_text(
                fields.get("release_date"), f"{label}.release_date"
            ),
            notes=optional_text(fields.get("notes"), f"{label}.notes"),
        )


@dataclass(frozen=True, slots=True)
class ApiEntry:
    id: str
    symbol: str
    kind: ApiKind
    area: str
    status: ApiStatus
    source_id: str
    confidence: Confidence
    sdk_version_id: str | None = None
    description: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        context = f"api_entry {self.id!r}"
        _validate_id(self.id, f"{context}.id")
        require_text(self.symbol, f"{context}.symbol")
        if not isinstance(self.kind, ApiKind):
            raise EvidenceViolation(
                f"{context}.kind must be an ApiKind member: {self.kind!r}"
            )
        require_text(self.area, f"{context}.area")
        if not isinstance(self.status, ApiStatus):
            raise EvidenceViolation(
                f"{context}.status must be an ApiStatus member: {self.status!r}"
            )
        require_id(self.source_id, f"{context}.source_id")
        _validate_sdk_confidence(self.confidence, f"{context}.confidence")
        if self.sdk_version_id is not None:
            _validate_id(self.sdk_version_id, f"{context}.sdk_version_id")
        optional_text(self.description, f"{context}.description")
        optional_text(self.notes, f"{context}.notes")

    @classmethod
    def from_dict(cls, data: object) -> ApiEntry:
        label = "api_entry"
        if isinstance(data, Mapping) and isinstance(data.get("id"), str):
            label = f"api_entry {data['id']}"
        fields = check_fields(
            data,
            frozenset(
                {
                    "id",
                    "symbol",
                    "kind",
                    "area",
                    "status",
                    "source_id",
                    "confidence",
                    "sdk_version_id",
                    "description",
                    "notes",
                }
            ),
            label,
        )
        sdk_version_id = optional_text(
            fields.get("sdk_version_id"), f"{label}.sdk_version_id"
        )
        return cls(
            id=require_id(required(fields, "id", label), f"{label}.id"),
            symbol=require_text(required(fields, "symbol", label), f"{label}.symbol"),
            kind=parse_enum(ApiKind, required(fields, "kind", label), f"{label}.kind"),
            area=require_text(required(fields, "area", label), f"{label}.area"),
            status=parse_enum(
                ApiStatus, required(fields, "status", label), f"{label}.status"
            ),
            source_id=require_id(
                required(fields, "source_id", label), f"{label}.source_id"
            ),
            confidence=parse_enum(
                Confidence,
                required(fields, "confidence", label),
                f"{label}.confidence",
            ),
            sdk_version_id=(
                require_id(sdk_version_id, f"{label}.sdk_version_id")
                if sdk_version_id is not None
                else None
            ),
            description=optional_text(
                fields.get("description"), f"{label}.description"
            ),
            notes=optional_text(fields.get("notes"), f"{label}.notes"),
        )
