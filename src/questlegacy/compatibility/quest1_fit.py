"""Static Quest 1 fit triage for a supplied APK.

This is a triage report, not a compatibility result. It checks the artifact for
observable gates that would prevent a Quest 1 (v28, Android 10 / API 29) install
or exclude it from the documented SDK support window, and summarizes the
server-facing endpoint surface. No gate is promoted to a runtime claim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, cast

from ..apk.analyzer import ApkAnalysis
from ..apk.endpoint_detector import Endpoint
from ..protocols.redaction import redact_text, redact_value
from .application_matrix import SDK_V51_DROP_MAJOR, parse_sdk_major

SCHEMA_VERSION = "1"

# Seeded firmware v28 is Android 10 (API 29). A higher minSdk cannot install.
QUEST1_ANDROID_API = 29
QUEST1_ABIS = frozenset({"arm64-v8a", "armeabi-v7a"})
QUEST1_DEVICE_TOKENS = frozenset({"quest", "monterey"})
DEVICE_METADATA_KEY = "com.oculus.supporteddevices"
MAX_SERVER_EXAMPLES = 10
MAX_SERVER_FAMILIES = 20

FIT_LIMITATIONS = (
    (
        "Static triage only: no install, launch, render, input, performance, "
        "or runtime compatibility test is performed."
    ),
    (
        "The minSdk gate compares the manifest value with Android API 29 from "
        "the seeded v28 profile; it does not prove the app runs on that build."
    ),
    (
        "The ABI gate only checks that an ARM ABI directory is present; it "
        "does not verify native dependencies, 32/64-bit pairing, or loadability."
    ),
    (
        "An SDK version must be supplied by the caller. It is never inferred "
        "from symbol presence, and a version below v51 is not proof of Quest 1 "
        "support."
    ),
    (
        "The declared-device metadata is a distribution signal, not a runtime "
        "guarantee; absent metadata leaves the check unknown."
    ),
    (
        "Server endpoints are literal string candidates from the artifact. No "
        "DNS, TLS, authentication, version check, or connectivity test is made."
    ),
    (
        "Official game servers are controlled by their operators; a client-side "
        "tool cannot make a server accept a device or build it rejects."
    ),
    (
        "No credential, entitlement, platform-service, or device-attestation "
        "bypass is performed or recommended by this report."
    ),
    (
        "At most 20 host families and 10 example URLs per family are rendered; "
        "full endpoint rows remain in the analyzer report."
    ),
)


class FitStatus(StrEnum):
    PASS = "pass"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class FitOverall(StrEnum):
    BLOCKED = "blocked"
    NO_STATIC_BLOCKER = "no_static_blocker"


@dataclass(frozen=True, slots=True)
class FitCheck:
    id: str
    label: str
    status: FitStatus
    observed: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "label": self.label,
            "status": self.status.value,
            "observed": self.observed,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class ServerFamily:
    family: str
    endpoint_count: int
    host_count: int
    examples: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "family": self.family,
            "endpoint_count": self.endpoint_count,
            "host_count": self.host_count,
            "examples": list(self.examples),
        }


@dataclass(frozen=True, slots=True)
class Quest1FitReport:
    schema_version: str
    artifact: dict[str, Any]
    package: str
    version_name: str | None
    version_code: int | None
    engine: str
    sdk_version: str | None
    sdk_major: int | None
    overall: FitOverall
    checks: tuple[FitCheck, ...]
    server_families: tuple[ServerFamily, ...]
    counts: dict[str, int]
    limitations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema_version": self.schema_version,
            "artifact": dict(self.artifact),
            "package": self.package,
            "version_name": self.version_name,
            "version_code": self.version_code,
            "engine": self.engine,
            "sdk_version": self.sdk_version,
            "sdk_major": self.sdk_major,
            "overall": self.overall.value,
            "checks": [check.to_dict() for check in self.checks],
            "server_families": [family.to_dict() for family in self.server_families],
            "counts": dict(self.counts),
            "limitations": list(self.limitations),
        }
        return cast("dict[str, Any]", redact_value(payload))


def _observed(value: object) -> str:
    if value is None:
        return "-"
    return redact_text(str(value))


def _parse_min_sdk(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _min_sdk_check(analysis: ApkAnalysis) -> FitCheck:
    raw = analysis.manifest.min_sdk
    parsed = _parse_min_sdk(raw)
    observed = _observed(raw)
    if parsed is None:
        return FitCheck(
            id="min_sdk",
            label="Android minSdk",
            status=FitStatus.UNKNOWN,
            observed=observed,
            detail=(
                "Manifest has no numeric minSdkVersion; installation on the "
                "v28 Android 10 profile cannot be evaluated."
            ),
        )
    if parsed > QUEST1_ANDROID_API:
        return FitCheck(
            id="min_sdk",
            label="Android minSdk",
            status=FitStatus.BLOCKED,
            observed=observed,
            detail=(
                f"minSdk {parsed} exceeds Android API {QUEST1_ANDROID_API} "
                "from the seeded v28 profile; the package cannot install there."
            ),
        )
    return FitCheck(
        id="min_sdk",
        label="Android minSdk",
        status=FitStatus.PASS,
        observed=observed,
        detail=(
            f"minSdk {parsed} is at or below Android API {QUEST1_ANDROID_API}; "
            "installability is not runtime compatibility."
        ),
    )


def _abi_check(analysis: ApkAnalysis) -> tuple[FitCheck, tuple[str, ...]]:
    abis = tuple(sorted({library.abi for library in analysis.native_libraries}))
    if not abis:
        return (
            FitCheck(
                id="native_abi",
                label="Native ABI",
                status=FitStatus.NOT_APPLICABLE,
                observed="-",
                detail=(
                    "No native libraries were observed; the ABI gate does not "
                    "apply to a DEX-only package."
                ),
            ),
            abis,
        )
    if any(abi in QUEST1_ABIS for abi in abis):
        return (
            FitCheck(
                id="native_abi",
                label="Native ABI",
                status=FitStatus.PASS,
                observed=", ".join(abis),
                detail=(
                    "An ARM ABI directory is present; native dependency and "
                    "loadability checks were not performed."
                ),
            ),
            abis,
        )
    return (
        FitCheck(
            id="native_abi",
            label="Native ABI",
            status=FitStatus.BLOCKED,
            observed=", ".join(abis),
            detail=(
                "No Quest 1 ARM ABI directory (arm64-v8a or armeabi-v7a) was "
                "observed; only non-ARM native libraries are present."
            ),
        ),
        abis,
    )


def _sdk_check(sdk_version: str | None) -> tuple[FitCheck, int | None]:
    if sdk_version is None or not sdk_version.strip():
        return (
            FitCheck(
                id="sdk_major",
                label="Platform SDK major",
                status=FitStatus.UNKNOWN,
                observed="-",
                detail=(
                    "No SDK version was supplied. It is not inferred from "
                    "symbol presence; pass --sdk-version when the build "
                    "metadata names it."
                ),
            ),
            None,
        )
    major = parse_sdk_major(sdk_version)
    if major is None:
        return (
            FitCheck(
                id="sdk_major",
                label="Platform SDK major",
                status=FitStatus.UNKNOWN,
                observed=_observed(sdk_version),
                detail=(
                    "The supplied SDK version has no numeric major; the v51+ "
                    "Quest 1 exclusion filter cannot be evaluated."
                ),
            ),
            None,
        )
    if major >= SDK_V51_DROP_MAJOR:
        return (
            FitCheck(
                id="sdk_major",
                label="Platform SDK major",
                status=FitStatus.BLOCKED,
                observed=_observed(sdk_version),
                detail=(
                    f"SDK major {major} is at or above v{SDK_V51_DROP_MAJOR}, "
                    "the documented Quest 1 support drop (observation F-010)."
                ),
            ),
            major,
        )
    return (
        FitCheck(
            id="sdk_major",
            label="Platform SDK major",
            status=FitStatus.PASS,
            observed=_observed(sdk_version),
            detail=(
                f"SDK major {major} is below v{SDK_V51_DROP_MAJOR}; this "
                "avoids the documented exclusion but is not a support claim."
            ),
        ),
        major,
    )


def _device_check(analysis: ApkAnalysis) -> FitCheck:
    metadata = {item.name.lower(): item.value for item in analysis.manifest.meta_data}
    raw = metadata.get(DEVICE_METADATA_KEY)
    if raw is None:
        return FitCheck(
            id="declared_devices",
            label="Declared devices",
            status=FitStatus.UNKNOWN,
            observed="-",
            detail=(
                "No com.oculus.supportedDevices metadata was observed; the "
                "manifest does not state a device list."
            ),
        )
    text = _observed(raw)
    tokens = {token for token in re.split(r"[|,;\s]+", text.lower()) if token}
    if tokens & QUEST1_DEVICE_TOKENS:
        return FitCheck(
            id="declared_devices",
            label="Declared devices",
            status=FitStatus.PASS,
            observed=text,
            detail=(
                "The declared device list includes a Quest 1 token; this is a "
                "distribution signal, not a runtime guarantee."
            ),
        )
    return FitCheck(
        id="declared_devices",
        label="Declared devices",
        status=FitStatus.UNKNOWN,
        observed=text,
        detail=(
            "The declared device list does not include quest or monterey; it "
            "may affect store distribution but is not proof of runtime failure."
        ),
    )


def _server_families(
    endpoints: tuple[Endpoint, ...],
) -> tuple[ServerFamily, ...]:
    grouped: dict[str, list[Endpoint]] = {}
    for endpoint in endpoints:
        grouped.setdefault(endpoint.family, []).append(endpoint)
    families: list[ServerFamily] = []
    for family in sorted(grouped)[:MAX_SERVER_FAMILIES]:
        items = sorted(grouped[family], key=lambda item: (item.host, item.value))
        hosts = {item.host for item in items}
        examples = tuple(_observed(item.value) for item in items[:MAX_SERVER_EXAMPLES])
        families.append(
            ServerFamily(
                family=family,
                endpoint_count=len(items),
                host_count=len(hosts),
                examples=examples,
            )
        )
    return tuple(families)


def _overall(checks: tuple[FitCheck, ...]) -> FitOverall:
    if any(check.status is FitStatus.BLOCKED for check in checks):
        return FitOverall.BLOCKED
    return FitOverall.NO_STATIC_BLOCKER


def build_quest1_fit(
    analysis: ApkAnalysis, *, sdk_version: str | None = None
) -> Quest1FitReport:
    """Build a static Quest 1 triage report from an APK analysis."""
    supplied_sdk = sdk_version.strip() if sdk_version and sdk_version.strip() else None
    min_sdk_check = _min_sdk_check(analysis)
    abi_check, abis = _abi_check(analysis)
    sdk_check, sdk_major = _sdk_check(supplied_sdk)
    device_check = _device_check(analysis)
    checks = (min_sdk_check, abi_check, sdk_check, device_check)

    manifest = analysis.manifest
    server_families = _server_families(analysis.endpoints)
    counts = {
        "native_libraries": len(analysis.native_libraries),
        "native_abis": len(abis),
        "endpoints": len(analysis.endpoints),
        "server_families": len(server_families),
        "sdk_symbol_evidence_rows": len(analysis.sdk_indicators.symbol_evidence),
    }
    return Quest1FitReport(
        schema_version=SCHEMA_VERSION,
        artifact=dict(analysis.artifact),
        package=manifest.package,
        version_name=manifest.version_name,
        version_code=manifest.version_code,
        engine=analysis.engine.engine,
        sdk_version=supplied_sdk,
        sdk_major=sdk_major,
        overall=_overall(checks),
        checks=checks,
        server_families=server_families,
        counts=counts,
        limitations=FIT_LIMITATIONS,
    )
