from __future__ import annotations

import struct

import pytest

from questlegacy.apk.axml import parse_axml
from questlegacy.apk.errors import AxmlError, ManifestError
from questlegacy.apk.manifest import extract_manifest
from questlegacy.testing.synthetic import (
    ANDROID_NS,
    AxmlAttr,
    AxmlElement,
    build_axml,
    build_manifest,
)


def _sample_root() -> AxmlElement:
    return AxmlElement(
        "manifest",
        (
            AxmlAttr(None, "package", "com.example.axml"),
            AxmlAttr(ANDROID_NS, "versionName", "9.9"),
            AxmlAttr(ANDROID_NS, "versionCode", 99),
        ),
        (
            AxmlElement(
                "application",
                (AxmlAttr(ANDROID_NS, "debuggable", True),),
                (AxmlElement("service", (AxmlAttr(ANDROID_NS, "name", "Svc"),)),),
            ),
        ),
    )


@pytest.mark.parametrize("utf8", [True, False])
def test_axml_roundtrip_utf8_and_utf16(utf8: bool) -> None:
    root = parse_axml(build_axml(_sample_root(), utf8=utf8))
    assert root.name == "manifest"
    assert root.get("package") == "com.example.axml"
    assert root.get("android:versionName") == "9.9"
    assert root.get("android:versionCode") == 99
    application = root.find_children("application")[0]
    assert application.get("android:debuggable") is True
    assert application.find_children("service")[0].get("android:name") == "Svc"


def test_obfuscated_attribute_names_resolve_through_resource_map() -> None:
    data = build_manifest(
        package="com.example.obfuscated",
        version_name="2.0",
        version_code=7,
        min_sdk=29,
        target_sdk=29,
        obfuscate_attribute_names=True,
    )
    manifest = extract_manifest(parse_axml(data))
    assert manifest.package == "com.example.obfuscated"
    assert manifest.version_name == "2.0"
    assert manifest.version_code == 7
    assert manifest.min_sdk == 29
    assert manifest.target_sdk == 29


def test_extract_manifest_reads_all_fields() -> None:
    data = build_manifest(
        package="com.example.game",
        version_name="1.0",
        version_code=10,
        permissions=("android.permission.INTERNET",),
        launcher_activity="com.example.game.Main",
        meta_data={"com.example.KEY": "value", "com.example.FLAG": True},
        uses_features=((None, "0x00030000", True),),
        uses_native_libraries=(("libexample.so", True),),
    )
    manifest = extract_manifest(parse_axml(data))
    assert manifest.package == "com.example.game"
    assert manifest.permissions == ("android.permission.INTERNET",)
    assert manifest.launcher_activity == "com.example.game.Main"
    activity = next(c for c in manifest.components if c.kind == "activity")
    assert activity.exported is True
    assert activity.intent_filters[0].actions == ("android.intent.action.MAIN",)
    assert {m.name: m.value for m in manifest.meta_data} == {
        "com.example.KEY": "value",
        "com.example.FLAG": True,
    }
    assert manifest.uses_features[0].gl_es_version == "0x00030000"
    assert manifest.uses_native_libraries[0].name == "libexample.so"


def test_manifest_redacts_credential_shaped_values() -> None:
    data = build_manifest(meta_data={"com.example.LEAK": "oc_www_at=SECRET123"})
    manifest = extract_manifest(parse_axml(data))
    meta = {m.name: m.value for m in manifest.meta_data}
    assert "SECRET123" not in str(meta["com.example.LEAK"])
    assert "[REDACTED]" in str(meta["com.example.LEAK"])


def test_manifest_requires_package_attribute() -> None:
    root = AxmlElement("manifest")
    with pytest.raises(ManifestError, match="package"):
        extract_manifest(parse_axml(build_axml(root)))


def test_manifest_rejects_non_manifest_root() -> None:
    root = AxmlElement("application")
    with pytest.raises(ManifestError, match="root"):
        extract_manifest(parse_axml(build_axml(root)))


def test_parse_axml_rejects_non_xml_chunk_type() -> None:
    with pytest.raises(AxmlError, match="not an AXML"):
        parse_axml(struct.pack("<HHI", 0x0001, 8, 8) + b"\x00" * 16)


def test_parse_axml_rejects_truncated_buffer() -> None:
    data = build_axml(_sample_root())
    with pytest.raises(AxmlError, match="declares"):
        parse_axml(data[:-4])


def test_parse_axml_rejects_corrupt_string_offset() -> None:
    data = bytearray(build_axml(_sample_root()))
    # String pool starts at 8; first string offset sits at chunk + 28.
    struct.pack_into("<I", data, 8 + 28, 0xFFFFFFF0)
    with pytest.raises(AxmlError, match="starts past string pool end"):
        parse_axml(bytes(data))


def test_parse_axml_rejects_invalid_chunk_header() -> None:
    data = bytearray(build_axml(_sample_root()))
    struct.pack_into("<H", data, 8, 0x7777)
    with pytest.raises(AxmlError):
        parse_axml(bytes(data))


def test_parse_axml_rejects_empty_input() -> None:
    with pytest.raises(AxmlError, match="shorter"):
        parse_axml(b"")
