# Adapter Interfaces and Mock Adapters

This document describes the layer adapter contracts, the shipped in-memory mock
adapters, and the requirements an operator must satisfy before any live
integration adapter can be built against a real headset, companion app,
platform service, or game backend.

Only mock adapters ship in this repository. There is no device transport,
network client, authentication flow, entitlement grant, or live adapter
implementation.

## Goals and non-goals

Goals:

- Freeze small, read-only Python interfaces for the runtime layers named in the
  Phase 0 report: account/session, platform initialization and entitlement,
  store/launcher visibility, and game-specific app backend authentication.
- Keep layer outcomes separate. A probe for one layer never implies or merges
  another layer.
- Provide deterministic mock adapters backed by a synthetic scenario so the CLI,
  reports, and future consumers can be exercised without hardware.
- State the authorization, safety, and evidence-ingestion rules for any future
  live integration in one place.

Non-goals:

- No live adapter, BLE/ADB/USB/IP transport, credential broker, or Meta login
  flow.
- No headset, firmware, bootloader, system partition, or kernel interaction.
- No token, cookie, `DeviceKey`, password, or `MetaProfileGenericAuthMap`
  storage or handling.
- No writing adapter output into the evidence database or compatibility
  matrices. Adapter probes are not evidence rows.

## Package layout

```
src/questlegacy/adapters/
  contracts.py    probe models, enums, adapter descriptors
  interfaces.py   abstract interfaces for future adapters
  scenario.py     synthetic scenario models and loader
  mock.py         in-memory mock adapters and probe runner
  catalog.py      interface catalog and authorized integration requirements
  report.py       deterministic JSON and Markdown renderers
  __init__.py     public exports
data/mock_scenarios/
  synthetic_v28_probe.json   synthetic scenario fixture (not headset evidence)
```

## Interfaces

All interfaces are abstract base classes with read-only methods. They are not
instantiable until implemented.

### `AccountSessionAdapter` (`account_session`)

Layers: `device_session`.

- `descriptor -> AdapterDescriptor` — declare adapter identity and
  network/credential posture.
- `probe_session(firmware_id) -> SessionProbe` — report whether a platform
  account session is present for a firmware.

The session layer is deliberately limited to state (for example `present`,
`absent`, `unknown`). It never reads, returns, or provisions session material.

### `PlatformServiceAdapter` (`platform_service`)

Layers: `platform_init`, `entitlement`.

- `descriptor -> AdapterDescriptor`
- `initialize(firmware_id, app_id) -> PlatformInitProbe` — report platform SDK
  initialization state and, where resolved, whether the platform message is an
  error (`ovr_Message_IsError` shape).
- `check_entitlement(firmware_id, app_id) -> EntitlementProbe` — report viewer
  entitlement state and the mechanism (`client_local`, `server_s2s`,
  `unknown`).

`platform_init` and `entitlement` remain separate results on separate probe
models. Neither grants, forges, or edits an entitlement.

### `StoreLauncherAdapter` (`store_launcher`)

Layers: `store_ui`.

- `descriptor -> AdapterDescriptor`
- `probe_library(firmware_id, app_id) -> LibraryProbe` — report library
  visibility and launcher surface (`stock`, `third_party`, `unknown`).

This interface supports the meta-less axis from the research report: library
visibility can depend on account state and the launcher in use independently of
whether an application can be launched directly.

### `AppBackendAdapter` (`app_backend`)

Layers: `app_backend`.

- `descriptor -> AdapterDescriptor`
- `probe_backend_auth(firmware_id, app_id) -> BackendAuthProbe` — report game
  backend authentication state as an outcome category only.

The probe carries no bearer token, session object, or credential reference and
never creates accounts or logs in on a user's behalf.

## Probe models and vocabularies

Probe states use dedicated enums that are deliberately separate from
`questlegacy.research.confidence.Result`. No adapter return type can express
`confirmed_working` or any other evidence result.

