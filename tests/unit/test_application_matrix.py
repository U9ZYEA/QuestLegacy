from __future__ import annotations

from collections.abc import Sequence

import pytest

from questlegacy.compatibility import (
    SDK_V51_DROP_MAJOR,
    DiagnosticCode,
    EvidenceScope,
    LaunchPath,
    Layer,
    Result,
    build_application_matrix,
    evaluate_cell,
    parse_sdk_major,
)
from questlegacy.database.models import Application, Firmware
from questlegacy.research.confidence import Confidence, ReproStatus
from questlegacy.research.observations import Observation

SOURCE = "S-TEST"
TEST_DATE = "2026-12-18"
DIRECT_LAYERS = (
    Layer.SYSTEM,
    Layer.DEVICE_SESSION,
    Layer.PLATFORM_INIT,
    Layer.ENTITLEMENT,
    Layer.APP_BACKEND,
)


def _firmware(firmware_id: str = "v28") -> Firmware:
    return Firmware(
        id=firmware_id,
        version=f"{firmware_id}.0.0-synthetic",
        source_id=SOURCE,
        confidence=Confidence.OBSERVED,
        android_version="10 (synthetic)",
        runtime_version=f"{firmware_id}.0.0-synthetic-runtime",
    )


def _application(
    application_id: str = "A-001",
    *,
    package_name: str | None = None,
    sdk_version: str | None = "v28",
    sdk_family: str | None = "Platform SDK",
) -> Application:
    return Application(
        id=application_id,
        package_name=package_name or f"com.example.{application_id.lower()}",
        source_id=SOURCE,
        confidence=Confidence.DOCUMENTED,
        sdk_family=sdk_family,
        sdk_version=sdk_version,
    )


def _observation(
    observation_id: str,
    layer: Layer,
    result: Result,
    *,
    firmware_id: str | None = "v28",
    app_id: str | None = "A-001",
    confidence: Confidence | None = None,
    repro_status: ReproStatus | None = None,
    test_date: str | None = None,
    source_id: str = SOURCE,
    feature: str = "synthetic app compatibility observation",
) -> Observation:
    if confidence is None:
        confidence = {
            Result.CONFIRMED_WORKING: Confidence.OBSERVED,
            Result.PARTIALLY_WORKING: Confidence.OBSERVED,
            Result.BROKEN: Confidence.OBSERVED,
            Result.COMMUNITY_REPORTED: Confidence.REPORTED,
            Result.UNKNOWN: Confidence.UNVERIFIED,
            Result.NOT_TESTED: Confidence.DOCUMENTED,
        }[result]
    if repro_status is None:
        repro_status = {
            Result.CONFIRMED_WORKING: ReproStatus.REPRODUCED,
            Result.PARTIALLY_WORKING: ReproStatus.REPRODUCED,
            Result.BROKEN: ReproStatus.REPRODUCED,
            Result.COMMUNITY_REPORTED: ReproStatus.NOT_REPRODUCED,
            Result.UNKNOWN: ReproStatus.NOT_ATTEMPTED,
            Result.NOT_TESTED: ReproStatus.DOC_ONLY,
        }[result]
    if test_date is None and repro_status is ReproStatus.REPRODUCED:
        test_date = TEST_DATE
    return Observation(
        id=observation_id,
        layer=layer,
        feature=feature,
        result=result,
        source_id=source_id,
        repro_status=repro_status,
        confidence=confidence,
        app_id=app_id,
        firmware_id=firmware_id,
        test_date=test_date,
    )


def _confirmed_for_app(
    app_id: str, firmware_id: str = "v28"
) -> tuple[Observation, ...]:
    return tuple(
        _observation(
            f"F-{app_id}-{index}",
            layer,
            Result.CONFIRMED_WORKING,
            firmware_id=firmware_id,
            app_id=app_id,
        )
        for index, layer in enumerate(DIRECT_LAYERS, start=1)
    )


def _path(row, path: LaunchPath):
    return next(entry for entry in row.launch_paths if entry.path is path)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("v51", 51),
        ("V51", 51),
        ("51", 51),
        ("51.0", 51),
        ("v51.1-beta", 51),
        ("v28", 28),
        ("28.0", 28),
        ("v100", 100),
        (None, None),
        ("", None),
        ("   ", None),
        ("unknown", None),
        ("SDK v51", None),
    ],
)
def test_parse_sdk_major(raw: str | None, expected: int | None) -> None:
    assert parse_sdk_major(raw) == expected


def test_sdk_v51_constant_is_51() -> None:
    assert SDK_V51_DROP_MAJOR == 51


