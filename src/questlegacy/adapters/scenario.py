"""Synthetic scenario models for the in-memory mock adapters.

A scenario file is a credential-free JSON object describing scripted probe
outcomes for one firmware and zero or more applications. Every scenario must
declare ``synthetic: true``; the loader rejects credential-shaped material and
unknown fields so a scenario cannot quietly become a credential store or an
undocumented live capture.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ..errors import EvidenceViolation, MalformedInputError
from ..protocols.redaction import has_sensitive
from ..research.confidence import parse_enum
from ..research.validation import (
    check_fields,
    optional_text,
    require_id,
    require_text,
    required,
)
from .contracts import (
    BackendAuthState,
    CheckMechanism,
    EntitlementState,
    InitState,
    LauncherSurface,
    LibraryState,
    SessionState,
)

SCENARIO_SCHEMA_VERSION = "1"
MAX_SCENARIO_FILE_BYTES = 1_000_000

_APP_FIELDS = frozenset(
    {
        "app_id",
        "package_name",
        "sdk_version",
        "init_state",
        "entitlement_state",
        "mechanism",
        "library_state",
        "launcher",
        "backend_auth_state",
        "notes",
    }
)

_SCENARIO_FIELDS = frozenset(
    {
        "schema_version",
        "scenario_id",
        "description",
        "synthetic",
        "firmware_id",
        "account_session",
        "applications",
        "notes",
    }
)


@dataclass(frozen=True, slots=True)
class MockApplication:
    """Scripted layer states for one synthetic application entry."""

    app_id: str
    package_name: str
    sdk_version: str | None = None
    init_state: InitState = InitState.UNKNOWN
    entitlement_state: EntitlementState = EntitlementState.UNKNOWN
    mechanism: CheckMechanism = CheckMechanism.UNKNOWN
    library_state: LibraryState = LibraryState.UNKNOWN
    launcher: LauncherSurface = LauncherSurface.UNKNOWN
    backend_auth_state: BackendAuthState = BackendAuthState.UNKNOWN
    notes: str | None = None

    def __post_init__(self) -> None:
        require_id(self.app_id, "mock application.app_id")
        require_id(self.package_name, "mock application.package_name")
        optional_text(self.sdk_version, "mock application.sdk_version")
        optional_text(self.notes, "mock application.notes")
        for value, enum_cls, field in (
            (self.init_state, InitState, "init_state"),
            (self.entitlement_state, EntitlementState, "entitlement_state"),
            (self.mechanism, CheckMechanism, "mechanism"),
            (self.library_state, LibraryState, "library_state"),
            (self.launcher, LauncherSurface, "launcher"),
            (self.backend_auth_state, BackendAuthState, "backend_auth_state"),
        ):
            if not isinstance(value, enum_cls):
                raise EvidenceViolation(
                    f"mock application.{field} must be a {enum_cls.__name__}: {value!r}"
                )

    @classmethod
    def from_dict(
        cls, data: object, context: str = "mock application"
    ) -> MockApplication:
        fields = check_fields(data, _APP_FIELDS, context)
        app_id = require_id(required(fields, "app_id", context), f"{context}.app_id")
        package_name = require_id(
            required(fields, "package_name", context), f"{context}.package_name"
        )
        sdk_version = optional_text(fields.get("sdk_version"), f"{context}.sdk_version")
        notes = optional_text(fields.get("notes"), f"{context}.notes")
        return cls(
            app_id=app_id,
            package_name=package_name,
            sdk_version=sdk_version,
            init_state=parse_enum(
                InitState,
                fields.get("init_state", InitState.UNKNOWN.value),
                f"{context}.init_state",
            ),
            entitlement_state=parse_enum(
                EntitlementState,
                fields.get("entitlement_state", EntitlementState.UNKNOWN.value),
                f"{context}.entitlement_state",
            ),
            mechanism=parse_enum(
                CheckMechanism,
                fields.get("mechanism", CheckMechanism.UNKNOWN.value),
                f"{context}.mechanism",
            ),
            library_state=parse_enum(
                LibraryState,
                fields.get("library_state", LibraryState.UNKNOWN.value),
                f"{context}.library_state",
            ),
            launcher=parse_enum(
                LauncherSurface,
                fields.get("launcher", LauncherSurface.UNKNOWN.value),
                f"{context}.launcher",
            ),
            backend_auth_state=parse_enum(
                BackendAuthState,
                fields.get("backend_auth_state", BackendAuthState.UNKNOWN.value),
                f"{context}.backend_auth_state",
            ),
            notes=notes,
        )


@dataclass(frozen=True, slots=True)
class MockScenario:
    """A complete synthetic probe scenario."""

    scenario_id: str
    description: str
    firmware_id: str
    applications: tuple[MockApplication, ...]
    schema_version: str = SCENARIO_SCHEMA_VERSION
    synthetic: bool = True
    account_session: SessionState = SessionState.UNKNOWN
    notes: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version != SCENARIO_SCHEMA_VERSION:
            raise EvidenceViolation(
                f"mock scenario schema_version must be {SCENARIO_SCHEMA_VERSION!r}: "
                f"{self.schema_version!r}"
            )
        if self.synthetic is not True:
            raise EvidenceViolation(
                "mock scenario must declare synthetic: true; non-synthetic "
                "captures are not accepted by the mock adapter layer"
            )
        require_id(self.scenario_id, "mock scenario.scenario_id")
        require_text(self.description, "mock scenario.description")
        require_id(self.firmware_id, "mock scenario.firmware_id")
        optional_text(self.notes, "mock scenario.notes")
        if not isinstance(self.account_session, SessionState):
            raise EvidenceViolation(
                "mock scenario.account_session must be a SessionState: "
                f"{self.account_session!r}"
            )
        if not isinstance(self.applications, tuple) or not all(
            isinstance(entry, MockApplication) for entry in self.applications
        ):
            raise EvidenceViolation(
                "mock scenario.applications must be a tuple of MockApplication"
            )
        seen_ids: set[str] = set()
        seen_packages: set[str] = set()
        for entry in self.applications:
            if entry.app_id in seen_ids:
                raise EvidenceViolation(
                    f"mock scenario has duplicate application id {entry.app_id!r}"
                )
            if entry.package_name in seen_packages:
                raise EvidenceViolation(
                    f"mock scenario has duplicate package_name {entry.package_name!r}"
                )
            seen_ids.add(entry.app_id)
            seen_packages.add(entry.package_name)

    @classmethod
    def from_dict(cls, data: object, context: str = "mock scenario") -> MockScenario:
        fields = check_fields(data, _SCENARIO_FIELDS, context)
        try:
            serialized = json.dumps(data, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise MalformedInputError(
                f"{context}: not JSON-serializable: {exc}"
            ) from exc
        if has_sensitive(serialized):
            raise EvidenceViolation(
                f"{context}: scenario contains credential-shaped material; "
                "mock scenarios must be synthetic and credential-free"
            )

        schema_version = required(fields, "schema_version", context)
        if schema_version != SCENARIO_SCHEMA_VERSION:
            raise MalformedInputError(
                f"{context}: unsupported scenario schema_version "
                f"{schema_version!r}; expected {SCENARIO_SCHEMA_VERSION!r}"
            )
        synthetic = required(fields, "synthetic", context)
        if synthetic is not True:
            raise EvidenceViolation(
                f"{context}: synthetic must be true; mock scenarios are synthetic only"
            )
        scenario_id = require_id(
            required(fields, "scenario_id", context), f"{context}.scenario_id"
        )
        description = require_text(
            required(fields, "description", context), f"{context}.description"
        )
        firmware_id = require_id(
            required(fields, "firmware_id", context), f"{context}.firmware_id"
        )
        raw_session = fields.get("account_session", SessionState.UNKNOWN.value)
        account_session = parse_enum(
            SessionState, raw_session, f"{context}.account_session"
        )
        raw_apps = required(fields, "applications", context)
        if not isinstance(raw_apps, list):
            raise MalformedInputError(
                f"{context}.applications must be a list, got {type(raw_apps).__name__}"
            )
        applications = tuple(
            MockApplication.from_dict(item, f"{context}.applications[{index}]")
            for index, item in enumerate(raw_apps)
        )
        notes = optional_text(fields.get("notes"), f"{context}.notes")
        return cls(
            scenario_id=scenario_id,
            description=description,
            firmware_id=firmware_id,
            applications=applications,
            schema_version=SCENARIO_SCHEMA_VERSION,
            synthetic=True,
            account_session=account_session,
            notes=notes,
        )


_DEFAULT_SCENARIO_DATA: Mapping[str, object] = {
    "schema_version": "1",
    "scenario_id": "MOCK-V28-PROBE",
    "description": (
        "Synthetic mixed scenario for in-memory mock adapters; not headset evidence."
    ),
    "synthetic": True,
    "firmware_id": "v28",
    "account_session": "present",
    "applications": [
        {
            "app_id": "A-MOCK-001",
            "package_name": "com.example.mock.game",
            "sdk_version": "v28",
            "init_state": "initialized",
            "entitlement_state": "entitled",
            "mechanism": "client_local",
            "library_state": "visible",
            "launcher": "stock",
            "backend_auth_state": "authenticated",
            "notes": "Fully specified synthetic application row.",
        },
        {
            "app_id": "A-MOCK-002",
            "package_name": "com.example.mock.unprobed",
            "sdk_version": "v28",
            "notes": (
                "Layer states intentionally unset; every mock probe reports unknown."
            ),
        },
    ],
    "notes": (
        "Synthetic fixture only; no hardware, network, or credential material "
        "was involved."
    ),
}


def default_synthetic_scenario() -> MockScenario:
    """Return the built-in synthetic scenario used for smoke tests and CLI demos."""
    return MockScenario.from_dict(_DEFAULT_SCENARIO_DATA, "built-in mock scenario")


def load_mock_scenario(path: str | Path) -> MockScenario:
    """Read and validate a synthetic mock scenario JSON file."""
    scenario_path = Path(path)
    try:
        size = scenario_path.stat().st_size
    except OSError as exc:
        raise MalformedInputError(f"{scenario_path}: cannot stat file: {exc}") from exc
    if size > MAX_SCENARIO_FILE_BYTES:
        raise MalformedInputError(
            f"{scenario_path}: scenario file exceeds {MAX_SCENARIO_FILE_BYTES} bytes"
        )
    try:
        raw = scenario_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MalformedInputError(f"{scenario_path}: cannot read file: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MalformedInputError(f"{scenario_path}: invalid JSON: {exc}") from exc
    return MockScenario.from_dict(data, str(scenario_path))
