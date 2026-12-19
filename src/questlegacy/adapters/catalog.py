"""Catalog of adapter interfaces, shipped mock adapters, and integration rules.

The catalog is static metadata: interface descriptions, the mock adapters that
ship today, and the requirements an operator must satisfy before any live
integration adapter can be written. Rendering it never touches a device,
network, or evidence store.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..research.confidence import Layer
from .contracts import (
    INTERFACE_ACCOUNT_SESSION,
    INTERFACE_APP_BACKEND,
    INTERFACE_PLATFORM_SERVICE,
    INTERFACE_STORE_LAUNCHER,
    AdapterDescriptor,
    AdapterKind,
)

ADAPTER_CATALOG_SCHEMA_VERSION = "1"


@dataclass(frozen=True, slots=True)
class MethodSpec:
    signature: str
    description: str


@dataclass(frozen=True, slots=True)
class InterfaceSpec:
    interface: str
    layers: tuple[Layer, ...]
    purpose: str
    methods: tuple[MethodSpec, ...]
    guarantees: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IntegrationRequirement:
    code: str
    title: str
    detail: str


@dataclass(frozen=True, slots=True)
class AdapterCatalog:
    schema_version: str
    interfaces: tuple[InterfaceSpec, ...]
    shipped_adapters: tuple[AdapterDescriptor, ...]
    integration_requirements: tuple[IntegrationRequirement, ...]
    guarantees: tuple[str, ...]
    limitations: tuple[str, ...]


INTERFACE_SPECS: tuple[InterfaceSpec, ...] = (
    InterfaceSpec(
        interface=INTERFACE_ACCOUNT_SESSION,
        layers=(Layer.DEVICE_SESSION,),
        purpose=(
            "Read whether a provisioned device account session exists for a "
            "firmware. Never reads, returns, or stores tokens, cookies, "
            "DeviceKeys, or account maps."
        ),
        methods=(
            MethodSpec(
                signature="probe_session(firmware_id) -> SessionProbe",
                description=(
                    "Report account session state: present, absent, or unknown."
                ),
            ),
        ),
        guarantees=(
            "Probe models contain no credential field.",
            "Does not provision, refresh, or modify account state.",
        ),
    ),
    InterfaceSpec(
        interface=INTERFACE_PLATFORM_SERVICE,
        layers=(Layer.PLATFORM_INIT, Layer.ENTITLEMENT),
        purpose=(
            "Read platform SDK initialization state and the entitlement check "
            "outcome. Keeps platform_init and entitlement separate."
        ),
        methods=(
            MethodSpec(
                signature="initialize(firmware_id, app_id) -> PlatformInitProbe",
                description=(
                    "Report initialized, failed, or unknown with the "
                    "ovr_Message_IsError flag where resolved."
                ),
            ),
            MethodSpec(
                signature=(
                    "check_entitlement(firmware_id, app_id) -> EntitlementProbe"
                ),
                description=(
                    "Report entitled, not_entitled, or unknown and whether the "
                    "probe used the documented client-local or server-to-server "
                    "mechanism."
                ),
            ),
        ),
        guarantees=(
            "Read-only: never grants, forges, or edits an entitlement.",
            "Probe records network_used so simulated and live paths stay distinct.",
        ),
    ),
    InterfaceSpec(
        interface=INTERFACE_STORE_LAUNCHER,
        layers=(Layer.STORE_UI,),
        purpose=(
            "Read library/launcher visibility for an application and which "
            "launcher surface is in use, supporting the meta-less axis from "
            "the Phase 0 report."
        ),
        methods=(
            MethodSpec(
                signature="probe_library(firmware_id, app_id) -> LibraryProbe",
                description=(
                    "Report visible, hidden, or unknown and the launcher surface: "
                    "stock, third_party, or unknown."
                ),
            ),
        ),
        guarantees=(
            "Read-only: never installs, hides, launches, or lists real packages.",
            "Visibility stays independent from direct-launch layers.",
        ),
    ),
    InterfaceSpec(
        interface=INTERFACE_APP_BACKEND,
        layers=(Layer.APP_BACKEND,),
        purpose=(
            "Read game-specific backend authentication state as an outcome "
            "category only, never as a session object or credential reference."
        ),
        methods=(
            MethodSpec(
                signature=(
                    "probe_backend_auth(firmware_id, app_id) -> BackendAuthProbe"
                ),
                description=(
                    "Report authenticated, unauthenticated, or unknown for an "
                    "operator-provided test account."
                ),
            ),
        ),
        guarantees=(
            (
                "Reports an outcome category only; no bearer token, session, or "
                "credential reference is modeled."
            ),
            "Never creates accounts or logs in on the user's behalf.",
        ),
    ),
)

MOCK_ADAPTER_DESCRIPTORS: tuple[AdapterDescriptor, ...] = (
    AdapterDescriptor(
        adapter_id="mock-account-session",
        interface=INTERFACE_ACCOUNT_SESSION,
        kind=AdapterKind.MOCK,
        layer=Layer.DEVICE_SESSION,
        network_access=False,
        credential_storage=False,
        notes=(
            "In-memory synthetic scenario reader; no device transport and no "
            "credential fields."
        ),
    ),
    AdapterDescriptor(
        adapter_id="mock-platform-service",
        interface=INTERFACE_PLATFORM_SERVICE,
        kind=AdapterKind.MOCK,
        layer=Layer.PLATFORM_INIT,
        network_access=False,
        credential_storage=False,
        notes=(
            "In-memory synthetic scenario reader for platform_init and "
            "entitlement probes; no service call."
        ),
    ),
    AdapterDescriptor(
        adapter_id="mock-store-launcher",
        interface=INTERFACE_STORE_LAUNCHER,
        kind=AdapterKind.MOCK,
        layer=Layer.STORE_UI,
        network_access=False,
        credential_storage=False,
        notes=(
            "In-memory synthetic scenario reader for library visibility and "
            "launcher surface; no UI inspection."
        ),
    ),
    AdapterDescriptor(
        adapter_id="mock-app-backend",
        interface=INTERFACE_APP_BACKEND,
        kind=AdapterKind.MOCK,
        layer=Layer.APP_BACKEND,
        network_access=False,
        credential_storage=False,
        notes=(
            "In-memory synthetic scenario reader for backend auth outcome; no "
            "backend call."
        ),
    ),
)

INTEGRATION_REQUIREMENTS: tuple[IntegrationRequirement, ...] = (
    IntegrationRequirement(
        code="IR-01",
        title="Written authorization",
        detail=(
            "A live adapter may be used only under written authorization from "
            "the headset/account owner and, where applicable, the operator of "
            "any service being tested, explicitly permitting preservation "
            "research. Record the authorization scope before any probe runs."
        ),
    ),
    IntegrationRequirement(
        code="IR-02",
        title="Operator-issued test identities",
        detail=(
            "Use only test accounts and test app IDs issued by the operator "
            "for this work. Do not use a personal, shared, or third-party "
            "account, and do not create accounts on the user's behalf."
        ),
    ),
    IntegrationRequirement(
        code="IR-03",
        title="No credential storage",
        detail=(
            "A live adapter must never receive, log, return, or persist raw "
            "tokens, cookies, DeviceKeys, passwords, or MetaProfileGenericAuthMap "
            "contents. Where a live check needs session context, the operator "
            "supplies a broker or capability handle outside the adapter model; "
            "the probe models in this package still carry no credential field."
        ),
    ),
    IntegrationRequirement(
        code="IR-04",
        title="Read-only probes, no grants",
        detail=(
            "Adapters probe existing state only. They never mint sessions, "
            "grant or alter entitlements, modify firmware, skip NUX, or change "
            "launcher/library state."
        ),
    ),
    IntegrationRequirement(
        code="IR-05",
        title="Isolated transport and rate limits",
        detail=(
            "Run against an isolated headset and test network segment with "
            "explicit timeouts, bounded retries, and a per-run request ceiling. "
            "No live adapter may run implicitly from analysis, reporting, or "
            "seed/import commands."
        ),
    ),
    IntegrationRequirement(
        code="IR-06",
        title="Teardown and revocation",
        detail=(
            "Document how to stop the adapter, detach the transport, restore "
            "headset state, and revoke or expire any test credentials the "
            "operator issued. A failed run must leave no listener or driver "
            "behind."
        ),
    ),
    IntegrationRequirement(
        code="IR-07",
        title="Evidence ingestion stays separate",
        detail=(
            "Live probe output is not evidence by itself. A reviewer converts "
            "it into observation rows only with a registered source, layer, "
            "test date, reproduction status, and confidence. Simulated probe "
            "results must never be ingestible as observed observations or "
            "confirmed results."
        ),
    ),
    IntegrationRequirement(
        code="IR-08",
        title="Layer separation",
        detail=(
            "Keep device_session, platform_init, entitlement, app_backend, and "
            "store_ui outcomes as separate probe results. Never merge them into "
            "one pass/fail claim or infer one layer from another."
        ),
    ),
    IntegrationRequirement(
        code="IR-09",
        title="Human review and reporting",
        detail=(
            "Every live run requires a named reviewer, a summary of what was "
            "contacted, what was observed, and what stayed unknown. Report "
            "redaction still applies; any credential-shaped value blocks output."
        ),
    ),
)

CATALOG_GUARANTEES: tuple[str, ...] = (
    (
        "Only mock adapters ship in this repository; no live network, BLE, ADB, "
        "device, or platform-service adapter exists."
    ),
    (
        "Layer outcomes stay separate; probe result enums are distinct from the "
        "evidence Result vocabulary and cannot emit confirmed compatibility results."
    ),
    "Probe models contain no token, cookie, DeviceKey, password, or account-map field.",
    (
        "Mock adapters are in-memory, offline, credential-free, and tag every probe "
        "'simulated'."
    ),
    (
        "Adapter output is never written to the evidence database or compatibility "
        "matrices automatically."
    ),
)

CATALOG_LIMITATIONS: tuple[str, ...] = (
    (
        "No live adapter implementation is included and none is planned without a "
        "documented written authorization from the relevant operator."
    ),
    (
        "Mock scenarios describe scripted synthetic outcomes; they are not headset "
        "observations and do not establish firmware or application behavior."
    ),
    (
        "The interfaces cover the runtime layers and library surface named in the "
        "Phase 0 report; hardware, kernel, and firmware modification are out of scope."
    ),
    (
        "Adding a live adapter requires the IR-01 through IR-09 requirements and a "
        "separate review; nothing in the mock layer grants those permissions."
    ),
)


def build_adapter_catalog() -> AdapterCatalog:
    return AdapterCatalog(
        schema_version=ADAPTER_CATALOG_SCHEMA_VERSION,
        interfaces=INTERFACE_SPECS,
        shipped_adapters=MOCK_ADAPTER_DESCRIPTORS,
        integration_requirements=INTEGRATION_REQUIREMENTS,
        guarantees=CATALOG_GUARANTEES,
        limitations=CATALOG_LIMITATIONS,
    )
