"""Firmware × application × layer compatibility matrix.

Uses the same conservative cell evaluator as the firmware matrix. An
application whose recorded SDK version is v51 or newer is excluded by the Quest
1 support-window hard filter: every layer stays unknown even if an observation
row claims otherwise.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from ..database.models import Application, Firmware
from ..research.confidence import Layer, Result
from ..research.observations import Observation
from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    sdk_v51_excluded_diagnostic,
    store_ui_account_dependency_diagnostic,
)
from .firmware_matrix import (
    EvidenceScope,
    LaunchPathStatus,
    MatrixCell,
    build_launch_paths,
    evaluate_cell,
    is_unresolved,
)
from .layers import MATRIX_LAYERS, LaunchPath, launch_path_layers

SDK_V51_DROP_MAJOR = 51
_SDK_VERSION_RE = re.compile(r"^\s*[vV]?\s*(\d+)")


def parse_sdk_major(version: str | None) -> int | None:
    if version is None or not version.strip():
        return None
    match = _SDK_VERSION_RE.match(version)
    if match is None:
        return None
    return int(match.group(1))


def _v51_evidence(observations: Sequence[Observation]) -> tuple[str, ...]:
    return tuple(
        sorted(
            observation.id
            for observation in observations
            if "v51" in observation.feature.lower()
            or "v51" in (observation.notes or "").lower()
        )
    )


def _app_sort_key(application: Application) -> tuple[str, str]:
    return (application.id.lower(), application.id)


@dataclass(frozen=True, slots=True)
class ApplicationMatrixRow:
    firmware_id: str
    application_id: str
    package_name: str
    sdk_family: str | None
    sdk_version: str | None
    in_scope: bool
    exclusion_reason: str | None
    cells: tuple[MatrixCell, ...]
    launch_paths: tuple[LaunchPathStatus, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class ApplicationMatrix:
    rows: tuple[ApplicationMatrixRow, ...]
    diagnostics: tuple[Diagnostic, ...]


def _unknown_paths() -> tuple[LaunchPathStatus, ...]:
    return tuple(
        LaunchPathStatus(
            path=path,
            status=Result.UNKNOWN,
            layers=launch_path_layers(path),
            blocking_layers=launch_path_layers(path),
            diagnostics=(),
        )
        for path in LaunchPath
    )


def _excluded_cells() -> tuple[MatrixCell, ...]:
    return tuple(
        MatrixCell(
            layer=layer,
            status=Result.UNKNOWN,
            confidence=None,
            scope=EvidenceScope.EXCLUDED,
            observation_ids=(),
            source_ids=(),
            diagnostics=(),
        )
        for layer in MATRIX_LAYERS
    )


def build_application_matrix(
    firmwares: Sequence[Firmware],
    applications: Sequence[Application],
    observations: Sequence[Observation],
) -> ApplicationMatrix:
    if not firmwares or not applications:
        diagnostics: list[Diagnostic] = []
        if not firmwares:
            diagnostics.append(
                Diagnostic(
                    code=DiagnosticCode.NO_FIRMWARE_PROFILES,
                    scope="matrix",
                    message=(
                        "No firmware profiles are registered in the seed data; "
                        "firmware × application × layer cells cannot be built."
                    ),
                )
            )
        if not applications:
            diagnostics.append(
                Diagnostic(
                    code=DiagnosticCode.NO_APPLICATIONS_REGISTERED,
                    scope="matrix",
                    message=(
                        "No application records are registered in the data "
                        "directory; firmware × application × layer cells stay "
                        "unknown until applications are seeded."
                    ),
                )
            )
        return ApplicationMatrix(rows=(), diagnostics=tuple(diagnostics))

    v51_ids = _v51_evidence(observations)
    rows: list[ApplicationMatrixRow] = []
    for firmware in sorted(firmwares, key=lambda item: item.id.lower()):
        for application in sorted(applications, key=_app_sort_key):
            row_diagnostics: list[Diagnostic] = []
            sdk_major = parse_sdk_major(application.sdk_version)
            excluded = sdk_major is not None and sdk_major >= SDK_V51_DROP_MAJOR
            exclusion_reason: str | None = None

            if excluded:
                assert application.sdk_version is not None
                exclusion_diag = sdk_v51_excluded_diagnostic(
                    firmware.id,
                    application.id,
                    application.sdk_version,
                    v51_ids,
                )
                exclusion_reason = exclusion_diag.message
                row_diagnostics.append(exclusion_diag)
                cells = _excluded_cells()
                launch_paths = _unknown_paths()
            else:
                if application.sdk_version is None or not (
                    application.sdk_version.strip()
                ):
                    row_diagnostics.append(
                        Diagnostic(
                            code=DiagnosticCode.SDK_VERSION_MISSING,
                            scope="application",
                            firmware_id=firmware.id,
                            app_id=application.id,
                            message=(
                                f"Application {application.id} has no recorded "
                                "sdk_version; the v51+ Quest 1 exclusion filter "
                                "cannot be evaluated from the record. Evidence "
                                "is evaluated without assuming exclusion."
                            ),
                        )
                    )
                elif sdk_major is None:
                    row_diagnostics.append(
                        Diagnostic(
                            code=DiagnosticCode.SDK_VERSION_UNPARSED,
                            scope="application",
                            firmware_id=firmware.id,
                            app_id=application.id,
                            message=(
                                f"Application {application.id} has sdk_version "
                                f"{application.sdk_version!r}, which does not "
                                "start with a numeric major version; the v51+ "
                                "exclusion filter was not applied."
                            ),
                        )
                    )

                cells = tuple(
                    evaluate_cell(
                        layer,
                        observations,
                        firmware_id=firmware.id,
                        app_id=application.id,
                    )
                    for layer in MATRIX_LAYERS
                )
                for cell in cells:
                    row_diagnostics.extend(cell.diagnostics)
                launch_paths = build_launch_paths(cells, firmware.id, application.id)
                for path_status in launch_paths:
                    row_diagnostics.extend(path_status.diagnostics)
                store_ui = next(cell for cell in cells if cell.layer is Layer.STORE_UI)
                if is_unresolved(store_ui.status):
                    row_diagnostics.append(
                        store_ui_account_dependency_diagnostic(
                            firmware.id,
                            application.id,
                            observation_ids=store_ui.observation_ids,
                        )
                    )

            rows.append(
                ApplicationMatrixRow(
                    firmware_id=firmware.id,
                    application_id=application.id,
                    package_name=application.package_name,
                    sdk_family=application.sdk_family,
                    sdk_version=application.sdk_version,
                    in_scope=not excluded,
                    exclusion_reason=exclusion_reason,
                    cells=cells,
                    launch_paths=launch_paths,
                    diagnostics=tuple(row_diagnostics),
                )
            )
    return ApplicationMatrix(rows=tuple(rows), diagnostics=())
