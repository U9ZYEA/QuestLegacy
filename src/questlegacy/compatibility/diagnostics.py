"""Structured diagnostics explaining unresolved compatibility evidence.

Every unknown or not_tested matrix cell carries a reason. A missing observation
never collapses into "broken", and a community report never gets promoted to
"confirmed_working" silently.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from ..research.confidence import Layer, Result
from .layers import (
    FirmwareComponent,
    LaunchPath,
    component_label,
    launch_path_label,
)


class DiagnosticCode(StrEnum):
    NO_FIRMWARE_PROFILES = "no_firmware_profiles"
    NO_APPLICATIONS_REGISTERED = "no_applications_registered"
    COMPONENT_UNKNOWN = "component_unknown"
    NO_SCOPED_OBSERVATION = "no_scoped_observation"
    CLAIM_SCOPE_INSUFFICIENT = "claim_scope_insufficient"
    OBSERVATION_UNKNOWN = "observation_unknown"
    OBSERVATION_NOT_TESTED = "observation_not_tested"
    COMMUNITY_REPORT_NOT_PROMOTED = "community_report_not_promoted"
    CONFLICTING_RESULTS = "conflicting_results"
    UNKNOWN_PROPAGATION = "unknown_propagation"
    SDK_V51_EXCLUDED = "sdk_v51_excluded"
    SDK_VERSION_MISSING = "sdk_version_missing"
    SDK_VERSION_UNPARSED = "sdk_version_unparsed"
    STORE_UI_ACCOUNT_DEPENDENCY = "store_ui_account_dependency"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: DiagnosticCode
    scope: str
    message: str
    firmware_id: str | None = None
    app_id: str | None = None
    layer: Layer | None = None
    component: FirmwareComponent | None = None
    observation_ids: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()


def _target(firmware_id: str | None, app_id: str | None) -> str:
    target = f"firmware {firmware_id}" if firmware_id is not None else "the seed"
    if app_id is not None:
        target += f" × application {app_id}"
    return target


def no_observation_diagnostic(
    firmware_id: str,
    app_id: str | None,
    layer: Layer,
    *,
    excluded_count: int = 0,
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    if excluded_count:
        detail = (
            f" {excluded_count} same-layer observation(s) target other scopes "
            "and were not applied."
        )
    else:
        detail = " No same-layer observation row exists for this scope."
    return Diagnostic(
        code=DiagnosticCode.NO_SCOPED_OBSERVATION,
        scope="cell",
        firmware_id=firmware_id,
        app_id=app_id,
        layer=layer,
        message=(
            f"No observation row matches {target} / layer {layer.value}."
            f"{detail} Missing evidence is recorded as unknown."
        ),
    )


def claim_scope_insufficient_diagnostic(
    firmware_id: str,
    app_id: str | None,
    layer: Layer,
    scope: str,
    observation_ids: Sequence[str],
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    ids = ", ".join(sorted(observation_ids))
    return Diagnostic(
        code=DiagnosticCode.CLAIM_SCOPE_INSUFFICIENT,
        scope="cell",
        firmware_id=firmware_id,
        app_id=app_id,
        layer=layer,
        observation_ids=tuple(sorted(observation_ids)),
        message=(
            f"Observation(s) {ids} on layer {layer.value} have scope {scope!r}, "
            f"which does not cover {target}; the cell stays unknown instead of "
            "applying an unscoped claim."
        ),
    )


def observation_unknown_diagnostic(
    firmware_id: str,
    app_id: str | None,
    layer: Layer,
    observation_ids: Sequence[str],
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    ids = ", ".join(sorted(observation_ids))
    return Diagnostic(
        code=DiagnosticCode.OBSERVATION_UNKNOWN,
        scope="cell",
        firmware_id=firmware_id,
        app_id=app_id,
        layer=layer,
        observation_ids=tuple(sorted(observation_ids)),
        message=(
            f"Applicable observation(s) {ids} for {target} / layer {layer.value} "
            "record result 'unknown'; compatibility remains unknown."
        ),
    )


def observation_not_tested_diagnostic(
    firmware_id: str,
    app_id: str | None,
    layer: Layer,
    observation_ids: Sequence[str],
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    ids = ", ".join(sorted(observation_ids))
    return Diagnostic(
        code=DiagnosticCode.OBSERVATION_NOT_TESTED,
        scope="cell",
        firmware_id=firmware_id,
        app_id=app_id,
        layer=layer,
        observation_ids=tuple(sorted(observation_ids)),
        message=(
            f"Applicable observation(s) {ids} for {target} / layer "
            f"{layer.value} record result 'not_tested'; no compatibility result "
            "exists yet."
        ),
    )


def community_report_diagnostic(
    firmware_id: str,
    app_id: str | None,
    layer: Layer,
    observation_ids: Sequence[str],
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    ids = ", ".join(sorted(observation_ids))
    return Diagnostic(
        code=DiagnosticCode.COMMUNITY_REPORT_NOT_PROMOTED,
        scope="cell",
        firmware_id=firmware_id,
        app_id=app_id,
        layer=layer,
        observation_ids=tuple(sorted(observation_ids)),
        message=(
            f"Layer {layer.value} for {target} has only community report "
            f"evidence ({ids}); community_reported is not promoted to "
            "confirmed_working."
        ),
    )


def conflicting_results_diagnostic(
    firmware_id: str,
    app_id: str | None,
    layer: Layer,
    observation_ids: Sequence[str],
    results: Sequence[Result],
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    names = ", ".join(sorted(result.value for result in results))
    ids = ", ".join(sorted(observation_ids))
    return Diagnostic(
        code=DiagnosticCode.CONFLICTING_RESULTS,
        scope="cell",
        firmware_id=firmware_id,
        app_id=app_id,
        layer=layer,
        observation_ids=tuple(sorted(observation_ids)),
        message=(
            f"Exact-scoped evidence for {target} / layer {layer.value} contains "
            f"both working and broken results ({names}; {ids}); the cell stays "
            "unknown rather than selecting one side."
        ),
    )


def component_unknown_diagnostic(
    firmware_id: str, component: FirmwareComponent
) -> Diagnostic:
    label = component_label(component)
    return Diagnostic(
        code=DiagnosticCode.COMPONENT_UNKNOWN,
        scope="component",
        firmware_id=firmware_id,
        component=component,
        message=(
            f"Firmware {firmware_id}: no component-level evidence for {label}; "
            "presence is recorded as unknown, not broken."
        ),
    )


def unknown_propagation_diagnostic(
    firmware_id: str,
    app_id: str | None,
    path: LaunchPath,
    blocking_layers: Sequence[Layer],
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    blockers = ", ".join(layer.value for layer in blocking_layers)
    label = launch_path_label(path)
    return Diagnostic(
        code=DiagnosticCode.UNKNOWN_PROPAGATION,
        scope="launch_path",
        firmware_id=firmware_id,
        app_id=app_id,
        message=(
            f"{label.capitalize()} path status for {target} propagates to "
            f"unknown because layer(s) {blockers} are unknown or not_tested."
        ),
    )


def store_ui_account_dependency_diagnostic(
    firmware_id: str,
    app_id: str | None,
    observation_ids: Sequence[str] = (),
) -> Diagnostic:
    target = _target(firmware_id, app_id)
    ids = tuple(sorted(observation_ids))
    suffix = f" Evidence: {', '.join(ids)}." if ids else ""
    return Diagnostic(
        code=DiagnosticCode.STORE_UI_ACCOUNT_DEPENDENCY,
        scope="launch_path",
        firmware_id=firmware_id,
        app_id=app_id,
        layer=Layer.STORE_UI,
        observation_ids=ids,
        message=(
            f"store_ui is unresolved for {target}. The library/launcher path "
            "depends on account state (meta-less provisioning can hide apps "
            "until a third-party launcher is used), while direct launch does "
            f"not require store_ui.{suffix}"
        ),
    )


def sdk_v51_excluded_diagnostic(
    firmware_id: str,
    application_id: str,
    sdk_version: str,
    observation_ids: Sequence[str] = (),
) -> Diagnostic:
    ids = tuple(sorted(observation_ids))
    citation = f" Evidence: {', '.join(ids)}." if ids else ""
    return Diagnostic(
        code=DiagnosticCode.SDK_V51_EXCLUDED,
        scope="application",
        firmware_id=firmware_id,
        app_id=application_id,
        observation_ids=ids,
        message=(
            f"Application {application_id} declares sdk_version {sdk_version!r}; "
            "SDK v51+ dropped Quest 1 support, so every firmware × layer cell "
            f"stays unknown by the hard filter.{citation}"
        ),
    )
