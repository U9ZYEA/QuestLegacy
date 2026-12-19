from __future__ import annotations

import json
from pathlib import Path

from questlegacy.cli.main import main


def _seed_db(db_path: Path, data_dir: Path) -> None:
    assert main(["--db", str(db_path), "init-db"]) == 0
    assert main(["--db", str(db_path), "seed", "--data", str(data_dir)]) == 0


def test_inspect_sdk_json_lists_trains(data_dir: Path, capsys) -> None:
    assert main(["inspect-sdk", "--data", str(data_dir), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["release_trains"] == ["v12", "v23", "v28", "v29", "v31", "v39"]
    assert payload["counts"] == {"sdk_versions": 24, "api_entries": 46}
    assert all(row["source_id"] for row in payload["sdk_versions"])
    assert payload["limitations"]
    assert payload["release_train_filter"] is None


def test_inspect_sdk_filters_train(data_dir: Path, capsys) -> None:
    assert (
        main(
            [
                "inspect-sdk",
                "--data",
                str(data_dir),
                "--train",
                "39",
                "--format",
                "json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["release_train_filter"] == "v39"
    assert {row["release_train"] for row in payload["sdk_versions"]} == {"v39"}
    assert payload["counts"]["sdk_versions"] == 4
    assert payload["counts"]["api_entries"] == 10


def test_inspect_sdk_markdown_includes_limitations(data_dir: Path, capsys) -> None:
    assert main(["inspect-sdk", "--data", str(data_dir)]) == 0
    out = capsys.readouterr().out
    assert "# SDK Registry" in out
    assert "## Limitations" in out
    assert "no SDK binaries or headers were inspected" in out


def test_inspect_sdk_unknown_train_exits_3(data_dir: Path, capsys) -> None:
    assert main(["inspect-sdk", "--data", str(data_dir), "--train", "v99"]) == 3
    err = capsys.readouterr().err
    assert "unknown release train" in err


def test_compare_sdk_31_39_markdown(data_dir: Path, capsys) -> None:
    assert main(["compare-sdk", "31", "39", "--data", str(data_dir)]) == 0
    out = capsys.readouterr().out
    assert "# SDK Comparison: v31 -> v39" in out
    assert "OVRPlugin" in out
    assert "OVRManager.cpulevel" in out
    assert "## Limitations" in out


def test_compare_sdk_json_structure(data_dir: Path, capsys) -> None:
    assert (
        main(
            [
                "compare-sdk",
                "31",
                "39",
                "--data",
                str(data_dir),
                "--format",
                "json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["old"] == "v31"
    assert payload["new"] == "v39"
    assert len(payload["components"]) == 5
    assert len(payload["only_in_old"]) == 7
    assert len(payload["only_in_new"]) == 8
    assert len(payload["changes"]) == 2
    assert payload["limitations"]


def test_compare_sdk_unknown_train_exits_3(data_dir: Path, capsys) -> None:
    assert main(["compare-sdk", "nope", "39", "--data", str(data_dir)]) == 3
    assert "unknown release train" in capsys.readouterr().err


def test_firmware_v28_markdown_and_json(data_dir: Path, capsys) -> None:
    assert main(["firmware", "v28", "--data", str(data_dir)]) == 0
    out = capsys.readouterr().out
    assert "# Firmware Profile: v28" in out
    assert "QQ3A.200805.001" in out
    assert "Mobile SDK 28.0" in out

    assert main(["firmware", "28", "--data", str(data_dir), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["firmware"]["id"] == "v28"
    assert payload["release_train"] == "v28"
    assert {row["component"] for row in payload["components"]} == {
        "Mobile SDK",
        "Oculus Integration for Unity",
        "OVRPlugin",
        "Platform SDK",
    }


def test_firmware_unknown_exits_3(data_dir: Path, capsys) -> None:
    assert main(["firmware", "v99", "--data", str(data_dir)]) == 3
    assert "unknown firmware profile" in capsys.readouterr().err


def test_database_list_sdk_versions_and_api_entries(
    tmp_path: Path, data_dir: Path, capsys
) -> None:
    db_path = tmp_path / "ql.db"
    _seed_db(db_path, data_dir)
    capsys.readouterr()

    assert (
        main(
            [
                "--db",
                str(db_path),
                "--json",
                "database",
                "list-sdk-versions",
                "--train",
                "v39",
            ]
        )
        == 0
    )
    versions = json.loads(capsys.readouterr().out)
    assert len(versions) == 4
    assert {row["release_train"] for row in versions} == {"v39"}

    assert (
        main(
            [
                "--db",
                str(db_path),
                "--json",
                "database",
                "list-api-entries",
                "--version",
                "SDK-V39-UNITY",
            ]
        )
        == 0
    )
    entries = json.loads(capsys.readouterr().out)
    assert entries
    assert all(row["sdk_version_id"] == "SDK-V39-UNITY" for row in entries)
