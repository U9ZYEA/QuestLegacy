# Quest 1 Fit Triage

`questlegacy quest1-fit APK` is a static intake filter for the question:

> Does this artifact have an observable gate that would prevent it from
> installing on a Quest 1 running the seeded v28 profile?

It is deliberately not a compatibility result. A `no_static_blocker` report means
no blocking gate was observed in the artifact; it does not mean the game launches,
renders, performs acceptably, or connects to its servers.

## Gates

| Check | Blocked when | Unknown when | What it proves |
|---|---|---|---|
| `min_sdk` | numeric `minSdkVersion` is above Android API 29 | manifest has no numeric value | installability against Android 10 / API 29, not runtime behavior |
| `native_abi` | native libraries exist but none are in `arm64-v8a` or `armeabi-v7a` | no native libraries (reported `not_applicable`) | an ARM ABI directory exists, not that its dependencies load |
| `sdk_major` | supplied SDK major is 51 or newer | no SDK version supplied, or no numeric major | the documented v51 Quest 1 support drop is avoided |
| `declared_devices` | never blocked by this check | no `com.oculus.supportedDevices` metadata, or the list omits `quest` / `monterey` | the manifest's declared device list, a distribution signal only |

API 29 comes from the seeded `v28` profile (`28.0.0.221.359.284529906`, Android
10). The ABI set is the Quest 1 ARM pair. SDK v51+ is the documented Quest 1
support drop recorded as observation `F-010`.

The SDK version is never inferred from symbols. Symbol presence is not linkage,
call, or runtime reachability, and a symbol shared across release trains cannot
identify a train. Pass `--sdk-version` only when the build metadata or a cited
source states it.

`declared_devices` is intentionally conservative. A missing list stays
`unknown`; a list that omits `quest` and `monterey` also stays `unknown` because
it may describe store distribution rather than sideload behavior. It never
blocks the report on its own.

## Overall status

- `blocked` - at least one hard gate failed. The artifact is not a Quest 1
  candidate without a different build.
- `no_static_blocker` - no hard gate failed. Unknown checks remain visible in
  the report and must be resolved before claiming anything.

Unknown is not promoted to pass and `no_static_blocker` is not promoted to
`confirmed_working`.

## Server surface

The report groups literal endpoint candidates from the analyzer by host family:

| Family | Meaning |
|---|---|
| `graph.oculus.com` | Oculus GraphQL host |
| `oculus.com` | Oculus domain family |
| `meta.com` | Meta domain family |
| `third_party` | every other valid `http(s)` host |

For each family it records endpoint count, distinct host count, and up to ten
example URLs. This is an inventory of strings in the artifact, not a
connectivity test: no DNS lookup, TLS handshake, HTTP request, authentication,
or version negotiation is performed.

Official game servers are controlled by their operators. If a server rejects a
Quest 1 client by build version, device attestation, entitlement, or account
state, a client-side tool cannot make it accept the device. Community or private
servers are game-specific work and require the operator's authorization and the
game's own protocol research. This project does not fake Meta login, forge
entitlements, intercept credentials, or bypass platform services.

## CLI

```powershell
questlegacy quest1-fit game.apk
questlegacy quest1-fit game.apk --sdk-version 28.0 --format json
questlegacy quest1-fit game.apk --sdk-version 28.0 -o fit.md
```

`--format json` is also selected by the global `--json` flag when `--format` is
omitted. Missing or malformed APKs exit `2`, matching `analyze` and `sdk-usage`.

## JSON output

```json
{
  "schema_version": "1",
  "artifact": {
    "file_name": "newer.apk",
    "size_bytes": 3512,
    "sha256": "...",
    "entry_count": 3
  },
  "package": "com.example.synthetic.newer",
  "version_name": "1.2.3",
  "version_code": 42,
  "engine": "unknown",
  "sdk_version": "28.0",
  "sdk_major": 28,
  "overall": "no_static_blocker",
  "checks": [
    {
      "id": "min_sdk",
      "label": "Android minSdk",
      "status": "pass",
      "observed": "29",
      "detail": "minSdk 29 is at or below Android API 29; installability is not runtime compatibility."
    },
    {
      "id": "native_abi",
      "label": "Native ABI",
      "status": "pass",
      "observed": "arm64-v8a",
      "detail": "An ARM ABI directory is present; native dependency and loadability checks were not performed."
    },
    {
      "id": "sdk_major",
      "label": "Platform SDK major",
      "status": "pass",
      "observed": "28.0",
      "detail": "SDK major 28 is below v51; this avoids the documented exclusion but is not a support claim."
    },
    {
      "id": "declared_devices",
      "label": "Declared devices",
      "status": "unknown",
      "observed": "-",
      "detail": "No com.oculus.supportedDevices metadata was observed; the manifest does not state a device list."
    }
  ],
  "server_families": [
    {
      "family": "third_party",
      "endpoint_count": 1,
      "host_count": 1,
      "examples": ["https://api.example.com/v1"]
    }
  ],
  "counts": {
    "native_libraries": 1,
    "native_abis": 1,
    "endpoints": 1,
    "server_families": 1,
    "sdk_symbol_evidence_rows": 0
  },
  "limitations": []
}
```

Markdown sections are `Checks`, `Summary`, `Server surface`, and
`Limitations`. Both renderers are deterministic, apply the shared redaction
layer, and refuse to emit credential-shaped output.

## How to use it on a newer game

1. Obtain the APK you are authorized to analyze.
2. Run `questlegacy analyze game.apk --format md` for manifest, engine, SDK
   symbol evidence, and endpoints.
3. Run `questlegacy quest1-fit game.apk --sdk-version <documented version>`.
4. If `blocked`, the artifact needs a different build; do not record a
   compatibility claim.
5. If `no_static_blocker`, the next step is an authorized runtime test on a
   Quest 1 v28 device, recorded as observation rows with a source, confidence,
   reproduction status, and test date. Static triage never substitutes for that
   test.

No game records are shipped. `data/applications/` is empty until a sourced
application record is added.

## Fixture check

`validate-fixtures` includes a `quest1 fit triage` check built from the
synthetic APK. It asserts the v28 gates pass, the declared-device check stays
unknown when metadata is absent, an SDK v51 input blocks, server families are
grouped, and both renderers are deterministic and credential-clean.

## Tests

- `tests/unit/test_quest1_fit.py`: gate statuses, v51 and minSdk blocks, non-ARM
  ABI, missing native libraries, missing SDK version, declared-device
  conservatism, server grouping, redaction, determinism.
- `tests/unit/test_quest1_fit_cli.py`: JSON, Markdown, output file, blocked
  cases, missing APK exit code.
