from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from questlegacy.apk.analyzer import ApkAnalysis, analyze_apk
from questlegacy.apk.evidence import Method
from questlegacy.apk.sdk_detector import MAX_SYMBOL_EVIDENCE
from questlegacy.protocols.redaction import has_sensitive
from questlegacy.research.confidence import Confidence
from questlegacy.sdk import (
    USAGE_SCHEMA_VERSION,
    build_sdk_usage,
    load_sdk_registry,
    parse_registry,
    render_usage_json,
    render_usage_markdown,
)
from questlegacy.sdk.registry import SdkRegistry
from questlegacy.testing.synthetic import (
    SYNTHETIC_TOKEN,
    build_dex,
    build_elf,
    build_manifest,
    build_synthetic_apk,
    build_zip,
)


def _synthetic_analysis(tmp_path: Path) -> ApkAnalysis:
    path = tmp_path / "synthetic_game.apk"
    path.write_bytes(build_synthetic_apk())
    return analyze_apk(path)


def _empty_registry() -> SdkRegistry:
    return parse_registry(
        {"registry_version": "empty-1", "sdk_versions": [], "api_entries": []},
        context="empty registry",
    )


def _entry(
    entry_id: str,
    symbol: str,
    *,
    kind: str = "function",
    status: str = "documented",
    sdk_version_id: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    return {
        "id": entry_id,
        "symbol": symbol,
        "kind": kind,
        "area": "Synthetic Area",
        "status": status,
        "sdk_version_id": sdk_version_id,
        "source_id": "S-12",
        "confidence": "documented",
        "description": f"Synthetic description for {symbol}.",
        "notes": notes,
    }


def test_synthetic_apk_matches_exact_documented_symbols(
    tmp_path: Path, data_dir: Path
) -> None:
    analysis = _synthetic_analysis(tmp_path)
    registry = load_sdk_registry(data_dir)
    report = build_sdk_usage(analysis, registry)

    matched = {row.entry.id: row for row in report.matched}
    assert set(matched) == {
        "API-DOC-ENTITLEMENT-GET",
        "API-DOC-INIT-ANDROID-ASYNC",
        "API-DOC-USER-GETLOGGEDIN",
    }
    init = matched["API-DOC-INIT-ANDROID-ASYNC"]
    assert init.release_train is None
    assert init.component is None
    assert {item.method for item in init.evidence} == {
        Method.DEX_METHOD_REFERENCE,
        Method.DEX_STRING,
        Method.ELF_SYMBOL,
    }
    assert all(item.confidence is Confidence.OBSERVED for item in init.evidence)
    assert any(
        "lib/armeabi-v7a/libovrplatformloader.so" in item.detail
        for item in init.evidence
    )
    assert len(init.evidence) == 4

    # Exact equality only: the sync entry is not matched by the async symbol.
    unobserved_ids = {row.entry.id for row in report.unobserved}
    assert "API-DOC-INIT-ANDROID" in unobserved_ids
    assert len(unobserved_ids) == len(registry.api_entries) - len(matched)
    assert report.counts == {
        "registry_api_entries": 46,
        "matched_entries": 3,
        "unobserved_entries": 43,
        "matched_evidence_rows": 10,
        "unregistered_symbols": 1,
        "observed_symbol_evidence_rows": 14,
    }
    assert [row.symbol for row in report.unregistered_symbols] == [
        "ovr_PlatformInitializeLegacy"
    ]
    assert report.schema_version == USAGE_SCHEMA_VERSION == "1"
    assert report.registry_version == registry.registry_version
    assert report.package == "com.example.synthetic.game"
    assert report.version_name == "1.2.3"
    assert report.version_code == 42
    assert report.engine == "unity"


def test_entry_scope_resolves_release_train_and_component(
    tmp_path: Path, data_dir: Path
) -> None:
    manifest = build_manifest(package="com.example.synthetic.scoped")
    dex = build_dex(
        ["ovr_Purchase_GetPurchaseID", "vrapi_PollEvent"],
        methods=[("Lcom/oculus/platform/Platform;", "ovr_Purchase_GetPurchaseID")],
        types=["Lcom/oculus/platform/Platform;"],
    )
    elf = build_elf(
        soname="libovrplatform.so",
        exported_symbols=("vrapi_PollEvent", "ovr_Purchase_GetPurchaseID"),
    )
    path = tmp_path / "scoped.apk"
    path.write_bytes(
        build_zip(
            [
                ("AndroidManifest.xml", manifest),
                ("classes.dex", dex),
                ("lib/arm64-v8a/libovrplatform.so", elf),
            ]
        )
    )
    registry = load_sdk_registry(data_dir)
    report = build_sdk_usage(analyze_apk(path), registry)
    matched = {row.entry.id: row for row in report.matched}

    assert "API-V28-PLATFORM-GETPURCHASEID" in matched
    purchase = matched["API-V28-PLATFORM-GETPURCHASEID"]
    assert purchase.release_train == "v28"
    assert purchase.component == "Platform SDK"
    assert "API-V12-VRAPI-POLLEVENT" in matched
    vrapi = matched["API-V12-VRAPI-POLLEVENT"]
    assert vrapi.release_train == "v12"
    assert vrapi.component == "Mobile SDK"
    assert Method.ELF_SYMBOL in {item.method for item in vrapi.evidence}
    assert Method.DEX_STRING in {item.method for item in vrapi.evidence}


def test_dex_type_reference_matches_dotted_class_symbol(tmp_path: Path) -> None:
    manifest = build_manifest(package="com.example.synthetic.types")
    dex = build_dex(types=["Lcom/oculus/platform/Platform;"])
    path = tmp_path / "types.apk"
    path.write_bytes(
        build_zip([("AndroidManifest.xml", manifest), ("classes.dex", dex)])
    )
    registry = parse_registry(
        {
            "registry_version": "types-1",
            "sdk_versions": [],
            "api_entries": [
                _entry("API-SYNTH-CLASS", "com.oculus.platform.Platform", kind="class")
            ],
        },
        context="types registry",
    )
    report = build_sdk_usage(analyze_apk(path), registry)
    assert len(report.matched) == 1
    evidence = report.matched[0].evidence
    assert len(evidence) == 1
    assert evidence[0].method is Method.DEX_TYPE_REFERENCE
    assert evidence[0].detail == "classes.dex type_ids"
    # Java package descriptors are not reported as unregistered API symbols.
    assert report.unregistered_symbols == ()


def test_empty_registry_reports_all_observed_symbols_unregistered(
    tmp_path: Path,
) -> None:
    report = build_sdk_usage(_synthetic_analysis(tmp_path), _empty_registry())
    assert report.matched == ()
    assert report.unobserved == ()
    assert report.counts["registry_api_entries"] == 0
    assert report.counts["matched_entries"] == 0
    assert report.counts["unobserved_entries"] == 0
    symbols = {row.symbol for row in report.unregistered_symbols}
    assert symbols == {
        "ovr_Entitlement_GetIsViewerEntitled",
        "ovr_PlatformInitializeAndroidAsynchronous",
        "ovr_PlatformInitializeLegacy",
        "ovr_User_GetLoggedInUser",
    }
    payload = json.loads(render_usage_json(report))
    assert payload["counts"]["unregistered_symbols"] == 4
    assert payload["matched_entries"] == []
    assert payload["unobserved_entries"] == []
    markdown = render_usage_markdown(report)
    assert "## Unregistered SDK-family symbols" in markdown
    assert "ovr_PlatformInitializeLegacy" in markdown


def test_reports_are_deterministic_redacted_and_carry_limitations(
    tmp_path: Path,
) -> None:
    manifest = build_manifest(package="com.example.synthetic.redact")
    dex = build_dex(["ovr_Test_RedactedSymbol"])
    path = tmp_path / "redact.apk"
    path.write_bytes(
        build_zip([("AndroidManifest.xml", manifest), ("classes.dex", dex)])
    )
    registry = parse_registry(
        {
            "registry_version": "redact-1",
            "sdk_versions": [],
            "api_entries": [
                _entry(
                    "API-SYNTH-LEAK",
                    "ovr_Test_RedactedSymbol",
                    notes=f"observed with access_token={SYNTHETIC_TOKEN}",
                )
            ],
        },
        context="redact registry",
    )
    report = build_sdk_usage(analyze_apk(path), registry)
    usage_json = render_usage_json(report)
    usage_md = render_usage_markdown(report)
    assert SYNTHETIC_TOKEN not in usage_json
    assert SYNTHETIC_TOKEN not in usage_md
    assert "[REDACTED]" in usage_json
    assert "[REDACTED]" in usage_md
    assert not has_sensitive(usage_json)
    assert not has_sensitive(usage_md)
    assert render_usage_json(report) == usage_json
    assert render_usage_markdown(report) == usage_md
    assert "## Limitations" in usage_md
    assert "## Unobserved documented API entries" in usage_md
    assert "not evidence" in usage_md
    payload = json.loads(usage_json)
    assert payload["schema_version"] == "1"
    assert payload["matched_entries"][0]["notes"].startswith("observed with")
    assert payload["limitations"] == list(report.limitations)


def test_truncated_symbol_evidence_adds_limitation(tmp_path: Path) -> None:
    analysis = _synthetic_analysis(tmp_path)
    truncated = dataclasses.replace(
        analysis,
        sdk_indicators=dataclasses.replace(
            analysis.sdk_indicators, symbol_evidence_truncated=True
        ),
    )
    report = build_sdk_usage(truncated, _empty_registry())
    assert any("truncated at its ceiling" in item for item in report.limitations)
    assert "truncated at its ceiling" in render_usage_markdown(report)
    assert MAX_SYMBOL_EVIDENCE == 2000


def test_symbol_evidence_is_bounded() -> None:
    from questlegacy.apk.dex import parse_dex
    from questlegacy.apk.sdk_detector import detect_sdk

    strings = [f"ovr_SyntheticSymbol_{index:04d}" for index in range(2100)]
    dex = parse_dex(build_dex(strings), "classes.dex")
    detection = detect_sdk((dex,), ())
    assert detection.symbol_evidence_truncated is True
    assert len(detection.symbol_evidence) == MAX_SYMBOL_EVIDENCE
    assert [row.symbol for row in detection.symbol_evidence] == sorted(
        strings, key=lambda value: (value.lower(), value)
    )[:MAX_SYMBOL_EVIDENCE]
    assert detection.to_dict()["symbol_evidence_truncated"] is True
