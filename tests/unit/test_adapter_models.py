from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from questlegacy import adapters
from questlegacy.adapters import (
    AccountSessionAdapter,
    AdapterDescriptor,
    AdapterKind,
    AppBackendAdapter,
    BackendAuthProbe,
    BackendAuthState,
    CheckMechanism,
    EntitlementProbe,
    EntitlementState,
    InitState,
    LauncherSurface,
    LibraryProbe,
    LibraryState,
    MockApplication,
    MockScenario,
    PlatformInitProbe,
    PlatformServiceAdapter,
    ProbeProvenance,
    SessionProbe,
    SessionState,
    StoreLauncherAdapter,
    parse_probe_state,
)
from questlegacy.errors import EvidenceViolation, MalformedInputError
from questlegacy.research.confidence import Layer, Result


def test_interfaces_are_abstract_and_cover_all_layers() -> None:
    for interface in (
        AccountSessionAdapter,
        PlatformServiceAdapter,
        StoreLauncherAdapter,
        AppBackendAdapter,
    ):
        with pytest.raises(TypeError):
            interface()  # type: ignore[abstract]
        assert interface.__abstractmethods__

    spec = adapters.build_adapter_catalog()
    covered = {layer for interface in spec.interfaces for layer in interface.layers}
    assert covered == {
        Layer.DEVICE_SESSION,
        Layer.PLATFORM_INIT,
        Layer.ENTITLEMENT,
        Layer.STORE_UI,
        Layer.APP_BACKEND,
    }


def test_probe_result_vocabularies_are_not_evidence_results() -> None:
    probe_enums = (
        SessionState,
        InitState,
        EntitlementState,
        CheckMechanism,
        LibraryState,
        LauncherSurface,
        BackendAuthState,
        ProbeProvenance,
    )
    evidence_only = {member.value for member in Result if member is not Result.UNKNOWN}
    for enum_cls in probe_enums:
        values = {member.value for member in enum_cls}
        assert not (values & evidence_only)
        assert "confirmed_working" not in values
        if enum_cls is not ProbeProvenance:
            assert "unknown" in values
    assert {member.value for member in Result} >= evidence_only


@pytest.mark.parametrize(
    ("probe", "layer", "field_names"),
    [
        (
            SessionProbe(
                firmware_id="v28",
                state=SessionState.PRESENT,
                provenance=ProbeProvenance.SIMULATED,
                notes="synthetic",
            ),
            Layer.DEVICE_SESSION,
            ("state", "provenance", "notes"),
        ),
        (
            PlatformInitProbe(
                firmware_id="v28",
                app_id="A-1",
                state=InitState.INITIALIZED,
                message_error=False,
                provenance=ProbeProvenance.SIMULATED,
                notes="synthetic",
            ),
            Layer.PLATFORM_INIT,
            ("state", "message_error", "provenance", "notes"),
        ),
        (
            EntitlementProbe(
                firmware_id="v28",
                app_id="A-1",
                state=EntitlementState.ENTITLED,
                mechanism=CheckMechanism.CLIENT_LOCAL,
                network_used=False,
                provenance=ProbeProvenance.SIMULATED,
                notes="synthetic",
            ),
            Layer.ENTITLEMENT,
            ("state", "mechanism", "network_used", "provenance", "notes"),
        ),
        (
            LibraryProbe(
                firmware_id="v28",
                app_id="A-1",
                state=LibraryState.HIDDEN,
                launcher=LauncherSurface.STOCK,
                provenance=ProbeProvenance.SIMULATED,
                notes="synthetic",
            ),
            Layer.STORE_UI,
            ("state", "launcher", "provenance", "notes"),
        ),
        (
            BackendAuthProbe(
                firmware_id="v28",
                app_id="A-1",
                state=BackendAuthState.UNAUTHENTICATED,
                provenance=ProbeProvenance.SIMULATED,
                notes="synthetic",
            ),
            Layer.APP_BACKEND,
            ("state", "provenance", "notes"),
        ),
    ],
)
def test_probe_models_carry_layer_and_no_credential_fields(
    probe: object, layer: Layer, field_names: tuple[str, ...]
) -> None:
    assert probe.layer is layer
    names = {field.name for field in dataclasses.fields(probe)}  # type: ignore[arg-type]
    assert not (
        names
        & {
            "token",
            "access_token",
            "refresh_token",
            "session_key",
            "device_key",
            "devicekey",
            "password",
            "cookie",
            "oc_www_at",
            "account_map",
            "authorization",
        }
    )
    assert set(field_names) <= names


