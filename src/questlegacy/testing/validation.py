"""Self-checks over the built-in synthetic fixture corpus."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..apk.analyzer import analyze_apk
from ..apk.errors import ApkAnalysisError
from ..apk.report import render_json, render_markdown
from ..protocols.redaction import REDACTED, has_sensitive
from ..protocols.report import (
    render_schema_catalog_json,
    render_schema_catalog_markdown,
    render_trace_json,
    render_trace_markdown,
)
from ..protocols.trace import parse_trace
from .synthetic import (
    SYNTHETIC_JWT,
    SYNTHETIC_TOKEN,
    build_malformed_corpus,
    build_synthetic_apk,
)


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


def _write_apk(directory: Path, name: str, data: bytes) -> Path:
    path = directory / name
    path.write_bytes(data)
    return path


def _analyze_synthetic(directory: Path):
    path = _write_apk(directory, "synthetic_game.apk", build_synthetic_apk())
    return analyze_apk(path)


def validate_fixtures() -> tuple[CheckResult, ...]:
    checks: list[CheckResult] = []
    with tempfile.TemporaryDirectory(prefix="questlegacy-fixtures-") as tmp:
        directory = Path(tmp)
        try:
            analysis = _analyze_synthetic(directory)
        except Exception as exc:  # noqa: BLE001 - crash detector; reported as a failed check
            return (
                CheckResult(
                    "synthetic apk analysis",
                    False,
                    f"{type(exc).__name__}: {exc}",
                ),
            )

        manifest = analysis.manifest
        checks.append(
            CheckResult(
                "synthetic manifest",
                manifest.package == "com.example.synthetic.game"
                and manifest.version_name == "1.2.3"
                and manifest.version_code == 42
                and manifest.min_sdk == 29
                and manifest.target_sdk == 29
                and manifest.launcher_activity
                == "com.example.synthetic.game.MainActivity"
                and "android.permission.INTERNET" in manifest.permissions
                and any(c.kind == "activity" for c in manifest.components)
                and any(
                    m.name == "com.example.synthetic.CONFIG" for m in manifest.meta_data
                )
                and len(manifest.uses_features) == 2
                and len(manifest.uses_native_libraries) == 1,
                "package, versions, sdk levels, permissions, components, meta-data",
            )
        )

        engine = analysis.engine
        checks.append(
            CheckResult(
                "synthetic engine detection",
                engine.engine == "unity"
                and "il2cpp" in engine.components
                and "unity_runtime" in engine.components
                and any(m.value.endswith("libil2cpp.so") for m in engine.markers),
                f"engine={engine.engine} components={list(engine.components)}",
            )
        )

        sdk = analysis.sdk_indicators
        init_string = next(
            (m for m in sdk.string_presence if m.pattern == "ovr_PlatformInitialize*"),
            None,
        )
        init_method = next(
            (m for m in sdk.method_presence if m.pattern == "ovr_PlatformInitialize*"),
            None,
        )
        entitlement_method = next(
            (
                m
                for m in sdk.method_presence
                if m.pattern == "ovr_Entitlement_GetIsViewerEntitled"
            ),
            None,
        )
        oculus_types = next(
            (m for m in sdk.type_presence if m.pattern == "com.oculus.*"), None
        )
        checks.append(
            CheckResult(
                "synthetic DEX string/type/method separation",
                init_string is not None
                and init_string.count >= 2
                and init_method is not None
                and init_method.count == 1
                and "ovr_PlatformInitializeLegacy" in init_string.examples
                and entitlement_method is not None
                and oculus_types is not None
                and oculus_types.count >= 2
                and sdk.totals["ovr_method_symbols"] >= 3,
                "literal string presence counted separately from method/type tables",
            )
        )

        libs = {lib.path: lib for lib in analysis.native_libraries}
        arm64 = libs.get("lib/arm64-v8a/libovrplatformloader.so")
        arm32 = libs.get("lib/armeabi-v7a/libovrplatformloader.so")
        sdk_lib_names = {f.value for f in sdk.native_libraries}
        checks.append(
            CheckResult(
                "synthetic ELF + native SDK libraries",
                arm64 is not None
                and arm64.info.bitness == 64
                and arm64.info.machine == "aarch64"
                and arm64.info.soname == "libovrplatformloader.so"
                and "libdl.so" in arm64.info.needed
                and arm64.info.exported_symbol_count == 3
                and arm32 is not None
                and arm32.info.bitness == 32
                and arm32.info.machine == "arm"
                and arm32.info.exported_symbol_count == 1
                and "libovrplatformloader.so" in sdk_lib_names
                and len(sdk.native_symbols) >= 3,
                f"{len(libs)} libraries parsed, both bitnesses",
            )
        )

        json_report = render_json(analysis)
        markdown_report = render_markdown(analysis)
        families = {endpoint.family for endpoint in analysis.endpoints}
        query_endpoint = next(
            (
                e
                for e in analysis.endpoints
                if e.host == "api.example.com" and "access_token" in e.value
            ),
            None,
        )
        checks.append(
            CheckResult(
                "synthetic endpoints + redaction",
                "graph.oculus.com" in families
                and "third_party" in families
                and any(e.host == "api.example.net" for e in analysis.endpoints)
                and query_endpoint is not None
                and REDACTED in query_endpoint.value
                and SYNTHETIC_TOKEN not in json_report
                and SYNTHETIC_TOKEN not in markdown_report
                and "oc_www_at" not in json_report
                and SYNTHETIC_JWT not in json_report
                and analysis.redactions_applied >= 1
                and render_json(analysis) == json_report
                and render_markdown(analysis) == markdown_report
                and "## Limitations" in markdown_report,
                "credential-shaped values redacted; reports deterministic",
            )
        )

        trace = parse_trace(
            {
                "schema_version": "1",
                "trace_id": "TRACE-VALID-001",
                "source_id": "S-13",
                "confidence": "documented",
                "synthetic": True,
                "notes": f"oc_www_at={SYNTHETIC_TOKEN}",
                "events": [
                    {
                        "seq": 1,
                        "direction": "request",
                        "operation": "user_get_logged_in_user",
                        "payload": {},
                    },
                    {
                        "seq": 2,
                        "direction": "response",
                        "operation": "platform_message",
                        "payload": {
                            "message_type": "ovrMessage_User_GetLoggedInUser",
                            "is_error": True,
                            "request_id": 1,
                        },
                    },
                    {
                        "seq": 3,
                        "direction": "request",
                        "operation": "verify_entitlement",
                        "payload": {
                            "app_id": "1234567890",
                            "user_id": f"user-oc_www_at={SYNTHETIC_TOKEN}",
                            "access_token": SYNTHETIC_TOKEN,
                        },
                    },
                    {
                        "seq": 4,
                        "direction": "response",
                        "operation": "verify_entitlement",
                        "payload": {"success": True, "grant_time": 1700000000},
                    },
                ],
            }
        )
        trace_json = render_trace_json(trace)
        trace_md = render_trace_markdown(trace)
        catalog_json = render_schema_catalog_json()
        catalog_md = render_schema_catalog_markdown()
        checks.append(
            CheckResult(
                "protocol trace redaction",
                SYNTHETIC_TOKEN not in trace_json
                and SYNTHETIC_TOKEN not in trace_md
                and REDACTED in trace_json
                and not has_sensitive(trace_json)
                and not has_sensitive(trace_md)
                and not has_sensitive(catalog_json)
                and not has_sensitive(catalog_md)
                and render_trace_json(trace) == trace_json
                and render_trace_markdown(trace) == trace_md
                and "## Limitations" in trace_md,
                "typed trace parsed, credential-shaped values redacted; reports deterministic",
            )
        )

        for case in build_malformed_corpus():
            path = _write_apk(directory, f"{case.name}.apk", case.data)
            try:
                case_analysis = analyze_apk(path, case.limits)
            except ApkAnalysisError as exc:
                if case.expected in ("container_error", "manifest_error"):
                    checks.append(
                        CheckResult(
                            f"malformed:{case.name}",
                            True,
                            f"rejected cleanly ({type(exc).__name__})",
                        )
                    )
                else:
                    checks.append(
                        CheckResult(
                            f"malformed:{case.name}",
                            False,
                            f"expected {case.expected}, got {type(exc).__name__}: {exc}",
                        )
                    )
            except Exception as exc:  # noqa: BLE001 - crash detector over untrusted bytes
                checks.append(
                    CheckResult(
                        f"malformed:{case.name}",
                        False,
                        f"unhandled {type(exc).__name__}: {exc}",
                    )
                )
            else:
                if case.expected == "issue_recorded":
                    stages = {issue.stage for issue in case_analysis.issues}
                    checks.append(
                        CheckResult(
                            f"malformed:{case.name}",
                            case.issue_stage in stages,
                            f"issues={sorted(stages)}",
                        )
                    )
                else:
                    checks.append(
                        CheckResult(
                            f"malformed:{case.name}",
                            False,
                            f"expected {case.expected}, analysis succeeded",
                        )
                    )

    return tuple(checks)
