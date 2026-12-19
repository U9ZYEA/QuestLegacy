"""Self-checks over the built-in synthetic fixture corpus."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..adapters import (
    AdapterKind,
    ProbeProvenance,
    build_adapter_catalog,
    build_mock_adapters,
    default_synthetic_scenario,
    render_catalog_json,
    render_catalog_markdown,
    render_mock_probe_json,
    render_mock_probe_markdown,
    run_mock_scenario,
)
from ..apk.analyzer import analyze_apk
from ..apk.errors import ApkAnalysisError
from ..apk.evidence import Method
from ..apk.report import render_json, render_markdown
from ..compatibility import (
    ComponentPresence,
    build_application_matrix,
    build_firmware_matrix,
    build_quest1_fit,
    render_compatibility_json,
    render_compatibility_markdown,
    render_fit_json,
    render_fit_markdown,
)
from ..database.models import Application, Firmware
from ..protocols.redaction import REDACTED, has_sensitive
from ..protocols.report import (
    render_schema_catalog_json,
    render_schema_catalog_markdown,
    render_trace_json,
    render_trace_markdown,
)
from ..protocols.trace import parse_trace
from ..research.confidence import Confidence, Layer, ReproStatus, Result
from ..research.observations import Observation
from ..sdk import (
    build_sdk_usage,
    parse_registry,
    render_usage_json,
    render_usage_markdown,
)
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

        firmware = Firmware(
            id="v28-synth",
            version="28.0.0-synthetic",
            source_id="S-SYNTH",
            confidence=Confidence.OBSERVED,
            android_version="10 (synthetic)",
            runtime_version="28.0.0-synthetic-runtime",
        )
        in_scope_app = Application(
            id="A-SYNTH",
            package_name="com.example.synthetic.matrix",
            source_id="S-SYNTH",
            confidence=Confidence.OBSERVED,
            sdk_version="v28",
        )
        excluded_app = Application(
            id="A-V51",
            package_name="com.example.synthetic.v51",
            source_id="S-SYNTH",
            confidence=Confidence.DOCUMENTED,
            sdk_version="v51",
        )
        matrix_observations = (
            Observation(
                id="F-SYNTH-1",
                layer=Layer.APP_BACKEND,
                feature="synthetic scoped backend result",
                result=Result.CONFIRMED_WORKING,
                source_id="S-SYNTH",
                repro_status=ReproStatus.REPRODUCED,
                confidence=Confidence.OBSERVED,
                app_id="A-SYNTH",
                firmware_id="v28-synth",
                test_date="2026-12-18",
            ),
            Observation(
                id="F-SYNTH-2",
                layer=Layer.PLATFORM_INIT,
                feature="synthetic unscoped community report",
                result=Result.COMMUNITY_REPORTED,
                source_id="S-SYNTH",
                repro_status=ReproStatus.NOT_REPRODUCED,
                confidence=Confidence.REPORTED,
            ),
            Observation(
                id="F-SYNTH-3",
                layer=Layer.STORE_UI,
                feature="synthetic scoped store UI report",
                result=Result.COMMUNITY_REPORTED,
                source_id="S-SYNTH",
                repro_status=ReproStatus.NOT_REPRODUCED,
                confidence=Confidence.REPORTED,
                app_id="A-SYNTH",
                firmware_id="v28-synth",
            ),
            Observation(
                id="F-SYNTH-4",
                layer=Layer.SYSTEM,
                feature="synthetic v51 excluded app result",
                result=Result.CONFIRMED_WORKING,
                source_id="S-SYNTH",
                repro_status=ReproStatus.REPRODUCED,
                confidence=Confidence.OBSERVED,
                app_id="A-V51",
                firmware_id="v28-synth",
                test_date="2026-12-18",
            ),
        )
        firmware_matrix = build_firmware_matrix((firmware,), matrix_observations)
        application_matrix = build_application_matrix(
            (firmware,), (in_scope_app, excluded_app), matrix_observations
        )
        firmware_row = firmware_matrix.rows[0]
        components = {
            record.component.value: record for record in firmware_row.components
        }
        in_scope_row = next(
            row for row in application_matrix.rows if row.application_id == "A-SYNTH"
        )
        excluded_row = next(
            row for row in application_matrix.rows if row.application_id == "A-V51"
        )
        cell_index = {cell.layer: cell for cell in in_scope_row.cells}
        path_index = {path.path.value: path for path in in_scope_row.launch_paths}
        compat_json = render_compatibility_json(firmware_matrix, application_matrix)
        compat_md = render_compatibility_markdown(firmware_matrix, application_matrix)
        checks.append(
            CheckResult(
                "compatibility matrix unknown propagation",
                components["android_framework"].presence is ComponentPresence.PRESENT
                and components["oculus_runtime"].presence is ComponentPresence.PRESENT
                and components["platform_service"].presence is ComponentPresence.UNKNOWN
                and any(
                    diagnostic.code.value == "component_unknown"
                    for diagnostic in firmware_row.diagnostics
                )
                and cell_index[Layer.APP_BACKEND].status is Result.CONFIRMED_WORKING
                and cell_index[Layer.STORE_UI].status is Result.COMMUNITY_REPORTED
                and cell_index[Layer.ENTITLEMENT].status is Result.UNKNOWN
                and path_index["direct_launch"].status is Result.UNKNOWN
                and Layer.ENTITLEMENT in path_index["direct_launch"].blocking_layers
                and path_index["library_launcher"].status is Result.UNKNOWN
                and excluded_row.in_scope is False
                and all(cell.status is Result.UNKNOWN for cell in excluded_row.cells)
                and any(
                    diagnostic.code.value == "sdk_v51_excluded"
                    for diagnostic in excluded_row.diagnostics
                )
                and "component_unknown" in compat_md
                and "unknown_propagation" in compat_md
                and "sdk_v51_excluded" in compat_md
                and '"schema_version": "1"' in compat_json
                and render_compatibility_json(firmware_matrix, application_matrix)
                == compat_json
                and render_compatibility_markdown(firmware_matrix, application_matrix)
                == compat_md,
                "unknown cells propagate to unknown paths; community reports "
                "stay unconfirmed; v51 app excluded; diagnostics deterministic",
            )
        )

        catalog = build_adapter_catalog()
        scenario = default_synthetic_scenario()
        mock_adapters = build_mock_adapters(scenario)
        probe_report = run_mock_scenario(scenario)
        all_probes = [probe_report.session]
        for entry in probe_report.applications:
            all_probes.extend(
                [
                    entry.platform_init,
                    entry.entitlement,
                    entry.library,
                    entry.backend_auth,
                ]
            )
        unknown_probe = mock_adapters.platform_service.check_entitlement(
            "v28", "A-MISSING"
        )
        mismatch_probe = mock_adapters.account_session.probe_session("v99")
        catalog_json = render_catalog_json(catalog)
        catalog_md = render_catalog_markdown(catalog)
        mock_json = render_mock_probe_json(probe_report)
        mock_md = render_mock_probe_markdown(probe_report)
        checks.append(
            CheckResult(
                "adapter interfaces and simulated mock probes",
                len(catalog.interfaces) == 4
                and len(catalog.shipped_adapters) == 4
                and all(
                    adapter.kind is AdapterKind.MOCK
                    and not adapter.network_access
                    and not adapter.credential_storage
                    for adapter in catalog.shipped_adapters
                )
                and len(catalog.integration_requirements) >= 9
                and all(
                    probe.provenance is ProbeProvenance.SIMULATED
                    for probe in all_probes
                )
                and probe_report.session.state.value == "present"
                and probe_report.applications[0].platform_init.state.value
                == "initialized"
                and probe_report.applications[0].entitlement.state.value == "entitled"
                and probe_report.applications[0].entitlement.network_used is False
                and probe_report.applications[0].library.state.value == "visible"
                and probe_report.applications[0].backend_auth.state.value
                == "authenticated"
                and probe_report.applications[1].platform_init.state.value == "unknown"
                and probe_report.applications[1].entitlement.state.value == "unknown"
                and probe_report.applications[1].library.state.value == "unknown"
                and probe_report.applications[1].backend_auth.state.value == "unknown"
                and unknown_probe.state.value == "unknown"
                and mismatch_probe.state.value == "unknown"
                and "confirmed_working" not in mock_json
                and "confirmed_working" not in mock_md
                and not has_sensitive(catalog_json)
                and not has_sensitive(catalog_md)
                and not has_sensitive(mock_json)
                and not has_sensitive(mock_md)
                and render_catalog_json(catalog) == catalog_json
                and render_catalog_markdown(catalog) == catalog_md
                and render_mock_probe_json(probe_report) == mock_json
                and render_mock_probe_markdown(probe_report) == mock_md
                and "## Limitations" in mock_md
                and "simulated" in catalog_md,
                "four interfaces, mock-only adapters, simulated probes, "
                "unknown on missing targets; reports deterministic",
            )
        )

        usage_registry = parse_registry(
            {
                "registry_version": "synthetic-usage-1",
                "sdk_versions": [],
                "api_entries": [
                    {
                        "id": "API-SYNTH-INIT-ASYNC",
                        "symbol": "ovr_PlatformInitializeAndroidAsynchronous",
                        "kind": "function",
                        "area": "Platform SDK / Initialization",
                        "status": "documented",
                        "sdk_version_id": None,
                        "source_id": "S-12",
                        "confidence": "documented",
                        "description": "Synthetic fixture entry.",
                        "notes": None,
                    },
                    {
                        "id": "API-SYNTH-ENTITLEMENT",
                        "symbol": "ovr_Entitlement_GetIsViewerEntitled",
                        "kind": "function",
                        "area": "Platform SDK / Entitlement",
                        "status": "documented",
                        "sdk_version_id": None,
                        "source_id": "S-12",
                        "confidence": "documented",
                        "description": "Synthetic fixture entry.",
                        "notes": None,
                    },
                    {
                        "id": "API-SYNTH-UNOBSERVED",
                        "symbol": "ovr_NotInSyntheticFixture",
                        "kind": "function",
                        "area": "Platform SDK / Synthetic",
                        "status": "documented",
                        "sdk_version_id": None,
                        "source_id": "S-12",
                        "confidence": "documented",
                        "description": "Synthetic fixture entry.",
                        "notes": None,
                    },
                ],
            },
            context="synthetic usage registry",
        )
        usage = build_sdk_usage(analysis, usage_registry)
        usage_json = render_usage_json(usage)
        usage_md = render_usage_markdown(usage)
        matched_ids = {row.entry.id for row in usage.matched}
        unobserved_ids = {row.entry.id for row in usage.unobserved}
        unregistered = {row.symbol for row in usage.unregistered_symbols}
        init_row = next(
            row for row in usage.matched if row.entry.id == "API-SYNTH-INIT-ASYNC"
        )
        checks.append(
            CheckResult(
                "sdk usage correlation",
                matched_ids == {"API-SYNTH-INIT-ASYNC", "API-SYNTH-ENTITLEMENT"}
                and unobserved_ids == {"API-SYNTH-UNOBSERVED"}
                and {
                    "ovr_PlatformInitializeLegacy",
                    "ovr_User_GetLoggedInUser",
                }
                <= unregistered
                and any(
                    item.method is Method.DEX_METHOD_REFERENCE
                    for item in init_row.evidence
                )
                and any(item.method is Method.ELF_SYMBOL for item in init_row.evidence)
                and usage.counts["matched_entries"] == 2
                and usage.counts["unobserved_entries"] == 1
                and not has_sensitive(usage_json)
                and not has_sensitive(usage_md)
                and SYNTHETIC_TOKEN not in usage_json
                and SYNTHETIC_TOKEN not in usage_md
                and render_usage_json(usage) == usage_json
                and render_usage_markdown(usage) == usage_md
                and "## Limitations" in usage_md
                and "Unobserved documented API entries" in usage_md,
                "exact symbol match with method provenance; unregistered "
                "symbols flagged; reports deterministic",
            )
        )

        fit = build_quest1_fit(analysis, sdk_version="28.0")
        fit_blocked = build_quest1_fit(analysis, sdk_version="51.0")
        fit_json = render_fit_json(fit)
        fit_md = render_fit_markdown(fit)
        fit_checks = {check.id: check for check in fit.checks}
        checks.append(
            CheckResult(
                "quest1 fit triage",
                fit.overall.value == "no_static_blocker"
                and fit_checks["min_sdk"].status.value == "pass"
                and fit_checks["native_abi"].status.value == "pass"
                and fit_checks["sdk_major"].status.value == "pass"
                and fit_checks["declared_devices"].status.value == "unknown"
                and fit_blocked.overall.value == "blocked"
                and fit_blocked.sdk_major == 51
                and fit.counts["server_families"] >= 2
                and not has_sensitive(fit_json)
                and not has_sensitive(fit_md)
                and SYNTHETIC_TOKEN not in fit_json
                and SYNTHETIC_TOKEN not in fit_md
                and render_fit_json(fit) == fit_json
                and render_fit_markdown(fit) == fit_md
                and "## Checks" in fit_md
                and "## Server surface" in fit_md
                and "## Limitations" in fit_md,
                "static gates triaged; v51 blocks; server surface grouped; "
                "reports deterministic",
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
