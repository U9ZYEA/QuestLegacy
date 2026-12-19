# QuestLegacy — Phase 0 Research Report

**Status:** pre-implementation research deliverable
**Compiled:** 2026-12-18
**Scope:** Meta Quest 1 (monterey), Oculus Platform SDK generations 2018–2022, firmware v28,
community authentication/entitlement reports, existing preservation projects.
**Rule applied:** every claim below is tagged `[DOC]` documented, `[OBS]` directly observed in a
primary artifact, `[REP]` community-reported, `[HYP]` hypothesis. Nothing unverified is promoted
to "confirmed".

---

## 0. Executive summary

1. **The premise needs one correction.** PrivateQuest does not perform Meta authentication. It is a
   Bluetooth-LE replacement for the Meta Horizon companion app that *provisions* a headset with
   account tokens minted elsewhere, by Meta's own login flow, on a phone. The correct description is
   **account-session provisioning**, not authentication. `[OBS]`

2. **That distinction is the whole project.** Quest identity is split across four independent layers:
   device account session, platform-service SDK initialization, per-app entitlement check, and
   game-specific backend auth. A working layer-1 does not prove layer-2, 3, or 4 works, and the
   community reports do not separate them.

3. **Meta's own documentation supports the entitlement report.** The entitlement check is explicitly
   documented as not requiring an internet connection, and is a local platform-service call
   (`ovr_Entitlement_GetIsViewerEntitled()`) whose result arrives on the SDK message queue. This is
   consistent with entitlement checks continuing to pass on an offline, token-provisioned headset —
   but consistency is not proof. `[DOC]` + `[HYP]`

4. **Radium is probably orthogonal evidence.** Radium is a private-server revival running an older
   Rec Room client repointed at community infrastructure, with its own account system. Its success on
   Quest hardware says little about Oculus platform entitlement. It must be analyzed as an APK, not
   cited as platform evidence. `[REP]` + `[HYP]`

5. **v28 is the Android 7.1.1 → Android 10 transition for Quest 1**, not merely "an old firmware".
   Build `28.0.0.221.359.284529906`, fingerprint `oculus/vr_monterey/monterey:10/QQ3A.200805.001/...`,
   build date 2021-04-21. This makes v28 a boundary case for runtime behavior, not a representative
   "old Quest" sample. `[OBS]` (third-party firmware mirror) / `[REP]`

6. **Quest 1's ceiling is documented.** Final feature release v50 (Feb 2023), security/bugfix support
   through Aug 2024, Quest 1 app updates frozen 2025-05-02, and SDK v51+ (April 2023) dropped Quest 1
   support. Any compatibility claim must state which side of those lines it sits on. `[DOC]`

7. **Recommended build order is unchanged from the brief, with one insertion:** a strict evidence
   schema and source registry must land before the APK analyzer, because the analyzer's output is
   only useful if it is stored as evidence with provenance.

---

## 1. Existing projects — what they actually do

Surveyed because the brief asks for it and because capability overclaim is the main failure mode in
this space.

### 1.1 FreeXR / freexr-guides — PrivateQuest setup guide `[OBS]`

- Repository: `github.com/FreeXR/freexr-guides`, file `privatequest-setup.md`.
- Content: an end-to-end procedure, not software. Steps: block the headset from the internet;
  back up `DeviceKey` and account tokens; factory reset; claim the headset with PrivateQuest;
  disable OTA; set time; enable ADB/TCP; `pm disable-user --user 0 com.oculus.updater`;
  install Lightning Launcher; root with Event Horizon; block Meta domains at the DNS layer.
- Explicit statements worth preserving:
  - PrivateQuest "implements most of the BLE calls needed to remotely control the headset".
  - The Meta Horizon app talks to a `Companion Server` service on-device that holds Android admin
    privileges; the guide treats re-pairing the official app as a forced-upgrade risk.
  - `oc_www_at` cookie → GraphQL `doc_id=7400628006644133` → device key. This is a documented
    GraphQL document ID, useful for protocol research.
  - `com.oculus.twilight` stores `prefs_db` (SQLite) with `MetaProfileGenericAuthMap`
    (JSON containing `userID` and `token`) and `MetaUserID`.
  - A "meta-less" mode exists (`Set combined token`), and its documented consequence is that
    apps become invisible/unopenable until a third-party launcher is installed.