@pytest.mark.parametrize("sdk_version", ["v51", "v51.1", "52", "v100"])
def test_v51_plus_app_excluded_even_with_confirmed_evidence(
    sdk_version: str,
) -> None:
    firmware = _firmware()
    application = _application("A-V51", sdk_version=sdk_version)
    observations = _confirmed_for_app("A-V51") + (
        _observation(
            "F-010",
            Layer.PLATFORM_INIT,
            Result.NOT_TESTED,
            firmware_id=None,
            app_id=None,
            feature="SDK v51+ dropped Quest 1 support",
        ),
    )
    matrix = build_application_matrix((firmware,), (application,), observations)
    assert matrix.diagnostics == ()
    row = matrix.rows[0]
    assert row.in_scope is False
    assert row.exclusion_reason is not None
    assert "v51+" in row.exclusion_reason
    assert all(cell.status is Result.UNKNOWN for cell in row.cells)
    assert all(cell.scope is EvidenceScope.EXCLUDED for cell in row.cells)
    assert all(cell.observation_ids == () for cell in row.cells)
    assert all(cell.confidence is None for cell in row.cells)
    for path in row.launch_paths:
        assert path.status is Result.UNKNOWN
        assert path.blocking_layers == path.layers
        assert path.diagnostics == ()
    exclusion = next(
        diagnostic
        for diagnostic in row.diagnostics
        if diagnostic.code is DiagnosticCode.SDK_V51_EXCLUDED
    )
    assert exclusion.observation_ids == ("F-010",)
    assert sdk_version in exclusion.message


def test_sdk_v50_app_is_still_in_scope() -> None:
    firmware = _firmware()
    application = _application("A-50", sdk_version="v50")
    observations = _confirmed_for_app("A-50")
    row = build_application_matrix((firmware,), (application,), observations).rows[0]
    assert row.in_scope is True
    assert row.exclusion_reason is None
    assert not any(
        diagnostic.code is DiagnosticCode.SDK_V51_EXCLUDED
        for diagnostic in row.diagnostics
    )
    assert _path(row, LaunchPath.DIRECT_LAUNCH).status is Result.CONFIRMED_WORKING


def test_app_cell_requires_exact_firmware_and_application_scope() -> None:
    cases = [
        (
            "firmware_only",
            _observation(
                "F-FW",
                Layer.ENTITLEMENT,
                Result.CONFIRMED_WORKING,
                firmware_id="v28",
                app_id=None,
            ),
            EvidenceScope.FIRMWARE_ONLY,
        ),
        (
            "app_only",
            _observation(
                "F-APP",
                Layer.ENTITLEMENT,
                Result.CONFIRMED_WORKING,
                firmware_id=None,
                app_id="A-001",
            ),
            EvidenceScope.APP_ONLY,
        ),
        (
            "generic",
            _observation(
                "F-GEN",
                Layer.ENTITLEMENT,
                Result.CONFIRMED_WORKING,
                firmware_id=None,
                app_id=None,
            ),
            EvidenceScope.GENERIC,
        ),
    ]
    for label, observation, scope in cases:
        cell = evaluate_cell(
            Layer.ENTITLEMENT, (observation,), firmware_id="v28", app_id="A-001"
        )
        assert cell.status is Result.UNKNOWN, label
        assert cell.scope is scope, label
        assert cell.observation_ids == (observation.id,), label
        assert cell.diagnostics[0].code is DiagnosticCode.CLAIM_SCOPE_INSUFFICIENT

    exact = evaluate_cell(
        Layer.ENTITLEMENT,
        (
            _observation(
                "F-EXACT",
                Layer.ENTITLEMENT,
                Result.CONFIRMED_WORKING,
                firmware_id="v28",
                app_id="A-001",
            ),
        ),
        firmware_id="v28",
        app_id="A-001",
    )
    assert exact.status is Result.CONFIRMED_WORKING
    assert exact.scope is EvidenceScope.EXACT


def test_partial_scope_claims_stay_unknown_in_application_matrix() -> None:
    firmware = _firmware()
    application = _application("A-001")
    observations = (
        _observation(
            "F-FW-ONLY",
            Layer.APP_BACKEND,
            Result.CONFIRMED_WORKING,
            firmware_id="v28",
            app_id=None,
        ),
        _observation(
            "F-APP-ONLY",
            Layer.ENTITLEMENT,
            Result.CONFIRMED_WORKING,
            firmware_id=None,
            app_id="A-001",
        ),
    )
    row = build_application_matrix((firmware,), (application,), observations).rows[0]
    cells = {cell.layer: cell for cell in row.cells}
    assert cells[Layer.APP_BACKEND].status is Result.UNKNOWN
    assert cells[Layer.APP_BACKEND].scope is EvidenceScope.FIRMWARE_ONLY
    assert cells[Layer.ENTITLEMENT].status is Result.UNKNOWN
    assert cells[Layer.ENTITLEMENT].scope is EvidenceScope.APP_ONLY
    assert _path(row, LaunchPath.DIRECT_LAUNCH).status is Result.UNKNOWN
    assert _path(row, LaunchPath.LIBRARY_LAUNCHER).status is Result.UNKNOWN


