"""Correlate APK analyzer symbol evidence with the documented SDK registry.

The correlation is exact-symbol equality only: an observed SDK-family symbol in
a DEX table or an exported ELF symbol is matched against a registry
``api_entry.symbol``. No prefix, suffix, or fuzzy matching is performed, and a
match records presence in artifact tables, never linkage or runtime use.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, cast

from ..apk.analyzer import ApkAnalysis
from ..apk.evidence import Method
from ..protocols.redaction import redact_value
from ..research.confidence import Confidence
from .models import ApiEntry
from .registry import SdkRegistry

SCHEMA_VERSION = "1"

# Unregistered-symbol reporting is limited to SDK-family-shaped identifiers so
# ordinary strings and Java package descriptors do not flood the report.
_SDK_FAMILY_SYMBOL = re.compile(
    r"^(?:ovr_|ovrMessage_|vrapi_|VRAPI_|ovrTouch_|ovrVideo)[A-Za-z0-9_]*$"
)

USAGE_LIMITATIONS = (
    (
        "Presence in DEX string/type/method tables or ELF exported symbols is "
        "not proof of linkage, invocation, or runtime reachability."
    ),
    (
        "Matching is exact symbol equality only between an observed SDK-family "
        "table row and a registry api_entry symbol; no prefix, suffix, case, or "
        "fuzzy matching is performed."
    ),
    (
        "Unobserved documented entries are not evidence that an SDK lacks a "
        "symbol or that an app does not use it; the scan covers DEX tables and "
        "exported ELF symbols only."
    ),
    (
        "Server-side endpoint entries (kind=endpoint) and managed Unity/Unreal "
        "integration symbols are not expected in the scanned DEX/ELF tables."
    ),
    (
        "Unregistered symbols are SDK-family-shaped identifiers seen in the "
        "artifact with no registry entry; they may be app code, third-party "
        "code, or symbols not yet transcribed into the registry."
    ),
    (
        "No network calls, code execution, or APK modification are performed; "
        "results come from static artifact structures only."
    ),
)


@dataclass(frozen=True, slots=True)
class ObservedEvidence:
    method: Method
    confidence: Confidence
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {
            "method": self.method.value,
            "confidence": self.confidence.value,
            "detail": self.detail,
        }


def _entry_payload(
    entry: ApiEntry, release_train: str | None, component: str | None
) -> dict[str, Any]:
    return {
        "id": entry.id,
        "symbol": entry.symbol,
        "kind": entry.kind.value,
        "area": entry.area,
        "status": entry.status.value,
        "source_id": entry.source_id,
        "confidence": entry.confidence.value,
        "sdk_version_id": entry.sdk_version_id,
        "release_train": release_train,
        "component": component,
        "description": entry.description,
        "notes": entry.notes,
    }


@dataclass(frozen=True, slots=True)
class MatchedApi:
    entry: ApiEntry
    release_train: str | None
    component: str | None
    evidence: tuple[ObservedEvidence, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = _entry_payload(self.entry, self.release_train, self.component)
        payload["evidence"] = [item.to_dict() for item in self.evidence]
        return payload


@dataclass(frozen=True, slots=True)
class UnobservedApi:
    entry: ApiEntry
    release_train: str | None
    component: str | None

    def to_dict(self) -> dict[str, Any]:
        return _entry_payload(self.entry, self.release_train, self.component)


@dataclass(frozen=True, slots=True)
class UnregisteredSymbol:
    symbol: str
    evidence: tuple[ObservedEvidence, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "evidence": [item.to_dict() for item in self.evidence],
        }


@dataclass(frozen=True, slots=True)
class SdkUsageReport:
    schema_version: str
    registry_version: str
    artifact: dict[str, Any]
    package: str
    version_name: str | None
    version_code: int | None
    engine: str
    matched: tuple[MatchedApi, ...]
    unobserved: tuple[UnobservedApi, ...]
    unregistered_symbols: tuple[UnregisteredSymbol, ...]
    counts: dict[str, int]
    limitations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema_version": self.schema_version,
            "registry_version": self.registry_version,
            "artifact": dict(self.artifact),
            "package": self.package,
            "version_name": self.version_name,
            "version_code": self.version_code,
            "engine": self.engine,
            "counts": dict(self.counts),
            "matched_entries": [row.to_dict() for row in self.matched],
            "unobserved_entries": [row.to_dict() for row in self.unobserved],
            "unregistered_symbols": [
                row.to_dict() for row in self.unregistered_symbols
            ],
            "limitations": list(self.limitations),
        }
        # Safety net over every string, matching the analyzer's report path.
        return cast("dict[str, Any]", redact_value(payload))


def _entry_sort_key(entry: ApiEntry) -> tuple[str, str, str, str, str]:
    return (
        entry.symbol.lower(),
        entry.symbol,
        entry.kind.value,
        entry.area,
        entry.id,
    )


def build_sdk_usage(analysis: ApkAnalysis, registry: SdkRegistry) -> SdkUsageReport:
    """Match observed artifact symbols against registry API entries."""
    by_symbol: dict[str, list[ObservedEvidence]] = {}
    for row in analysis.sdk_indicators.symbol_evidence:
        by_symbol.setdefault(row.symbol, []).append(
            ObservedEvidence(
                method=row.method,
                confidence=row.confidence,
                detail=row.detail,
            )
        )
    for items in by_symbol.values():
        items.sort(key=lambda item: (item.method.value, item.detail))

    registry_symbols = {entry.symbol for entry in registry.api_entries}
    matched: list[MatchedApi] = []
    unobserved: list[UnobservedApi] = []
    for entry in sorted(registry.api_entries, key=_entry_sort_key):
        version = (
            registry.get_version(entry.sdk_version_id)
            if entry.sdk_version_id is not None
            else None
        )
        release_train = version.release_train if version is not None else None
        component = version.component if version is not None else None
        evidence = by_symbol.get(entry.symbol)
        if evidence:
            matched.append(
                MatchedApi(
                    entry=entry,
                    release_train=release_train,
                    component=component,
                    evidence=tuple(evidence),
                )
            )
        else:
            unobserved.append(
                UnobservedApi(
                    entry=entry,
                    release_train=release_train,
                    component=component,
                )
            )

    unregistered: list[UnregisteredSymbol] = []
    for symbol in sorted(by_symbol, key=lambda value: (value.lower(), value)):
        if symbol in registry_symbols or not _SDK_FAMILY_SYMBOL.match(symbol):
            continue
        unregistered.append(
            UnregisteredSymbol(symbol=symbol, evidence=tuple(by_symbol[symbol]))
        )

    limitations = list(USAGE_LIMITATIONS)
    if analysis.sdk_indicators.symbol_evidence_truncated:
        limitations.append(
            "Analyzer symbol evidence was truncated at its ceiling before "
            "correlation; some observed symbols may be absent from this report."
        )

    manifest = analysis.manifest
    counts = {
        "registry_api_entries": len(registry.api_entries),
        "matched_entries": len(matched),
        "unobserved_entries": len(unobserved),
        "matched_evidence_rows": sum(len(row.evidence) for row in matched),
        "unregistered_symbols": len(unregistered),
        "observed_symbol_evidence_rows": len(analysis.sdk_indicators.symbol_evidence),
    }
    return SdkUsageReport(
        schema_version=SCHEMA_VERSION,
        registry_version=registry.registry_version,
        artifact=dict(analysis.artifact),
        package=manifest.package,
        version_name=manifest.version_name,
        version_code=manifest.version_code,
        engine=analysis.engine.engine,
        matched=tuple(matched),
        unobserved=tuple(unobserved),
        unregistered_symbols=tuple(unregistered),
        counts=counts,
        limitations=tuple(limitations),
    )
