"""Changelog entries: when the research record changed and why."""

from __future__ import annotations

from dataclasses import dataclass

from .validation import require_iso_date, require_text


@dataclass(frozen=True, slots=True)
class ChangelogEntry:
    id: int
    changed_at: str
    summary: str
    source_id: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.id, bool) or not isinstance(self.id, int) or self.id < 1:
            raise TypeError(f"changelog id must be a positive integer: {self.id!r}")
        if not isinstance(self.changed_at, str):
            raise TypeError(
                f"changelog changed_at must be an ISO timestamp: {self.changed_at!r}"
            )
        require_iso_date(self.changed_at[:10], "changelog changed_at")
        require_text(self.summary, "changelog summary")