| Model | Fields | State vocabulary |
|---|---|---|
| `SessionProbe` | `firmware_id`, `state`, `provenance`, `notes` | `present`, `absent`, `unknown` |
| `PlatformInitProbe` | `firmware_id`, `app_id`, `state`, `message_error`, `provenance`, `notes` | `initialized`, `failed`, `unknown` |
| `EntitlementProbe` | `firmware_id`, `app_id`, `state`, `mechanism`, `network_used`, `provenance`, `notes` | `entitled`, `not_entitled`, `unknown`; mechanism `client_local`, `server_s2s`, `unknown` |
| `LibraryProbe` | `firmware_id`, `app_id`, `state`, `launcher`, `provenance`, `notes` | `visible`, `hidden`, `unknown`; launcher `stock`, `third_party`, `unknown` |
| `BackendAuthProbe` | `firmware_id`, `app_id`, `state`, `provenance`, `notes` | `authenticated`, `unauthenticated`, `unknown` |

Invariants enforced by the dataclasses:

- `PlatformInitProbe.message_error` is `False` for `initialized`, `True` for
  `failed`, and `None` for `unknown`. Any other combination raises
  `EvidenceViolation`.
- `EntitlementProbe.network_used` must be `False` when `provenance` is
  `simulated`. A simulated probe can never claim network I/O.
- `notes` must be non-empty text; identifiers must match the shared ID pattern.
- Probe models have no token, cookie, password, `DeviceKey`, or account-map
  field. `provenance` is `simulated` for all mock output; `observed` is reserved
  for a future authorized live adapter and is still not an evidence result.

`AdapterDescriptor` records adapter identity, interface, kind (`mock` or `live`),
optional single layer, and explicit `network_access` and `credential_storage`
flags. Constructing a `mock` descriptor with either flag set to `True` raises
`EvidenceViolation`.

## Synthetic scenarios

Mock adapters are pure functions of a validated `MockScenario` loaded from JSON
or constructed in memory. A scenario declares:

- `schema_version`: must be `"1"`.
- `scenario_id`: identifier.
- `description`: non-empty text.
- `synthetic`: must be `true`. Non-synthetic data is rejected.
- `firmware_id`: the firmware the scripted outcomes target.
- `account_session`: optional session state, default `unknown`.
- `applications`: list of scripted application entries. Each entry declares
  `app_id`, `package_name`, optional `sdk_version` and `notes`, and optional
  layer states: `init_state`, `entitlement_state`, `mechanism`, `library_state`,
  `launcher`, `backend_auth_state`. Any omitted state defaults to `unknown`.
- `notes`: optional text.

Limits and rejection rules:

- Scenario files are capped at `MAX_SCENARIO_FILE_BYTES` (1,000,000 bytes).
- Invalid JSON, missing files, oversized files, unknown fields, and duplicate
  `app_id` or `package_name` values are rejected.
- Any credential-shaped material anywhere in a scenario is rejected using the
  shared redaction detector (`has_sensitive`). Scenarios are synthetic and
  credential-free by construction.
- Tokens in state fields must be valid members of the corresponding probe enum;
  unknown enum values are rejected.

The checked-in fixture `data/mock_scenarios/synthetic_v28_probe.json` matches
the built-in `MOCK-V28-PROBE` scenario: one populated synthetic application and
one application whose states are intentionally unset (`unknown`).

## Mock adapters

`build_mock_adapters(scenario)` returns four implementations:

- `MockAccountSession`
- `MockPlatformService`
- `MockStoreLauncher`
- `MockAppBackend`

All four:

- read only their validated `MockScenario`;
- make no network calls, device calls, filesystem writes, or database writes;
- store no credentials and expose descriptor flags `network_access=False` and
  `credential_storage=False`;
- tag every probe `provenance=simulated`;
- return `unknown` state with an explanatory note when the requested firmware
  differs from the scenario's `firmware_id`, or when an application ID is not
  present in the scenario;
- report `network_used=False` even when a scripted mechanism is `server_s2s`.

`run_mock_scenario(scenario)` runs the session probe and all four per-application
probes and returns a `MockProbeReport` with schema version `"1"`, `synthetic:
true`, `provenance: simulated`, and a fixed limitations list.

Mock output is never written into the evidence database, never seeded, and
never fed to compatibility matrices. `confirmed_working` cannot appear in mock
reports because probe state vocabularies do not contain it.

## CLI

