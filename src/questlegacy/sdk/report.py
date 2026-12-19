"""Deterministic Markdown and JSON renderers for SDK registry views."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Sequence

from .compare import ApiStatusDelta, SdkComparison
from .models import ApiEntry, SdkVersion
from .registry import SdkRegistry, require_train

REGISTRY_LIMITATIONS = (
    (
        "Version rows and API entries are transcribed from cited release notes and "
        "documentation pages; no SDK binaries or headers were inspected for this build."
    ),
    (
        "API entries record only symbols named in the cited source; absence of a symbol "
        "from this registry is not evidence that the SDK lacks it."
    ),
    (
        "Release train, component label, and internal 1.x version are separate axes; "
        "community-mapped internal versions carry 'reported' confidence."
    ),
)


def _detail(entry: ApiEntry) -> str:
    if entry.description and entry.notes:
        return f"{entry.description} ({entry.notes})"
    return entry.description or entry.notes or "-"


def _version_cell(row: SdkVersion | None) -> str:
    if row is None:
        return "-"
    parts = [row.version_label]
    if row.internal_version is not None:
        parts.append(f"internal {row.internal_version}")
    if row.release_date is not None:
        parts.append(row.release_date)
    parts.append(f"{row.source_id} / {row.confidence.value}")
    return "; ".join(parts)


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        cells = []
        for value in row:
            text = "-" if value is None else str(value)
            cells.append(text.replace("|", "\\|").replace("\n", " "))
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _version_sort_key(registry: SdkRegistry, row: SdkVersion) -> tuple[int, str, str]:
    order = {train: index for index, train in enumerate(registry.trains())}
    return (order.get(row.release_train, len(order)), row.component.lower(), row.id)


def _entry_sort_key(
    registry: SdkRegistry,
) -> tuple[dict[str, tuple[int, str]], dict[str, str]]:
    version_rank: dict[str, tuple[int, str]] = {}
    trains = registry.trains()
    train_index = {train: index for index, train in enumerate(trains)}
    for row in registry.sdk_versions:
        version_rank[row.id] = (
            train_index.get(row.release_train, len(trains)),
            row.component.lower(),
        )
    return version_rank, train_index


def _sorted_entries(
    registry: SdkRegistry, entries: Sequence[ApiEntry]
) -> tuple[ApiEntry, ...]:
    version_rank, _ = _entry_sort_key(registry)

    def key(entry: ApiEntry) -> tuple[object, ...]:
        if entry.sdk_version_id is None:
            scope = (1, 0, "")
        else:
            rank, component = version_rank.get(entry.sdk_version_id, (999, ""))
            scope = (0, rank, component)
        return (
            *scope,
            entry.symbol.lower(),
            entry.kind.value,
            entry.area,
            entry.id,
        )

    return tuple(sorted(entries, key=key))


def select_registry(
    registry: SdkRegistry, train: str | None
) -> tuple[tuple[SdkVersion, ...], tuple[ApiEntry, ...], str | None]:
    """Return sorted (versions, entries, normalized_train_or_none)."""
    if train is None:
        versions = tuple(
            sorted(
                registry.sdk_versions, key=lambda row: _version_sort_key(registry, row)
            )
        )
        return versions, _sorted_entries(registry, registry.api_entries), None
    normalized = require_train(registry, train)
    versions = tuple(
        sorted(
            registry.versions_for_train(normalized),
            key=lambda row: (row.component.lower(), row.id),
        )
    )
    entries = _sorted_entries(registry, registry.api_entries_for_train(normalized))
    return versions, entries, normalized


def render_registry_json(registry: SdkRegistry, *, train: str | None = None) -> str:
    versions, entries, normalized = select_registry(registry, train)
    payload = {
        "registry_version": registry.registry_version,
        "release_trains": list(registry.trains()),
        "release_train_filter": normalized,
        "counts": {
            "sdk_versions": len(versions),
            "api_entries": len(entries),
        },
        "sdk_versions": [dataclasses.asdict(row) for row in versions],
        "api_entries": [dataclasses.asdict(row) for row in entries],
        "limitations": list(REGISTRY_LIMITATIONS),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def render_registry_markdown(registry: SdkRegistry, *, train: str | None = None) -> str:
    versions, entries, normalized = select_registry(registry, train)
    version_by_id = {row.id: row for row in registry.sdk_versions}
    title = "# SDK Registry" if normalized is None else f"# SDK Registry: {normalized}"
    lines = [title, ""]
    lines.append(f"- Registry version: `{registry.registry_version}`")
    lines.append(f"- Release trains: {', '.join(registry.trains()) or '(none)'}")
    if normalized is not None:
        lines.append(f"- Filter: release train `{normalized}`")
    lines.append("")

    lines.extend(["## Version rows", ""])
    if versions:
        lines.extend(
            _table(
                [
                    "ID",
                    "Train",
                    "Component",
                    "Version label",
                    "Internal version",
                    "Release date",
                    "Source",
                    "Confidence",
                ],
                [
                    [
                        row.id,
                        row.release_train,
                        row.component,
                        row.version_label,
                        row.internal_version or "-",
                        row.release_date or "-",
                        row.source_id,
                        row.confidence.value,
                    ]
                    for row in versions
                ],
            )
        )
        noted = [row for row in versions if row.notes]
        if noted:
            lines.extend(["", "### Version notes", ""])
            for row in noted:
                lines.append(f"- `{row.id}`: {row.notes}")
    else:
        lines.append("(no version rows)")
    lines.append("")

    lines.extend(["## API entries", ""])
    if entries:
        rows = []
        for entry in entries:
            if entry.sdk_version_id is None:
                version_cell = "archive-wide"
            else:
                version = version_by_id.get(entry.sdk_version_id)
                version_cell = (
                    f"{version.release_train} / {version.component}"
                    if version is not None
                    else entry.sdk_version_id
                )
            rows.append(
                [
                    entry.symbol,
                    entry.kind.value,
                    entry.area,
                    entry.status.value,
                    version_cell,
                    entry.source_id,
                    entry.confidence.value,
                    _detail(entry),
                ]
            )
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
                rows,
            )
        )
    else:
        lines.append("(no API entries)")
    lines.append("")

    if normalized is not None:
        unscoped = sum(1 for row in registry.api_entries if row.sdk_version_id is None)
        if unscoped:
            lines.append(
                f"Archive-wide API entries without a release-train binding are omitted "
                f"from a train-filtered view ({unscoped} entries exist in the full register)."
            )
            lines.append("")

    lines.append("## Limitations")
    lines.append("")
    for limitation in REGISTRY_LIMITATIONS:
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)


def render_comparison_json(comparison: SdkComparison) -> str:
    payload = {
        "comparison_version": "1",
        "registry_version": comparison.registry_version,
        "old": comparison.a,
        "new": comparison.b,
        "components": [
            {
                "component": delta.component,
                "change": delta.change,
                "old": dataclasses.asdict(delta.a) if delta.a is not None else None,
                "new": dataclasses.asdict(delta.b) if delta.b is not None else None,
            }
            for delta in comparison.components
        ],
        "only_in_old": [dataclasses.asdict(entry) for entry in comparison.only_in_a],
        "only_in_new": [dataclasses.asdict(entry) for entry in comparison.only_in_b],
        "changes": [
            {
                "symbol": change.symbol,
                "kind": change.kind.value,
                "area": change.area,
                "old": dataclasses.asdict(change.a),
                "new": dataclasses.asdict(change.b),
            }
            for change in comparison.status_changes
        ],
        "unchanged_api_count": comparison.unchanged_api_count,
        "limitations": list(comparison.limitations),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _entry_rows(entries: Sequence[ApiEntry]) -> list[list[object]]:
    return [
        [
            entry.symbol,
            entry.kind.value,
            entry.area,
            entry.status.value,
            entry.source_id,
            entry.confidence.value,
            _detail(entry),
        ]
        for entry in entries
    ]


def _change_rows(changes: Sequence[ApiStatusDelta]) -> list[list[object]]:
    return [
        [
            change.symbol,
            change.kind.value,
            change.area,
            change.a.status.value,
            change.b.status.value,
            _detail(change.a),
            _detail(change.b),
        ]
        for change in changes
    ]


def render_comparison_markdown(comparison: SdkComparison) -> str:
    old_label = comparison.a
    new_label = comparison.b
    lines = [
        f"# SDK Comparison: {old_label} -> {new_label}",
        "",
        f"- Registry version: `{comparison.registry_version}`",
        f"- Old train: `{old_label}`",
        f"- New train: `{new_label}`",
        "",
        "## Component versions",
        "",
    ]
    if comparison.components:
        lines.extend(
            _table(
                ["Component", "Change", old_label, new_label],
                [
                    [
                        delta.component,
                        delta.change,
                        _version_cell(delta.a),
                        _version_cell(delta.b),
                    ]
                    for delta in comparison.components
                ],
            )
        )
    else:
        lines.append("(no component rows)")

    lines.extend(["", f"## API entries only in {old_label}", ""])
    if comparison.only_in_a:
        lines.extend(
            _table(
                ["Symbol", "Kind", "Area", "Status", "Source", "Confidence", "Detail"],
                _entry_rows(comparison.only_in_a),
            )
        )
    else:
        lines.append("(none)")

    lines.extend(["", f"## API entries only in {new_label}", ""])
    if comparison.only_in_b:
        lines.extend(
            _table(
                ["Symbol", "Kind", "Area", "Status", "Source", "Confidence", "Detail"],
                _entry_rows(comparison.only_in_b),
            )
        )
    else:
        lines.append("(none)")

    lines.extend(["", "## API status or detail changes", ""])
    if comparison.status_changes:
        lines.extend(
            _table(
                [
                    "Symbol",
                    "Kind",
                    "Area",
                    f"{old_label} status",
                    f"{new_label} status",
                    f"{old_label} detail",
                    f"{new_label} detail",
                ],
                _change_rows(comparison.status_changes),
            )
        )
    else:
        lines.append("(none)")

    lines.extend(
        [
            "",
            f"Unchanged API entries: {comparison.unchanged_api_count}",
            "",
            "## Limitations",
            "",
        ]
    )
    for limitation in comparison.limitations:
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)
