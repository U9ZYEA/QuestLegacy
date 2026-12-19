from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from questlegacy.apk.analyzer import analyze_apk
from questlegacy.apk.errors import ApkAnalysisError, ContainerError
from questlegacy.apk.evidence import Method
from questlegacy.apk.report import render_json, render_markdown
from questlegacy.protocols.redaction import REDACTED
from questlegacy.testing.synthetic import (
    SYNTHETIC_JWT,
    SYNTHETIC_TOKEN,
    build_dex,
    build_elf,
    build_malformed_corpus,
    build_manifest,
    build_synthetic_apk,
    build_zip,
)


def _write_apk(tmp_path: Path, data: bytes, name: str = "game.apk") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


@pytest.fixture(scope="module")
def synthetic_analysis(tmp_path_factory: pytest.TempPathFactory):
    directory = tmp_path_factory.mktemp("synthetic-apk")
    return analyze_apk(_write_apk(directory, build_synthetic_apk()))


def test_synthetic_apk_artifact_metadata(synthetic_analysis) -> None:
    data = build_synthetic_apk()
    artifact = synthetic_analysis.artifact
    assert set(artifact) == {"file_name", "size_bytes", "sha256", "entry_count"}
    assert artifact["file_name"] == "game.apk"
    assert artifact["size_bytes"] == len(data)
    assert artifact["sha256"] == hashlib.sha256(data).hexdigest()
    assert artifact["entry_count"] == 9
    assert synthetic_analysis.issues == ()


def test_synthetic_apk_subsystems(synthetic_analysis) -> None:
    manifest = synthetic_analysis.manifest
    assert manifest.package == "com.example.synthetic.game"
    assert manifest.version_name == "1.2.3"
    assert manifest.version_code == 42
    assert manifest.min_sdk == 29
    assert manifest.target_sdk == 29
    assert manifest.launcher_activity == "com.example.synthetic.game.MainActivity"

    assert len(synthetic_analysis.dex) == 1
    assert synthetic_analysis.dex[0]["entry"] == "classes.dex"
    assert synthetic_analysis.dex[0]["version"] == "035"

    assert len(synthetic_analysis.native_libraries) == 4
    abis = {library.abi for library in synthetic_analysis.native_libraries}
    assert abis == {"arm64-v8a", "armeabi-v7a"}
    assert synthetic_analysis.engine.engine == "unity"

    sdk_patterns = {
        m.pattern for m in synthetic_analysis.sdk_indicators.method_presence
    }
    assert "ovr_PlatformInitialize*" in sdk_patterns
    assert "ovr_Entitlement_GetIsViewerEntitled" in sdk_patterns

    families = {endpoint.family for endpoint in synthetic_analysis.endpoints}
    assert families == {"graph.oculus.com", "third_party"}

    evidence = synthetic_analysis.sdk_indicators.symbol_evidence
    init_evidence = [
        row
        for row in evidence
        if row.symbol == "ovr_PlatformInitializeAndroidAsynchronous"
    ]
    assert {row.method for row in init_evidence} == {
        Method.DEX_METHOD_REFERENCE,
        Method.DEX_STRING,
        Method.ELF_SYMBOL,
    }
    legacy = [row for row in evidence if row.symbol == "ovr_PlatformInitializeLegacy"]
    assert len(legacy) == 1
    assert legacy[0].method is Method.DEX_STRING
    assert synthetic_analysis.sdk_indicators.symbol_evidence_truncated is False


def test_report_outputs_are_deterministic_and_serializable(
    synthetic_analysis,
) -> None:
    as_dict = synthetic_analysis.to_dict()
    assert json.loads(render_json(synthetic_analysis)) == as_dict
    assert render_json(synthetic_analysis) == render_json(synthetic_analysis)
    markdown = render_markdown(synthetic_analysis)
    assert render_markdown(synthetic_analysis) == markdown
    assert as_dict["schema_version"] == "1"
    assert as_dict["limitations"] == list(synthetic_analysis.limitations)
    assert any("Static analysis only" in line for line in as_dict["limitations"])
    # Snapshot pins byte-for-byte fixture report reproducibility; update only
    # when the report schema or synthetic fixture changes intentionally.
    assert (
        synthetic_analysis.artifact["sha256"]
        == "c95a1a6b5587420e9ee7d93788fb4c27a18d4c1858877ba7325d39d4034fe0dd"
    )
    assert (
        hashlib.sha256(render_json(synthetic_analysis).encode("utf-8")).hexdigest()
        == "91ab1622ec9d785c63ee60c471969f145b9f5be4913625dad9c4dce6e89181c4"
    )
    assert (
        hashlib.sha256(markdown.encode("utf-8")).hexdigest()
        == "7b323c9ffba77f220def99027e3e861e73107378f226e4c44157e54f87e29605"
    )


