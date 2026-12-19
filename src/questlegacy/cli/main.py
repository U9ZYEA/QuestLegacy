"""Entry point and argument parser for the questlegacy CLI."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from ..errors import QuestLegacyError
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
    except QuestLegacyError as exc:
        log.error("%s", exc)
        return 2


def entry() -> None:
    raise SystemExit(main())
