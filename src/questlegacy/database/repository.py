"""SQLite repository for the QuestLegacy evidence store."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from ..errors import QuestLegacyError
from ..research.changelog import ChangelogEntry
from ..research.confidence import (
    Confidence,
    Layer,
    Reliability,
    ReproStatus,
    Result,
)
from ..research.observations import Observation
from ..research.sources import Source
from ..sdk.models import ApiEntry, ApiKind, ApiStatus, SdkVersion
from .migrations import apply_migrations
from .models import Application, Firmware, ServiceRecord

_TABLES = frozenset(
    {
        "sources",
        "firmware",
        "applications",
        "observations",
        "sdk_versions",
        "api_entries",
    }
)


class RepositoryError(QuestLegacyError):
    """A storage operation failed for a reason the caller can act on."""


class NotFoundError(RepositoryError):
    """The requested row or database does not exist."""


class ConflictError(RepositoryError):
    """A row with the same identifier already exists."""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def open_connection(path: str | Path) -> sqlite3.Connection:
    """Open a connection in autocommit mode with foreign keys enforced."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _raise_integrity(exc: sqlite3.IntegrityError, kind: str, ident: str) -> None:
    message = str(exc)
    if "UNIQUE constraint failed" in message or "PRIMARY KEY" in message:
        raise ConflictError(f"{kind} {ident!r} already exists") from exc
    raise RepositoryError(f"{kind} {ident!r}: {message}") from exc


def _source_from_row(row: sqlite3.Row) -> Source:
    return Source(
        id=row["id"],
        url=row["url"],
        title=row["title"],
        accessed_at=row["accessed_at"],
        publisher=row["publisher"],
        reliability=Reliability(row["reliability"]),
        archived_url=row["archived_url"],
        sha256=row["sha256"],
        notes=row["notes"],
    )


def _firmware_from_row(row: sqlite3.Row) -> Firmware:
    return Firmware(
        id=row["id"],
        version=row["version"],
        source_id=row["source_id"],
        confidence=Confidence(row["confidence"]),
        codename=row["codename"],
        runtime_version=row["runtime_version"],
        android_version=row["android_version"],
        build_fingerprint=row["build_fingerprint"],
        build_date=row["build_date"],
        notes=row["notes"],
    )


def _application_from_row(row: sqlite3.Row) -> Application:
    return Application(
        id=row["id"],
        package_name=row["package_name"],
        source_id=row["source_id"],
        confidence=Confidence(row["confidence"]),
        name=row["name"],
        version_name=row["version_name"],
        version_code=row["version_code"],
        release_date=row["release_date"],
        engine=row["engine"],
        engine_version=row["engine_version"],
        sdk_family=row["sdk_family"],
        sdk_version=row["sdk_version"],
        min_sdk=row["min_sdk"],
        target_sdk=row["target_sdk"],
        notes=row["notes"],
    )


def _sdk_version_from_row(row: sqlite3.Row) -> SdkVersion:
    return SdkVersion(
        id=row["id"],
        release_train=row["release_train"],
        component=row["component"],
        version_label=row["version_label"],
        internal_version=row["internal_version"],
        release_date=row["release_date"],
        source_id=row["source_id"],
        confidence=Confidence(row["confidence"]),
        notes=row["notes"],
    )


def _api_entry_from_row(row: sqlite3.Row) -> ApiEntry:
    return ApiEntry(
        id=row["id"],
        symbol=row["symbol"],
        kind=ApiKind(row["kind"]),
        area=row["area"],
        status=ApiStatus(row["status"]),
        sdk_version_id=row["sdk_version_id"],
        source_id=row["source_id"],
        confidence=Confidence(row["confidence"]),
        description=row["description"],
        notes=row["notes"],
    )


def _observation_from_row(row: sqlite3.Row) -> Observation:
    return Observation(
        id=row["id"],
        layer=Layer(row["layer"]),
        feature=row["feature"],
        result=Result(row["result"]),
        source_id=row["source_id"],
        repro_status=ReproStatus(row["repro_status"]),
        confidence=Confidence(row["confidence"]),
        app_id=row["app_id"],
        firmware_id=row["firmware_id"],
        test_date=row["test_date"],
        environment=row["environment"],
        notes=row["notes"],
    )


