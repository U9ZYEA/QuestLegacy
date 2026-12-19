from __future__ import annotations

import pytest

from questlegacy.protocols.redaction import (
    REDACTED,
    has_sensitive,
    redact_text,
    redact_url,
    redact_value,
)


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("oc_www_at=SECRET_ONE_123", "SECRET_ONE_123"),
        ("access_token=SECRET_TWO_456&page=2", "SECRET_TWO_456"),
        ("refresh_token: SECRET_THREE_789", "SECRET_THREE_789"),
        ("DeviceKey=0123456789abcdef0123456789abcdef", "0123456789abcdef"),
        (
            'MetaProfileGenericAuthMap={"userID":"1","token":"SECRET_MAP_VALUE"}',
            "SECRET_MAP_VALUE",
        ),
        ('password="correct horse battery staple"', "correct horse"),
        ("Authorization: Bearer ABCDEFGHIJKLMNOP", "ABCDEFGHIJKLMNOP"),
        (
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEF123456",
            "eyJhbGciOiJIUzI1NiJ9",
        ),
        ("OC|1234567890|abcdefghijklmnopqrstuvwxyz", "OC|1234567890|abcdefghij"),
    ],
)
def test_credential_shapes_are_redacted(text: str, secret: str) -> None:
    redacted = redact_text(text)
    assert REDACTED in redacted
    assert secret not in redacted
    assert has_sensitive(text)


def test_keyed_assignment_keeps_key_and_separator() -> None:
    assert (
        redact_text("access_token=abc123&page=2") == f"access_token={REDACTED}&page=2"
    )
    assert redact_text("password: hunter2") == f"password: {REDACTED}"


def test_redaction_is_idempotent() -> None:
    once = redact_text("oc_www_at=SECRET123")
    assert redact_text(once) == once


@pytest.mark.parametrize(
    "text",
    [
        "https://graph.oculus.com/graphql",
        "a" * 64,
        "com.oculus.platform.Platform",
        "the token budget for this month",
        '{"page": 2}',
        "ovr_Entitlement_GetIsViewerEntitled",
        "",
    ],
)
def test_benign_strings_are_untouched(text: str) -> None:
    assert redact_text(text) == text
    assert not has_sensitive(text)


def test_redact_url_strips_userinfo_and_sensitive_params() -> None:
    result = redact_url(
        "https://user:pass@api.example.com/v1/items?access_token=SECRET123&page=2#ok"
    )
    assert "user" not in result
    assert "pass" not in result
    assert "SECRET123" not in result
    assert REDACTED in result
    assert "page=2" in result
    assert result.startswith("https://api.example.com/v1/items?")


def test_redact_url_scrubs_sensitive_fragment_and_value() -> None:
    result = redact_url(
        "https://api.example.com/v1?q=eyJhbGciOiJub25lIn0.eyJzdWIiOiIxIn0.c2lnbmF0dXJl"
    )
    assert "eyJhbGciOiJub25lIn0" not in result
    assert REDACTED in result


def test_redact_value_recurses_through_containers() -> None:
    payload = {
        "url": "https://example.org/?access_token=SECRET123",
        "list": ["oc_www_at=SECRET456", 5],
        "tuple": ("safe", "password=SECRET789"),
    }
    result = redact_value(payload)
    assert isinstance(result, dict)
    rendered = repr(result)
    assert "SECRET" not in rendered
    assert REDACTED in rendered
    assert result["list"][1] == 5


def test_redact_text_rejects_non_string() -> None:
    with pytest.raises(TypeError):
        redact_text(5)  # type: ignore[arg-type]


def test_redact_value_replaces_sensitive_keyed_values_wholesale() -> None:
    payload = {
        "access_token": "opaque-token-with-no-shape",
        "nested": {"password": {"value": "anything"}, "page": 2},
        "Token": "another-opaque-value",
        "MetaProfileGenericAuthMap": {"userID": "1", "token": "opaque"},
        "safe": "kept",
    }
    result = redact_value(payload)
    assert isinstance(result, dict)
    assert result["access_token"] == REDACTED
    assert result["nested"] == {"password": REDACTED, "page": 2}
    assert result["Token"] == REDACTED
    assert result["MetaProfileGenericAuthMap"] == REDACTED
    assert result["safe"] == "kept"
    assert "opaque" not in repr(result)


def test_redact_value_replaces_sensitive_keys_inside_lists() -> None:
    payload = [{"token": "opaque"}, {"note": "token=LEAK123"}]
    result = redact_value(payload)
    assert isinstance(result, list)
    assert result[0] == {"token": REDACTED}
    assert "LEAK123" not in repr(result)


def test_redact_text_strips_url_userinfo() -> None:
    result = redact_text("https://alice:supersecret@example.org/path?page=2")
    assert "alice" not in result
    assert "supersecret" not in result
    assert REDACTED in result
    assert result.endswith("example.org/path?page=2")
    assert has_sensitive("https://alice:supersecret@example.org/path")


def test_redact_url_redacts_token_query_key() -> None:
    result = redact_url("https://api.example.org/v1?token=opaque&page=2")
    assert "opaque" not in result
    assert "page=2" in result
    assert REDACTED in result
