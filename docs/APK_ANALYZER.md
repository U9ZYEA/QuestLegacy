# APK Analyzer (Phase 2)

Static, read-only analysis of user-supplied Android APKs (`.apk`, a zip container)
for Quest 1 preservation research. The analyzer records what is present in the
artifact, with the method used to observe it, and never promotes static presence
to a runtime or compatibility claim.

## Guarantees

- **Read-only.** The APK is opened through Python's `zipfile` in read mode. No
  entry is extracted to disk, no code is executed, and no network access is made.
- **In-memory and bounded.** Container entry count, per-entry declared size,
  total declared uncompressed size, stream reads, table sizes, scan windows, and
  result counts all have ceilings (see [Limits](#limits)).
- **Credential-free output.** Every extracted string, manifest value, ELF
  metadata string, SDK example, endpoint URL, and entry path passes through the
  redaction layer (`questlegacy.protocols.redaction`) before it reaches a
  report. A final recursive `redact_value` pass in `ApkAnalysis.to_dict()` and a
  final `redact_text` pass in Markdown rendering act as safety nets.
- **Presence, not proof.** Each finding carries a `method` and a `confidence`
  class (`observed` for every present-in-artifact value). String presence, type
  presence, and method presence are reported separately. An engine label is an
  inference from marker paths, not a proven runtime fact. No SDK version is
  inferred from symbol names.
- **No artifact redistribution.** The repository stores no APKs, extracted
  assets, or decoder output. Tests build synthetic fixtures from code.

## Pipeline

| Stage | Module | Output | Failure behavior |
|---|---|---|---|
| Container | `apk/container.py` | Validated entry list, bounded reads, file SHA-256 | `ContainerError` stops analysis |
| Manifest | `apk/axml.py`, `apk/manifest.py` | Structured `ManifestInfo` | `AxmlError` / `ManifestError` stops analysis |
| DEX | `apk/dex.py` | String, type descriptor, and method-name tables | `DexError` recorded as a `dex` issue; other DEX files continue |
| Native libraries | `apk/native_libraries.py` | ELF class/endian/machine, `SONAME`, `DT_NEEDED`, exported symbol count, notable symbols | `ElfError` recorded as an `elf` issue; other libraries continue |
| Engine | `apk/engine.py` | Inferred engine label, components, marker findings | Never fails; missing markers yield `unknown` |
| SDK indicators | `apk/sdk_detector.py` | Separate string/type/method presence, totals, native SDK library and symbol findings | Never fails |
| Endpoints | `apk/endpoint_detector.py` | Redacted URL and host candidates with sources and methods | Never fails |
| Report | `apk/report.py` | Deterministic JSON (`schema_version: "1"`) and Markdown | — |

### Container

`ApkContainer` rejects archives with unsafe entry paths (absolute paths,
backslashes, drive prefixes, `..` segments, empty interior segments, NUL bytes),
duplicate entry names, encrypted entries, and entries over the entry or total
size ceilings. Reads use a hard ceiling and grow the read window by at most the
remaining allowance so a lying central directory cannot exhaust memory.

### Manifest (binary AXML)

The AXML parser decodes the resource string pool (UTF-8 and UTF-16 variants),
resource map, start/end element chunks, and typed attributes. Attribute names
for the `android` namespace resolve through the resource map when the string
pool name is empty (a common obfuscation technique).

Extracted fields:

- `package`, `versionName`, `versionCode`, `minSdkVersion`,
  `targetSdkVersion`, `compileSdkVersion` (manifest attribute or `uses-sdk`);
- application `name` and `label`;
- permissions from both `uses-permission` and `uses-permission-sdk-23`;
- components: `activity`, `activity-alias`, `service`, `receiver`, `provider`,
  with `exported` and parsed `intent-filter` actions, categories, and data
  attributes;
- application `meta-data` name/value (or resource reference fallback);
- `uses-feature` (name, `glEsVersion`, `required`) and `uses-native-library`;
- launcher activity: first activity/alias with an intent filter containing
  `android.intent.action.MAIN` and `android.intent.category.LAUNCHER`.

`resources.arsc` is not parsed. Resource references remain their raw `@0x...`
values. Manifest parsing failure is a malformed-input error (CLI exit `2`).

### DEX tables

`parse_dex` validates the `dex\nNNN\0` magic, header size (`0x70`), endian tag,
declared file size, and header table bounds before decoding:

- `string_ids`: ULEB128 UTF-16 length prefix, then UTF-8 bytes to NUL, capped at
  `MAX_STRING_BYTES` per string and `MAX_STRINGS` entries;
- `type_ids`: descriptor string indices;
- `method_ids`: class type index and method name string index.

No class definitions, bytecode, control flow, or deobfuscation are analyzed. A
corrupted DEX produces an issue and the remaining container analysis continues.

### Native libraries

Every `lib/<abi>/*.so` entry is parsed independently. `abi_from_path` reads the
single ABI directory between `lib/` and the filename.

`parse_elf` supports 32-bit and 64-bit ELF, little- and big-endian, with bounds
checks on the header, section table, section data, dynamic table, and dynamic
symbol table:

- machine names: `x86` (3), `arm` (40), `x86_64` (62), `aarch64` (183), else
  `machine_<n>`;
- `SHT_DYNAMIC`: `DT_NEEDED` list and `DT_SONAME` from the linked string table;
- `SHT_DYNSYM`: exported symbols are defined (`st_shndx != SHN_UNDEF`) with
  `STB_GLOBAL` or `STB_WEAK` binding;
- notable exported symbols are a capped subset matching `ovr_*`,
  `ovrMessage_*`, `Unity*`, `il2cpp_*`, `JNI_OnLoad*`, `ANativeActivity*`,
  `GameActivity*`;
- `SHT_NOBITS` sections (`.bss`) are accepted without file-bounds checks since
  they occupy memory only;
- SDK library classification by basename:
  - `libovrplatformloader.so` → `platform_loader`
  - `libovrplatform.so` → `platform`
  - `libOVRPlugin.so` → `unity_plugin`

Libraries with no section header table yield a limited `ElfInfo` with an issue
note; a corrupt library yields an `elf` issue.

### Engine detection

`detect_engine` scans entry names for marker paths and reports each marker with
method `asset_path` or `native_library` and confidence `observed`:

- **Unity:** `lib/<abi>/libunity.so`, `lib/<abi>/libil2cpp.so`,
  `lib/<abi>/libmono*.so`, `assets/bin/Data/Managed/*.dll`,
  `assets/bin/Data/globalgamemanagers(.assets)`, `assets/bin/Data/data.unity3d`;
- **Unreal:** `lib/<abi>/libUE4.so` / `libUnreal.so`, `assets/**/*.pak`,
  `UE4CommandLine.txt`.

The engine label is `unity`, `unreal`, `ambiguous` when both marker families are
present, or `unknown` when none are found. Components list the observed marker
families (for example `il2cpp`, `unity_runtime`, `mono`, `managed_assemblies`,
`unity_data`, `unreal_runtime`, `unreal_pak`, `unreal_commandline`).

### Platform SDK indicators

`detect_sdk` scans DEX string, type, and method-name tables and native ELF
exported symbols. Patterns are checked independently in each table:

| Pattern | String table | Type table | Method table |
|---|---|---|---|
| `ovr_PlatformInitialize*` | yes | — | yes |
| `ovr_Entitlement_GetIsViewerEntitled` | yes | — | yes |
| `ovr_User_Get*` | yes | — | yes |
| `ovrMessage_*` | yes | — | yes |
| `com.oculus.*` | yes | yes | — |
| `com.meta.*` | yes | yes | — |

Dotted forms (`com.oculus.platform.Platform`) come from type descriptors such
as `Lcom/oculus/platform/Platform;`. Because DEX stores method and type names in
the string pool, the string table can contain identifiers that also appear in
the type or method tables; the three presence lists are therefore reported
separately and never summed into a single "SDK found" boolean. Each list shows
up to 20 distinct examples and a distinct match count. The `totals` block
reports `ovr_*` string symbols, `ovr_*` method symbols, `ovrMessage_*` method
symbols, `com.oculus.*` / `com.meta.*` type descriptors, and the DEX file count.

Native findings list classified SDK libraries (`method: native_library`) and
exported SDK-family symbols (`method: elf_symbol`), each with confidence
`observed`.

For registry correlation, the detector also records a bounded
`symbol_evidence` table: every distinct exact SDK-family identifier observed in
a DEX string table, DEX `method_ids` name, DEX `type_ids` descriptor, or ELF
exported symbol, with its method, origin detail, and `observed` confidence.
Only identifier-shaped values are collected (`ovr_*`, `ovrMessage_*`,
`vrapi_*`, `VRAPI_*`, `ovrTouch_*`, `ovrVideo*`, and dotted `com.oculus.*` /
`com.meta.*` descriptors). The table is capped at
`MAX_SYMBOL_EVIDENCE = 2000` rows; `symbol_evidence_truncated` reports whether
the ceiling was reached. Duplicate `(symbol, method, detail)` rows are
collapsed.

No SDK generation, version, or compatibility conclusion is emitted. The
analyzer does not invent symbol names beyond what the tables contain, and a
symbol's presence is not evidence that the app links or calls it. See
[`SDK_USAGE.md`](SDK_USAGE.md) for exact-symbol correlation against the
documented registry.

### Endpoints

Candidate URLs and bare known-family hosts are extracted from:

- DEX strings (`method: dex_string`, source `dex:<entry>`);
- printable ASCII runs (6+ chars) in native libraries up to 32 MiB per library
  (`method: elf_string`, source `native:<path>`);
- text-suffixed entries (`.json`, `.xml`, `.txt`, `.cfg`, `.ini`, `.yaml`,
  `.yml`, `.html`, `.htm`, `.js`, `.csv`, `.properties`, `.plist`) up to 2 MiB
  each and at most 500 files (`method: asset_string`, source `asset:<path>`).

URLs are validated for a syntactically valid host containing a dot. Bare hosts
are matched only for the known domain families so arbitrary dotted strings do
not flood the report. Hosts are classified by `classify_host`:

- `graph.oculus.com` → `graph.oculus.com`
- `oculus.com` and subdomains, `oculuscdn.com` → `oculus.com`
- `meta.com` and subdomains → `meta.com`
- `facebook.com`, `fb.me`, `fbcdn.net`, `facebook.net` and subdomains →
  `facebook`
- everything else → `third_party`

Endpoints are deduplicated by redacted value, sorted by `(family, host, value)`,
capped at 1000 entries with up to 8 sources and all observed methods per entry.
They are literal candidates from artifact strings, not verified network
destinations, and no request is made to them.

## Redaction

`questlegacy.protocols.redaction` is the ingest guard shared by the analyzer
(and available to later protocol work):

- keyed assignments for `oc_www_at`, `access_token`, `refresh_token`,
  `id_token`, `session_key`, `device_key`/`DeviceKey`,
  `MetaProfileGenericAuthMap`, `password`/`passwd`, `secret`, `api_key`,
  `auth_token`, `authorization` — quoted strings and brace-delimited blobs are
  consumed whole; `key=value` / `key: value` shape is kept with `[REDACTED]` as
  the value;
- `Bearer <token>` (8+ chars), JWT shape `eyJ...`.`...`.`...`, and
  `OC|<appid>|<token>` access tokens;
- `redact_url`: removes userinfo, replaces sensitive query parameter values and
  sensitive fragment values while preserving scheme, host, path, fragment, and
  non-sensitive parameters;
- `redact_value`: recursive over dict/list/tuple/str;
- patterns are deliberately narrow so SHA-256 hashes, normal paths, and API
  names survive unchanged.

`redactions_applied` counts `[REDACTED]` markers in the serialized analysis
dictionary (so a redacted value repeated in two fields counts twice). It is a
reporting counter, not a security boundary; the boundary is that raw values are
never placed in output fields and the final render passes apply redaction again.

## JSON output shape

Top-level keys (schema `1`):

```json
{
  "schema_version": "1",
  "artifact": {
    "file_name": "game.apk",
    "size_bytes": 1234,
    "sha256": "...",
    "entry_count": 9
  },
  "manifest": {
    "package": "...",
    "version_name": "...",
    "version_code": 42,
    "min_sdk": 29,
    "target_sdk": 29,
    "compile_sdk": null,
    "application_name": "...",
    "application_label": "...",
    "permissions": [],
    "components": [],
    "meta_data": [],
    "uses_features": [],
    "uses_native_libraries": [],
    "launcher_activity": "..."
  },
  "dex": [],
  "native_libraries": [],
  "engine": {"engine": "unknown", "components": [], "markers": []},
  "sdk_indicators": {
    "string_presence": [],
    "type_presence": [],
    "method_presence": [],
    "totals": {},
    "native_libraries": [],
    "native_symbols": [],
    "symbol_evidence": [],
    "symbol_evidence_truncated": false
  },
  "endpoints": [],
  "issues": [],
  "limitations": [],
  "redactions_applied": 0
}
```

The artifact records only the base file name (no directory path) and no
timestamps. Findings carry `{value, method, confidence, detail}` where
applicable. Ordering is deterministic: container entries keep zip order, DEX
entries are sorted numerically (`classes.dex`, `classes2.dex`, …), native
libraries are sorted by path, SDK patterns use a fixed order with sorted
examples, and endpoints are sorted as described above.

Each `symbol_evidence` row carries `{symbol, method, confidence, detail}`, for
example `{"symbol": "ovr_User_GetLoggedInUser", "method":
"dex_method_reference", "confidence": "observed", "detail": "classes.dex
method_ids"}`.

Markdown output contains the same sections: artifact header, Manifest (with
permissions, components, meta-data, features), DEX, Native libraries, Engine,
Platform SDK indicators (including the observed SDK symbol table), Endpoints,
Issues, and Limitations.

## CLI

```powershell
questlegacy analyze game.apk                    # Markdown to stdout
questlegacy analyze game.apk --format json      # JSON to stdout
questlegacy analyze game.apk -o report.md
questlegacy report game.apk --format md -o report.md
questlegacy validate-fixtures
questlegacy database list-apps
```

`--format json` is also selected by the global `--json` flag when `--format` is
omitted. `analyze` and `report` are the same renderer: analyze the APK and emit
Markdown or JSON.

Exit codes:

- `0` — analysis completed (findings are data, not exit-code failures) or
  fixture checks passed;
- `1` — a `validate-fixtures` check failed;
- `2` — malformed input (container, AXML, manifest), missing APK, missing
  database, or evidence-rule violation.

## Synthetic fixtures and tests

`src/questlegacy/testing/synthetic.py` builds deterministic offline fixtures
with fixed zip timestamps, no randomness, and no real binaries:

- `build_axml` / `build_manifest`: AXML string pool (UTF-8 or UTF-16), resource
  map, elements/attributes including obfuscated attribute-name mode;
- `build_dex`: valid header, string/type/method tables, Adler-32 checksum, and
  SHA-1 signature;
- `build_elf`: 32-bit ARM and 64-bit AArch64 (and other machines), `.dynstr`,
  `.dynsym`, `.dynamic` (`DT_NEEDED`, `DT_SONAME`), `.rodata`, `.shstrtab`,
  optional `.bss` (`SHT_NOBITS`);
- `build_synthetic_apk`: synthetic Unity app covering manifest, DEX, both ABI
  library sets, SDK symbols, engine markers, endpoints, and redaction decoys;
- `build_malformed_corpus`: truncated zip, non-zip bytes, path traversal,
  duplicate entries, oversized entry (under tight limits), bad AXML, missing
  manifest, corrupt DEX, corrupt ELF.

`questlegacy validate-fixtures` runs checks over these fixtures. Malformed
cases must either raise a clean analyzer error or degrade to a reported `issue`
without crashing:

| Fixture | Expected outcome |
|---|---|
| `truncated_zip`, `not_zip` | `ContainerError` |
| `path_traversal` | `ContainerError` |
| `duplicate_entries` | `ContainerError` |
| `oversized_entry` | `ContainerError` under reduced limits |
| `bad_axml` | `AxmlError` |
| `missing_manifest` | `ManifestError` |
| `corrupt_dex` | analysis succeeds with a `dex` issue |
| `corrupt_elf` | analysis succeeds with an `elf` issue |

Tests cover redaction (unit + adversarial analyzer test), AXML round-trips and
obfuscated names, manifest fields, container policy/limits, DEX parsing and
bounds, ELF 32/64 parsing and corruption, engine detection, SDK separation,
endpoint extraction/classification, deterministic JSON/Markdown reports, and
CLI commands.

## Limits

- Static analysis only: no code is executed and no runtime behavior is verified.
- Findings are presence in artifact structures, not proof of execution,
  linkage, or runtime reachability.
- `resources.arsc` is not parsed; manifest resource references remain `@0x...`
  strings.
- DEX string, type, and method tables are scanned; bytecode, control flow, and
  obfuscation are not analyzed.
- Native ELF metadata comes from section headers; libraries without them yield
  limited metadata. Only `.dynamic` / `.dynsym` via section headers are read;
  `PT_DYNAMIC` program headers are not used as a fallback. `DT_VERNEED` and
  symbol versions are not decoded.
- Endpoints are literal string candidates, not verified destinations. Asset
  text scanning is capped at 500 files and 2 MiB per file; native string
  scanning is capped at 32 MiB per library; endpoint output at 1000 entries.
- Binary entries with a text-like suffix are skipped when NUL bytes appear in
  the first 4 KiB. Only the manifest AXML is parsed; other binary XML resources
  are not.
- Container limits: 100,000 entries, 256 MiB declared uncompressed per entry,
  1 GiB declared total uncompressed.
- No headset, emulator, or network validation is performed.
- An engine label is inferred from marker paths, not proven by execution.
- No SDK version or compatibility result is produced. Compatibility conclusions
  live in the evidence database and require their own sources and confidence.

## Design decision: standard-library parsers

The Phase 0 report listed candidate third-party libraries (`pyaxmlparser`,
`lief`, `androguard`) to validate before adoption. Phase 2 instead implements
the required AXML, DEX-table, and ELF subset directly with the standard library:

- the project stays at zero runtime dependencies and installs on any Python
  3.12+ environment without native wheels;
- every parser bound and failure mode is explicit and testable against the
  synthetic corpus (including deliberate corruption);
- the analyzed surface is small: manifest fields, three DEX tables, and ELF
  section-header dynamic metadata. Full DEX bytecode decoding or `resources.arsc`
  was not needed for presence evidence.

Trade-off: this is not a general-purpose APK/DEX tool. If a later phase needs
resource resolution or DEX disassembly, an optional parser backend can be added
behind the existing models without changing the evidence contract.
