"""Deterministic JSON and Markdown rendering of an APK analysis."""

from __future__ import annotations

import json
from typing import Any

from ..protocols.redaction import redact_text
from .analyzer import ApkAnalysis


def render_json(analysis: ApkAnalysis) -> str:
    return json.dumps(analysis.to_dict(), indent=2, ensure_ascii=False) + "\n"


def _cell(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, (list, tuple)):
        text = ", ".join(_cell(item) for item in value) if value else "-"
    else:
        text = str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    return lines


def _manifest_section(analysis: ApkAnalysis) -> list[str]:
    manifest = analysis.manifest
    lines = ["## Manifest", ""]
    lines.extend(
        _table(
            ["field", "value"],
            [
                ["package", manifest.package],
                ["versionName", manifest.version_name],
                ["versionCode", manifest.version_code],
                ["minSdk", manifest.min_sdk],
                ["targetSdk", manifest.target_sdk],
                ["compileSdk", manifest.compile_sdk],
                ["application name", manifest.application_name],
                ["application label", manifest.application_label],
                ["launcher activity", manifest.launcher_activity],
            ],
        )
    )
    lines.append("")
    lines.append("### Permissions")
    lines.append("")
    if manifest.permissions:
        lines.extend(f"- `{permission}`" for permission in manifest.permissions)
    else:
        lines.append("_None declared._")
    lines.append("")
    lines.append("### Components")
    lines.append("")
    if manifest.components:
        rows = []
        for component in manifest.components:
            intents = "; ".join(
                " ".join(f.actions)
                + (f" [{', '.join(f.categories)}]" if f.categories else "")
                for f in component.intent_filters
            )
            rows.append(
                [
                    component.kind,
                    component.name,
                    component.exported,
                    len(component.intent_filters),
                    intents or None,
                ]
            )
        lines.extend(_table(["kind", "name", "exported", "filters", "intents"], rows))
    else:
        lines.append("_None declared._")
    lines.append("")
    if manifest.meta_data:
        lines.append("### Application meta-data")
        lines.append("")
        lines.extend(
            _table(
                ["name", "value"],
                [[meta.name, meta.value] for meta in manifest.meta_data],
            )
        )
        lines.append("")
    if manifest.uses_features or manifest.uses_native_libraries:
        lines.append("### Uses-feature / uses-native-library")
        lines.append("")
        rows = [
            [
                "uses-feature",
                feature.name or f"glEsVersion={feature.gl_es_version}",
                feature.required,
            ]
            for feature in manifest.uses_features
        ]
        rows.extend(
            ["uses-native-library", library.name, library.required]
            for library in manifest.uses_native_libraries
        )
        lines.extend(_table(["kind", "name", "required"], rows))
        lines.append("")
    return lines


def _dex_section(analysis: ApkAnalysis) -> list[str]:
    lines = ["## DEX", ""]
    if not analysis.dex:
        lines.append("_No readable DEX file._")
        lines.append("")
        return lines
    lines.extend(
        _table(
            ["entry", "version", "strings", "types", "methods"],
            [
                [
                    entry["entry"],
                    entry["version"],
                    entry["string_count"],
                    entry["type_count"],
                    entry["method_count"],
                ]
                for entry in analysis.dex
            ],
        )
    )
    lines.append("")
    return lines


def _native_section(analysis: ApkAnalysis) -> list[str]:
    lines = ["## Native libraries", ""]
    if not analysis.native_libraries:
        lines.append("_No ELF shared libraries under lib/<abi>/._")
        lines.append("")
        return lines
    for library in analysis.native_libraries:
        info = library.info
        lines.append(f"### `{library.path}`")
        lines.append("")
        lines.append(f"- ABI: `{library.abi}`")
        lines.append(f"- Size: {library.size} bytes")
        lines.append(f"- SHA-256: `{library.sha256}`")
        lines.append(
            f"- Machine: {info.machine} ({info.bitness}-bit {info.endian}-endian)"
        )
        lines.append(f"- SONAME: {_cell(info.soname)}")
        lines.append(f"- DT_NEEDED: {_cell(info.needed)}")
        lines.append(f"- Exported symbols: {info.exported_symbol_count}")
        if info.notable_symbols:
            lines.append(
                "- Notable exported symbols: "
                + ", ".join(f"`{symbol}`" for symbol in info.notable_symbols)
            )
        if info.issues:
            lines.append("- ELF notes: " + "; ".join(info.issues))
        lines.append("")
    return lines


