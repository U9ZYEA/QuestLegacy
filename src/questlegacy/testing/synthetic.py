"""Deterministic builders for synthetic AXML, DEX, ELF, and APK fixtures.

No real app binaries are stored in the repository. Every byte used by the
tests and by `questlegacy validate-fixtures` is assembled here: fixed zip
timestamps, fixed content, no randomness, no timestamps in outputs.
"""

from __future__ import annotations

import hashlib
import io
import struct
import warnings
import zipfile
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..apk.container import ContainerLimits

ANDROID_NS = "http://schemas.android.com/apk/res/android"
SYNTHETIC_TOKEN = "SYNTHETIC_TOKEN_VALUE_0123456789"
SYNTHETIC_JWT = "eyJhbGciOiJub25lIn0.eyJzdWIiOiJzeW50aGV0aWMifQ.c3ludGhldGlj"

_ATTR_RESOURCE_IDS = {
    "name": 0x01010003,
    "versionCode": 0x0101021B,
    "versionName": 0x0101021C,
    "minSdkVersion": 0x0101020C,
    "targetSdkVersion": 0x01010270,
    "compileSdkVersion": 0x01010572,
    "exported": 0x01010010,
    "value": 0x01010024,
    "resource": 0x01010025,
    "glEsVersion": 0x01010027,
    "required": 0x0101026F,
    "debuggable": 0x0101000F,
    "label": 0x01010001,
}


# --------------------------------------------------------------------------
# AXML builder
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AxmlAttr:
    namespace: str | None
    name: str
    value: str | int | bool | None


@dataclass(frozen=True, slots=True)
class AxmlElement:
    name: str
    attrs: tuple[AxmlAttr, ...] = ()
    children: tuple[AxmlElement, ...] = ()


def _android(name: str, value: str | int | bool | None) -> AxmlAttr:
    return AxmlAttr(ANDROID_NS, name, value)


