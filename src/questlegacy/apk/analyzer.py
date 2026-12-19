"""APK analysis orchestration: container, manifest, DEX, ELF, engine, endpoints."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from ..protocols.redaction import REDACTED, redact_value
from .axml import parse_axml
from .container import ApkContainer, ContainerLimits, sha256_file
from .dex import DexFile, parse_dex
from .endpoint_detector import (
    MAX_ASSET_TEXT_BYTES,
    MAX_NATIVE_STRING_SCAN,
    Endpoint,
    extract_endpoints,
    is_text_asset,
)
from .engine import EngineInfo, detect_engine
from .errors import (
    ApkAnalysisError,
    AxmlError,
    ContainerError,
    DexError,
    ElfError,
    ManifestError,
)
from .manifest import ManifestInfo, extract_manifest
from .native_libraries import NativeLibrary, analyze_native_library
from .sdk_detector import SdkDetection, detect_sdk

SCHEMA_VERSION = "1"
MAX_DEX_BYTES = 128 * 1024 * 1024
MAX_LIBRARY_BYTES = 128 * 1024 * 1024
MAX_ASSET_FILES = 500

_DEX_ENTRY = re.compile(r"^classes(\d*)\.dex$")
_SO_ENTRY = re.compile(r"^lib/[^/]+/[^/]+\.so$")

BASE_LIMITATIONS: tuple[str, ...] = (
    "Static analysis only: no code is executed and no runtime behavior is verified.",
    (
        "Findings are presence in artifact structures, not proof of execution, "
        "linkage, or runtime reachability."
    ),
    "resources.arsc is not parsed; manifest resource references remain @0x... strings.",
    (
        "DEX string, type, and method tables are scanned; control flow and "
        "obfuscation are not analyzed."
    ),
    (
        "Native ELF metadata comes from section headers; libraries without them "
        "yield limited metadata."
    ),
    (
        "Endpoints are literal string candidates from the artifact, not verified "
        "network destinations."
    ),
    "No headset, emulator, or network validation is performed by this analysis.",
    (
        "An engine label is inferred from marker paths in the container, not "
        "proven by execution."
    ),
)


@dataclass(frozen=True, slots=True)
class Issue:
    stage: str
    entry: str | None
    message: str

    def to_dict(self) -> dict[str, str | None]:
        return {"stage": self.stage, "entry": self.entry, "message": self.message}


@dataclass(frozen=True, slots=True)
class ApkAnalysis:
    artifact: dict[str, Any]
    manifest: ManifestInfo
    dex: tuple[dict[str, Any], ...]
    native_libraries: tuple[NativeLibrary, ...]
    engine: EngineInfo
    sdk_indicators: SdkDetection
    endpoints: tuple[Endpoint, ...]
    issues: tuple[Issue, ...]
    limitations: tuple[str, ...]
    redactions_applied: int

    def to_dict(self) -> dict[str, Any]:
        from dataclasses import asdict

        data: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "artifact": dict(self.artifact),
            "manifest": asdict(self.manifest),
            "dex": [dict(entry) for entry in self.dex],
            "native_libraries": [
                {
                    "path": lib.path,
                    "abi": lib.abi,
                    "size": lib.size,
                    "sha256": lib.sha256,
                    "elf": {
                        "bitness": lib.info.bitness,
                        "endian": lib.info.endian,
                        "machine": lib.info.machine,
                        "soname": lib.info.soname,
                        "needed": list(lib.info.needed),
                        "exported_symbol_count": lib.info.exported_symbol_count,
                        "notable_symbols": list(lib.info.notable_symbols),
                    },
                }
                for lib in self.native_libraries
            ],
            "engine": {
                "engine": self.engine.engine,
                "components": list(self.engine.components),
                "markers": [marker.to_dict() for marker in self.engine.markers],
            },
            "sdk_indicators": self.sdk_indicators.to_dict(),
            "endpoints": [endpoint.to_dict() for endpoint in self.endpoints],
            "issues": [issue.to_dict() for issue in self.issues],
            "limitations": list(self.limitations),
            "redactions_applied": self.redactions_applied,
        }
        # Safety net: every string in the public dict passes the redactor,
        # including values copied from entry names, issues, or SDK examples.
        return cast("dict[str, Any]", redact_value(_plain(data)))


def _plain(value: object) -> Any:
    """Convert dataclass tuples to JSON-native lists for deterministic output."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _count_redactions(value: object) -> int:
    if isinstance(value, str):
        return value.count(REDACTED)
    if isinstance(value, dict):
        return sum(
            _count_redactions(k) + _count_redactions(v) for k, v in value.items()
        )
    if isinstance(value, (list, tuple)):
        return sum(_count_redactions(item) for item in value)
    return 0


