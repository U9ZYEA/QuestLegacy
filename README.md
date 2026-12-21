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
| 2 | APK analyzer (manifest, DEX, ELF, engine/SDK detection, endpoints, redaction, reports) | Complete — [`docs/APK_ANALYZER.md`](docs/APK_ANALYZER.md) |
| 3 | SDK registry and generation comparison | Complete — [`docs/SDK_REGISTRY.md`](docs/SDK_REGISTRY.md) |
| 4 | Protocol schemas, typed request/response models, sanitized traces, redaction gate | Complete — [`docs/PROTOCOL_SCHEMAS.md`](docs/PROTOCOL_SCHEMAS.md) |
| 5 | Compatibility matrices and diagnostics | Complete — [`docs/COMPATIBILITY_MATRICES.md`](docs/COMPATIBILITY_MATRICES.md) |
| 6 | Future layer adapter interfaces and synthetic mock adapters | Complete — [`docs/ADAPTER_INTERFACES.md`](docs/ADAPTER_INTERFACES.md) |
| 7 | APK-to-registry SDK usage correlation (exact symbol evidence, no version inference) | Complete — [`docs/SDK_USAGE.md`](docs/SDK_USAGE.md) |
| 8 | Quest 1 fit triage (static install/SDK gates and server surface) | Complete — [`docs/QUEST1_FIT.md`](docs/QUEST1_FIT.md) |
| 9 | Modern Quest social-title survey (live APKs, backend architecture, server feasibility) | Complete — [`docs/MODERN_QUEST_SERVER_FEASIBILITY.md`](docs/MODERN_QUEST_SERVER_FEASIBILITY.md) |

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
questlegacy analyze game.apk --format md
questlegacy inspect-sdk --train v31
questlegacy compare-sdk 31 39
questlegacy sdk-usage game.apk --format md
questlegacy quest1-fit game.apk --sdk-version 28.0 --format md
questlegacy firmware v28
questlegacy compatibility --format md
questlegacy protocol-schemas
questlegacy sanitize-trace data/protocol_traces/synthetic_entitlement_flow.json
questlegacy adapters --format md
questlegacy mock-probe --format md
questlegacy validate-fixtures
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

  analyze APK [--format md|json] [-o PATH]
                              Statically analyze an APK and emit a report
  report APK [--format md|json] [-o PATH]
                              Same report renderer as analyze
  validate-fixtures           Run synthetic fixture and malformed-corpus checks

  inspect-sdk [--data DIR] [--train TRAIN] [--format md|json] [-o PATH]
                              Show the evidence-backed SDK release-train registry
  compare-sdk OLD NEW [--data DIR] [--format md|json] [-o PATH]
                              Compare documented components and API entries between trains
  sdk-usage APK [--data DIR] [--format md|json] [-o PATH]
                              Correlate observed APK SDK symbols with documented API entries
  quest1-fit APK [--sdk-version VERSION] [--format md|json] [-o PATH]
                              Triage static Quest 1 install/SDK gates and server surface
  firmware ID [--data DIR] [--format md|json] [-o PATH]
                              Show a firmware profile, component model, and its
                              release-train SDK components
  compatibility [--data DIR] [--firmware ID] [--app ID] [--format md|json] [-o PATH]
                              Render firmware × app × layer matrices and diagnostics

  protocol-schemas [--format md|json] [-o PATH]
                              Show the documented protocol schema catalog
  sanitize-trace TRACE_JSON [--format md|json] [-o PATH]
                              Validate a trace, redact credentials at ingest, and emit a report

  adapters [--format md|json] [-o PATH]
                              Show layer adapter interfaces, shipped mock adapters,
                              and authorized integration testing requirements
  mock-probe [--scenario PATH] [--format md|json] [-o PATH]
                              Run a synthetic scenario through the in-memory mock adapters

  database list-sources
  database list-firmware
  database list-apps
  database list-observations [--layer L] [--result R] [--confidence C]
                             [--firmware ID] [--app ID]
  database list-sdk-versions [--train TRAIN]
  database list-api-entries [--version SDK_VERSION_ID]
  database list-changes [--limit N]
  database stats