- **Capability assessment:** high-quality operational documentation. No parser, no database, no
  reproducibility harness, no version matrix. It is the best available description of the
  provisioning surface and it is *not* a preservation toolkit.

### 1.2 PrivateQuest (XDA thread) `[OBS]`

- Third-party Android app (min SDK 21), BLE only, explicitly "Internet access is not required and
  not used".
- Claimed support: Quest 1, 2, 3, 3S, Pro, Go.
- Features: account-less initial setup, DeviceKey set/generate, ADB + ADB-over-TCP, time, Wi-Fi,
  Chromecast, device info.
- Thread states the DeviceKey is a **32-byte authentication key** used to authorize the BLE
  connection, never displayed on the headset or in official apps, and that a factory reset is the
  recovery path when it is unknown.
- Thread also documents a firmware "killswitch": going online with ADB enabled and no developer
  account can deactivate ADB in a way a factory reset does not clear.
- **Capability assessment:** it is a companion-protocol client. It is the reference implementation
  of the *transport* we need to document. It is not an auth server and does not mint tokens.

### 1.3 Event Horizon / eureka_panther exploit `[OBS]`

- `github.com/veygax/eventhorizon` — on-device root + "AiO tweaks", including a Meta domain blocker
  with enable-on-boot.
- `github.com/FreeXR/eureka_panther-adreno-gpu-exploit-1` — Adreno GPU memory-corruption exploit
  giving arbitrary kernel read/write on Eureka/Panther (Quest 3/3S). Explicit warning that any
  `/system` write hard-bricks because Meta does not release the keys.
- **Relevance:** establishes the community's root/OTA-blocking toolchain and the hard brick boundary.
  QuestLegacy will not touch firmware, bootloaders, or `/system`.

### 1.4 Oculess `[OBS]`

- `github.com/ptrpaws/Oculess` — removes account requirements and telemetry via device-owner
  privileges. README now states much of it no longer works and points at LightningLauncher for the
  simple cases.
- **Relevance:** proves the account-gating surface has moved over time. A v28-era result cannot be
  generalized forward.

### 1.5 QUEST-3-ROOT write-up `[OBS]`

- `github.com/Soliver84/QUEST-3-ROOT` documents the companion BLE GATT layout:
  - Service `Companion`: `0000FEB8-0000-1000-8000-00805F9B34FB`
  - Characteristic `ccs`: `7a442881-509c-47fa-ac02-b06a37d9eb76`
  - Characteristic `status`: `7a442666-509c-47fa-ac02-b06a37d9eb76`
  - Descriptor `Configuration`: `00002902-0000-1000-8000-00805f9b34fb`
- Also documents that system apps are odexed and the deodex path (baksmali → smali → dex2jar).
- **Relevance:** this is the concrete protocol target for any future companion research, and the
  deodex recipe is directly reusable for analyzing Quest system applications from a user-supplied
  firmware image.

### 1.6 Radium / RecVerse / Vanilla / Stella `[REP]`

- Radium: private-server revival of Rec Room, initially a 2021-era client, announced move to a 2023
  build in Sept 2026. Quest standalone build distributed through their Discord; account created on
  their website; login uses the Radium account, not Meta.
- RecVerse FAQ states Quest 1 and Oculus Go are **not** supported standalone.
- Vanilla/RecFlare are separate revivals with their own launchers and server implementations.
- **Capability assessment:** these are game-specific backend replacements. They demonstrate that a
  client can be repointed at community servers. They do not demonstrate platform-service
  compatibility, and their legal footing differs from a documentation project.

### 1.7 Gap analysis

| Need | Existing project | Gap QuestLegacy fills |
|---|---|---|
| APK compatibility report | none public | static analyzer + versioned report schema |
| SDK generation map | scattered release notes | machine-readable registry with sources |
| Evidence tracking | forum posts, videos | SQLite with provenance + confidence constraints |
| Firmware matrix | firmware mirrors | normalized profiles with build fingerprints |
| Protocol schemas | reverse-engineering write-ups | typed models + synthetic fixtures + redaction |
| Reproducible tests | none | synthetic APK/AXML fixtures, no hardware required |

---

## 2. Platform SDK generations

### 2.1 Version scheme `[DOC]`

