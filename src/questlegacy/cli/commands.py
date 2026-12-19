"""Command handlers. Each returns a process exit code."""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..adapters import (
    build_adapter_catalog,
    default_synthetic_scenario,
    load_mock_scenario,
    render_catalog_json,
    render_catalog_markdown,
    render_mock_probe_json,
    render_mock_probe_markdown,
    run_mock_scenario,
)
from ..apk.analyzer import analyze_apk
from ..apk.report import render_json, render_markdown
from ..compatibility import (
    build_application_matrix,
    build_firmware_components,
    build_firmware_matrix,
    build_quest1_fit,
    component_diagnostics,
    render_compatibility_json,
    render_compatibility_markdown,
    render_fit_json,
    render_fit_markdown,
)
from ..database.repository import NotFoundError, QuestLegacyRepository
from ..database.seed import load_seed_data, seed_repository, validate_references
from ..errors import UnsupportedError
from ..protocols import (
    load_trace,
    render_schema_catalog_json,
    render_schema_catalog_markdown,
    render_trace_json,
    render_trace_markdown,
)
from ..research.confidence import Confidence, Layer, Result, parse_enum
from ..sdk import (
    build_sdk_usage,
    compare_trains,
    load_sdk_registry,
    render_comparison_json,
    render_comparison_markdown,
    render_registry_json,
    render_registry_markdown,
    render_usage_json,
    render_usage_markdown,
)
from ..sdk.models import normalize_release_train
from ..testing.validation import validate_fixtures

log = logging.getLogger("questlegacy.cli")

DEFAULT_DB = Path("data/questlegacy.db")
DEFAULT_DATA = Path("data")


def resolve_db_path(args: argparse.Namespace) -> Path:
    raw = args.db or os.environ.get("QUESTLEGACY_DB")
    return Path(raw) if raw else DEFAULT_DB


def resolve_data_dir(args: argparse.Namespace) -> Path:
    raw = getattr(args, "data", None) or os.environ.get("QUESTLEGACY_DATA")
    return Path(raw) if raw else DEFAULT_DATA


def _require_existing_db(path: Path) -> None:
    if str(path) != ":memory:" and not path.is_file():
        raise NotFoundError(
            f"database not found: {path} (run 'questlegacy init-db' first)"
        )


def _cell(value: object) -> str:
    if value is None:
        return "-"
    return str(value)


def _emit(rows: Sequence[dict[str, Any]], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(list(rows), indent=2, ensure_ascii=False))
        return
    if not rows:
        print("(no rows)")
        return
    columns = list(rows[0].keys())
    widths = {
        column: max(len(column), *(len(_cell(row.get(column))) for row in rows))
        for column in columns
    }
    header = "  ".join(column.ljust(widths[column]) for column in columns)
    print(header.rstrip())
    print("  ".join("-" * widths[column] for column in columns))
    for row in rows:
        print(
            "  ".join(
                _cell(row.get(column)).ljust(widths[column]) for column in columns
            ).rstrip()
        )


def _rows(items: Sequence[object]) -> list[dict[str, Any]]:
    return [dataclasses.asdict(item) for item in items]