```

Exit codes: `0` success, `1` fixture check failure, `2` malformed input, missing
file/database, or evidence-rule violation, `3` unsupported/unknown protocol schema
version, release train, or firmware profile.

## APK analyzer

Phase 2 adds a read-only, standard-library-only APK analyzer:

- binary AXML manifest extraction (package, versions, SDK levels, permissions,
  components, intent filters, meta-data, features);
- DEX string/type/method table scans with separate presence reporting for
  `ovr_*`, `ovrMessage_*`, `com.oculus.*`, and `com.meta.*` symbols;
- ELF 32/64 parsing for `SONAME`, `DT_NEEDED`, exported symbols, and native SDK
  library classification;
- Unity/Unreal engine marker detection and candidate endpoint extraction;
- deterministic JSON and Markdown reports that include method, confidence,
  issues, and limitations;
- credential redaction on every extracted string, with final safety-net passes
  before output.

Nothing is extracted to disk, executed, or sent over the network. See
[`docs/APK_ANALYZER.md`](docs/APK_ANALYZER.md) for the pipeline, output schema,
limits, and synthetic fixture design.

## SDK registry

Phase 3 adds `data/sdk/registry.json`: release-train rows (`sdk_versions`: release train,
component, version label, optional internal `1.x` version, release date, source,
confidence) and API rows (`api_entries`: symbol, kind, area, status, optional version
binding, source, confidence). Every row cites a registered source and carries a confidence
limited to `documented`, `observed`, or `reported`; no `hypothesis` or `unverified` SDK
rows are accepted by the model or the SQLite `CHECK` constraints. Train-to-train
comparison reports component deltas, entries only in one train, status/detail changes,
and explicit limitations. No SDK binaries or headers were inspected. See
[`docs/SDK_REGISTRY.md`](docs/SDK_REGISTRY.md).

## SDK usage correlation

`questlegacy sdk-usage APK` matches SDK-family symbols observed by the static
analyzer against documented registry API entries by exact symbol equality. Each
match records where the symbol was seen (`dex_string`, `dex_method_reference`,
`dex_type_reference`, `elf_symbol`) and keeps the registry row's status,
confidence, source, and release-train scope. Symbols present in the artifact but
absent from the registry are reported as registry-gap candidates.

The report deliberately does not infer an SDK generation or version from symbol
presence, does not claim linkage or runtime use, and writes nothing to the
evidence database or compatibility matrices. Registry entries with no observed
symbol are listed as unobserved with an explicit non-absence limitation. See
[`docs/SDK_USAGE.md`](docs/SDK_USAGE.md).

## Quest 1 fit triage

`questlegacy quest1-fit APK` is a static intake filter for newer APKs. It checks
the observable gates that would stop a package installing on the seeded Quest 1
v28 profile: Android `minSdk` above API 29, no ARM native ABI, and a supplied
SDK major at or above the documented v51 Quest 1 drop. It also reports the
manifest's declared device list and groups endpoint candidates by host family.

`blocked` means a hard gate failed. `no_static_blocker` means none was observed;
it is not a compatibility claim, and unknown checks stay visible. The SDK
version is caller-supplied and never inferred from symbols. The server surface
is literal strings only - no DNS, TLS, authentication, or connection test. See
[`docs/QUEST1_FIT.md`](docs/QUEST1_FIT.md).

## Protocol schemas

Phase 4 adds typed request/response models for documented Platform SDK and
entitlement shapes (`protocols/message_types.py`, `request_models.py`,
`response_models.py`), a schema catalog (`schemas.py`), and a bounded trace
container (`trace.py`) with deterministic Markdown/JSON renderers (`report.py`).
Message types are limited to documented symbols plus an explicit `unknown`
value; unknown fields and undocumented symbols are rejected.

Every string in a trace payload or note is scrubbed at ingest, `access_token` is
stored only as `[REDACTED]`, and the renderer refuses to emit a report if any
credential-shaped text survives redaction. Two synthetic fixtures under
`data/protocol_traces/` cover entitlement, user, and error-flag response shapes.
`validate-fixtures` exercises the same redaction gate in memory. See
[`docs/PROTOCOL_SCHEMAS.md`](docs/PROTOCOL_SCHEMAS.md).

## Compatibility matrices

Phase 5 adds `compatibility/` with deterministic firmware × layer and
firmware × application × layer matrices, an eight-component firmware model
(Android framework, Oculus Runtime, Platform Service, Store/launcher,
Account/companion, Updater, System UI, Social/parties), and structured
diagnostics:

- missing evidence stays `unknown` (or `not_tested` when recorded) and is never
  collapsed into `broken`;
- only observations that exactly cover the requested firmware and application
  can support a claim; partial or generic scope stays `unknown`;
- `community_reported` evidence is never promoted to `confirmed_working`;
- unresolved required layers propagate `unknown` to the direct-launch and
  library/launcher path aggregates, with the library/launcher path including
  `store_ui`;
- applications declaring SDK v51 or newer are excluded by the Quest 1
  support-window hard filter and every layer stays `unknown`.

`questlegacy compatibility` renders both matrices, the component model, and all
diagnostics as Markdown or JSON; `questlegacy firmware ID` includes the
component model alongside its existing payload. No application records are
seeded yet, so the seed application matrix reports `no_applications_registered`
until `data/applications/*.json` records are added. See
[`docs/COMPATIBILITY_MATRICES.md`](docs/COMPATIBILITY_MATRICES.md).

## Adapter interfaces and mock adapters

Phase 6 adds `adapters/`: read-only abstract interfaces for future authorized
integrations (`AccountSessionAdapter`, `PlatformServiceAdapter`,
`StoreLauncherAdapter`, `AppBackendAdapter`), typed probe models with
provenance tags, and deterministic in-memory mock adapters. Only mock adapters
ship; there is no live device, network, authentication, or platform-service
adapter.

- Every mock probe is tagged `simulated`, never `confirmed_working`, and never
  written to the evidence database or compatibility matrices.
- Probe state vocabularies are separate from evidence `Result` values, and
  probe models carry no token, cookie, `DeviceKey`, password, or account-map
  field.
- Mock adapters read only a validated synthetic scenario (`synthetic: true`,
  credential-shaped material rejected) and return `unknown` for missing
  firmware or application targets.
- `questlegacy adapters` renders the interface catalog, mock adapter
  descriptors, and the IR-01 through IR-09 requirements for authorized
  integration testing. `questlegacy mock-probe [--scenario PATH]` runs the
  built-in or supplied synthetic scenario.
- `validate-fixtures` includes an in-memory adapter check covering simulated
  provenance, unknown defaults, renderer determinism, and credential-clean
  output.

See [`docs/ADAPTER_INTERFACES.md`](docs/ADAPTER_INTERFACES.md) for contracts,
scenario schema, CLI output, and the full integration-testing requirements.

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

- `data/observations/phase0_register.json` — 22 sources and 14 observations (F-001 … F-014)
  from the Phase 0 report plus two release-note sources (S-21 v23, S-22 v39). None is
  `confirmed_working`.
- `data/sdk/registry.json` — 24 release-train component rows across six trains (v12, v23,
  v28, v29, v31, v39) and 46 API entries transcribed from cited release notes and
  Platform SDK documentation.
- `data/firmware_profiles/v28.json` — Quest 1 firmware v28 profile
  (`28.0.0.221.359.284529906`, Android 10, `QQ3A.200805.001`), sourced from a third-party
  firmware mirror and marked as such.
- `data/protocol_traces/` — two synthetic trace fixtures (`TRACE-SYNTH-001`,
  `TRACE-SYNTH-002`) built from documented shapes; no real captured traffic or credentials.
- `data/mock_scenarios/` — synthetic scenario fixture (`MOCK-V28-PROBE`) for the
  in-memory mock adapters; not headset evidence.

## Repository layout

```
src/questlegacy/
  research/      confidence vocabulary, sources, observations, changelog
  database/      migrations, models, repository, seed loader
  protocols/     message types, request/response models, schema catalog, traces, reports, redaction
  apk/           container, AXML/manifest, DEX, ELF, engine, SDK/endpoint detectors, reports
  sdk/           release-train registry models, loader, comparison, usage correlation, renderers
  compatibility/ firmware/application matrices, component model, diagnostics, Quest 1 fit triage, reports
  adapters/      layer interfaces, probe models, synthetic scenarios, mock adapters, catalog
  testing/       synthetic AXML/DEX/ELF/APK builders and fixture validation
  cli/           argparse entry point and command handlers
tests/
  unit/          model, repository, schema-constraint, seed, CLI, analyzer, parser, protocol tests
  fixtures/      malformed register fixture
data/
  observations/  Phase 0 register
  firmware_profiles/
  sdk/           SDK release-train registry
  protocol_traces/  synthetic sanitized traces
  mock_scenarios/ synthetic adapter probe scenarios
docs/
  PHASE0_RESEARCH_REPORT.md
  EVIDENCE_MODEL.md
  APK_ANALYZER.md
  SDK_REGISTRY.md
  SDK_USAGE.md
  PROTOCOL_SCHEMAS.md
  COMPATIBILITY_MATRICES.md
  QUEST1_FIT.md
  ADAPTER_INTERFACES.md
  MODERN_QUEST_SERVER_FEASIBILITY.md
```

## Testing and linting

```powershell
pytest
ruff check src tests
ruff format --check src tests
questlegacy validate-fixtures
```

All tests are offline and use synthetic fixtures or the checked-in seed data. No headset,
APK, or network access is required.

## What this project does not do

- It does not modify firmware, bootloaders, or system partitions.
- It does not forge entitlements, impersonate platform services, or handle real credentials.
- It does not redistribute proprietary SDK binaries, documentation, or APKs.
- It does not extract analyzed APKs to disk, execute them, or send extracted data over the network.
- It does not ship a live adapter or touch a headset, companion app, or platform service.
- It does not treat unverified community reports as confirmed results.

## License

MIT — see [`LICENSE`](LICENSE).
