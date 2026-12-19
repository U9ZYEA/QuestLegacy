"""The database itself refuses unsupported confirmations.

These tests bypass the Python models and use raw SQL, proving the CHECK
constraints are real and not merely mirrored in the dataclasses.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest

from questlegacy.database.migrations import apply_migrations
from questlegacy.database.repository import open_connection

_SOURCE_INSERT = (
    "INSERT INTO sources (id, url, title, accessed_at, reliability) "
    "VALUES ('S-01', 'https://example.org', 'Example', '2026-12-18', 'high')"
)


@pytest.fixture
def conn(tmp_path) -> Iterator[sqlite3.Connection]:
    connection = open_connection(tmp_path / "raw.db")
    apply_migrations(connection)
    connection.execute(_SOURCE_INSERT)
    try:
        yield connection
    finally:
        connection.close()


def _insert_observation(
    connection: sqlite3.Connection,
    *,
    obs_id: str = "F-001",
    result: str = "not_tested",
    confidence: str = "documented",
    repro_status: str = "doc_only",
    test_date: str | None = None,
    layer: str = "entitlement",
    source_id: str = "S-01",
) -> None:
    connection.execute(
        """
        INSERT INTO observations
            (id, layer, feature, result, source_id, test_date, repro_status, confidence)
        VALUES (?, ?, 'a feature', ?, ?, ?, ?, ?)
        """,
        (obs_id, layer, result, source_id, test_date, repro_status, confidence),
    )


def test_raw_insert_of_unverified_observation_succeeds(
    conn: sqlite3.Connection,
) -> None:
    _insert_observation(conn)
    assert conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 1


def test_confirmed_working_without_test_date_is_rejected(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(
            conn,
            result="confirmed_working",
            confidence="observed",
            repro_status="reproduced",
        )


def test_confirmed_working_with_non_reproduced_status_is_rejected(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(
            conn,
            result="confirmed_working",
            confidence="observed",
            repro_status="not_reproduced",
            test_date="2026-12-18",
        )


def test_confirmed_working_with_hypothesis_is_rejected(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(
            conn,
            result="confirmed_working",
            confidence="hypothesis",
            repro_status="reproduced",
            test_date="2026-12-18",
        )


def test_confirmed_working_with_community_confidence_is_rejected(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(
            conn,
            result="confirmed_working",
            confidence="reported",
            repro_status="reproduced",
            test_date="2026-12-18",
        )


def test_confirmed_working_with_full_evidence_is_accepted(
    conn: sqlite3.Connection,
) -> None:
    _insert_observation(
        conn,
        result="confirmed_working",
        confidence="observed",
        repro_status="reproduced",
        test_date="2026-12-18",
    )
    row = conn.execute("SELECT result FROM observations WHERE id = 'F-001'").fetchone()
    assert row["result"] == "confirmed_working"


def test_reproduced_without_test_date_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(conn, result="broken", repro_status="reproduced")


def test_invalid_layer_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(conn, layer="auth")


def test_invalid_result_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(conn, result="works")


def test_invalid_confidence_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(conn, confidence="certain")


def test_invalid_repro_status_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(conn, repro_status="maybe")


def test_missing_source_foreign_key_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(conn, source_id="S-404")


def test_duplicate_observation_id_is_rejected(conn: sqlite3.Connection) -> None:
    _insert_observation(conn)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_observation(conn)


def test_invalid_source_reliability_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO sources (id, url, title, accessed_at, reliability) "
            "VALUES ('S-02', 'https://example.org', 'x', '2026-12-18', 'very-high')"
        )


def test_invalid_source_sha256_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO sources (id, url, title, accessed_at, reliability, sha256) "
            "VALUES ('S-02', 'https://example.org', 'x', '2026-12-18', 'high', 'not-a-hash')"
        )


def test_foreign_keys_are_enforced_by_open_connection(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
