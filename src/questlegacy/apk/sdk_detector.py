"""Platform SDK indicator detection from DEX tables and native libraries.

String presence, type presence, and method presence are reported separately:
a literal string in the DEX string table is not a method reference, and neither
proves the symbol is linked or called at runtime. No SDK version is inferred
from symbol names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..protocols.redaction import redact_text
from ..research.confidence import Confidence
from .dex import DexFile
from .evidence import Finding, Method
from .native_libraries import NativeLibrary, classify_sdk_library

MAX_EXAMPLES = 20

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ovr_PlatformInitialize*", re.compile(r"^ovr_PlatformInitialize[A-Za-z0-9_]*$")),
    (
        "ovr_Entitlement_GetIsViewerEntitled",
        re.compile(r"^ovr_Entitlement_GetIsViewerEntitled$"),
    ),
    ("ovr_User_Get*", re.compile(r"^ovr_User_Get[A-Za-z0-9_]*$")),
    ("ovrMessage_*", re.compile(r"^ovrMessage_[A-Za-z0-9_]*$")),
    ("com.oculus.*", re.compile(r"^com\.oculus(?:\.[A-Za-z0-9_$]+)+$")),
    ("com.meta.*", re.compile(r"^com\.meta(?:\.[A-Za-z0-9_$]+)+$")),
)

_OVR_SYMBOL = re.compile(r"^ovr_[A-Za-z0-9_]+$")
_OVR_MESSAGE_SYMBOL = re.compile(r"^ovrMessage_[A-Za-z0-9_]+$")

# Exact SDK-family symbol shapes recorded for registry correlation. Java type
# descriptors are normalized to dotted form first; arbitrary strings are not
# collected so the evidence table stays bounded and meaningful.
_SDK_SYMBOL = re.compile(
    r"^(?:ovr_|ovrMessage_|vrapi_|VRAPI_|ovrTouch_|ovrVideo)[A-Za-z0-9_]*$"
)
_SDK_TYPE = re.compile(r"^com\.(?:oculus|meta)\.[A-Za-z0-9_$.]+$")
MAX_SYMBOL_EVIDENCE = 2000


def _dotted(name: str) -> str:
    """Normalize a DEX type descriptor to dotted form; plain strings pass through."""
    if name.startswith("["):
        name = name.lstrip("[")
    if name.startswith("L") and name.endswith(";"):
        return name[1:-1].replace("/", ".")
    return name


@dataclass(frozen=True, slots=True)
class PresenceMatch:
    pattern: str
    count: int
    examples: tuple[str, ...]
    method: Method
    confidence: Confidence = Confidence.OBSERVED

    def to_dict(self) -> dict[str, object]:
        return {
            "pattern": self.pattern,
            "count": self.count,
            "examples": list(self.examples),
            "method": self.method.value,
            "confidence": self.confidence.value,
        }


@dataclass(frozen=True, slots=True)
class SymbolEvidence:
    """One exact SDK-family symbol seen in a specific artifact table."""

    symbol: str
    method: Method
    detail: str
    confidence: Confidence = Confidence.OBSERVED

    def to_dict(self) -> dict[str, str]:
        return {
            "symbol": self.symbol,
            "method": self.method.value,
            "confidence": self.confidence.value,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class SdkDetection:
    string_presence: tuple[PresenceMatch, ...]
    type_presence: tuple[PresenceMatch, ...]
    method_presence: tuple[PresenceMatch, ...]
    totals: dict[str, int]
    native_libraries: tuple[Finding, ...]
    native_symbols: tuple[Finding, ...]
    symbol_evidence: tuple[SymbolEvidence, ...] = ()
    symbol_evidence_truncated: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "string_presence": [m.to_dict() for m in self.string_presence],
            "type_presence": [m.to_dict() for m in self.type_presence],
            "method_presence": [m.to_dict() for m in self.method_presence],
            "totals": dict(self.totals),
            "native_libraries": [f.to_dict() for f in self.native_libraries],
            "native_symbols": [f.to_dict() for f in self.native_symbols],
            "symbol_evidence": [row.to_dict() for row in self.symbol_evidence],
            "symbol_evidence_truncated": self.symbol_evidence_truncated,
        }


def detect_sdk(
    dex_files: tuple[DexFile, ...], native: tuple[NativeLibrary, ...]
) -> SdkDetection:
    all_strings: set[str] = set()
    all_types: set[str] = set()
    all_methods: set[str] = set()
    for dex in dex_files:
        all_strings.update(dex.strings)
        all_types.update(dex.types)
        all_methods.update(dex.method_names)

    # Dotted views: type descriptors normalized; plain strings kept as-is.
    dotted_types = {_dotted(t) for t in all_types}
    dotted_strings = {_dotted(s) for s in all_strings}

    def matches(pool: set[str], regex: re.Pattern[str]) -> list[str]:
        return sorted(value for value in pool if regex.match(value))

    string_presence: list[PresenceMatch] = []
    type_presence: list[PresenceMatch] = []
    method_presence: list[PresenceMatch] = []
    for name, regex in _PATTERNS:
        is_dotted_family = name.startswith("com.")
        string_hits = matches(
            dotted_strings if is_dotted_family else all_strings, regex
        )
        if string_hits:
            string_presence.append(
                PresenceMatch(
                    pattern=name,
                    count=len(string_hits),
                    examples=tuple(
                        redact_text(value) for value in string_hits[:MAX_EXAMPLES]
                    ),
                    method=Method.DEX_STRING,
                )
            )
        if is_dotted_family:
            type_hits = matches(dotted_types, regex)
            if type_hits:
                type_presence.append(
                    PresenceMatch(
                        pattern=name,
                        count=len(type_hits),
                        examples=tuple(
                            redact_text(value) for value in type_hits[:MAX_EXAMPLES]
                        ),
                        method=Method.DEX_TYPE_REFERENCE,
                    )
                )
        else:
            method_hits = matches(all_methods, regex)
            if method_hits:
                method_presence.append(
                    PresenceMatch(
                        pattern=name,
                        count=len(method_hits),
                        examples=tuple(
                            redact_text(value) for value in method_hits[:MAX_EXAMPLES]
                        ),
                        method=Method.DEX_METHOD_REFERENCE,
                    )
                )

    ovr_strings = sorted(s for s in all_strings if _OVR_SYMBOL.match(s))
    ovr_methods = sorted(m for m in all_methods if _OVR_SYMBOL.match(m))
    ovr_message_methods = sorted(m for m in all_methods if _OVR_MESSAGE_SYMBOL.match(m))
    oculus_types = sorted(t for t in dotted_types if t.startswith("com.oculus."))
    meta_types = sorted(t for t in dotted_types if t.startswith("com.meta."))
    totals = {
        "ovr_string_symbols": len(ovr_strings),
        "ovr_method_symbols": len(ovr_methods),
        "ovrMessage_method_symbols": len(ovr_message_methods),
        "com_oculus_type_descriptors": len(oculus_types),
        "com_meta_type_descriptors": len(meta_types),
        "dex_files": len(dex_files),
    }

    native_libraries: list[Finding] = []
    native_symbols: list[Finding] = []
    for library in native:
        filename = library.path.rsplit("/", 1)[-1]
        kind = classify_sdk_library(filename)
        if kind is not None:
            native_libraries.append(
                Finding(
                    value=filename,
                    method=Method.NATIVE_LIBRARY,
                    confidence=Confidence.OBSERVED,
                    detail=f"{kind}; path={library.path}; soname={library.info.soname}",
                )
            )
        for symbol in library.info.notable_symbols:
            if (_OVR_SYMBOL.match(symbol) or _OVR_MESSAGE_SYMBOL.match(symbol)) and len(
                native_symbols
            ) < 100:
                native_symbols.append(
                    Finding(
                        value=symbol,
                        method=Method.ELF_SYMBOL,
                        confidence=Confidence.OBSERVED,
                        detail=f"exported by {library.path}",
                    )
                )

    evidence, evidence_truncated = _collect_symbol_evidence(dex_files, native)

    return SdkDetection(
        string_presence=tuple(string_presence),
        type_presence=tuple(type_presence),
        method_presence=tuple(method_presence),
        totals=totals,
        native_libraries=tuple(native_libraries),
        native_symbols=tuple(native_symbols),
        symbol_evidence=evidence,
        symbol_evidence_truncated=evidence_truncated,
    )


def _collect_symbol_evidence(
    dex_files: tuple[DexFile, ...], native: tuple[NativeLibrary, ...]
) -> tuple[tuple[SymbolEvidence, ...], bool]:
    """Collect exact SDK-family symbol rows with their table of origin."""
    seen: set[tuple[str, Method, str]] = set()
    rows: list[SymbolEvidence] = []

    def add(symbol: str, method: Method, detail: str) -> None:
        safe_symbol = redact_text(symbol)
        safe_detail = redact_text(detail)
        key = (safe_symbol, method, safe_detail)
        if not safe_symbol or key in seen:
            return
        seen.add(key)
        rows.append(
            SymbolEvidence(symbol=safe_symbol, method=method, detail=safe_detail)
        )

    for dex in dex_files:
        for value in dex.strings:
            if _SDK_SYMBOL.match(value):
                add(value, Method.DEX_STRING, f"{dex.entry_name} string table")
        for name in dex.method_names:
            if _SDK_SYMBOL.match(name):
                add(name, Method.DEX_METHOD_REFERENCE, f"{dex.entry_name} method_ids")
        for descriptor in dex.types:
            dotted = _dotted(descriptor)
            if _SDK_TYPE.match(dotted):
                add(dotted, Method.DEX_TYPE_REFERENCE, f"{dex.entry_name} type_ids")
    for library in native:
        for symbol in library.info.notable_symbols:
            if _SDK_SYMBOL.match(symbol):
                add(symbol, Method.ELF_SYMBOL, f"{library.path} exported symbol")

    rows.sort(
        key=lambda row: (row.symbol.lower(), row.symbol, row.method.value, row.detail)
    )
    truncated = len(rows) > MAX_SYMBOL_EVIDENCE
    return tuple(rows[:MAX_SYMBOL_EVIDENCE]), truncated
