# Compatibility Matrices and Diagnostics

The compatibility layer turns the seeded evidence register into two
deterministic matrices and a structured diagnostics stream:

- **Firmware × layer** — one row per firmware profile, one cell per identity
  layer, plus the two launch-path aggregates and the eight-component firmware
  model.
- **Firmware × application × layer** — one row per firmware/application pair,
  evaluated with the same evidence rules, with the SDK v51+ Quest 1 exclusion
  filter applied first.

Missing evidence is recorded as `unknown` or preserved as `not_tested`; it is
never collapsed into `broken`. Community reports stay `community_reported` and
are never promoted to `confirmed_working`. Every unresolved cell carries a
diagnostic that names what evidence is missing or why the available evidence
did not apply.

## Axes

### Layers

`compatibility/layers.py` re-exports the single layer vocabulary from
`research/confidence.py` (mirrored in the SQLite `CHECK` constraints) and fixes
the matrix order:

| Order | Layer |
|---|---|
| 1 | `system` |
| 2 | `device_session` |
| 3 | `platform_init` |
| 4 | `entitlement` |
| 5 | `app_backend` |
| 6 | `store_ui` |

Identity layers never merge: a result on `system` does not stand in for
`device_session`, and an `app_backend` result does not confirm `entitlement`.

### Launch paths

Report section 4.2 draws an explicit axis between direct launch and the
library/launcher surface:

| Path | Required layers |
|---|---|
| `direct_launch` | `system`, `device_session`, `platform_init`, `entitlement`, `app_backend` |
| `library_launcher` | the five direct layers **plus** `store_ui` |

A path resolves to `confirmed_working` only when every required layer is
`confirmed_working`. Any required layer that is `unknown` or `not_tested`
propagates to an `unknown` path status and is listed in `blocking_layers` with
an `unknown_propagation` diagnostic.

When all required layers are resolved, path aggregation is conservative:
`broken` on any layer breaks the path; otherwise `partially_working`, then
`community_reported` if that is the strongest resolved signal.

### Meta-less mode and `store_ui`

Meta-less provisioning can hide apps from the library until a third-party
launcher is used, so the library/launcher path depends on account state more
than direct app launch does. Any unresolved `store_ui` cell emits a
`store_ui_account_dependency` diagnostic citing the evidence rows (for the
seed register, `F-013`), while direct launch remains independent of
`store_ui`. A `community_reported` `store_ui` cell caps the library/launcher
path at `community_reported` without touching direct launch.

## Firmware component model

Each firmware row carries the eight components from report section 5.3 in
fixed order:

| Component | Label | Depends on |
|---|---|---|
| `android_framework` | Android framework | — |
| `oculus_runtime` | Oculus Runtime | Android framework |
| `platform_service` | Platform Service | Android framework, Oculus Runtime |
| `store_launcher` | Store/launcher | Platform Service, Account/companion |
| `account_companion` | Account/companion | Platform Service |
| `updater` | Updater | Android framework |
| `system_ui` | System UI | Android framework |
| `social_parties` | Social/parties | Platform Service, Account/companion |

Presence is one of `present`, `absent`, `unknown`. Only fields actually
present in the firmware profile can mark a component `present`:

- `android_version` → `android_framework` present (source and confidence from
  the firmware profile);
- `runtime_version` → `oculus_runtime` present (same);
- everything else → `unknown`, with a `component_unknown` diagnostic stating
  that missing evidence is not broken.

The seed profile `v28` (`28.0.0.221.359.284529906`, `S-17`, observed) therefore
records Android 10 (`QQ3A.200805.001`) and runtime `28.0.0.230.359.286763` as
present and the other six components as `unknown`. No component is ever
inferred beyond what the profile records.

## Evidence selection

`evaluate_cell(layer, observations, firmware_id, app_id)` applies the same
rules to both matrices:

1. **Layer filter** — only observations on the requested layer are considered.
2. **Scope filter** — a firmware-scoped observation never applies to another
   firmware; an application-scoped observation never applies to another
   application.
3. **Specificity tier** — selected observations are the highest matching tier:

   | Tier | Firmware matrix | Application matrix | `EvidenceScope` |
   |---|---|---|---|
   | 3 | — | firmware and application both match | `exact` |
   | 2 | firmware matches, unscoped | firmware matches, app unscoped | `exact` (firmware) / `firmware_only` |
   | 1 | generic / unscoped | application matches, firmware unscoped | `generic` / `app_only` |
   | 0 | generic / unscoped | generic / unscoped | `generic` |

4. **Claim scope guard** — a claim result (`confirmed_working`,
   `partially_working`, `broken`, `community_reported`) is accepted only when
   the selected tier exactly covers the requested scope. A firmware-only,
   app-only, or generic claim yields `unknown` with a
   `claim_scope_insufficient` diagnostic.
5. **Conflicts** — if exact-scoped evidence contains both `broken` and a
   working signal (`confirmed_working`, `partially_working`, or
   `community_reported`), the cell stays `unknown` with a
   `conflicting_results` diagnostic rather than picking a side.
6. **Result precedence** — otherwise the strongest result wins:
   `confirmed_working` > `partially_working` > `broken` > `community_reported`.

Result preservation rules:

- No applicable observation → `unknown` (`scope: none`, `no_scoped_observation`).
- Exact-scoped `unknown` → `unknown` (`observation_unknown`).
- `not_tested` → preserved as `not_tested` (`observation_not_tested`); it still
  blocks launch paths as unresolved.
- `community_reported` → preserved as `community_reported`
  (`community_report_not_promoted`), never promoted.
- Cell confidence is the weakest confidence among the observations supporting
  the chosen status, so the matrix never overstates provenance.

