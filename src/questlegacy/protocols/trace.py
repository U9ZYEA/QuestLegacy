"""Sanitized protocol trace schema with redaction enforced at ingest.

A trace is a bounded, ordered list of typed request/response events. Every
string in every payload is passed through the redaction primitive before a
typed model is constructed, and sensitive mapping keys are replaced wholesale.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ..errors import EvidenceViolation, MalformedInputError, UnsupportedError
from ..research.confidence import Confidence, Layer, parse_enum
from ..research.validation import (
    check_fields,
    optional_text,
    require_id,
    required,
)
from .message_types import layer_for_message_type
from .redaction import redact_text, redact_value
from .request_models import (
    EntitlementCheckRequest,
    PlatformInitializeRequest,
    UserGetLoggedInUserRequest,
    VerifyEntitlementRequest,
)
from .response_models import PlatformMessage, VerifyEntitlementResponse

TRACE_SCHEMA_VERSION = "1"
MAX_TRACE_EVENTS = 200
MAX_TRACE_FILE_BYTES = 2_000_000

TRACE_CONFIDENCES = frozenset(
    {Confidence.DOCUMENTED, Confidence.OBSERVED, Confidence.REPORTED}
)

_TRACE_FIELDS = frozenset(
    {
        "schema_version",
        "trace_id",
        "source_id",
        "confidence",
        "synthetic",
        "notes",
        "events",
    }
)
_EVENT_FIELDS = frozenset({"seq", "direction", "operation", "payload"})


class Direction(StrEnum):
    REQUEST = "request"
    RESPONSE = "response"


class Operation(StrEnum):
    PLATFORM_INITIALIZE_ANDROID = "platform_initialize_android"
    ENTITLEMENT_GET_IS_VIEWER_ENTITLED = "entitlement_get_is_viewer_entitled"
    USER_GET_LOGGED_IN_USER = "user_get_logged_in_user"
    VERIFY_ENTITLEMENT = "verify_entitlement"
    PLATFORM_MESSAGE = "platform_message"


EventPayload = (
    PlatformInitializeRequest
    | EntitlementCheckRequest
    | UserGetLoggedInUserRequest
    | VerifyEntitlementRequest
    | PlatformMessage
    | VerifyEntitlementResponse
)

_PAYLOAD_TYPES: dict[tuple[Direction, Operation], type[object]] = {
    (
        Direction.REQUEST,
        Operation.PLATFORM_INITIALIZE_ANDROID,
    ): PlatformInitializeRequest,
    (
        Direction.REQUEST,
        Operation.ENTITLEMENT_GET_IS_VIEWER_ENTITLED,
    ): EntitlementCheckRequest,
    (Direction.REQUEST, Operation.USER_GET_LOGGED_IN_USER): UserGetLoggedInUserRequest,
    (Direction.REQUEST, Operation.VERIFY_ENTITLEMENT): VerifyEntitlementRequest,
    (Direction.RESPONSE, Operation.PLATFORM_MESSAGE): PlatformMessage,
    (Direction.RESPONSE, Operation.VERIFY_ENTITLEMENT): VerifyEntitlementResponse,
}


def _mapping(data: object, context: str) -> Mapping[str, object]:
    if not isinstance(data, Mapping):
        raise MalformedInputError(
            f"{context}: expected an object, got {type(data).__name__}"
        )
    return data


def _require_positive_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise EvidenceViolation(f"{field} must be a positive integer: {value!r}")
    return value


def _require_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise EvidenceViolation(f"{field} must be a boolean: {value!r}")
    return value


def _parse_payload(
    direction: Direction, operation: Operation, raw_payload: object
) -> EventPayload:
    payload_cls = _PAYLOAD_TYPES.get((direction, operation))
    if payload_cls is None:
        raise EvidenceViolation(
            f"unsupported event pairing: direction={direction.value!r}, "
            f"operation={operation.value!r}"
        )
    if not isinstance(raw_payload, Mapping):
        raise MalformedInputError(
            f"trace event payload must be an object, got {type(raw_payload).__name__}"
        )
    # Scrub the entire payload before any typed model sees a value.
    safe_payload = redact_value(dict(raw_payload))
    if not isinstance(safe_payload, dict):
        raise MalformedInputError("trace event payload must be an object")
    from_dict = payload_cls.from_dict
    return from_dict(safe_payload)  # type: ignore[attr-defined]


@dataclass(frozen=True, slots=True)
class TraceEvent:
    seq: int
    direction: Direction
    operation: Operation
    payload: EventPayload

    def __post_init__(self) -> None:
        _require_positive_int(self.seq, "TraceEvent.seq")
        if not isinstance(self.direction, Direction):
            raise EvidenceViolation(
                f"TraceEvent.direction must be a Direction: {self.direction!r}"
            )
        if not isinstance(self.operation, Operation):
            raise EvidenceViolation(
                f"TraceEvent.operation must be an Operation: {self.operation!r}"
            )
        expected = _PAYLOAD_TYPES.get((self.direction, self.operation))
        if expected is None:
            raise EvidenceViolation(
                f"unsupported event pairing: direction={self.direction.value!r}, "
                f"operation={self.operation.value!r}"
            )
        if type(self.payload) is not expected:
            raise EvidenceViolation(
                f"TraceEvent payload for {self.direction.value}/{self.operation.value} "
                f"must be {expected.__name__}, got {type(self.payload).__name__}"
            )

    @property
    def layer(self) -> Layer | None:
        payload = self.payload
        if isinstance(payload, PlatformMessage):
            return layer_for_message_type(payload.message_type)
        if isinstance(payload, PlatformInitializeRequest):
            return Layer.PLATFORM_INIT
        if isinstance(payload, UserGetLoggedInUserRequest):
            return Layer.DEVICE_SESSION
        return Layer.ENTITLEMENT

    @classmethod
    def from_dict(cls, data: object) -> TraceEvent:
        context = "trace_event"
        if isinstance(data, Mapping) and isinstance(data.get("seq"), int):
            context = f"trace_event seq={data['seq']}"
        fields = check_fields(_mapping(data, context), _EVENT_FIELDS, context)
        seq = _require_positive_int(required(fields, "seq", context), f"{context}.seq")
        direction = parse_enum(
            Direction,
            required(fields, "direction", context),
            f"{context}.direction",
        )
        operation = parse_enum(
            Operation,
            required(fields, "operation", context),
            f"{context}.operation",
        )
        payload = _parse_payload(
            direction, operation, required(fields, "payload", context)
        )
        return cls(seq=seq, direction=direction, operation=operation, payload=payload)

    def to_dict(self) -> dict[str, object]:
        return {
            "seq": self.seq,
            "direction": self.direction.value,
            "operation": self.operation.value,
            "payload": self.payload.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class ProtocolTrace:
    trace_id: str
    source_id: str
    confidence: Confidence
    synthetic: bool
    events: tuple[TraceEvent, ...]
    notes: str | None = None
    schema_version: str = TRACE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_id(self.trace_id, "ProtocolTrace.trace_id")
        require_id(self.source_id, "ProtocolTrace.source_id")
        if not isinstance(self.confidence, Confidence):
            raise EvidenceViolation(
                f"ProtocolTrace.confidence must be a Confidence: {self.confidence!r}"
            )
        if self.confidence not in TRACE_CONFIDENCES:
            allowed = ", ".join(member.value for member in sorted(TRACE_CONFIDENCES))
            raise EvidenceViolation(
                f"ProtocolTrace.confidence must be one of [{allowed}]: "
                f"{self.confidence.value!r}"
            )
        _require_bool(self.synthetic, "ProtocolTrace.synthetic")
        if self.schema_version != TRACE_SCHEMA_VERSION:
            raise UnsupportedError(
                f"unsupported protocol trace schema_version "
                f"{self.schema_version!r}; supported: {TRACE_SCHEMA_VERSION!r}"
            )
        if not isinstance(self.events, tuple) or not self.events:
            raise EvidenceViolation("ProtocolTrace.events must be a non-empty tuple")
        if len(self.events) > MAX_TRACE_EVENTS:
            raise EvidenceViolation(
                f"ProtocolTrace.events exceeds limit of {MAX_TRACE_EVENTS}"
            )
        previous_seq = 0
        for event in self.events:
            if not isinstance(event, TraceEvent):
                raise EvidenceViolation(
                    "ProtocolTrace.events must contain TraceEvent items"
                )
            if event.seq <= previous_seq:
                raise EvidenceViolation(
                    f"ProtocolTrace events must have strictly increasing seq; "
                    f"got {event.seq} after {previous_seq}"
                )
            previous_seq = event.seq
        if self.notes is not None:
            if not isinstance(self.notes, str):
                raise EvidenceViolation("ProtocolTrace.notes must be text or null")
            object.__setattr__(self, "notes", redact_text(self.notes))

    @classmethod
    def from_dict(cls, data: object) -> ProtocolTrace:
        return parse_trace(data)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "trace_id": self.trace_id,
            "source_id": self.source_id,
            "confidence": self.confidence.value,
            "synthetic": self.synthetic,
            "notes": self.notes,
            "events": [event.to_dict() for event in self.events],
        }


def parse_trace(data: object, context: str = "protocol_trace") -> ProtocolTrace:
    """Validate and build a ProtocolTrace from parsed JSON-like data."""
    fields = check_fields(_mapping(data, context), _TRACE_FIELDS, context)
    schema_version = required(fields, "schema_version", context)
    if not isinstance(schema_version, str):
        raise MalformedInputError(f"{context}.schema_version must be text")
    if schema_version != TRACE_SCHEMA_VERSION:
        raise UnsupportedError(
            f"{context}: unsupported schema_version {schema_version!r}; "
            f"supported: {TRACE_SCHEMA_VERSION!r}"
        )
    trace_id = required(fields, "trace_id", context)
    source_id = required(fields, "source_id", context)
    if not isinstance(trace_id, str):
        raise MalformedInputError(f"{context}.trace_id must be text")
    if not isinstance(source_id, str):
        raise MalformedInputError(f"{context}.source_id must be text")
    confidence = parse_enum(
        Confidence, required(fields, "confidence", context), f"{context}.confidence"
    )
    synthetic = _require_bool(
        required(fields, "synthetic", context), f"{context}.synthetic"
    )
    raw_events = required(fields, "events", context)
    if not isinstance(raw_events, list):
        raise MalformedInputError(f"{context}.events must be a list")
    if len(raw_events) > MAX_TRACE_EVENTS:
        raise EvidenceViolation(f"{context}.events exceeds limit of {MAX_TRACE_EVENTS}")
    if not raw_events:
        raise EvidenceViolation(f"{context}.events must not be empty")
    events = tuple(TraceEvent.from_dict(raw_event) for raw_event in raw_events)
    notes = optional_text(fields.get("notes"), f"{context}.notes")
    return ProtocolTrace(
        trace_id=trace_id,
        source_id=source_id,
        confidence=confidence,
        synthetic=synthetic,
        events=events,
        notes=notes,
        schema_version=schema_version,
    )


def load_trace(path: str | Path) -> ProtocolTrace:
    """Read and parse a sanitized trace JSON file with a size ceiling."""
    trace_path = Path(path)
    try:
        size = trace_path.stat().st_size
    except OSError as exc:
        raise MalformedInputError(f"{trace_path}: cannot stat file: {exc}") from exc
    if size > MAX_TRACE_FILE_BYTES:
        raise MalformedInputError(
            f"{trace_path}: trace file exceeds {MAX_TRACE_FILE_BYTES} bytes"
        )
    try:
        raw = trace_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MalformedInputError(f"{trace_path}: cannot read file: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MalformedInputError(f"{trace_path}: invalid JSON: {exc}") from exc
    return parse_trace(data, context=str(trace_path))
