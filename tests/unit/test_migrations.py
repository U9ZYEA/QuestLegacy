from __future__ import annotations

import sqlite3

import pytest

from questlegacy.database.migrations import MIGRATIONS, apply_migrations
from questlegacy.database.repository import QuestLegacyRepository, open_connection


def test_migration_versions_are_strictly_increasing() -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert versions == sorted(set(versions))
    assert versions[0] == 1


def test_apply_migrations_is_idempotent(tmp_path) -> None:
    conn = open_connection(tmp_path / "m.db")
    try:
        assert apply_migrations(conn) == len(MIGRATIONS)
        assert apply_migrations(conn) == 0
        rows = conn.execute(
            "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
        ).fetchall()
        assert [row["version"] for row in rows] == [m.version for m in MIGRATIONS]
        assert all(row["name"] for row in rows)
        assert all(row["applied_at"] for row in rows)
    finally:
        conn.close()


def test_expected_tables_exist(tmp_path) -> None:
    conn = open_connection(tmp_path / "t.db")
    try:
        apply_migrations(conn)
        names = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    finally:
        conn.close()
    assert {
        "schema_migrations",
        "sources",
        "firmware",
        "applications",
        "services",
        "observations",
        "research_changes",
    } <= names


def test_repository_open_applies_pending_migrations(tmp_path) -> None:
    path = tmp_path / "r.db"
    with QuestLegacyRepository.open(path):
        pass
    conn = open_connection(path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    finally:
        conn.close()
    assert count == len(MIGRATIONS)


def test_failed_migration_rolls_back(tmp_path, monkeypatch) -> None:
    from questlegacy.database import migrations as migrations_module

    broken = migrations_module.Migration(
        version=99,
        name="broken",
        statements=("CREATE TABLE ok_table (id TEXT PRIMARY KEY)", "THIS IS NOT SQL"),
    )
    monkeypatch.setattr(
        migrations_module, "MIGRATIONS", (*migrations_module.MIGRATIONS, broken)
    )
    conn = open_connection(tmp_path / "bad.db")
    try:
        with pytest.raises(sqlite3.OperationalError):
            migrations_module.apply_migrations(conn)
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        versions = {
            row["version"]
            for row in conn.execute("SELECT version FROM schema_migrations")
        }
    finally:
        conn.close()
    assert "ok_table" not in tables
    assert 99 not in versions
