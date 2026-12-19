from __future__ import annotations

import json
from pathlib import Path

from questlegacy.cli.main import main
from questlegacy.testing.synthetic import SYNTHETIC_TOKEN, build_synthetic_apk


def _seed_db(db_path: Path, data_dir: Path) -> None:
    assert main(["--db", str(db_path), "init-db"]) == 0
    assert main(["--db", str(db_path), "seed", "--data", str(data_dir)]) == 0


def test_init_db_creates_database(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "ql.db"
    assert main(["--db", str(db_path), "init-db"]) == 0
    assert db_path.is_file()
    assert "database ready" in capsys.readouterr().out


def test_seed_command_reports_counts(tmp_path: Path, data_dir: Path, capsys) -> None:
    db_path = tmp_path / "ql.db"
    assert main(["--db", str(db_path), "init-db"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db_path), "seed", "--data", str(data_dir)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["sources_added"] == 22
    assert report["firmware_added"] == 1
    assert report["observations_added"] == 14
    assert report["sdk_versions_added"] == 24
    assert report["api_entries_added"] == 46

    assert main(["--db", str(db_path), "seed", "--data", str(data_dir)]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["sources_added"] == 0
    assert second["observations_skipped"] == 14
    assert second["sdk_versions_skipped"] == 24
    assert second["api_entries_skipped"] == 46


def test_list_sources_json(tmp_path: Path, data_dir: Path, capsys) -> None:
    db_path = tmp_path / "ql.db"
    _seed_db(db_path, data_dir)
    capsys.readouterr()
    assert main(["--db", str(db_path), "--json", "database", "list-sources"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 22
    assert rows[0]["id"] == "S-01"


def test_list_sources_table(tmp_path: Path, data_dir: Path, capsys) -> None:
    db_path = tmp_path / "ql.db"
    _seed_db(db_path, data_dir)
    capsys.readouterr()
    assert main(["--db", str(db_path), "database", "list-sources"]) == 0
    out = capsys.readouterr().out
    assert "reliability" in out.splitlines()[0]
    assert "S-01" in out


def test_list_observations_filters(tmp_path: Path, data_dir: Path, capsys) -> None:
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
                "list-observations",
                "--layer",
                "entitlement",
            ]
        )
        == 0
    )
    rows = json.loads(capsys.readouterr().out)
    assert [row["id"] for row in rows] == ["F-005", "F-006", "F-007"]

    assert (
        main(
            [
                "--db",
                str(db_path),
                "--json",
                "database",
                "list-observations",
                "--result",
                "community_reported",
            ]
        )
        == 0
    )
    rows = json.loads(capsys.readouterr().out)
    assert {row["id"] for row in rows} == {"F-011", "F-013"}


def test_list_firmware_and_stats(tmp_path: Path, data_dir: Path, capsys) -> None:
    db_path = tmp_path / "ql.db"
    _seed_db(db_path, data_dir)
    capsys.readouterr()
    assert main(["--db", str(db_path), "--json", "database", "list-firmware"]) == 0
    firmware = json.loads(capsys.readouterr().out)
    assert len(firmware) == 1
    assert firmware[0]["id"] == "v28"
    assert "QQ3A.200805.001" in firmware[0]["android_version"]

    assert main(["--db", str(db_path), "--json", "database", "stats"]) == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["observations"] == 14
    assert stats["sources"] == 22
    assert stats["sdk_versions"] == 24
    assert stats["api_entries"] == 46


def test_list_changes(tmp_path: Path, data_dir: Path, capsys) -> None:
    db_path = tmp_path / "ql.db"
    _seed_db(db_path, data_dir)
    capsys.readouterr()
    assert main(["--db", str(db_path), "--json", "database", "list-changes"]) == 0
    changes = json.loads(capsys.readouterr().out)
    assert len(changes) == 1
    assert "seed import" in changes[0]["summary"]


def test_missing_database_is_reported_without_creating_one(
    tmp_path: Path, capsys
) -> None:
    db_path = tmp_path / "missing.db"
    assert main(["--db", str(db_path), "database", "list-sources"]) == 2
    err = capsys.readouterr().err
    assert "database not found" in err
    assert not db_path.exists()


def test_validate_data_ok(data_dir: Path, capsys) -> None:
    assert main(["validate-data", "--data", str(data_dir)]) == 0
    out = capsys.readouterr().out
    assert "OK 22 sources, 1 firmware profiles, 14 observations" in out


def test_validate_data_reports_broken_fixture(tmp_path: Path, capsys) -> None:
    source = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "bad_register_missing_source.json"
    )
    data = tmp_path / "data"
    (data / "observations").mkdir(parents=True)
    (data / "observations" / "bad.json").write_text(
        source.read_text(encoding="utf-8"), encoding="utf-8"
    )
    assert main(["validate-data", "--data", str(data)]) == 2
    assert "unknown source_id" in capsys.readouterr().err


def test_validate_data_missing_dir_exits_2(tmp_path: Path, capsys) -> None:
    assert main(["validate-data", "--data", str(tmp_path / "nope")]) == 2
    assert "data directory not found" in capsys.readouterr().err


def test_environment_variable_sets_db_path(
    tmp_path: Path, data_dir: Path, monkeypatch, capsys
) -> None:
    db_path = tmp_path / "env.db"
    monkeypatch.setenv("QUESTLEGACY_DB", str(db_path))
    assert main(["init-db"]) == 0
    assert main(["seed", "--data", str(data_dir)]) == 0
    capsys.readouterr()
    assert main(["--json", "database", "stats"]) == 0
    stats = json.loads(capsys.readouterr().out)
    assert stats["observations"] == 14


def test_analyze_command_markdown_stdout(tmp_path: Path, capsys) -> None:
    apk = tmp_path / "synthetic.apk"
    apk.write_bytes(build_synthetic_apk())
    assert main(["analyze", str(apk)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# APK Analysis: synthetic.apk")
    assert "## Manifest" in out
    assert "## Platform SDK indicators" in out
    assert "## Limitations" in out
    assert "com.example.synthetic.game" in out
    assert SYNTHETIC_TOKEN not in out


def test_report_command_json_and_output_file(tmp_path: Path, capsys) -> None:
    apk = tmp_path / "synthetic.apk"
    apk.write_bytes(build_synthetic_apk())
    assert main(["report", str(apk), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["artifact"]["file_name"] == "synthetic.apk"
    assert data["manifest"]["package"] == "com.example.synthetic.game"

    output = tmp_path / "report.md"
    assert main(["analyze", str(apk), "--format", "md", "--output", str(output)]) == 0
    assert capsys.readouterr().out == ""
    assert output.read_text(encoding="utf-8").startswith("# APK Analysis")


def test_analyze_malformed_input_exits_2(tmp_path: Path, capsys) -> None:
    bad = tmp_path / "bad.apk"
    bad.write_bytes(b"not a zip archive")
    assert main(["analyze", str(bad)]) == 2
    assert "not a readable zip" in capsys.readouterr().err


def test_validate_fixtures_command(capsys) -> None:
    assert main(["validate-fixtures"]) == 0
    out = capsys.readouterr().out
    assert "fixture checks passed" in out
    assert "FAIL" not in out


def test_list_apps_command(tmp_path: Path, data_dir: Path, capsys) -> None:
    db_path = tmp_path / "ql.db"
    _seed_db(db_path, data_dir)
    capsys.readouterr()
    assert main(["--db", str(db_path), "--json", "database", "list-apps"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert main(["--db", str(db_path), "database", "list-apps"]) == 0
    assert "(no rows)" in capsys.readouterr().out
