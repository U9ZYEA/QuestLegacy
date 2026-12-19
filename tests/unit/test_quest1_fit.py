from __future__ import annotations

import json
from pathlib import Path

from questlegacy.apk.analyzer import ApkAnalysis, analyze_apk
from questlegacy.compatibility import (
    FitOverall,
    FitStatus,
    build_quest1_fit,
    render_fit_json,
    render_fit_markdown,
)
from questlegacy.protocols.redaction import has_sensitive
from questlegacy.testing.synthetic import (
    SYNTHETIC_TOKEN,
    build_dex,
    build_elf,
    build_manifest,
    build_zip,
)


def _apk(
    tmp_path: Path,
    *,
    min_sdk: int = 29,
    abis: tuple[str, ...] = ("arm64-v8a",),
    meta: dict[str, str] | None = None,
    strings: tuple[str, ...] = ("https://api.example.com/v1",),
) -> ApkAnalysis:
    manifest = build_manifest(
        package="com.example.synthetic.newer",
        min_sdk=min_sdk,
        target_sdk=min_sdk,
        meta_data=meta,
    )
    entries: list[tuple[str, bytes]] = [
        ("AndroidManifest.xml", manifest),
        ("classes.dex", build_dex(list(strings))),
    ]
    for abi in abis:
        entries.append(
            (
                f"lib/{abi}/libgame.so",
                build_elf(soname="libgame.so", exported_symbols=("JNI_OnLoad",)),
            )
        )
    path = tmp_path / "newer.apk"
    path.write_bytes(build_zip(entries))
    return analyze_apk(path)


def _checks(report) -> dict[str, object]:
    return {check.id: check for check in report.checks}


def test_fit_passes_static_gates_and_groups_server_families(
    tmp_path: Path,
) -> None:
    analysis = _apk(
        tmp_path,
        meta={"com.oculus.supportedDevices": "quest|quest2"},
        strings=(
            "https://api.example.com/v1",
            "https://graph.oculus.com/graphql",
        ),
    )
    report = build_quest1_fit(analysis, sdk_version="28.0")

    assert report.overall is FitOverall.NO_STATIC_BLOCKER
    assert report.sdk_version == "28.0"
    assert report.sdk_major == 28
    checks = _checks(report)
    assert checks["min_sdk"].status is FitStatus.PASS
    assert checks["native_abi"].status is FitStatus.PASS
    assert checks["sdk_major"].status is FitStatus.PASS
    assert checks["declared_devices"].status is FitStatus.PASS
    assert report.counts["native_libraries"] == 1
    assert report.counts["native_abis"] == 1
    assert report.counts["endpoints"] == 2
    assert report.counts["server_families"] == 2

    families = {family.family: family for family in report.server_families}
    assert set(families) == {"graph.oculus.com", "third_party"}
    assert families["graph.oculus.com"].endpoint_count == 1
    assert any(
        "api.example.com" in example for example in families["third_party"].examples
    )
    assert report.schema_version == "1"
    assert report.limitations


def test_min_sdk_above_v28_blocks(tmp_path: Path) -> None:
    report = build_quest1_fit(_apk(tmp_path, min_sdk=30), sdk_version="28.0")
    check = _checks(report)["min_sdk"]
    assert check.status is FitStatus.BLOCKED
    assert "minSdk 30" in check.detail
    assert report.overall is FitOverall.BLOCKED


def test_non_arm_native_abi_blocks(tmp_path: Path) -> None:
    report = build_quest1_fit(_apk(tmp_path, abis=("x86_64",)), sdk_version="28.0")
    check = _checks(report)["native_abi"]
    assert check.status is FitStatus.BLOCKED
    assert check.observed == "x86_64"
    assert report.overall is FitOverall.BLOCKED


def test_missing_native_libraries_is_not_applicable(tmp_path: Path) -> None:
    report = build_quest1_fit(_apk(tmp_path, abis=()), sdk_version="28.0")
    check = _checks(report)["native_abi"]
    assert check.status is FitStatus.NOT_APPLICABLE
    assert check.observed == "-"
    assert report.overall is FitOverall.NO_STATIC_BLOCKER


def test_sdk_v51_blocks(tmp_path: Path) -> None:
    report = build_quest1_fit(_apk(tmp_path), sdk_version="51.0")
    check = _checks(report)["sdk_major"]
    assert check.status is FitStatus.BLOCKED
    assert "v51" in check.detail
    assert report.sdk_major == 51
    assert report.overall is FitOverall.BLOCKED


def test_missing_sdk_version_is_unknown_not_inferred(tmp_path: Path) -> None:
    report = build_quest1_fit(_apk(tmp_path))
    check = _checks(report)["sdk_major"]
    assert check.status is FitStatus.UNKNOWN
    assert report.sdk_version is None
    assert report.sdk_major is None
    assert "not inferred" in check.detail
    assert report.overall is FitOverall.NO_STATIC_BLOCKER


def test_declared_devices_without_quest_stays_unknown(tmp_path: Path) -> None:
    report = build_quest1_fit(
        _apk(tmp_path, meta={"com.oculus.supportedDevices": "quest2|seacliff"}),
        sdk_version="28.0",
    )
    check = _checks(report)["declared_devices"]
    assert check.status is FitStatus.UNKNOWN
    assert "quest2|seacliff" in check.observed
    assert "not proof" in check.detail


def test_reports_are_deterministic_redacted_and_serializable(
    tmp_path: Path,
) -> None:
    analysis = _apk(
        tmp_path,
        strings=(f"https://api.example.com/v1?access_token={SYNTHETIC_TOKEN}",),
    )
    report = build_quest1_fit(analysis, sdk_version="28.0")
    fit_json = render_fit_json(report)
    fit_md = render_fit_markdown(report)
    assert SYNTHETIC_TOKEN not in fit_json
    assert SYNTHETIC_TOKEN not in fit_md
    assert not has_sensitive(fit_json)
    assert not has_sensitive(fit_md)
    assert render_fit_json(report) == fit_json
    assert render_fit_markdown(report) == fit_md
    payload = json.loads(fit_json)
    assert payload["schema_version"] == "1"
    assert payload["overall"] == "no_static_blocker"
    assert [check["id"] for check in payload["checks"]] == [
        "min_sdk",
        "native_abi",
        "sdk_major",
        "declared_devices",
    ]
    assert "## Checks" in fit_md
    assert "## Server surface" in fit_md
    assert "## Limitations" in fit_md
    assert "No connection" in fit_md
