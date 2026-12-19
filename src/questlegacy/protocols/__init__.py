"""Protocol layer: schemas, message models, traces, and credential redaction."""

from .message_types import (
    MESSAGE_TYPE_INFO,
    MessageType,
    MessageTypeInfo,
    layer_for_message_type,
    parse_message_type,
)
from .redaction import (
    REDACTED,
    has_sensitive,
    redact_text,
    redact_url,
    redact_value,
)
from .report import (
    render_schema_catalog_json,
    render_schema_catalog_markdown,
    render_trace_json,
    render_trace_markdown,
)
from .request_models import (
    VERIFY_ENTITLEMENT_HOST,
    EntitlementCheckRequest,
    PlatformInitializeRequest,
    UserGetLoggedInUserRequest,
    VerifyEntitlementRequest,
)
from .response_models import PlatformMessage, VerifyEntitlementResponse
from .schemas import (
    PROTOCOL_LIMITATIONS,
    SCHEMA_CATALOG_VERSION,
    SCHEMAS,
    TRACE_FORMAT,
    ProtocolSchema,
    SchemaField,
)
from .trace import (
    MAX_TRACE_EVENTS,
    MAX_TRACE_FILE_BYTES,
    TRACE_CONFIDENCES,
    TRACE_SCHEMA_VERSION,
    Direction,
    Operation,
    ProtocolTrace,
    TraceEvent,
    load_trace,
    parse_trace,
)

__all__ = [
    "MAX_TRACE_EVENTS",
    "MAX_TRACE_FILE_BYTES",
    "MESSAGE_TYPE_INFO",
    "PROTOCOL_LIMITATIONS",
    "REDACTED",
    "SCHEMAS",
    "SCHEMA_CATALOG_VERSION",
    "TRACE_CONFIDENCES",
    "TRACE_FORMAT",
    "TRACE_SCHEMA_VERSION",
    "VERIFY_ENTITLEMENT_HOST",
    "Direction",
    "EntitlementCheckRequest",
    "MessageType",
    "MessageTypeInfo",
    "Operation",
    "PlatformInitializeRequest",
    "PlatformMessage",
    "ProtocolSchema",
    "ProtocolTrace",
    "SchemaField",
    "TraceEvent",
    "UserGetLoggedInUserRequest",
    "VerifyEntitlementRequest",
    "VerifyEntitlementResponse",
    "has_sensitive",
    "layer_for_message_type",
    "load_trace",
    "parse_message_type",
    "parse_trace",
    "redact_text",
    "redact_url",
    "redact_value",
    "render_schema_catalog_json",
    "render_schema_catalog_markdown",
    "render_trace_json",
    "render_trace_markdown",
]
