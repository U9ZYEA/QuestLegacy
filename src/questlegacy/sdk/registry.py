"""Load and query the evidence-backed SDK release-train registry."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..errors import MalformedInputError, UnsupportedError
from ..research.validation import check_fields, require_text, required
from .models import ApiEntry, SdkVersion, normalize_release_train

REGISTRY_FILENAME = "registry.json"
_REGISTRY_FIELDS = frozenset({"registry_version", "sdk_versions", "api_entries"})


def _natural_key(value: str) -> tuple[tuple[int, int | str], ...]:
    parts: list[tuple[int, int | str]] = []
    for piece in re.split(r"(\d+)", value):
        if not piece:
            continue
        parts.append((0, int(piece)) if piece.isdigit() else (1, piece.lower()))
    return tuple(parts)


@dataclass(frozen=True, slots=True)
class SdkRegistry:
    registry_version: str
    sdk_versions: tuple[SdkVersion, ...]
    api_entries: tuple[ApiEntry, ...]

    def trains(self) -> tuple[str, ...]:
        return tuple(
            sorted({row.release_train for row in self.sdk_versions}, key=_natural_key)
        )

    def versions_for_train(self, train: str) -> tuple[SdkVersion, ...]:
        normalized = normalize_release_train(train)
        return tuple(
            sorted(
                (row for row in self.sdk_versions if row.release_train == normalized),
                key=lambda row: row.component,
            )
        )

    def get_version(self, sdk_version_id: str) -> SdkVersion | None:
        for row in self.sdk_versions:
            if row.id == sdk_version_id:
                return row
        return None

    def unscoped_api_entries(self) -> tuple[ApiEntry, ...]:
        return tuple(
            sorted(
                (row for row in self.api_entries if row.sdk_version_id is None),
                key=_api_key_sort,
            )
        )

    def api_entries_for_train(self, train: str) -> tuple[ApiEntry, ...]:
        normalized = normalize_release_train(train)
        version_ids = {
            row.id for row in self.sdk_versions if row.release_train == normalized
        }
        return tuple(
            sorted(
                (row for row in self.api_entries if row.sdk_version_id in version_ids),
                key=_api_key_sort,
            )
        )


def _api_key_sort(entry: ApiEntry) -> tuple[str, str, str, str]:
    return (entry.symbol.lower(), entry.kind.value, entry.area, entry.id)


def require_train(registry: SdkRegistry, token: str) -> str:
    """Normalize a release-train token and fail as unsupported when absent."""
    normalized = normalize_release_train(token)
    known = registry.trains()
    if normalized not in known:
        known_text = ", ".join(known) if known else "(none)"
        raise UnsupportedError(
            f"unknown release train {token!r} (normalized {normalized!r}); "
            f"known release trains: {known_text}"
        )
    return normalized


def parse_registry(data: object, context: str = "sdk registry") -> SdkRegistry:
    """Validate and build an SdkRegistry from parsed JSON."""
    fields = check_fields(data, _REGISTRY_FIELDS, context)
    registry_version = require_text(
        required(fields, "registry_version", context), f"{context}.registry_version"
    )
    raw_versions = required(fields, "sdk_versions", context)
    raw_entries = required(fields, "api_entries", context)
    if not isinstance(raw_versions, list) or not isinstance(raw_entries, list):
        raise MalformedInputError(
            f"{context}: 'sdk_versions' and 'api_entries' must be lists"
        )

    versions: list[SdkVersion] = []
    version_ids: set[str] = set()
    version_slots: set[tuple[str, str]] = set()
    for raw in raw_versions:
        try:
            version = SdkVersion.from_dict(raw)
        except Exception as exc:
            raise MalformedInputError(f"{context}: sdk_versions: {exc}") from exc
        if version.id in version_ids:
            raise MalformedInputError(
                f"{context}: duplicate sdk_version id {version.id!r}"
            )
        slot = (version.release_train, version.component)
        if slot in version_slots:
            raise MalformedInputError(
                f"{context}: duplicate sdk_version for train/component "
                f"{slot[0]}/{slot[1]}"
            )
        version_ids.add(version.id)
        version_slots.add(slot)
        versions.append(version)

    entries: list[ApiEntry] = []
    entry_ids: set[str] = set()
    for raw in raw_entries:
        try:
            entry = ApiEntry.from_dict(raw)
        except Exception as exc:
            raise MalformedInputError(f"{context}: api_entries: {exc}") from exc
        if entry.id in entry_ids:
            raise MalformedInputError(f"{context}: duplicate api_entry id {entry.id!r}")
        if entry.sdk_version_id is not None and entry.sdk_version_id not in version_ids:
            raise MalformedInputError(
                f"{context}: api_entry {entry.id}: unknown sdk_version_id "
                f"{entry.sdk_version_id!r}"
            )
        entry_ids.add(entry.id)
        entries.append(entry)

    return SdkRegistry(
        registry_version=registry_version,
        sdk_versions=tuple(versions),
        api_entries=tuple(entries),
    )


def load_sdk_registry(data_dir: str | Path) -> SdkRegistry:
    """Load `<data_dir>/sdk/registry.json`; absent file means an empty registry."""
    path = Path(data_dir) / "sdk" / REGISTRY_FILENAME
    if not path.is_file():
        return SdkRegistry(
            registry_version="unversioned", sdk_versions=(), api_entries=()
        )
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MalformedInputError(f"{path}: cannot read file: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MalformedInputError(f"{path}: invalid JSON: {exc}") from exc
    return parse_registry(data, context=str(path))