- Archived release notes run from **1.6.0 through 1.43.0**, then continue as **v12 … v23**.
- The v12 release notes state: *"Version 12.0 of several Oculus SDKs follow version 1.43."* The
  versioning was re-based to align across Oculus releases.
- Community mapping of Oculus Integration → internal SDK version (medium confidence):
  v12.0 → 1.44.0, v13.0 → 1.45.0, v14.0 → 1.46.0, v15.0 → 1.47.0, v16.0 → 1.48.0,
  v17.0 → 1.49.0, v18.0 → 1.50.0, v19.1 → 1.51.0, v20.1 → 1.52.1, v23.1 → 1.55.1.
- Mobile SDK numbering is separate: e.g. v28 notes reference "Mobile SDK 28.0 (API 1.45)",
  v29 references "Mobile SDK 29.0 (API 1.46)".
- **Consequence for the registry:** a single `sdk_version` column is wrong. The schema needs
  `(release_train, internal_version, component)` because 28, 1.45, and "Mobile SDK 28.0" can all
  describe the same shipment.

### 2.2 Quest 1 support window `[DOC]`

- Quest 1 shipped 2019-05-21 on Android 7.1.1.
- Final feature release: **v50**, February 2023. No new features from v50.
- Critical bugfix/security support ended **August 2024**.
- Quest 1 app updates stopped **2025-05-02**.
- **SDK v51 (April 2023) dropped Quest 1 support.** Apps built with v51+ are out of scope by
  definition; this is a hard filter in the compatibility matrix.

### 2.3 API surface relevant to this project `[DOC]`

Documented native surface observed in current and archived docs:

- Initialization: `ovr_PlatformInitializeAndroid()`, `ovr_PlatformInitializeAndroidAsynchronous()`,
  `ovr_PlatformInitializeWindows()`, `ovr_PlatformInitializeWindowsAsynchronous()`.
- Message pump: `ovr_PopMessage()`, `ovr_Message_GetType()`, `ovr_Message_IsError()`,
  `ovr_Message_GetRequestID()`, `ovr_FreeMessage()`, per-type `ovr_Message_Get*` accessors.
- Entitlement: `ovr_Entitlement_GetIsViewerEntitled()` →
  `ovrMessage_Entitlement_GetIsViewerEntitled`.
- Identity: `ovr_User_GetLoggedInUser()`, `ovr_User_Get(userId)`, `ovr_User_GetAccessToken()`,
  `ovr_GetLoggedInUserID()`.
- Server-to-server: `POST https://graph.oculus.com/$APP_ID/verify_entitlement` with
  `access_token` (`OC|$APP_ID|$APP_SECRET` or a user access token) and `user_id`;
  response `{"success": bool, "grant_time": unix_ts}`.
- Header files named in docs: `OVR_MessageType.h`, `OVR_Message.h` — these are the authoritative
  enums and accessor lists to preserve (by reference, not redistribution).

**Not yet verified:** the exact per-version deltas (which symbol landed in which 1.x release). The
archive gives release notes per version; extracting a symbol-level delta table is Phase 3 work and
must be done from archived notes plus legally obtained headers, not guessed.

---

## 3. Authentication architecture

Four layers. Keep them separate in code, docs, and test reports.

### 3.1 Layer 1 — device account session

- Owner: Quest OS (account service + companion provisioning surface).
- Artifacts: DeviceKey (32-byte BLE auth key), Meta/Oculus user ID, account tokens.
- Established at first-run (NUX) by the official companion app over BLE, or provisioned directly by
  a third-party companion client.
- PrivateQuest path `[OBS]`: tokens extracted from `com.oculus.twilight` `prefs_db`
  (`MetaProfileGenericAuthMap` → `userID`, `token`; `MetaUserID`), then written into the headset;
  NUX is skipped via the `first_time_nux_ota_state` setting observed in the guide's commented
  procedure (`oculussetting --set first_time_nux_ota_state COMPLETE`).
- **Key point:** the tokens are minted by Meta's official flow on a phone. PrivateQuest transports
  and installs them. It is a provisioning tool.

```
phone (official app / emulator)
  └─ Meta login ──────────────► Meta identity service
        └─ tokens (userID, token)
              └─ BLE (Companion GATT) ──► headset account store
                    └─ NUX skipped, OTA disabled
```

### 3.2 Layer 2 — platform SDK initialization (per app)

