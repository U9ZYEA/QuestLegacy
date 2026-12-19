from __future__ import annotations

from pathlib import Path

import pytest

from questlegacy.database.seed import load_seed_data
from questlegacy.errors import EvidenceViolation, MalformedInputError
from questlegacy.protocols import (
    REDACTED,
    SCHEMAS,
    TRACE_FORMAT,
    EntitlementCheckRequest,
    MessageType,
    PlatformInitializeRequest,
    PlatformMessage,
    UserGetLoggedInUserRequest,
    VerifyEntitlementRequest,
    VerifyEntitlementResponse,
    layer_for_message_type,
    parse_message_type,
    render_schema_catalog_json,
    render_schema_catalog_markdown,
)
from questlegacy.protocols.report import _iter_strings
from questlegacy.protocols.schemas import PROTOCOL_LIMITATIONS


def test_platform_initialize_request_roundtrip() -> None:
    request = PlatformInitializeRequest.from_dict({"app_id": "1234567890"})
    assert request.app_id == "1234567890"
    assert request.to_dict() == {"app_id": "1234567890"}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"app_id": "1234567890", "extra": 1},
        {"app_id": 123},
        {"app_id": "bad id with spaces"},
    ],
)
def test_platform_initialize_request_rejects_bad_input(payload: dict) -> None:
    with pytest.raises((MalformedInputError, EvidenceViolation)):
        PlatformInitializeRequest.from_dict(payload)


def test_entitlement_check_request_accepts_only_empty_object() -> None:
    assert EntitlementCheckRequest.from_dict({}).to_dict() == {}
    with pytest.raises(MalformedInputError, match="unknown field"):
        EntitlementCheckRequest.from_dict({"user_id": "1"})


def test_user_get_logged_in_user_request_accepts_only_empty_object() -> None:
    assert UserGetLoggedInUserRequest.from_dict({}).to_dict() == {}
    with pytest.raises(MalformedInputError, match="unknown field"):
        UserGetLoggedInUserRequest.from_dict({"user_id": "1"})


def test_verify_entitlement_request_scrubs_access_token_at_ingest() -> None:
    secret = "opaque-Token-No-Pattern-SEKRET-42"
    request = VerifyEntitlementRequest.from_dict(
        {
            "app_id": "1234567890",
            "user_id": "1000000001",
            "access_token": secret,
        }
    )
    assert request.access_token == REDACTED
    assert request.to_dict()["access_token"] == REDACTED
    assert secret not in repr(request)
    assert secret not in repr(request.to_dict())
    assert request.method == "POST"
    assert request.endpoint == (
        "https://graph.oculus.com/1234567890/verify_entitlement"
    )


def test_verify_entitlement_request_direct_init_rejects_raw_token() -> None:
    with pytest.raises(EvidenceViolation, match=r"\[REDACTED\]"):
        VerifyEntitlementRequest(
            app_id="1234567890",
            user_id="1000000001",
            access_token="raw-token-value",
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"app_id": "123", "user_id": "456"},
        {"app_id": "123", "user_id": "456", "access_token": ""},
        {"app_id": "123", "user_id": "456", "access_token": 7},
        {"app_id": "123", "user_id": "456", "access_token": "x", "extra": 1},
    ],
)
def test_verify_entitlement_request_rejects_bad_input(payload: dict) -> None:
    with pytest.raises((MalformedInputError, EvidenceViolation)):
        VerifyEntitlementRequest.from_dict(payload)


def test_verify_entitlement_request_redacts_credential_in_user_id() -> None:
    request = VerifyEntitlementRequest.from_dict(
        {
            "app_id": "1234567890",
            "user_id": "oc_www_at=SECRET123",
            "access_token": "x",
        }
    )
    assert "SECRET123" not in request.user_id
    assert REDACTED in request.user_id


def test_platform_message_roundtrip_and_properties() -> None:
    message = PlatformMessage.from_dict(
        {
            "message_type": "ovrMessage_Entitlement_GetIsViewerEntitled",
            "is_error": False,
            "request_id": 3,
        }
    )
    assert message.message_type is MessageType.ENTITLEMENT_GET_IS_VIEWER_ENTITLED
    assert message.is_error is False
    assert message.is_success is True
    assert message.request_id == 3
    assert message.layer is not None
    assert message.layer.value == "entitlement"
    assert message.to_dict() == {
        "message_type": "ovrMessage_Entitlement_GetIsViewerEntitled",
        "is_error": False,
        "request_id": 3,
    }


