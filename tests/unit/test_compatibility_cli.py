from __future__ import annotations

import json
import shutil
from pathlib import Path

from questlegacy.cli.main import main

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _data_with_apps(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    shutil.copytree(
        DATA_DIR, data, ignore=shutil.ignore_patterns("*.db", "__pycache__")
    )
    applications = data / "applications"
    applications.mkdir(parents=True, exist_ok=True)
    (applications / "a_test_1.json").write_text(
        json.dumps(
            {
                "id": "A-TEST-1",
                "package_name": "com.example.test.game",
                "name": "Synthetic Test Game",
                "sdk_family": "Platform SDK",
                "sdk_version": "v28",
                "min_sdk": 29,
                "target_sdk": 29,
                "source_id": "S-17",
                "confidence": "documented",
            }
        ),
        encoding="utf-8",
    )
    (applications / "a_test_2.json").write_text(
        json.dumps(
            {
                "id": "A-TEST-2",
                "package_name": "com.example.test.v51",
                "sdk_family": "Platform SDK",
                "sdk_version": "v51",
                "source_id": "S-17",
                "confidence": "documented",
            }
        ),
        encoding="utf-8",
    )
    return data


def test_compatibility_json_reports_seed_matrix_and_diagnostics(
    data_dir: Path, capsys
) -> None:
    assert main(["compatibility", "--data", str(data_dir), "--format", "json"]) == 0
    first = capsys.readouterr().out
    payload = json.loads(first)
    assert payload["schema_version"] == "1"
    firmware_rows = payload["firmware_matrix"]["rows"]
    assert len(firmware_rows) == 1
    row = firmware_rows[0]
    assert row["firmware_id"] == "v28"
    assert len(row["components"]) == 8
    components = {component["component"]: component for component in row["components"]}
    assert components["android_framework"]["presence"] == "present"
    assert components["oculus_runtime"]["presence"] == "present"
    assert components["platform_service"]["presence"] == "unknown"
    cells = {cell["layer"]: cell for cell in row["cells"]}
    assert cells["system"]["status"] == "not_tested"
    assert cells["entitlement"]["status"] == "not_tested"
    assert cells["app_backend"]["status"] == "unknown"
    assert cells["store_ui"]["status"] == "unknown"
    assert all(cell["status"] != "confirmed_working" for cell in row["cells"])
    paths = {entry["path"]: entry for entry in row["launch_paths"]}
    assert paths["direct_launch"]["status"] == "unknown"
    assert paths["library_launcher"]["status"] == "unknown"

    codes = {diagnostic["code"] for diagnostic in row["diagnostics"]}
    assert {
        "component_unknown",
        "observation_not_tested",
        "claim_scope_insufficient",
        "unknown_propagation",
        "store_ui_account_dependency",
    } <= codes

    application_payload = payload["application_matrix"]
    assert application_payload["rows"] == []
    assert [
        diagnostic["code"] for diagnostic in application_payload["diagnostics"]
    ] == ["no_applications_registered"]

    assert main(["compatibility", "--data", str(data_dir), "--format", "json"]) == 0
    assert capsys.readouterr().out == first


def test_compatibility_markdown_and_output_file(
    data_dir: Path, tmp_path, capsys
) -> None:
    assert main(["compatibility", "--data", str(data_dir), "--format", "md"]) == 0
    first = capsys.readouterr().out
    assert first.startswith("# Compatibility Matrices")
    assert "## Limitations" in first
    assert "## Firmware × layer matrix" in first
    assert "## Firmware component model" in first
    assert "## Firmware × application × layer matrix" in first
    assert "## Diagnostics" in first
    assert "Platform Service" in first
    assert "component_unknown" in first
    assert "unknown_propagation" in first
    assert "store_ui_account_dependency" in first
    assert "no_applications_registered" in first
    assert "meta-less" in first
    assert "SDK v51" in first

    assert main(["compatibility", "--data", str(data_dir), "--format", "md"]) == 0
    assert capsys.readouterr().out == first

    output = tmp_path / "compat.md"
    assert (
        main(
            [
                "compatibility",
                "--data",
                str(data_dir),
                "--format",
                "md",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == ""
    assert output.read_text(encoding="utf-8") == first


def test_compatibility_unknown_firmware_and_app_exit_3(data_dir: Path, capsys) -> None:
    assert main(["compatibility", "--data", str(data_dir), "--firmware", "v99"]) == 3
    assert "unknown firmware profile" in capsys.readouterr().err

    assert main(["compatibility", "--data", str(data_dir), "--app", "A-404"]) == 3
    assert "unknown application" in capsys.readouterr().err


def test_compatibility_filters_and_application_seed_loading(
    tmp_path: Path, capsys
) -> None:
    data = _data_with_apps(tmp_path)
    assert main(["validate-data", "--data", str(data)]) == 0
    out = capsys.readouterr().out
    assert out.strip().endswith("0 applications") is False
    assert out.strip().endswith("2 applications")

    assert main(["compatibility", "--data", str(data), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    app_rows = payload["application_matrix"]["rows"]
    assert [(row["firmware_id"], row["application_id"]) for row in app_rows] == [
        ("v28", "A-TEST-1"),
        ("v28", "A-TEST-2"),
    ]
    by_app = {row["application_id"]: row for row in app_rows}
    assert by_app["A-TEST-1"]["in_scope"] is True
    assert by_app["A-TEST-1"]["package_name"] == "com.example.test.game"
    assert by_app["A-TEST-2"]["in_scope"] is False
    assert all(cell["status"] == "unknown" for cell in by_app["A-TEST-2"]["cells"])
    assert any(
        diagnostic["code"] == "sdk_v51_excluded"
        for diagnostic in by_app["A-TEST-2"]["diagnostics"]
    )
    assert any(
        diagnostic["code"] == "store_ui_account_dependency"
        for diagnostic in by_app["A-TEST-1"]["diagnostics"]
    )

    assert (
        main(
            [
                "compatibility",
                "--data",
                str(data),
                "--app",
                "com.example.test.game",
                "--format",
                "json",
            ]
        )
        == 0
    )
    filtered = json.loads(capsys.readouterr().out)
    assert [
        row["application_id"] for row in filtered["application_matrix"]["rows"]
    ] == ["A-TEST-1"]

    assert (
        main(
            [
                "compatibility",
                "--data",
                str(data),
                "--app",
                "A-TEST-2",
                "--firmware",
                "28",
                "--format",
                "md",
            ]
        )
        == 0
    )
    md = capsys.readouterr().out
    assert "A-TEST-2" in md
    assert "A-TEST-1" not in md
    assert "Exclusion:" in md
    assert "sdk_v51_excluded" in md

    assert (
        main(
            [
                "compatibility",
                "--data",
                str(data),
                "--app",
                "missing-app",
            ]
        )
        == 3
    )
    assert "unknown application" in capsys.readouterr().err


def test_firmware_command_includes_component_model(data_dir: Path, capsys) -> None:
    assert main(["firmware", "v28", "--data", str(data_dir), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["component_model"]) == 8
    by_component = {row["component"]: row for row in payload["component_model"]}
    assert by_component["android_framework"]["presence"] == "present"
    assert by_component["platform_service"]["presence"] == "unknown"
    assert len(payload["component_diagnostics"]) == 6
    assert all(
        diagnostic["code"] == "component_unknown"
        for diagnostic in payload["component_diagnostics"]
    )
    assert {row["component"] for row in payload["components"]} == {
        "Mobile SDK",
        "Oculus Integration for Unity",
        "OVRPlugin",
        "Platform SDK",
    }

    assert main(["firmware", "v28", "--data", str(data_dir)]) == 0
    md = capsys.readouterr().out
    assert "# Firmware Profile: v28" in md
    assert "## Firmware component model" in md
    assert "Platform Service" in md
    assert "## Component diagnostics" in md
    assert "component_unknown" in md
