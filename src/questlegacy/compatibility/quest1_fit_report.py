"""Deterministic JSON and Markdown rendering for Quest 1 fit triage."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

from ..errors import EvidenceViolation
from ..protocols.redaction import has_sensitive, redact_text, redact_value
from .quest1_fit import Quest1FitReport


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


def render_fit_json(report: Quest1FitReport) -> str:
    return _checked_json(report.to_dict(), "Quest 1 fit report JSON")


def render_fit_markdown(report: Quest1FitReport) -> str:
    artifact = report.artifact
    lines = [f"# Quest 1 Fit Triage: {artifact.get('file_name', '-')}", ""]
    lines.append(f"- SHA-256: `{artifact.get('sha256', '-')}`")
    lines.append(f"- Size: {artifact.get('size_bytes', '-')} bytes")
    lines.append(f"- Package: `{report.package}`")
    version = report.version_name or "-"
    if report.version_code is not None:
        version = f"{version} ({report.version_code})"
    lines.append(f"- Version: {version}")
    lines.append(f"- Engine: `{report.engine}`")
    sdk = report.sdk_version or "not supplied"
    lines.append(f"- SDK version input: `{sdk}`")
    lines.append(f"- Overall: `{report.overall.value}`")
    lines.append("")

    lines.extend(["## Checks", ""])
    lines.extend(
        _table(
            ["Check", "Status", "Observed", "Detail"],
            [
                [check.label, check.status, check.observed, check.detail]
                for check in report.checks
            ],
        )
    )
    lines.append("")

    lines.extend(["## Summary", ""])
    lines.extend(
        _table(
            ["metric", "value"],
            [[key, value] for key, value in report.counts.items()],
        )
    )
    lines.append("")

    lines.extend(["## Server surface", ""])
    if report.server_families:
        lines.append(
            "Literal endpoint candidates grouped by host family. No connection "
            "was attempted; see Limitations."
        )
        lines.append("")
        lines.extend(
            _table(
                ["Family", "Endpoints", "Hosts", "Examples"],
                [
                    [
                        family.family,
                        family.endpoint_count,
                        family.host_count,
                        "; ".join(family.examples) or "-",
                    ]
                    for family in report.server_families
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
            "Quest 1 fit report Markdown: credential-shaped text survived "
            "rendering; refusing to emit report"
        )
    return rendered