```
app process
  └─ ovr_PlatformInitializeAndroidAsynchronous(appID)
        └─ binds to on-device platform service
              └─ message: ovrMessage_PlatformInitializeAndroidAsynchronous
                    └─ subsequent requests queued until initialized
```
- Requests made during the initializing state are queued and run after init completes `[DOC]`.
- Initialization failure means the platform service is absent or the client library is invalid — the
  documented comment is explicit that this is the "service isn't on the machine" case.

### 3.3 Layer 3 — entitlement check (per app)

```
app ── ovr_Entitlement_GetIsViewerEntitled() ──► platform service (local)
     ◄── ovrMessage_Entitlement_GetIsViewerEntitled (error or payload)
```
- Documented: does not require internet; must be handled by the app; recommended within 10 s of
  launch; a failure produces no platform-side action on its own `[DOC]`.
- Optional stronger path: S2S `verify_entitlement` on the app's backend, which does require network
  and a Data Use Checkup grant for IAP/DLC `[DOC]`.
- User Verification (cryptographic nonce) is documented as **not** a replacement for the entitlement
  check `[DOC]`.

### 3.4 Layer 4 — game-specific backend auth

- Rec Room / Radium / RecVerse: account issued by the operator, session issued by the operator's
  backend. Independent of layers 1–3 except that the app may still call platform APIs for
  presence/avatars.
- Consequence: a private-server game can "work" while platform entitlement is broken, and vice
  versa. Reports must say which layer was exercised.

### 3.5 What the community claim actually decomposes to `[REP]` + `[HYP]`

| Claim | Most likely mechanism | Confidence |
|---|---|---|
| "Meta account auth works on old firmware via PrivateQuest" | Layer 1 provisioning of tokens minted by Meta | High (guide is explicit) |
| "Store entitlement checks keep working" | Layer 3 local check against provisioned account state; docs say no internet needed | Medium — plausible, untested here |
| "Radium works" | Layer 4 only; client repointed at community servers | Medium — needs APK evidence |

**Do not merge these.** The project's central deliverable is exactly this decomposition, per
firmware, per app build, per SDK version.

---

## 4. Entitlement research

### 4.1 Documented facts `[DOC]`

- Client check: `ovr_Entitlement_GetIsViewerEntitled()`, async, message-queue result, app decides
  what to do on failure.
- No internet required for the client check.
- Server check: `POST https://graph.oculus.com/$APP_ID/verify_entitlement`,
  params `access_token`, `user_id`, returns `success` + `grant_time`.
- `verify_entitlement` fails unless the app has the IAP/DLC feature granted in Data Use Checkup,
  except for test users.
- Failure causes documented by Meta: test user in a different org; new build affecting
  entitlements; package-name↔app-ID mapping created only when an APK is first pushed to a channel;
  app ID/package name mismatch; user not assigned to the right channel.
- Test procedure documented by Meta: replace the app ID with a random number, the check must fail.

### 4.2 What this implies for legacy firmware `[HYP]`

- The check is resolved by the on-device platform service, not by the app talking to Graph.
- Therefore an offline headset with a valid provisioned account session and a locally known
  package→app-ID mapping can still return "entitled".
- The mapping and entitlement state are the unknowns: where they live, how they are populated, and
  whether they survive a factory reset plus provisioning without a store sync.
- The "meta-less" mode's documented symptom — apps invisible until a third-party launcher is used —
  suggests the *library/launcher* layer depends on account state more than direct app launch does.
  That is a testable distinction and should be an explicit matrix axis.

### 4.3 Explicit non-goals

- No entitlement forgery, no fake grant responses, no patching of platform service, no interception
  of another user's tokens.
- The toolkit records what a headset reports. It does not make a headset report something else.

---

## 5. Firmware profile — v28 and the Quest 1 line

### 5.1 v28 `[OBS]` (third-party firmware mirror; verify against official CDN metadata when available)

| Field | Value |
|---|---|
| Codename | monterey (`vr_monterey`) |
| Version | 28.0.0.221.359.284529906 |
| Runtime version | 28.0.0.230.359.286257763 (second build: 28.0.0.221.359.284530010) |
| Build date | 2021-04-21 (second build 2021-04-16) |
| Android | 10 (`QQ3A.200805.001`) |
| Fingerprint | `oculus/vr_monterey/monterey:10/QQ3A.200805.001/15849800145900000:user/release-keys` |
| Predecessor sample | v25 on `monterey:7.1.1/NGI77B/...` |