def test_platform_init_message_error_invariant() -> None:
    with pytest.raises(EvidenceViolation):
        PlatformInitProbe(
            firmware_id="v28",
            app_id="A-1",
            state=InitState.INITIALIZED,
            message_error=True,
            provenance=ProbeProvenance.SIMULATED,
            notes="bad",
        )
    with pytest.raises(EvidenceViolation):
        PlatformInitProbe(
            firmware_id="v28",
            app_id="A-1",
            state=InitState.FAILED,
            message_error=False,
            provenance=ProbeProvenance.SIMULATED,
            notes="bad",
        )
    with pytest.raises(EvidenceViolation):
        PlatformInitProbe(
            firmware_id="v28",
            app_id="A-1",
            state=InitState.UNKNOWN,
            message_error=False,
            provenance=ProbeProvenance.SIMULATED,
            notes="bad",
        )
    unknown = PlatformInitProbe(
        firmware_id="v28",
        app_id="A-1",
        state=InitState.UNKNOWN,
        message_error=None,
        provenance=ProbeProvenance.SIMULATED,
        notes="unknown",
    )
    assert unknown.message_error is None


def test_simulated_probe_cannot_claim_network_use() -> None:
    with pytest.raises(EvidenceViolation):
        EntitlementProbe(
            firmware_id="v28",
            app_id="A-1",
            state=EntitlementState.ENTITLED,
            mechanism=CheckMechanism.SERVER_S2S,
            network_used=True,
            provenance=ProbeProvenance.SIMULATED,
            notes="contradiction",
        )
    server = EntitlementProbe(
        firmware_id="v28",
        app_id="A-1",
        state=EntitlementState.ENTITLED,
        mechanism=CheckMechanism.SERVER_S2S,
        network_used=False,
        provenance=ProbeProvenance.SIMULATED,
        notes="synthetic",
    )
    assert server.mechanism is CheckMechanism.SERVER_S2S
    assert server.network_used is False


def test_probe_model_rejects_bad_types_and_blank_text() -> None:
    with pytest.raises(EvidenceViolation):
        SessionProbe(
            firmware_id="bad id",
            state=SessionState.PRESENT,
            provenance=ProbeProvenance.SIMULATED,
            notes="x",
        )
    with pytest.raises(EvidenceViolation):
        SessionProbe(
            firmware_id="v28",
            state="present",  # type: ignore[arg-type]
            provenance=ProbeProvenance.SIMULATED,
            notes="x",
        )
    with pytest.raises(EvidenceViolation):
        SessionProbe(
            firmware_id="v28",
            state=SessionState.PRESENT,
            provenance="simulated",  # type: ignore[arg-type]
            notes="x",
        )
    with pytest.raises(EvidenceViolation):
        SessionProbe(
            firmware_id="v28",
            state=SessionState.PRESENT,
            provenance=ProbeProvenance.SIMULATED,
            notes="   ",
        )


def test_descriptor_rejects_mock_with_network_or_credentials() -> None:
    with pytest.raises(EvidenceViolation):
        AdapterDescriptor(
            adapter_id="mock-x",
            interface="account_session",
            kind=AdapterKind.MOCK,
            layer=Layer.DEVICE_SESSION,
            network_access=True,
            credential_storage=False,
            notes="bad",
        )
    with pytest.raises(EvidenceViolation):
        AdapterDescriptor(
            adapter_id="mock-x",
            interface="account_session",
            kind=AdapterKind.MOCK,
            layer=Layer.DEVICE_SESSION,
            network_access=False,
            credential_storage=True,
            notes="bad",
        )
    live_style = AdapterDescriptor(
        adapter_id="live-x",
        interface="account_session",
        kind=AdapterKind.LIVE,
        layer=None,
        network_access=True,
        credential_storage=False,
        notes="descriptive only; no live adapter ships",
    )
    assert live_style.network_access is True


def test_parse_probe_state_rejects_unknown_token() -> None:
    assert parse_probe_state(SessionState, "present", "state") is SessionState.PRESENT
    with pytest.raises(EvidenceViolation):
        parse_probe_state(SessionState, "confirmed_working", "state")


def test_default_scenario_is_synthetic_and_credential_free() -> None:
    scenario = adapters.default_synthetic_scenario()
    assert scenario.synthetic is True
    assert scenario.schema_version == "1"
    assert scenario.firmware_id == "v28"
    assert len(scenario.applications) == 2
    assert scenario.applications[0].init_state is InitState.INITIALIZED
    assert scenario.applications[0].entitlement_state is EntitlementState.ENTITLED
    assert scenario.applications[0].library_state is LibraryState.VISIBLE
    assert scenario.applications[0].backend_auth_state is BackendAuthState.AUTHENTICATED
    assert scenario.applications[1].init_state is InitState.UNKNOWN
    assert scenario.applications[1].entitlement_state is EntitlementState.UNKNOWN
    assert scenario.applications[1].library_state is LibraryState.UNKNOWN
    assert scenario.applications[1].backend_auth_state is BackendAuthState.UNKNOWN
    serialized = json.dumps(
        {
            "description": scenario.description,
            "notes": scenario.notes,
            "applications": [app.notes for app in scenario.applications],
        }
    )
    assert "simulated" not in serialized.lower() or "synthetic" in serialized.lower()
    assert adapters.default_synthetic_scenario() == scenario


