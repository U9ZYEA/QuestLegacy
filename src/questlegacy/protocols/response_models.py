"""Typed response models for documented Platform SDK and entitlement shapes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import EvidenceViolation, MalformedInputError
from ..research.confidence import Layer
from ..research.validation import check_fields, required
from .message_types import MessageType, layer_for_message_type, parse_message_type


def _mapping(data: object, context: str) -> Mapping[str, object]:
    if not isinstance(data, Mapping):
        raise MalformedInputError(
            f"{context}: expected an object, got {type(data).__name__}"
        )
    return data


def _require_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise EvidenceViolation(f"{field} must be a boolean: {value!r}")
    return value


def _optional_non_negative_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise EvidenceViolation(f"{field} must be a non-negative integer or null")
    return value


@dataclass(frozen=True, slots=True)
class PlatformMessage:
    """A queued Platform SDK message envelope.

    The documented message envelope fields are the message type, the error
    flag from ``ovr_Message_IsError()``, and the optional request identifier.
    Per-type payload accessors are not modeled here because their exact shape
    was not verified in the Phase 0 sources.
    """

    message_type: MessageType
    is_error: bool
    request_id: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.message_type, MessageType):
            raise EvidenceViolation(
                "PlatformMessage.message_type must be a MessageType: "
                f"{self.message_type!r}"
            )
        _require_bool(self.is_error, "PlatformMessage.is_error")
        _optional_non_negative_int(self.request_id, "PlatformMessage.request_id")

    @property
    def layer(self) -> Layer | None:
        return layer_for_message_type(self.message_type)

    @property
    def is_success(self) -> bool:
        return not self.is_error

    @classmethod
    def from_dict(cls, data: object) -> PlatformMessage:
        context = "platform_message"
        fields = check_fields(
            _mapping(data, context),
            frozenset({"message_type", "is_error", "request_id"}),
            context,
        )
        message_type = parse_message_type(
            required(fields, "message_type", context),
            f"{context}.message_type",
        )
        is_error = _require_bool(
            required(fields, "is_error", context), f"{context}.is_error"
        )
        request_id = _optional_non_negative_int(
            fields.get("request_id"), f"{context}.request_id"
        )
        return cls(
            message_type=message_type,
            is_error=is_error,
            request_id=request_id,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "message_type": self.message_type.value,
            "is_error": self.is_error,
            "request_id": self.request_id,
        }


@dataclass(frozen=True, slots=True)
class VerifyEntitlementResponse:
    """Documented JSON response of ``verify_entitlement``.

    Shape from the documented server-to-server call:
    ``{"success": bool, "grant_time": unix_ts}``.
    """

    success: bool
    grant_time: int | None = None

    def __post_init__(self) -> None:
        _require_bool(self.success, "VerifyEntitlementResponse.success")
        _optional_non_negative_int(
            self.grant_time, "VerifyEntitlementResponse.grant_time"
        )

    @classmethod
    def from_dict(cls, data: object) -> VerifyEntitlementResponse:
        context = "verify_entitlement_response"
        fields = check_fields(
            _mapping(data, context),
            frozenset({"success", "grant_time"}),
            context,
        )
        success = _require_bool(
            required(fields, "success", context), f"{context}.success"
        )
        grant_time = _optional_non_negative_int(
            fields.get("grant_time"), f"{context}.grant_time"
        )
        return cls(success=success, grant_time=grant_time)

    def to_dict(self) -> dict[str, object]:
        return {"success": self.success, "grant_time": self.grant_time}
