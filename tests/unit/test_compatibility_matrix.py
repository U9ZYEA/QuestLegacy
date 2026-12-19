from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from questlegacy.compatibility import (
    COMPONENT_ORDER,
    ComponentPresence,
    DiagnosticCode,
    EvidenceScope,
    FirmwareMatrixRow,
    LaunchPath,
    Layer,
    MatrixCell,
    Result,
    build_firmware_matrix,
    evaluate_cell,
    propagate_status,
)
from questlegacy.database.models import Firmware
from questlegacy.database.seed import load_seed_data
from questlegacy.research.confidence import Confidence, ReproStatus
from questlegacy.research.observations import Observation

SOURCE = "S-TEST"
TEST_DATE = "2026-12-18"


def _firmware(firmware_id: str = "v28") -> Firmware:
    return Firmware(
        id=firmware_id,
        version=f"{firmware_id}.0.0-synthetic",
        source_id=SOURCE,
        confidence=Confidence.OBSERVED,
        android_version="10 (synthetic)",
        runtime_version=f"{firmware_id}.0.0-synthetic-runtime",
    )


def _observation(
    observation_id: str,
    layer: Layer,
    result: Result,
    *,
    firmware_id: str | None = "v28",
    app_id: str | None = None,
    confidence: Confidence | None = None,
    repro_status: ReproStatus | None = None,
    test_date: str | None = None,
    source_id: str = SOURCE,
    feature: str = "synthetic compatibility observation",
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


def _confirmed_direct_observations() -> tuple[Observation, ...]:
    layers = (
        Layer.SYSTEM,
        Layer.DEVICE_SESSION,
        Layer.PLATFORM_INIT,
        Layer.ENTITLEMENT,
        Layer.APP_BACKEND,
    )
    return tuple(
        _observation(f"F-{index:02d}", layer, Result.CONFIRMED_WORKING)
        for index, layer in enumerate(layers, start=1)
    )


def _path(row: FirmwareMatrixRow, path: LaunchPath):
    return next(entry for entry in row.launch_paths if entry.path is path)


def _cell(layer: Layer, status: Result) -> MatrixCell:
    return MatrixCell(
        layer=layer,
        status=status,
        confidence=None,
        scope=EvidenceScope.EXACT,
        observation_ids=(),
        source_ids=(),
        diagnostics=(),
    )


def test_no_evidence_cell_is_unknown_with_diagnostic() -> None:
    cell = evaluate_cell(Layer.ENTITLEMENT, (), firmware_id="v28")
    assert cell.status is Result.UNKNOWN
    assert cell.scope is EvidenceScope.NONE
    assert cell.confidence is None
    assert cell.observation_ids == ()
    assert cell.source_ids == ()
    assert len(cell.diagnostics) == 1
    diagnostic = cell.diagnostics[0]
    assert diagnostic.code is DiagnosticCode.NO_SCOPED_OBSERVATION
    assert diagnostic.layer is Layer.ENTITLEMENT
    assert "Missing evidence is recorded as unknown" in diagnostic.message


def test_out_of_scope_observations_are_counted_not_applied() -> None:
    observations = (
        _observation(
            "F-OTHER-FW",
            Layer.ENTITLEMENT,
            Result.CONFIRMED_WORKING,
            firmware_id="v99",
        ),
        _observation(
            "F-OTHER-APP",
            Layer.ENTITLEMENT,
            Result.CONFIRMED_WORKING,
            firmware_id="v28",
            app_id="A-999",
        ),
    )
    firmware_cell = evaluate_cell(Layer.ENTITLEMENT, observations, firmware_id="v28")
    assert firmware_cell.status is Result.UNKNOWN
    assert firmware_cell.observation_ids == ()
    assert "2 same-layer observation(s) target other scopes" in (
        firmware_cell.diagnostics[0].message
    )
    app_cell = evaluate_cell(
        Layer.ENTITLEMENT, observations, firmware_id="v28", app_id="A-001"
    )
    assert app_cell.status is Result.UNKNOWN
    assert app_cell.observation_ids == ()


def test_not_tested_observation_is_preserved_and_propagates_unknown() -> None:
    observation = _observation("F-001", Layer.SYSTEM, Result.NOT_TESTED)
    cell = evaluate_cell(Layer.SYSTEM, (observation,), firmware_id="v28")
    assert cell.status is Result.NOT_TESTED
    assert cell.confidence is Confidence.DOCUMENTED
    assert cell.observation_ids == ("F-001",)
    assert cell.source_ids == (SOURCE,)
    assert cell.diagnostics[0].code is DiagnosticCode.OBSERVATION_NOT_TESTED

    matrix = build_firmware_matrix((_firmware(),), (observation,))
    row = matrix.rows[0]
    assert row.cells[0].status is Result.NOT_TESTED
    direct = _path(row, LaunchPath.DIRECT_LAUNCH)
    library = _path(row, LaunchPath.LIBRARY_LAUNCHER)
    assert direct.status is Result.UNKNOWN
    assert library.status is Result.UNKNOWN
    assert direct.blocking_layers == (
        Layer.SYSTEM,
        Layer.DEVICE_SESSION,
        Layer.PLATFORM_INIT,
        Layer.ENTITLEMENT,
        Layer.APP_BACKEND,
    )
    assert Layer.STORE_UI in library.blocking_layers
    assert any(
        diagnostic.code is DiagnosticCode.UNKNOWN_PROPAGATION
        for diagnostic in row.diagnostics
    )


def test_generic_claim_cannot_supply_firmware_cell() -> None:
    observations = (
        _observation(
            "F-011",
            Layer.APP_BACKEND,
            Result.COMMUNITY_REPORTED,
            firmware_id=None,
        ),
        _observation(
            "F-012",
            Layer.APP_BACKEND,
            Result.UNKNOWN,
            firmware_id=None,
        ),
    )
    cell = evaluate_cell(Layer.APP_BACKEND, observations, firmware_id="v28")
    assert cell.status is Result.UNKNOWN
    assert cell.scope is EvidenceScope.GENERIC
    assert cell.observation_ids == ("F-011", "F-012")
    assert cell.diagnostics[0].code is DiagnosticCode.CLAIM_SCOPE_INSUFFICIENT
    assert "generic" in cell.diagnostics[0].message
    assert cell.status is not Result.CONFIRMED_WORKING
    assert cell.status is not Result.COMMUNITY_REPORTED


def test_exact_community_report_stays_community_reported() -> None:
    observation = _observation(
        "F-011", Layer.APP_BACKEND, Result.COMMUNITY_REPORTED, firmware_id="v28"
    )
    cell = evaluate_cell(Layer.APP_BACKEND, (observation,), firmware_id="v28")
    assert cell.status is Result.COMMUNITY_REPORTED
    assert cell.confidence is Confidence.REPORTED
    assert cell.scope is EvidenceScope.EXACT
    assert cell.observation_ids == ("F-011",)
    assert cell.diagnostics[0].code is DiagnosticCode.COMMUNITY_REPORT_NOT_PROMOTED

    matrix = build_firmware_matrix((_firmware(),), (observation,))
    row = matrix.rows[0]
    app_backend = next(cell for cell in row.cells if cell.layer is Layer.APP_BACKEND)
    assert app_backend.status is Result.COMMUNITY_REPORTED
    assert _path(row, LaunchPath.DIRECT_LAUNCH).status is Result.UNKNOWN


def test_confirmed_observation_without_firmware_scope_stays_unknown() -> None:
    observation = _observation(
        "F-UNSCOPED",
        Layer.ENTITLEMENT,
        Result.CONFIRMED_WORKING,
        firmware_id=None,
    )
    cell = evaluate_cell(Layer.ENTITLEMENT, (observation,), firmware_id="v28")
    assert cell.status is Result.UNKNOWN
    assert cell.scope is EvidenceScope.GENERIC
    assert cell.diagnostics[0].code is DiagnosticCode.CLAIM_SCOPE_INSUFFICIENT
    assert cell.status is not Result.CONFIRMED_WORKING


def test_unknown_observation_result_gets_explicit_diagnostic() -> None:
    observation = _observation(
        "F-UNK", Layer.ENTITLEMENT, Result.UNKNOWN, firmware_id="v28"
    )
    cell = evaluate_cell(Layer.ENTITLEMENT, (observation,), firmware_id="v28")
    assert cell.status is Result.UNKNOWN
    assert cell.confidence is Confidence.UNVERIFIED
    assert cell.diagnostics[0].code is DiagnosticCode.OBSERVATION_UNKNOWN
    assert "F-UNK" in cell.diagnostics[0].message


def test_conflicting_exact_working_and_broken_results_stay_unknown() -> None:
    observations = (
        _observation(
            "F-WORK", Layer.ENTITLEMENT, Result.CONFIRMED_WORKING, firmware_id="v28"
        ),
        _observation("F-BROKEN", Layer.ENTITLEMENT, Result.BROKEN, firmware_id="v28"),
    )
    cell = evaluate_cell(Layer.ENTITLEMENT, observations, firmware_id="v28")
    assert cell.status is Result.UNKNOWN
    assert cell.observation_ids == ("F-BROKEN", "F-WORK")
    assert cell.diagnostics[0].code is DiagnosticCode.CONFLICTING_RESULTS
    assert "broken" in cell.diagnostics[0].message
    assert "confirmed_working" in cell.diagnostics[0].message


def test_all_direct_layers_confirmed_is_only_way_to_confirm_direct_launch() -> None:
    observations = _confirmed_direct_observations()
    matrix = build_firmware_matrix((_firmware(),), observations)
    row = matrix.rows[0]
    assert all(cell.status is Result.CONFIRMED_WORKING for cell in row.cells[:5])
    store_ui = next(cell for cell in row.cells if cell.layer is Layer.STORE_UI)
    assert store_ui.status is Result.UNKNOWN
    direct = _path(row, LaunchPath.DIRECT_LAUNCH)
    library = _path(row, LaunchPath.LIBRARY_LAUNCHER)
    assert direct.status is Result.CONFIRMED_WORKING
    assert direct.blocking_layers == ()
    assert library.status is Result.UNKNOWN
    assert library.blocking_layers == (Layer.STORE_UI,)
    assert any(
        diagnostic.code is DiagnosticCode.STORE_UI_ACCOUNT_DEPENDENCY
        for diagnostic in row.diagnostics
    )

    with_store_ui = observations + (
        _observation(
            "F-06", Layer.STORE_UI, Result.CONFIRMED_WORKING, firmware_id="v28"
        ),
    )
    confirmed_row = build_firmware_matrix((_firmware(),), with_store_ui).rows[0]
    assert _path(confirmed_row, LaunchPath.DIRECT_LAUNCH).status is (
        Result.CONFIRMED_WORKING
    )
    assert _path(confirmed_row, LaunchPath.LIBRARY_LAUNCHER).status is (
        Result.CONFIRMED_WORKING
    )


def test_store_ui_community_report_lowers_library_path_not_direct_path() -> None:
    observations = _confirmed_direct_observations() + (
        _observation(
            "F-STORE", Layer.STORE_UI, Result.COMMUNITY_REPORTED, firmware_id="v28"
        ),
    )
    row = build_firmware_matrix((_firmware(),), observations).rows[0]
    assert _path(row, LaunchPath.DIRECT_LAUNCH).status is Result.CONFIRMED_WORKING
    library = _path(row, LaunchPath.LIBRARY_LAUNCHER)
    assert library.status is Result.COMMUNITY_REPORTED
    assert library.blocking_layers == ()
    store_ui = next(cell for cell in row.cells if cell.layer is Layer.STORE_UI)
    assert store_ui.status is Result.COMMUNITY_REPORTED
    assert any(
        diagnostic.code is DiagnosticCode.COMMUNITY_REPORT_NOT_PROMOTED
        for diagnostic in row.diagnostics
    )


def test_app_scoped_observations_do_not_leak_between_apps_or_firmwares() -> None:
    observations = (
        _observation(
            "F-APP",
            Layer.APP_BACKEND,
            Result.CONFIRMED_WORKING,
            firmware_id="v28",
            app_id="A-001",
        ),
    )
    exact = evaluate_cell(
        Layer.APP_BACKEND, observations, firmware_id="v28", app_id="A-001"
    )
    assert exact.status is Result.CONFIRMED_WORKING
    assert exact.scope is EvidenceScope.EXACT

    other_app = evaluate_cell(
        Layer.APP_BACKEND, observations, firmware_id="v28", app_id="A-002"
    )
    assert other_app.status is Result.UNKNOWN
    assert other_app.observation_ids == ()

    other_firmware = evaluate_cell(
        Layer.APP_BACKEND, observations, firmware_id="v99", app_id="A-001"
    )
    assert other_firmware.status is Result.UNKNOWN
    assert other_firmware.observation_ids == ()

    firmware_cell = evaluate_cell(Layer.APP_BACKEND, observations, firmware_id="v28")
    assert firmware_cell.status is Result.UNKNOWN
    assert "1 same-layer observation(s) target other scopes" in (
        firmware_cell.diagnostics[0].message
    )


def test_propagate_status_never_hides_unknown_or_understates_broken() -> None:
    layers = (Layer.SYSTEM, Layer.APP_BACKEND)
    cells = [
        _cell(Layer.SYSTEM, Result.CONFIRMED_WORKING),
        _cell(Layer.APP_BACKEND, Result.CONFIRMED_WORKING),
    ]
    assert propagate_status(cells, layers)[0] is Result.CONFIRMED_WORKING

    cells[0] = _cell(Layer.SYSTEM, Result.COMMUNITY_REPORTED)
    assert propagate_status(cells, layers)[0] is Result.COMMUNITY_REPORTED

    cells[1] = _cell(Layer.APP_BACKEND, Result.PARTIALLY_WORKING)
    assert propagate_status(cells, layers)[0] is Result.PARTIALLY_WORKING

    cells[1] = _cell(Layer.APP_BACKEND, Result.BROKEN)
    assert propagate_status(cells, layers)[0] is Result.BROKEN

    cells[1] = _cell(Layer.APP_BACKEND, Result.NOT_TESTED)
    status, blockers = propagate_status(cells, layers)
    assert status is Result.UNKNOWN
    assert blockers == (Layer.APP_BACKEND,)

    status, blockers = propagate_status(cells, (Layer.SYSTEM, Layer.ENTITLEMENT))
    assert status is Result.UNKNOWN
    assert blockers == (Layer.ENTITLEMENT,)


def test_seed_v28_matrix_reports_missing_evidence_as_unknown(data_dir: Path) -> None:
    seed = load_seed_data(data_dir)
    matrix = build_firmware_matrix(seed.firmware, seed.observations)
    assert len(matrix.rows) == 1
    row = matrix.rows[0]
    assert row.firmware_id == "v28"
    assert row.firmware_version == "28.0.0.221.359.284529906"
    statuses = {cell.layer: cell.status for cell in row.cells}
    assert statuses[Layer.SYSTEM] is Result.NOT_TESTED
    assert statuses[Layer.DEVICE_SESSION] is Result.NOT_TESTED
    assert statuses[Layer.PLATFORM_INIT] is Result.NOT_TESTED
    assert statuses[Layer.ENTITLEMENT] is Result.NOT_TESTED
    assert statuses[Layer.APP_BACKEND] is Result.UNKNOWN
    assert statuses[Layer.STORE_UI] is Result.UNKNOWN
    assert all(cell.status is not Result.CONFIRMED_WORKING for cell in row.cells)

    assert _path(row, LaunchPath.DIRECT_LAUNCH).status is Result.UNKNOWN
    assert _path(row, LaunchPath.LIBRARY_LAUNCHER).status is Result.UNKNOWN

    components = {record.component: record for record in row.components}
    assert [record.component for record in row.components] == list(COMPONENT_ORDER)
    assert components[next(iter(COMPONENT_ORDER))].presence is ComponentPresence.PRESENT
    assert components[COMPONENT_ORDER[2]].presence is ComponentPresence.UNKNOWN

    codes = {diagnostic.code for diagnostic in row.diagnostics}
    assert DiagnosticCode.COMPONENT_UNKNOWN in codes
    assert DiagnosticCode.OBSERVATION_NOT_TESTED in codes
    assert DiagnosticCode.CLAIM_SCOPE_INSUFFICIENT in codes
    assert DiagnosticCode.UNKNOWN_PROPAGATION in codes
    assert DiagnosticCode.STORE_UI_ACCOUNT_DEPENDENCY in codes
    assert DiagnosticCode.NO_SCOPED_OBSERVATION not in codes
    store_ui_diag = next(
        diagnostic
        for diagnostic in row.diagnostics
        if diagnostic.code is DiagnosticCode.STORE_UI_ACCOUNT_DEPENDENCY
    )
    assert "meta-less" in store_ui_diag.message
    assert "third-party launcher" in store_ui_diag.message
    assert store_ui_diag.observation_ids == ("F-013",)


def test_empty_firmware_seed_emits_global_diagnostic() -> None:
    matrix = build_firmware_matrix((), ())
    assert matrix.rows == ()
    assert len(matrix.diagnostics) == 1
    assert matrix.diagnostics[0].code is DiagnosticCode.NO_FIRMWARE_PROFILES
    assert "unknown" in matrix.diagnostics[0].message


@pytest.mark.parametrize(
    "layers",
    [
        (Layer.SYSTEM,),
        (Layer.SYSTEM, Layer.DEVICE_SESSION),
        (Layer.SYSTEM, Layer.DEVICE_SESSION, Layer.PLATFORM_INIT),
        (
            Layer.SYSTEM,
            Layer.DEVICE_SESSION,
            Layer.PLATFORM_INIT,
            Layer.ENTITLEMENT,
        ),
    ],
)
def test_incomplete_direct_layer_coverage_never_confirms_direct_launch(
    layers: Sequence[Layer],
) -> None:
    observations = tuple(
        _observation(f"F-{index:02d}", layer, Result.CONFIRMED_WORKING)
        for index, layer in enumerate(layers, start=1)
    )
    row = build_firmware_matrix((_firmware(),), observations).rows[0]
    direct = _path(row, LaunchPath.DIRECT_LAUNCH)
    assert direct.status is Result.UNKNOWN
    assert direct.blocking_layers
    assert len(direct.blocking_layers) == 5 - len(layers)
