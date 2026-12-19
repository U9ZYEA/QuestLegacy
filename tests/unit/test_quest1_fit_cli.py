from __future__ import annotations

import json
from pathlib import Path

from questlegacy.cli.main import main
from questlegacy.testing.synthetic import (
    build_dex,
    build_elf,
    build_manifest,
    build_zip,
)


def _write_apk(tmp_path: Path, *, min_sdk: int = 29) -> Path:
    manifest = build_manifest(
        package="com.example.synthetic.newer",
        min_sdk=min_sdk,
        target_sdk=min_sdk,
        meta_data={"com.oculus.supportedDevices": "quest|quest2"},
    )
    path = tmp_path / "newer.apk"
    path.write_bytes(
        build_zip(
            [
                ("AndroidManifest.xml", manifest),
                ("classes.dex", build_dex(["https://api.example.com/v1"])),
                (
                    "lib/arm64-v8a/libgame.so",
                    build_elf(soname="libgame.so"),
                ),
            ]
        )
    )
    return path


def test_quest1_fit_json(tmp_path: Path, capsys) -> None:
    apk = _write_apk(tmp_path)
    assert (
        main(["quest1-fit", str(apk), "--sdk-version", "28.0", "--format", "json"]) == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == "1"
    assert payload["package"] == "com.example.synthetic.newer"
    assert payload["overall"] == "no_static_blocker"
    assert payload["sdk_major"] == 28
    checks = {check["id"]: check for check in payload["checks"]}
    assert checks["min_sdk"]["status"] == "pass"
    assert checks["native_abi"]["status"] == "pass"
    assert checks["sdk_major"]["status"] == "pass"
    assert checks["declared_devices"]["status"] == "pass"
    assert payload["server_families"]


def test_quest1_fit_markdown_default_and_output_file(tmp_path: Path, capsys) -> None:
    apk = _write_apk(tmp_path)
    assert main(["quest1-fit", str(apk), "--sdk-version", "28.0"]) == 0
    out = capsys.readouterr().out
    assert "# Quest 1 Fit Triage: newer.apk" in out
    assert "## Checks" in out
    assert "## Server surface" in out
    assert "## Limitations" in out
    assert "No connection" in out

    target = tmp_path / "fit.md"
    assert (
        main(
            [
                "quest1-fit",
                str(apk),
                "--sdk-version",
                "28.0",
                "-o",
                str(target),
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == ""
    assert target.read_text(encoding="utf-8") == out


def test_quest1_fit_v51_blocks(tmp_path: Path, capsys) -> None:
    apk = _write_apk(tmp_path)
    assert (
        main(["quest1-fit", str(apk), "--sdk-version", "51.0", "--format", "json"]) == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["overall"] == "blocked"
    checks = {check["id"]: check for check in payload["checks"]}
    assert checks["sdk_major"]["status"] == "blocked"


def test_quest1_fit_min_sdk_blocks(tmp_path: Path, capsys) -> None:
    apk = _write_apk(tmp_path, min_sdk=30)
    assert (
        main(["quest1-fit", str(apk), "--sdk-version", "28.0", "--format", "json"]) == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["overall"] == "blocked"
    checks = {check["id"]: check for check in payload["checks"]}
    assert checks["min_sdk"]["status"] == "blocked"


def test_quest1_fit_missing_apk_exits_2(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "missing.apk"
    assert main(["quest1-fit", str(missing), "--sdk-version", "28.0"]) == 2
    assert "APK not found" in capsys.readouterr().err
