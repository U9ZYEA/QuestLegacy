"""Schema migrations for the QuestLegacy evidence database.

Migrations are applied once each, in version order, inside a transaction, and
recorded in schema_migrations. The CHECK constraints here are the last line of
defence: even a client bypassing the Python models cannot store an unsupported
confirmation.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

_RESULT_VALUES = (
    "'confirmed_working','community_reported','partially_working',"
    "'broken','unknown','not_tested'"
)
_CONFIDENCE_VALUES = "'documented','observed','reported','hypothesis','unverified'"
_REPRO_VALUES = "'reproduced','not_reproduced','not_attempted','doc_only','none'"
_LAYER_VALUES = (
    "'system','device_session','platform_init','entitlement','app_backend','store_ui'"
)
_RELIABILITY_VALUES = "'high','medium_high','medium','low_medium','low'"


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]


_MIGRATION_1 = Migration(
    version=1,
    name="evidence_foundation",
    statements=(
        f"""
        CREATE TABLE sources (
            id TEXT PRIMARY KEY,
            url TEXT NOT NULL CHECK (url LIKE 'http://%' OR url LIKE 'https://%'),
            title TEXT NOT NULL CHECK (length(trim(title)) > 0),
            publisher TEXT,
            accessed_at TEXT NOT NULL,
            reliability TEXT NOT NULL CHECK (reliability IN ({_RELIABILITY_VALUES})),
            archived_url TEXT,
            sha256 TEXT CHECK (
                sha256 IS NULL
                OR (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*')
            ),
            notes TEXT
        )
        """,
        f"""
        CREATE TABLE firmware (
            id TEXT PRIMARY KEY,
            codename TEXT,
            version TEXT NOT NULL CHECK (length(trim(version)) > 0),
            runtime_version TEXT,
            android_version TEXT,
            build_fingerprint TEXT,
            build_date TEXT,
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT,
            confidence TEXT NOT NULL CHECK (confidence IN ({_CONFIDENCE_VALUES})),
            notes TEXT
        )
        """,
        f"""
        CREATE TABLE applications (
            id TEXT PRIMARY KEY,
            package_name TEXT NOT NULL UNIQUE,
            name TEXT,
            version_name TEXT,
            version_code INTEGER,
            release_date TEXT,
            engine TEXT,
            engine_version TEXT,
            sdk_family TEXT,
            sdk_version TEXT,
            min_sdk INTEGER,
            target_sdk INTEGER,
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT,
            confidence TEXT NOT NULL CHECK (confidence IN ({_CONFIDENCE_VALUES})),
            notes TEXT
        )
        """,
        f"""
        CREATE TABLE services (
            id TEXT PRIMARY KEY,
            category TEXT NOT NULL CHECK (length(trim(category)) > 0),
            api_version TEXT,
            availability TEXT,
            behavior TEXT,
            verification_status TEXT NOT NULL CHECK (verification_status IN ({_RESULT_VALUES})),
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT,
            confidence TEXT NOT NULL CHECK (confidence IN ({_CONFIDENCE_VALUES})),
            notes TEXT
        )
        """,
        f"""
        CREATE TABLE observations (
            id TEXT PRIMARY KEY,
            app_id TEXT REFERENCES applications(id) ON DELETE RESTRICT,
            firmware_id TEXT REFERENCES firmware(id) ON DELETE RESTRICT,
            layer TEXT NOT NULL CHECK (layer IN ({_LAYER_VALUES})),
            feature TEXT NOT NULL CHECK (length(trim(feature)) > 0),
            result TEXT NOT NULL CHECK (result IN ({_RESULT_VALUES})),
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT,
            test_date TEXT,
            environment TEXT,
            repro_status TEXT NOT NULL CHECK (repro_status IN ({_REPRO_VALUES})),
            confidence TEXT NOT NULL CHECK (confidence IN ({_CONFIDENCE_VALUES})),
            notes TEXT,
            CHECK (
                result <> 'confirmed_working'
                OR (
                    test_date IS NOT NULL
                    AND repro_status = 'reproduced'
                    AND confidence = 'observed'
                )
            ),
            CHECK (NOT (confidence = 'hypothesis' AND result = 'confirmed_working')),
            CHECK (repro_status <> 'reproduced' OR test_date IS NOT NULL)
        )
        """,
        """
        CREATE TABLE research_changes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            changed_at TEXT NOT NULL,
            summary TEXT NOT NULL CHECK (length(trim(summary)) > 0),
            source_id TEXT REFERENCES sources(id) ON DELETE SET NULL
        )
        """,
        "CREATE INDEX idx_observations_layer ON observations(layer)",
        "CREATE INDEX idx_observations_result ON observations(result)",
        "CREATE INDEX idx_observations_firmware ON observations(firmware_id)",
        "CREATE INDEX idx_observations_app ON observations(app_id)",
        "CREATE INDEX idx_firmware_source ON firmware(source_id)",
    ),
)

_SDK_CONFIDENCE_VALUES = "'documented','observed','reported'"
_API_KIND_VALUES = (
    "'function','method','class','field','property','enum_value',"
    "'type','message_type','endpoint','parameter'"
)
_API_STATUS_VALUES = (
    "'documented','added','deprecated','removed','changed','known_issue'"
)

_MIGRATION_2 = Migration(
    version=2,
    name="sdk_registry",
    statements=(
        f"""
        CREATE TABLE sdk_versions (
            id TEXT PRIMARY KEY,
            release_train TEXT NOT NULL CHECK (length(trim(release_train)) > 0),
            component TEXT NOT NULL CHECK (length(trim(component)) > 0),
            version_label TEXT NOT NULL CHECK (length(trim(version_label)) > 0),
            internal_version TEXT,
            release_date TEXT,
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT,
            confidence TEXT NOT NULL CHECK (confidence IN ({_SDK_CONFIDENCE_VALUES})),
            notes TEXT,
            UNIQUE (release_train, component)
        )
        """,
        f"""
        CREATE TABLE api_entries (
            id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL CHECK (length(trim(symbol)) > 0),
            kind TEXT NOT NULL CHECK (kind IN ({_API_KIND_VALUES})),
            area TEXT NOT NULL CHECK (length(trim(area)) > 0),
            status TEXT NOT NULL CHECK (status IN ({_API_STATUS_VALUES})),
            sdk_version_id TEXT REFERENCES sdk_versions(id) ON DELETE RESTRICT,
            source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT,
            confidence TEXT NOT NULL CHECK (confidence IN ({_SDK_CONFIDENCE_VALUES})),
            description TEXT,
            notes TEXT
        )
        """,
        "CREATE INDEX idx_sdk_versions_source ON sdk_versions(source_id)",
        "CREATE INDEX idx_api_entries_version ON api_entries(sdk_version_id)",
        "CREATE INDEX idx_api_entries_source ON api_entries(source_id)",
    ),
)

MIGRATIONS: tuple[Migration, ...] = (_MIGRATION_1, _MIGRATION_2)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def apply_migrations(conn: sqlite3.Connection) -> int:
    """Apply pending migrations and return how many ran.

    The connection must be in autocommit mode (isolation_level=None) so the
    explicit BEGIN/COMMIT below controls the transaction boundary.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    applied = {
        int(row[0]) for row in conn.execute("SELECT version FROM schema_migrations")
    }
    ran = 0
    for migration in MIGRATIONS:
        if migration.version in applied:
            continue
        conn.execute("BEGIN")
        try:
            for statement in migration.statements:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (migration.version, migration.name, _utc_now()),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        ran += 1
    return ran
