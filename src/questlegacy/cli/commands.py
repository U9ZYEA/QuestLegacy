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

from ..apk.analyzer import analyze_apk
from ..apk.report import render_json, render_markdown
from ..database.repository import NotFoundError, QuestLegacyRepository
from ..database.seed import load_seed_data, seed_repository, validate_references
from ..research.confidence import Confidence, Layer, Result, parse_enum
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
        f"{len(seed.observations)} observations"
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
