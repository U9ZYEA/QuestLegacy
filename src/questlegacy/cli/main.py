"""Entry point and argument parser for the questlegacy CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from ..errors import QuestLegacyError, UnsupportedError
from ..research.confidence import Confidence, Layer, Result
from . import commands

log = logging.getLogger("questlegacy")

_LOG_FORMAT = "ts=%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s"


def _configure_logging(verbose: bool) -> None:
    # force=True rebinds the handler to the current sys.stderr, which keeps
    # structured logs capturable (and prevents duplicate handlers across calls).
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format=_LOG_FORMAT,
        stream=sys.stderr,
        force=True,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="questlegacy",
        description="Quest 1 legacy platform preservation research toolkit",
    )
    parser.add_argument(
        "--db",
        metavar="PATH",
        help="SQLite database path (default: data/questlegacy.db; env QUESTLEGACY_DB)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit machine-readable JSON where applicable",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="verbose structured logs"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser(
        "init-db", help="create the database and apply pending migrations"
    )
    init_parser.set_defaults(func=commands.cmd_init_db)

    seed_parser = subparsers.add_parser(
        "seed", help="validate and import research register files into the database"
    )
    seed_parser.add_argument(
        "--data", metavar="DIR", help="data directory (default: data)"
    )
    seed_parser.set_defaults(func=commands.cmd_seed)

    validate_parser = subparsers.add_parser(
        "validate-data", help="validate seed files without touching the database"
    )
    validate_parser.add_argument(
        "--data", metavar="DIR", help="data directory (default: data)"
    )
    validate_parser.set_defaults(func=commands.cmd_validate_data)

    analyze_parser = subparsers.add_parser(
        "analyze", help="statically analyze an APK (read-only, no extraction)"
    )
    analyze_parser.add_argument("apk", metavar="APK")
    analyze_parser.add_argument("--format", choices=["md", "json"], default=None)
    analyze_parser.add_argument("--output", "-o", metavar="PATH")
    analyze_parser.set_defaults(func=commands.cmd_analyze)

    report_parser = subparsers.add_parser(
        "report", help="render an analysis report for an APK"
    )
    report_parser.add_argument("apk", metavar="APK")
    report_parser.add_argument("--format", choices=["md", "json"], default=None)
    report_parser.add_argument("--output", "-o", metavar="PATH")
    report_parser.set_defaults(func=commands.cmd_report)

    inspect_parser = subparsers.add_parser(
        "inspect-sdk", help="dump the evidence-backed SDK release-train registry"
    )
    inspect_parser.add_argument("--data", metavar="DIR")
    inspect_parser.add_argument(
        "--train", metavar="TRAIN", help="limit output to one release train (e.g. v31)"
    )
    inspect_parser.add_argument("--format", choices=["md", "json"], default=None)
    inspect_parser.add_argument("--output", "-o", metavar="PATH")
    inspect_parser.set_defaults(func=commands.cmd_inspect_sdk)

    compare_parser = subparsers.add_parser(
        "compare-sdk", help="compare documented API entries between two release trains"
    )
    compare_parser.add_argument(
        "old", metavar="OLD", help="older release train, e.g. 31"
    )
    compare_parser.add_argument(
        "new", metavar="NEW", help="newer release train, e.g. 39"
    )
    compare_parser.add_argument("--data", metavar="DIR")
    compare_parser.add_argument("--format", choices=["md", "json"], default=None)
    compare_parser.add_argument("--output", "-o", metavar="PATH")
    compare_parser.set_defaults(func=commands.cmd_compare_sdk)

    usage_parser = subparsers.add_parser(
        "sdk-usage",
        help="correlate APK SDK symbol evidence with documented registry API entries",
    )
    usage_parser.add_argument("apk", metavar="APK")
    usage_parser.add_argument("--data", metavar="DIR")
    usage_parser.add_argument("--format", choices=["md", "json"], default=None)
    usage_parser.add_argument("--output", "-o", metavar="PATH")
    usage_parser.set_defaults(func=commands.cmd_sdk_usage)

    firmware_parser = subparsers.add_parser(
        "firmware", help="show a firmware profile and its release-train SDK components"
    )
    firmware_parser.add_argument("firmware_id", metavar="ID", help="e.g. v28")
    firmware_parser.add_argument("--data", metavar="DIR")
    firmware_parser.add_argument("--format", choices=["md", "json"], default=None)
    firmware_parser.add_argument("--output", "-o", metavar="PATH")
    firmware_parser.set_defaults(func=commands.cmd_firmware)

    compat_parser = subparsers.add_parser(
        "compatibility",
        help="render firmware × app × layer compatibility matrices and diagnostics",
    )
    compat_parser.add_argument("--data", metavar="DIR")
    compat_parser.add_argument(
        "--firmware", metavar="ID", help="limit to one firmware profile, e.g. v28"
    )
    compat_parser.add_argument(
        "--app", metavar="ID", help="limit to one application id or package name"
    )
    compat_parser.add_argument("--format", choices=["md", "json"], default=None)
    compat_parser.add_argument("--output", "-o", metavar="PATH")
    compat_parser.set_defaults(func=commands.cmd_compatibility)

    fit_parser = subparsers.add_parser(
        "quest1-fit",
        help="triage a supplied APK against static Quest 1 gates and server surface",
    )
    fit_parser.add_argument("apk", metavar="APK")
    fit_parser.add_argument(
        "--sdk-version",
        metavar="VERSION",
        help="SDK version from build metadata; never inferred from symbols",
    )
    fit_parser.add_argument("--format", choices=["md", "json"], default=None)
    fit_parser.add_argument("--output", "-o", metavar="PATH")
    fit_parser.set_defaults(func=commands.cmd_quest1_fit)

    schemas_parser = subparsers.add_parser(
        "protocol-schemas", help="show the documented protocol schema catalog"
    )
    schemas_parser.add_argument("--format", choices=["md", "json"], default=None)
    schemas_parser.add_argument("--output", "-o", metavar="PATH")
    schemas_parser.set_defaults(func=commands.cmd_protocol_schemas)

    trace_parser = subparsers.add_parser(
        "sanitize-trace",
        help="validate a protocol trace, redact at ingest, and render a report",
    )
    trace_parser.add_argument("trace", metavar="TRACE_JSON")
    trace_parser.add_argument("--format", choices=["md", "json"], default=None)
    trace_parser.add_argument("--output", "-o", metavar="PATH")
    trace_parser.set_defaults(func=commands.cmd_sanitize_trace)

    adapters_parser = subparsers.add_parser(
        "adapters",
        help="show layer adapter interfaces, shipped mock adapters, and integration requirements",
    )
    adapters_parser.add_argument("--format", choices=["md", "json"], default=None)
    adapters_parser.add_argument("--output", "-o", metavar="PATH")
    adapters_parser.set_defaults(func=commands.cmd_adapters)

    mock_parser = subparsers.add_parser(
        "mock-probe",
        help="run the synthetic scenario through the in-memory mock adapters",
    )
    mock_parser.add_argument(
        "--scenario",
        metavar="PATH",
        help="synthetic mock scenario JSON (default: built-in MOCK-V28-PROBE)",
    )
    mock_parser.add_argument("--format", choices=["md", "json"], default=None)
    mock_parser.add_argument("--output", "-o", metavar="PATH")
    mock_parser.set_defaults(func=commands.cmd_mock_probe)

    fixtures_parser = subparsers.add_parser(
        "validate-fixtures",
        help="run the built-in synthetic fixture and malformed-input checks",
    )
    fixtures_parser.set_defaults(func=commands.cmd_validate_fixtures)

    db_parser = subparsers.add_parser("database", help="query the evidence database")
    db_sub = db_parser.add_subparsers(dest="database_command", required=True)

    db_sub.add_parser("list-sources", help="list registered sources").set_defaults(
        func=commands.cmd_list_sources
    )
    db_sub.add_parser("list-firmware", help="list firmware profiles").set_defaults(
        func=commands.cmd_list_firmware
    )
    db_sub.add_parser("list-apps", help="list application records").set_defaults(
        func=commands.cmd_list_apps
    )
    sdk_versions_parser = db_sub.add_parser(
        "list-sdk-versions", help="list SDK release-train version rows"
    )
    sdk_versions_parser.add_argument("--train", metavar="TRAIN")
    sdk_versions_parser.set_defaults(func=commands.cmd_list_sdk_versions)
    api_entries_parser = db_sub.add_parser(
        "list-api-entries", help="list documented SDK API entries"
    )
    api_entries_parser.add_argument("--version", metavar="SDK_VERSION_ID")
    api_entries_parser.set_defaults(func=commands.cmd_list_api_entries)
    db_sub.add_parser("stats", help="row counts per table").set_defaults(
        func=commands.cmd_stats
    )

    observations_parser = db_sub.add_parser(
        "list-observations", help="list observations with optional filters"
    )
    observations_parser.add_argument(
        "--layer", choices=[member.value for member in Layer]
    )
    observations_parser.add_argument(
        "--result", choices=[member.value for member in Result]
    )
    observations_parser.add_argument(
        "--confidence", choices=[member.value for member in Confidence]
    )
    observations_parser.add_argument("--firmware", metavar="ID")
    observations_parser.add_argument("--app", metavar="ID")
    observations_parser.set_defaults(func=commands.cmd_list_observations)

    changes_parser = db_sub.add_parser("list-changes", help="list changelog entries")
    changes_parser.add_argument("--limit", type=int, metavar="N")
    changes_parser.set_defaults(func=commands.cmd_list_changes)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
    try:
        return int(args.func(args))
    except UnsupportedError as exc:
        log.error("%s", exc)
        return 3
    except QuestLegacyError as exc:
        log.error("%s", exc)
        return 2


def entry() -> None:
    raise SystemExit(main())
