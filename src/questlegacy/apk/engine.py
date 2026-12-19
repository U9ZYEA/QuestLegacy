"""Engine detection from container entry names.

Marker presence is observed (a path exists in the zip). The engine conclusion
is an inference from those markers and is labeled as such in the report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..protocols.redaction import redact_text
from ..research.confidence import Confidence
from .evidence import Finding, Method

_UNITY_LIB = re.compile(r"^lib/[^/]+/libunity\.so$")
_IL2CPP_LIB = re.compile(r"^lib/[^/]+/libil2cpp\.so$")
_MONO_LIB = re.compile(r"^lib/[^/]+/libmono[^/]*\.so$")
_UNREAL_LIB = re.compile(r"^lib/[^/]+/lib(?:UE4|Unreal)\.so$")
_PAK = re.compile(r"^assets/(?:.*/)?[^/]+\.pak$")
_UNITY_MANAGED = re.compile(r"^assets/bin/Data/Managed/[^/]+\.dll$")


@dataclass(frozen=True, slots=True)
class EngineInfo:
    engine: str
    components: tuple[str, ...]
    markers: tuple[Finding, ...]


def detect_engine(entry_names: tuple[str, ...]) -> EngineInfo:
    unity_markers: list[Finding] = []
    unreal_markers: list[Finding] = []
    components: set[str] = set()

    unity_lib_count = 0
    il2cpp_count = 0
    mono_count = 0
    unreal_lib_count = 0
    pak_count = 0
    managed_count = 0

    for name in entry_names:
        if _UNITY_LIB.match(name):
            unity_lib_count += 1
        elif _IL2CPP_LIB.match(name):
            il2cpp_count += 1
        elif _MONO_LIB.match(name):
            mono_count += 1
        elif _UNREAL_LIB.match(name):
            unreal_lib_count += 1
        elif _PAK.match(name):
            pak_count += 1
        elif _UNITY_MANAGED.match(name):
            managed_count += 1

    if unity_lib_count:
        components.add("unity_runtime")
        sample = redact_text(next(n for n in entry_names if _UNITY_LIB.match(n)))
        unity_markers.append(
            Finding(
                value=sample,
                method=Method.NATIVE_LIBRARY,
                confidence=Confidence.OBSERVED,
                detail=f"{unity_lib_count} ABI variant(s)",
            )
        )
    if il2cpp_count:
        components.add("il2cpp")
        sample = redact_text(next(n for n in entry_names if _IL2CPP_LIB.match(n)))
        unity_markers.append(
            Finding(
                value=sample,
                method=Method.NATIVE_LIBRARY,
                confidence=Confidence.OBSERVED,
                detail=f"{il2cpp_count} ABI variant(s)",
            )
        )
    if mono_count:
        components.add("mono")
        sample = redact_text(next(n for n in entry_names if _MONO_LIB.match(n)))
        unity_markers.append(
            Finding(
                value=sample,
                method=Method.NATIVE_LIBRARY,
                confidence=Confidence.OBSERVED,
                detail=f"{mono_count} ABI variant(s)",
            )
        )
    if managed_count:
        components.add("managed_assemblies")
        unity_markers.append(
            Finding(
                value="assets/bin/Data/Managed/*.dll",
                method=Method.ASSET_PATH,
                confidence=Confidence.OBSERVED,
                detail=f"{managed_count} assemblies",
            )
        )
    for marker in (
        "assets/bin/Data/globalgamemanagers",
        "assets/bin/Data/globalgamemanagers.assets",
        "assets/bin/Data/data.unity3d",
    ):
        if marker in entry_names:
            components.add("unity_data")
            unity_markers.append(
                Finding(
                    value=marker,
                    method=Method.ASSET_PATH,
                    confidence=Confidence.OBSERVED,
                )
            )

    if unreal_lib_count:
        components.add("unreal_runtime")
        sample = redact_text(next(n for n in entry_names if _UNREAL_LIB.match(n)))
        unreal_markers.append(
            Finding(
                value=sample,
                method=Method.NATIVE_LIBRARY,
                confidence=Confidence.OBSERVED,
                detail=f"{unreal_lib_count} ABI variant(s)",
            )
        )
    if pak_count:
        components.add("unreal_pak")
        sample = redact_text(next(n for n in entry_names if _PAK.match(n)))
        unreal_markers.append(
            Finding(
                value=sample,
                method=Method.ASSET_PATH,
                confidence=Confidence.OBSERVED,
                detail=f"{pak_count} .pak file(s)",
            )
        )
    if "UE4CommandLine.txt" in entry_names:
        components.add("unreal_commandline")
        unreal_markers.append(
            Finding(
                value="UE4CommandLine.txt",
                method=Method.ASSET_PATH,
                confidence=Confidence.OBSERVED,
            )
        )

    if unity_markers and unreal_markers:
        engine = "ambiguous"
    elif unity_markers:
        engine = "unity"
    elif unreal_markers:
        engine = "unreal"
    else:
        engine = "unknown"
    return EngineInfo(
        engine=engine,
        components=tuple(sorted(components)),
        markers=tuple(unity_markers + unreal_markers),
    )
