"""Raw SQL and repository checks for the SDK registry tables."""

from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Iterator

import pytest

from questlegacy.database.repository import (
    ConflictError,
    QuestLegacyRepository,
    RepositoryError,
)
from questlegacy.research.confidence import Confidence
from questlegacy.sdk.models import ApiEntry, ApiKind, ApiStatus, SdkVersion

_SOURCE_INSERT = (
    "INSERT INTO sources (id, url, title, accessed_at, reliability) "
    "VALUES ('S-01', 'https://example.org', 'Example', '2026-12-18', 'high')"
)


@pytest.fixture
def conn(tmp_path) -> Iterator[sqlite3.Connection]:
    from questlegacy.database.migrations import apply_migrations
    from questlegacy.database.repository import open_connection

    connection = open_connection(tmp_path / "raw-sdk.db")
    apply_migrations(connection)
    connection.execute(_SOURCE_INSERT)
    try:
        yield connection
    finally:
        connection.close()


def _insert_version(
    connection: sqlite3.Connection,
    *,
    version_id: str = "SDK-1",
    train: str = "v31",
    component: str = "Platform SDK",
    confidence: str = "documented",
    source_id: str = "S-01",
) -> None:
    connection.execute(
        """
        INSERT INTO sdk_versions
            (id, release_train, component, version_label, internal_version,
             release_date, source_id, confidence, notes)
        VALUES (?, ?, ?, 'v31', NULL, NULL, ?, ?, NULL)
        """,
        (version_id, train, component, source_id, confidence),
    )


def _insert_entry(
    connection: sqlite3.Connection,
    *,
    entry_id: str = "API-1",
    kind: str = "function",
    status: str = "documented",
    confidence: str = "documented",
    sdk_version_id: str | None = "SDK-1",
    source_id: str = "S-01",
) -> None:
    connection.execute(
        """
        INSERT INTO api_entries
            (id, symbol, kind, area, status, sdk_version_id, source_id,
             confidence, description, notes)
        VALUES (?, 'thing', ?, 'area', ?, ?, ?, ?, NULL, NULL)
        """,
        (entry_id, kind, status, sdk_version_id, source_id, confidence),
    )


def test_valid_sdk_rows_are_accepted(conn: sqlite3.Connection) -> None:
    _insert_version(conn)
    _insert_entry(conn)
    assert conn.execute("SELECT COUNT(*) FROM sdk_versions").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM api_entries").fetchone()[0] == 1


@pytest.mark.parametrize("confidence", ["hypothesis", "unverified", "certain"])
def test_sdk_version_rejects_non_sdk_confidence(
    conn: sqlite3.Connection, confidence: str
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_version(conn, confidence=confidence)


def test_sdk_version_rejects_duplicate_train_component(
    conn: sqlite3.Connection,
) -> None:
    _insert_version(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_version(conn, version_id="SDK-2")


def test_sdk_version_rejects_missing_source(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_version(conn, source_id="S-404")


@pytest.mark.parametrize("kind", ["function", "weird"])
def test_api_entry_kind_check(conn: sqlite3.Connection, kind: str) -> None:
    _insert_version(conn)
    if kind == "function":
        _insert_entry(conn)
    else:
        with pytest.raises(sqlite3.IntegrityError):
            _insert_entry(conn, kind=kind)


def test_api_entry_rejects_invalid_status(conn: sqlite3.Connection) -> None:
    _insert_version(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_entry(conn, status="working")


@pytest.mark.parametrize("confidence", ["hypothesis", "unverified"])
def test_api_entry_rejects_non_sdk_confidence(
    conn: sqlite3.Connection, confidence: str
) -> None:
    _insert_version(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_entry(conn, confidence=confidence)


def test_api_entry_rejects_missing_version_and_source(conn: sqlite3.Connection) -> None:
    _insert_version(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_entry(conn, sdk_version_id="SDK-404")
    with pytest.raises(sqlite3.IntegrityError):
        _insert_entry(conn, source_id="S-404")


def test_api_entry_allows_archive_wide_null_version(conn: sqlite3.Connection) -> None:
    _insert_entry(conn, sdk_version_id=None)
    row = conn.execute(
        "SELECT sdk_version_id FROM api_entries WHERE id = 'API-1'"
    ).fetchone()
    assert row["sdk_version_id"] is None


def _version(version_id: str = "SDK-V31-UNITY") -> SdkVersion:
    return SdkVersion(
        id=version_id,
        release_train="v31",
        component="Oculus Integration for Unity",
        version_label="v31",
        release_date="2021-08-13",
        source_id="S-01",
        confidence=Confidence.DOCUMENTED,
    )


def _entry(entry_id: str = "API-1", version_id: str = "SDK-V31-UNITY") -> ApiEntry:
    return ApiEntry(
        id=entry_id,
        symbol="GetAppPerfStats",
        kind=ApiKind.METHOD,
        area="Unity Integration / OpenXR",
        status=ApiStatus.KNOWN_ISSUE,
        sdk_version_id=version_id,
        source_id="S-01",
        confidence=Confidence.DOCUMENTED,
        description="No longer supported in the OpenXR backend.",
    )


def test_repository_roundtrip_sdk_rows(repo: QuestLegacyRepository, tmp_path) -> None:
    from questlegacy.research.sources import Reliability, Source

    repo.add_source(
        Source(
            id="S-01",
            url="https://example.org",
            title="Example",
            accessed_at="2026-12-18",
            reliability=Reliability.HIGH,
        )
    )
    version = _version()
    entry = _entry()
    repo.add_sdk_version(version)
    repo.add_api_entry(entry)
    assert repo.get_sdk_version("SDK-V31-UNITY") == version
    assert repo.get_api_entry("API-1") == entry
    assert repo.list_sdk_versions(release_train="v31") == [version]
    assert repo.list_api_entries(sdk_version_id="SDK-V31-UNITY") == [entry]
    assert repo.list_api_entries(sdk_version_id="missing") == []

    with pytest.raises(ConflictError):
        repo.add_sdk_version(version)
    with pytest.raises(ConflictError):
        repo.add_api_entry(entry)
    with pytest.raises(RepositoryError, match="unknown source"):
        repo.add_sdk_version(dataclasses.replace(_version("SDK-2"), source_id="S-404"))
    with pytest.raises(RepositoryError, match="unknown sdk_version"):
        repo.add_api_entry(_entry("API-2", "SDK-MISSING"))
