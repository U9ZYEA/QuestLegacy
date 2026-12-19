from __future__ import annotations

from itertools import product

import pytest

from questlegacy.compatibility import (
    DIRECT_LAUNCH_LAYERS,
    DiagnosticCode,
    LaunchPath,
    Layer,
    Result,
    build_application_matrix,
    build_firmware_matrix,
)
from questlegacy.database.models import Application, Firmware
from questlegacy.research.confidence import Confidence, ReproStatus
from questlegacy.research.observations import Observation

SOURCE = "S-PROP"
TEST_DATE = "2026-12-18"
STATES = (
    "none",
    "not_tested",
    "unknown",
    "community_reported",
    "confirmed_working",
)
UNRESOLVED_STATES = frozenset({"none", "not_tested", "unknown"})


def _firmware(firmware_id: str) -> Firmware:
    return Firmware(
        id=firmware_id,
        version=f"{firmware_id}.0.0-synthetic",
        source_id=SOURCE,
        confidence=Confidence.OBSERVED,
        android_version="10 (synthetic)",
        runtime_version=f"{firmware_id}.0.0-synthetic-runtime",
    )


def _application(application_id: str) -> Application:
    return Application(
        id=application_id,
        package_name=f"com.example.{application_id.lower()}",
        source_id=SOURCE,
        confidence=Confidence.DOCUMENTED,
        sdk_version="v28",
    )


def _make_observation(
    index: int,
    layer: Layer,
    state: str,
    *,
    firmware_id: str | None,
    app_id: str | None,
) -> Observation:
    result = Result(state)
    if result is Result.CONFIRMED_WORKING:
        confidence = Confidence.OBSERVED
        repro_status = ReproStatus.REPRODUCED
        test_date = TEST_DATE
    elif result is Result.COMMUNITY_REPORTED:
        confidence = Confidence.REPORTED
        repro_status = ReproStatus.NOT_REPRODUCED
        test_date = None
    elif result is Result.UNKNOWN:
        confidence = Confidence.UNVERIFIED
        repro_status = ReproStatus.NOT_ATTEMPTED
        test_date = None
    else:
        confidence = Confidence.DOCUMENTED
        repro_status = ReproStatus.DOC_ONLY
        test_date = None
    return Observation(
        id=f"F-PROP-{index:02d}",
        layer=layer,
        feature=f"synthetic property observation {state}",
        result=result,
        source_id=SOURCE,
        repro_status=repro_status,
        confidence=confidence,
        app_id=app_id,
        firmware_id=firmware_id,
        test_date=test_date,
    )


def _path(row, path: LaunchPath):
    return next(entry for entry in row.launch_paths if entry.path is path)


@pytest.mark.parametrize(
    "combination",
    list(product(STATES, repeat=len(DIRECT_LAUNCH_LAYERS))),
)
def test_unknown_propagation_over_direct_launch_layer_combinations(
    combination: tuple[str, ...],
) -> None:
    firmware = _firmware("v28")
    application = _application("A-001")
    observations = tuple(
        _make_observation(
            index,
            layer,
            state,
            firmware_id="v28",
            app_id="A-001",
        )
        for index, (layer, state) in enumerate(
            zip(DIRECT_LAUNCH_LAYERS, combination, strict=True), start=1
        )
        if state != "none"
    )

    firmware_matrix = build_firmware_matrix((firmware,), observations)
    firmware_row = firmware_matrix.rows[0]
    assert all(cell.status is Result.UNKNOWN for cell in firmware_row.cells)
    assert all(path.status is Result.UNKNOWN for path in firmware_row.launch_paths)

    application_matrix = build_application_matrix(
        (firmware,), (application,), observations
    )
    row = application_matrix.rows[0]
    assert row.in_scope is True
    cells = {cell.layer: cell for cell in row.cells}
    for layer, state in zip(DIRECT_LAUNCH_LAYERS, combination, strict=True):
        expected = Result.UNKNOWN if state == "none" else Result(state)
        assert cells[layer].status is expected
        assert isinstance(cells[layer].status, Result)
        if state == "community_reported":
            assert cells[layer].status is Result.COMMUNITY_REPORTED
            assert cells[layer].confidence is Confidence.REPORTED
            assert any(
                diagnostic.code is DiagnosticCode.COMMUNITY_REPORT_NOT_PROMOTED
                for diagnostic in cells[layer].diagnostics
            )
        if state == "unknown":
            assert cells[layer].status is Result.UNKNOWN
            assert any(
                diagnostic.code is DiagnosticCode.OBSERVATION_UNKNOWN
                for diagnostic in cells[layer].diagnostics
            )

    # store_ui has no observation in this property, so library/launcher can
    # never resolve even when every direct layer is confirmed.
    assert cells[Layer.STORE_UI].status is Result.UNKNOWN
    direct = _path(row, LaunchPath.DIRECT_LAUNCH)
    library = _path(row, LaunchPath.LIBRARY_LAUNCHER)

    if any(state in UNRESOLVED_STATES for state in combination):
        assert direct.status is Result.UNKNOWN
        assert direct.blocking_layers
        assert all(
            layer in direct.blocking_layers
            for layer, state in zip(DIRECT_LAUNCH_LAYERS, combination, strict=True)
            if state in UNRESOLVED_STATES
        )
    elif all(state == "confirmed_working" for state in combination):
        assert direct.status is Result.CONFIRMED_WORKING
        assert direct.blocking_layers == ()
    else:
        # A mix of confirmed_working and community_reported can only be as
        # strong as its weakest resolved positive layer.
        assert direct.status is Result.COMMUNITY_REPORTED

    assert library.status is Result.UNKNOWN
    assert Layer.STORE_UI in library.blocking_layers
    assert any(
        diagnostic.code is DiagnosticCode.UNKNOWN_PROPAGATION
        for diagnostic in row.diagnostics
    )
    assert any(
        diagnostic.code is DiagnosticCode.STORE_UI_ACCOUNT_DEPENDENCY
        for diagnostic in row.diagnostics
    )
    assert all(
        cell.status is not Result.CONFIRMED_WORKING
        for cell in row.cells
        if cell.layer is Layer.STORE_UI
    )


