"""Extract the structured manifest model from parsed AXML."""

from __future__ import annotations

from dataclasses import dataclass

from ..protocols.redaction import redact_text
from .axml import XmlNode
from .errors import ManifestError

ANDROID_MAIN = "android.intent.action.MAIN"
ANDROID_LAUNCHER = "android.intent.category.LAUNCHER"


@dataclass(frozen=True, slots=True)
class IntentData:
    scheme: str | None = None
    host: str | None = None
    port: str | None = None
    path: str | None = None
    path_prefix: str | None = None
    path_pattern: str | None = None
    mime_type: str | None = None


@dataclass(frozen=True, slots=True)
class IntentFilter:
    actions: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    data: tuple[IntentData, ...] = ()


@dataclass(frozen=True, slots=True)
class Component:
    kind: str
    name: str
    exported: bool | None = None
    intent_filters: tuple[IntentFilter, ...] = ()


@dataclass(frozen=True, slots=True)
class MetaData:
    name: str
    value: str | int | bool | None = None


@dataclass(frozen=True, slots=True)
class UsesFeature:
    name: str | None = None
    gl_es_version: str | None = None
    required: bool | None = None


@dataclass(frozen=True, slots=True)
class UsesNativeLibrary:
    name: str
    required: bool | None = None


@dataclass(frozen=True, slots=True)
class ManifestInfo:
    package: str
    version_name: str | None = None
    version_code: int | None = None
    min_sdk: int | str | None = None
    target_sdk: int | str | None = None
    compile_sdk: int | str | None = None
    application_name: str | None = None
    application_label: str | None = None
    permissions: tuple[str, ...] = ()
    components: tuple[Component, ...] = ()
    meta_data: tuple[MetaData, ...] = ()
    uses_features: tuple[UsesFeature, ...] = ()
    uses_native_libraries: tuple[UsesNativeLibrary, ...] = ()
    launcher_activity: str | None = None


def _text(value: object) -> str | None:
    if isinstance(value, str):
        return redact_text(value)
    if value is None:
        return None
    return redact_text(str(value))


def _int_or_raw(value: object) -> int | str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = redact_text(value)
        if stripped.isdigit():
            return int(stripped)
        return stripped
    return None


def _parse_meta_value(node: XmlNode) -> str | int | bool | None:
    value = node.get("android:value")
    if value is None:
        value = node.get("android:resource")
    if isinstance(value, str):
        return redact_text(value)
    return value


def _parse_intent_filter(node: XmlNode) -> IntentFilter:
    actions = tuple(
        str(a)
        for child in node.find_children("action")
        if (a := _text(child.get("android:name")))
    )
    categories = tuple(
        str(c)
        for child in node.find_children("category")
        if (c := _text(child.get("android:name")))
    )
    data_items: list[IntentData] = []
    for child in node.find_children("data"):
        data_items.append(
            IntentData(
                scheme=_text(child.get("android:scheme")),
                host=_text(child.get("android:host")),
                port=_text(child.get("android:port")),
                path=_text(child.get("android:path")),
                path_prefix=_text(child.get("android:pathPrefix")),
                path_pattern=_text(child.get("android:pathPattern")),
                mime_type=_text(child.get("android:mimeType")),
            )
        )
    return IntentFilter(actions=actions, categories=categories, data=tuple(data_items))


def _parse_component(node: XmlNode, kind: str) -> Component | None:
    name = _text(node.get("android:name"))
    if not name:
        return None
    exported_raw = node.get("android:exported")
    exported = exported_raw if isinstance(exported_raw, bool) else None
    filters = tuple(
        _parse_intent_filter(child) for child in node.find_children("intent-filter")
    )
    return Component(kind=kind, name=name, exported=exported, intent_filters=filters)


def extract_manifest(root: XmlNode) -> ManifestInfo:
    """Turn the parsed AXML root into a ManifestInfo, or raise ManifestError."""
    if root.name != "manifest":
        raise ManifestError(f"AXML root is <{root.name}>, expected <manifest>")
    package = _text(root.get("package"))
    if not package:
        raise ManifestError("manifest is missing the package attribute")

    uses_sdk = root.find_children("uses-sdk")
    sdk_node = uses_sdk[0] if uses_sdk else None
    min_sdk = _int_or_raw(sdk_node.get("android:minSdkVersion")) if sdk_node else None
    target_sdk = (
        _int_or_raw(sdk_node.get("android:targetSdkVersion")) if sdk_node else None
    )
    compile_sdk = _int_or_raw(root.get("android:compileSdkVersion"))
    if compile_sdk is None and sdk_node is not None:
        compile_sdk = _int_or_raw(sdk_node.get("android:compileSdkVersion"))

    permissions: list[str] = []
    for tag in ("uses-permission", "uses-permission-sdk-23"):
        for node in root.find_children(tag):
            name = _text(node.get("android:name"))
            if name and name not in permissions:
                permissions.append(name)

    components: list[Component] = []
    meta_data: list[MetaData] = []
    application_nodes = root.find_children("application")
    app_name: str | None = None
    app_label: str | None = None
    if application_nodes:
        application = application_nodes[0]
        app_name = _text(application.get("android:name"))
        app_label = _text(application.get("android:label"))
        for kind in ("activity", "activity-alias", "service", "receiver", "provider"):
            for node in application.find_children(kind):
                component = _parse_component(node, kind)
                if component is not None:
                    components.append(component)
        for node in application.find_children("meta-data"):
            name = _text(node.get("android:name"))
            if name:
                meta_data.append(MetaData(name=name, value=_parse_meta_value(node)))

    features: list[UsesFeature] = []
    for node in root.find_children("uses-feature"):
        name = _text(node.get("android:name"))
        gl = _text(node.get("android:glEsVersion"))
        required = node.get("android:required")
        features.append(
            UsesFeature(
                name=name,
                gl_es_version=gl,
                required=required if isinstance(required, bool) else None,
            )
        )

    native_libs: list[UsesNativeLibrary] = []
    for node in root.find_children("uses-native-library"):
        name = _text(node.get("android:name"))
        if not name:
            continue
        required = node.get("android:required")
        native_libs.append(
            UsesNativeLibrary(
                name=name,
                required=required if isinstance(required, bool) else None,
            )
        )

    launcher: str | None = None
    for component in components:
        if component.kind not in ("activity", "activity-alias"):
            continue
        for intent_filter in component.intent_filters:
            if (
                ANDROID_MAIN in intent_filter.actions
                and ANDROID_LAUNCHER in intent_filter.categories
            ):
                launcher = component.name
                break
        if launcher:
            break

    raw_version_code = root.get("android:versionCode")
    version_code = (
        raw_version_code
        if isinstance(raw_version_code, int) and not isinstance(raw_version_code, bool)
        else None
    )

    return ManifestInfo(
        package=package,
        version_name=_text(root.get("android:versionName")),
        version_code=version_code,
        min_sdk=min_sdk,
        target_sdk=target_sdk,
        compile_sdk=compile_sdk,
        application_name=app_name,
        application_label=app_label,
        permissions=tuple(permissions),
        components=tuple(components),
        meta_data=tuple(meta_data),
        uses_features=tuple(features),
        uses_native_libraries=tuple(native_libs),
        launcher_activity=launcher,
    )