**Finding:** v28 is the firmware where Quest 1 moved from Android 7.1.1 to Android 10. Treating it
as "just an old build" is wrong; it is the first Android 10 build on that device and the boundary
for runtime assumptions. Confidence: high on the build strings, medium on "first" until the full
v26/v27 record is checked.

### 5.2 Timeline `[DOC]`

| Date | Event |
|---|---|
| 2019-05-21 | Quest 1 launch, Android 7.1.1 |
| 2020-09 | Quest 1 discontinued |
| 2020-10 | Quest 2 launch |
| 2021-04 | v28, Android 10 on Quest 1 |
| 2023-02 | v50, final feature release for Quest 1 |
| 2023-03-05 | Quest 1 loses Home visits/invites and party creation |
| 2023-04 | SDK v51 drops Quest 1 support |
| 2024-08 | Quest 1 security/bugfix support ends |
| 2025-05-02 | Quest 1 app updates stop |

### 5.3 Component model to document per firmware

Android framework · Oculus Runtime · Platform Service · Store/launcher · Account/companion ·
Updater · System UI · Social/parties. For each: present/absent, version, and what depends on it.
The matrix must be able to say "unknown" without collapsing to "broken".

---

## 6. Finding register (Phase 0)

Every row is what the database will store. `Repro` = reproduction status.

| ID | Claim | Class | Source | Date | Firmware | App/SDK | Repro | Confidence |
|---|---|---|---|---|---|---|---|---|
| F-001 | PrivateQuest implements companion BLE control calls | OBS | FreeXR guide; XDA thread | 2026-12-18 access | any | PQ 1.3+ | doc only | high |
| F-002 | PrivateQuest does not perform Meta login; it installs tokens minted elsewhere | OBS+HYP | FreeXR guide steps 2–3 | 2026-12-18 | v28-era | PQ | doc only | high |
| F-003 | DeviceKey is a 32-byte BLE auth key, resettable by factory reset | OBS | XDA thread | 2026-12-18 | all | — | doc only | high |
| F-004 | Companion GATT service/char UUIDs | OBS | QUEST-3-ROOT | 2026-12-18 | Q3 documented | — | doc only | medium for Q1 |
| F-005 | Entitlement check needs no internet | DOC | Meta ps-entitlement-check | 2026-12-18 | — | — | doc only | high |
| F-006 | Entitlement check is a local platform-service call via message queue | DOC | Meta ps-entitlement-check; ps-requests-and-messages | 2026-12-18 | — | — | doc only | high |
| F-007 | S2S verify_entitlement shape | DOC | Meta ps-entitlement-check | 2026-12-18 | — | — | doc only | high |
| F-008 | v28 is Android 10 build QQ3A.200805.001 | OBS | firmware mirror | 2026-12-18 | v28 | — | not reproduced | medium-high |
| F-009 | Quest 1 final feature release v50, security to Aug 2024 | DOC | Meta v50 notes; Meta help page | 2026-12-18 | v50 | — | doc only | high |
| F-010 | SDK v51+ drops Quest 1 | DOC+REP | UploadVR citing Meta guidance | 2026-12-18 | — | v51 | doc only | high |
| F-011 | Radium runs on Quest standalone with its own account | REP | community videos/guides | 2026-12 | unknown | unknown build | unverified | low-medium |
| F-012 | Radium on Q1 v28 specifically | REP | implied, not stated | — | — | — | unverified | low |
| F-013 | Meta-less provisioning hides apps until third-party launcher installed | OBS | FreeXR guide §4 | 2026-12-18 | v28-era | PQ | doc only | medium |
| F-014 | `oc_www_at` → GraphQL doc_id 7400628006644133 returns device key | OBS | FreeXR guide §2 | 2026-12-18 | — | — | doc only | medium |

---

## 7. Proposed architecture

### 7.1 Principles

1. **Evidence before analysis.** Every stored fact carries source, access date, and confidence.
   The DB rejects a `confirmed_working` row without a test date and reproduction note.
2. **Layers never merge.** Auth, entitlement, and game-backend results are separate observation
   rows even for the same app/firmware pair.
