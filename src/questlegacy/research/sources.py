"""Source register: where a claim came from and when it was read."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import EvidenceViolation
from .confidence import Reliability, parse_enum
from .validation import (
    ID_PATTERN,
    SHA256_PATTERN,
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
        "url",
        "title",
        "publisher",
        "accessed_at",
        "reliability",
        "archived_url",
        "sha256",
        "notes",
    }
)


@dataclass(frozen=True, slots=True)
class Source:
    id: str
    url: str
    title: str
    accessed_at: str
    publisher: str | None = None
    reliability: Reliability = Reliability.MEDIUM
    archived_url: str | None = None
    sha256: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        context = f"source {self.id!r}"
        if not isinstance(self.id, str) or not ID_PATTERN.match(self.id):
            raise EvidenceViolation(
                f"source id must match {ID_PATTERN.pattern}: {self.id!r}"
            )
        if not isinstance(self.url, str) or not self.url.startswith(
            ("http://", "https://")
        ):
            raise EvidenceViolation(
                f"{context}: url must start with http:// or https://"
            )
        require_text(self.title, f"{context}.title")
        require_iso_date(self.accessed_at, f"{context}.accessed_at")
        if not isinstance(self.reliability, Reliability):
            raise EvidenceViolation(
                f"{context}.reliability must be a Reliability member: {self.reliability!r}"
            )
        if self.archived_url is not None and not (
            isinstance(self.archived_url, str)
            and self.archived_url.startswith(("http://", "https://"))
        ):
            raise EvidenceViolation(
                f"{context}.archived_url must be an http(s) URL or null"
            )
        if self.sha256 is not None and (
            not isinstance(self.sha256, str) or not SHA256_PATTERN.match(self.sha256)
        ):
            raise EvidenceViolation(
                f"{context}.sha256 must be 64 lowercase hex characters or null"
            )
        optional_text(self.publisher, f"{context}.publisher")
        optional_text(self.notes, f"{context}.notes")

    @classmethod
    def from_dict(cls, data: object) -> Source:
        label = "source"
        if isinstance(data, Mapping) and isinstance(data.get("id"), str):
            label = f"source {data['id']}"
        fields = check_fields(data, _FIELDS, label)
        return cls(
            id=require_id(required(fields, "id", label), f"{label}.id"),
            url=require_text(required(fields, "url", label), f"{label}.url"),
            title=require_text(required(fields, "title", label), f"{label}.title"),
            accessed_at=require_iso_date(
                required(fields, "accessed_at", label), f"{label}.accessed_at"
            ),
            publisher=optional_text(fields.get("publisher"), f"{label}.publisher"),
            reliability=parse_enum(
                Reliability,
                fields.get("reliability", Reliability.MEDIUM.value),
                f"{label}.reliability",
            ),
            archived_url=optional_text(
                fields.get("archived_url"), f"{label}.archived_url"
            ),
            sha256=optional_text(fields.get("sha256"), f"{label}.sha256"),
            notes=optional_text(fields.get("notes"), f"{label}.notes"),
        )