def _engine_section(analysis: ApkAnalysis) -> list[str]:
    engine = analysis.engine
    lines = ["## Engine", ""]
    lines.append(f"- Inferred engine: `{engine.engine}`")
    lines.append(f"- Components: {_cell(list(engine.components))}")
    lines.append("")
    if engine.markers:
        lines.extend(
            _table(
                ["marker", "method", "confidence"],
                [[m.value, m.method.value, m.confidence.value] for m in engine.markers],
            )
        )
        lines.append("")
    else:
        lines.append("_No engine marker paths found._")
        lines.append("")
    return lines


def _presence_tables(sdk: Any) -> list[str]:
    lines: list[str] = []
    for title, items in (
        ("String presence", sdk.string_presence),
        ("Type presence", sdk.type_presence),
        ("Method presence", sdk.method_presence),
    ):
        lines.append(f"### {title}")
        lines.append("")
        if not items:
            lines.append("_No matches._")
            lines.append("")
            continue
        lines.extend(
            _table(
                ["pattern", "distinct", "examples", "method", "confidence"],
                [
                    [
                        item.pattern,
                        item.count,
                        list(item.examples),
                        item.method.value,
                        item.confidence.value,
                    ]
                    for item in items
                ],
            )
        )
        lines.append("")
    return lines


def _sdk_section(analysis: ApkAnalysis) -> list[str]:
    sdk = analysis.sdk_indicators
    lines = ["## Platform SDK indicators", ""]
    lines.extend(_presence_tables(sdk))
    lines.append("### Totals")
    lines.append("")
    lines.extend(_table(["metric", "value"], [[k, v] for k, v in sdk.totals.items()]))
    lines.append("")
    if sdk.native_libraries:
        lines.append("### Native SDK libraries")
        lines.append("")
        lines.extend(
            _table(
                ["library", "method", "confidence", "detail"],
                [
                    [f.value, f.method.value, f.confidence.value, f.detail]
                    for f in sdk.native_libraries
                ],
            )
        )
        lines.append("")
    if sdk.native_symbols:
        lines.append("### Exported SDK-like symbols")
        lines.append("")
        lines.extend(
            _table(
                ["symbol", "library", "method", "confidence"],
                [
                    [f.value, f.detail, f.method.value, f.confidence.value]
                    for f in sdk.native_symbols
                ],
            )
        )
        lines.append("")
    lines.append("### Observed SDK symbols")
    lines.append("")
    if sdk.symbol_evidence:
        lines.extend(
            _table(
                ["symbol", "method", "origin", "confidence"],
                [
                    [row.symbol, row.method.value, row.detail, row.confidence.value]
                    for row in sdk.symbol_evidence
                ],
            )
        )
        if sdk.symbol_evidence_truncated:
            lines.append("")
            lines.append("_Symbol evidence table truncated at the analyzer ceiling._")
    else:
        lines.append("_None._")
    lines.append("")
    return lines


def _endpoint_section(analysis: ApkAnalysis) -> list[str]:
    lines = ["## Endpoints", ""]
    if not analysis.endpoints:
        lines.append("_No URL or known-domain host candidates found._")
        lines.append("")
        return lines
    lines.extend(
        _table(
            ["value", "host", "family", "sources", "methods", "confidence"],
            [
                [
                    endpoint.value,
                    endpoint.host,
                    endpoint.family,
                    list(endpoint.sources),
                    [method.value for method in endpoint.methods],
                    endpoint.confidence.value,
                ]
                for endpoint in analysis.endpoints
            ],
        )
    )
    lines.append("")
    return lines


def render_markdown(analysis: ApkAnalysis) -> str:
    artifact = analysis.artifact
    lines = [f"# APK Analysis: {artifact['file_name']}", ""]
    lines.append(f"- SHA-256: `{artifact['sha256']}`")
    lines.append(f"- Size: {artifact['size_bytes']} bytes")
    lines.append(f"- Zip entries: {artifact['entry_count']}")
    lines.append(f"- Redactions applied: {analysis.redactions_applied}")
    lines.append("")
    lines.extend(_manifest_section(analysis))
    lines.extend(_dex_section(analysis))
    lines.extend(_native_section(analysis))
    lines.extend(_engine_section(analysis))
    lines.extend(_sdk_section(analysis))
    lines.extend(_endpoint_section(analysis))

    lines.append("## Issues")
    lines.append("")
    if analysis.issues:
        lines.extend(
            _table(
                ["stage", "entry", "message"],
                [
                    [issue.stage, issue.entry, issue.message]
                    for issue in analysis.issues
                ],
            )
        )
    else:
        lines.append("_None._")
    lines.append("")

    lines.append("## Limitations")
    lines.append("")
    lines.extend(f"- {limitation}" for limitation in analysis.limitations)
    lines.append("")
    # Final render safety net; usually idempotent because fields are already
    # redacted at extraction, but guarantees a raw value never reaches stdout.
    return redact_text("\n".join(lines))
