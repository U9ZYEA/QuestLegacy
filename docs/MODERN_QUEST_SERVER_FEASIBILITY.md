# Modern Quest Social Titles — APK Inventory and Server Architecture Report

**Status:** evidence gathering complete for all seven APKs (static, read-only)
**Compiled:** 2026-12-20 (started 2026-12-19)
**Scope:** latest LIVE Meta Horizon builds of GILLA, GRAB, Yeeps, UG, Animal Company, Big Scary, plus Gorilla Tag as reference.
**Method:** read-only static inspection of the APKs (zip entries, DEX string tables, ELF exports, Unity asset
files) using the QuestLegacy analyzer plus a separate read-only string/URL scanner. No APK was modified, no
network endpoint was contacted, no authentication was attempted, no headset was used.

## Evidence tags

| Tag | Meaning |
|---|---|
| `[OBS-APK]` | directly observed in the downloaded APK bytes |
| `[OBS-WEB]` | observed on a public web page / repository README, quoted |
| `[REP]` | community report, blog, mod post — not independently verified |
| `[INF]` | inference from observed evidence; explicitly not a runtime result |
| `[PEND]` | not yet established; requires hardware or a cooperating operator |

Nothing here is a compatibility claim. A symbol in an APK is not a call; a URL in an APK is not a live
service; a manifest `minSdk` is not a runtime result.

---

## 1. Acquisition record

All builds were resolved from the **LIVE release channel** (not highest `versionCode`) and downloaded
from the Meta CDN binary endpoint with resumable range requests. Files live outside the repository at
`C:\Users\keith\Downloads\gtag_apks` and are not redistributed.

| Title | Package | Version (code) | Bytes | sha256 (first 16) | minSdk / target | APK state |
|---|---|---|---|---|---|---|
| Gorilla Tag | `com.AnotherAxiom.GorillaTag` | 1.1.154 (32000) | 416,292,565 | `cf9444162e908af6` | 32 / 32 | verified |
| Gorilla Tag OBB | — | 32000 | 729,753,377 | `4480922fd7af4713` | — | verified |
| GRAB | `com.slindev.grab_demo` | 0.84.0 (3868) | 204,055,821 | `794f0bc0f198889b` | 29 / 32 | verified |
| GILLA | `com.playgilla.gilla` | 0.1.0 (507154) | 928,235,667 | `f9cd1a80b7bdd10f` | 29 / 34 | verified |
| Yeeps | `com.TrassGames.Yeeps` | 2.35.7 (1031) | 732,846,780 | `3b291e134ea79057` | 32 / 34 | verified |
| UG | `com.ContinuumXR.UG` | 0.1.924 (924) | 755,483,642 | `1bdc7ce94d34864f` | 32 / 34 | verified |
| Animal Company | `woosterGames.animalCompany` | 1.104.5.4377 (4377) | 953,060,102 | `07d509841ed4a483` | 30 / 32 | verified |
| Big Scary | `com.Axelmatic.Bigscary` | 144.0 (1440) | 1,061,033,725 | `ea54391d407e0764` | 32 / 34 | verified |

Manifest `minSdk` / `targetSdk` values were cross-checked against each APK manifest after download;
all match the LIVE binary metadata.

Full SHA-256 of each downloaded file:

- `GRAB-0.84.0-3868.apk` — `794f0bc0f198889bb080a977cba518c6e62f27e44c4db179fe849d11cd49919f`
- `GorillaTag-1.1.154-32000.apk` — `cf9444162e908af6cc87716179c981ac76b2485e336eab8c0c4e9a2a764e274f`
- `main.32000.com.AnotherAxiom.GorillaTag.obb` — `4480922fd7af47132fd452e37b847d826084505ed28cda08d82a882c2e253a56`
- `GILLA-0.1.0-507154.apk` — `f9cd1a80b7bdd10fbdc2d40d9637969b49978f6cc8dab9be28e14848a00cc511`
- `Yeeps-2.35.7-1031.apk` — `3b291e134ea79057644228ed77cea897dfb22643d489c19e468ffb0088f0b2b2`
- `UG-0.1.924-924.apk` — `1bdc7ce94d34864f9ffbf46283cdad8879047c85d7e33acf36db2bde3d9177e9`
- `AnimalCompany-1.104.5.4377-4377.apk` — `07d509841ed4a483cb68b4fd4e9f5165894b084a28d80903220e899ff339b6d3`
- `BigScary-144.0-1440.apk` — `ea54391d407e0764fbb3d0f6135b96b3ce655932d5c227fb74405bfb1f8a9d3b`

