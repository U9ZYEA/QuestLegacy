from __future__ import annotations

import json
from pathlib import Path

from questlegacy.cli.main import main
from questlegacy.protocols import REDACTED
from questlegacy.protocols.redaction import has_sensitive


def test_protocol_schemas_markdown_and_json(capsys) -> None:
    assert main(["protocol-schemas"]) == 0
    md = capsys.readouterr().out
    assert "# Protocol Schema Catalog" in md
    assert "verify_entitlement_request" in md
    assert "## Limitations" in md

    assert main(["protocol-schemas", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_catalog_version"] == "1"
    names = {schema["name"] for schema in payload["schemas"]}
    assert "entitlement_check_request" in names
    for schema in payload["schemas"]:
        assert schema["source_ids"]
        assert schema["confidence"] == "documented"
    assert payload["trace_format"]["schema_version"] == "1"
    assert payload["limitations"]


def test_sanitize_trace_shipped_fixture(data_dir: Path, capsys) -> None:
    fixture = data_dir / "protocol_traces" / "synthetic_entitlement_flow.json"
    assert main(["sanitize-trace", str(fixture)]) == 0
    md = capsys.readouterr().out
    assert "# Protocol Trace: TRACE-SYNTH-001" in md
    assert "Synthetic: yes" in md
    assert "ovrMessage_Entitlement_GetIsViewerEntitled" in md
    assert "access_token=[REDACTED]" in md

    assert main(["sanitize-trace", str(fixture), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["trace_id"] == "TRACE-SYNTH-001"
    assert payload["synthetic"] is True
    assert len(payload["events"]) == 6
    assert payload["events"][4]["payload"]["access_token"] == REDACTED


def test_sanitize_trace_shipped_user_and_error_fixture(data_dir: Path, capsys) -> None:
    fixture = data_dir / "protocol_traces" / "synthetic_user_and_error_flow.json"
    assert main(["sanitize-trace", str(fixture)]) == 0
    md = capsys.readouterr().out
    assert "# Protocol Trace: TRACE-SYNTH-002" in md
    assert "ovrMessage_User_GetLoggedInUser" in md
    assert "is_error=True" in md
    assert "device_session" in md

    assert main(["sanitize-trace", str(fixture), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["events"][1]["payload"]["is_error"] is False
    assert payload["events"][3]["payload"]["is_error"] is True
    assert payload["events"][0]["layer"] == "device_session"


def test_sanitize_trace_scrubs_secrets_before_report(tmp_path: Path, capsys) -> None:
    token = "opaque_access_token_LEAK_ME_123"
    cookie = "SECRET_COOKIE_LEAK_456"
    trace_path = tmp_path / "trace.json"
    trace_path.write_text(
        json.dumps(
            {
                "schema_version": "1",
                "trace_id": "TRACE-CLI-001",
                "source_id": "S-12",
                "confidence": "documented",
                "synthetic": True,
                "notes": f"oc_www_at={cookie}",
                "events": [
                    {
                        "seq": 1,
                        "direction": "request",
                        "operation": "verify_entitlement",
                        "payload": {
                            "app_id": "1234567890",
                            "user_id": f"user-oc_www_at={cookie}",
                            "access_token": token,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    for fmt in ("md", "json"):
        assert main(["sanitize-trace", str(trace_path), "--format", fmt]) == 0
        out = capsys.readouterr().out
        assert token not in out
        assert cookie not in out
        assert REDACTED in out
        assert not has_sensitive(out)


def test_sanitize_trace_writes_output_file(tmp_path: Path, capsys) -> None:
    source = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "protocol_traces"
        / "synthetic_entitlement_flow.json"
    )
    output = tmp_path / "trace-report.json"
    assert (
        main(
            [
                "sanitize-trace",
                str(source),
                "--format",
                "json",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == ""
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["trace_id"] == "TRACE-SYNTH-001"


def test_sanitize_trace_error_exit_codes(tmp_path: Path, capsys) -> None:
    assert main(["sanitize-trace", str(tmp_path / "missing.json")]) == 2
    assert "cannot stat" in capsys.readouterr().err

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    assert main(["sanitize-trace", str(bad_json)]) == 2
    assert "invalid JSON" in capsys.readouterr().err

    unsupported = tmp_path / "unsupported.json"
    unsupported.write_text(
        json.dumps(
            {
                "schema_version": "2",
                "trace_id": "T-1",
                "source_id": "S-12",
                "confidence": "documented",
                "synthetic": True,
                "events": [
                    {
                        "seq": 1,
                        "direction": "request",
                        "operation": "entitlement_get_is_viewer_entitled",
                        "payload": {},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert main(["sanitize-trace", str(unsupported)]) == 3
    assert "unsupported schema_version" in capsys.readouterr().err

    unknown = tmp_path / "unknown.json"
    unknown.write_text(
        json.dumps(
            {
                "schema_version": "1",
                "trace_id": "T-1",
                "source_id": "S-12",
                "confidence": "documented",
                "synthetic": True,
                "events": [],
                "extra": "nope",
            }
        ),
        encoding="utf-8",
    )
    assert main(["sanitize-trace", str(unknown)]) == 2
    assert "unknown field" in capsys.readouterr().err
