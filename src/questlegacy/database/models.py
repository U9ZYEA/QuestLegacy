"""Row models for the records that are not research primitives."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import EvidenceViolation
from ..research.confidence import Confidence, Result, parse_enum
from ..research.validation import (
    ID_PATTERN,
    check_fields,
    optional_text,
    require_id,
    require_iso_date,
    require_text,
    required,
)


def _validate_confidence(value: object, field: str) -> None:
    if not isinstance(value, Confidence):
        raise EvidenceViolation(f"{field} must be a Confidence member: {value!r}")


@dataclass(frozen=True, slots=True)
class Firmware:
    id: str
    version: str
    source_id: str
    confidence: Confidence
    codename: str | None = None
    runtime_version: str | None = None
    android_version: str | None = None
    build_fingerprint: str | None = None
    build_date: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        context = f"firmware {self.id!r}"
        if not isinstance(self.id, str) or not ID_PATTERN.match(self.id):
            raise EvidenceViolation(
                f"firmware id must match {ID_PATTERN.pattern}: {self.id!r}"
            )
        require_text(self.version, f"{context}.version")
        require_id(self.source_id, f"{context}.source_id")
        _validate_confidence(self.confidence, f"{context}.confidence")
        for value, field in (
            (self.codename, "codename"),
            (self.runtime_version, "runtime_version"),
            (self.android_version, "android_version"),
            (self.build_fingerprint, "build_fingerprint"),
            (self.build_date, "build_date"),
            (self.notes, "notes"),
        ):
            optional_text(value, f"{context}.{field}")
        if self.build_date is not None:
            require_iso_date(self.build_date, f"{context}.build_date")

    @classmethod
    def from_dict(cls, data: object) -> Firmware:
        label = "firmware"
        if isinstance(data, Mapping) and isinstance(data.get("id"), str):
            label = f"firmware {data['id']}"
        fields = check_fields(
            data,
            frozenset(
                {
                    "id",
                    "codename",
                    "version",
                    "runtime_version",
                    "android_version",
                    "build_fingerprint",
                    "build_date",
                    "source_id",
                    "confidence",
                    "notes",
                }
            ),
            label,
        )
        return cls(
            id=require_id(required(fields, "id", label), f"{label}.id"),
            codename=optional_text(fields.get("codename"), f"{label}.codename"),
            version=require_text(
                required(fields, "version", label), f"{label}.version"
            ),
            runtime_version=optional_text(
                fields.get("runtime_version"), f"{label}.runtime_version"
            ),
            android_version=optional_text(
                fields.get("android_version"), f"{label}.android_version"
            ),
            build_fingerprint=optional_text(
                fields.get("build_fingerprint"), f"{label}.build_fingerprint"
            ),
            build_date=optional_text(fields.get("build_date"), f"{label}.build_date"),
            source_id=require_id(
                required(fields, "source_id", label), f"{label}.source_id"
            ),
            confidence=parse_enum(
                Confidence, required(fields, "confidence", label), f"{label}.confidence"
            ),
            notes=optional_text(fields.get("notes"), f"{label}.notes"),
        )


@dataclass(frozen=True, slots=True)
class Application:
    id: str
    package_name: str
    source_id: str
    confidence: Confidence
    name: str | None = None
    version_name: str | None = None
    version_code: int | None = None
    release_date: str | None = None
    engine: str | None = None
    engine_version: str | None = None
    sdk_family: str | None = None
    sdk_version: str | None = None
    min_sdk: int | None = None
    target_sdk: int | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        context = f"application {self.id!r}"
        if not isinstance(self.id, str) or not ID_PATTERN.match(self.id):
            raise EvidenceViolation(
                f"application id must match {ID_PATTERN.pattern}: {self.id!r}"
            )
        require_id(self.package_name, f"{context}.package_name")
        require_id(self.source_id, f"{context}.source_id")
        _validate_confidence(self.confidence, f"{context}.confidence")
        for value, field in (
            (self.version_code, "version_code"),
            (self.min_sdk, "min_sdk"),
            (self.target_sdk, "target_sdk"),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int)
            ):
                raise EvidenceViolation(f"{context}.{field} must be an integer or null")
        if self.release_date is not None:
            require_iso_date(self.release_date, f"{context}.release_date")

    @classmethod
    def from_dict(cls, data: object) -> Application:
        label = "application"
        if isinstance(data, Mapping) and isinstance(data.get("id"), str):
            label = f"application {data['id']}"
        fields = check_fields(
            data,
            frozenset(
                {
                    "id",
                    "package_name",
                    "name",
                    "version_name",
                    "version_code",
                    "release_date",
                    "engine",
                    "engine_version",
                    "sdk_family",
                    "sdk_version",
                    "min_sdk",
                    "target_sdk",
                    "source_id",
                    "confidence",
                    "notes",
                }
            ),
            label,
        )
        return cls(
            id=require_id(required(fields, "id", label), f"{label}.id"),
            package_name=require_id(
                required(fields, "package_name", label), f"{label}.package_name"
            ),
            name=optional_text(fields.get("name"), f"{label}.name"),
            version_name=optional_text(
                fields.get("version_name"), f"{label}.version_name"
            ),
            version_code=fields.get("version_code"),  # type: ignore[arg-type]
            release_date=optional_text(
                fields.get("release_date"), f"{label}.release_date"
            ),
            engine=optional_text(fields.get("engine"), f"{label}.engine"),
            engine_version=optional_text(
                fields.get("engine_version"), f"{label}.engine_version"
            ),
            sdk_family=optional_text(fields.get("sdk_family"), f"{label}.sdk_family"),
            sdk_version=optional_text(
                fields.get("sdk_version"), f"{label}.sdk_version"
            ),
            min_sdk=fields.get("min_sdk"),  # type: ignore[arg-type]
            target_sdk=fields.get("target_sdk"),  # type: ignore[arg-type]
            source_id=require_id(
                required(fields, "source_id", label), f"{label}.source_id"
            ),
            confidence=parse_enum(
                Confidence, required(fields, "confidence", label), f"{label}.confidence"
            ),
            notes=optional_text(fields.get("notes"), f"{label}.notes"),
        )


@dataclass(frozen=True, slots=True)
class ServiceRecord:
    id: str
    category: str
    verification_status: Result
    source_id: str
    confidence: Confidence
    api_version: str | None = None
    availability: str | None = None
    behavior: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        context = f"service {self.id!r}"
        if not isinstance(self.id, str) or not ID_PATTERN.match(self.id):
            raise EvidenceViolation(
                f"service id must match {ID_PATTERN.pattern}: {self.id!r}"
            )
        require_text(self.category, f"{context}.category")
        if not isinstance(self.verification_status, Result):
            raise EvidenceViolation(
                f"{context}.verification_status must be a Result member: "
                f"{self.verification_status!r}"
            )
        if self.verification_status is Result.CONFIRMED_WORKING:
            raise EvidenceViolation(
                f"{context}: services default to untested status; "
                "confirmed_working belongs to observations with test evidence"
            )
        require_id(self.source_id, f"{context}.source_id")
        _validate_confidence(self.confidence, f"{context}.confidence")
