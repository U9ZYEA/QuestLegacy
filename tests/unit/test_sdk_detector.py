from __future__ import annotations

from questlegacy.apk.dex import parse_dex
from questlegacy.apk.evidence import Method
from questlegacy.apk.native_libraries import analyze_native_library
from questlegacy.apk.sdk_detector import detect_sdk
from questlegacy.research.confidence import Confidence
from questlegacy.testing.synthetic import build_dex, build_elf


def _sdk_dex():
    data = build_dex(
        [
            "ovr_PlatformInitializeLegacy",
            "https://graph.oculus.com/graphql",
            "plain-literal-not-a-method",
        ],
        types=[
            "Lcom/oculus/platform/Platform;",
            "Lcom/oculus/entitlement/Entitlement;",
            "Lcom/meta/example/SyntheticType;",
        ],
        methods=[
            (
                "Lcom/oculus/platform/Platform;",
                "ovr_PlatformInitializeAndroidAsynchronous",
            ),
            (
                "Lcom/oculus/entitlement/Entitlement;",
                "ovr_Entitlement_GetIsViewerEntitled",
            ),
            ("Lcom/oculus/platform/Platform;", "ovr_User_GetLoggedInUser"),
            (
                "Lcom/oculus/platform/Platform;",
                "ovrMessage_Entitlement_GetIsViewerEntitled",
            ),
            ("Lcom/meta/example/SyntheticType;", "regularMethod"),
        ],
    )
    return parse_dex(data, "classes.dex")


def test_string_type_and_method_presence_are_separate() -> None:
    dex = _sdk_dex()
    detection = detect_sdk((dex,), ())

    string_patterns = {m.pattern: m for m in detection.string_presence}
    type_patterns = {m.pattern: m for m in detection.type_presence}
    method_patterns = {m.pattern: m for m in detection.method_presence}

    assert set(method_patterns) == {
        "ovr_PlatformInitialize*",
        "ovr_Entitlement_GetIsViewerEntitled",
        "ovr_User_Get*",
        "ovrMessage_*",
    }
    assert (
        "ovr_PlatformInitializeLegacy"
        in string_patterns["ovr_PlatformInitialize*"].examples
    )
    assert string_patterns["ovr_PlatformInitialize*"].count == 2
    assert string_patterns["ovr_PlatformInitialize*"].method is Method.DEX_STRING
    assert method_patterns["ovr_PlatformInitialize*"].count == 1
    assert (
        method_patterns["ovr_PlatformInitialize*"].method is Method.DEX_METHOD_REFERENCE
    )
    assert type_patterns["com.oculus.*"].count == 2
    assert type_patterns["com.oculus.*"].method is Method.DEX_TYPE_REFERENCE
    assert "com.oculus.platform.Platform" in type_patterns["com.oculus.*"].examples
    assert type_patterns["com.meta.*"].count == 1
    assert all(
        item.confidence is Confidence.OBSERVED
        for item in detection.method_presence + detection.type_presence
    )

    assert detection.totals["ovr_string_symbols"] == 4
    assert detection.totals["ovr_method_symbols"] == 3
    assert detection.totals["ovrMessage_method_symbols"] == 1
    assert detection.totals["com_oculus_type_descriptors"] == 2
    assert detection.totals["com_meta_type_descriptors"] == 1
    assert detection.totals["dex_files"] == 1


def test_literal_string_only_is_not_a_method_reference() -> None:
    dex = parse_dex(
        build_dex(["ovr_PlatformInitializeLegacy"]),
        "classes.dex",
    )
    detection = detect_sdk((dex,), ())
    assert [m.pattern for m in detection.string_presence] == ["ovr_PlatformInitialize*"]
    assert detection.method_presence == ()
    assert detection.type_presence == ()
    assert detection.totals["ovr_string_symbols"] == 1
    assert detection.totals["ovr_method_symbols"] == 0


