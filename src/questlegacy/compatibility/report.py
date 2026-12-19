"""Deterministic JSON and Markdown renderers for compatibility matrices."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Sequence

from ..research.confidence import Layer, Result
from .application_matrix import ApplicationMatrix, ApplicationMatrixRow
from .diagnostics import Diagnostic
from .firmware_matrix import FirmwareMatrix, FirmwareMatrixRow
from .layers import (
    MATRIX_LAYERS,
    LaunchPath,
    component_label,
)
from .profiles import FirmwareComponentRecord

COMPATIBILITY_SCHEMA_VERSION = "1"

COMPATIBILITY_LIMITATIONS = (
    (
        "No headset hardware was exercised; every matrix status comes from "
        "seeded observation rows, not from a live compatibility test."
    ),
    (
        "Unknown and not_tested cells propagate to an unknown launch-path "
        "status; missing evidence is never rendered as broken."
    ),
    (
        "community_reported observations remain community_reported and are "
        "never promoted to confirmed_working."
    ),
    (
        "Only observations that exactly cover the requested firmware and "
        "application can support a claim for that cell; generic or partial-"
        "scope claims stay unknown."
    ),
    (
        "Applications declaring SDK v51 or newer are excluded by the Quest 1 "
        "support-window hard filter and every layer stays unknown."
    ),
    (
        "The library/launcher path includes the store_ui layer; the direct-"
        "launch path does not. Meta-less provisioning can hide apps in the "
        "library until a third-party launcher is used."
    ),
)


def compatibility_to_dict(
    firmware_matrix: FirmwareMatrix, application_matrix: ApplicationMatrix
) -> dict[str, object]:
    return {
        "schema_version": COMPATIBILITY_SCHEMA_VERSION,
        "firmware_matrix": dataclasses.asdict(firmware_matrix),
        "application_matrix": dataclasses.asdict(application_matrix),
    }


def render_compatibility_json(
    firmware_matrix: FirmwareMatrix, application_matrix: ApplicationMatrix
) -> str:
    return (
        json.dumps(
            compatibility_to_dict(firmware_matrix, application_matrix),
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


def _md(value: object) -> str:
    if value is None:
        return "-"
    text = value.value if isinstance(value, Result | Layer) else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_md(value) for value in row) + " |")
    return lines


def _evidence(observation_ids: Sequence[str], source_ids: Sequence[str]) -> str:
    parts: list[str] = []
    if observation_ids:
        parts.append(", ".join(observation_ids))
    if source_ids:
        parts.append("sources " + ", ".join(source_ids))
    return "; ".join(parts) if parts else "-"


def _path_status_cell(
    row: FirmwareMatrixRow | ApplicationMatrixRow, path: LaunchPath
) -> str:
    for entry in row.launch_paths:
        if entry.path is path:
            return entry.status.value
    return Result.UNKNOWN.value


def _component_evidence(record: FirmwareComponentRecord) -> str:
    return _evidence(record.observation_ids, record.source_ids)


def _diagnostic_location(diagnostic: Diagnostic) -> str:
    parts: list[str] = []
    if diagnostic.layer is not None:
        parts.append(diagnostic.layer.value)
    if diagnostic.component is not None:
        parts.append(component_label(diagnostic.component))
    return ", ".join(parts) if parts else "-"


def _all_diagnostics(
    firmware_matrix: FirmwareMatrix, application_matrix: ApplicationMatrix
) -> list[Diagnostic]:
    collected: list[Diagnostic] = []
    collected.extend(firmware_matrix.diagnostics)
    for row in firmware_matrix.rows:
        collected.extend(row.diagnostics)
    collected.extend(application_matrix.diagnostics)
    for row in application_matrix.rows:
        collected.extend(row.diagnostics)
    return collected


def render_compatibility_markdown(
    firmware_matrix: FirmwareMatrix, application_matrix: ApplicationMatrix
) -> str:
    lines: list[str] = ["# Compatibility Matrices", "", "## Limitations", ""]
    lines.extend(f"- {limitation}" for limitation in COMPATIBILITY_LIMITATIONS)

    lines.extend(["", "## Firmware × layer matrix", ""])
    if not firmware_matrix.rows:
        lines.append("(no firmware profiles)")
    else:
        headers = [
            "Firmware",
            "Version",
            *(layer.value for layer in MATRIX_LAYERS),
            "Direct launch",
            "Library/launcher",
        ]
        table_rows: list[list[object]] = []
        for row in firmware_matrix.rows:
            cells = {cell.layer: cell.status.value for cell in row.cells}
            table_rows.append(
                [
                    row.firmware_id,
                    row.firmware_version,
                    *(
                        cells.get(layer, Result.UNKNOWN.value)
                        for layer in MATRIX_LAYERS
                    ),
                    _path_status_cell(row, LaunchPath.DIRECT_LAUNCH),
                    _path_status_cell(row, LaunchPath.LIBRARY_LAUNCHER),
                ]
            )
        lines.extend(_table(headers, table_rows))

    lines.extend(["", "## Firmware component model", ""])
    component_rows: list[list[object]] = []
    for row in firmware_matrix.rows:
        for record in row.components:
            component_rows.append(
                [
                    row.firmware_id,
                    record.label,
                    record.presence.value,
                    record.version,
                    ", ".join(record.dependency_labels) or "-",
                    _component_evidence(record),
                    record.confidence.value if record.confidence is not None else None,
                ]
            )
    if component_rows:
        lines.extend(
            _table(
                [
                    "Firmware",
                    "Component",
                    "Presence",
                    "Version",
                    "Depends on",
                    "Evidence",
                    "Confidence",
                ],
                component_rows,
            )
        )
    else:
        lines.append("(no component records)")

    lines.extend(["", "## Firmware × application × layer matrix", ""])
    if not application_matrix.rows:
        lines.append("(no firmware × application rows)")
    else:
        overview_rows: list[list[object]] = []
        for row in application_matrix.rows:
            sdk_label = (
                " ".join(part for part in (row.sdk_family, row.sdk_version) if part)
                or None
            )
            overview_rows.append(
                [
                    row.firmware_id,
                    row.application_id,
                    row.package_name,
                    sdk_label,
                    "yes" if row.in_scope else "no",
                    _path_status_cell(row, LaunchPath.DIRECT_LAUNCH),
                    _path_status_cell(row, LaunchPath.LIBRARY_LAUNCHER),
                ]
            )
        lines.extend(
            _table(
                [
                    "Firmware",
                    "Application",
                    "Package",
                    "SDK",
                    "In scope",
                    "Direct launch",
                    "Library/launcher",
                ],
                overview_rows,
            )
        )

        for row in application_matrix.rows:
            heading = (
                f"### Firmware {row.firmware_id} × {row.application_id} "
                f"({row.package_name})"
            )
            direct_label = (
                f"- Direct launch: {_path_status_cell(row, LaunchPath.DIRECT_LAUNCH)}"
            )
            library_label = (
                f"- Library/launcher: "
                f"{_path_status_cell(row, LaunchPath.LIBRARY_LAUNCHER)}"
            )
            lines.extend(
                [
                    "",
                    heading,
                    "",
                    f"- In scope: {'yes' if row.in_scope else 'no'}",
                    direct_label,
                    library_label,
                ]
            )
            if row.exclusion_reason is not None:
                lines.append(f"- Exclusion: {row.exclusion_reason}")
            if row.diagnostics:
                codes = ", ".join(
                    dict.fromkeys(
                        diagnostic.code.value for diagnostic in row.diagnostics
                    )
                )
                lines.append(f"- Diagnostic codes: {codes}")
            lines.append("")
            layer_rows: list[list[object]] = []
            for cell in row.cells:
                codes = ", ".join(
                    dict.fromkeys(
                        diagnostic.code.value for diagnostic in cell.diagnostics
                    )
                )
                layer_rows.append(
                    [
                        cell.layer.value,
                        cell.status.value,
                        cell.confidence.value if cell.confidence is not None else None,
                        cell.scope.value,
                        _evidence(cell.observation_ids, cell.source_ids),
                        codes or "-",
                    ]
                )
            lines.extend(
                _table(
                    [
                        "Layer",
                        "Status",
                        "Confidence",
                        "Scope",
                        "Evidence",
                        "Diagnostics",
                    ],
                    layer_rows,
                )
            )

    lines.extend(["", "## Diagnostics", ""])
    diagnostics = _all_diagnostics(firmware_matrix, application_matrix)
    if not diagnostics:
        lines.append("(none)")
    else:
        diagnostic_rows: list[list[object]] = []
        for diagnostic in diagnostics:
            diagnostic_rows.append(
                [
                    diagnostic.code.value,
                    diagnostic.scope,
                    diagnostic.firmware_id,
                    diagnostic.app_id,
                    _diagnostic_location(diagnostic),
                    diagnostic.message,
                    _evidence(diagnostic.observation_ids, diagnostic.source_ids),
                ]
            )
        lines.extend(
            _table(
                [
                    "Code",
                    "Scope",
                    "Firmware",
                    "Application",
                    "Layer/Component",
                    "Message",
                    "Evidence",
                ],
                diagnostic_rows,
            )
        )
    return "\n".join(lines).rstrip() + "\n"