def test_platform_message_unknown_type_is_allowed_without_layer() -> None:
    message = PlatformMessage(
        message_type=MessageType.UNKNOWN,
        is_error=True,
    )
    assert message.layer is None
    assert message.is_success is False


@pytest.mark.parametrize(
    "payload",
    [
        {"message_type": "ovrMessage_Not_Real", "is_error": False},
        {"message_type": "ovrMessage_Entitlement_GetIsViewerEntitled", "is_error": 0},
        {
            "message_type": "ovrMessage_Entitlement_GetIsViewerEntitled",
            "is_error": False,
            "request_id": True,
        },
        {
            "message_type": "ovrMessage_Entitlement_GetIsViewerEntitled",
            "is_error": False,
            "request_id": -1,
        },
        {
            "message_type": "ovrMessage_Entitlement_GetIsViewerEntitled",
            "is_error": False,
            "payload": {},
        },
    ],
)
def test_platform_message_rejects_bad_input(payload: dict) -> None:
    with pytest.raises((MalformedInputError, EvidenceViolation)):
        PlatformMessage.from_dict(payload)


def test_parse_message_type_rejects_undocumented_symbol() -> None:
    with pytest.raises(EvidenceViolation, match="not a documented message type"):
        parse_message_type("ovrMessage_Made_Up", "message_type")


def test_documented_message_type_layer_mapping() -> None:
    assert (
        layer_for_message_type(
            MessageType.PLATFORM_INITIALIZE_ANDROID_ASYNCHRONOUS
        ).value
        == "platform_init"
    )
    assert (
        layer_for_message_type(MessageType.ENTITLEMENT_GET_IS_VIEWER_ENTITLED).value
        == "entitlement"
    )
    assert (
        layer_for_message_type(MessageType.USER_GET_LOGGED_IN_USER).value
        == "device_session"
    )
    assert layer_for_message_type(MessageType.UNKNOWN) is None


def test_verify_entitlement_response_roundtrip() -> None:
    response = VerifyEntitlementResponse.from_dict(
        {"success": True, "grant_time": 1700000000}
    )
    assert response.success is True
    assert response.grant_time == 1700000000
    assert response.to_dict() == {"success": True, "grant_time": 1700000000}

    minimal = VerifyEntitlementResponse.from_dict({"success": False})
    assert minimal.grant_time is None
    assert minimal.to_dict() == {"success": False, "grant_time": None}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"success": 1},
        {"success": True, "grant_time": -5},
        {"success": True, "grant_time": True},
        {"success": True, "grant_time": "1700000000"},
        {"success": True, "grant_time": 1, "extra": "x"},
    ],
)
def test_verify_entitlement_response_rejects_bad_input(payload: dict) -> None:
    with pytest.raises((MalformedInputError, EvidenceViolation)):
        VerifyEntitlementResponse.from_dict(payload)


def test_schema_catalog_rows_have_registered_sources_and_confidence(
    data_dir: Path,
) -> None:
    seed = load_seed_data(data_dir)
    source_ids = {source.id for source in seed.sources}
    assert SCHEMAS
    for schema in SCHEMAS:
        assert schema.source_ids
        assert set(schema.source_ids) <= source_ids
        assert schema.confidence.value == "documented"
        assert schema.wire
        assert schema.notes


def test_schema_catalog_json_and_markdown_are_deterministic() -> None:
    json_once = render_schema_catalog_json()
    assert json_once == render_schema_catalog_json()
    assert "credential" not in json_once.lower() or "redaction" in json_once.lower()
    md_once = render_schema_catalog_markdown()
    assert md_once == render_schema_catalog_markdown()
    assert "# Protocol Schema Catalog" in md_once
    assert "verify_entitlement_request" in md_once
    assert "## Limitations" in md_once


def test_schema_catalog_values_cover_all_documented_shapes() -> None:
    names = {schema.name for schema in SCHEMAS}
    assert names == {
        "platform_initialize_request",
        "platform_initialize_response",
        "entitlement_check_request",
        "entitlement_check_response",
        "user_get_logged_in_user_request",
        "user_get_logged_in_user_response",
        "verify_entitlement_request",
        "verify_entitlement_response",
    }
    assert TRACE_FORMAT["schema_version"] == "1"
    assert PROTOCOL_LIMITATIONS


def test_schema_catalog_output_contains_no_credential_shapes() -> None:
    from questlegacy.protocols.redaction import has_sensitive

    for text in (render_schema_catalog_json(), render_schema_catalog_markdown()):
        assert not any(has_sensitive(item) for item in _iter_strings(text))