---

## 2. Quest 1 (firmware v28, API 29) static install gate

The only firmware profile seeded in QuestLegacy is v28 / Android 10 / API 29. API 29 is the relevant
static install gate for Quest 1.

| Title | minSdk vs API 29 | ARM ABI present | `quest1-fit` overall |
|---|---|---|---|
| GRAB | 29 ≤ 29 pass | `arm64-v8a`, `armeabi-v7a` | `no_static_blocker` |
| Gorilla Tag | 32 > 29 **fail** | `arm64-v8a` | `blocked` |
| GILLA | 29 ≤ 29 pass | `arm64-v8a` pass | `no_static_blocker` by manifest (CLI refused on entry-size cap) |
| Yeeps | 32 > 29 **fail** | `arm64-v8a` pass | `blocked` (minSdk 32) |
| UG | 32 > 29 **fail** | `arm64-v8a` pass | `blocked` (minSdk 32) |
| Animal Company | 30 > 29 **fail** | `arm64-v8a` pass | `blocked` (minSdk 30) |
| Big Scary | 32 > 29 **fail** | `arm64-v8a` pass | `blocked` (minSdk 32) |

`blocked` here means one static gate failed. It is not a statement that the app cannot run on Quest 1 by
other means, and `no_static_blocker` is not a statement that the app runs.

Meta platform rules relevant to this gate, all `[OBS-WEB]` from Meta developer documentation and
store notices:

- Quest 1 app updates ended 2 May 2025; new Quest 1 app submissions closed 31 January 2024.
- Builds compiled against platform SDK v51 or later cannot launch on Quest 1.
- Multiplayer requires identical SDK versions across participants.
- Meta committed to 180 days notice before shutting down Quest 1 platform services.

---

## 3. Observed backend architecture per title

### 3.1 Gorilla Tag 1.1.154 `[OBS-APK]`

- **Engine:** Unity IL2CPP (`libil2cpp.so`, `globalgamemanagers`), 29 native libraries.
- **Multiplayer:** Photon. `PhotonServerSettings` asset present in
  `assets/bin/Data/sharedassets0.assets.split370` with Realtime AppId candidate
  `75dc33b5-d5fc-4b4c-bf88-eb70baabe183` and Voice AppId candidate
  `c5fddf06-024c-41f9-81ec-9411dc9c1b27`.
- **Account / economy:** PlayFab. `PlayFabSharedSettings` present with TitleId `63FDD`.
- **First-party backend:** `gtag-cf.com` microservice fleet observed —
  `auth-prod`, `hppromo-prod`, `iap`, `kid-prod`, `mmr-prod`, `moderation-prod`, `prog-prod`,
  `shared-prod`, `temp-prod`, `voting-prod`.
- **Other observed hosts:** `static.aa-mothership.com`, Backtrace crash reporting, `mod.io`,
  `whyagegate.com`, `gorillatagvr.com`.
- **SDK symbol evidence:** `ovr_FreeMessage`, `ovr_Message_GetRequestID`, `ovr_User_GetLoggedInUser`
  matched in the documented registry; 97 further SDK-shaped symbols are not in the registry and are
  reported as unregistered, which is a registry gap, not evidence of absence.

### 3.2 GRAB 0.84.0 `[OBS-APK]`

- **Engine:** custom Rayne engine (`libRayne*.so`, `libGRAB.so`); the analyzer reports engine `unknown`.
  59 endpoints across 33 hosts, 13,507 zip entries.
- **Multiplayer:** Epic Online Services — `libEOSSDK.so`, `RN::EOSP2PClient`, `EOSConnectedLobbyInfo`.
  Host-run peer sessions, lobby list, host migration. No dedicated server binary in the APK.
- **Backend:** SlinDev REST at `https://api.slin.dev/grab/v1` with sibling services
  `grab-logging`, `grab-status`, `grab-discord-utilities`, `grab-data.slin.dev`, `grab-images.slin.dev`,
  `grabby.slin.dev`.
- **Auth:** Meta Quest attestation. `GetAttestationChallengeRequest`, `ovr_UserProof_GetNonce`, headers
  `X-Quest-Attestation-Token`, `X-Quest-Attestation-Grant`, `X-Quest-Challenge-Id`, plus a fallback
  access-token path.
