"""Firmware × layer compatibility matrix with unknown propagation.

Evidence selection is deterministic and conservative:

* Observations are filtered by layer, firmware scope, and (for application
  cells) application scope; a firmware-scoped observation never applies to a
  different firmware, and an application-scoped observation never applies to a
  different application.
* The most specific scope tier wins. A claim result (confirmed_working,
  partially_working, broken, community_reported) is only accepted when the
  observation exactly covers the requested firmware and application; unscoped
  or partially scoped claims stay unknown.
* Missing or non-informative layers propagate unknown into launch-path status;
  they are never collapsed into broken or partially working.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from ..database.models import Firmware
from ..research.confidence import Confidence, Layer, Result
from ..research.observations import Observation
from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    claim_scope_insufficient_diagnostic,
    community_report_diagnostic,
    conflicting_results_diagnostic,
    no_observation_diagnostic,
    observation_not_tested_diagnostic,
    observation_unknown_diagnostic,
    store_ui_account_dependency_diagnostic,
    unknown_propagation_diagnostic,
)
from .layers import (
    MATRIX_LAYERS,
    LaunchPath,
    launch_path_layers,
)
from .profiles import (
    FirmwareComponentRecord,
    build_firmware_components,
    component_diagnostics,
)

UNRESOLVED_RESULTS = frozenset({Result.UNKNOWN, Result.NOT_TESTED})
_CLAIM_RESULTS = frozenset(
    {
        Result.CONFIRMED_WORKING,
        Result.PARTIALLY_WORKING,
        Result.BROKEN,
        Result.COMMUNITY_REPORTED,
    }
)
_WORKING_SIGNALS = frozenset(
    {
        Result.CONFIRMED_WORKING,
        Result.PARTIALLY_WORKING,
        Result.COMMUNITY_REPORTED,
    }
)
_RESULT_RANK = {
    Result.CONFIRMED_WORKING: 5,
    Result.PARTIALLY_WORKING: 4,
    Result.BROKEN: 3,
    Result.COMMUNITY_REPORTED: 2,
    Result.UNKNOWN: 1,
    Result.NOT_TESTED: 0,
}
# Weakest-to-strongest provenance ordering. When several observations support
# the same status, the cell reports the least confident supporting class so the
# matrix never overstates its evidence.
_CONFIDENCE_STRENGTH = {
    Confidence.UNVERIFIED: 0,
    Confidence.HYPOTHESIS: 1,
    Confidence.REPORTED: 2,
    Confidence.DOCUMENTED: 3,
    Confidence.OBSERVED: 4,
}


class EvidenceScope(StrEnum):
    EXACT = "exact"
    FIRMWARE_ONLY = "firmware_only"
    APP_ONLY = "app_only"
    GENERIC = "generic"
    NONE = "none"
    EXCLUDED = "excluded"


@dataclass(frozen=True, slots=True)
class MatrixCell:
    layer: Layer
    status: Result
    confidence: Confidence | None
    scope: EvidenceScope
    observation_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class LaunchPathStatus:
    path: LaunchPath
    status: Result
    layers: tuple[Layer, ...]
    blocking_layers: tuple[Layer, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class FirmwareMatrixRow:
    firmware_id: str
    firmware_version: str
    components: tuple[FirmwareComponentRecord, ...]
    cells: tuple[MatrixCell, ...]
    launch_paths: tuple[LaunchPathStatus, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class FirmwareMatrix:
    rows: tuple[FirmwareMatrixRow, ...]
    diagnostics: tuple[Diagnostic, ...]


def is_unresolved(status: Result) -> bool:
    return status in UNRESOLVED_RESULTS


def _natural_key(value: str) -> tuple[tuple[int, int | str], ...]:
    parts: list[tuple[int, int | str]] = []
    for piece in re.split(r"(\d+)", value):
        if not piece:
            continue
        parts.append((0, int(piece)) if piece.isdigit() else (1, piece.lower()))
    return tuple(parts)


def _scope_match(
    observation: Observation, firmware_id: str, app_id: str | None
) -> tuple[int, EvidenceScope, bool] | None:
    """Return (specificity tier, scope, exact) or None when out of scope."""
    firmware_exact = observation.firmware_id == firmware_id
    if app_id is None:
        if observation.app_id is not None:
            return None
        if observation.firmware_id is not None and not firmware_exact:
            return None
        if firmware_exact:
            return (2, EvidenceScope.EXACT, True)
        return (0, EvidenceScope.GENERIC, False)

    application_exact = observation.app_id == app_id
    if observation.firmware_id is not None and not firmware_exact:
        return None
    if observation.app_id is not None and not application_exact:
        return None
    if firmware_exact and application_exact:
        return (3, EvidenceScope.EXACT, True)
    if firmware_exact:
        return (2, EvidenceScope.FIRMWARE_ONLY, False)
    if application_exact:
        return (1, EvidenceScope.APP_ONLY, False)
    return (0, EvidenceScope.GENERIC, False)


def evaluate_cell(
    layer: Layer,
    observations: Sequence[Observation],
    *,
    firmware_id: str,
    app_id: str | None = None,
) -> MatrixCell:
    candidates: list[tuple[int, EvidenceScope, bool, Observation]] = []
    excluded_count = 0
    for observation in observations:
        if observation.layer is not layer:
            continue
        matched = _scope_match(observation, firmware_id, app_id)
        if matched is None:
            excluded_count += 1
            continue
        tier, scope, exact = matched
        candidates.append((tier, scope, exact, observation))

    if not candidates:
        diagnostic = no_observation_diagnostic(
            firmware_id, app_id, layer, excluded_count=excluded_count
        )
        return MatrixCell(
            layer=layer,
            status=Result.UNKNOWN,
            confidence=None,
            scope=EvidenceScope.NONE,
            observation_ids=(),
            source_ids=(),
            diagnostics=(diagnostic,),
        )

    highest_tier = max(entry[0] for entry in candidates)
    selected = sorted(
        (entry for entry in candidates if entry[0] == highest_tier),
        key=lambda entry: entry[3].id,
    )
    scope = selected[0][1]
    exact = selected[0][2]
    selected_observations = tuple(entry[3] for entry in selected)
    observation_ids = tuple(observation.id for observation in selected_observations)
    source_ids = tuple(
        sorted({observation.source_id for observation in selected_observations})
    )
    statuses = {observation.result for observation in selected_observations}
    diagnostics: list[Diagnostic] = []

    if (statuses & _CLAIM_RESULTS) and not exact:
        status = Result.UNKNOWN
        diagnostics.append(
            claim_scope_insufficient_diagnostic(
                firmware_id,
                app_id,
                layer,
                scope.value,
                observation_ids,
            )
        )
    elif (statuses & _CLAIM_RESULTS) and (
        Result.BROKEN in statuses and (statuses & _WORKING_SIGNALS)
    ):
        status = Result.UNKNOWN
        diagnostics.append(
            conflicting_results_diagnostic(
                firmware_id,
                app_id,
                layer,
                observation_ids,
                sorted(statuses, key=lambda item: _RESULT_RANK[item]),
            )
        )
    elif statuses & _CLAIM_RESULTS:
        status = max(statuses, key=lambda item: _RESULT_RANK[item])
    elif Result.UNKNOWN in statuses:
        status = Result.UNKNOWN
    else:
        status = Result.NOT_TESTED

    if status is Result.UNKNOWN and not diagnostics:
        diagnostics.append(
            observation_unknown_diagnostic(firmware_id, app_id, layer, observation_ids)
        )
    elif status is Result.NOT_TESTED:
        diagnostics.append(
            observation_not_tested_diagnostic(
                firmware_id, app_id, layer, observation_ids
            )
        )
    elif status is Result.COMMUNITY_REPORTED:
        diagnostics.append(
            community_report_diagnostic(firmware_id, app_id, layer, observation_ids)
        )

    supporting = [
        observation
        for observation in selected_observations
        if observation.result is status
    ] or list(selected_observations)
    weakest = min(
        supporting,
        key=lambda observation: (
            _CONFIDENCE_STRENGTH[observation.confidence],
            observation.id,
        ),
    )
    return MatrixCell(
        layer=layer,
        status=status,
        confidence=weakest.confidence,
        scope=scope,
        observation_ids=observation_ids,
        source_ids=source_ids,
        diagnostics=tuple(diagnostics),
    )


def propagate_status(
    cells: Sequence[MatrixCell], layers: Sequence[Layer]
) -> tuple[Result, tuple[Layer, ...]]:
    by_layer = {cell.layer: cell for cell in cells}
    blocking = tuple(
        layer
        for layer in layers
        if layer not in by_layer or is_unresolved(by_layer[layer].status)
    )
    if blocking:
        return Result.UNKNOWN, blocking

    statuses = [by_layer[layer].status for layer in layers]
    if all(status is Result.CONFIRMED_WORKING for status in statuses):
        return Result.CONFIRMED_WORKING, ()
    if any(status is Result.BROKEN for status in statuses):
        return Result.BROKEN, ()
    if any(status is Result.PARTIALLY_WORKING for status in statuses):
        return Result.PARTIALLY_WORKING, ()
    if any(status is Result.COMMUNITY_REPORTED for status in statuses):
        return Result.COMMUNITY_REPORTED, ()
    # Defensive only: every enum member is handled above.
    return Result.UNKNOWN, tuple(layers)


def build_launch_paths(
    cells: Sequence[MatrixCell],
    firmware_id: str,
    app_id: str | None,
) -> tuple[LaunchPathStatus, ...]:
    results: list[LaunchPathStatus] = []
    for path in LaunchPath:
        layers = launch_path_layers(path)
        status, blocking = propagate_status(cells, layers)
        diagnostics: tuple[Diagnostic, ...] = ()
        if blocking:
            diagnostics = (
                unknown_propagation_diagnostic(firmware_id, app_id, path, blocking),
            )
        results.append(
            LaunchPathStatus(
                path=path,
                status=status,
                layers=layers,
                blocking_layers=blocking,
                diagnostics=diagnostics,
            )
        )
    return tuple(results)


def _store_ui_cell(cells: Sequence[MatrixCell]) -> MatrixCell:
    return next(cell for cell in cells if cell.layer is Layer.STORE_UI)


def build_firmware_matrix(
    firmwares: Sequence[Firmware],
    observations: Sequence[Observation],
) -> FirmwareMatrix:
    if not firmwares:
        diagnostic = Diagnostic(
            code=DiagnosticCode.NO_FIRMWARE_PROFILES,
            scope="matrix",
            message=(
                "No firmware profiles are registered in the seed data; the "
                "firmware × layer matrix has no rows and compatibility stays "
                "unknown."
            ),
        )
        return FirmwareMatrix(rows=(), diagnostics=(diagnostic,))

    rows: list[FirmwareMatrixRow] = []
    for firmware in sorted(firmwares, key=lambda item: _natural_key(item.id)):
        components = build_firmware_components(firmware)
        row_diagnostics: list[Diagnostic] = list(
            component_diagnostics(firmware, components)
        )
        cells: list[MatrixCell] = []
        for layer in MATRIX_LAYERS:
            cell = evaluate_cell(
                layer,
                observations,
                firmware_id=firmware.id,
                app_id=None,
            )
            cells.append(cell)
            row_diagnostics.extend(cell.diagnostics)
        cell_tuple = tuple(cells)
        launch_paths = build_launch_paths(cell_tuple, firmware.id, None)
        for path_status in launch_paths:
            row_diagnostics.extend(path_status.diagnostics)
        store_ui = _store_ui_cell(cell_tuple)
        if is_unresolved(store_ui.status):
            row_diagnostics.append(
                store_ui_account_dependency_diagnostic(
                    firmware.id,
                    None,
                    observation_ids=store_ui.observation_ids,
                )
            )
        rows.append(
            FirmwareMatrixRow(
                firmware_id=firmware.id,
                firmware_version=firmware.version,
                components=components,
                cells=cell_tuple,
                launch_paths=launch_paths,
                diagnostics=tuple(row_diagnostics),
            )
        )
    return FirmwareMatrix(rows=tuple(rows), diagnostics=())