3. **Static only by default.** No network calls at analysis time, no device required, no APK writes.
4. **Redaction is a parser, not a promise.** Any string matching a credential pattern is dropped at
   ingest, before it reaches a report or the DB.
5. **Unknown is a first-class value.** Every enum includes `unknown` and `not_tested`.

### 7.2 Module map (adjustments to the brief in **bold**)

```
QuestLegacy/
  src/questlegacy/
    apk/            parser, manifest, native_libraries, sdk_detector,
                    endpoint_detector, report
    sdk/            versions, comparison, api_registry, dependency_map
    research/       sources, observations, confidence, changelog
    protocols/      schemas, message_types, request_models, response_models
                    **redaction.py**        credential scrubbing at ingest
    compatibility/  profiles, firmware_matrix, application_matrix, diagnostics
    testing/        fixtures, mock_responses, test_profiles, validation
    database/       models, migrations, repository
    cli/            main, commands
```

Additions justified by the research:

- `protocols/redaction.py` — the guide itself demonstrates token extraction; the toolkit must be
  incapable of storing those values.
- `apk/evidence.py` (or a field on every finding) — each detector returns
  `(value, method, confidence)`, so "string appears in DEX" and "native library present" are
  distinguishable, which the brief explicitly requires.
- `compatibility/layers.py` — enum for `device_session | platform_init | entitlement |
  app_backend | store_ui`, so observations cannot be silently merged.

### 7.3 Data model (SQLite)

```
sources(id, url, title, publisher, accessed_at, archived_url, sha256, notes)
sdk_versions(id, component, release_train, internal_version, release_date, source_id, confidence)
api_entries(id, namespace, symbol, signature, introduced_in, documented_in,
            deprecated_in, removed_in, auth_requirement, source_id, confidence)
firmware(id, codename, version, runtime_version, android_version, build_fingerprint,
         build_date, source_id, confidence)
applications(id, package, name, version_name, version_code, engine, engine_version,
             sdk_family, sdk_version, min_sdk, target_sdk, source_id)
services(id, category, api_version, availability_window, behavior, verification_status)
observations(id, app_id, firmware_id, layer, feature, result, source_id, test_date,
             environment, repro_status, confidence, notes)
```

Constraints to encode:

- `result ∈ {confirmed_working, community_reported, partially_working, broken, unknown, not_tested}`
- `confidence ∈ {documented, observed, reported, hypothesis, unverified}`
- CHECK: `result = 'confirmed_working'` requires `test_date IS NOT NULL AND repro_status != 'none'`
- CHECK: `confidence = 'hypothesis'` cannot coexist with `result = 'confirmed_working'`

### 7.4 APK analyzer

Pipeline, all in-memory from the zip:

1. **Container** — zip open, entry count ceiling, reject path traversal, size caps per entry.
2. **Manifest** — binary AXML parse: package, versionName, versionCode, minSdk, targetSdk,
   permissions, activities, services, receivers, intent filters, `<meta-data>` pairs,
   `<uses-feature>`, `<uses-native-library>`.
3. **DEX** — string table scan + type/method reference scan for known platform symbols
   (`ovr_PlatformInitialize*`, `ovr_Entitlement_GetIsViewerEntitled`, `ovr_User_Get*`,
   `com.oculus.*`, `com.meta.*`). Report both string presence and reference presence separately.
4. **Native libs** — enumerate `lib/<abi>/*.so`; parse ELF header, `SONAME`, `DT_NEEDED`, exported
   symbols; look for `libovrplatform`, `libovrplatformloader`, `libOVRPlugin`, Unity/Unreal runtime
   markers.
5. **Engine** — Unity: `assets/bin/Data/`, `libunity.so`, `globalgamemanagers`, IL2CPP
   `libil2cpp.so` + `global-metadata.dat`; Unreal: `libUE4.so`, `assets/*.pak`, `UE4CommandLine.txt`.
6. **Endpoints** — extract candidate hostnames/URLs from DEX strings, assets, and native strings;
   classify by domain family (`oculus.com`, `graph.oculus.com`, `meta.com`, third-party); mark
   confidence by container (DEX literal vs compressed asset vs native rodata).
7. **Report** — JSON (machine) + Markdown (human); includes every finding with method + confidence
   and a `limitations` block.

