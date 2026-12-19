"""Layer ordering, launch-path axes, and firmware component vocabulary.

The observation layer vocabulary itself lives in research.confidence.Layer and is
mirrored in SQLite CHECK constraints. This module defines the orderings and
extra axes used by the compatibility matrices without creating a second layer
enum.
"""

from __future__ import annotations

from enum import StrEnum

from ..research.confidence import Layer

MATRIX_LAYERS: tuple[Layer, ...] = (
    Layer.SYSTEM,
    Layer.DEVICE_SESSION,
    Layer.PLATFORM_INIT,
    Layer.ENTITLEMENT,
    Layer.APP_BACKEND,
    Layer.STORE_UI,
)

# Direct launch does not depend on the store/launcher surface. The library and
# launcher path does, which is the explicit axis from report section 4.2.
DIRECT_LAUNCH_LAYERS: tuple[Layer, ...] = (
    Layer.SYSTEM,
    Layer.DEVICE_SESSION,
    Layer.PLATFORM_INIT,
    Layer.ENTITLEMENT,
    Layer.APP_BACKEND,
)
LIBRARY_LAUNCHER_LAYERS: tuple[Layer, ...] = DIRECT_LAUNCH_LAYERS + (Layer.STORE_UI,)


class LaunchPath(StrEnum):
    DIRECT_LAUNCH = "direct_launch"
    LIBRARY_LAUNCHER = "library_launcher"


class ComponentPresence(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"
    UNKNOWN = "unknown"


class FirmwareComponent(StrEnum):
    ANDROID_FRAMEWORK = "android_framework"
    OCULUS_RUNTIME = "oculus_runtime"
    PLATFORM_SERVICE = "platform_service"
    STORE_LAUNCHER = "store_launcher"
    ACCOUNT_COMPANION = "account_companion"
    UPDATER = "updater"
    SYSTEM_UI = "system_ui"
    SOCIAL_PARTIES = "social_parties"


COMPONENT_ORDER: tuple[FirmwareComponent, ...] = (
    FirmwareComponent.ANDROID_FRAMEWORK,
    FirmwareComponent.OCULUS_RUNTIME,
    FirmwareComponent.PLATFORM_SERVICE,
    FirmwareComponent.STORE_LAUNCHER,
    FirmwareComponent.ACCOUNT_COMPANION,
    FirmwareComponent.UPDATER,
    FirmwareComponent.SYSTEM_UI,
    FirmwareComponent.SOCIAL_PARTIES,
)

COMPONENT_LABELS: dict[FirmwareComponent, str] = {
    FirmwareComponent.ANDROID_FRAMEWORK: "Android framework",
    FirmwareComponent.OCULUS_RUNTIME: "Oculus Runtime",
    FirmwareComponent.PLATFORM_SERVICE: "Platform Service",
    FirmwareComponent.STORE_LAUNCHER: "Store/launcher",
    FirmwareComponent.ACCOUNT_COMPANION: "Account/companion",
    FirmwareComponent.UPDATER: "Updater",
    FirmwareComponent.SYSTEM_UI: "System UI",
    FirmwareComponent.SOCIAL_PARTIES: "Social/parties",
}

# Dependencies encode report section 5.3's component chain:
# Android framework -> Oculus Runtime -> Platform Service -> Store/launcher,
# Account/companion, Updater, System UI, Social/parties.
FIRMWARE_COMPONENT_DEPENDENCIES: dict[
    FirmwareComponent, tuple[FirmwareComponent, ...]
] = {
    FirmwareComponent.ANDROID_FRAMEWORK: (),
    FirmwareComponent.OCULUS_RUNTIME: (FirmwareComponent.ANDROID_FRAMEWORK,),
    FirmwareComponent.PLATFORM_SERVICE: (
        FirmwareComponent.ANDROID_FRAMEWORK,
        FirmwareComponent.OCULUS_RUNTIME,
    ),
    FirmwareComponent.STORE_LAUNCHER: (
        FirmwareComponent.PLATFORM_SERVICE,
        FirmwareComponent.ACCOUNT_COMPANION,
    ),
    FirmwareComponent.ACCOUNT_COMPANION: (FirmwareComponent.PLATFORM_SERVICE,),
    FirmwareComponent.UPDATER: (FirmwareComponent.ANDROID_FRAMEWORK,),
    FirmwareComponent.SYSTEM_UI: (FirmwareComponent.ANDROID_FRAMEWORK,),
    FirmwareComponent.SOCIAL_PARTIES: (
        FirmwareComponent.PLATFORM_SERVICE,
        FirmwareComponent.ACCOUNT_COMPANION,
    ),
}


def component_label(component: FirmwareComponent) -> str:
    return COMPONENT_LABELS[component]


def launch_path_layers(path: LaunchPath) -> tuple[Layer, ...]:
    if path is LaunchPath.DIRECT_LAUNCH:
        return DIRECT_LAUNCH_LAYERS
    return LIBRARY_LAUNCHER_LAYERS


def launch_path_label(path: LaunchPath) -> str:
    if path is LaunchPath.DIRECT_LAUNCH:
        return "direct launch"
    return "library/launcher"
