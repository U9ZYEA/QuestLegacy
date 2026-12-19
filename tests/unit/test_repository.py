from __future__ import annotations

from pathlib import Path

import pytest

from questlegacy.database.models import Application, Firmware, ServiceRecord
from questlegacy.database.repository import (
    ConflictError,
    QuestLegacyRepository,
    RepositoryError,
)
from questlegacy.research.confidence import (
    Confidence,
    Layer,
    Reliability,
    ReproStatus,
    Result,
)
from questlegacy.research.observations import Observation
from questlegacy.research.sources import Source


def make_source(source_id: str = "S-01") -> Source:
    return Source(
        id=source_id,
        url="https://example.org/source",
        title="Example source",
        accessed_at="2026-12-18",
        reliability=Reliability.HIGH,
    )


def make_firmware(firmware_id: str = "v28", source_id: str = "S-01") -> Firmware:
    return Firmware(
        id=firmware_id,
        version="28.0.0.221.359.284529906",
        source_id=source_id,
        confidence=Confidence.OBSERVED,
        codename="vr_monterey",
        build_date="2021-04-21",
    )


def make_observation(
    observation_id: str = "F-001",
    *,
    source_id: str = "S-01",
    firmware_id: str | None = None,
    app_id: str | None = None,
    layer: Layer = Layer.ENTITLEMENT,
    result: Result = Result.NOT_TESTED,
    confidence: Confidence = Confidence.DOCUMENTED,
) -> Observation:
    return Observation(
        id=observation_id,
        layer=layer,
        feature="entitlement check offline",
        result=result,
        source_id=source_id,
        repro_status=ReproStatus.DOC_ONLY,
        confidence=confidence,
        firmware_id=firmware_id,
        app_id=app_id,
    )


def test_source_roundtrip(repo: QuestLegacyRepository) -> None:
    source = make_source()
    repo.add_source(source)
    assert repo.get_source("S-01") == source
    assert repo.get_source("S-99") is None
    assert repo.list_sources() == [source]


def test_duplicate_source_raises_conflict(repo: QuestLegacyRepository) -> None:
    repo.add_source(make_source())
    with pytest.raises(ConflictError):
        repo.add_source(make_source())


def test_firmware_roundtrip(repo: QuestLegacyRepository) -> None:
    repo.add_source(make_source())
    firmware = make_firmware()
    repo.add_firmware(firmware)
    assert repo.get_firmware("v28") == firmware
    assert repo.list_firmware() == [firmware]


def test_firmware_requires_known_source(repo: QuestLegacyRepository) -> None:
    with pytest.raises(RepositoryError, match="unknown source"):
        repo.add_firmware(make_firmware(source_id="S-404"))


def test_observation_roundtrip_and_filters(repo: QuestLegacyRepository) -> None:
    repo.add_source(make_source())
    repo.add_firmware(make_firmware())
    first = make_observation("F-001", firmware_id="v28")
    second = make_observation(
        "F-002",
        layer=Layer.APP_BACKEND,
        result=Result.COMMUNITY_REPORTED,
        confidence=Confidence.REPORTED,
    )
    repo.add_observation(first)
    repo.add_observation(second)

    assert repo.get_observation("F-001") == first
    assert repo.get_observation("F-404") is None
    assert [o.id for o in repo.list_observations()] == ["F-001", "F-002"]
    assert [o.id for o in repo.list_observations(layer=Layer.APP_BACKEND)] == ["F-002"]
    assert [o.id for o in repo.list_observations(result=Result.NOT_TESTED)] == ["F-001"]
    assert [o.id for o in repo.list_observations(firmware_id="v28")] == ["F-001"]
    assert [o.id for o in repo.list_observations(confidence=Confidence.REPORTED)] == [
        "F-002"
    ]
    assert repo.list_observations(layer=Layer.STORE_UI) == []


def test_observation_requires_known_source(repo: QuestLegacyRepository) -> None:
    with pytest.raises(RepositoryError, match="unknown source"):
        repo.add_observation(make_observation(source_id="S-404"))


def test_observation_requires_known_firmware(repo: QuestLegacyRepository) -> None:
    repo.add_source(make_source())
    with pytest.raises(RepositoryError, match="unknown firmware"):
        repo.add_observation(make_observation(firmware_id="v404"))


def test_observation_requires_known_application(repo: QuestLegacyRepository) -> None:
    repo.add_source(make_source())
    with pytest.raises(RepositoryError, match="unknown application"):
        repo.add_observation(make_observation(app_id="A-404"))


def test_duplicate_observation_raises_conflict(repo: QuestLegacyRepository) -> None:
    repo.add_source(make_source())
    repo.add_observation(make_observation())
    with pytest.raises(ConflictError):
        repo.add_observation(make_observation())


def test_application_and_service_roundtrip(repo: QuestLegacyRepository) -> None:
    repo.add_source(make_source())
    application = Application(
        id="A-001",
        package_name="com.example.game",
        source_id="S-01",
        confidence=Confidence.OBSERVED,
        version_name="1.0",
        version_code=1,
        min_sdk=29,
        target_sdk=29,
    )
    service = ServiceRecord(
        id="SV-001",
        category="entitlement",
        verification_status=Result.NOT_TESTED,
        source_id="S-01",
        confidence=Confidence.DOCUMENTED,
    )
    repo.add_application(application)
    repo.add_service(service)
    assert repo.stats()["applications"] == 1
    assert repo.stats()["services"] == 1
    assert repo.list_applications() == [application]
    assert repo.get_application("A-001") == application
    assert repo.get_application("A-404") is None
    repo.add_observation(make_observation(app_id="A-001"))
    assert [o.app_id for o in repo.list_observations(app_id="A-001")] == ["A-001"]


def test_changelog_entries_are_ordered_newest_first(
    repo: QuestLegacyRepository,
) -> None:
    repo.add_source(make_source())
    repo.log_change("first")
    repo.log_change("second", source_id="S-01")
    entries = repo.list_changes()
    assert [entry.summary for entry in entries] == ["second", "first"]
    assert entries[0].source_id == "S-01"
    assert entries[1].source_id is None
    assert [entry.summary for entry in repo.list_changes(limit=1)] == ["second"]


def test_changelog_rejects_unknown_source(repo: QuestLegacyRepository) -> None:
    with pytest.raises(RepositoryError, match="unknown source"):
        repo.log_change("bad reference", source_id="S-404")


def test_stats_counts_all_tables(repo: QuestLegacyRepository) -> None:
    counts = repo.stats()
    assert set(counts) == {
        "sources",
        "firmware",
        "applications",
        "services",
        "observations",
        "sdk_versions",
        "api_entries",
        "research_changes",
    }
    assert all(count == 0 for count in counts.values())


def test_data_persists_across_reopen(tmp_path: Path) -> None:
    path = tmp_path / "persist.db"
    with QuestLegacyRepository.open(path) as repository:
        repository.add_source(make_source())
    with QuestLegacyRepository.open(path) as repository:
        assert repository.get_source("S-01") is not None
        assert repository.stats()["sources"] == 1