def _uleb128(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _len8(value: int) -> bytes:
    if value > 0x7FFF:
        raise ValueError("synthetic string too long for 2-byte length encoding")
    if value > 0x7F:
        return bytes([(value >> 8) | 0x80, value & 0xFF])
    return bytes([value])


def _len16(value: int) -> bytes:
    if value > 0x7FFFFFFF:
        raise ValueError("synthetic string too long")
    if value > 0x7FFF:
        return struct.pack("<HH", (value >> 16) | 0x8000, value & 0xFFFF)
    return struct.pack("<H", value)


def _build_string_pool(strings: list[str], *, utf8: bool) -> bytes:
    header_size = 28
    count = len(strings)
    strings_start = header_size + 4 * count
    offsets: list[int] = []
    data = bytearray()
    for text in strings:
        offsets.append(len(data))
        if utf8:
            payload = text.encode("utf-8")
            utf16_len = len(text.encode("utf-16-le")) // 2
            data.extend(_len8(utf16_len))
            data.extend(_len8(len(payload)))
            data.extend(payload)
            data.append(0)
        else:
            payload = text.encode("utf-16-le")
            data.extend(_len16(len(payload) // 2))
            data.extend(payload)
            data.extend(b"\x00\x00")
    while len(data) % 4:
        data.append(0)
    chunk_size = strings_start + len(data)
    out = bytearray()
    out.extend(struct.pack("<HHI", 0x0001, header_size, chunk_size))
    out.extend(
        struct.pack(
            "<IIIII",
            count,
            0,
            0x100 if utf8 else 0,
            strings_start,
            0,
        )
    )
    for offset in offsets:
        out.extend(struct.pack("<I", offset))
    out.extend(data)
    return bytes(out)


def build_axml(
    root: AxmlElement,
    *,
    utf8: bool = True,
    obfuscate_attribute_names: bool = False,
) -> bytes:
    """Compile an element tree into binary AXML.

    When `obfuscate_attribute_names` is set, android attribute names use the
    resource map with an empty string-pool name, exercising the parser's
    resource-ID fallback.
    """
    strings: list[str] = []
    index_map: dict[str, int] = {}
    attr_indices: dict[str, int] = {}
    res_map: list[int] = []

    def intern(text: str) -> int:
        existing = index_map.get(text)
        if existing is not None:
            return existing
        idx = len(strings)
        strings.append(text)
        index_map[text] = idx
        return idx

    def register_attrs(node: AxmlElement) -> None:
        for attr in node.attrs:
            if (
                attr.namespace == ANDROID_NS
                and attr.name in _ATTR_RESOURCE_IDS
                and attr.name not in attr_indices
            ):
                if obfuscate_attribute_names:
                    idx = len(strings)
                    strings.append("")
                else:
                    idx = intern(attr.name)
                attr_indices[attr.name] = idx
                res_map.append(_ATTR_RESOURCE_IDS[attr.name])
        for child in node.children:
            register_attrs(child)
        for attr in node.attrs:
            if attr.namespace is not None:
                intern(attr.namespace)
            mapped_obfuscated = (
                attr.namespace == ANDROID_NS
                and attr.name in _ATTR_RESOURCE_IDS
                and obfuscate_attribute_names
            )
            if not mapped_obfuscated and not (
                attr.namespace == ANDROID_NS and attr.name in attr_indices
            ):
                intern(attr.name)

    register_attrs(root)

    def encode_attr(attr: AxmlAttr) -> bytes:
        if attr.namespace is None:
            ns_idx = 0xFFFFFFFF
        else:
            ns_idx = intern(attr.namespace)
        if attr.namespace == ANDROID_NS and attr.name in attr_indices:
            name_idx = attr_indices[attr.name]
        else:
            name_idx = intern(attr.name)
        value = attr.value
        if isinstance(value, bool):
            raw = 0xFFFFFFFF
            value_type = 0x12
            value_data = 0xFFFFFFFF if value else 0
        elif isinstance(value, int):
            raw = 0xFFFFFFFF
            value_type = 0x10
            value_data = value & 0xFFFFFFFF
        elif isinstance(value, str):
            raw = intern(value)
            value_type = 0x03
            value_data = raw
        else:
            raw = 0xFFFFFFFF
            value_type = 0x00
            value_data = 0
        return struct.pack(
            "<IIIHBBI", ns_idx, name_idx, raw, 8, 0, value_type, value_data
        )

    def encode_node(node: AxmlElement) -> bytes:
        out = bytearray()
        name_idx = intern(node.name)
        attr_bytes = b"".join(encode_attr(attr) for attr in node.attrs)
        chunk_size = 16 + 20 + len(attr_bytes)
        out.extend(struct.pack("<HHI", 0x0102, 16, chunk_size))
        out.extend(struct.pack("<II", 1, 0xFFFFFFFF))
        out.extend(
            struct.pack(
                "<IIHHHHHH",
                0xFFFFFFFF,
                name_idx,
                20,
                20,
                len(node.attrs),
                0,
                0,
                0,
            )
        )
        out.extend(attr_bytes)
        for child in node.children:
            out.extend(encode_node(child))
        out.extend(struct.pack("<HHI", 0x0103, 16, 24))
        out.extend(struct.pack("<II", 1, 0xFFFFFFFF))
        out.extend(struct.pack("<II", 0xFFFFFFFF, name_idx))
        return bytes(out)

    node_bytes = encode_node(root)

    chunks = bytearray()
    chunks.extend(_build_string_pool(strings, utf8=utf8))
    if res_map:
        payload = b"".join(struct.pack("<I", rid) for rid in res_map)
        chunks.extend(struct.pack("<HHI", 0x0180, 8, 8 + len(payload)))
        chunks.extend(payload)
    chunks.extend(node_bytes)

    total_size = 8 + len(chunks)
    return struct.pack("<HHI", 0x0003, 8, total_size) + bytes(chunks)


def build_manifest(
    *,
    package: str = "com.example.synthetic.game",
    version_name: str = "1.2.3",
    version_code: int = 42,
    min_sdk: int = 29,
    target_sdk: int = 29,
    permissions: Sequence[str] = (),
    launcher_activity: str | None = "com.example.synthetic.game.MainActivity",
    meta_data: Mapping[str, str | int | bool] | None = None,
    uses_features: Sequence[tuple[str | None, str | None, bool | None]] = (),
    uses_native_libraries: Sequence[tuple[str, bool | None]] = (),
    utf8: bool = True,
    obfuscate_attribute_names: bool = False,
) -> bytes:
    """Compile a representative synthetic manifest into binary AXML."""
    children: list[AxmlElement] = [
        AxmlElement(
            "uses-sdk",
            (
                _android("minSdkVersion", min_sdk),
                _android("targetSdkVersion", target_sdk),
            ),
        )
    ]
    for permission in permissions:
        children.append(AxmlElement("uses-permission", (_android("name", permission),)))
    for name, gl_version, required in uses_features:
        attrs: list[AxmlAttr] = []
        if name is not None:
            attrs.append(_android("name", name))
        if gl_version is not None:
            attrs.append(_android("glEsVersion", gl_version))
        if required is not None:
            attrs.append(_android("required", required))
        children.append(AxmlElement("uses-feature", tuple(attrs)))
    for library_name, required in uses_native_libraries:
        attrs = [_android("name", library_name)]
        if required is not None:
            attrs.append(_android("required", required))
        children.append(AxmlElement("uses-native-library", tuple(attrs)))

    app_children: list[AxmlElement] = []
    if launcher_activity is not None:
        intent_filter = AxmlElement(
            "intent-filter",
            children=(
                AxmlElement(
                    "action", (_android("name", "android.intent.action.MAIN"),)
                ),
                AxmlElement(
                    "category",
                    (_android("name", "android.intent.category.LAUNCHER"),),
                ),
            ),
        )
        app_children.append(
            AxmlElement(
                "activity",
                (
                    _android("name", launcher_activity),
                    _android("exported", True),
                ),
                (intent_filter,),
            )
        )
    for key, value in (meta_data or {}).items():
        app_children.append(
            AxmlElement("meta-data", (_android("name", key), _android("value", value)))
        )
    children.append(
        AxmlElement(
            "application",
            (
                _android("name", "com.example.synthetic.game.App"),
                _android("label", "Synthetic Game"),
                _android("debuggable", False),
            ),
            tuple(app_children),
        )
    )
    root = AxmlElement(
        "manifest",
        (
            AxmlAttr(None, "package", package),
            _android("versionName", version_name),
            _android("versionCode", version_code),
            _android("compileSdkVersion", target_sdk),
        ),
        tuple(children),
    )
    return build_axml(
        root, utf8=utf8, obfuscate_attribute_names=obfuscate_attribute_names
    )


# --------------------------------------------------------------------------
# DEX builder
# --------------------------------------------------------------------------


def build_dex(
    strings: Sequence[str] = (),
    *,
    types: Sequence[str] = (),
    methods: Sequence[tuple[str, str]] = (),
) -> bytes:
    """Build a header-valid, code-free DEX carrying string/type/method tables."""
    ordered_strings: list[str] = []
    string_index: dict[str, int] = {}

    def add_string(text: str) -> int:
        existing = string_index.get(text)
        if existing is not None:
            return existing
        idx = len(ordered_strings)
        ordered_strings.append(text)
        string_index[text] = idx
        return idx

    for text in strings:
        add_string(text)
    ordered_types: list[str] = []
    type_index: dict[str, int] = {}

    def add_type(descriptor: str) -> int:
        add_string(descriptor)
        existing = type_index.get(descriptor)
        if existing is not None:
            return existing
        idx = len(ordered_types)
        ordered_types.append(descriptor)
        type_index[descriptor] = idx
        return idx

    for descriptor in types:
        add_type(descriptor)
    method_rows: list[tuple[int, int]] = []
    for class_descriptor, method_name in methods:
        class_idx = add_type(class_descriptor)
        method_rows.append((class_idx, add_string(method_name)))

    string_ids_off = 0x70
    type_ids_off = string_ids_off + 4 * len(ordered_strings)
    method_ids_off = type_ids_off + 4 * len(ordered_types)
    data_off = method_ids_off + 8 * len(method_rows)

    data = bytearray()
    string_offsets: list[int] = []
    for text in ordered_strings:
        string_offsets.append(data_off + len(data))
        utf16_len = len(text.encode("utf-16-le")) // 2
        data.extend(_uleb128(utf16_len))
        data.extend(text.encode("utf-8"))
        data.append(0)
    while (data_off + len(data)) % 4:
        data.append(0)
    file_size = data_off + len(data)

    buf = bytearray(file_size)
    buf[0:8] = b"dex\n035\x00"
    struct.pack_into("<I", buf, 32, file_size)
    struct.pack_into("<I", buf, 36, 0x70)
    struct.pack_into("<I", buf, 40, 0x12345678)
    struct.pack_into("<I", buf, 52, 0)  # map_off
    struct.pack_into("<II", buf, 56, len(ordered_strings), string_ids_off)
    struct.pack_into("<II", buf, 64, len(ordered_types), type_ids_off)
    struct.pack_into("<II", buf, 72, 0, 0)  # proto
    struct.pack_into("<II", buf, 80, 0, 0)  # field
    struct.pack_into("<II", buf, 88, len(method_rows), method_ids_off)
    struct.pack_into("<II", buf, 96, 0, 0)  # class_defs
    struct.pack_into("<II", buf, 104, len(data), data_off)

    for i, offset in enumerate(string_offsets):
        struct.pack_into("<I", buf, string_ids_off + 4 * i, offset)
    for i, descriptor in enumerate(ordered_types):
        struct.pack_into("<I", buf, type_ids_off + 4 * i, string_index[descriptor])
    for i, (class_idx, name_idx) in enumerate(method_rows):
        struct.pack_into("<HHI", buf, method_ids_off + 8 * i, class_idx, 0, name_idx)

    buf[data_off:file_size] = data
    buf[12:32] = hashlib.sha1(buf[32:]).digest()
    checksum = zlib.adler32(buf[12:]) & 0xFFFFFFFF
    struct.pack_into("<I", buf, 8, checksum)
    return bytes(buf)


# --------------------------------------------------------------------------
# ELF builder
# --------------------------------------------------------------------------


def _align(buf: bytearray, alignment: int) -> None:
    while len(buf) % alignment:
        buf.append(0)


def build_elf(
    *,
    soname: str | None = None,
    needed: Sequence[str] = (),
    exported_symbols: Sequence[str] = (),
    bitness: int = 64,
    machine: int | None = None,
    rodata_strings: Sequence[str] = (),
    nobits_size: int = 0,
) -> bytes:
    """Build a minimal section-header-complete ELF shared object."""
    if bitness not in (32, 64):
        raise ValueError("bitness must be 32 or 64")
    is64 = bitness == 64
    ehsize = 64 if is64 else 52
    shentsize = 64 if is64 else 40
    if machine is None:
        machine = 183 if is64 else 40

    dynstr = bytearray(b"\x00")

    def add_dynstr(text: str) -> int:
        off = len(dynstr)
        dynstr.extend(text.encode("utf-8") + b"\x00")
        return off

    soname_off = add_dynstr(soname) if soname is not None else None
    needed_entries = [(text, add_dynstr(text)) for text in needed]
    symbol_entries = [(text, add_dynstr(text)) for text in exported_symbols]

    # Sections recorded as tuples: name, type, offset, size, link, info, align, entsize
    sections: list[tuple[str, int, int, int, int, int, int, int]] = []
    buf = bytearray(ehsize)

    def add_section(
        name: str,
        sh_type: int,
        payload: bytes,
        *,
        link: int = 0,
        info: int = 0,
        align: int = 1,
        entsize: int = 0,
    ) -> None:
        _align(buf, max(align, 1))
        offset = len(buf)
        buf.extend(payload)
        sections.append(
            (name, sh_type, offset, len(payload), link, info, align, entsize)
        )

    add_section(".dynstr", 3, bytes(dynstr), align=1)

    sym_size = 24 if is64 else 16
    dynsym = bytearray(sym_size)  # null symbol
    for _name, name_off in symbol_entries:
        if is64:
            dynsym.extend(struct.pack("<IBBHQQ", name_off, (1 << 4) | 2, 0, 1, 0, 0))
        else:
            dynsym.extend(struct.pack("<IIIBBH", name_off, 0, 0, (1 << 4) | 2, 0, 1))
    add_section(".dynsym", 11, bytes(dynsym), link=1, info=1, align=8, entsize=sym_size)

    dyn_entry_size = 16 if is64 else 8
    dyn_fmt = "<qQ" if is64 else "<iI"
    dynamic = bytearray()
    for _text, value in needed_entries:
        dynamic.extend(struct.pack(dyn_fmt, 1, value))
    if soname_off is not None:
        dynamic.extend(struct.pack(dyn_fmt, 14, soname_off))
    dynamic.extend(struct.pack(dyn_fmt, 0, 0))
    add_section(".dynamic", 6, bytes(dynamic), link=1, align=8, entsize=dyn_entry_size)

    if rodata_strings:
        rodata = b"\x00".join(text.encode("utf-8") for text in rodata_strings) + b"\x00"
        add_section(".rodata", 1, rodata, align=4)

    if nobits_size:
        _align(buf, 8)
        sections.append((".bss", 8, len(buf), nobits_size, 0, 0, 8, 0))

    shstrtab = bytearray(b"\x00")
    sh_name_offsets: dict[str, int] = {}
    for section in sections:
        if section[0] not in sh_name_offsets:
            sh_name_offsets[section[0]] = len(shstrtab)
            shstrtab.extend(section[0].encode("ascii") + b"\x00")
    shstrtab_name_off = len(shstrtab)
    shstrtab.extend(b".shstrtab\x00")
    add_section(".shstrtab", 3, bytes(shstrtab), align=1)
    shstrtab_index = len(sections)  # section indices start at 1 (0 is null)

    _align(buf, 8)
    shoff = len(buf)
    shnum = len(sections) + 1

    section_headers = bytearray(shentsize)  # null section
    for name, sh_type, offset, size, link, info, align, entsize in sections:
        name_off = shstrtab_name_off if name == ".shstrtab" else sh_name_offsets[name]
        values = (name_off, sh_type, 0, 0, offset, size, link, info, align, entsize)
        if is64:
            section_headers.extend(struct.pack("<IIQQQQIIQQ", *values))
        else:
            section_headers.extend(struct.pack("<IIIIIIIIII", *values))
    buf.extend(section_headers)

    ident = b"\x7fELF" + bytes([2 if is64 else 1, 1, 1, 0]) + bytes(8)
    if is64:
        header = struct.pack(
            "<16sHHIQQQIHHHHHH",
            ident,
            3,
            machine,
            1,
            0,
            0,
            shoff,
            0,
            ehsize,
            0,
            0,
            shentsize,
            shnum,
            shstrtab_index,
        )
    else:
        header = struct.pack(
            "<16sHHIIIIIHHHHHH",
            ident,
            3,
            machine,
            1,
            0,
            0,
            shoff,
            0,
            ehsize,
            0,
            0,
            shentsize,
            shnum,
            shstrtab_index,
        )
    buf[0:ehsize] = header
    return bytes(buf)


# --------------------------------------------------------------------------
# Zip / APK builders
# --------------------------------------------------------------------------

_FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def build_zip(entries: Sequence[tuple[str, bytes]] | Mapping[str, bytes]) -> bytes:
    """Build a deterministic zip from (name, bytes) pairs."""
    items = list(entries.items()) if isinstance(entries, Mapping) else list(entries)
    stream = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(stream, "w") as archive:
            for name, data in items:
                info = zipfile.ZipInfo(name, date_time=_FIXED_ZIP_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
    return stream.getvalue()


def _synthetic_dex_primary() -> bytes:
    return build_dex(
        [
            "ovr_PlatformInitializeLegacy",
            "https://graph.oculus.com/graphql",
            "https://example.org/synthetic/api",
            f"oc_www_at={SYNTHETIC_TOKEN}",
            f"https://api.example.com/v1/items?access_token={SYNTHETIC_TOKEN}&page=2",
            SYNTHETIC_JWT,
            "plain-literal-not-a-method",
        ],
        types=[
            "Lcom/oculus/platform/Platform;",
            "Lcom/oculus/entitlement/Entitlement;",
            "Lcom/meta/example/SyntheticType;",
            "Lcom/example/synthetic/game/MainActivity;",
        ],
        methods=[
            (
                "Lcom/oculus/platform/Platform;",
                "ovr_PlatformInitializeAndroidAsynchronous",
            ),
            (
                "Lcom/oculus/entitlement/Entitlement;",
                "ovr_Entitlement_GetIsViewerEntitled",
            ),
            ("Lcom/oculus/platform/Platform;", "ovr_User_GetLoggedInUser"),
            ("Lcom/example/synthetic/game/MainActivity;", "onCreate"),
        ],
    )


def build_synthetic_apk() -> bytes:
    """Deterministic synthetic APK covering every analyzer subsystem."""
    manifest = build_manifest(
        package="com.example.synthetic.game",
        version_name="1.2.3",
        version_code=42,
        min_sdk=29,
        target_sdk=29,
        permissions=(
            "android.permission.INTERNET",
            "android.permission.ACCESS_NETWORK_STATE",
        ),
        meta_data={"com.example.synthetic.CONFIG": "offline"},
        uses_features=(
            ("android.hardware.vr.headtracking", None, False),
            (None, "0x00030000", True),
        ),
        uses_native_libraries=(("libexample.so", True),),
    )
    lib_unity = build_elf(
        soname="libunity.so",
        needed=("libdl.so", "liblog.so"),
        exported_symbols=("JNI_OnLoad", "UnityMain", "ANativeActivity_onCreate"),
    )
    lib_il2cpp = build_elf(
        soname="libil2cpp.so",
        needed=("libdl.so",),
        exported_symbols=("il2cpp_init", "il2cpp_runtime_invoke"),
    )
    lib_ovr_arm64 = build_elf(
        soname="libovrplatformloader.so",
        needed=("libdl.so", "liblog.so"),
        exported_symbols=(
            "ovr_PlatformInitializeAndroidAsynchronous",
            "ovr_Entitlement_GetIsViewerEntitled",
            "ovr_User_GetLoggedInUser",
        ),
        rodata_strings=("https://graph.oculus.com/graphql", "synthetic-rodata"),
    )
    lib_ovr_arm32 = build_elf(
        soname="libovrplatformloader.so",
        needed=("libdl.so",),
        exported_symbols=("ovr_PlatformInitializeAndroidAsynchronous",),
        bitness=32,
        machine=40,
    )
    entries: list[tuple[str, bytes]] = [
        ("AndroidManifest.xml", manifest),
        ("classes.dex", _synthetic_dex_primary()),
        ("resources.arsc", b"\x02\x00\x0c\x00SYNTH"),
        ("assets/config.json", b'{"endpoint": "https://api.example.net/v1/status"}\n'),
        ("assets/bin/Data/globalgamemanagers", b"SYNTHETIC-UNITY-DATA"),
        ("lib/arm64-v8a/libunity.so", lib_unity),
        ("lib/arm64-v8a/libil2cpp.so", lib_il2cpp),
        ("lib/arm64-v8a/libovrplatformloader.so", lib_ovr_arm64),
        ("lib/armeabi-v7a/libovrplatformloader.so", lib_ovr_arm32),
    ]
    return build_zip(entries)


def write_synthetic_apk(path: object) -> None:
    from pathlib import Path

    Path(path).write_bytes(build_synthetic_apk())  # type: ignore[arg-type]


# --------------------------------------------------------------------------
# Malformed corpus
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MalformedCase:
    name: str
    data: bytes
    expected: str  # "container_error" | "manifest_error" | "issue_recorded"
    issue_stage: str | None = None
    limits: ContainerLimits | None = None


def build_malformed_corpus() -> tuple[MalformedCase, ...]:
    """Deterministic broken inputs; each must fail cleanly or degrade to an issue."""
    valid_manifest = build_manifest(package="com.example.synthetic.broken")

    truncated_zip = build_synthetic_apk()[:64]
    not_zip = b"this is definitely not a zip archive"

    traversal_zip = build_zip(
        [("AndroidManifest.xml", valid_manifest), ("../escaped.txt", b"nope")]
    )
    duplicate_zip = build_zip(
        [
            ("AndroidManifest.xml", valid_manifest),
            ("AndroidManifest.xml", valid_manifest),
        ]
    )
    oversized_zip = build_zip(
        [
            ("AndroidManifest.xml", valid_manifest),
            ("assets/blob.txt", b"A" * 4096),
        ]
    )
    bad_axml = b"\x03\x00\x08\x00\xff\x00\x00\x00" + b"\x00" * 32
    bad_axml_zip = build_zip(
        {"AndroidManifest.xml": bad_axml, "classes.dex": _synthetic_dex_primary()}
    )
    corrupt_dex_zip = build_zip(
        {"AndroidManifest.xml": valid_manifest, "classes.dex": b"not a dex file"}
    )
    corrupt_elf_zip = build_zip(
        {
            "AndroidManifest.xml": valid_manifest,
            "lib/arm64-v8a/libbroken.so": b"\x7fELF" + b"\x00" * 40,
        }
    )
    return (
        MalformedCase("truncated_zip", truncated_zip, "container_error"),
        MalformedCase("not_zip", not_zip, "container_error"),
        MalformedCase("path_traversal", traversal_zip, "container_error"),
        MalformedCase("duplicate_entries", duplicate_zip, "container_error"),
        MalformedCase(
            "oversized_entry",
            oversized_zip,
            "container_error",
            limits=ContainerLimits(
                max_entries=100,
                max_entry_uncompressed=1024,
                max_total_uncompressed=2048,
            ),
        ),
        MalformedCase("bad_axml", bad_axml_zip, "manifest_error"),
        MalformedCase(
            "missing_manifest", build_zip({"classes.dex": b"x"}), "manifest_error"
        ),
        MalformedCase(
            "corrupt_dex", corrupt_dex_zip, "issue_recorded", issue_stage="dex"
        ),
        MalformedCase(
            "corrupt_elf", corrupt_elf_zip, "issue_recorded", issue_stage="elf"
        ),
    )
