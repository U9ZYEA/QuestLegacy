"""Load the Phase 0 research register into the evidence database."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..errors import MalformedInputError
from ..research.observations import Observation
from ..research.sources import Source
from ..research.validation import check_fields, require_text
from ..sdk.models import ApiEntry, SdkVersion
from ..sdk.registry import load_sdk_registry
from .models import Application, Firmware
from .repository import ConflictError, QuestLegacyRepository

_REGISTER_FIELDS = frozenset({"register_version", "sources", "observations"})


@dataclass(frozen=True, slots=True)
class SeedData:
    sources: tuple[Source, ...]
    firmware: tuple[Firmware, ...]
    observations: tuple[Observation, ...]
    applications: tuple[Application, ...] = ()
    sdk_versions: tuple[SdkVersion, ...] = ()
    api_entries: tuple[ApiEntry, ...] = ()


@dataclass(frozen=True, slots=True)
class SeedReport:
    sources_added: int = 0
    sources_skipped: int = 0
    firmware_added: int = 0
    firmware_skipped: int = 0
    applications_added: int = 0
    applications_skipped: int = 0
    observations_added: int = 0
    observations_skipped: int = 0
    sdk_versions_added: int = 0
    sdk_versions_skipped: int = 0
    api_entries_added: int = 0
    api_entries_skipped: int = 0

    @property
    def total_added(self) -> int:
        return (
            self.sources_added
            + self.firmware_added
            + self.applications_added
            + self.observations_added
            + self.sdk_versions_added
            + self.api_entries_added
        )

    @property
    def total_skipped(self) -> int:
        return (
            self.sources_skipped
            + self.firmware_skipped
            + self.applications_skipped
            + self.observations_skipped
            + self.sdk_versions_skipped
            + self.api_entries_skipped
        )


def _read_json(path: Path) -> object:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MalformedInputError(f"{path}: cannot read file: {exc}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MalformedInputError(f"{path}: invalid JSON: {exc}") from exc


def _load_firmware_profiles(directory: Path) -> list[Firmware]:
    if not directory.is_dir():
        return []
    result: list[Firmware] = []
    seen: set[str] = set()
    for path in sorted(directory.glob("*.json")):
        try:
            firmware = Firmware.from_dict(_read_json(path))
        except Exception as exc:
            raise MalformedInputError(f"{path}: {exc}") from exc
        if firmware.id in seen:
            raise MalformedInputError(f"{path}: duplicate firmware id {firmware.id!r}")
        seen.add(firmware.id)
        result.append(firmware)
    return result


def _load_applications(directory: Path) -> list[Application]:
    if not directory.is_dir():
        return []
    result: list[Application] = []
    seen: set[str] = set()
    for path in sorted(directory.glob("*.json")):
        try:
            application = Application.from_dict(_read_json(path))
        except Exception as exc:
            raise MalformedInputError(f"{path}: {exc}") from exc
        if application.id in seen:
            raise MalformedInputError(
                f"{path}: duplicate application id {application.id!r}"
            )
        seen.add(application.id)
        result.append(application)
    return result


def _load_observation_registers(
    directory: Path,
) -> tuple[list[Source], list[Observation]]:
    if not directory.is_dir():
        return [], []
    sources: list[Source] = []
    observations: list[Observation] = []
    seen_sources: set[str] = set()
    seen_observations: set[str] = set()
    for path in sorted(directory.glob("*.json")):
        data = check_fields(_read_json(path), _REGISTER_FIELDS, path.name)
        if "sources" not in data or "observations" not in data:
            raise MalformedInputError(
                f"{path.name}: register needs both 'sources' and 'observations'"
            )
        raw_sources = data["sources"]
        raw_observations = data["observations"]
        if not isinstance(raw_sources, list) or not isinstance(raw_observations, list):
            raise MalformedInputError(
                f"{path.name}: 'sources' and 'observations' must be lists"
            )
        if "register_version" in data:
            require_text(data["register_version"], f"{path.name}.register_version")

        for raw_source in raw_sources:
            try:
                source = Source.from_dict(raw_source)
            except Exception as exc:
                raise MalformedInputError(f"{path.name}: {exc}") from exc
            if source.id in seen_sources:
                raise MalformedInputError(
                    f"{path.name}: duplicate source id {source.id!r}"
                )
            seen_sources.add(source.id)
            sources.append(source)

        for raw_observation in raw_observations:
            try:
                observation = Observation.from_dict(raw_observation)
            except Exception as exc:
                raise MalformedInputError(f"{path.name}: {exc}") from exc
            if observation.id in seen_observations:
                raise MalformedInputError(
                    f"{path.name}: duplicate observation id {observation.id!r}"
                )
            seen_observations.add(observation.id)
            observations.append(observation)
    return sources, observations


def load_seed_data(data_dir: str | Path) -> SeedData:
    """Parse and validate every seed file under data_dir.

    Raises MalformedInputError or EvidenceViolation; nothing is written.
    """
    root = Path(data_dir)
    if not root.is_dir():
        raise MalformedInputError(f"data directory not found: {root}")
    firmware = _load_firmware_profiles(root / "firmware_profiles")
    applications = _load_applications(root / "applications")
    sources, observations = _load_observation_registers(root / "observations")
    registry = load_sdk_registry(root)
    return SeedData(
        sources=tuple(sources),
        firmware=tuple(firmware),
        observations=tuple(observations),
        applications=tuple(applications),
        sdk_versions=registry.sdk_versions,
        api_entries=registry.api_entries,
    )


def validate_references(seed: SeedData) -> None:
    """Every record must point at a source (and record) present in the seed."""
    source_ids = {source.id for source in seed.sources}
    firmware_ids = {firmware.id for firmware in seed.firmware}
    application_ids = {application.id for application in seed.applications}
    sdk_version_ids = {row.id for row in seed.sdk_versions}
    for application in seed.applications:
        if application.source_id not in source_ids:
            raise MalformedInputError(
                f"application {application.id}: unknown source_id "
                f"{application.source_id!r}"
            )
    for observation in seed.observations:
        if observation.source_id not in source_ids:
            raise MalformedInputError(
                f"observation {observation.id}: unknown source_id {observation.source_id!r}"
            )
        if (
            observation.firmware_id is not None
            and observation.firmware_id not in firmware_ids
        ):
            raise MalformedInputError(
                f"observation {observation.id}: unknown firmware_id "
                f"{observation.firmware_id!r}"
            )
        if observation.app_id is not None and observation.app_id not in application_ids:
            raise MalformedInputError(
                f"observation {observation.id}: unknown app_id {observation.app_id!r}"
            )
    for version in seed.sdk_versions:
        if version.source_id not in source_ids:
            raise MalformedInputError(
                f"sdk_version {version.id}: unknown source_id {version.source_id!r}"
            )
    for entry in seed.api_entries:
        if entry.source_id not in source_ids:
            raise MalformedInputError(
                f"api_entry {entry.id}: unknown source_id {entry.source_id!r}"
            )
        if (
            entry.sdk_version_id is not None
            and entry.sdk_version_id not in sdk_version_ids
        ):
            raise MalformedInputError(
                f"api_entry {entry.id}: unknown sdk_version_id {entry.sdk_version_id!r}"
            )


def seed_repository(
    repository: QuestLegacyRepository,
    seed: SeedData,
    *,
    summary: str = "seed import",
) -> SeedReport:
    """Insert seed records, skipping identifiers that already exist."""
    sources_added = sources_skipped = 0
    for source in seed.sources:
        try:
            repository.add_source(source)
            sources_added += 1
        except ConflictError:
            sources_skipped += 1

    firmware_added = firmware_skipped = 0
    for firmware in seed.firmware:
        try:
            repository.add_firmware(firmware)
            firmware_added += 1
        except ConflictError:
            firmware_skipped += 1

    applications_added = applications_skipped = 0
    for application in seed.applications:
        try:
            repository.add_application(application)
            applications_added += 1
        except ConflictError:
            applications_skipped += 1

    observations_added = observations_skipped = 0
    for observation in seed.observations:
        try:
            repository.add_observation(observation)
            observations_added += 1
        except ConflictError:
            observations_skipped += 1

    sdk_versions_added = sdk_versions_skipped = 0
    for version in seed.sdk_versions:
        try:
            repository.add_sdk_version(version)
            sdk_versions_added += 1
        except ConflictError:
            sdk_versions_skipped += 1

    api_entries_added = api_entries_skipped = 0
    for entry in seed.api_entries:
        try:
            repository.add_api_entry(entry)
            api_entries_added += 1
        except ConflictError:
            api_entries_skipped += 1

    report = SeedReport(
        sources_added=sources_added,
        sources_skipped=sources_skipped,
        firmware_added=firmware_added,
        firmware_skipped=firmware_skipped,
        applications_added=applications_added,
        applications_skipped=applications_skipped,
        observations_added=observations_added,
        observations_skipped=observations_skipped,
        sdk_versions_added=sdk_versions_added,
        sdk_versions_skipped=sdk_versions_skipped,
        api_entries_added=api_entries_added,
        api_entries_skipped=api_entries_skipped,
    )
    if report.total_added:
        repository.log_change(summary)
    return report