### `questlegacy adapters`

Renders the static adapter catalog: guarantees, the four interfaces and their
methods, the shipped mock adapters with network/credential flags, the authorized
integration testing requirements, and limitations.

```
questlegacy adapters [--format md|json] [-o PATH]
```

JSON output contains `schema_version`, `interfaces`, `shipped_adapters`,
`integration_requirements`, `guarantees`, and `limitations`.

### `questlegacy mock-probe`

Runs a synthetic scenario through the mock adapters and renders the probe
report.

```
questlegacy mock-probe [--scenario PATH] [--format md|json] [-o PATH]
```

- Without `--scenario`, the built-in `MOCK-V28-PROBE` synthetic scenario is
  used.
- `--scenario` loads a scenario JSON file with the rules above.
- JSON output contains the probe report with `schema_version`, `scenario_id`,
  `description`, `firmware_id`, `synthetic`, `provenance`, `session`,
  `applications`, and `limitations`.
- Markdown includes session and per-application tables, per-layer detail, and
  the limitations section.

Exit codes follow the CLI contract: `0` success, `2` malformed or missing
scenario input or evidence-rule violation, and argparse's usual `2` for invalid
options. Both renderers run the credential-shaped text check before emitting
output and refuse to print if any survives.

## Requirements for authorized integration testing

No live integration adapter may be written or run unless all of the following
are satisfied and recorded. The same list is emitted by `questlegacy adapters`.

- **IR-01 Written authorization** — Use a live adapter only under written
  authorization from the headset/account owner and, where applicable, the
  operator of any service being tested, explicitly permitting preservation
  research. Record the authorization scope before any probe runs.
- **IR-02 Operator-issued test identities** — Use only test accounts and test
  app IDs issued by the operator for this work. Do not use personal, shared, or
  third-party accounts, and do not create accounts on a user's behalf.
- **IR-03 No credential storage** — A live adapter must never receive, log,
  return, or persist raw tokens, cookies, `DeviceKey` values, passwords, or
  `MetaProfileGenericAuthMap` contents. Where a live check needs session
  context, the operator supplies a broker or capability handle outside the
  adapter model; probe models still carry no credential field.
- **IR-04 Read-only probes, no grants** — Adapters probe existing state only.
  They never mint sessions, grant or alter entitlements, modify firmware, skip
  NUX, or change launcher/library state.
- **IR-05 Isolated transport and rate limits** — Run against an isolated
  headset and test network segment with explicit timeouts, bounded retries, and
  a per-run request ceiling. No live adapter may run implicitly from analysis,
  reporting, or seed/import commands.
- **IR-06 Teardown and revocation** — Document how to stop the adapter, detach
  the transport, restore headset state, and revoke or expire test credentials
  issued by the operator. A failed run must leave no listener or driver behind.
- **IR-07 Evidence ingestion stays separate** — Live probe output is not
  evidence by itself. A reviewer converts it into observation rows only with a
  registered source, layer, test date, reproduction status, and confidence.
  Simulated probe results must never be ingestible as observed observations or
  confirmed results.
- **IR-08 Layer separation** — Keep `device_session`, `platform_init`,
  `entitlement`, `app_backend`, and `store_ui` outcomes as separate probe
  results. Never merge them into one pass/fail claim or infer one layer from
  another.
- **IR-09 Human review and reporting** — Every live run requires a named
  reviewer and a summary of what was contacted, what was observed, and what
  stayed unknown. Report redaction still applies; any credential-shaped value
  blocks output.

## Limitations

- No live adapter implementation exists; adding one requires satisfying IR-01
  through IR-09 and a separate review.
- Mock scenarios describe scripted synthetic outcomes. They are not headset
  observations and do not establish firmware, platform, entitlement, or
  application behavior.
- The interfaces cover the runtime layers and library surface named in the
  Phase 0 report. Hardware, kernel, bootloader, and firmware modification are
  out of scope.
- Mock adapter output is not audit evidence and is not accepted by the evidence
  database or compatibility matrices.
- `validate-fixtures` exercises the catalog, interfaces, mock adapters,
  unknown-target behavior, simulated provenance, report determinism, and
  credential-clean rendering in memory.
