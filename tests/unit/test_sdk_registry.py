from __future__ import annotations

import json
from pathlib import Path

import pytest

from questlegacy.errors import EvidenceViolation, MalformedInputError
from questlegacy.research.confidence import Confidence
from questlegacy.sdk.models import (
    ApiEntry,
    ApiKind,
    ApiStatus,
    SdkVersion,
    normalize_release_train,
)
from questlegacy.sdk.registry import load_sdk_registry, parse_registry


def _version(**overrides: object) -> SdkVersion:
    payload: dict[str, object] = {
        "id": "SDK-V31-UNITY",
        "release_train": "v31",
        "component": "Oculus Integration for Unity",
        "version_label": "v31",
        "source_id": "S-11",
        "confidence": Confidence.DOCUMENTED,
    }
    payload.update(overrides)
    return SdkVersion(**payload)  # type: ignore[arg-type]


def test_normalize_release_train_accepts_numeric_and_v_forms() -> None:
    assert normalize_release_train("31") == "v31"
    assert normalize_release_train("V31") == "v31"
    assert normalize_release_train("v31") == "v31"
    assert normalize_release_train("v12.1") == "v12.1"


def test_sdk_version_from_dict_normalizes_train() -> None:
    version = SdkVersion.from_dict(
        {
            "id": "SDK-V28-MOBILE",
            "release_train": "28",
            "component": "Mobile SDK",
            "version_label": "Mobile SDK 28.0",
            "internal_version": "1.45",
            "release_date": "2021-04-30",
            "source_id": "S-09",
            "confidence": "documented",
        }
    )
    assert version.release_train == "v28"
    assert version.internal_version == "1.45"


def test_sdk_version_rejects_unverified_confidence() -> None:
    with pytest.raises(EvidenceViolation, match="hypothesis"):
        _version(confidence=Confidence.HYPOTHESIS)
    with pytest.raises(EvidenceViolation, match="unverified"):
        _version(confidence=Confidence.UNVERIFIED)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "-bad"),
        ("release_train", "   "),
        ("component", ""),
        ("version_label", " "),
        ("source_id", "not a source"),
        ("release_date", "30/04/2021"),
    ],
)
def test_sdk_version_rejects_invalid_values(field: str, value: object) -> None:
    with pytest.raises(EvidenceViolation):
        _version(**{field: value})


def test_sdk_version_from_dict_rejects_unknown_field() -> None:
    with pytest.raises(MalformedInputError, match="unknown field"):
        SdkVersion.from_dict(
            {
                "id": "SDK-V31-UNITY",
                "release_train": "v31",
                "component": "Unity",
                "version_label": "v31",
                "source_id": "S-11",
                "confidence": "documented",
                "extra": "nope",
            }
        )


def test_api_entry_from_dict_parses_enums() -> None:
    entry = ApiEntry.from_dict(
        {
            "id": "API-V31-UNITY-BOUNDARY-OUTER",
            "symbol": "OVRBoundary.BoundaryType.OuterBoundary",
            "kind": "enum_value",
            "area": "Unity Integration / OVRBoundary",
            "status": "deprecated",
            "sdk_version_id": "SDK-V31-UNITY",
            "source_id": "S-11",
            "confidence": "documented",
        }
    )
    assert entry.kind is ApiKind.ENUM_VALUE
    assert entry.status is ApiStatus.DEPRECATED


def test_api_entry_rejects_bad_kind_and_confidence() -> None:
    base: dict[str, object] = {
        "id": "API-1",
        "symbol": "thing",
        "kind": ApiKind.FUNCTION,
        "area": "area",
        "status": ApiStatus.DOCUMENTED,
        "source_id": "S-01",
        "confidence": Confidence.DOCUMENTED,
    }
    with pytest.raises(EvidenceViolation):
        ApiEntry(**{**base, "kind": "function"})  # type: ignore[arg-type]
    with pytest.raises(EvidenceViolation):
        ApiEntry(**{**base, "confidence": Confidence.HYPOTHESIS})  # type: ignore[arg-type]


def test_parse_registry_rejects_duplicate_version_id() -> None:
    row = {
        "id": "SDK-V31-UNITY",
        "release_train": "v31",
        "component": "Unity",
        "version_label": "v31",
        "source_id": "S-11",
        "confidence": "documented",
    }
    with pytest.raises(MalformedInputError, match="duplicate sdk_version id"):
        parse_registry(
            {
                "registry_version": "test",
                "sdk_versions": [row, {**row, "component": "Other"}],
                "api_entries": [],
            }
        )


def test_parse_registry_rejects_duplicate_train_component_slot() -> None:
    row = {
        "id": "SDK-A",
        "release_train": "v31",
        "component": "Unity",
        "version_label": "v31",
        "source_id": "S-11",
        "confidence": "documented",
    }
    with pytest.raises(
        MalformedInputError, match="duplicate sdk_version for train/component"
    ):
        parse_registry(
            {
                "registry_version": "test",
                "sdk_versions": [row, {**row, "id": "SDK-B"}],
                "api_entries": [],
            }
        )


def test_parse_registry_rejects_entry_with_unknown_version() -> None:
    with pytest.raises(MalformedInputError, match="unknown sdk_version_id"):
        parse_registry(
            {
                "registry_version": "test",
                "sdk_versions": [],
                "api_entries": [
                    {
                        "id": "API-1",
                        "symbol": "thing",
                        "kind": "function",
                        "area": "area",
                        "status": "documented",
                        "sdk_version_id": "SDK-MISSING",
                        "source_id": "S-01",
                        "confidence": "documented",
                    }
                ],
            }
        )


def test_load_registry_absent_file_returns_empty_registry(tmp_path: Path) -> None:
    registry = load_sdk_registry(tmp_path)
    assert registry.sdk_versions == ()
    assert registry.api_entries == ()
    assert registry.trains() == ()


def test_load_registry_rejects_bad_json(tmp_path: Path) -> None:
    sdk_dir = tmp_path / "sdk"
    sdk_dir.mkdir()
    (sdk_dir / "registry.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(MalformedInputError, match="invalid JSON"):
        load_sdk_registry(tmp_path)


def test_shipped_registry_has_sources_and_confidence(data_dir: Path) -> None:
    registry = load_sdk_registry(data_dir)
    assert registry.trains() == ("v12", "v23", "v28", "v29", "v31", "v39")
    assert all(row.source_id and row.confidence.value for row in registry.sdk_versions)
    assert all(row.source_id and row.confidence.value for row in registry.api_entries)
    # Documented API rows are bound to a release train; archive-wide rows are
    # sourced separately and never carry an internal version without provenance.
    unscoped = registry.unscoped_api_entries()
    assert unscoped
    assert all(row.sdk_version_id is None for row in unscoped)
    payload = json.loads((data_dir / "sdk" / "registry.json").read_text("utf-8"))
    assert payload["registry_version"] == registry.registry_version