Library choice to validate in Phase 2, in order of preference:

- Manifest: `pyaxmlparser` (pure Python, small) with an internal AXML fallback parser if the
  dependency is unmaintained; `androguard` as an optional extra for DEX.
- ELF: `lief` (maintained, parses ELF/DEX/APK).
- No JADX/apktool at runtime — they are manual inspection tools, not library dependencies.

Every one of those needs a Python 3.12 compatibility check before it enters `pyproject.toml`. That
check is the first Phase 2 task, not an assumption.

### 7.5 Testing without hardware

- Synthetic APK builder: construct a minimal valid zip with a hand-assembled AXML and a stub DEX,
  plus ELF fixtures for arm64/armv7. No real app binaries in the repo.
- Malformed corpus: truncated zip, bad AXML chunk header, oversized string pool, zip bomb ratio,
  duplicate entries, entry with `../` path.
- Protocol fixtures: synthetic request/response JSON for entitlement, user, and error categories;
  a redaction test asserting a token-shaped string never survives.
- Matrix tests: property tests over firmware × app × layer combinations asserting unknown
  propagation rather than false positives.

### 7.6 CLI (first cut)

```
questlegacy analyze game.apk            # JSON + markdown report
questlegacy inspect-sdk                # registry dump
questlegacy compare-sdk 28 39          # API delta between release trains
questlegacy firmware v28               # profile + component table
questlegacy database list-apps
questlegacy database list-observations --layer entitlement
questlegacy report game.apk --format md
questlegacy validate-fixtures
```

`--format json` everywhere; exit codes: 0 ok, 1 findings, 2 malformed input, 3 unsupported.

---

## 8. Legal and technical limitations

### 8.1 Legal / licensing

- **SDK binaries are proprietary.** Do not redistribute headers, `.so`, `.aar`, or Unity packages.
  Preserve URLs, version strings, file hashes, and symbol names observed in user-supplied files.
- **Documentation is copyrighted.** Cite and link; do not mirror wholesale. Prefer archive.org
  snapshots for link rot, with the original URL recorded.
- **APKs are third-party works.** The analyzer reads user-supplied files locally; the project ships
  no APKs, no decrypted assets, no extracted proprietary resources.
- **Anti-circumvention risk.** Firmware modification, bootloader work, and entitlement bypass sit in
  legally hostile territory in several jurisdictions. Out of scope by design.
- **Private servers** (Radium et al.) are operated by third parties under their own risk. The
  project documents them; it does not bundle clients or host infringing content.
- **Credential handling.** The toolkit must never accept, log, or store `oc_www_at`, access tokens,
  `MetaProfileGenericAuthMap`, DeviceKeys, or passwords. Redaction is enforced at ingest with tests.
- **Trademarks.** "Meta", "Oculus", "Quest" used descriptively; no affiliation claim.

### 8.2 Technical

- **No hardware in Phase 1–2.** All results are static or synthetic; hardware-dependent claims stay
  `not_tested`.
- **Firmware artifacts are third-party mirrors.** Build strings must be cross-checked against
  official CDN metadata before being treated as canonical.
- **APK obfuscation** (R8/ProGuard, IL2CPP) degrades symbol detection. Confidence must reflect it.
- **SDK detection is inferential.** A string in DEX is not a dependency; a `.so` name is not a
  version. Report both and never collapse.
- **Version scheme ambiguity** (1.x vs v-number vs Mobile SDK number) will produce bad comparisons
  if the schema is naive. Hence the three-column version model.
- **Emulators cannot reproduce Quest platform services.** Any emulator result is labeled
  `simulated`, never `confirmed`.
- **Token lifetime/refresh is undocumented** in the public material reviewed. An offline headset's
  session may expire; that is an open question, not an assumption.

---

## 9. Revised roadmap with gates

**Phase 0 (this document)** — research, source register, architecture, limits. Gate: review.

**Phase 1 — evidence foundation**
Schema + migrations + repository + source registry + confidence enums + CLI `database` commands.
Seed from §6. Gate: constraint tests prove a confirmed result cannot be stored without evidence.

**Phase 2 — APK analyzer**
Container → manifest → DEX → ELF → engine → endpoints → report. Synthetic fixtures first.
Gate: malformed corpus passes without crash; report reproduces on a fixture byte-for-byte.