## SDK v51+ hard filter

SDK v51 dropped Quest 1 support. For each application row,
`parse_sdk_major(application.sdk_version)` reads the numeric major version:

- major ≥ 51 → `in_scope: false`, `exclusion_reason` set, every cell `unknown`
  with `scope: "excluded"`, both paths `unknown`, and an `sdk_v51_excluded`
  diagnostic citing the supporting observation(s) (`F-010` in the seed).
  No observation is applied, even exact-scoped `confirmed_working` rows.
- missing `sdk_version` → `sdk_version_missing` diagnostic; the exclusion filter
  is not assumed and evidence is evaluated normally.
- non-numeric `sdk_version` → `sdk_version_unparsed` diagnostic; same.

## Diagnostics

`Diagnostic` is frozen with fields: `code`, `scope` (`component`, `cell`,
`launch_path`, `application`, `matrix`), `firmware_id`, `app_id`, `layer`,
`component`, `message`, `observation_ids`, `source_ids`.

| Code | Meaning |
|---|---|
| `no_firmware_profiles` | seed has no firmware rows; matrix has no rows |
| `no_applications_registered` | seed has no application rows; application matrix is empty |
| `component_unknown` | firmware component has no recorded presence evidence |
| `no_scoped_observation` | no observation matches the cell scope (names how many were excluded) |
| `claim_scope_insufficient` | matching evidence is partial or generic; cell stays `unknown` |
| `observation_unknown` | applicable observation recorded result `unknown` |
| `observation_not_tested` | applicable observation recorded result `not_tested` |
| `community_report_not_promoted` | only community-report evidence; stays `community_reported` |
| `conflicting_results` | exact evidence has both broken and working signals; stays `unknown` |
| `unknown_propagation` | launch path is `unknown`; names blocking layers |
| `sdk_v51_excluded` | application excluded by the v51+ filter |
| `sdk_version_missing` | application has no recorded SDK version |
| `sdk_version_unparsed` | application SDK version has no numeric major |
| `store_ui_account_dependency` | `store_ui` unresolved; cites section 4.2 meta-less behavior |

## CLI

```
questlegacy compatibility [--data DIR] [--firmware ID] [--app ID]
                          [--format md|json] [-o PATH]
questlegacy firmware ID [--data DIR] [--format md|json] [-o PATH]
```

- `compatibility` renders both matrices, the component model, and all
  diagnostics. `--firmware` accepts a profile id (`v28`) or normalized train
  (`28`); `--app` accepts an application id or a package name. Unknown
  firmware or application → exit `3`; malformed seed data → exit `2`.
- `firmware ID` keeps its existing keys (`firmware`, `source`, `release_train`,
  `components`) and adds `component_model` and `component_diagnostics`.

JSON output has `schema_version: "1"`, `firmware_matrix`, and
`application_matrix`. Markdown output has fixed sections: `Limitations`,
`Firmware × layer matrix`, `Firmware component model`,
`Firmware × application × layer matrix`, and `Diagnostics`. Both renderers are
deterministic: identical input produces byte-identical output.

For APK-level static Quest 1 triage before an application record exists, see
[`QUEST1_FIT.md`](QUEST1_FIT.md).

Sample (seed data, no applications seeded):

```
$ questlegacy compatibility --format md
| Firmware | Version | system | device_session | platform_init | entitlement | app_backend | store_ui | Direct launch | Library/launcher |
|---|---|---|---|---|---|---|---|---|---|
| v28 | 28.0.0.221.359.284529906 | not_tested | not_tested | not_tested | not_tested | unknown | unknown | unknown | unknown |
```

## Applications seed directory

`data/applications/*.json` files are loaded into `SeedData.applications` when
present. No verified application records are seeded yet, so the directory is
absent and the application matrix reports `no_applications_registered` while
the firmware matrix remains populated. Each application JSON object supports
`id`, `package_name`, optional `name`, `sdk_family`, `sdk_version`, `min_sdk`,
`target_sdk`, `source_id`, `confidence`, and `notes`. Applications follow the
same source-reference and vocabulary validation as other seed rows; synthetic
application records are only created in tests and temporary copies of the data
directory, never committed as seed facts.

## Limitations

- No headset hardware was exercised; every status comes from seeded
  observation rows.
- The register contains no `confirmed_working` rows, so the seed matrices show
  `not_tested`/`unknown` cells and `unknown` launch paths.
- `component_model` records only what the firmware profile states; component
  linkage beyond `depends_on` is documented architecture, not runtime probing.
- SDK version parsing reads a leading numeric major from the recorded
  `sdk_version` string; it does not parse APKs.
- Redaction is handled upstream in the evidence/protocol layers; compatibility
  reports contain only ids, enum values, and diagnostic messages.

## Tests

- `tests/unit/test_compatibility_profiles.py` — vocabulary, component order,
  dependency graph, unknown defaults, diagnostics.
- `tests/unit/test_compatibility_matrix.py` — cell evaluation, scope guards,
  conflicts, unknown propagation, store_ui axis, seed v28 matrix.
- `tests/unit/test_application_matrix.py` — SDK version parsing, v51 exclusion,
  partial-scope rejection, row ordering, empty-seed diagnostics.
- `tests/unit/test_compatibility_properties.py` — parametrized property tests
  over firmware × application × layer combinations and direct-layer state
  combinations asserting unknown propagation and no false promotion.
- `tests/unit/test_compatibility_cli.py` — CLI JSON/Markdown determinism,
  filters, exit codes, synthetic application loading, `firmware` component
  model.
- `validate-fixtures` includes a synthetic in-memory compatibility check
  (`compatibility matrix unknown propagation`).