def cmd_init_db(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    with QuestLegacyRepository.open(path):
        pass
    log.info("database initialised path=%s", path)
    print(f"database ready: {path}")
    return 0


def cmd_seed(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args)
    seed = load_seed_data(data_dir)
    validate_references(seed)
    path = resolve_db_path(args)
    with QuestLegacyRepository.open(path) as repository:
        report = seed_repository(
            repository, seed, summary=f"seed import from {data_dir.as_posix()}"
        )
    print(json.dumps(dataclasses.asdict(report), indent=2))
    log.info(
        "seed finished added=%d skipped=%d", report.total_added, report.total_skipped
    )
    return 0


def cmd_validate_data(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args)
    seed = load_seed_data(data_dir)
    validate_references(seed)
    print(
        f"OK {len(seed.sources)} sources, {len(seed.firmware)} firmware profiles, "
        f"{len(seed.observations)} observations, {len(seed.sdk_versions)} sdk versions, "
        f"{len(seed.api_entries)} api entries, {len(seed.applications)} applications"
    )
    return 0


def cmd_list_sources(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    with QuestLegacyRepository.open(path) as repository:
        rows = _rows(repository.list_sources())
    _emit(rows, as_json=args.json)
    return 0


def cmd_list_firmware(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    with QuestLegacyRepository.open(path) as repository:
        rows = _rows(repository.list_firmware())
    _emit(rows, as_json=args.json)
    return 0


def cmd_list_observations(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    layer = parse_enum(Layer, args.layer, "layer") if args.layer else None
    result = parse_enum(Result, args.result, "result") if args.result else None
    confidence = (
        parse_enum(Confidence, args.confidence, "confidence")
        if args.confidence
        else None
    )
    with QuestLegacyRepository.open(path) as repository:
        observations = repository.list_observations(
            layer=layer,
            result=result,
            confidence=confidence,
            firmware_id=args.firmware,
            app_id=args.app,
        )
    _emit(_rows(observations), as_json=args.json)
    return 0


def cmd_list_changes(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    with QuestLegacyRepository.open(path) as repository:
        rows = _rows(repository.list_changes(limit=args.limit))
    _emit(rows, as_json=args.json)
    return 0


def cmd_list_apps(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    with QuestLegacyRepository.open(path) as repository:
        rows = _rows(repository.list_applications())
    _emit(rows, as_json=args.json)
    return 0


def _select_format(args: argparse.Namespace) -> str:
    return args.format or ("json" if args.json else "md")


def _deliver(output: str, args: argparse.Namespace, *, fmt: str | None = None) -> None:
    if getattr(args, "output", None):
        Path(args.output).write_text(output, encoding="utf-8")
        log.info(
            "report written path=%s format=%s", args.output, fmt or _select_format(args)
        )
    else:
        print(output, end="")


def cmd_inspect_sdk(args: argparse.Namespace) -> int:
    registry = load_sdk_registry(resolve_data_dir(args))
    fmt = _select_format(args)
    if fmt == "json":
        output = render_registry_json(registry, train=args.train)
    else:
        output = render_registry_markdown(registry, train=args.train)
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_compare_sdk(args: argparse.Namespace) -> int:
    registry = load_sdk_registry(resolve_data_dir(args))
    comparison = compare_trains(registry, args.old, args.new)
    fmt = _select_format(args)
    if fmt == "json":
        output = render_comparison_json(comparison)
    else:
        output = render_comparison_markdown(comparison)
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_sdk_usage(args: argparse.Namespace) -> int:
    registry = load_sdk_registry(resolve_data_dir(args))
    analysis = analyze_apk(args.apk)
    report = build_sdk_usage(analysis, registry)
    fmt = _select_format(args)
    if fmt == "json":
        output = render_usage_json(report)
    else:
        output = render_usage_markdown(report)
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_quest1_fit(args: argparse.Namespace) -> int:
    analysis = analyze_apk(args.apk)
    report = build_quest1_fit(analysis, sdk_version=args.sdk_version)
    fmt = _select_format(args)
    if fmt == "json":
        output = render_fit_json(report)
    else:
        output = render_fit_markdown(report)
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_protocol_schemas(args: argparse.Namespace) -> int:
    fmt = _select_format(args)
    if fmt == "json":
        output = render_schema_catalog_json()
    else:
        output = render_schema_catalog_markdown()
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_sanitize_trace(args: argparse.Namespace) -> int:
    trace = load_trace(args.trace)
    fmt = _select_format(args)
    if fmt == "json":
        output = render_trace_json(trace)
    else:
        output = render_trace_markdown(trace)
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_adapters(args: argparse.Namespace) -> int:
    catalog = build_adapter_catalog()
    fmt = _select_format(args)
    if fmt == "json":
        output = render_catalog_json(catalog)
    else:
        output = render_catalog_markdown(catalog)
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_mock_probe(args: argparse.Namespace) -> int:
    scenario = (
        load_mock_scenario(args.scenario)
        if args.scenario
        else default_synthetic_scenario()
    )
    report = run_mock_scenario(scenario)
    fmt = _select_format(args)
    if fmt == "json":
        output = render_mock_probe_json(report)
    else:
        output = render_mock_probe_markdown(report)
    _deliver(output, args, fmt=fmt)
    return 0


def _md_cell(value: object) -> str:
    text = "-" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _firmware_markdown(payload: dict[str, Any]) -> str:
    firmware = payload["firmware"]
    source = payload["source"]
    components = payload["components"]
    lines = [
        f"# Firmware Profile: {firmware['id']}",
        "",
        "| Field | Value |",
        "|---|---|",
    ]
    for key in (
        "codename",
        "version",
        "runtime_version",
        "android_version",
        "build_fingerprint",
        "build_date",
        "source_id",
        "confidence",
        "notes",
    ):
        lines.append(f"| {key} | {_md_cell(firmware.get(key))} |")
    lines.extend(["", "## Source", ""])
    if source:
        lines.append(f"- `{source['id']}`: {source['title']} — {source['url']}")
        lines.append(
            f"- Publisher: {source.get('publisher') or '-'}; reliability: "
            f"{source['reliability']}; accessed: {source['accessed_at']}"
        )
    else:
        lines.append(
            f"- Source `{firmware['source_id']}` not found in the seed register."
        )
    lines.extend(
        [
            "",
            f"## SDK components for release train {payload['release_train']}",
            "",
        ]
    )
    if components:
        lines.extend(
            [
                "| Component | Version label | Internal version | Release date | Source | Confidence |",
                "|---|---|---|---|---|---|",
            ]
        )
        for row in components:
            lines.append(
                "| "
                + " | ".join(
                    _md_cell(row.get(key))
                    for key in (
                        "component",
                        "version_label",
                        "internal_version",
                        "release_date",
                        "source_id",
                        "confidence",
                    )
                )
                + " |"
            )
    else:
        lines.append("(no SDK version rows for this release train)")
    lines.extend(["", "## Firmware component model", ""])
    component_model = payload["component_model"]
    if component_model:
        lines.extend(
            [
                "| Component | Presence | Version | Depends on | Evidence | Confidence |",
                "|---|---|---|---|---|---|",
            ]
        )
        for row in component_model:
            evidence = (
                ", ".join(
                    [
                        *row.get("observation_ids", []),
                        *row.get("source_ids", []),
                    ]
                )
                or "-"
            )
            lines.append(
                "| "
                + " | ".join(
                    _md_cell(value)
                    for value in (
                        row.get("label"),
                        row.get("presence"),
                        row.get("version"),
                        ", ".join(row.get("dependency_labels", [])) or "-",
                        evidence,
                        row.get("confidence"),
                    )
                )
                + " |"
            )
    else:
        lines.append("(no component records)")
    component_diags = payload["component_diagnostics"]
    if component_diags:
        lines.extend(["", "## Component diagnostics", ""])
        for diagnostic in component_diags:
            lines.append(f"- `{diagnostic['code']}`: {diagnostic['message']}")
    lines.append("")
    return "\n".join(lines)


def cmd_firmware(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args)
    seed = load_seed_data(data_dir)
    validate_references(seed)
    requested = args.firmware_id
    normalized = normalize_release_train(requested)
    profile = next(
        (row for row in seed.firmware if row.id in (requested, normalized)), None
    )
    if profile is None:
        known = ", ".join(row.id for row in seed.firmware) or "(none)"
        raise UnsupportedError(
            f"unknown firmware profile {requested!r}; available: {known}"
        )
    source = next((row for row in seed.sources if row.id == profile.source_id), None)
    components = tuple(
        sorted(
            (row for row in seed.sdk_versions if row.release_train == normalized),
            key=lambda row: (row.component.lower(), row.id),
        )
    )
    profile_components = build_firmware_components(profile)
    payload = {
        "firmware": dataclasses.asdict(profile),
        "source": dataclasses.asdict(source) if source is not None else None,
        "release_train": normalized,
        "components": [dataclasses.asdict(row) for row in components],
        "component_model": [
            dataclasses.asdict(record) for record in profile_components
        ],
        "component_diagnostics": [
            dataclasses.asdict(diagnostic)
            for diagnostic in component_diagnostics(profile, profile_components)
        ],
    }
    if _select_format(args) == "json":
        output = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    else:
        output = _firmware_markdown(payload)
    _deliver(output, args)
    return 0


def cmd_compatibility(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args)
    seed = load_seed_data(data_dir)
    validate_references(seed)

    firmwares = seed.firmware
    if args.firmware:
        requested = args.firmware
        normalized = normalize_release_train(requested)
        matched = tuple(row for row in firmwares if row.id in (requested, normalized))
        if not matched:
            known = ", ".join(row.id for row in firmwares) or "(none)"
            raise UnsupportedError(
                f"unknown firmware profile {requested!r}; available: {known}"
            )
        firmwares = matched

    applications = seed.applications
    if args.app:
        matched_apps = tuple(
            row
            for row in applications
            if row.id == args.app or row.package_name == args.app
        )
        if not matched_apps:
            known = (
                ", ".join(f"{row.id} ({row.package_name})" for row in applications)
                or "(none)"
            )
            raise UnsupportedError(
                f"unknown application {args.app!r}; available: {known}"
            )
        applications = matched_apps

    firmware_matrix = build_firmware_matrix(firmwares, seed.observations)
    application_matrix = build_application_matrix(
        firmwares, applications, seed.observations
    )
    fmt = _select_format(args)
    if fmt == "json":
        output = render_compatibility_json(firmware_matrix, application_matrix)
    else:
        output = render_compatibility_markdown(firmware_matrix, application_matrix)
    _deliver(output, args, fmt=fmt)
    return 0


def cmd_list_sdk_versions(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    train = normalize_release_train(args.train) if args.train else None
    with QuestLegacyRepository.open(path) as repository:
        rows = _rows(repository.list_sdk_versions(release_train=train))
    _emit(rows, as_json=args.json)
    return 0


def cmd_list_api_entries(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    with QuestLegacyRepository.open(path) as repository:
        rows = _rows(repository.list_api_entries(sdk_version_id=args.version))
    _emit(rows, as_json=args.json)
    return 0


def _render_analysis_report(args: argparse.Namespace) -> int:
    analysis = analyze_apk(args.apk)
    fmt = args.format or ("json" if args.json else "md")
    if fmt == "json":
        output = render_json(analysis)
    else:
        output = render_markdown(analysis)
    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        log.info("report written path=%s format=%s", args.output, fmt)
    else:
        print(output, end="")
    return 0


cmd_analyze = _render_analysis_report
cmd_report = _render_analysis_report


def cmd_validate_fixtures(_args: argparse.Namespace) -> int:
    results = validate_fixtures()
    failed = 0
    for result in results:
        status = "OK" if result.ok else "FAIL"
        print(f"{status} {result.name}: {result.detail}")
        if not result.ok:
            failed += 1
    print(f"{len(results) - failed}/{len(results)} fixture checks passed")
    return 0 if failed == 0 else 1


def cmd_stats(args: argparse.Namespace) -> int:
    path = resolve_db_path(args)
    _require_existing_db(path)
    with QuestLegacyRepository.open(path) as repository:
        counts = repository.stats()
    if args.json:
        print(json.dumps(counts, indent=2))
    else:
        for table, count in counts.items():
            print(f"{table:<18} {count}")
    return 0