def test_excluded_app_does_not_affect_in_scope_app() -> None:
    firmware = _firmware()
    ok_app = _application("A-OK", sdk_version="v28")
    excluded_app = _application("A-NO", sdk_version="v51")
    observations = _confirmed_for_app("A-OK") + _confirmed_for_app("A-NO")
    matrix = build_application_matrix((firmware,), (excluded_app, ok_app), observations)
    rows = {row.application_id: row for row in matrix.rows}
    assert [row.application_id for row in matrix.rows] == ["A-NO", "A-OK"]
    assert rows["A-NO"].in_scope is False
    assert all(cell.status is Result.UNKNOWN for cell in rows["A-NO"].cells)
    assert rows["A-OK"].in_scope is True
    assert _path(rows["A-OK"], LaunchPath.DIRECT_LAUNCH).status is (
        Result.CONFIRMED_WORKING
    )
    assert _path(rows["A-OK"], LaunchPath.LIBRARY_LAUNCHER).status is (Result.UNKNOWN)


def test_meta_less_store_ui_axis_in_application_row() -> None:
    firmware = _firmware()
    application = _application("A-001")
    observations = tuple(
        _observation(
            f"F-DIRECT-{index}",
            layer,
            Result.CONFIRMED_WORKING,
            firmware_id="v28",
            app_id="A-001",
        )
        for index, layer in enumerate(DIRECT_LAYERS, start=1)
    )
    row = build_application_matrix((firmware,), (application,), observations).rows[0]
    assert _path(row, LaunchPath.DIRECT_LAUNCH).status is Result.CONFIRMED_WORKING
    library = _path(row, LaunchPath.LIBRARY_LAUNCHER)
    assert library.status is Result.UNKNOWN
    assert library.blocking_layers == (Layer.STORE_UI,)
    dependency = next(
        diagnostic
        for diagnostic in row.diagnostics
        if diagnostic.code is DiagnosticCode.STORE_UI_ACCOUNT_DEPENDENCY
    )
    assert "meta-less provisioning" in dependency.message
    assert "third-party launcher" in dependency.message
    assert dependency.app_id == "A-001"
    assert dependency.firmware_id == "v28"

    with_store_report = observations + (
        _observation(
            "F-STORE",
            Layer.STORE_UI,
            Result.COMMUNITY_REPORTED,
            firmware_id="v28",
            app_id="A-001",
        ),
    )
    reported_row = build_application_matrix(
        (firmware,), (application,), with_store_report
    ).rows[0]
    assert _path(reported_row, LaunchPath.DIRECT_LAUNCH).status is (
        Result.CONFIRMED_WORKING
    )
    reported_library = _path(reported_row, LaunchPath.LIBRARY_LAUNCHER)
    assert reported_library.status is Result.COMMUNITY_REPORTED
    assert not any(
        diagnostic.code is DiagnosticCode.STORE_UI_ACCOUNT_DEPENDENCY
        for diagnostic in reported_row.diagnostics
    )


@pytest.mark.parametrize(
    ("sdk_version", "expected_code"),
    [
        (None, DiagnosticCode.SDK_VERSION_MISSING),
        ("unknown-build", DiagnosticCode.SDK_VERSION_UNPARSED),
    ],
)
def test_missing_or_unparsed_sdk_version_is_diagnosed_not_excluded(
    sdk_version: str | None, expected_code: DiagnosticCode
) -> None:
    firmware = _firmware()
    application = _application("A-001", sdk_version=sdk_version)
    observations = _confirmed_for_app("A-001")
    row = build_application_matrix((firmware,), (application,), observations).rows[0]
    assert row.in_scope is True
    assert row.exclusion_reason is None
    codes = {diagnostic.code for diagnostic in row.diagnostics}
    assert expected_code in codes
    assert DiagnosticCode.SDK_V51_EXCLUDED not in codes
    assert _path(row, LaunchPath.DIRECT_LAUNCH).status is Result.CONFIRMED_WORKING


def test_no_applications_or_firmware_emits_global_diagnostics() -> None:
    firmware = _firmware()
    application = _application("A-001")

    no_apps = build_application_matrix((firmware,), (), ())
    assert no_apps.rows == ()
    assert [diagnostic.code for diagnostic in no_apps.diagnostics] == [
        DiagnosticCode.NO_APPLICATIONS_REGISTERED
    ]

    no_firmware = build_application_matrix((), (application,), ())
    assert no_firmware.rows == ()
    assert [diagnostic.code for diagnostic in no_firmware.diagnostics] == [
        DiagnosticCode.NO_FIRMWARE_PROFILES
    ]

    neither = build_application_matrix((), (), ())
    assert neither.rows == ()
    assert [diagnostic.code for diagnostic in neither.diagnostics] == [
        DiagnosticCode.NO_FIRMWARE_PROFILES,
        DiagnosticCode.NO_APPLICATIONS_REGISTERED,
    ]


def test_application_matrix_row_order_is_deterministic() -> None:
    firmwares: Sequence[Firmware] = (_firmware("v31"), _firmware("v28"))
    applications = (
        _application("A-002"),
        _application("A-001"),
    )
    matrix = build_application_matrix(firmwares, applications, ())
    assert [(row.firmware_id, row.application_id) for row in matrix.rows] == [
        ("v28", "A-001"),
        ("v28", "A-002"),
        ("v31", "A-001"),
        ("v31", "A-002"),
    ]