- **Observed REST paths:** `/get_access_token`, `/get_attestation_challenge`, `/get_user_info`,
  `/get_shop_catalog`, `/get_shop_items`, `/get_shop_products`, `/get_user_currency_info`,
  `/get_user_stats`, `/get_top_users`, `/publish/__USER_ID__/`, `/levels`, `/levels/user`,
  `/levels/images`, `/prefab_upload`, `/prefab_list`, `/prefab_delete`, `/prefabs`, `/upload`,
  `/download/`, `/report/`, `/report_list`, `/moderation_action/`, `/tip_currency/`, `/claim_currency`,
  `/claim_referral_code`, `/get_referral_code`, `/get_claim_code`, `/link_service_account`,
  `/track_game_event`, `/toxmod`, `/send_image/`, `/set_level_image/`.
- **Changelog evidence of auth gating:** `0.83.1` "Prevent unauthenticated players from joining a lobby";
  `0.83.0` "Prevent showing lobbies created by unauthenticated players".
- **Other integrations:** VoicePatrol (`api.voicepatrol.dev`), bHaptics, SideQuest API, Twitch and
  YouTube OAuth.

### 3.3 GILLA 0.1.0 `[OBS-APK]`

- **Analyzer result:** `questlegacy analyze`, `sdk-usage`, and `quest1-fit` all **fail closed** with
  `entry 'assets/gilla/main.bundle' declares 638998462 bytes, limit is 268435456`. The 256 MB
  per-entry cap is a deliberate analyzer limit; GILLA exceeds it, so the CLI emits no report for this
  APK. Manifest values below were read directly with the toolkit's AXML parser.
- **Manifest:** `com.playgilla.gilla`, 0.1.0 (507154), minSdk 29, targetSdk 34, compileSdk 34,
  ABI `arm64-v8a` only (19 libraries). `com.oculus.supportedDevices` = `quest2|questpro|quest3|quest3s`.
  Launcher `com.gilla.guard.GillaGameActivity`; providers `com.gilla.guard.GillaObbGuard`,
  `androidx.startup.InitializationProvider`. Permissions include INTERNET,
  ACCESS_NETWORK_STATE, RECORD_AUDIO, MODIFY_AUDIO_SETTINGS, OpenXR, and a `DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`.
  A DEX string states "Gilla ships no OBB, and Unity would load the game's data from it."
- **Engine:** Unity IL2CPP. `libil2cpp.so` (119 MB) contains the DLL names `PhotonClient.dll`,
  `Photon.Realtime.dll`, `PhotonVoice.dll`, `PhotonVoice.API.dll`, `PhotonVoice.Fusion.dll`,
  `PlayFab.dll`. DEX contains `com.exitgames.photon.audioinaec` classes and Firebase Analytics
  (`FirebaseIdentifiersHelper`).
- **Protection:** the metadata file starts with magic `GMW1` and is not standard IL2CPP metadata; both
  `assets/gilla/*.bundle` files are encrypted/obfuscated blobs, not `UnityFS`. `libgmw.so` contains
  `GillaMetaWrap v1`, `GillaMeta`, `GillaMetaWrap cert-bind v1`. `liblck_*.so` files are the LIV
  LCK capture/streaming SDK (LIV, Twitch ingest, `hending.liv.tv`), not a game backend.
- **SDK surface:** `libovrplatformloader.so` (plain SDK loader) exports 1,039 symbols including
  `ovr_PlatformInitializeAndroidWithOptions` and `ovr_Entitlement_GetIsViewerEntitled`.
- **Backend identifiers:** none recoverable statically. No hostnames, App IDs, Title IDs, or URLs appear
  in plaintext in DEX, metadata, or native libraries. The GillaMeta metadata wrapper and encrypted
  bundles hide them.
- **Web evidence `[OBS-WEB]`:** Unity with Photon Fusion, Photon Voice, PlayFab; privacy policy states
  the studio runs no game servers and relies on a custom Azure/Cloudflare security service validating app
  build and headset identity.
- **Web evidence `[OBS-WEB]`:** GitHub DMCA notice dated 2026-12-08 from the GILLA rights holder against
  `stripesvr/Gilla-Open-Source` states the project files were never published and the terms of service
  forbid modding, repackaging, and redistribution. That project was a Unity recreation needing your own
  Photon Fusion/Voice App IDs and PlayFab Title ID, not a backend.

