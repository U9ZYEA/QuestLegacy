"""Deterministic JSON and Markdown renderers for adapter metadata and mock probes."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Sequence

from ..errors import EvidenceViolation
from ..protocols.redaction import has_sensitive
from .catalog import AdapterCatalog, InterfaceSpec
from .mock import MockProbeReport


def _ensure_clean(output: str, context: str) -> str:
    if has_sensitive(output):
        raise EvidenceViolation(
            f"{context}: credential-shaped text survived rendering; output refused"
        )
    return output


def catalog_to_dict(catalog: AdapterCatalog) -> dict[str, object]:
    return dataclasses.asdict(catalog)


def mock_probe_to_dict(report: MockProbeReport) -> dict[str, object]:
    return dataclasses.asdict(report)


def render_catalog_json(catalog: AdapterCatalog) -> str:
    output = json.dumps(catalog_to_dict(catalog), indent=2, ensure_ascii=False) + "\n"
    return _ensure_clean(output, "adapter catalog JSON")


def render_mock_probe_json(report: MockProbeReport) -> str:
    output = json.dumps(mock_probe_to_dict(report), indent=2, ensure_ascii=False) + "\n"
    return _ensure_clean(output, "mock probe JSON")


def _cell(value: object) -> str:
    if value is None:
        return "-"
    text = value.value if hasattr(value, "value") else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    return lines


def _interface_section(spec: InterfaceSpec) -> list[str]:
    lines = [
        f"### {spec.interface}",
        "",
        spec.purpose,
        "",
    ]
    for method in spec.methods:
        lines.append(f"- `{method.signature}` - {method.description}")
    lines.append("")
    for guarantee in spec.guarantees:
        lines.append(f"- Guarantee: {guarantee}")
    lines.append("")
    return lines


def render_catalog_markdown(catalog: AdapterCatalog) -> str:
    lines: list[str] = ["# Adapter Interfaces", "", "## Guarantees", ""]
    lines.extend(f"- {item}" for item in catalog.guarantees)

    lines.extend(
        [
            "",
            "## Interfaces",
            "",
        ]
    )
    interface_rows = [
        [
            spec.interface,
            ", ".join(layer.value for layer in spec.layers),
            spec.purpose,
        ]
        for spec in catalog.interfaces
    ]
    lines.extend(_table(["Interface", "Layers", "Purpose"], interface_rows))

    lines.extend(["", "## Interface details", ""])
    for spec in catalog.interfaces:
        lines.extend(_interface_section(spec))

    lines.extend(["## Shipped mock adapters", ""])
    adapter_rows = [
        [
            adapter.adapter_id,
            adapter.interface,
            adapter.kind.value,
            adapter.layer.value if adapter.layer is not None else None,
            "yes" if adapter.network_access else "no",
            "yes" if adapter.credential_storage else "no",
            adapter.notes,
        ]
        for adapter in catalog.shipped_adapters
    ]
    lines.extend(
        _table(
            [
                "Adapter",
                "Interface",
                "Kind",
                "Layer",
                "Network access",
                "Credential storage",
                "Notes",
            ],
            adapter_rows,
        )
    )

    lines.extend(["", "## Requirements for authorized integration testing", ""])
    for requirement in catalog.integration_requirements:
        lines.append(
            f"- **{requirement.code} {requirement.title}** - {requirement.detail}"
        )

    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {item}" for item in catalog.limitations)
    output = "\n".join(lines).rstrip() + "\n"
    return _ensure_clean(output, "adapter catalog Markdown")


def _probe_provenance_label(report: MockProbeReport) -> str:
    return report.provenance.value


def render_mock_probe_markdown(report: MockProbeReport) -> str:
    lines: list[str] = [
        "# Mock Probe Report",
        "",
        f"- Scenario: `{report.scenario_id}`",
        f"- Description: {report.description}",
        f"- Firmware: `{report.firmware_id}`",
        f"- Synthetic: {'yes' if report.synthetic else 'no'}",
        f"- Provenance: `{_probe_provenance_label(report)}`",
        "",
        "## Limitations",
        "",
    ]
    lines.extend(f"- {item}" for item in report.limitations)

    lines.extend(["", "## Session probe", ""])
    session = report.session
    lines.extend(
        _table(
            ["Firmware", "Layer", "State", "Provenance", "Notes"],
            [
                [
                    session.firmware_id,
                    session.layer.value,
                    session.state,
                    session.provenance,
                    session.notes,
                ]
            ],
        )
    )

    lines.extend(["", "## Application probes", ""])
    if not report.applications:
        lines.append("(no applications in scenario)")
    else:
        rows = [
            [
                entry.app_id,
                entry.package_name,
                entry.platform_init.state,
                entry.entitlement.state,
                entry.entitlement.mechanism,
                "yes" if entry.entitlement.network_used else "no",
                entry.library.state,
                entry.library.launcher,
                entry.backend_auth.state,
            ]
            for entry in report.applications
        ]
        lines.extend(
            _table(
                [
                    "Application",
                    "Package",
                    "Platform init",
                    "Entitlement",
                    "Mechanism",
                    "Network used",
                    "Library",
                    "Launcher",
                    "Backend auth",
                ],
                rows,
            )
        )
        lines.extend(["", "## Layer detail", ""])
        for entry in report.applications:
            lines.extend(
                [
                    f"### {entry.app_id} ({entry.package_name})",
                    "",
                    (
                        f"- device_session: `{entry.app_id}` session reported "
                        f"separately at firmware scope."
                    ),
                    (
                        f"- platform_init: `{entry.platform_init.state.value}` "
                        f"(is_error={entry.platform_init.message_error}) - "
                        f"{entry.platform_init.notes}"
                    ),
                    (
                        f"- entitlement: `{entry.entitlement.state.value}`, "
                        f"mechanism `{entry.entitlement.mechanism.value}`, "
                        f"network_used={'yes' if entry.entitlement.network_used else 'no'} - "
                        f"{entry.entitlement.notes}"
                    ),
                    (
                        f"- store_ui: `{entry.library.state.value}`, launcher "
                        f"`{entry.library.launcher.value}` - {entry.library.notes}"
                    ),
                    (
                        f"- app_backend: `{entry.backend_auth.state.value}` - "
                        f"{entry.backend_auth.notes}"
                    ),
                    "",
                ]
            )
        lines.pop()

    output = "\n".join(lines).rstrip() + "\n"
    return _ensure_clean(output, "mock probe Markdown")