@pytest.mark.parametrize(
    ("firmware_id", "app_id"),
    [
        ("v28", "A-001"),
        ("v28", "A-002"),
        ("v31", "A-001"),
        ("v31", "A-002"),
    ],
)
def test_firmware_application_layer_grid_never_promotes_partial_scope(
    firmware_id: str, app_id: str
) -> None:
    firmwares = (_firmware("v28"), _firmware("v31"))
    applications = (_application("A-001"), _application("A-002"))
    observations = (
        _make_observation(
            1,
            Layer.ENTITLEMENT,
            "community_reported",
            firmware_id="v28",
            app_id="A-001",
        ),
        _make_observation(
            2,
            Layer.APP_BACKEND,
            "confirmed_working",
            firmware_id="v28",
            app_id="A-001",
        ),
        _make_observation(
            3,
            Layer.ENTITLEMENT,
            "confirmed_working",
            firmware_id="v28",
            app_id=None,
        ),
        _make_observation(
            4,
            Layer.STORE_UI,
            "confirmed_working",
            firmware_id="v31",
            app_id="A-002",
        ),
        _make_observation(
            5,
            Layer.SYSTEM,
            "not_tested",
            firmware_id=None,
            app_id=None,
        ),
    )
    matrix = build_application_matrix(firmwares, applications, observations)
    assert len(matrix.rows) == 4
    row = next(
        row
        for row in matrix.rows
        if row.firmware_id == firmware_id and row.application_id == app_id
    )
    cells = {cell.layer: cell for cell in row.cells}
    for cell in row.cells:
        assert isinstance(cell.status, Result)
    direct = _path(row, LaunchPath.DIRECT_LAUNCH)
    library = _path(row, LaunchPath.LIBRARY_LAUNCHER)

    if any(
        layer not in cells or cells[layer].status in (Result.UNKNOWN, Result.NOT_TESTED)
        for layer in DIRECT_LAUNCH_LAYERS
    ):
        assert direct.status is Result.UNKNOWN
    assert direct.status is not Result.CONFIRMED_WORKING
    assert library.status is not Result.CONFIRMED_WORKING

    if firmware_id == "v28" and app_id == "A-001":
        assert cells[Layer.ENTITLEMENT].status is Result.COMMUNITY_REPORTED
        assert cells[Layer.APP_BACKEND].status is Result.CONFIRMED_WORKING
    else:
        assert cells[Layer.ENTITLEMENT].status is Result.UNKNOWN
        assert cells[Layer.APP_BACKEND].status is Result.UNKNOWN
    if firmware_id == "v31" and app_id == "A-002":
        assert cells[Layer.STORE_UI].status is Result.CONFIRMED_WORKING
    else:
        assert cells[Layer.STORE_UI].status is Result.UNKNOWN
