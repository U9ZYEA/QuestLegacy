from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from questlegacy.database.repository import QuestLegacyRepository
from questlegacy.database.seed import (
    SeedData,
    load_seed_data,
    seed_repository,
    validate_references,
)
from questlegacy.errors import MalformedInputError
from questlegacy.research.confidence import Layer, Result

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


def _make_data_dir(tmp_path: Path, register_text: str) -> Path:
    data = tmp_path / "data"
    observations = data / "observations"
    observations.mkdir(parents=True)
    (observations / "register.json").write_text(register_text, encoding="utf-8")
    return data


def test_phase0_register_counts(data_dir: Path) -> None:
    seed = load_seed_data(data_dir)
    assert len(seed.sources) == 22
    assert len(seed.firmware) == 1
    assert len(seed.observations) == 14
    validate_references(seed)


def test_sdk_registry_seed_counts(data_dir: Path) -> None:
    seed = load_seed_data(data_dir)
    assert len(seed.sdk_versions) == 24
    assert len(seed.api_entries) == 46
    assert {row.release_train for row in seed.sdk_versions} == {
        "v12",
        "v23",
        "v28",
        "v29",
        "v31",
        "v39",
    }
    validate_references(seed)


def test_phase0_register_covers_every_layer(data_dir: Path) -> None:
    seed = load_seed_data(data_dir)
    assert {observation.layer for observation in seed.observations} == set(Layer)


def test_no_phase0_observation_is_confirmed(data_dir: Path) -> None:
    seed = load_seed_data(data_dir)
    assert all(
        observation.result is not Result.CONFIRMED_WORKING
        for observation in seed.observations
    )


def test_seed_repository_adds_then_skips(
    repo: QuestLegacyRepository, data_dir: Path
) -> None:
    seed = load_seed_data(data_dir)
    first = seed_repository(repo, seed)
    assert (first.sources_added, first.firmware_added, first.observations_added) == (
        22,
        1,
        14,
    )
    assert (first.sdk_versions_added, first.api_entries_added) == (24, 46)
    assert first.total_skipped == 0

    second = seed_repository(repo, seed)
    assert second.total_added == 0
    assert (
        second.sources_skipped,
        second.firmware_skipped,
        second.observations_skipped,
        second.sdk_versions_skipped,
        second.api_entries_skipped,
    ) == (22, 1, 14, 24, 46)

    counts = repo.stats()
    assert counts["sources"] == 22
    assert counts["firmware"] == 1
    assert counts["observations"] == 14
    assert counts["sdk_versions"] == 24
    assert counts["api_entries"] == 46
    assert len(repo.list_changes()) == 1


def test_load_rejects_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(MalformedInputError, match="data directory not found"):
        load_seed_data(tmp_path / "absent")


def test_load_rejects_invalid_json(tmp_path: Path) -> None:
    data = _make_data_dir(tmp_path, "{not json")
    with pytest.raises(MalformedInputError, match="invalid JSON"):
        load_seed_data(data)


def test_load_rejects_unknown_observation_field(tmp_path: Path) -> None:
    register = {
        "sources": [],
        "observations": [
            {
                "id": "F-001",
                "layer": "entitlement",
                "feature": "x",
                "result": "not_tested",
                "source_id": "S-01",
                "repro_status": "doc_only",
                "confidence": "documented",
                "layerz": "typo",
            }
        ],
    }
    data = _make_data_dir(tmp_path, json.dumps(register))
    with pytest.raises(MalformedInputError, match="unknown field"):
        load_seed_data(data)


def test_load_rejects_register_missing_sections(tmp_path: Path) -> None:
    data = _make_data_dir(tmp_path, json.dumps({"sources": []}))
    with pytest.raises(MalformedInputError, match="needs both"):
        load_seed_data(data)


def test_load_rejects_duplicate_ids(tmp_path: Path) -> None:
    source = {
        "id": "S-01",
        "url": "https://example.org",
        "title": "x",
        "accessed_at": "2026-12-18",
    }
    data = _make_data_dir(
        tmp_path, json.dumps({"sources": [source, source], "observations": []})
    )
    with pytest.raises(MalformedInputError, match="duplicate source id"):
        load_seed_data(data)


def test_fixture_with_unknown_source_is_rejected(tmp_path: Path) -> None:
    text = (FIXTURES_DIR / "bad_register_missing_source.json").read_text(
        encoding="utf-8"
    )
    data = _make_data_dir(tmp_path, text)
    seed = load_seed_data(data)
    with pytest.raises(MalformedInputError, match="unknown source_id"):
        validate_references(seed)


def test_validate_references_rejects_unknown_firmware(data_dir: Path) -> None:
    seed = load_seed_data(data_dir)
    broken = tuple(
        dataclasses.replace(observation, firmware_id="v999")
        if observation.id == "F-008"
        else observation
        for observation in seed.observations
    )
    with pytest.raises(MalformedInputError, match="unknown firmware_id"):
        validate_references(
            SeedData(sources=seed.sources, firmware=seed.firmware, observations=broken)
        )
