from __future__ import annotations

import json
from pathlib import Path

from questlegacy.cli.main import main
from questlegacy.testing.synthetic import build_synthetic_apk


def _write_synthetic_apk(tmp_path: Path) -> Path:
    path = tmp_path / "synthetic_game.apk"
    path.write_bytes(build_synthetic_apk())
    return path


def test_sdk_usage_json(tmp_path: Path, data_dir: Path, capsys) -> None:
    apk = _write_synthetic_apk(tmp_path)
    assert (
        main(["sdk-usage", str(apk), "--data", str(data_dir), "--format", "json"]) == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == "1"
    assert payload["package"] == "com.example.synthetic.game"
    assert payload["registry_version"] == "sdk-registry-2026-12-18"
    assert payload["counts"]["matched_entries"] == 3
    assert payload["counts"]["unregistered_symbols"] == 1
    matched_ids = {row["id"] for row in payload["matched_entries"]}
    assert matched_ids == {
        "API-DOC-ENTITLEMENT-GET",
        "API-DOC-INIT-ANDROID-ASYNC",
        "API-DOC-USER-GETLOGGEDIN",
    }
    assert payload["limitations"]


def test_sdk_usage_markdown_default_and_output_file(
    tmp_path: Path, data_dir: Path, capsys
) -> None:
    apk = _write_synthetic_apk(tmp_path)
    assert main(["sdk-usage", str(apk), "--data", str(data_dir)]) == 0
    out = capsys.readouterr().out
    assert "# SDK Usage Evidence: synthetic_game.apk" in out
    assert "## Matched documented API entries" in out
    assert "ovr_PlatformInitializeAndroidAsynchronous" in out
    assert "## Unobserved documented API entries" in out
    assert "## Unregistered SDK-family symbols" in out
    assert "ovr_PlatformInitializeLegacy" in out
    assert "## Limitations" in out

    target = tmp_path / "usage.md"
    assert (
        main(
            [
                "sdk-usage",
                str(apk),
                "--data",
                str(data_dir),
                "-o",
                str(target),
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == ""
    assert target.read_text(encoding="utf-8") == out


def test_sdk_usage_empty_data_dir_reports_unregistered(tmp_path: Path, capsys) -> None:
    apk = _write_synthetic_apk(tmp_path)
    empty = tmp_path / "empty-data"
    empty.mkdir()
    assert main(["sdk-usage", str(apk), "--data", str(empty), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["registry_version"] == "unversioned"
    assert payload["matched_entries"] == []
    assert payload["counts"]["unregistered_symbols"] == 4


def test_sdk_usage_missing_or_malformed_apk_exits_2(
    tmp_path: Path, data_dir: Path, capsys
) -> None:
    missing = tmp_path / "missing.apk"
    assert main(["sdk-usage", str(missing), "--data", str(data_dir)]) == 2
    assert "APK not found" in capsys.readouterr().err

    broken = tmp_path / "broken.apk"
    broken.write_bytes(b"not a zip archive")
    assert main(["sdk-usage", str(broken), "--data", str(data_dir)]) == 2
    assert "not a readable zip/APK" in capsys.readouterr().err
