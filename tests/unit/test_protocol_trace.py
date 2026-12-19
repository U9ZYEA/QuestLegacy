from __future__ import annotations

import json
from pathlib import Path

import pytest

from questlegacy.errors import EvidenceViolation, MalformedInputError, UnsupportedError
from questlegacy.protocols import (
    MAX_TRACE_EVENTS,
    REDACTED,
    Direction,
    MessageType,
    Operation,
    TraceEvent,
    load_trace,
    parse_trace,
    render_trace_json,
    render_trace_markdown,
)
from questlegacy.protocols import report as protocol_report
from questlegacy.protocols.redaction import has_sensitive
from questlegacy.protocols.request_models import (
    EntitlementCheckRequest,
    UserGetLoggedInUserRequest,
    VerifyEntitlementRequest,
)
from questlegacy.protocols.response_models import PlatformMessage


def _base_trace(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": "1",
        "trace_id": "TRACE-TEST-001",
        "source_id": "S-12",
        "confidence": "documented",
        "synthetic": True,
        "notes": "synthetic",
        "events": [
            {
                "seq": 1,
                "direction": "request",
                "operation": "platform_initialize_android",
                "payload": {"app_id": "1234567890"},
            },
            {
                "seq": 2,
                "direction": "response",
                "operation": "platform_message",
                "payload": {
                    "message_type": "ovrMessage_PlatformInitializeAndroidAsynchronous",
                    "is_error": False,
                    "request_id": 1,
                },
            },
        ],
    }
    payload.update(overrides)
    return payload


def test_shipped_synthetic_trace_parses(data_dir: Path) -> None:
    trace = load_trace(data_dir / "protocol_traces" / "synthetic_entitlement_flow.json")
    assert trace.trace_id == "TRACE-SYNTH-001"
    assert trace.source_id == "S-12"
    assert trace.synthetic is True
    assert len(trace.events) == 6
    assert [event.seq for event in trace.events] == [1, 2, 3, 4, 5, 6]
    assert trace.events[0].layer is not None
    assert trace.events[0].layer.value == "platform_init"
    verify = trace.events[4].payload
    assert isinstance(verify, VerifyEntitlementRequest)
    assert verify.access_token == REDACTED


def test_shipped_synthetic_user_and_error_trace(data_dir: Path) -> None:
    trace = load_trace(
        data_dir / "protocol_traces" / "synthetic_user_and_error_flow.json"
    )
    assert trace.trace_id == "TRACE-SYNTH-002"
    assert trace.source_id == "S-13"
    assert trace.synthetic is True
    assert len(trace.events) == 4
    request = trace.events[0]
    assert request.operation is Operation.USER_GET_LOGGED_IN_USER
    assert isinstance(request.payload, UserGetLoggedInUserRequest)
    assert request.layer is not None
    assert request.layer.value == "device_session"
    success = trace.events[1].payload
    assert isinstance(success, PlatformMessage)
    assert success.message_type is MessageType.USER_GET_LOGGED_IN_USER
    assert success.is_error is False
    assert success.is_success is True
    assert success.layer is not None
    assert success.layer.value == "device_session"
    error = trace.events[3].payload
    assert isinstance(error, PlatformMessage)
    assert error.message_type is MessageType.USER_GET_LOGGED_IN_USER
    assert error.is_error is True
    assert error.is_success is False
    assert error.request_id == 2


def test_trace_roundtrip_via_json() -> None:
    trace = parse_trace(_base_trace())
    second = parse_trace(trace.to_dict())
    assert second == trace
    assert second.to_dict() == trace.to_dict()


def test_trace_rejects_unsupported_schema_version() -> None:
    with pytest.raises(UnsupportedError, match="schema_version"):
        parse_trace(_base_trace(schema_version="2"))


@pytest.mark.parametrize("version", [None, 1])
def test_trace_rejects_non_string_schema_version(version: object) -> None:
    with pytest.raises(MalformedInputError, match="schema_version"):
        parse_trace(_base_trace(schema_version=version))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("trace_id", "bad id"),
        ("source_id", "bad source id"),
        ("confidence", "hypothesis"),
        ("confidence", "unverified"),
        ("confidence", "certain"),
        ("synthetic", "true"),
        ("events", []),
        ("events", "not-a-list"),
    ],
)
def test_trace_rejects_invalid_top_level(field: str, value: object) -> None:
    with pytest.raises((MalformedInputError, EvidenceViolation)):
        parse_trace(_base_trace(**{field: value}))


def test_trace_rejects_unknown_top_level_field() -> None:
    with pytest.raises(MalformedInputError, match="unknown field"):
        parse_trace(_base_trace(extra="nope"))


def test_trace_rejects_too_many_events() -> None:
    events = [
        {
            "seq": index + 1,
            "direction": "request",
            "operation": "entitlement_get_is_viewer_entitled",
            "payload": {},
        }
        for index in range(MAX_TRACE_EVENTS + 1)
    ]
    with pytest.raises(EvidenceViolation, match="exceeds limit"):
        parse_trace(_base_trace(events=events))


def test_trace_rejects_non_increasing_sequence() -> None:
    events = [
        {
            "seq": 2,
            "direction": "request",
            "operation": "entitlement_get_is_viewer_entitled",
            "payload": {},
        },
        {
            "seq": 2,
            "direction": "request",
            "operation": "entitlement_get_is_viewer_entitled",
            "payload": {},
        },
    ]
    with pytest.raises(EvidenceViolation, match="strictly increasing"):
        parse_trace(_base_trace(events=events))


