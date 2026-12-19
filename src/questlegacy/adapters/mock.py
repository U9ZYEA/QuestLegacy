"""In-memory mock adapters implementing the layer adapter interfaces.

Mock adapters read only a validated ``MockScenario``. They perform no network
I/O, contact no device, read or store no credentials, write nothing to the
evidence database, and tag every probe ``simulated``. A missing firmware or
application entry yields ``unknown`` state rather than an inferred result.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..errors import EvidenceViolation
from ..research.confidence import Layer
from .contracts import (
    INTERFACE_ACCOUNT_SESSION,
    INTERFACE_APP_BACKEND,
    INTERFACE_PLATFORM_SERVICE,
    INTERFACE_STORE_LAUNCHER,
    AdapterDescriptor,
    AdapterKind,
    BackendAuthProbe,
    BackendAuthState,
    CheckMechanism,
    EntitlementProbe,
    EntitlementState,
    InitState,
    LauncherSurface,
    LibraryProbe,
    LibraryState,
    PlatformInitProbe,
    ProbeProvenance,
    SessionProbe,
    SessionState,
)
from .interfaces import (
    AccountSessionAdapter,
    AppBackendAdapter,
    PlatformServiceAdapter,
    StoreLauncherAdapter,
)
from .scenario import MockApplication, MockScenario

MOCK_SCENARIO_PROVENANCE = ProbeProvenance.SIMULATED

MOCK_LIMITATIONS = (
    (
        "All probe outputs come from a synthetic in-memory scenario tagged "
        "'simulated'; no headset, companion app, platform service, or operator "
        "backend was contacted."
    ),
    (
        "Mock probes use no network and store no credentials; probe models have no "
        "token, cookie, or key field."
    ),
    (
        "Simulated probe outcomes are not evidence and are never written to the "
        "evidence database or compatibility matrices."
    ),
    (
        "An 'unknown' probe state means the synthetic scenario did not specify that "
        "layer or target; it says nothing about real firmware or application behavior."
    ),
    (
        "No live adapter, device transport, authentication flow, or entitlement "
        "grant exists in this package."
    ),
)


def _require_scenario(scenario: object) -> MockScenario:
    if not isinstance(scenario, MockScenario):
        raise EvidenceViolation(
            f"mock adapter requires a MockScenario, got {type(scenario).__name__}"
        )
    return scenario


class MockAccountSession(AccountSessionAdapter):
    """Scripted device account session probe."""

    def __init__(self, scenario: MockScenario) -> None:
        self._scenario = _require_scenario(scenario)

    @property
    def descriptor(self) -> AdapterDescriptor:
        return AdapterDescriptor(
            adapter_id="mock-account-session",
            interface=INTERFACE_ACCOUNT_SESSION,
            kind=AdapterKind.MOCK,
            layer=Layer.DEVICE_SESSION,
            network_access=False,
            credential_storage=False,
            notes=(
                "Reports scripted session presence from a synthetic scenario; "
                "never reads or returns token material."
            ),
        )

    def probe_session(self, firmware_id: str) -> SessionProbe:
        if firmware_id != self._scenario.firmware_id:
            notes = (
                f"Synthetic scenario {self._scenario.scenario_id} targets firmware "
                f"{self._scenario.firmware_id!r}, not {firmware_id!r}; state stays unknown."
            )
            state = SessionState.UNKNOWN
        else:
            notes = (
                f"Synthetic scenario {self._scenario.scenario_id}; no headset "
                "contacted and no credential material read."
            )
            state = self._scenario.account_session
        return SessionProbe(
            firmware_id=firmware_id,
            state=state,
            provenance=MOCK_SCENARIO_PROVENANCE,
            notes=notes,
        )


class MockPlatformService(PlatformServiceAdapter):
    """Scripted platform initialization and entitlement probes."""

    def __init__(self, scenario: MockScenario) -> None:
        self._scenario = _require_scenario(scenario)

    @property
    def descriptor(self) -> AdapterDescriptor:
        return AdapterDescriptor(
            adapter_id="mock-platform-service",
            interface=INTERFACE_PLATFORM_SERVICE,
            kind=AdapterKind.MOCK,
            layer=None,
            network_access=False,
            credential_storage=False,
            notes=(
                "Scripts platform_init and entitlement layer outcomes from a "
                "synthetic scenario; makes no network or device calls."
            ),
        )

    def _application(
        self, firmware_id: str, app_id: str
    ) -> tuple[MockApplication | None, str]:
        if firmware_id != self._scenario.firmware_id:
            return None, (
                f"Synthetic scenario {self._scenario.scenario_id} targets firmware "
                f"{self._scenario.firmware_id!r}, not {firmware_id!r}; state stays unknown."
            )
        for entry in self._scenario.applications:
            if entry.app_id == app_id:
                suffix = f" Row note: {entry.notes}" if entry.notes is not None else ""
                return entry, (
                    f"Synthetic scenario {self._scenario.scenario_id}; "
                    f"no device or network call made.{suffix}"
                )
        return None, (
            f"Application {app_id!r} is not present in synthetic scenario "
            f"{self._scenario.scenario_id}; state stays unknown."
        )

    def initialize(self, firmware_id: str, app_id: str) -> PlatformInitProbe:
        application, notes = self._application(firmware_id, app_id)
        if application is None:
            state = InitState.UNKNOWN
            message_error: bool | None = None
        else:
            state = application.init_state
            if state is InitState.INITIALIZED:
                message_error = False
                notes = (
                    "Simulated ovrMessage_PlatformInitializeAndroidAsynchronous "
                    f"shape with is_error=False. {notes}"
                )
            elif state is InitState.FAILED:
                message_error = True
                notes = (
                    "Simulated platform initialization failure shape with "
                    f"is_error=True. {notes}"
                )
            else:
                message_error = None
        return PlatformInitProbe(
            firmware_id=firmware_id,
            app_id=app_id,
            state=state,
            message_error=message_error,
            provenance=MOCK_SCENARIO_PROVENANCE,
            notes=notes,
        )

    def check_entitlement(self, firmware_id: str, app_id: str) -> EntitlementProbe:
        application, notes = self._application(firmware_id, app_id)
        if application is None:
            state = EntitlementState.UNKNOWN
            mechanism = CheckMechanism.UNKNOWN
            notes = f"{notes} No entitlement outcome is inferred."
        else:
            state = application.entitlement_state
            mechanism = application.mechanism
            notes = f"{notes} Simulated entitlement probe; no network call made."
        return EntitlementProbe(
            firmware_id=firmware_id,
            app_id=app_id,
            state=state,
            mechanism=mechanism,
            network_used=False,
            provenance=MOCK_SCENARIO_PROVENANCE,
            notes=notes,
        )


class MockStoreLauncher(StoreLauncherAdapter):
    """Scripted library/launcher visibility probe."""

    def __init__(self, scenario: MockScenario) -> None:
        self._scenario = _require_scenario(scenario)

    @property
    def descriptor(self) -> AdapterDescriptor:
        return AdapterDescriptor(
            adapter_id="mock-store-launcher",
            interface=INTERFACE_STORE_LAUNCHER,
            kind=AdapterKind.MOCK,
            layer=Layer.STORE_UI,
            network_access=False,
            credential_storage=False,
            notes=(
                "Scripts library visibility and launcher surface from a "
                "synthetic scenario; no UI is inspected."
            ),
        )

    def probe_library(self, firmware_id: str, app_id: str) -> LibraryProbe:
        if firmware_id != self._scenario.firmware_id:
            return LibraryProbe(
                firmware_id=firmware_id,
                app_id=app_id,
                state=LibraryState.UNKNOWN,
                launcher=LauncherSurface.UNKNOWN,
                provenance=MOCK_SCENARIO_PROVENANCE,
                notes=(
                    f"Synthetic scenario {self._scenario.scenario_id} targets firmware "
                    f"{self._scenario.firmware_id!r}, not {firmware_id!r}; state stays unknown."
                ),
            )
        for entry in self._scenario.applications:
            if entry.app_id == app_id:
                suffix = f" Row note: {entry.notes}" if entry.notes is not None else ""
                return LibraryProbe(
                    firmware_id=firmware_id,
                    app_id=app_id,
                    state=entry.library_state,
                    launcher=entry.launcher,
                    provenance=MOCK_SCENARIO_PROVENANCE,
                    notes=(
                        f"Synthetic scenario {self._scenario.scenario_id}; "
                        f"no launcher or store surface inspected.{suffix}"
                    ),
                )
        return LibraryProbe(
            firmware_id=firmware_id,
            app_id=app_id,
            state=LibraryState.UNKNOWN,
            launcher=LauncherSurface.UNKNOWN,
            provenance=MOCK_SCENARIO_PROVENANCE,
            notes=(
                f"Application {app_id!r} is not present in synthetic scenario "
                f"{self._scenario.scenario_id}; state stays unknown."
            ),
        )


class MockAppBackend(AppBackendAdapter):
    """Scripted game-specific backend authentication probe."""

    def __init__(self, scenario: MockScenario) -> None:
        self._scenario = _require_scenario(scenario)

    @property
    def descriptor(self) -> AdapterDescriptor:
        return AdapterDescriptor(
            adapter_id="mock-app-backend",
            interface=INTERFACE_APP_BACKEND,
            kind=AdapterKind.MOCK,
            layer=Layer.APP_BACKEND,
            network_access=False,
            credential_storage=False,
            notes=(
                "Scripts backend authentication outcome category from a "
                "synthetic scenario; carries no session or credential reference."
            ),
        )

    def probe_backend_auth(self, firmware_id: str, app_id: str) -> BackendAuthProbe:
        if firmware_id != self._scenario.firmware_id:
            return BackendAuthProbe(
                firmware_id=firmware_id,
                app_id=app_id,
                state=BackendAuthState.UNKNOWN,
                provenance=MOCK_SCENARIO_PROVENANCE,
                notes=(
                    f"Synthetic scenario {self._scenario.scenario_id} targets firmware "
                    f"{self._scenario.firmware_id!r}, not {firmware_id!r}; state stays unknown."
                ),
            )
        for entry in self._scenario.applications:
            if entry.app_id == app_id:
                suffix = f" Row note: {entry.notes}" if entry.notes is not None else ""
                return BackendAuthProbe(
                    firmware_id=firmware_id,
                    app_id=app_id,
                    state=entry.backend_auth_state,
                    provenance=MOCK_SCENARIO_PROVENANCE,
                    notes=(
                        f"Synthetic scenario {self._scenario.scenario_id}; "
                        f"no backend contacted.{suffix}"
                    ),
                )
        return BackendAuthProbe(
            firmware_id=firmware_id,
            app_id=app_id,
            state=BackendAuthState.UNKNOWN,
            provenance=MOCK_SCENARIO_PROVENANCE,
            notes=(
                f"Application {app_id!r} is not present in synthetic scenario "
                f"{self._scenario.scenario_id}; state stays unknown."
            ),
        )


@dataclass(frozen=True, slots=True)
class MockAdapterSet:
    account_session: AccountSessionAdapter
    platform_service: PlatformServiceAdapter
    store_launcher: StoreLauncherAdapter
    app_backend: AppBackendAdapter

    @property
    def adapters(
        self,
    ) -> tuple[
        AccountSessionAdapter,
        PlatformServiceAdapter,
        StoreLauncherAdapter,
        AppBackendAdapter,
    ]:
        return (
            self.account_session,
            self.platform_service,
            self.store_launcher,
            self.app_backend,
        )


def build_mock_adapters(scenario: MockScenario) -> MockAdapterSet:
    checked = _require_scenario(scenario)
    return MockAdapterSet(
        account_session=MockAccountSession(checked),
        platform_service=MockPlatformService(checked),
        store_launcher=MockStoreLauncher(checked),
        app_backend=MockAppBackend(checked),
    )


@dataclass(frozen=True, slots=True)
class MockApplicationProbe:
    app_id: str
    package_name: str
    platform_init: PlatformInitProbe
    entitlement: EntitlementProbe
    library: LibraryProbe
    backend_auth: BackendAuthProbe


@dataclass(frozen=True, slots=True)
class MockProbeReport:
    schema_version: str
    scenario_id: str
    description: str
    firmware_id: str
    synthetic: bool
    provenance: ProbeProvenance
    session: SessionProbe
    applications: tuple[MockApplicationProbe, ...]
    limitations: tuple[str, ...]


def run_mock_scenario(scenario: MockScenario) -> MockProbeReport:
    checked = _require_scenario(scenario)
    adapters = build_mock_adapters(checked)
    session = adapters.account_session.probe_session(checked.firmware_id)
    applications = tuple(
        MockApplicationProbe(
            app_id=entry.app_id,
            package_name=entry.package_name,
            platform_init=adapters.platform_service.initialize(
                checked.firmware_id, entry.app_id
            ),
            entitlement=adapters.platform_service.check_entitlement(
                checked.firmware_id, entry.app_id
            ),
            library=adapters.store_launcher.probe_library(
                checked.firmware_id, entry.app_id
            ),
            backend_auth=adapters.app_backend.probe_backend_auth(
                checked.firmware_id, entry.app_id
            ),
        )
        for entry in checked.applications
    )
    return MockProbeReport(
        schema_version="1",
        scenario_id=checked.scenario_id,
        description=checked.description,
        firmware_id=checked.firmware_id,
        synthetic=True,
        provenance=MOCK_SCENARIO_PROVENANCE,
        session=session,
        applications=applications,
        limitations=MOCK_LIMITATIONS,
    )