class QuestLegacyRepository:
    """Thin, explicit persistence layer. Validation lives in the models."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        apply_migrations(self._conn)

    @classmethod
    def open(cls, path: str | Path) -> QuestLegacyRepository:
        return cls(open_connection(path))

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # -- helpers ---------------------------------------------------------

    def _exists(self, table: str, ident: str) -> bool:
        if table not in _TABLES:
            raise RepositoryError(f"unknown table {table!r}")
        row = self._conn.execute(
            f"SELECT 1 FROM {table} WHERE id = ?", (ident,)
        ).fetchone()
        return row is not None

    def _require(self, table: str, ident: str | None, kind: str) -> None:
        if ident is None:
            return
        if not self._exists(table, ident):
            raise RepositoryError(f"unknown {kind} {ident!r}")

    # -- sources ---------------------------------------------------------

    def add_source(self, source: Source) -> None:
        try:
            self._conn.execute(
                """
                INSERT INTO sources
                    (id, url, title, publisher, accessed_at, reliability,
                     archived_url, sha256, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source.id,
                    source.url,
                    source.title,
                    source.publisher,
                    source.accessed_at,
                    source.reliability.value,
                    source.archived_url,
                    source.sha256,
                    source.notes,
                ),
            )
        except sqlite3.IntegrityError as exc:
            _raise_integrity(exc, "source", source.id)

    def get_source(self, source_id: str) -> Source | None:
        row = self._conn.execute(
            "SELECT * FROM sources WHERE id = ?", (source_id,)
        ).fetchone()
        return _source_from_row(row) if row else None

    def list_sources(self) -> list[Source]:
        rows = self._conn.execute("SELECT * FROM sources ORDER BY id").fetchall()
        return [_source_from_row(row) for row in rows]

    # -- firmware --------------------------------------------------------

    def add_firmware(self, firmware: Firmware) -> None:
        self._require("sources", firmware.source_id, "source")
        try:
            self._conn.execute(
                """
                INSERT INTO firmware
                    (id, codename, version, runtime_version, android_version,
                     build_fingerprint, build_date, source_id, confidence, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    firmware.id,
                    firmware.codename,
                    firmware.version,
                    firmware.runtime_version,
                    firmware.android_version,
                    firmware.build_fingerprint,
                    firmware.build_date,
                    firmware.source_id,
                    firmware.confidence.value,
                    firmware.notes,
                ),
            )
        except sqlite3.IntegrityError as exc:
            _raise_integrity(exc, "firmware", firmware.id)

    def get_firmware(self, firmware_id: str) -> Firmware | None:
        row = self._conn.execute(
            "SELECT * FROM firmware WHERE id = ?", (firmware_id,)
        ).fetchone()
        return _firmware_from_row(row) if row else None

    def list_firmware(self) -> list[Firmware]:
        rows = self._conn.execute("SELECT * FROM firmware ORDER BY id").fetchall()
        return [_firmware_from_row(row) for row in rows]

    # -- applications / services ----------------------------------------

    def add_application(self, application: Application) -> None:
        self._require("sources", application.source_id, "source")
        try:
            self._conn.execute(
                """
                INSERT INTO applications
                    (id, package_name, name, version_name, version_code, release_date,
                     engine, engine_version, sdk_family, sdk_version, min_sdk, target_sdk,
                     source_id, confidence, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    application.id,
                    application.package_name,
                    application.name,
                    application.version_name,
                    application.version_code,
                    application.release_date,
                    application.engine,
                    application.engine_version,
                    application.sdk_family,
                    application.sdk_version,
                    application.min_sdk,
                    application.target_sdk,
                    application.source_id,
                    application.confidence.value,
                    application.notes,
                ),
            )
        except sqlite3.IntegrityError as exc:
            _raise_integrity(exc, "application", application.id)

    def list_applications(self) -> list[Application]:
        rows = self._conn.execute("SELECT * FROM applications ORDER BY id").fetchall()
        return [_application_from_row(row) for row in rows]

    def get_application(self, application_id: str) -> Application | None:
        row = self._conn.execute(
            "SELECT * FROM applications WHERE id = ?", (application_id,)
        ).fetchone()
        return _application_from_row(row) if row else None

    def add_service(self, service: ServiceRecord) -> None:
        self._require("sources", service.source_id, "source")
        try:
            self._conn.execute(
                """
                INSERT INTO services
                    (id, category, api_version, availability, behavior,
                     verification_status, source_id, confidence, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    service.id,
                    service.category,
                    service.api_version,
                    service.availability,
                    service.behavior,
                    service.verification_status.value,
                    service.source_id,
                    service.confidence.value,
                    service.notes,
                ),
            )
        except sqlite3.IntegrityError as exc:
            _raise_integrity(exc, "service", service.id)

    # -- SDK registry ----------------------------------------------------

    def add_sdk_version(self, version: SdkVersion) -> None:
        self._require("sources", version.source_id, "source")
        try:
            self._conn.execute(
                """
                INSERT INTO sdk_versions
                    (id, release_train, component, version_label, internal_version,
                     release_date, source_id, confidence, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    version.id,
                    version.release_train,
                    version.component,
                    version.version_label,
                    version.internal_version,
                    version.release_date,
                    version.source_id,
                    version.confidence.value,
                    version.notes,
                ),
            )
        except sqlite3.IntegrityError as exc:
            _raise_integrity(exc, "sdk_version", version.id)

    def get_sdk_version(self, sdk_version_id: str) -> SdkVersion | None:
        row = self._conn.execute(
            "SELECT * FROM sdk_versions WHERE id = ?", (sdk_version_id,)
        ).fetchone()
        return _sdk_version_from_row(row) if row else None

    def list_sdk_versions(
        self, *, release_train: str | None = None
    ) -> list[SdkVersion]:
        if release_train is None:
            rows = self._conn.execute(
                "SELECT * FROM sdk_versions ORDER BY release_train, component, id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM sdk_versions WHERE release_train = ? "
                "ORDER BY component, id",
                (release_train,),
            ).fetchall()
        return [_sdk_version_from_row(row) for row in rows]

    def add_api_entry(self, entry: ApiEntry) -> None:
        self._require("sources", entry.source_id, "source")
        self._require("sdk_versions", entry.sdk_version_id, "sdk_version")
        try:
            self._conn.execute(
                """
                INSERT INTO api_entries
                    (id, symbol, kind, area, status, sdk_version_id, source_id,
                     confidence, description, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.id,
                    entry.symbol,
                    entry.kind.value,
                    entry.area,
                    entry.status.value,
                    entry.sdk_version_id,
                    entry.source_id,
                    entry.confidence.value,
                    entry.description,
                    entry.notes,
                ),
            )
        except sqlite3.IntegrityError as exc:
            _raise_integrity(exc, "api_entry", entry.id)

    def get_api_entry(self, api_entry_id: str) -> ApiEntry | None:
        row = self._conn.execute(
            "SELECT * FROM api_entries WHERE id = ?", (api_entry_id,)
        ).fetchone()
        return _api_entry_from_row(row) if row else None

    def list_api_entries(self, *, sdk_version_id: str | None = None) -> list[ApiEntry]:
        if sdk_version_id is None:
            rows = self._conn.execute(
                "SELECT * FROM api_entries ORDER BY symbol COLLATE NOCASE, kind, area, id"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM api_entries WHERE sdk_version_id = ? "
                "ORDER BY symbol COLLATE NOCASE, kind, area, id",
                (sdk_version_id,),
            ).fetchall()
        return [_api_entry_from_row(row) for row in rows]

    # -- observations ----------------------------------------------------

    def add_observation(self, observation: Observation) -> None:
        self._require("sources", observation.source_id, "source")
        self._require("firmware", observation.firmware_id, "firmware")
        self._require("applications", observation.app_id, "application")
        try:
            self._conn.execute(
                """
                INSERT INTO observations
                    (id, app_id, firmware_id, layer, feature, result, source_id,
                     test_date, environment, repro_status, confidence, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    observation.id,
                    observation.app_id,
                    observation.firmware_id,
                    observation.layer.value,
                    observation.feature,
                    observation.result.value,
                    observation.source_id,
                    observation.test_date,
                    observation.environment,
                    observation.repro_status.value,
                    observation.confidence.value,
                    observation.notes,
                ),
            )
        except sqlite3.IntegrityError as exc:
            _raise_integrity(exc, "observation", observation.id)

    def get_observation(self, observation_id: str) -> Observation | None:
        row = self._conn.execute(
            "SELECT * FROM observations WHERE id = ?", (observation_id,)
        ).fetchone()
        return _observation_from_row(row) if row else None

    def list_observations(
        self,
        *,
        layer: Layer | None = None,
        result: Result | None = None,
        confidence: Confidence | None = None,
        firmware_id: str | None = None,
        app_id: str | None = None,
    ) -> list[Observation]:
        clauses: list[str] = []
        params: list[str] = []
        if layer is not None:
            clauses.append("layer = ?")
            params.append(layer.value)
        if result is not None:
            clauses.append("result = ?")
            params.append(result.value)
        if confidence is not None:
            clauses.append("confidence = ?")
            params.append(confidence.value)
        if firmware_id is not None:
            clauses.append("firmware_id = ?")
            params.append(firmware_id)
        if app_id is not None:
            clauses.append("app_id = ?")
            params.append(app_id)
        sql = "SELECT * FROM observations"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id"
        rows = self._conn.execute(sql, params).fetchall()
        return [_observation_from_row(row) for row in rows]

    # -- changelog -------------------------------------------------------

    def log_change(self, summary: str, *, source_id: str | None = None) -> None:
        self._require("sources", source_id, "source")
        if not summary.strip():
            raise RepositoryError("changelog summary must not be empty")
        try:
            self._conn.execute(
                "INSERT INTO research_changes (changed_at, summary, source_id) VALUES (?, ?, ?)",
                (_utc_now(), summary, source_id),
            )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(str(exc)) from exc

    def list_changes(self, *, limit: int | None = None) -> list[ChangelogEntry]:
        sql = "SELECT id, changed_at, summary, source_id FROM research_changes ORDER BY id DESC"
        params: Sequence[object] = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (limit,)
        rows = self._conn.execute(sql, params).fetchall()
        return [
            ChangelogEntry(
                id=row["id"],
                changed_at=row["changed_at"],
                summary=row["summary"],
                source_id=row["source_id"],
            )
            for row in rows
        ]

    # -- reporting -------------------------------------------------------

    def stats(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for table in (
            "sources",
            "firmware",
            "applications",
            "services",
            "observations",
            "sdk_versions",
            "api_entries",
            "research_changes",
        ):
            row = self._conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
            counts[table] = int(row["n"])
        return counts