### 3.4 Yeeps 2.35.7 `[OBS-APK]`

- **Analyzer result:** the CLI fails closed on `assets/bin/Data/data.unity3d` (386,073,209 bytes >
  256 MB cap). With the container limit raised only in a temporary driver, `analyze_apk` ran and
  reported one issue: `lib/arm64-v8a/libil2cpp.so` (231 MB) exceeds the 128 MB native-library read cap
  and was skipped for symbol extraction. The numbers below are from that raised-limit run.
- **Manifest:** `com.TrassGames.Yeeps`, 2.35.7 (1031), minSdk 32, targetSdk 34, compileSdk 34,
  `arm64-v8a` only. Devices `quest2|questpro|quest3|quest3s`. One DEX (version 039, 62,220 strings).
- **Engine:** Unity IL2CPP (`libil2cpp.so`, `data.unity3d`, `libunity.so`). 29 native libraries including
  `libOVRPlugin.so`, `libovrplatformloader.so`, `libovr_custom.so`, `libInteractionSdk.so`,
  `libISDKEngineTelemetry.so`, `libVoicePatrol_SDK.so`, `libTomahawkCore.so`, `LibRuntimeOptimizer.so`,
  `libsecurity.so`, `libpolarssl.so`, `libpbkdf2_native.so`, `libUnityOpenXRHands.so`, `libhaptics_sdk.so`.
- **SDK evidence (raised-limit run):** 32 endpoints across 11 hosts; 3 matched registry symbols
  (`ovr_Entitlement_GetIsViewerEntitled`, `ovr_FreeMessage`, `ovr_Message_GetRequestID`), 186 unregistered
  SDK-shaped symbols, 260 evidence rows. `quest1-fit` = `blocked` on `min_sdk 32`; ABI passes; SDK major
  and declared devices unknown.
- **Multiplayer:** Photon PUN v2 + Photon Voice (`PhotonServerSettings` MonoBehaviour in
  `resources.assets` inside `data.unity3d`). Two App ID fields observed:
  `cfbcd442-8044-418b-818e-3d2a31898b8c` and `dab7ac34-cad8-4fff-bfbf-a137e5e29acf`.
  Photon docs URLs, `www.exitgames.com` seen in strings. RPC names in the settings object include party,
  map sync, custom item and map object messaging, private room permissions, vote, ban, warning.
- **PlayFab not observed:** the strings `playfab` and `titleid` occur zero times in DEX, metadata,
  native libraries, `data.unity3d`, or the shared resource files. The community claim that current Yeeps
  uses PlayFab is not supported by this build.
- **Other observed hosts/services:** `api.voicepatrol.dev` (player reports, usage, SDK logs),
  `dashboard.voicepatrol.dev`, `codestage.net` (Anti-Cheat Toolkit / ACTk), `yeeps.com`,
  `yeeps.junipercreates.com`, `discord.gg/yeeps`, one `*.x.pipedream.net` test URL, Unity and Meta docs.
  No Trass Games API hostname appears in plaintext; the backend base URL is not a literal string in the
  scanned regions.
- **Web evidence `[OBS-WEB]`:** two 2026 community self-host kits (see section 4.4), both built around
  game version 2.32.0 and redirecting the client's original Trass/AWS API calls.

### 3.5 UG 0.1.924 `[OBS-APK]`

- **Analyzer result:** the CLI fails closed on
  `assets/aa/Android/duplicateassetisolation_assets_all_3bc07a0a580ae4e375109411ad7644f6.bundle`
  (346,933,651 bytes > 256 MB cap). With the container limit raised in the temporary driver,
  `analyze_apk` ran with one issue: `libil2cpp.so` (157 MB) exceeds the 128 MB native-library read cap
  and was skipped for symbol extraction.
- **Manifest:** `com.ContinuumXR.UG`, 0.1.924 (924), minSdk 32, targetSdk 34, compileSdk 34,
  `arm64-v8a` only, 1,356 zip entries. Devices `quest2|questpro|quest3|quest3s`. One DEX (039).
- **Engine:** Unity IL2CPP with Addressables (`assets/aa/Android/*.bundle`, scene bundles for
  `dinotopia`, `hunt`, `amberraid`, networked prefab bundles). 25 native libraries including
  `libOVRPlugin.so`, `libovrplatformloader.so`, `libVoicePatrol_SDK.so`, `libMetaXRAudioUnity.so`,
  `liblck_core.so` / `libqck.so` / `libqck_streaming.so` (LIV capture), `libhaptics_sdk.so`.
