"""Documented Platform SDK message types used by the protocol models.

Only message symbols named in the cited documentation are enumerated. The
special value ``unknown`` is allowed so a sanitized trace can record that a
message was present without claiming an undocumented symbol.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..errors import EvidenceViolation
from ..research.confidence import Layer


class MessageType(StrEnum):
    PLATFORM_INITIALIZE_ANDROID_ASYNCHRONOUS = (
        "ovrMessage_PlatformInitializeAndroidAsynchronous"
    )
    ENTITLEMENT_GET_IS_VIEWER_ENTITLED = "ovrMessage_Entitlement_GetIsViewerEntitled"
    USER_GET_LOGGED_IN_USER = "ovrMessage_User_GetLoggedInUser"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class MessageTypeInfo:
    message_type: MessageType
    layer: Layer | None
    source_id: str
    confidence: str
    notes: str


MESSAGE_TYPE_INFO: tuple[MessageTypeInfo, ...] = (
    MessageTypeInfo(
        message_type=MessageType.PLATFORM_INITIALIZE_ANDROID_ASYNCHRONOUS,
        layer=Layer.PLATFORM_INIT,
        source_id="S-12",
        confidence="documented",
        notes=(
            "Sent to the message queue after SDK initialization finishes; "
            "checked with ovr_Message_IsError()."
        ),
    ),
    MessageTypeInfo(
        message_type=MessageType.ENTITLEMENT_GET_IS_VIEWER_ENTITLED,
        layer=Layer.ENTITLEMENT,
        source_id="S-12",
        confidence="documented",
        notes=(
            "Response to ovr_Entitlement_GetIsViewerEntitled(); a non-error "
            "message means the viewer is entitled."
        ),
    ),
    MessageTypeInfo(
        message_type=MessageType.USER_GET_LOGGED_IN_USER,
        layer=Layer.DEVICE_SESSION,
        source_id="S-13",
        confidence="documented",
        notes=(
            "Response to ovr_User_GetLoggedInUser(); a non-error message "
            "carries an ovrUserHandle payload per S-13."
        ),
    ),
)

_DOCUMENTED = frozenset(
    member.value for member in MessageType if member is not MessageType.UNKNOWN
)


def parse_message_type(value: object, field: str) -> MessageType:
    """Parse a documented message type or ``unknown``; reject other symbols."""
    if not isinstance(value, str):
        raise EvidenceViolation(f"{field} must be a message-type string: {value!r}")
    if value in _DOCUMENTED:
        return MessageType(value)
    if value == MessageType.UNKNOWN.value:
        return MessageType.UNKNOWN
    raise EvidenceViolation(
        f"{field} is not a documented message type: {value!r}; "
        "use 'unknown' rather than recording an unverified symbol"
    )


def layer_for_message_type(message_type: MessageType) -> Layer | None:
    for info in MESSAGE_TYPE_INFO:
        if info.message_type is message_type:
            return info.layer
    return None
