# Protocol Schemas and Sanitized Traces

The protocol layer provides typed models for the Platform SDK and entitlement
request/response shapes that are named in the archived documentation, plus a
bounded trace container for synthetic or sanitized event sequences. It is a
schema and evidence layer only: it performs no network calls, does not submit
entitlement checks, and does not bundle captured traffic or credentials.

Every model field is transcribed from a cited source in the Phase 0 register.
Fields that did not appear in a cited source were not added; unknown message
symbols and extra fields are rejected instead of guessed.

## Sources

| Source | Used for |
|---|---|
| `S-12` (Platform entitlement check) | `ovr_PlatformInitializeAndroidAsynchronous`, `ovr_Entitlement_GetIsViewerEntitled`, `verify_entitlement`, `{success, grant_time}` |
| `S-13` (Requests and messages) | message queue behavior, `ovrMessage_PlatformInitializeAndroidAsynchronous`, `ovrMessage_User_GetLoggedInUser`, `ovr_User_GetLoggedInUser`, `ovr_Message_IsError` |

## Schema catalog

`protocol-schemas` renders the catalog as Markdown or JSON. Each schema row
carries its kind, layer, wire shape, source IDs, confidence (`documented`), and
field list with required flags.

| Schema | Kind | Layer | Documented wire shape |
|---|---|---|---|
| `platform_initialize_request` | request | `platform_init` | `ovr_PlatformInitializeAndroidAsynchronous(appID)` |
| `platform_initialize_response` | response | `platform_init` | `ovrMessage_PlatformInitializeAndroidAsynchronous` |
| `entitlement_check_request` | request | `entitlement` | `ovr_Entitlement_GetIsViewerEntitled()` |
| `entitlement_check_response` | response | `entitlement` | `ovrMessage_Entitlement_GetIsViewerEntitled` |
| `user_get_logged_in_user_request` | request | `device_session` | `ovr_User_GetLoggedInUser()` |
| `user_get_logged_in_user_response` | response | `device_session` | `ovrMessage_User_GetLoggedInUser` |
| `verify_entitlement_request` | request | `entitlement` | `POST https://graph.oculus.com/$APP_ID/verify_entitlement` |
| `verify_entitlement_response` | response | `entitlement` | JSON response of the server-to-server call |

The `user_*` rows are assigned to `device_session` because the logged-in user
account is part of the device account session layer; layers remain separate.

### Message types

`protocols/message_types.py` enumerates only documented message symbols:

- `ovrMessage_PlatformInitializeAndroidAsynchronous`
- `ovrMessage_Entitlement_GetIsViewerEntitled`
- `ovrMessage_User_GetLoggedInUser`

The special value `unknown` records that a message existed when its type was
not documented, without inventing a symbol. `PlatformMessage` models the
documented envelope: `message_type`, `is_error` (from `ovr_Message_IsError()`),
and optional `request_id`. An error response is represented by `is_error: true`;
no error-code payload structure was verified in the cited sources, so none is
modeled.

### Request and response models

- `PlatformInitializeRequest` — `app_id`.
- `EntitlementCheckRequest` — no parameters.
- `UserGetLoggedInUserRequest` — no parameters.
- `VerifyEntitlementRequest` — `app_id`, `user_id`, and `access_token`; the model
  stores `access_token` only as `[REDACTED]`. Direct construction with any other
  value raises `EvidenceViolation`.
- `PlatformMessage` — `message_type`, `is_error`, optional `request_id`.
- `VerifyEntitlementResponse` — `success`, optional `grant_time`.

All models validate on construction and on `from_dict`; unknown fields,
wrong scalar types, negative `request_id`/`grant_time`, and undocumented
message symbols are rejected with `MalformedInputError` or `EvidenceViolation`.

## Redaction

`protocols/redaction.py` is both the ingest primitive and the report gate:

- keyed values (`oc_www_at`, `access_token`, `refresh_token`, `id_token`,
  `session_key`, `device_key`, `devicekey`, `MetaProfileGenericAuthMap`,
  `password`, `secret`, `token`, `api_key`, `auth_token`, `authorization`) are
  replaced with `[REDACTED]` regardless of value shape;
- `Bearer` tokens, JWT-shaped strings, `OC|...|...` token shapes, URL userinfo,
  and `oc_www_at=...` fragments in free text are scrubbed by `redact_text`;
- `redact_url` redacts sensitive query keys and credential-shaped values.

Trace payloads pass through `redact_value` before any typed payload model is
constructed. `ProtocolTrace.notes` passes through `redact_text`. Before a trace
or schema report is emitted, the renderer runs a second recursive redaction and
rejects the report if any credential-shaped string survives; the final rendered
string is checked again.

## Trace format

Traces are JSON objects with schema version `1`:

| Field | Type | Notes |
|---|---|---|
| `schema_version` | string | Must be `"1"`; other versions raise `UnsupportedError` (CLI exit 3) |
| `trace_id` | string | Identifier matching `^[A-Za-z0-9][A-Za-z0-9_.-]*$` |
| `source_id` | string | Identifier of a registered source |
| `confidence` | string | One of `documented`, `observed`, `reported` |
| `synthetic` | boolean | `true` for constructed fixtures |
| `notes` | string or null | Free text, redacted on ingest |
| `events` | list | 1 to 200 events with strictly increasing `seq` |

Each event has `seq` (positive integer), `direction` (`request` or `response`),
`operation`, and a `payload` object. Allowed direction/operation/payload pairs:

| Direction | Operation | Payload model |
|---|---|---|
| `request` | `platform_initialize_android` | `PlatformInitializeRequest` |
| `request` | `entitlement_get_is_viewer_entitled` | `EntitlementCheckRequest` |
| `request` | `user_get_logged_in_user` | `UserGetLoggedInUserRequest` |
| `request` | `verify_entitlement` | `VerifyEntitlementRequest` |
| `response` | `platform_message` | `PlatformMessage` |
| `response` | `verify_entitlement` | `VerifyEntitlementResponse` |

Files loaded by `load_trace` must be at most 2,000,000 bytes and valid UTF-8
JSON. Rendering is deterministic in both Markdown and JSON, and includes a
limitations section.

### Shipped synthetic traces

- `data/protocol_traces/synthetic_entitlement_flow.json` (`TRACE-SYNTH-001`,
  source `S-12`) — platform init, entitlement check, and `verify_entitlement`
  request/response with `access_token` stored as `[REDACTED]`.
- `data/protocol_traces/synthetic_user_and_error_flow.json` (`TRACE-SYNTH-002`,
  source `S-13`) — `ovr_User_GetLoggedInUser` requests with a non-error response
  and an error response (`is_error: true`).

Both are constructed from documented shapes, are marked `synthetic: true`, and
contain no real credentials.

## CLI

```powershell
questlegacy protocol-schemas [--format md|json] [-o PATH]
questlegacy sanitize-trace TRACE_JSON [--format md|json] [-o PATH]
```

`sanitize-trace` parses the trace, applies redaction at ingest, and emits the
Markdown or JSON report. Exit codes follow the project convention: `0` success,
`2` malformed input/missing file/evidence-rule violation, `3` unsupported trace
or schema version.

`validate-fixtures` also builds an in-memory synthetic trace with a token-shaped
value, verifies that it is redacted in both renderers, and checks that the
schema catalog reports are credential-free and deterministic.

## Limits

- No real captured protocol traffic, device dumps, or credentials are included.
- No SDK binaries or headers were inspected to produce the schemas.
- Per-field payloads of `ovrUserHandle` and message error bodies were not
  verified and are intentionally not modeled.
- No claim is made about token or entitlement lifetime beyond `grant_time` as a
  recorded integer timestamp.
- The protocol layer is not wired to the SQLite evidence database; traces and
  schema rows are validated and rendered from files and models.