- **SDK evidence (raised-limit run):** 15 endpoints across 9 hosts; 2 matched registry symbols
  (`ovr_Entitlement_GetIsViewerEntitled`, `ovr_Message_GetRequestID`), 98 unregistered SDK-shaped
  symbols, 112 evidence rows. `quest1-fit` = `blocked` on `min_sdk 32`; ABI passes; SDK major and
  declared devices unknown.
- **Multiplayer:** Photon Fusion 2 (`Fusion.Runtime, Version=2.0.7.0`), Photon Voice Fusion,
  Meta XR Multiplayer Blocks Fusion add-on. `PhotonAppSettings` MonoBehaviour in `resources.assets`
  carries two App IDs: `e3e2db8a-c07e-4614-9dbf-6bbbd9e06e73` and
  `49124b50-aa58-4820-a3b1-b1721a0febd2`. `PhotonAuthMode`, `PhotonUseOculusAuth`.
- **Account/economy backend:** PlayFab. `PlayFabSharedSettings` in `resources.assets` with TitleId
  `34DC6`. Script names show PlayFab challenges, daily boards, mining, passive nests, rewards,
  training, `PlayFabGatekeeper`, `ServerTime`.
- **Additional services observed:** Supabase client (`SupabaseClient`, `SupabaseEnvLoader` reading
  `Assets/Supabase/supabase.env`, `SupabasePlayerDinoSync`, RPC names `redeem_merch_code`,
  `sync_player_dinos`, `sync_player_dinobones`, `find_or_create_match`), Mixpanel analytics
  (`api.mixpanel.com`), VoicePatrol (`api.voicepatrol.dev`, `dashboard.voicepatrol.dev`), and an
  order-sync endpoint `https://playfab-ug.vercel.app/api/ordersync`. `ug-vr.com` terms URL in strings.
  No Supabase project hostname appears in plaintext in the scanned files.
- **Web evidence `[OBS-WEB]`:** `ug-vr.com` FAQ describes private lobbies as 5-digit PIN code matches
  against the official matchmaker. No private-server project found.

### 3.6 Animal Company 1.104.5.4377 `[OBS-APK]`

- **Analyzer result:** the CLI fails closed with `total uncompressed size exceeds limit 1073741824`
  (17,167 entries, total uncompressed over 1 GB). With both container limits raised in the temporary
  driver, `analyze_apk` ran with one issue: `libil2cpp.so` (162 MB) exceeds the 128 MB native-library
  read cap and was skipped for symbol extraction.
- **Manifest:** `woosterGames.animalCompany`, 1.104.5.4377 (4377), minSdk 30, targetSdk 32,
  compileSdk 32, `arm64-v8a` only. Devices `quest2|cambria|eureka|quest3s`. Permissions include
  INTERNET, ACCESS_NETWORK_STATE, RECORD_AUDIO, BLUETOOTH, OpenXR, EYE_TRACKING, CREATE_VIRTUAL_CAMERA.
- **Engine:** Unity 6000.3.28f1 IL2CPP (version string inside serialized assets). 15 native libraries
  including `libjingle_peerconnection_so.so`, `libwebrtc.so`, `libTomahawkCore.so`, `libVirtualCameraSystem.so`,
  `libAudioPluginOculusSpatializer.so`, `libovr_custom.so`, `libovrplatformloader.so`. 1,122 Addressables
  bundles and split Unity data files (`assets/bin/Data` holds 16,006 entries of the 17,167 total).
- **SDK evidence (raised-limit run):** 26 endpoints across 11 hosts; 3 matched registry symbols
  (`ovr_FreeMessage`, `ovr_Message_GetRequestID`, `ovr_User_GetLoggedInUser`), 183 unregistered
  SDK-shaped symbols, 202 evidence rows. `quest1-fit` = `blocked` on `min_sdk 30`; ABI passes; SDK
  major and declared devices unknown.
- **Multiplayer:** Photon Fusion 2 and Photon Voice (`Photon.Fusion` / `Photon.Realtime.dll` /
  `PhotonVoice` in `ScriptingAssemblies.json`; Fusion v2 docs URLs; `PhotonAppSettings.asset` in
  `assets/bin/Data/a638e58ce3f194aa082fdc02c611d67f`). Metadata contains a Voice app ID slot
  `VoiceAppSettings@d3a9df3027b4a45679a2a3e978dde78e` (32-hex ID, no dashes). No dashed Fusion App ID
  was recovered in plaintext.
