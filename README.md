# QuestLegacy

Research and preservation toolkit for the Meta Quest 1 (monterey) platform ecosystem:
historical Oculus Platform SDK generations, legacy authentication and entitlement layers,
firmware profiles, and application compatibility evidence.

QuestLegacy is an evidence tracker first. It records what is documented, what was observed,
and what is only claimed — separately — so a community report never silently becomes a
confirmed result.

## Status

| Phase | Scope | State |
|---|---|---|
| 0 | Research report, source register, architecture, limits | Complete — [`docs/PHASE0_RESEARCH_REPORT.md`](docs/PHASE0_RESEARCH_REPORT.md) |
| 1 | Evidence database, confidence vocabulary, repository, seed register, CLI | Complete |
| 2 | APK analyzer (manifest, DEX, ELF, engine/SDK detection, endpoints) | Planned |
| 3 | SDK registry and generation comparison | Planned |
| 4 | Protocol schemas, redaction, synthetic fixtures | Planned |
| 5 | Compatibility matrices and diagnostics | Planned |
| 6 | Future service interfaces and mock adapters | Planned |

## Requirements

- Python 3.12 or newer
- No runtime dependencies (standard library only)
- Development: `pytest`, `ruff`

## Quickstart

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

questlegacy init-db
questlegacy seed
questlegacy database stats
questlegacy database list-observations --layer entitlement
```

Default database path: `data/questlegacy.db` (override with `--db PATH` or
`QUESTLEGACY_DB`). Default data directory: `data` (override with `--data DIR` or
`QUESTLEGACY_DATA`).

## CLI

```
questlegacy [--db PATH] [--json] [-v] <command>

  init-db                     Create the database and apply pending migrations
  seed [--data DIR]           Validate seed files and import them (idempotent)
  validate-data [--data DIR]  Validate seed files without touching the database

  database list-sources
  database list-firmware
  database list-observations [--layer L] [--result R] [--confidence C]
                             [--firmware ID] [--app ID]
  database list-changes [--limit N]
  database stats
```

Exit codes: `0` success, `2` invalid input, missing database, or evidence-rule violation.

## Evidence model

Every claim stored in the database carries:

- a **source** (`sources` table) with URL, access date, and reliability rating;
- a **layer** it exercised — `device_session`, `platform_init`, `entitlement`,
  `app_backend`, `store_ui`, or `system`;
- a **result** — one of `confirmed_working`, `community_reported`, `partially_working`,
  `broken`, `unknown`, `not_tested`;
- a **confidence class** — `documented`, `observed`, `reported`, `hypothesis`, `unverified`;
- a **reproduction status** and, when reproduced, a test date.

The rules that prevent overclaiming are enforced twice: in the Python models and as SQLite
`CHECK` constraints. `confirmed_working` requires `confidence='observed'`,
`repro_status='reproduced'`, and a non-null `test_date`. A hypothesis can never be stored as
confirmed. See [`docs/EVIDENCE_MODEL.md`](docs/EVIDENCE_MODEL.md).

## Seed data

- `data/observations/phase0_register.json` — 20 sources and 14 observations (F-001 … F-014)
  from the Phase 0 report. None is `confirmed_working`.
- `data/firmware_profiles/v28.json` — Quest 1 firmware v28 profile
  (`28.0.0.221.359.284529906`, Android 10, `QQ3A.200805.001`), sourced from a third-party
  firmware mirror and marked as such.

## Repository layout

```
src/questlegacy/
  research/      confidence vocabulary, sources, observations, changelog
  database/      migrations, models, repository, seed loader
  cli/           argparse entry point and command handlers
tests/
  unit/          model, repository, schema-constraint, seed, CLI tests
  fixtures/      malformed register fixture
data/
  observations/  Phase 0 register
  firmware_profiles/
docs/
  PHASE0_RESEARCH_REPORT.md
  EVIDENCE_MODEL.md
```

## Testing and linting

```powershell
pytest
ruff check src tests
ruff format --check src tests
```

All tests are offline and use synthetic fixtures or the checked-in seed data. No headset,
APK, or network access is required.

## What this project does not do

- It does not modify firmware, bootloaders, or system partitions.
- It does not forge entitlements, impersonate platform services, or handle real credentials.
- It does not redistribute proprietary SDK binaries, documentation, or APKs.
- It does not treat unverified community reports as confirmed results.

## License

MIT — see [`LICENSE`](LICENSE).
