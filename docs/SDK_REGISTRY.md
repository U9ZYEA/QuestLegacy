# SDK Registry and Generation Comparison

The SDK registry records release-train component versions and documented API entries with a
source and confidence on every row. It is intentionally a transcription of cited release
notes and platform documentation, not a binary-derived SDK dump: no SDK packages, headers,
or binaries were inspected to produce these rows.

## Data model

`data/sdk/registry.json` holds a `registry_version`, an `sdk_versions` list, and an
`api_entries` list. The same rows are mirrored into the `sdk_versions` and `api_entries`
SQLite tables (migration 2), with foreign keys to `sources` and `CHECK` constraints on the
enumerated columns.

### `sdk_versions`

| Field | Required | Notes |
|---|---|---|
| `id` | yes | Stable row identifier, e.g. `SDK-V31-OVRPLUGIN` |
| `release_train` | yes | Normalized to `vNN`, e.g. `31` → `v31` |
| `component` | yes | Component label as written in the source, e.g. `OVRPlugin` |
| `version_label` | yes | Label printed by the source, e.g. `1.63`, `v31`, `Mobile SDK 28.0` |
| `internal_version` | no | The internal `1.x` API version when stated, e.g. `1.45` |
| `release_date` | no | ISO date from the release notes |
| `source_id` | yes | Must reference a registered source |
| `confidence` | yes | One of `documented`, `observed`, `reported` |
| `notes` | no | Provenance caveats, anomalies, secondary confirmation |

`(release_train, component)` is unique: one row per component per train.

Three axes are kept separate because they cannot always be collapsed into one value:

- **release train** — the Oculus/Meta Integration release number (`v28`);
- **component label** — the component and the version string the release notes print;
- **internal version** — the `1.x` API/SDK version where documented (`Mobile SDK 28.0` maps
  to API `1.45`).

Community mappings (for example Oculus Integration version → OVRPlugin version) are only
recorded with `reported` confidence and are not promoted to `documented` unless the cited
release notes state them directly.

### `api_entries`

| Field | Required | Notes |
|---|---|---|
| `id` | yes | Stable row identifier |
| `symbol` | yes | Exact symbol named in the source |
| `kind` | yes | `function`, `method`, `class`, `field`, `property`, `enum_value`, `type`, `message_type`, `endpoint`, `parameter` |
| `area` | yes | Human label for the subsystem/component (e.g. `Unity Integration / OVRBoundary`) |
| `status` | yes | `documented`, `added`, `deprecated`, `removed`, `changed`, `known_issue` |
| `sdk_version_id` | no | Binding to a `sdk_versions.id`; `null` for archive-wide documented symbols |
| `source_id` | yes | Must reference a registered source |
| `confidence` | yes | One of `documented`, `observed`, `reported` |
| `description` | no | What the source says about the symbol |
| `notes` | no | Additional provenance or caveats |

A row records only symbols that appear in the cited source. Absence of a symbol from this
registry is **not** evidence that the SDK lacks it, and absence from release notes is not
evidence of absence from the SDK.

### Confidence restrictions

SDK rows accept only `documented`, `observed`, and `reported`. `hypothesis` and `unverified`
are rejected by the Python models and by SQLite `CHECK` constraints. Release-note rows are
`documented`; community-derived mappings are `reported`.

## Source and coverage notes

The checked-in registry covers trains `v12`, `v23`, `v28`, `v29`, `v31`, and `v39`:

- `v12` (S-08): Mobile SDK changes, Platform integration 12.0, OVRPlugin 1.44.0;
- `v23` (S-21): Platform SDK additions (`LogDeepLinkResult`, `SetInstanceId`), Mobile SDK
  additions/removals, OVRPlugin 1.55.1, and the Unity Integration heading anomaly;
- `v28` (S-09): Mobile SDK 28.0 / API 1.45, OVRPlugin 1.60, Platform SDK 28.0;
- `v29` (S-10): Mobile SDK 29.0 / API 1.46, OVRPlugin 1.61, Platform SDK maintenance 28.0;
- `v31` (S-11): Mobile SDK 31.0 / API 1.48, OVRPlugin 1.63, Platform integration 31.1,
  OpenXR recommendation and Unity/OVRBoundary deprecations;
- `v39` (S-22): OVRPlugin 1.71, Platform 39.0, Unity/Unreal deprecations and minimum Android
  API Level 29.

Archive-wide entries from Platform SDK documentation (S-12, S-13) are kept unscoped
(`sdk_version_id` null) and are excluded from train-to-train deltas.

API deprecations listed in Unity and Unreal integration sections are recorded under those
integration area labels; they are not native `ovr_*` Platform SDK symbols. The two are kept
separate rather than conflated.

## Comparison semantics

`compare_trains(registry, old, new)` produces an `SdkComparison`:

- **components**: union of component labels in either train, each classified as `same`
  (label and internal version match), `changed`, `only_in_a`, or `only_in_b`;
- **only_in_a / only_in_b**: API entries present in one train whose `(symbol, kind, area)`
  key is absent from the other train;
- **status_changes**: entries present in both trains whose status or description differs;
- **unchanged_api_count**: entries present in both trains with the same status and
  description;
- **limitations**: fixed statements about what the comparison can and cannot claim.

Unknown release-train tokens raise `UnsupportedError`, mapped by the CLI to exit code `3`.
Duplicate `(symbol, kind, area)` keys within one train are a malformed registry
(`MalformedInputError`). Archive-wide entries without a version binding are excluded from
deltas.

## CLI

```
questlegacy inspect-sdk [--data DIR] [--train TRAIN] [--format md|json] [-o PATH]
questlegacy compare-sdk OLD NEW [--data DIR] [--format md|json] [-o PATH]
questlegacy firmware ID [--data DIR] [--format md|json] [-o PATH]

questlegacy database list-sdk-versions [--train TRAIN]
questlegacy database list-api-entries [--version SDK_VERSION_ID]
```

Examples:

```powershell
questlegacy inspect-sdk --train v31 --format md
questlegacy compare-sdk 31 39 --format json
questlegacy firmware v28
```

`inspect-sdk` renders the full registry or one release-train slice; `compare-sdk` renders
the comparison; `firmware` renders a firmware profile together with the SDK component rows
for its release train. `--train`/OLD/NEW accept either `31` or `v31` style tokens.

## Limitations

- Version rows and API entries are transcribed from cited release notes and documentation
  pages; no SDK binaries or headers were inspected for this build.
- API entries record only symbols named in the cited source; absence of a symbol from this
  registry is not evidence that the SDK lacks it.
- Release train, component label, and internal `1.x` version are separate axes;
  community-mapped internal versions carry `reported` confidence.
- Comparisons cover only entries explicitly present in the registry for each release train;
  archive-wide entries are excluded from deltas.