- **Backend:** Heroic Labs Nakama. `assets/bin/Data/84ed4c5cf729c4b48880f9fdc0cbd072` contains the
  server URL `https://animalcompany.us-east1.nakamacloud.io:443`, a 16-character server key field, a
  base64 value, and RPC names `mod.reportUser` and `room.banUser`. The values are not reproduced here.
  Metadata references `nakama-dotnet` and includes the Nakama client library strings. No PlayFab,
  Supabase, EOS, or Nakama hostname override appeared in plaintext.
- **Other hosts:** `ac-main.b-cdn.net/steam/items/` (content CDN), `photonengine.com`, Unity docs.
- **Terms asset:** `a317626b8fe0c854e90963bd4a5100a9` carries a Terms of Service dated 2026-04-24.
- **Web evidence `[OBS-WEB]`:** the only public backend revival found is
  `Xera-Games-LLC/Xera-Company-Backend`, supporting app versions 1.60–1.75, not 1.104.5.

### 3.7 Big Scary 144.0 `[OBS-APK]`

- **Analyzer result:** the CLI fails closed on `lib/arm64-v8a/libil2cpp.so` (306,645,388 bytes >
  256 MB per-entry cap), so `analyze`, `sdk-usage`, and `quest1-fit` emit no report for this APK.
  With container limits raised in the temporary driver, `analyze_apk` ran with two issues:
  `libil2cpp.so` (306 MB) exceeds the 128 MB native-library read cap and was skipped for symbol
  extraction, and `libunity.so` has no dynamic symbol table.
- **Manifest:** `com.Axelmatic.Bigscary`, 144.0 (1440), minSdk 32, targetSdk 34, compileSdk 34,
  211 zip entries. `lib/` contains 17 libraries, all `arm64-v8a` only. Devices
  `quest2|questpro` (no `quest3`/`quest3s` token). Permissions: INTERNET, ACCESS_NETWORK_STATE,
  RECORD_AUDIO, MODIFY_AUDIO_SETTINGS. One DEX (version 039, 18,579 strings).
- **Engine:** Unity 2021.3.45f2 IL2CPP (`UnityFS` header in `data.unity3d`; `libil2cpp.so`,
  `libunity.so`). 17 native libraries including `libil2cpp.so`, `libunity.so`, `libovrplatformloader.so`,
  `libOVRPlugin.so`, `libOculusXRPlugin.so`, `libOVRLipSync.so`, `libInteractionSdk.so`, `libngfx.so`,
  `libqck.so`, `libopus_egpv.so`, `libwebrtc-audio.so`. Addressables bundles under
  `assets/aa/Android/` cover backrooms, cosmetics, challenges, currencies, packs, upgrades.
- **SDK evidence (raised-limit run):** 81 endpoints across 14 hosts (dominated by library documentation
  URLs in native code); 2 matched registry symbols (`ovr_Entitlement_GetIsViewerEntitled`,
  `ovr_Purchase_GetPurchaseID`), 98 unregistered SDK-shaped symbols, 142 evidence rows.
  `quest1-fit` = `blocked` on `min_sdk 32`; ABI passes; SDK major and declared devices unknown.
  The skipped `libil2cpp.so` was separately stream-scanned for the keyword set: it contains
  `PlayFab.dll` and Oculus SDK export names (`ovr_PlatformInitialize*`, `ovr_Entitlement_*`,
  `ovr_DeviceApplicationIntegrity_GetAttestationToken`, `ovr_DeviceApplicationIntegrity_GetIntegrityToken`),
  with no plaintext App ID, Title ID, or custom backend hostname found in that pass.
- **Multiplayer:** Photon PUN + Realtime + Chat + Voice. Assemblies in `ScriptingAssemblies.json`:
  `PhotonUnityNetworking.dll`, `PhotonRealtime.dll`, `PhotonChat.dll`, `PhotonVoice.dll`,
  `PhotonVoice.API.dll`, `PhotonVoice.PUN.dll`, `PhotonUnityNetworking.Utilities.dll`, plus demos.
  Two `PhotonServerSettings` MonoBehaviours in `resources.assets` inside `data.unity3d`:
  - path 23742: App ID fields `9521fe76-5bc7-4840-ab0d-a785e28511ed` and
    `f60b8d09-6754-4189-b93f-1d6a09aea1e2`
  - path 23895: App ID fields `0effaa0c-a0ee-4057-91d0-810285a5b418` and
    `cc8a9131-d7aa-4704-b9b4-acaece8b3c2f`

  Which field maps to which Photon product (Realtime/Voice/Chat) was not established from the raw
  serialized bytes.
