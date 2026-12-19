from __future__ import annotations

import sqlite3

from questlegacy.database.migrations import apply_migrations
from questlegacy.database.repository import open_connection
from questlegacy.research.confidence import (
    Confidence,
    Layer,
    Reliability,
    ReproStatus,
    Result,
)


def _schema_sql(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    return {row["name"]: row["sql"] for row in rows}


def test_vocabulary_values_are_stable() -> None:
    assert [m.value for m in Confidence] == [
        "documented",
        "observed",
        "reported",
        "hypothesis",
        "unverified",
    ]
    assert [m.value for m in Result] == [
        "confirmed_working",
        "community_reported",
        "partially_working",
        "broken",
        "unknown",
        "not_tested",
    ]
    assert [m.value for m in ReproStatus] == [
        "reproduced",
        "not_reproduced",
        "not_attempted",
        "doc_only",
        "none",
    ]
    assert [m.value for m in Layer] == [
        "system",
        "device_session",
        "platform_init",
        "entitlement",
        "app_backend",
        "store_ui",
    ]
    assert [m.value for m in Reliability] == [
        "high",
        "medium_high",
        "medium",
        "low_medium",
        "low",
    ]


def test_every_enum_value_is_mirrored_in_schema_checks(tmp_path) -> None:
    conn = open_connection(tmp_path / "schema.db")
    try:
        apply_migrations(conn)
        sql = _schema_sql(conn)
    finally:
        conn.close()

    observations_sql = sql["observations"]
    for value in Layer:
        assert f"'{value.value}'" in observations_sql
    for value in Result:
        assert f"'{value.value}'" in observations_sql
    for value in Confidence:
        assert f"'{value.value}'" in observations_sql
    for value in ReproStatus:
        assert f"'{value.value}'" in observations_sql
    for value in Reliability:
        assert f"'{value.value}'" in sql["sources"]
