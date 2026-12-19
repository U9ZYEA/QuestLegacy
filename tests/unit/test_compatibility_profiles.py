from __future__ import annotations

from pathlib import Path

from questlegacy.compatibility import (
    COMPONENT_ORDER,
    ComponentPresence,
    DiagnosticCode,
    FirmwareComponent,
    build_firmware_components,
    component_diagnostics,
    component_label,
)
from questlegacy.database.models import Firmware
from questlegacy.database.seed import load_seed_data
from questlegacy.research.confidence import Confidence


def _firmware(**overrides: object) -> Firmware:
    payload: dict[str, object] = {
        "id": "v28",
        "version": "28.0.0.221.359.284529906",
        "source_id": "S-17",
        "confidence": Confidence.OBSERVED,
        "android_version": "10 (QQ3A.200805.001)",
        "runtime_version": "28.0.0.230.359.286257763",
    }
    payload.update(overrides)
    return Firmware(**payload)  # type: ignore[arg-type]


def test_component_vocabulary_and_order() -> None:
    assert [presence.value for presence in ComponentPresence] == [
        "present",
        "absent",
        "unknown",
    ]
    assert [component.value for component in COMPONENT_ORDER] == [
        "android_framework",
        "oculus_runtime",
        "platform_service",
        "store_launcher",
        "account_companion",
        "updater",
        "system_ui",
        "social_parties",
    ]
    assert component_label(FirmwareComponent.PLATFORM_SERVICE) == "Platform Service"
    assert component_label(FirmwareComponent.STORE_LAUNCHER) == "Store/launcher"


def test_v28_component_model_marks_unrecorded_components_unknown(
    data_dir: Path,
) -> None:
    seed = load_seed_data(data_dir)
    profile = seed.firmware[0]
    records = build_firmware_components(profile)
    assert [record.component for record in records] == list(COMPONENT_ORDER)
    by_component = {record.component: record for record in records}

    android = by_component[FirmwareComponent.ANDROID_FRAMEWORK]
    assert android.presence is ComponentPresence.PRESENT
    assert android.version == "10 (QQ3A.200805.001)"
    assert android.source_ids == ("S-17",)
    assert android.confidence is Confidence.OBSERVED
    assert android.depends_on == ()

    runtime = by_component[FirmwareComponent.OCULUS_RUNTIME]
    assert runtime.presence is ComponentPresence.PRESENT
    assert runtime.version == "28.0.0.230.359.286257763"
    assert runtime.source_ids == ("S-17",)
    assert runtime.confidence is Confidence.OBSERVED
    assert runtime.depends_on == (FirmwareComponent.ANDROID_FRAMEWORK,)

    unknown_components = [
        component
        for component in COMPONENT_ORDER
        if component
        not in (FirmwareComponent.ANDROID_FRAMEWORK, FirmwareComponent.OCULUS_RUNTIME)
    ]
    for component in unknown_components:
        record = by_component[component]
        assert record.presence is ComponentPresence.UNKNOWN
        assert record.version is None
        assert record.confidence is None
        assert record.source_ids == ()
        assert "unknown, not broken" in record.notes

    diagnostics = component_diagnostics(profile, records)
    assert {diagnostic.component for diagnostic in diagnostics} == set(
        unknown_components
    )
    assert all(
        diagnostic.code is DiagnosticCode.COMPONENT_UNKNOWN
        for diagnostic in diagnostics
    )
    assert all(
        diagnostic.firmware_id == "v28" and diagnostic.scope == "component"
        for diagnostic in diagnostics
    )
    assert all("not broken" in diagnostic.message for diagnostic in diagnostics)


def test_component_dependencies_match_platform_chain() -> None:
    records = {
        record.component: record for record in build_firmware_components(_firmware())
    }
    assert records[FirmwareComponent.OCULUS_RUNTIME].depends_on == (
        FirmwareComponent.ANDROID_FRAMEWORK,
    )
    assert records[FirmwareComponent.PLATFORM_SERVICE].depends_on == (
        FirmwareComponent.ANDROID_FRAMEWORK,
        FirmwareComponent.OCULUS_RUNTIME,
    )
    assert records[FirmwareComponent.STORE_LAUNCHER].depends_on == (
        FirmwareComponent.PLATFORM_SERVICE,
        FirmwareComponent.ACCOUNT_COMPANION,
    )
    assert records[FirmwareComponent.ACCOUNT_COMPANION].depends_on == (
        FirmwareComponent.PLATFORM_SERVICE,
    )
    assert records[FirmwareComponent.UPDATER].depends_on == (
        FirmwareComponent.ANDROID_FRAMEWORK,
    )
    assert records[FirmwareComponent.SYSTEM_UI].depends_on == (
        FirmwareComponent.ANDROID_FRAMEWORK,
    )
    assert records[FirmwareComponent.SOCIAL_PARTIES].depends_on == (
        FirmwareComponent.PLATFORM_SERVICE,
        FirmwareComponent.ACCOUNT_COMPANION,
    )
    assert records[FirmwareComponent.STORE_LAUNCHER].dependency_labels == (
        "Platform Service",
        "Account/companion",
    )


def test_missing_profile_fields_become_unknown_with_diagnostics() -> None:
    firmware = Firmware(
        id="v25",
        version="25.0.0-synthetic",
        source_id="S-17",
        confidence=Confidence.REPORTED,
    )
    records = build_firmware_components(firmware)
    assert len(records) == len(COMPONENT_ORDER)
    assert all(record.presence is ComponentPresence.UNKNOWN for record in records)
    assert all(record.confidence is None for record in records)
    android = next(
        record
        for record in records
        if record.component is FirmwareComponent.ANDROID_FRAMEWORK
    )
    runtime = next(
        record
        for record in records
        if record.component is FirmwareComponent.OCULUS_RUNTIME
    )
    assert "android_version" in android.notes
    assert "runtime_version" in runtime.notes
    diagnostics = component_diagnostics(firmware, records)
    assert len(diagnostics) == len(COMPONENT_ORDER)
    assert all(
        diagnostic.code is DiagnosticCode.COMPONENT_UNKNOWN
        for diagnostic in diagnostics
    )