- **Account/economy backend:** PlayFab. `PlayFabSharedSettings` MonoBehaviour in `resources.assets`
  (path 23744) carries TitleId `4061B`. `PlayFab.dll` is present as a MonoScript assembly
  (`PlayFabProfilesAPI`, `PlayFabLocalizationInstanceAPI`, `PlayFabDataAPI`, `PlayFabEvents`,
  `PlayFabInsightsModels`, `PlayFabExperimentationModels`). Script names include
  `BigScary.Bootstrap.PlayfabReadyCondition`, `PlayfabNameSync`, `PlayFabCurrency`, `OculusAuth`,
  `BigScary.Backend.LocalBackendSettings`, `BigScary.Backend.BackendContentAccessGateway`, and
  `BigScary.CloudItems.*`.
- **Other observed strings:** `data.unity3d` MonoBehaviours/TextAssets carry YouTube channel links
  (`youtube.com/@OfficialBigScary`), Oculus Voice SDK documentation URLs, and a `TermsOfService`
  TextAsset. `classes.dex` contains `https://ennu5mo7xan0n.x.pipedream.net` (test webhook-style URL)
  and Google Play Services/Firebase exception class names. No production game backend hostname was
  found in plaintext in `data.unity3d` or DEX.
- **Community conflict resolved:** both Photon and PlayFab are observed in 144.0. The community
  claim that Big Scary does not use PlayFab is not supported by this build. Community-circulated App
  IDs were not needed and are not repeated here.

---

## 4. What "running servers" actually means per title

Three independent gates, in order. A title can pass one and fail the next.

1. **Binary and manifest viability** — does the build install and start on the target Android API and ABI.
2. **Platform SDK and entitlement** — does the app initialise the Meta platform layer and obtain an
   entitlement verdict on that device.
3. **Game-specific backend** — does the app's own auth and matchmaking reach a service that accepts it.

The toolkit can triage gates 1 and, statically, the surface of gate 3. It cannot make a game or an
official server support Quest 1, and it does not attempt to.

### 4.1 Gorilla Tag

Observed architecture is three separate services: Photon for realtime, PlayFab for account and economy,
`gtag-cf.com` for first-party progression and moderation. A self-hosted server would need all three
replaced or redirected, and the client's PlayFab login is issued through the official auth path.

Community state `[REP]`: modding runs through BepInEx and Utilla; `semij1/GTAG-Private-Servers` adds
private-lobby features but still uses official Photon and PlayFab. Public fangames such as BaseTag are
separate projects with their own Photon and PlayFab credentials (`8e408a57-…`, TitleId `BB7FB`) — they are
new games, not a Gorilla Tag backend. No verified Gorilla Tag server emulator was found.

### 4.2 GRAB

Observed architecture is EOS lobbies and P2P for sessions plus SlinDev REST for identity, levels, shop, and
moderation, with Quest attestation gating access. Because sessions are host-run, there is no dedicated
server to stand up; the hard part is the REST backend and the attestation exchange. A replacement backend
would have to satisfy the client's attestation flow or the client would have to be patched — and the
0.83.x changelog shows the client already refuses unauthenticated lobby participation.

### 4.3 GILLA

Observed web evidence says the studio runs no game servers: sessions are Photon Fusion, account is
PlayFab, and a separate security service validates build and headset. Self-hosting would mean standing up
your own Photon Fusion app and PlayFab title and redirecting the client, which the terms of service
forbid and which the DMCA notice against the recreation project makes concrete. The open-source
recreation is a client, not a backend.

### 4.4 Yeeps

`[OBS-WEB]` Two 2026 community self-host kits exist and are the most complete public work found:

- `sussyboy123/Yeeps-2.32.0-buddy` — self-host kit for game version 2.32.0, MongoDB plus your own Photon
  Realtime/Voice apps, custom auth URL pointing at a public HTTPS endpoint, APK rebuilt and installed
  separately as `com.BuddyGames.Buddy`. Early stage; headset testing incomplete.
