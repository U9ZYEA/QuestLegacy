"""Catalog of documented protocol schemas and their provenance."""

from __future__ import annotations

from dataclasses import dataclass

from ..research.confidence import Confidence, Layer

SCHEMA_CATALOG_VERSION = "1"

TRACE_FORMAT = {
    "schema_version": "1",
    "container_fields": (
        "schema_version",
        "trace_id",
        "source_id",
        "confidence",
        "synthetic",
        "notes",
        "events",
    ),
    "event_fields": ("seq", "direction", "operation", "payload"),
    "max_events": 200,
    "max_file_bytes": 2_000_000,
    "confidence": "documented | observed | reported",
    "note": (
        "Traces are synthetic or sanitized event sequences over the schemas "
        "below; payloads are redacted before typed parsing."
    ),
}

PROTOCOL_LIMITATIONS = (
    (
        "Models transcribe documented request/response shapes only; no real "
        "captured traffic and no credentials are bundled in this repository."
    ),
    (
        "Field sets are strict: unknown fields and undocumented message symbols "
        "are rejected rather than guessed."
    ),
    (
        "Every string passes through credential redaction at ingest; access_token "
        "is always stored as [REDACTED] and sensitive mapping keys are replaced "
        "wholesale."
    ),
    (
        "grant_time is recorded as an integer timestamp from the trace; no claim "
        "is made about token or entitlement lifetime beyond the cited source."
    ),
    (
        "The protocol layer performs no network calls and does not submit "
        "entitlement checks."
    ),
)


@dataclass(frozen=True, slots=True)
class SchemaField:
    name: str
    field_type: str
    required: bool
    description: str


@dataclass(frozen=True, slots=True)
class ProtocolSchema:
    name: str
    kind: str
    layer: Layer
    wire: str
    source_ids: tuple[str, ...]
    confidence: Confidence
    fields: tuple[SchemaField, ...]
    notes: str


SCHEMAS: tuple[ProtocolSchema, ...] = (
    ProtocolSchema(
        name="platform_initialize_request",
        kind="request",
        layer=Layer.PLATFORM_INIT,
        wire="ovr_PlatformInitializeAndroidAsynchronous(appID)",
        source_ids=("S-12",),
        confidence=Confidence.DOCUMENTED,
        fields=(
            SchemaField(
                "app_id",
                "string",
                True,
                "Android application ID passed to the native initialization call.",
            ),
        ),
        notes=(
            "Synchronous and asynchronous initialization calls are documented; "
            "the asynchronous Android form is modeled here."
        ),
    ),
    ProtocolSchema(
        name="platform_initialize_response",
        kind="response",
        layer=Layer.PLATFORM_INIT,
        wire="ovrMessage_PlatformInitializeAndroidAsynchronous (queued message)",
        source_ids=("S-12", "S-13"),
        confidence=Confidence.DOCUMENTED,
        fields=(
            SchemaField(
                "message_type",
                "enum string",
                True,
                "Must be ovrMessage_PlatformInitializeAndroidAsynchronous.",
            ),
            SchemaField(
                "is_error",
                "boolean",
                True,
                "Result of ovr_Message_IsError() for the queued message.",
            ),
            SchemaField(
                "request_id",
                "non-negative integer or null",
                False,
                "Optional request id used to correlate responses.",
            ),
        ),
        notes=(
            "Documented as queued after SDK initialization finishes; requests "
            "made during initialization wait until it completes."
        ),
    ),
    ProtocolSchema(
        name="entitlement_check_request",
        kind="request",
        layer=Layer.ENTITLEMENT,
        wire="ovr_Entitlement_GetIsViewerEntitled()",
        source_ids=("S-12",),
        confidence=Confidence.DOCUMENTED,
        fields=(),
        notes=(
            "Documented as taking no parameters, requiring no internet, and "
            "recommended within 10 seconds of launch."
        ),
    ),
    ProtocolSchema(
        name="entitlement_check_response",
        kind="response",
        layer=Layer.ENTITLEMENT,
        wire="ovrMessage_Entitlement_GetIsViewerEntitled (queued message)",
        source_ids=("S-12", "S-13"),
        confidence=Confidence.DOCUMENTED,
        fields=(
            SchemaField(
                "message_type",
                "enum string",
                True,
                "Must be ovrMessage_Entitlement_GetIsViewerEntitled.",
            ),
            SchemaField(
                "is_error",
                "boolean",
                True,
                "Non-error means the viewer is entitled per S-12.",
            ),
            SchemaField(
                "request_id",
                "non-negative integer or null",
                False,
                "Optional request id used to correlate responses.",
            ),
        ),
        notes=(
            "The app decides what to do on an error; the documented check does "
            "not by itself modify platform state."
        ),
    ),
    ProtocolSchema(
        name="user_get_logged_in_user_request",
        kind="request",
        layer=Layer.DEVICE_SESSION,
        wire="ovr_User_GetLoggedInUser()",
        source_ids=("S-13",),
        confidence=Confidence.DOCUMENTED,
        fields=(),
        notes=(
            "Documented as taking no parameters; the queued response is "
            "matched by message type."
        ),
    ),
    ProtocolSchema(
        name="user_get_logged_in_user_response",
        kind="response",
        layer=Layer.DEVICE_SESSION,
        wire="ovrMessage_User_GetLoggedInUser (queued message)",
        source_ids=("S-13",),
        confidence=Confidence.DOCUMENTED,
        fields=(
            SchemaField(
                "message_type",
                "enum string",
                True,
                "Must be ovrMessage_User_GetLoggedInUser.",
            ),
            SchemaField(
                "is_error",
                "boolean",
                True,
                "Result of ovr_Message_IsError(); errors are handled by the app.",
            ),
            SchemaField(
                "request_id",
                "non-negative integer or null",
                False,
                "Optional request id used to correlate responses.",
            ),
        ),
        notes=(
            "A non-error response carries an ovrUserHandle payload retrieved "
            "with ovr_Message_GetUser(); per-field user record accessors were "
            "not transcribed."
        ),
    ),
    ProtocolSchema(
        name="verify_entitlement_request",
        kind="request",
        layer=Layer.ENTITLEMENT,
        wire="POST https://graph.oculus.com/$APP_ID/verify_entitlement",
        source_ids=("S-12",),
        confidence=Confidence.DOCUMENTED,
        fields=(
            SchemaField(
                "app_id",
                "string",
                True,
                "Application ID substituted into the documented endpoint path.",
            ),
            SchemaField(
                "user_id",
                "string",
                True,
                "User identifier parameter documented for the server call.",
            ),
            SchemaField(
                "access_token",
                "string",
                True,
                "Documented parameter; never retained. Stored as [REDACTED].",
            ),
        ),
        notes=(
            "Documented server-to-server call requiring network access; "
            "access_token is scrubbed before the request model is built."
        ),
    ),
    ProtocolSchema(
        name="verify_entitlement_response",
        kind="response",
        layer=Layer.ENTITLEMENT,
        wire="JSON response of POST .../verify_entitlement",
        source_ids=("S-12",),
        confidence=Confidence.DOCUMENTED,
        fields=(
            SchemaField(
                "success",
                "boolean",
                True,
                "Whether the server-side entitlement verification succeeded.",
            ),
            SchemaField(
                "grant_time",
                "non-negative integer or null",
                False,
                "Documented unix timestamp field in the response.",
            ),
        ),
        notes=(
            "Documented response shape is {success, grant_time}; unknown extra "
            "fields are rejected rather than stored."
        ),
    ),
)