def test_trace_rejects_mismatched_pairing_and_payload_type() -> None:
    with pytest.raises(EvidenceViolation, match="unsupported event pairing"):
        parse_trace(
            _base_trace(
                events=[
                    {
                        "seq": 1,
                        "direction": "request",
                        "operation": "platform_message",
                        "payload": {},
                    }
                ]
            )
        )

    with pytest.raises(EvidenceViolation):
        TraceEvent(
            seq=1,
            direction=Direction.REQUEST,
            operation=Operation.PLATFORM_INITIALIZE_ANDROID,
            payload=EntitlementCheckRequest(),
        )


def test_trace_event_rejects_unknown_fields() -> None:
    with pytest.raises(MalformedInputError, match="unknown field"):
        parse_trace(
            _base_trace(
                events=[
                    {
                        "seq": 1,
                        "direction": "request",
                        "operation": "entitlement_get_is_viewer_entitled",
                        "payload": {},
                        "extra": "x",
                    }
                ]
            )
        )


def test_trace_scrubs_secrets_everywhere_at_ingest(tmp_path: Path) -> None:
    secret_opaque = "opaque_access_token_SECRET_9001"
    secret_cookie = "SECRET_COOKIE_9002"
    trace_data = {
        "schema_version": "1",
        "trace_id": "TRACE-SANITIZE-001",
        "source_id": "S-12",
        "confidence": "documented",
        "synthetic": True,
        "notes": f"notes carry oc_www_at={secret_cookie} and should scrub",
        "events": [
            {
                "seq": 1,
                "direction": "request",
                "operation": "platform_initialize_android",
                "payload": {"app_id": "1234567890"},
            },
            {
                "seq": 2,
                "direction": "response",
                "operation": "platform_message",
                "payload": {
                    "message_type": "ovrMessage_PlatformInitializeAndroidAsynchronous",
                    "is_error": False,
                    "request_id": 1,
                },
            },
            {
                "seq": 3,
                "direction": "request",
                "operation": "verify_entitlement",
                "payload": {
                    "app_id": "1234567890",
                    "user_id": f"oc_www_at={secret_cookie}",
                    "access_token": secret_opaque,
                },
            },
            {
                "seq": 4,
                "direction": "response",
                "operation": "verify_entitlement",
                "payload": {"success": True, "grant_time": 1700000000},
            },
        ],
    }
    trace = parse_trace(trace_data)
    assert trace.notes is not None
    assert secret_cookie not in trace.notes
    assert "oc_www_at" in trace.notes
    verify = trace.events[2].payload
    assert isinstance(verify, VerifyEntitlementRequest)
    assert verify.access_token == REDACTED
    assert secret_cookie not in verify.user_id
    for rendered in (render_trace_json(trace), render_trace_markdown(trace)):
        assert secret_opaque not in rendered
        assert secret_cookie not in rendered
        assert not has_sensitive(rendered)


def test_trace_renderers_are_deterministic_and_well_formed() -> None:
    trace = load_trace(
        Path(__file__).resolve().parents[2]
        / "data"
        / "protocol_traces"
        / "synthetic_entitlement_flow.json"
    )
    json_once = render_trace_json(trace)
    assert json_once == render_trace_json(trace)
    payload = json.loads(json_once)
    assert payload["trace_id"] == "TRACE-SYNTH-001"
    assert payload["events"][4]["layer"] == "entitlement"
    assert payload["events"][4]["payload"]["access_token"] == REDACTED
    assert payload["events"][4]["payload"]["app_id"] == "1234567890"

    md_once = render_trace_markdown(trace)
    assert md_once == render_trace_markdown(trace)
    assert "# Protocol Trace: TRACE-SYNTH-001" in md_once
    assert "## Events" in md_once
    assert "## Payloads" in md_once
    assert "## Limitations" in md_once
    assert "```json" in md_once


def test_report_safety_gate_refuses_credential_shape(monkeypatch) -> None:
    trace = parse_trace(_base_trace())
    # Simulate a regression that lets a credential-shaped string into a stored field.
    object.__setattr__(trace, "notes", "oc_www_at=LEAK_THIS_VALUE")
    # Disable the redaction pass to prove the assertion itself blocks emission.
    monkeypatch.setattr(protocol_report, "redact_value", lambda value: value)
    with pytest.raises(EvidenceViolation, match="survived redaction"):
        render_trace_json(trace)
    with pytest.raises(EvidenceViolation, match="survived"):
        render_trace_markdown(trace)


def test_load_trace_handles_missing_invalid_and_oversized_files(
    tmp_path: Path,
) -> None:
    with pytest.raises(MalformedInputError, match="cannot stat"):
        load_trace(tmp_path / "missing.json")

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(MalformedInputError, match="invalid JSON"):
        load_trace(bad)

    oversized = tmp_path / "oversized.json"
    oversized.write_text("x" * 2_000_001, encoding="utf-8")
    with pytest.raises(MalformedInputError, match="exceeds"):
        load_trace(oversized)


def test_operation_and_message_type_values_are_documented() -> None:
    trace = parse_trace(_base_trace())
    event = trace.events[1]
    assert event.operation is Operation.PLATFORM_MESSAGE
    assert isinstance(event.payload, PlatformMessage)
    assert (
        event.payload.message_type
        is MessageType.PLATFORM_INITIALIZE_ANDROID_ASYNCHRONOUS
    )
    assert trace.to_dict()["events"][1]["payload"]["message_type"] == (
        "ovrMessage_PlatformInitializeAndroidAsynchronous"
    )
