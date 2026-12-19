from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import pytest

from questlegacy import adapters
from questlegacy.adapters import (
    AdapterKind,
    BackendAuthState,
    CheckMechanism,
    EntitlementState,
    InitState,
    LauncherSurface,
    LibraryState,
    MockApplication,
    MockScenario,
    ProbeProvenance,
    SessionState,
    build_adapter_catalog,
    build_mock_adapters,
    render_catalog_json,
    render_catalog_markdown,
    render_mock_probe_json,
    render_mock_probe_markdown,
    run_mock_scenario,
)
from questlegacy.errors import EvidenceViolation
from questlegacy.protocols.redaction import has_sensitive
from questlegacy.research.confidence import Layer, Result

PACKAGE_DIR = Path(__file__).resolve().parents[2] / "src" / "questlegacy" / "adapters"


def test_mock_descriptors_are_offline_and_credential_free() -> None:
    scenario = adapters.default_synthetic_scenario()
    mock_set = build_mock_adapters(scenario)
    for adapter in mock_set.adapters:
        descriptor = adapter.descriptor
        assert descriptor.kind is AdapterKind.MOCK
        assert descriptor.network_access is False
        assert descriptor.credential_storage is False
        assert descriptor.interface in {
            spec.interface for spec in build_adapter_catalog().interfaces
        }


def test_run_default_scenario_is_deterministic_and_simulated() -> None:
    scenario = adapters.default_synthetic_scenario()
    first = run_mock_scenario(scenario)
    second = run_mock_scenario(scenario)
    assert first == second
    assert first.schema_version == "1"
    assert first.scenario_id == "MOCK-V28-PROBE"
    assert first.synthetic is True
    assert first.provenance is ProbeProvenance.SIMULATED
    assert first.session.layer is Layer.DEVICE_SESSION
    assert first.session.state is SessionState.PRESENT
    assert first.session.provenance is ProbeProvenance.SIMULATED

    probes = [first.session]
    for entry in first.applications:
        probes.extend(
            [
                entry.platform_init,
                entry.entitlement,
                entry.library,
                entry.backend_auth,
            ]
        )
    assert all(probe.provenance is ProbeProvenance.SIMULATED for probe in probes)
    assert all(probe.layer is not Layer.SYSTEM for probe in probes)
    assert {probe.layer for probe in probes if hasattr(probe, "layer")} >= {
        Layer.DEVICE_SESSION,
        Layer.PLATFORM_INIT,
        Layer.ENTITLEMENT,
        Layer.STORE_UI,
        Layer.APP_BACKEND,
    }
    assert all(getattr(probe, "network_used", False) is False for probe in probes)

    populated, unprobed = first.applications
    assert populated.app_id == "A-MOCK-001"
    assert populated.platform_init.state is InitState.INITIALIZED
    assert populated.platform_init.message_error is False
    assert populated.entitlement.state is EntitlementState.ENTITLED
    assert populated.entitlement.mechanism is CheckMechanism.CLIENT_LOCAL
    assert populated.entitlement.network_used is False
    assert populated.library.state is LibraryState.VISIBLE
    assert populated.library.launcher is LauncherSurface.STOCK
    assert populated.backend_auth.state is BackendAuthState.AUTHENTICATED

    assert unprobed.app_id == "A-MOCK-002"
    assert unprobed.platform_init.state is InitState.UNKNOWN
    assert unprobed.platform_init.message_error is None
    assert unprobed.entitlement.state is EntitlementState.UNKNOWN
    assert unprobed.entitlement.mechanism is CheckMechanism.UNKNOWN
    assert unprobed.library.state is LibraryState.UNKNOWN
    assert unprobed.library.launcher is LauncherSurface.UNKNOWN
    assert unprobed.backend_auth.state is BackendAuthState.UNKNOWN

    values = {probe.provenance.value for probe in probes}
    assert values == {"simulated"}
    assert "confirmed_working" not in json.dumps(dataclasses.asdict(first), default=str)


def test_scripted_states_cover_negative_and_unknown_variants() -> None:
    scenario = MockScenario(
        scenario_id="MOCK-NEG-001",
        description="Mixed failure synthetic scenario.",
        firmware_id="v28",
        account_session=SessionState.ABSENT,
        applications=(
            MockApplication(
                app_id="A-FAIL",
                package_name="com.example.fail",
                init_state=InitState.FAILED,
                entitlement_state=EntitlementState.NOT_ENTITLED,
                mechanism=CheckMechanism.SERVER_S2S,
                library_state=LibraryState.HIDDEN,
                launcher=LauncherSurface.THIRD_PARTY,
                backend_auth_state=BackendAuthState.UNAUTHENTICATED,
            ),
        ),
    )
    report = run_mock_scenario(scenario)
    assert report.session.state is SessionState.ABSENT
    entry = report.applications[0]
    assert entry.platform_init.state is InitState.FAILED
    assert entry.platform_init.message_error is True
    assert entry.entitlement.state is EntitlementState.NOT_ENTITLED
    assert entry.entitlement.mechanism is CheckMechanism.SERVER_S2S
    assert entry.entitlement.network_used is False
    assert entry.library.state is LibraryState.HIDDEN
    assert entry.library.launcher is LauncherSurface.THIRD_PARTY
    assert entry.backend_auth.state is BackendAuthState.UNAUTHENTICATED
    for probe in (
        report.session,
        entry.platform_init,
        entry.entitlement,
        entry.library,
        entry.backend_auth,
    ):
        assert probe.provenance is ProbeProvenance.SIMULATED


