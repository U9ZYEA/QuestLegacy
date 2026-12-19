from __future__ import annotations

from questlegacy.apk.engine import detect_engine
from questlegacy.apk.evidence import Method
from questlegacy.research.confidence import Confidence


def test_unity_il2cpp_engine_detection() -> None:
    names = (
        "AndroidManifest.xml",
        "lib/arm64-v8a/libunity.so",
        "lib/arm64-v8a/libil2cpp.so",
        "lib/armeabi-v7a/libil2cpp.so",
        "assets/bin/Data/globalgamemanagers",
        "assets/bin/Data/Managed/Assembly-CSharp.dll",
    )
    info = detect_engine(names)
    assert info.engine == "unity"
    assert info.components == (
        "il2cpp",
        "managed_assemblies",
        "unity_data",
        "unity_runtime",
    )
    markers = {marker.value: marker for marker in info.markers}
    assert markers["lib/arm64-v8a/libunity.so"].method is Method.NATIVE_LIBRARY
    assert markers["lib/arm64-v8a/libunity.so"].confidence is Confidence.OBSERVED
    assert markers["lib/arm64-v8a/libunity.so"].detail == "1 ABI variant(s)"
    assert markers["lib/arm64-v8a/libil2cpp.so"].detail == "2 ABI variant(s)"
    assert markers["assets/bin/Data/globalgamemanagers"].method is Method.ASSET_PATH
    assert markers["assets/bin/Data/Managed/*.dll"].detail == "1 assemblies"


def test_unity_mono_engine_detection() -> None:
    name_set = (
        "lib/x86_64/libunity.so",
        "lib/x86_64/libmono.so",
        "lib/x86_64/libmonobdwgc-2.0.so",
        "assets/bin/Data/data.unity3d",
    )
    info = detect_engine(name_set)
    assert info.engine == "unity"
    assert "mono" in info.components
    assert "unity_data" in info.components


def test_unreal_engine_detection() -> None:
    names = (
        "lib/arm64-v8a/libUE4.so",
        "assets/StarterContent.pak",
        "UE4CommandLine.txt",
    )
    info = detect_engine(names)
    assert info.engine == "unreal"
    assert info.components == (
        "unreal_commandline",
        "unreal_pak",
        "unreal_runtime",
    )
    assert all(method.method is not Method.DEX_STRING for method in info.markers)


def test_mixed_markers_are_ambiguous() -> None:
    names = ("lib/arm64-v8a/libunity.so", "assets/Game.pak")
    info = detect_engine(names)
    assert info.engine == "ambiguous"
    assert info.components == ("unity_runtime", "unreal_pak")


def test_no_markers_is_unknown() -> None:
    info = detect_engine(("classes.dex", "AndroidManifest.xml", "lib/x/libother.so"))
    assert info.engine == "unknown"
    assert info.components == ()
    assert info.markers == ()
