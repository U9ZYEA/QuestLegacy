from __future__ import annotations

from pathlib import Path

import pytest

from questlegacy.errors import MalformedInputError, UnsupportedError
from questlegacy.research.confidence import Confidence
from questlegacy.sdk.compare import compare_trains
from questlegacy.sdk.models import ApiEntry, ApiKind, ApiStatus, SdkVersion
from questlegacy.sdk.registry import SdkRegistry, load_sdk_registry


def _version(
    version_id: str,
    train: str,
    component: str,
    label: str,
    *,
    internal: str | None = None,
) -> SdkVersion:
    return SdkVersion(
        id=version_id,
        release_train=train,
        component=component,
        version_label=label,
        internal_version=internal,
        source_id="S-01",
        confidence=Confidence.DOCUMENTED,
    )


def _entry(
    entry_id: str,
    symbol: str,
    status: ApiStatus,
    *,
    kind: ApiKind = ApiKind.FUNCTION,
    area: str = "Platform SDK",
    sdk_version_id: str | None = "SDK-A",
    description: str | None = None,
) -> ApiEntry:
    return ApiEntry(
        id=entry_id,
        symbol=symbol,
        kind=kind,
        area=area,
        status=status,
        sdk_version_id=sdk_version_id,
        source_id="S-01",
        confidence=Confidence.DOCUMENTED,
        description=description,
    )


def _registry() -> SdkRegistry:
    versions = (
        _version("SDK-A", "v1", "Platform SDK", "1.0"),
        _version("SDK-A-CORE", "v1", "Core", "same", internal="1.1"),
        _version("SDK-B", "v2", "Platform SDK", "2.0"),
        _version("SDK-B-CORE", "v2", "Core", "same", internal="1.1"),
        _version("SDK-B-NEW", "v2", "New Component", "x"),
        _version("SDK-C", "v3", "Platform SDK", "3.0"),
    )
    entries = (
        _entry("A-SAME", "same_func", ApiStatus.DOCUMENTED),
        _entry("B-SAME", "same_func", ApiStatus.DOCUMENTED, sdk_version_id="SDK-B"),
        _entry("A-ONLY", "old_func", ApiStatus.DEPRECATED),
        _entry("B-ONLY", "new_func", ApiStatus.ADDED, sdk_version_id="SDK-B"),
        _entry(
            "A-STATUS",
            "changed_func",
            ApiStatus.DOCUMENTED,
            description="first",
        ),
        _entry(
            "B-STATUS",
            "changed_func",
            ApiStatus.DEPRECATED,
            sdk_version_id="SDK-B",
            description="second",
        ),
        _entry(
            "UNSCOPED",
            "archive_wide",
            ApiStatus.DOCUMENTED,
            sdk_version_id=None,
        ),
    )
    return SdkRegistry(
        registry_version="test",
        sdk_versions=versions,
        api_entries=entries,
    )


def test_compare_classifies_components() -> None:
    result = compare_trains(_registry(), "1", "V2")
    assert (result.a, result.b) == ("v1", "v2")
    deltas = {delta.component: delta.change for delta in result.components}
    assert deltas == {
        "Core": "same",
        "New Component": "only_in_b",
        "Platform SDK": "changed",
    }


def test_compare_splits_api_entries_and_counts_unchanged() -> None:
    result = compare_trains(_registry(), "v1", "v2")
    assert [entry.symbol for entry in result.only_in_a] == ["old_func"]
    assert [entry.symbol for entry in result.only_in_b] == ["new_func"]
    assert [change.symbol for change in result.status_changes] == ["changed_func"]
    assert result.unchanged_api_count == 1
    # Archive-wide entries are excluded from train deltas.
    assert all(
        entry.symbol != "archive_wide"
        for entry in (*result.only_in_a, *result.only_in_b)
    )


def test_compare_rejects_unknown_train() -> None:
    with pytest.raises(UnsupportedError, match="unknown release train"):
        compare_trains(_registry(), "v1", "99")


def test_compare_rejects_duplicate_entry_key_in_a_train() -> None:
    registry = _registry()
    duplicate = _entry("DUP", "same_func", ApiStatus.DOCUMENTED)
    broken = SdkRegistry(
        registry_version=registry.registry_version,
        sdk_versions=registry.sdk_versions,
        api_entries=(*registry.api_entries, duplicate),
    )
    with pytest.raises(MalformedInputError, match="duplicate API entry key"):
        compare_trains(broken, "v1", "v2")


def test_shipped_registry_v31_to_v39() -> None:
    registry = load_sdk_registry(Path(__file__).resolve().parents[2] / "data")
    result = compare_trains(registry, "31", "39")
    assert (result.a, result.b) == ("v31", "v39")
    assert len(result.components) == 5
    assert len(result.only_in_a) == 7
    assert len(result.only_in_b) == 8
    assert len(result.status_changes) == 2
    assert result.unchanged_api_count == 0
    assert any(
        delta.component == "OVRPlugin" and delta.change == "changed"
        for delta in result.components
    )
