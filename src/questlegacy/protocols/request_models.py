"""Typed request models for documented Platform SDK protocol shapes.

Every string passes through the redaction primitive at ingest. Request models
represent documented parameters only; no undocumented fields are accepted.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import EvidenceViolation, MalformedInputError
from ..research.validation import check_fields, require_id, require_text, required
from .redaction import REDACTED, redact_text

VERIFY_ENTITLEMENT_HOST = "graph.oculus.com"


def _mapping(data: object, context: str) -> Mapping[str, object]:
    if not isinstance(data, Mapping):
        raise MalformedInputError(
            f"{context}: expected an object, got {type(data).__name__}"
        )
    return data


@dataclass(frozen=True, slots=True)
class PlatformInitializeRequest:
    """``ovr_PlatformInitializeAndroidAsynchronous(appID)`` request shape."""

    app_id: str

    def __post_init__(self) -> None:
        require_id(self.app_id, "PlatformInitializeRequest.app_id")

    @classmethod
    def from_dict(cls, data: object) -> PlatformInitializeRequest:
        context = "platform_initialize_request"
        fields = check_fields(_mapping(data, context), frozenset({"app_id"}), context)
        raw_app_id = required(fields, "app_id", context)
        if not isinstance(raw_app_id, str):
            raise MalformedInputError(f"{context}.app_id must be text")
        return cls(app_id=redact_text(raw_app_id))

    def to_dict(self) -> dict[str, object]:
        return {"app_id": self.app_id}


@dataclass(frozen=True, slots=True)
class EntitlementCheckRequest:
    """``ovr_Entitlement_GetIsViewerEntitled()`` request shape (no parameters)."""

    @classmethod
    def from_dict(cls, data: object) -> EntitlementCheckRequest:
        context = "entitlement_check_request"
        check_fields(_mapping(data, context), frozenset(), context)
        return cls()

    def to_dict(self) -> dict[str, object]:
        return {}


@dataclass(frozen=True, slots=True)
class UserGetLoggedInUserRequest:
    """``ovr_User_GetLoggedInUser()`` request shape (no parameters)."""

    @classmethod
    def from_dict(cls, data: object) -> UserGetLoggedInUserRequest:
        context = "user_get_logged_in_user_request"
        check_fields(_mapping(data, context), frozenset(), context)
        return cls()

    def to_dict(self) -> dict[str, object]:
        return {}


@dataclass(frozen=True, slots=True)
class VerifyEntitlementRequest:
    """Server-to-server ``verify_entitlement`` request parameters.

    The wire request carries ``access_token``; the model never retains it.
    ``from_dict`` validates that the field is non-empty text on the wire and
    immediately stores ``[REDACTED]``. Direct construction only accepts the
    ``[REDACTED]`` sentinel.
    """

    app_id: str
    user_id: str
    access_token: str = REDACTED

    def __post_init__(self) -> None:
        require_id(self.app_id, "VerifyEntitlementRequest.app_id")
        require_text(self.user_id, "VerifyEntitlementRequest.user_id")
        if self.access_token != REDACTED:
            raise EvidenceViolation(
                "VerifyEntitlementRequest.access_token must be [REDACTED]; "
                "wire credentials are scrubbed by from_dict"
            )

    @property
    def method(self) -> str:
        return "POST"

    @property
    def endpoint(self) -> str:
        return f"https://{VERIFY_ENTITLEMENT_HOST}/{self.app_id}/verify_entitlement"

    @classmethod
    def from_dict(cls, data: object) -> VerifyEntitlementRequest:
        context = "verify_entitlement_request"
        fields = check_fields(
            _mapping(data, context),
            frozenset({"app_id", "user_id", "access_token"}),
            context,
        )
        raw_app_id = required(fields, "app_id", context)
        raw_user_id = required(fields, "user_id", context)
        raw_token = required(fields, "access_token", context)
        if not isinstance(raw_app_id, str):
            raise MalformedInputError(f"{context}.app_id must be text")
        if not isinstance(raw_user_id, str):
            raise MalformedInputError(f"{context}.user_id must be text")
        if not isinstance(raw_token, str) or not raw_token.strip():
            raise MalformedInputError(f"{context}.access_token must be non-empty text")
        # The raw token is never stored, returned, or logged.
        del raw_token
        return cls(
            app_id=redact_text(raw_app_id),
            user_id=redact_text(raw_user_id),
            access_token=REDACTED,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "app_id": self.app_id,
            "user_id": self.user_id,
            "access_token": REDACTED,
        }