def test_unknown_targets_default_to_unknown() -> None:
    scenario = adapters.default_synthetic_scenario()
    mock_set = build_mock_adapters(scenario)

    unknown_session = mock_set.account_session.probe_session("v99")
    assert unknown_session.state is SessionState.UNKNOWN
    assert unknown_session.provenance is ProbeProvenance.SIMULATED
    assert "v99" in unknown_session.notes

    for firmware, app_id in (("v28", "A-MISSING"), ("v99", "A-MOCK-001")):
        init = mock_set.platform_service.initialize(firmware, app_id)
        entitlement = mock_set.platform_service.check_entitlement(firmware, app_id)
        library = mock_set.store_launcher.probe_library(firmware, app_id)
        backend = mock_set.app_backend.probe_backend_auth(firmware, app_id)
        assert init.state is InitState.UNKNOWN
        assert init.message_error is None
        assert entitlement.state is EntitlementState.UNKNOWN
        assert entitlement.mechanism is CheckMechanism.UNKNOWN
        assert entitlement.network_used is False
        assert library.state is LibraryState.UNKNOWN
        assert library.launcher is LauncherSurface.UNKNOWN
        assert backend.state is BackendAuthState.UNKNOWN
        for probe in (init, entitlement, library, backend):
            assert probe.provenance is ProbeProvenance.SIMULATED
            assert probe.firmware_id == firmware
            assert probe.app_id == app_id


def test_mock_adapters_validate_scenario_argument() -> None:
    with pytest.raises(EvidenceViolation):
        build_mock_adapters("not a scenario")  # type: ignore[arg-type]
    with pytest.raises(EvidenceViolation):
        run_mock_scenario(None)  # type: ignore[arg-type]


def test_report_renderers_are_deterministic_and_clean() -> None:
    scenario = adapters.default_synthetic_scenario()
    report = run_mock_scenario(scenario)
    mock_json = render_mock_probe_json(report)
    mock_md = render_mock_probe_markdown(report)
    assert render_mock_probe_json(report) == mock_json
    assert render_mock_probe_markdown(report) == mock_md
    assert not has_sensitive(mock_json)
    assert not has_sensitive(mock_md)
    assert "confirmed_working" not in mock_json
    assert "confirmed_working" not in mock_md
    payload = json.loads(mock_json)
    assert payload["schema_version"] == "1"
    assert payload["provenance"] == "simulated"
    assert payload["synthetic"] is True
    assert "## Limitations" in mock_md
    assert "Provenance: `simulated`" in mock_md
    assert "## Layer detail" in mock_md
    assert "### A-MOCK-001 (com.example.mock.game)" in mock_md
    assert "is_error=False" in mock_md
    assert "network_used=no" in mock_md


def test_empty_scenario_markdown() -> None:
    scenario = MockScenario(
        scenario_id="MOCK-EMPTY-001",
        description="Empty synthetic scenario.",
        firmware_id="v28",
        applications=(),
    )
    md = render_mock_probe_markdown(run_mock_scenario(scenario))
    assert "(no applications in scenario)" in md
    assert "## Layer detail" not in md
    assert "simulated" in md


def test_catalog_contents_and_rendering() -> None:
    catalog = build_adapter_catalog()
    assert catalog.schema_version == "1"
    assert len(catalog.interfaces) == 4
    assert len(catalog.shipped_adapters) == 4
    assert len(catalog.integration_requirements) >= 9
    assert catalog.guarantees
    assert catalog.limitations
    assert all(
        adapter.kind is AdapterKind.MOCK
        and not adapter.network_access
        and not adapter.credential_storage
        for adapter in catalog.shipped_adapters
    )
    codes = [item.code for item in catalog.integration_requirements]
    assert codes == [f"IR-{index:02d}" for index in range(1, len(codes) + 1)]

    json_one = render_catalog_json(catalog)
    json_two = render_catalog_json(build_adapter_catalog())
    md_one = render_catalog_markdown(catalog)
    assert json_one == json_two
    assert md_one == render_catalog_markdown(build_adapter_catalog())
    assert not has_sensitive(json_one)
    assert not has_sensitive(md_one)
    payload = json.loads(json_one)
    assert payload["schema_version"] == "1"
    assert {item["interface"] for item in payload["interfaces"]} == {
        "account_session",
        "platform_service",
        "store_launcher",
        "app_backend",
    }
    assert "## Requirements for authorized integration testing" in md_one
    assert "IR-01" in md_one
    assert "## Limitations" in md_one
    assert "simulated" in md_one


def test_renderers_reject_credential_shaped_text() -> None:
    scenario = MockScenario(
        scenario_id="MOCK-LEAK-001",
        description="Synthetic scenario with a planted leak string.",
        firmware_id="v28",
        applications=(
            MockApplication(
                app_id="A-LEAK",
                package_name="com.example.leak",
                notes="oc_www_at=planted_cookie_value",
            ),
        ),
    )
    report = run_mock_scenario(scenario)
    with pytest.raises(EvidenceViolation):
        render_mock_probe_json(report)
    with pytest.raises(EvidenceViolation):
        render_mock_probe_markdown(report)


def test_adapters_package_has_no_network_or_database_imports() -> None:
    forbidden = re.compile(
        r"^\s*(?:import|from)\s+"
        r"(socket|ssl|http|urllib\.request|requests|httpx|aiohttp|paramiko|"
        r"sqlite3|subprocess|adb|bleak|asyncio)\b",
        re.MULTILINE,
    )
    sources = sorted(PACKAGE_DIR.glob("*.py"))
    assert sources
    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert not forbidden.search(text), source.name
    for member in Result:
        assert (
            member is not Result.CONFIRMED_WORKING
            or member.value == "confirmed_working"
        )
