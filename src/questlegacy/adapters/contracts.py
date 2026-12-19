"""Layer adapter contracts and probe result models.

These interfaces sit at the boundary between QuestLegacy and anything that
would touch a real headset, companion app, platform service, or operator
backend. Only mock adapters ship: they read a synthetic in-memory scenario and
never touch hardware, network, credentials, or the evidence database.

Every probe carries an explicit provenance tag. Mock adapters always tag their
outputs ``simulated``. Probe state vocabularies are separate from
``research.confidence.Result``: an adapter cannot return ``confirmed_working``,
and adapter output is never imported into the evidence store or compatibility
matrices.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..errors import EvidenceViolation
from ..research.confidence import Layer, parse_enum
from ..research.validation import require_id, require_text

INTERFACE_ACCOUNT_SESSION = "account_session"
INTERFACE_PLATFORM_SERVICE = "platform_service"
INTERFACE_STORE_LAUNCHER = "store_launcher"
INTERFACE_APP_BACKEND = "app_backend"


class ProbeProvenance(StrEnum):
    """Where a probe result came from.

    ``simulated`` is the only provenance any shipped adapter emits. ``observed``
    is reserved for a future live adapter running under written authorization;
    it still is not a ``confirmed_working`` evidence row until ingested through
    the normal observation rules.
    """

    SIMULATED = "simulated"
    OBSERVED = "observed"


class AdapterKind(StrEnum):
    MOCK = "mock"
    LIVE = "live"


class SessionState(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"
    UNKNOWN = "unknown"


class InitState(StrEnum):
    INITIALIZED = "initialized"
    FAILED = "failed"
    UNKNOWN = "unknown"


class EntitlementState(StrEnum):
    ENTITLED = "entitled"
    NOT_ENTITLED = "not_entitled"
    UNKNOWN = "unknown"


class CheckMechanism(StrEnum):
    CLIENT_LOCAL = "client_local"
    SERVER_S2S = "server_s2s"
    UNKNOWN = "unknown"


class LibraryState(StrEnum):
    VISIBLE = "visible"
    HIDDEN = "hidden"
    UNKNOWN = "unknown"


class LauncherSurface(StrEnum):
    STOCK = "stock"
    THIRD_PARTY = "third_party"
    UNKNOWN = "unknown"


class BackendAuthState(StrEnum):
    AUTHENTICATED = "authenticated"
    UNAUTHENTICATED = "unauthenticated"
    UNKNOWN = "unknown"


def _require_member(value: object, enum_cls: type[StrEnum], field: str) -> None:
    if not isinstance(value, enum_cls):
        raise EvidenceViolation(f"{field} must be a {enum_cls.__name__}: {value!r}")


def _require_bool(value: object, field: str) -> None:
    if not isinstance(value, bool):
        raise EvidenceViolation(f"{field} must be a boolean: {value!r}")


@dataclass(frozen=True, slots=True)
class SessionProbe:
    """Read-only view of the device account session layer.

    Deliberately has no token, cookie, DeviceKey, or account-map field: an
    adapter reports whether a session exists, never material from it.
    """

    firmware_id: str
    state: SessionState
    provenance: ProbeProvenance
    notes: str

    def __post_init__(self) -> None:
        require_id(self.firmware_id, "SessionProbe.firmware_id")
        _require_member(self.state, SessionState, "SessionProbe.state")
        _require_member(self.provenance, ProbeProvenance, "SessionProbe.provenance")
        require_text(self.notes, "SessionProbe.notes")

    @property
    def layer(self) -> Layer:
        return Layer.DEVICE_SESSION


@dataclass(frozen=True, slots=True)
class PlatformInitProbe:
    """Outcome of the platform SDK initialization message shape.

    ``message_error`` mirrors ``ovr_Message_IsError()``: ``False`` for an
    initialized message, ``True`` for a failed initialization, ``None`` when
    the state is unknown.
    """

    firmware_id: str
    app_id: str
    state: InitState
    message_error: bool | None
    provenance: ProbeProvenance
    notes: str

    def __post_init__(self) -> None:
        require_id(self.firmware_id, "PlatformInitProbe.firmware_id")
        require_id(self.app_id, "PlatformInitProbe.app_id")
        _require_member(self.state, InitState, "PlatformInitProbe.state")
        _require_member(
            self.provenance, ProbeProvenance, "PlatformInitProbe.provenance"
        )
        if self.state is InitState.INITIALIZED and self.message_error is not False:
            raise EvidenceViolation(
                "PlatformInitProbe.message_error must be False when initialized"
            )
        if self.state is InitState.FAILED and self.message_error is not True:
            raise EvidenceViolation(
                "PlatformInitProbe.message_error must be True when failed"
            )
        if self.state is InitState.UNKNOWN and self.message_error is not None:
            raise EvidenceViolation(
                "PlatformInitProbe.message_error must be None when unresolved"
            )
        require_text(self.notes, "PlatformInitProbe.notes")

    @property
    def layer(self) -> Layer:
        return Layer.PLATFORM_INIT


@dataclass(frozen=True, slots=True)
class EntitlementProbe:
    """Outcome of an entitlement check probe.

    ``network_used`` records whether the adapter actually performed network
    I/O. Simulated probes never do, even when ``mechanism`` is ``server_s2s``.
    """

    firmware_id: str
    app_id: str
    state: EntitlementState
    mechanism: CheckMechanism
    network_used: bool
    provenance: ProbeProvenance
    notes: str

    def __post_init__(self) -> None:
        require_id(self.firmware_id, "EntitlementProbe.firmware_id")
        require_id(self.app_id, "EntitlementProbe.app_id")
        _require_member(self.state, EntitlementState, "EntitlementProbe.state")
        _require_member(self.mechanism, CheckMechanism, "EntitlementProbe.mechanism")
        _require_bool(self.network_used, "EntitlementProbe.network_used")
        _require_member(self.provenance, ProbeProvenance, "EntitlementProbe.provenance")
        if self.provenance is ProbeProvenance.SIMULATED and self.network_used:
            raise EvidenceViolation(
                "simulated EntitlementProbe cannot report network_used=True"
            )
        require_text(self.notes, "EntitlementProbe.notes")

    @property
    def layer(self) -> Layer:
        return Layer.ENTITLEMENT


@dataclass(frozen=True, slots=True)
class LibraryProbe:
    """Read-only view of library/launcher visibility for an application."""

    firmware_id: str
    app_id: str
    state: LibraryState
    launcher: LauncherSurface
    provenance: ProbeProvenance
    notes: str

    def __post_init__(self) -> None:
        require_id(self.firmware_id, "LibraryProbe.firmware_id")
        require_id(self.app_id, "LibraryProbe.app_id")
        _require_member(self.state, LibraryState, "LibraryProbe.state")
        _require_member(self.launcher, LauncherSurface, "LibraryProbe.launcher")
        _require_member(self.provenance, ProbeProvenance, "LibraryProbe.provenance")
        require_text(self.notes, "LibraryProbe.notes")

    @property
    def layer(self) -> Layer:
        return Layer.STORE_UI


@dataclass(frozen=True, slots=True)
class BackendAuthProbe:
    """Read-only view of game-specific backend authentication state.

    The probe reports an outcome category only; no session object, bearer
    token, or credential reference is part of the model.
    """

    firmware_id: str
    app_id: str
    state: BackendAuthState
    provenance: ProbeProvenance
    notes: str

    def __post_init__(self) -> None:
        require_id(self.firmware_id, "BackendAuthProbe.firmware_id")
        require_id(self.app_id, "BackendAuthProbe.app_id")
        _require_member(self.state, BackendAuthState, "BackendAuthProbe.state")
        _require_member(self.provenance, ProbeProvenance, "BackendAuthProbe.provenance")
        require_text(self.notes, "BackendAuthProbe.notes")

    @property
    def layer(self) -> Layer:
        return Layer.APP_BACKEND


@dataclass(frozen=True, slots=True)
class AdapterDescriptor:
    """Static declaration of what an adapter is and what it is allowed to do."""

    adapter_id: str
    interface: str
    kind: AdapterKind
    layer: Layer | None
    network_access: bool
    credential_storage: bool
    notes: str

    def __post_init__(self) -> None:
        require_id(self.adapter_id, "AdapterDescriptor.adapter_id")
        require_id(self.interface, "AdapterDescriptor.interface")
        _require_member(self.kind, AdapterKind, "AdapterDescriptor.kind")
        if self.layer is not None:
            _require_member(self.layer, Layer, "AdapterDescriptor.layer")
        _require_bool(self.network_access, "AdapterDescriptor.network_access")
        _require_bool(self.credential_storage, "AdapterDescriptor.credential_storage")
        if self.kind is AdapterKind.MOCK and self.network_access:
            raise EvidenceViolation(
                "mock adapter descriptor cannot allow network access"
            )
        if self.kind is AdapterKind.MOCK and self.credential_storage:
            raise EvidenceViolation(
                "mock adapter descriptor cannot allow credential storage"
            )
        require_text(self.notes, "AdapterDescriptor.notes")


def parse_probe_state[E: StrEnum](enum_cls: type[E], value: object, field: str) -> E:
    """Parse a scenario state token into its probe enum member."""
    return parse_enum(enum_cls, value, field)
