# SDK Usage Evidence

`questlegacy sdk-usage APK` correlates the exact SDK-family symbols observed in
an APK by the read-only analyzer with the documented API entries in
`data/sdk/registry.json`. It answers a narrow question:

> Which symbols transcribed into the registry are physically present in this
> artifact's DEX tables or exported ELF symbols?

It does **not** answer which SDK generation an app linked, which API version it
was compiled against, whether a symbol is called, or whether the app works on a
headset. Those remain open research questions.

## Why exact matching only

The analyzer records table presence, not linkage. The correlation therefore uses
exact string equality between an observed symbol and `api_entries.symbol`. There
is no prefix, suffix, case-insensitive, or fuzzy matching, and no symbol is
expanded into a family. Consequences:

- `ovr_PlatformInitializeAndroidAsynchronous` matches only that documented row,
  not `ovr_PlatformInitializeAndroid` or `ovr_PlatformInitialize2`.
- A symbol observed in a DEX string table, a `method_ids` name, and an ELF
  export produces three evidence rows for one matched registry entry.
- DEX type descriptors are normalized from `Lcom/oculus/platform/Platform;` to
  `com.oculus.platform.Platform` before comparison, so documented class entries
  can match.
- Registry entries with no observed symbol are listed separately as unobserved;
  that is not evidence of absence from the SDK or of non-use by the app.

## What is collected from the APK

The analyzer (`apk/sdk_detector.py`) records a bounded `symbol_evidence` table
alongside its existing presence lists:

| Method | Origin | Example symbol |
|---|---|---|
| `dex_string` | DEX string table | `ovr_User_GetLoggedInUser` |
| `dex_method_reference` | DEX `method_ids` name | `ovr_Entitlement_GetIsViewerEntitled` |
| `dex_type_reference` | DEX `type_ids` descriptor, dotted | `com.oculus.platform.Platform` |
| `elf_symbol` | ELF exported symbol | `vrapi_PollEvent` |

Only SDK-family-shaped identifiers are collected:

- `ovr_*`, `ovrMessage_*`, `ovrTouch_*`, `ovrVideo*`;
- `vrapi_*`, `VRAPI_*`;
- dotted `com.oculus.*` and `com.meta.*` descriptors.

Every evidence row carries confidence `observed`. Duplicate
`(symbol, method, detail)` rows are collapsed. The table is capped at 2000 rows;
when the cap is reached the report adds a limitation saying evidence may be
missing. Ordinary strings, endpoints, and arbitrary dotted values are not
collected.

## Output

`sdk-usage` emits schema version `1` as deterministic JSON or Markdown. Top-level
JSON keys:

```json
{
  "schema_version": "1",
  "registry_version": "sdk-registry-2026-12-18",
  "artifact": {
    "file_name": "game.apk",
    "size_bytes": 3512,
    "sha256": "...",
    "entry_count": 9
  },
  "package": "com.example.synthetic.game",
  "version_name": "1.2.3",
  "version_code": 42,
  "engine": "unity",
  "counts": {
    "registry_api_entries": 46,
    "matched_entries": 3,
    "unobserved_entries": 43,
    "matched_evidence_rows": 10,
    "unregistered_symbols": 1,
    "observed_symbol_evidence_rows": 14
  },
  "matched_entries": [],
  "unobserved_entries": [],
  "unregistered_symbols": [],
  "limitations": []
}
```

Each matched entry repeats the registry row (`id`, `symbol`, `kind`, `area`,
`status`, `source_id`, `confidence`, `sdk_version_id`, `description`, `notes`),
resolves `release_train` and `component` when the entry is bound to an
`sdk_versions` row, and adds `evidence`:

```json
{
  "method": "elf_symbol",
  "confidence": "observed",
  "detail": "lib/arm64-v8a/libovrplatformloader.so exported symbol"
}
```

Archive-wide entries (`sdk_version_id: null`) report `release_train: null` and
`component: null`. Unobserved entries use the same row shape without
`evidence`. Unregistered symbols list `{symbol, evidence}` for SDK-family
identifiers that have no registry row.

Counts are exact totals for the run: registry entries, matched entries,
unobserved entries, evidence rows attached to matched entries, unregistered
symbols, and all observed symbol evidence rows.

### Markdown sections

1. artifact header (SHA-256, size, package, version, engine, registry version);
2. summary metric table;
3. matched documented API entries with kind, area, status, scope, source,
   confidence, evidence methods, and the registry description;
4. unobserved documented API entries with an explicit non-absence note;
5. unregistered SDK-family symbols;
6. limitations.

## What it deliberately does not do

- **No SDK version inference.** The report never selects a release train,
  internal `1.x` version, or Oculus Integration version from symbol presence.
  A symbol shared across trains cannot identify a train.
- **No compatibility claim.** Nothing is written to the evidence database, the
  firmware matrix, the application matrix, or the mock adapter path.
- **No overclaim from community data.** Matched rows keep their registry
  `status` and `confidence`; a `reported` row stays `reported`.
- **No network, execution, or APK modification.** The analyzer opens the APK
  read-only; correlation runs in memory.
- **No credential output.** All strings pass through the shared redaction layer
  and the renderers refuse to emit output if credential-shaped text survives.

The report limitations state all of this, including that DEX/ELF table presence
is not proof of linkage, invocation, or runtime reachability, and that
server-side endpoint entries and managed Unity/Unreal integration symbols are
not expected in the scanned tables.

## CLI

```powershell
questlegacy sdk-usage game.apk
questlegacy sdk-usage game.apk --format json
questlegacy sdk-usage game.apk --data data -o usage.md
```

`--data DIR` selects the data directory holding `sdk/registry.json` (default
`data`, or `QUESTLEGACY_DATA`). If the registry is absent, the loader yields an
empty registry and every observed SDK-family symbol is reported as
unregistered. `--format json` is also selected by the global `--json` flag when
`--format` is omitted.

Exit codes match the rest of the CLI: `0` success, `2` unreadable or malformed
APK, `3` unsupported/unknown values surfaced by the registry loader.

## Synthetic fixture check

`validate-fixtures` includes an in-memory check (`sdk usage correlation`) built
from the synthetic APK and a small synthetic registry. It asserts:

- two exact matches and one unobserved entry;
- method provenance for a matched symbol covers DEX method, DEX string, and ELF
  export;
- `ovr_PlatformInitializeLegacy` and `ovr_User_GetLoggedInUser` are reported as
  unregistered when the synthetic registry omits them;
- counts, deterministic JSON/Markdown, limitations, and credential-clean
  output.

The check runs with no files on disk and no hardware.

## Registry gaps

Unregistered symbols are the useful research output. A symbol that appears in
an artifact but not in `api_entries` is a candidate for transcription, not an
automatic registry row. Adding one still requires a cited source and an allowed
confidence (`documented`, `observed`, or `reported`), and a release-train
binding only when the source states it. See
[`SDK_REGISTRY.md`](SDK_REGISTRY.md).

Absence works the other way too: 43 of 46 registry entries are unobserved for
the synthetic fixture simply because the fixture contains three SDK calls.
Unobserved means "not in the scanned tables", nothing more.

## Tests

- `tests/unit/test_sdk_usage.py`: exact matching, scoped entry resolution,
  dotted type matching, empty registry, redaction and determinism, truncation
  limitation, bounded symbol collection.
- `tests/unit/test_sdk_usage_cli.py`: JSON/Markdown output, output file,
  missing/malformed APK exit codes.
- `tests/unit/test_analyzer.py`, `test_sdk_detector.py`: symbol evidence rows,
  method provenance, and the analyzer snapshot.