def _dex_sort_key(name: str) -> tuple[int, str]:
    match = _DEX_ENTRY.match(name)
    if match is None:
        return (10**9, name)
    return (int(match.group(1)) if match.group(1) else 1, name)


def analyze_apk(path: str | Path, limits: ContainerLimits | None = None) -> ApkAnalysis:
    """Analyze an APK read-only. Raises ApkAnalysisError on malformed input."""
    apk_path = Path(path)
    try:
        with ApkContainer(apk_path, limits) as container:
            return _analyze_container(container, apk_path.name)
    except ApkAnalysisError:
        raise
    except (zipfile.BadZipFile, OSError, EOFError) as exc:
        raise ContainerError(f"cannot read APK: {exc}") from exc


def _analyze_container(container: ApkContainer, display_name: str) -> ApkAnalysis:
    issues: list[Issue] = []
    names = container.names()

    if not container.has("AndroidManifest.xml"):
        raise ManifestError("APK has no AndroidManifest.xml")
    manifest_bytes = container.read("AndroidManifest.xml", max_bytes=64 * 1024 * 1024)
    try:
        root = parse_axml(manifest_bytes)
    except AxmlError as exc:
        raise AxmlError(f"AndroidManifest.xml: {exc}") from exc
    manifest = extract_manifest(root)

    dex_files: list[DexFile] = []
    dex_summary: list[dict[str, Any]] = []
    dex_names = sorted(
        (name for name in names if "/" not in name and _DEX_ENTRY.match(name)),
        key=_dex_sort_key,
    )
    for name in dex_names:
        try:
            data = container.read(name, max_bytes=MAX_DEX_BYTES)
            dex = parse_dex(data, name)
        except (ContainerError, DexError) as exc:
            issues.append(Issue(stage="dex", entry=name, message=str(exc)))
            continue
        dex_files.append(dex)
        dex_summary.append(
            {
                "entry": name,
                "version": dex.version,
                "string_count": dex.string_count,
                "type_count": dex.type_count,
                "method_count": dex.method_count,
            }
        )

    native_libraries: list[NativeLibrary] = []
    native_blobs: list[tuple[str, bytes]] = []
    for name in sorted(n for n in names if _SO_ENTRY.match(n)):
        try:
            data = container.read(name, max_bytes=MAX_LIBRARY_BYTES)
            library = analyze_native_library(name, data)
        except (ContainerError, ElfError) as exc:
            issues.append(Issue(stage="elf", entry=name, message=str(exc)))
            continue
        native_libraries.append(library)
        for note in library.info.issues:
            issues.append(Issue(stage="elf", entry=name, message=note))
        native_blobs.append((name, data[:MAX_NATIVE_STRING_SCAN]))

    dex_tuple = tuple(dex_files)
    native_tuple = tuple(native_libraries)
    engine = detect_engine(names)
    sdk = detect_sdk(dex_tuple, native_tuple)

    asset_texts: list[tuple[str, str]] = []
    for entry in container.entries():
        if entry.is_dir or not is_text_asset(entry.name):
            continue
        if len(asset_texts) >= MAX_ASSET_FILES:
            issues.append(
                Issue(
                    stage="assets",
                    entry=None,
                    message=f"asset text scan capped at {MAX_ASSET_FILES} files",
                )
            )
            break
        if entry.uncompressed_size > MAX_ASSET_TEXT_BYTES:
            continue
        try:
            raw = container.read(entry.name, max_bytes=MAX_ASSET_TEXT_BYTES)
        except ContainerError as exc:
            issues.append(Issue(stage="assets", entry=entry.name, message=str(exc)))
            continue
        if b"\x00" in raw[:4096]:
            # Binary despite text-ish suffix; skip rather than decode noise.
            continue
        asset_texts.append((entry.name, raw.decode("utf-8", errors="replace")))

    endpoints = extract_endpoints(dex_tuple, tuple(native_blobs), tuple(asset_texts))

    artifact = {
        "file_name": display_name,
        "size_bytes": container.path.stat().st_size,
        "sha256": sha256_file(container.path),
        "entry_count": len(container.entries()),
    }
    analysis = ApkAnalysis(
        artifact=artifact,
        manifest=manifest,
        dex=tuple(dex_summary),
        native_libraries=native_tuple,
        engine=engine,
        sdk_indicators=sdk,
        endpoints=endpoints,
        issues=tuple(issues),
        limitations=BASE_LIMITATIONS,
        redactions_applied=0,
    )
    redactions = _count_redactions(analysis.to_dict())
    return ApkAnalysis(
        artifact=analysis.artifact,
        manifest=analysis.manifest,
        dex=analysis.dex,
        native_libraries=analysis.native_libraries,
        engine=analysis.engine,
        sdk_indicators=analysis.sdk_indicators,
        endpoints=analysis.endpoints,
        issues=analysis.issues,
        limitations=analysis.limitations,
        redactions_applied=redactions,
    )