def test_markdown_report_has_sections_and_no_secret(synthetic_analysis) -> None:
    markdown = render_markdown(synthetic_analysis)
    for section in (
        "## Manifest",
        "## DEX",
        "## Native libraries",
        "## Engine",
        "## Platform SDK indicators",
        "### Observed SDK symbols",
        "## Endpoints",
        "## Issues",
        "## Limitations",
    ):
        assert section in markdown
    assert SYNTHETIC_TOKEN not in markdown
    assert SYNTHETIC_JWT not in markdown
    assert "[REDACTED]" in markdown


def test_json_report_does_not_leak_filename_path_or_secret(
    tmp_path: Path, synthetic_analysis
) -> None:
    rendered = render_json(synthetic_analysis)
    assert SYNTHETIC_TOKEN not in rendered
    assert SYNTHETIC_JWT not in rendered
    assert str(tmp_path) not in rendered
    assert synthetic_analysis.redactions_applied >= 1


def test_analysis_does_not_modify_apk(tmp_path: Path) -> None:
    path = _write_apk(tmp_path, build_synthetic_apk())
    before = path.read_bytes()
    before_mtime = path.stat().st_mtime_ns
    analyze_apk(path)
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == before_mtime


def test_manifest_meta_data_credentials_are_redacted(tmp_path: Path) -> None:
    manifest = build_manifest(
        package="com.example.redact",
        meta_data={
            "com.example.COOKIE": f"oc_www_at={SYNTHETIC_TOKEN}",
            "com.example.JWT": SYNTHETIC_JWT,
        },
    )
    path = _write_apk(tmp_path, build_zip({"AndroidManifest.xml": manifest}))
    analysis = analyze_apk(path)
    rendered = render_json(analysis)
    assert SYNTHETIC_TOKEN not in rendered
    assert SYNTHETIC_JWT not in rendered
    assert REDACTED in rendered
    assert analysis.redactions_applied >= 2
    meta = {item.name: item.value for item in analysis.manifest.meta_data}
    assert meta["com.example.COOKIE"] == f"oc_www_at={REDACTED}"
    assert analysis.dex == ()
    assert analysis.native_libraries == ()
    assert analysis.endpoints == ()
    assert analysis.issues == ()


def test_adversarial_credential_shapes_never_reach_reports(tmp_path: Path) -> None:
    secret = "SECRETTOKEN0123456789"
    jwt_owned_string = f"com.oculus.{SYNTHETIC_JWT}"
    dex = build_dex(
        [jwt_owned_string],
        types=[f"Lcom/oculus/{SYNTHETIC_JWT};"],
    )
    elf = build_elf(
        soname="oc_www_at=" + secret + ".so",
        exported_symbols=("ovr_PlatformInitializeAndroidAsynchronous",),
    )
    apk = build_zip(
        {
            "AndroidManifest.xml": build_manifest(),
            "classes.dex": dex,
            f"lib/arm64-v8a/oc_www_at={secret}.so": elf,
        }
    )
    path = _write_apk(tmp_path, apk, "adversarial.apk")
    analysis = analyze_apk(path)
    rendered_json = render_json(analysis)
    rendered_markdown = render_markdown(analysis)
    for rendered in (rendered_json, rendered_markdown):
        assert secret not in rendered
        assert SYNTHETIC_JWT not in rendered
        assert "eyJhbGciOiJub25lIn0" not in rendered
        assert REDACTED in rendered
    assert analysis.redactions_applied >= 3
    assert [lib.path for lib in analysis.native_libraries] == [
        f"lib/arm64-v8a/oc_www_at={REDACTED}"
    ]
    assert analysis.native_libraries[0].abi == "arm64-v8a"


@pytest.mark.parametrize("case", build_malformed_corpus(), ids=lambda case: case.name)
def test_malformed_corpus_is_rejected_or_degraded(tmp_path: Path, case) -> None:
    path = _write_apk(tmp_path, case.data, f"{case.name}.apk")
    if case.expected in ("container_error", "manifest_error"):
        with pytest.raises(ApkAnalysisError):
            analyze_apk(path, case.limits)
        if case.expected == "container_error":
            with pytest.raises(ContainerError):
                analyze_apk(path, case.limits)
        return
    analysis = analyze_apk(path, case.limits)
    assert any(
        issue.stage == case.issue_stage and issue.entry for issue in analysis.issues
    )
    rendered = render_markdown(analysis)
    assert "## Issues" in rendered


def test_truncated_zip_raises_container_error(tmp_path: Path) -> None:
    path = _write_apk(tmp_path, build_synthetic_apk()[:64], "truncated.apk")
    with pytest.raises(ContainerError, match="not a readable zip"):
        analyze_apk(path)


def test_missing_manifest_raises_manifest_error(tmp_path: Path) -> None:
    path = _write_apk(tmp_path, build_zip({"classes.dex": b"x"}))
    with pytest.raises(ApkAnalysisError, match="AndroidManifest.xml"):
        analyze_apk(path)


def test_missing_file_raises_container_error(tmp_path: Path) -> None:
    with pytest.raises(ContainerError, match="APK not found"):
        analyze_apk(tmp_path / "nope.apk")
