"""Deterministic JSON and Markdown renderers for SDK usage evidence."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

from ..errors import EvidenceViolation
from ..protocols.redaction import has_sensitive, redact_text, redact_value
from .usage import ObservedEvidence, SdkUsageReport


def _iter_strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from _iter_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_strings(item)


def _checked_json(payload: object, context: str) -> str:
    safe = redact_value(payload)
    for text in _iter_strings(safe):
        if has_sensitive(text):
            raise EvidenceViolation(
                f"{context}: credential-shaped text survived redaction; "
                "refusing to emit report"
            )
    rendered = json.dumps(safe, indent=2, ensure_ascii=False) + "\n"
    if has_sensitive(rendered):
        raise EvidenceViolation(
            f"{context}: credential-shaped text survived JSON rendering; "
            "refusing to emit report"
        )
    return rendered


def _cell(value: object) -> str:
    if value is None:
        text = "-"
    elif hasattr(value, "value"):
        text = str(value.value)
    else:
        text = str(value)
    return redact_text(text).replace("|", "\\|").replace("\n", " ")


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    return lines


def _scope(release_train: str | None, component: str | None) -> str:
    if release_train is None:
        return "archive-wide"
    if component is None:
        return release_train
    return f"{release_train} / {component}"


def _evidence_text(evidence: Sequence[ObservedEvidence]) -> str:
    parts = [f"{item.method.value} ({item.detail})" for item in evidence]
    return "; ".join(parts) if parts else "-"


def _detail(description: str | None, notes: str | None) -> str:
    if description and notes:
        return f"{description} ({notes})"
    return description or notes or "-"


def render_usage_json(report: SdkUsageReport) -> str:
    return _checked_json(report.to_dict(), "SDK usage report JSON")


def render_usage_markdown(report: SdkUsageReport) -> str:
    artifact = report.artifact
    lines = [f"# SDK Usage Evidence: {artifact.get('file_name', '-')}", ""]
    lines.append(f"- SHA-256: `{artifact.get('sha256', '-')}`")
    lines.append(f"- Size: {artifact.get('size_bytes', '-')} bytes")
    lines.append(f"- Package: `{report.package}`")
    version = report.version_name or "-"
    if report.version_code is not None:
        version = f"{version} ({report.version_code})"
    lines.append(f"- Version: {version}")
    lines.append(f"- Engine: `{report.engine}`")
    lines.append(f"- Registry version: `{report.registry_version}`")
    lines.append("")

    lines.extend(["## Summary", ""])
    lines.extend(
        _table(
            ["metric", "value"],
            [[key, value] for key, value in report.counts.items()],
        )
    )
    lines.append("")

    lines.extend(["## Matched documented API entries", ""])
    if report.matched:
        lines.extend(
            _table(
                [
                    "Symbol",
                    "Kind",
                    "Area",
                    "Status",
                    "Scope",
                    "Source",
                    "Confidence",
                    "Evidence",
                    "Detail",
                ],
                [
                    [
                        row.entry.symbol,
                        row.entry.kind,
                        row.entry.area,
                        row.entry.status,
                        _scope(row.release_train, row.component),
                        row.entry.source_id,
                        row.entry.confidence,
                        _evidence_text(row.evidence),
                        _detail(row.entry.description, row.entry.notes),
                    ]
                    for row in report.matched
                ],
            )
        )
    else:
        lines.append("(none)")
    lines.append("")

    lines.extend(["## Unobserved documented API entries", ""])
    if report.unobserved:
        lines.append(
            "No matching symbol was present in the scanned DEX tables or "
            "exported ELF symbols. This is not evidence of absence or non-use; "
            "see Limitations."
        )
        lines.append("")
        lines.extend(
            _table(
                [
                    "Symbol",
                    "Kind",
                    "Area",
                    "Status",
                    "Scope",
                    "Source",
                    "Confidence",
                    "Detail",
                ],
                [
                    [
                        row.entry.symbol,
                        row.entry.kind,
                        row.entry.area,
                        row.entry.status,
                        _scope(row.release_train, row.component),
                        row.entry.source_id,
                        row.entry.confidence,
                        _detail(row.entry.description, row.entry.notes),
                    ]
                    for row in report.unobserved
                ],
            )
        )
    else:
        lines.append("(none)")
    lines.append("")

    lines.extend(["## Unregistered SDK-family symbols", ""])
    if report.unregistered_symbols:
        lines.extend(
            _table(
                ["Symbol", "Evidence"],
                [
                    [row.symbol, _evidence_text(row.evidence)]
                    for row in report.unregistered_symbols
                ],
            )
        )
    else:
        lines.append("(none)")
    lines.append("")

    lines.extend(["## Limitations", ""])
    lines.extend(f"- {limitation}" for limitation in report.limitations)
    rendered = redact_text("\n".join(lines).rstrip() + "\n")
    if has_sensitive(rendered):
        raise EvidenceViolation(
            "SDK usage report Markdown: credential-shaped text survived "
            "rendering; refusing to emit report"
        )
    return rendered