**Phase 3 — SDK registry and comparison**
Ingest archived release notes into `sdk_versions` + `api_entries`; build `compare-sdk`.
Gate: every API row has a source and a confidence; no row invented.

**Phase 4 — protocol schemas**
Typed request/response models from documented shapes + sanitized traces; redaction tests.
Gate: no credential-shaped value can reach a report.

**Phase 5 — compatibility matrices**
Firmware × app × layer, with unknown propagation and diagnostics explaining missing evidence.

**Phase 6 — future adapters**
Interfaces + mock adapters only. Document the requirements for authorized integration testing with
operators who permit preservation.

---

## 10. Open questions that block confident answers

1. Where does v28 store the package→app-ID entitlement mapping, and is it populated without a store
   sync?
2. Does a provisioned token set survive a reboot, and does it refresh? What is the failure mode when
   it does not?
3. Does the v28 launcher require account state to enumerate installed apps, or only to render the
   store tab? (The meta-less symptom suggests the former.)
4. Which platform SDK symbol set does a given Quest 1-era app actually link, and can that be proven
   from the APK without symbols?
5. Does Radium's Quest build call platform APIs at all, or is it fully repointed?
6. Are the companion GATT UUIDs identical on Quest 1 v28? (Documented for Quest 3 only.)
7. Which Quest 1 firmware was the last to accept the companion provisioning path without an
   update prompt?

Each maps to a concrete Phase 2–5 artifact, not to speculation.

---

## Appendix A — Source register (accessed 2026-12-18)

| ID | Source | Type | Reliability |
|---|---|---|---|
| S-01 | https://raw.githubusercontent.com/FreeXR/freexr-guides/main/privatequest-setup.md | primary community doc | high for procedure, medium for internals |
| S-02 | https://xdaforums.com/t/app-5-0-private-quest-vr-headset-management-tool.4695491 | app author thread | high for app features |
| S-03 | https://github.com/veygax/eventhorizon | repo | high |
| S-04 | https://github.com/FreeXR/eureka_panther-adreno-gpu-exploit-1 | repo | high |
| S-05 | https://github.com/ptrpaws/Oculess | repo | high (self-declared obsolete parts) |
| S-06 | https://github.com/Soliver84/QUEST-3-ROOT | research write-up | medium-high |
| S-07 | https://developers.meta.com/horizon/documentation/native/ps-platform-release-archive | official archive | high |
| S-08 | https://developer.oculus.com/blog/oculus-developer-release-notes-v12 | official | high |
| S-09 | https://developer.oculus.com/blog/oculus-developer-release-notes-v28 | official | high |
| S-10 | https://developer.oculus.com/blog/oculus-developer-release-notes-v29 | official | high |
| S-11 | https://developer.oculus.com/blog/oculus-developer-release-notes-v31 | official | high |
| S-12 | https://developers.meta.com/horizon/documentation/native/ps-entitlement-check | official | high |
| S-13 | https://developers.meta.com/horizon/documentation/native/ps-requests-and-messages | official | high |
| S-14 | https://www.meta.com/help/quest/508248785631415 | official | high |
| S-15 | https://communityforums.atmeta.com/announcements-11/meta-quest-build-v50-release-notes-122477 | official | high |
| S-16 | https://uploadvr.com/quest-1-can-no-longer-get-new-app-updates | press citing Meta | medium-high |
| S-17 | https://cocaine.trade/Quest_firmware | firmware mirror | medium (secondary) |
| S-18 | https://zenn.dev/shiena/articles/oculus-sdk-version | community mapping | medium |
| S-19 | https://recverse.vercel.app | revival project | medium for its own claims |
| S-20 | Radium community videos/guides (YouTube) | community | low-medium |

## Appendix B — Local artifacts available for Phase 2 (not yet analyzed)

The workspace contains `oculus_2019.apk`, `oculus_2019_patched.apk`, and an apktool decode at
`decoded_apk/` whose manifest declares `package="com.oculus.twilight"` — the Oculus/Meta companion
app. This is a directly relevant artifact for companion-protocol research (BLE service usage, account
prefs schema, GraphQL endpoints). It has not been fingerprinted for version, signature, or integrity.
Phase 2 will analyze it read-only and record a hash; it will not be redistributed.

---

*End of Phase 0 report. No implementation beyond this document has been started.*
