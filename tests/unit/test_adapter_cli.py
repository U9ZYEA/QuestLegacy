from __future__ import annotations

import json
from pathlib import Path

import pytest

from questlegacy.cli.main import main
from questlegacy.protocols.redaction import has_sensitive


def test_adapters_catalog_markdown_and_json(capsys) -> None:
    assert main(["adapters"]) == 0
    md = capsys.readouterr().out
    assert "# Adapter Interfaces" in md
    assert "requirements for authorized integration testing" in md.lower()
    assert "mock-account-session" in md
    assert "IR-01" in md
    assert "Confirmed" not in md

    assert main(["adapters", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == "1"
    assert len(payload["interfaces"]) == 4
    assert len(payload["shipped_adapters"]) == 4
    assert all(
        adapter["kind"] == "mock"
        and adapter["network_access"] is False
        and adapter["credential_storage"] is False
        for adapter in payload["shipped_adapters"]
    )
    assert payload["integration_requirements"]
    assert not has_sensitive(json.dumps(payload))


def test_adapters_output_file(tmp_path: Path, capsys) -> None:
    target = tmp_path / "catalog.md"
    assert main(["adapters", "--format", "md", "-o", str(target)]) == 0
    assert capsys.readouterr().out == ""
    text = target.read_text(encoding="utf-8")
    assert "# Adapter Interfaces" in text
    assert "## Limitations" in text


def test_mock_probe_builtin_markdown_and_json(capsys) -> None:
    assert main(["mock-probe"]) == 0
    md = capsys.readouterr().out
    assert "# Mock Probe Report" in md
    assert "Synthetic: yes" in md
    assert "Provenance: `simulated`" in md
    assert "A-MOCK-001" in md
    assert "A-MOCK-002" in md
    assert "confirmed_working" not in md

    assert main(["mock-probe", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == "1"
    assert payload["scenario_id"] == "MOCK-V28-PROBE"
    assert payload["synthetic"] is True
    assert payload["provenance"] == "simulated"
    assert payload["session"]["state"] == "present"
    assert payload["session"]["provenance"] == "simulated"
    first, second = payload["applications"]
    assert first["platform_init"]["state"] == "initialized"
    assert first["entitlement"]["state"] == "entitled"
    assert first["entitlement"]["network_used"] is False
    assert first["library"]["state"] == "visible"
    assert first["backend_auth"]["state"] == "authenticated"
    assert second["platform_init"]["state"] == "unknown"
    assert second["entitlement"]["state"] == "unknown"
    assert second["library"]["state"] == "unknown"
    assert second["backend_auth"]["state"] == "unknown"
    assert "confirmed_working" not in json.dumps(payload)


def test_mock_probe_shipped_scenario_file(data_dir: Path, capsys) -> None:
    fixture = data_dir / "mock_scenarios" / "synthetic_v28_probe.json"
    assert main(["mock-probe"]) == 0
    builtin = capsys.readouterr().out
    assert main(["mock-probe", "--scenario", str(fixture)]) == 0
    from_file = capsys.readouterr().out
    assert from_file == builtin


def test_mock_probe_custom_scenario_and_output_file(tmp_path: Path, capsys) -> None:
    scenario = {
        "schema_version": "1",
        "scenario_id": "MOCK-CLI-001",
        "description": "Synthetic CLI scenario.",
        "synthetic": True,
        "firmware_id": "v28",
        "account_session": "absent",
        "applications": [
            {
                "app_id": "A-CLI-001",
                "package_name": "com.example.cli",
                "sdk_version": "v28",
                "init_state": "failed",
                "entitlement_state": "not_entitled",
                "mechanism": "server_s2s",
                "library_state": "hidden",
                "launcher": "third_party",
                "backend_auth_state": "unauthenticated",
            }
        ],
    }
    source = tmp_path / "scenario.json"
    source.write_text(json.dumps(scenario), encoding="utf-8")
    target = tmp_path / "probe.json"
    assert (
        main(
            [
                "mock-probe",
                "--scenario",
                str(source),
                "--format",
                "json",
                "-o",
                str(target),
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == ""
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["scenario_id"] == "MOCK-CLI-001"
    assert payload["session"]["state"] == "absent"
    entry = payload["applications"][0]
    assert entry["platform_init"]["state"] == "failed"
    assert entry["platform_init"]["message_error"] is True
    assert entry["entitlement"]["state"] == "not_entitled"
    assert entry["entitlement"]["mechanism"] == "server_s2s"
    assert entry["entitlement"]["network_used"] is False
    assert entry["library"]["state"] == "hidden"
    assert entry["library"]["launcher"] == "third_party"
    assert entry["backend_auth"]["state"] == "unauthenticated"


@pytest.mark.parametrize(
    "payload",
    [
        {"schema_version": "1", "synthetic": True},
        {
            "schema_version": "1",
            "scenario_id": "MOCK-BAD-001",
            "description": "Not synthetic.",
            "synthetic": False,
            "firmware_id": "v28",
            "applications": [],
        },
        {
            "schema_version": "2",
            "scenario_id": "MOCK-BAD-002",
            "description": "Wrong version.",
            "synthetic": True,
            "firmware_id": "v28",
            "applications": [],
        },
        {
            "schema_version": "1",
            "scenario_id": "MOCK-BAD-003",
            "description": "Credential material.",
            "synthetic": True,
            "firmware_id": "v28",
            "applications": [],
            "notes": "oc_www_at=planted_cookie",
        },
        {
            "schema_version": "1",
            "scenario_id": "MOCK-BAD-004",
            "description": "Unknown field.",
            "synthetic": True,
            "firmware_id": "v28",
            "applications": [],
            "access_token": "x",
        },
    ],
)
def test_mock_probe_rejects_malformed_scenario(
    payload: dict[str, object], tmp_path: Path, capsys
) -> None:
    source = tmp_path / "bad.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    assert main(["mock-probe", "--scenario", str(source)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err


def test_mock_probe_missing_and_invalid_json(tmp_path: Path, capsys) -> None:
    assert main(["mock-probe", "--scenario", str(tmp_path / "missing.json")]) == 2
    capsys.readouterr()
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{not json", encoding="utf-8")
    assert main(["mock-probe", "--scenario", str(invalid)]) == 2
    capsys.readouterr()


def test_mock_probe_rejects_bad_format() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["mock-probe", "--format", "xml"])
    assert exc.value.code == 2