def test_native_library_classification_and_symbols() -> None:
    library = analyze_native_library(
        "lib/arm64-v8a/libovrplatformloader.so",
        build_elf(
            soname="libovrplatformloader.so",
            exported_symbols=(
                "ovr_PlatformInitializeAndroidAsynchronous",
                "ovrMessage_Entitlement_GetIsViewerEntitled",
                "regular_symbol",
            ),
        ),
    )
    detection = detect_sdk((), (library,))
    assert len(detection.native_libraries) == 1
    finding = detection.native_libraries[0]
    assert finding.value == "libovrplatformloader.so"
    assert finding.method is Method.NATIVE_LIBRARY
    assert finding.confidence is Confidence.OBSERVED
    assert "platform_loader" in (finding.detail or "")
    assert "soname=libovrplatformloader.so" in (finding.detail or "")
    assert {f.value for f in detection.native_symbols} == {
        "ovr_PlatformInitializeAndroidAsynchronous",
        "ovrMessage_Entitlement_GetIsViewerEntitled",
    }
    assert all(f.method is Method.ELF_SYMBOL for f in detection.native_symbols)


def test_non_sdk_native_library_is_not_classified() -> None:
    library = analyze_native_library(
        "lib/arm64-v8a/libother.so",
        build_elf(soname="libother.so", exported_symbols=("regular_symbol",)),
    )
    detection = detect_sdk((), (library,))
    assert detection.native_libraries == ()
    assert detection.native_symbols == ()


def test_empty_inputs_produce_empty_detection() -> None:
    dex = parse_dex(build_dex(["hello"]), "classes.dex")
    detection = detect_sdk((dex,), ())
    assert detection.string_presence == ()
    assert detection.type_presence == ()
    assert detection.method_presence == ()
    assert detection.native_libraries == ()
    assert detection.native_symbols == ()
    assert detection.totals["dex_files"] == 1
    assert detection.totals["ovr_string_symbols"] == 0
    assert detection.to_dict()["totals"]["dex_files"] == 1


def test_symbol_evidence_records_exact_method_and_vrapi_elf_symbols() -> None:
    dex = parse_dex(
        build_dex(
            ["ovr_PlatformInitializeLegacy", "vrapi_PollEvent"],
            methods=[
                (
                    "Lcom/oculus/platform/Platform;",
                    "ovr_PlatformInitializeAndroidAsynchronous",
                )
            ],
            types=["Lcom/oculus/platform/Platform;"],
        ),
        "classes.dex",
    )
    library = analyze_native_library(
        "lib/arm64-v8a/libovrplatform.so",
        build_elf(
            soname="libovrplatform.so",
            exported_symbols=("vrapi_PollEvent", "regular_symbol"),
        ),
    )
    detection = detect_sdk((dex,), (library,))
    rows = {(row.symbol, row.method, row.detail) for row in detection.symbol_evidence}
    assert rows == {
        (
            "ovr_PlatformInitializeLegacy",
            Method.DEX_STRING,
            "classes.dex string table",
        ),
        ("vrapi_PollEvent", Method.DEX_STRING, "classes.dex string table"),
        (
            "ovr_PlatformInitializeAndroidAsynchronous",
            Method.DEX_STRING,
            "classes.dex string table",
        ),
        (
            "ovr_PlatformInitializeAndroidAsynchronous",
            Method.DEX_METHOD_REFERENCE,
            "classes.dex method_ids",
        ),
        (
            "com.oculus.platform.Platform",
            Method.DEX_TYPE_REFERENCE,
            "classes.dex type_ids",
        ),
        (
            "vrapi_PollEvent",
            Method.ELF_SYMBOL,
            "lib/arm64-v8a/libovrplatform.so exported symbol",
        ),
    }
    assert detection.symbol_evidence_truncated is False
    assert "regular_symbol" not in {row.symbol for row in detection.symbol_evidence}
