"""Per-firmware component model (report section 5.3).

Only fields actually present in the firmware profile are allowed to claim a
component is present. Everything else is unknown, with a diagnostic naming the
missing evidence; unknown never collapses to absent or broken.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..database.models import Firmware
from ..research.confidence import Confidence
from .diagnostics import Diagnostic, component_unknown_diagnostic
from .layers import (
    COMPONENT_LABELS,
    COMPONENT_ORDER,
    FIRMWARE_COMPONENT_DEPENDENCIES,
    ComponentPresence,
    FirmwareComponent,
    component_label,
)


@dataclass(frozen=True, slots=True)
class FirmwareComponentRecord:
    component: FirmwareComponent
    label: str
    presence: ComponentPresence
    version: str | None
    depends_on: tuple[FirmwareComponent, ...]
    dependency_labels: tuple[str, ...]
    source_ids: tuple[str, ...]
    observation_ids: tuple[str, ...]
    confidence: Confidence | None
    notes: str


def build_firmware_components(
    firmware: Firmware,
) -> tuple[FirmwareComponentRecord, ...]:
    records: list[FirmwareComponentRecord] = []
    for component in COMPONENT_ORDER:
        depends_on = FIRMWARE_COMPONENT_DEPENDENCIES[component]
        presence = ComponentPresence.UNKNOWN
        version: str | None = None
        source_ids: tuple[str, ...] = ()
        confidence: Confidence | None = None

        if component is FirmwareComponent.ANDROID_FRAMEWORK and (
            firmware.android_version is not None
        ):
            presence = ComponentPresence.PRESENT
            version = firmware.android_version
            source_ids = (firmware.source_id,)
            confidence = firmware.confidence
            notes = "Derived from the firmware profile android_version field."
        elif component is FirmwareComponent.OCULUS_RUNTIME and (
            firmware.runtime_version is not None
        ):
            presence = ComponentPresence.PRESENT
            version = firmware.runtime_version
            source_ids = (firmware.source_id,)
            confidence = firmware.confidence
            notes = "Derived from the firmware profile runtime_version field."
        elif component in (
            FirmwareComponent.ANDROID_FRAMEWORK,
            FirmwareComponent.OCULUS_RUNTIME,
        ):
            field_name = (
                "android_version"
                if component is FirmwareComponent.ANDROID_FRAMEWORK
                else "runtime_version"
            )
            notes = (
                f"Firmware profile field {field_name} is not populated; "
                "presence is unknown, not broken."
            )
        else:
            notes = (
                "No component-level evidence field or observation is recorded "
                "for this firmware; presence is unknown, not broken."
            )

        records.append(
            FirmwareComponentRecord(
                component=component,
                label=COMPONENT_LABELS[component],
                presence=presence,
                version=version,
                depends_on=depends_on,
                dependency_labels=tuple(
                    component_label(dependency) for dependency in depends_on
                ),
                source_ids=source_ids,
                observation_ids=(),
                confidence=confidence,
                notes=notes,
            )
        )
    return tuple(records)


def component_diagnostics(
    firmware: Firmware, components: tuple[FirmwareComponentRecord, ...]
) -> tuple[Diagnostic, ...]:
    return tuple(
        component_unknown_diagnostic(firmware.id, record.component)
        for record in components
        if record.presence is ComponentPresence.UNKNOWN
    )