def test_load_shipped_scenario_matches_default() -> None:
    fixture = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "mock_scenarios"
        / "synthetic_v28_probe.json"
    )
    loaded = adapters.load_mock_scenario(fixture)
    assert loaded == adapters.default_synthetic_scenario()


def _scenario_data(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "schema_version": "1",
        "scenario_id": "MOCK-TEST-001",
        "description": "Unit-test synthetic scenario.",
        "synthetic": True,
        "firmware_id": "v28",
        "account_session": "present",
        "applications": [],
    }
    data.update(overrides)
    return data


def test_scenario_requires_synthetic_flag() -> None:
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(_scenario_data(synthetic=False))
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(_scenario_data(synthetic="true"))
    missing = _scenario_data()
    del missing["synthetic"]
    with pytest.raises(MalformedInputError):
        MockScenario.from_dict(missing)


def test_scenario_rejects_wrong_schema_version() -> None:
    with pytest.raises(MalformedInputError):
        MockScenario.from_dict(_scenario_data(schema_version="2"))
    with pytest.raises(EvidenceViolation):
        MockScenario(
            scenario_id="MOCK-X",
            description="x",
            firmware_id="v28",
            applications=(),
            schema_version="2",
        )


@pytest.mark.parametrize(
    "sensitive",
    [
        "oc_www_at=opaque_cookie_value",
        "access_token=abc123",
        "Bearer abcdefghijklmnop",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJl",
        "OC|123456|abcdefghijklmnop",
        "https://user:pass@example.test/",
    ],
)
def test_scenario_rejects_credential_shaped_material(sensitive: str) -> None:
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(_scenario_data(notes=sensitive))
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(
            _scenario_data(
                applications=[
                    {
                        "app_id": "A-1",
                        "package_name": "com.example.one",
                        "notes": sensitive,
                    }
                ]
            )
        )


def test_scenario_rejects_unknown_fields_and_bad_rows() -> None:
    with pytest.raises(MalformedInputError):
        MockScenario.from_dict(_scenario_data(access_token="x"))
    with pytest.raises(MalformedInputError):
        MockApplication.from_dict(
            {
                "app_id": "A-1",
                "package_name": "com.example.one",
                "token": "x",
            }
        )
    with pytest.raises(MalformedInputError):
        MockScenario.from_dict(_scenario_data(applications="not-a-list"))
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(
            _scenario_data(
                applications=[
                    {"app_id": "A-1", "package_name": "com.example.one"},
                    {"app_id": "A-1", "package_name": "com.example.two"},
                ]
            )
        )
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(
            _scenario_data(
                applications=[
                    {"app_id": "A-1", "package_name": "com.example.same"},
                    {"app_id": "A-2", "package_name": "com.example.same"},
                ]
            )
        )
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(_scenario_data(account_session="confirmed_working"))
    with pytest.raises(EvidenceViolation):
        MockScenario.from_dict(
            _scenario_data(
                applications=[
                    {
                        "app_id": "A-1",
                        "package_name": "com.example.one",
                        "init_state": "confirmed_working",
                    }
                ]
            )
        )


def test_application_defaults_to_unknown_states() -> None:
    app = MockApplication.from_dict(
        {"app_id": "A-1", "package_name": "com.example.one"}
    )
    assert app.init_state is InitState.UNKNOWN
    assert app.entitlement_state is EntitlementState.UNKNOWN
    assert app.mechanism is CheckMechanism.UNKNOWN
    assert app.library_state is LibraryState.UNKNOWN
    assert app.launcher is LauncherSurface.UNKNOWN
    assert app.backend_auth_state is BackendAuthState.UNKNOWN


def test_load_scenario_file_errors(tmp_path: Path) -> None:
    with pytest.raises(MalformedInputError):
        adapters.load_mock_scenario(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(MalformedInputError):
        adapters.load_mock_scenario(bad)
    too_big = tmp_path / "big.json"
    too_big.write_text(" " * (adapters.MAX_SCENARIO_FILE_BYTES + 1), encoding="utf-8")
    with pytest.raises(MalformedInputError):
        adapters.load_mock_scenario(too_big)