- `ryanlallen202-png/yeeps-blaze` — FastAPI `vr-server` plus a Node login relay, MongoDB, Photon custom
  auth, native redirect inside the APK, map loader, Photon bot.

Both work by redirecting the client's calls away from the original Trass/AWS services to a private server,
and both produce a client that cannot join the real Yeeps. Neither has been verified on Quest 1, and the
target versions are 2.32.0 while the current LIVE build is 2.35.7.

### 4.5 UG

`[OBS-WEB]` Photon Fusion 2 Shared Mode with PlayFab, Meta attestation, and minimum-version enforcement.
Shared Mode means the "server" is a Photon room, so a private deployment means your own Fusion app plus a
PlayFab title plus bypassing the version and attestation checks. No public project was found doing this.

### 4.6 Animal Company

`[OBS-WEB]` The only public backend revival found is `Xera-Games-LLC/Xera-Company-Backend`, a Python
Nakama-free reimplementation supporting app versions 1.60–1.75 on Quest and Steam. It requires a patched
APK (server URL byte-length preserved, Meta App ID and package name changed) and exposes a Photon custom
auth endpoint at `/v2/auth/photon`. It does not target the current 1.104.5 build and is unverified on
Quest 1.

### 4.7 Big Scary

`[OBS-APK]` Sessions run on Photon PUN/Voice/Chat (two serialized `PhotonServerSettings` assets, four
App ID fields); account, currency, and cloud item state are PlayFab (TitleId `4061B`); Oculus Platform
supplies entitlement, purchase, and integrity/attestation symbols. A self-hosted stack would need its
own Photon app, its own PlayFab title, and a replacement for the Oculus Platform auth/entitlement path,
plus a client patch to redirect them. `[REP]` Many modded copies circulate; no backend emulator was
found.

---

## 5. Summary judgement

| Title | Quest 1 static gate | Sessions | Backend | Public self-host | Realistic path |
|---|---|---|---|---|---|
| GRAB | passes | EOS P2P, host-run | SlinDev REST + attestation | none | reimplement REST and attestation, or patch client |
| Gorilla Tag | blocked (minSdk 32) | Photon | PlayFab + gtag-cf | mods only, official services | replace three services; no project exists |
| GILLA | passes (metadata) | Photon Fusion | PlayFab + security service | recreation only, DMCA'd | not viable against ToS |
| Yeeps | blocked (minSdk 32) | Photon PUN/Voice | Trass services (no PlayFab observed) | two kits, version 2.32.0 | port a kit to 2.35.7 and Quest 1 |
| UG | blocked (minSdk 32) | Photon Fusion 2 | PlayFab + Supabase + attestation | none | from scratch |
| Animal Company | blocked (minSdk 30) | Photon | Nakama + Photon | one backend, 1.60–1.75 | port to current version |
| Big Scary | blocked (minSdk 32) | Photon PUN/Voice/Chat | PlayFab (4061B) + Oculus Platform | none | from scratch |

The honest headline: five of the seven titles fail the static install gate (minSdk 30 or 32 vs API 29)
before any server question is reached. The two that pass it either have no backend project (GRAB) or a
rights holder actively enforcing against client redistribution (GILLA).

---

## 6. Limits of this evidence

- Static observation only. No endpoint was contacted, no handshake attempted, no account used.
- No runtime proof on any headset, and none is claimed.
- Community projects are described from their own documentation and are not endorsed, tested, or
  redistributed here.
- Identifiers recorded from community posts are marked `[REP]`; where the APK was scanned, observed
  values replace them and the conflict is noted (Big Scary: Photon + PlayFab both present).
- Stock QuestLegacy CLI refused four of the seven APKs on its fixed container limits (`max_entry_uncompressed`
  256 MB, `max_total_uncompressed` 1 GB). Those titles were inspected with the same read-only builders
  through a temporary raised-limit driver; the raised-limit runs still skipped `libil2cpp.so` on the
  128 MB native-library read cap for Yeeps, UG, Animal Company, and Big Scary, so native symbol
  coverage for those four is partial. The CLI behavior itself was not changed.
- Big Scary `data.unity3d` was scanned with UnityPy for MonoBehaviours and TextAssets; the skipped
  `libil2cpp.so` was stream-scanned for a fixed keyword set only. Absence of a plaintext hostname is
  not proof that no custom backend exists.
- The SDK registry holds 46 documented entries; unregistered symbol counts are a registry gap, not
  evidence that an app does not use a given SDK.
