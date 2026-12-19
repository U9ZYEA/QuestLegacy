"""Binary Android XML (AXML) parser using only the standard library.

Parses the compiled `AndroidManifest.xml` inside an APK: string pool, resource
map, namespace and element chunks. Every read is bounds-checked against the
declared chunk and buffer sizes; malformed input raises AxmlError.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .errors import AxmlError

RES_STRING_POOL_TYPE = 0x0001
RES_XML_TYPE = 0x0003
RES_XML_START_NAMESPACE_TYPE = 0x0100
RES_XML_END_NAMESPACE_TYPE = 0x0101
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_XML_CDATA_TYPE = 0x0104
RES_XML_RESOURCE_MAP_TYPE = 0x0180

_UTF8_FLAG = 0x100

_TYPE_NULL = 0x00
_TYPE_REFERENCE = 0x01
_TYPE_STRING = 0x03
_TYPE_INT_DEC = 0x10
_TYPE_INT_HEX = 0x11
_TYPE_INT_BOOLEAN = 0x12
_TYPE_FIRST_INT = 0x10
_TYPE_LAST_INT = 0x1F

MAX_STRING_POOL = 1_000_000
MAX_ATTRIBUTES = 100_000
MAX_DEPTH = 256

ANDROID_NS = "http://schemas.android.com/apk/res/android"

# Resource IDs for attribute names when an obfuscated pool leaves the name empty.
_ATTR_RESOURCE_NAMES: dict[int, str] = {
    0x01010003: "name",
    0x0101021B: "versionCode",
    0x0101021C: "versionName",
    0x0101020C: "minSdkVersion",
    0x01010270: "targetSdkVersion",
    0x01010572: "compileSdkVersion",
    0x0101000F: "debuggable",
    0x01010010: "exported",
    0x01010001: "label",
    0x01010024: "value",
    0x01010025: "resource",
    0x01010027: "glEsVersion",
    0x0101026F: "required",
}


@dataclass(frozen=True, slots=True)
class XmlAttr:
    namespace: str | None
    name: str
    value: str | int | bool | None
    resource_id: int | None = None

    @property
    def qualified_name(self) -> str:
        if self.namespace == ANDROID_NS:
            return f"android:{self.name}"
        if self.namespace:
            return f"{{{self.namespace}}}{self.name}"
        return self.name


@dataclass(slots=True)
class XmlNode:
    name: str
    namespace: str | None
    attrs: list[XmlAttr] = field(default_factory=list)
    children: list[XmlNode] = field(default_factory=list)

    def get(self, qualified_name: str) -> str | int | bool | None:
        for attr in self.attrs:
            if attr.qualified_name == qualified_name:
                return attr.value
        return None

    def find_children(self, name: str) -> list[XmlNode]:
        return [child for child in self.children if child.name == name]

    def attr_ids(self) -> dict[str, int]:
        return {
            attr.qualified_name: attr.resource_id
            for attr in self.attrs
            if attr.resource_id
        }


def _need(data: bytes | memoryview, pos: int, size: int, limit: int, what: str) -> None:
    if pos < 0 or size < 0 or pos + size > limit:
        raise AxmlError(
            f"truncated {what} at offset {pos} (need {size} bytes, limit {limit})"
        )


def _u16(data: bytes | memoryview, pos: int, limit: int, what: str) -> int:
    _need(data, pos, 2, limit, what)
    return struct.unpack_from("<H", data, pos)[0]


def _u32(data: bytes | memoryview, pos: int, limit: int, what: str) -> int:
    _need(data, pos, 4, limit, what)
    return struct.unpack_from("<I", data, pos)[0]


def _decode_len8(data: bytes | memoryview, pos: int, limit: int) -> tuple[int, int]:
    first = _u16_byte(data, pos, limit)
    if first & 0x80:
        second = _u16_byte(data, pos + 1, limit)
        return ((first & 0x7F) << 8) | second, pos + 2
    return first, pos + 1


def _u16_byte(data: bytes | memoryview, pos: int, limit: int) -> int:
    _need(data, pos, 1, limit, "string length")
    return data[pos]


def _decode_len16(data: bytes | memoryview, pos: int, limit: int) -> tuple[int, int]:
    first = _u16(data, pos, limit, "string length")
    if first & 0x8000:
        second = _u16(data, pos + 2, limit, "string length")
        return ((first & 0x7FFF) << 16) | second, pos + 4
    return first, pos + 2


def _parse_string_pool(
    data: bytes | memoryview, start: int, header_size: int, size: int
) -> list[str]:
    if header_size < 28:
        raise AxmlError(f"string pool header too small: {header_size}")
    end = start + size
    string_count = _u32(data, start + 8, end, "string pool count")
    style_count = _u32(data, start + 12, end, "style count")
    flags = _u32(data, start + 16, end, "string pool flags")
    strings_start = _u32(data, start + 20, end, "string pool stringsStart")
    if string_count > MAX_STRING_POOL:
        raise AxmlError(
            f"string pool has {string_count} strings, limit {MAX_STRING_POOL}"
        )
    if style_count > MAX_STRING_POOL:
        raise AxmlError(
            f"style pool has {style_count} entries, limit {MAX_STRING_POOL}"
        )
    offsets_pos = start + header_size
    offsets_bytes = string_count * 4
    _need(data, offsets_pos, offsets_bytes, end, "string pool offsets")
    data_start = start + strings_start
    if strings_start < header_size + offsets_bytes + style_count * 4:
        raise AxmlError("string pool data overlaps offset tables")
    if data_start > end:
        raise AxmlError("string pool data starts past chunk end")

    utf8 = bool(flags & _UTF8_FLAG)
    strings: list[str] = []
    for index in range(string_count):
        offset = _u32(data, offsets_pos + index * 4, end, "string offset")
        pos = data_start + offset
        if pos >= end:
            raise AxmlError(f"string {index} starts past string pool end")
        if utf8:
            _, pos = _decode_len8(data, pos, end)  # UTF-16 length (unused)
            byte_len, pos = _decode_len8(data, pos, end)
            _need(data, pos, byte_len, end, f"string {index} bytes")
            raw = bytes(data[pos : pos + byte_len])
            strings.append(raw.decode("utf-8", errors="replace"))
        else:
            char_len, pos = _decode_len16(data, pos, end)
            byte_len = char_len * 2
            _need(data, pos, byte_len, end, f"string {index} chars")
            raw = bytes(data[pos : pos + byte_len])
            strings.append(raw.decode("utf-16-le", errors="replace"))
    return strings


def _resolve_value(
    data: bytes | memoryview,
    raw_value: int,
    value_type: int,
    value_data: int,
    pool: list[str],
) -> str | int | bool | None:
    def pool_at(index: int, what: str) -> str:
        if index >= len(pool):
            raise AxmlError(f"{what} index {index} outside string pool ({len(pool)})")
        return pool[index]

    if value_type == _TYPE_STRING:
        return pool_at(value_data, "string value")
    if value_type == _TYPE_NULL:
        if raw_value != 0xFFFFFFFF:
            return pool_at(raw_value, "raw value")
        return None
    if value_type == _TYPE_REFERENCE:
        return f"@0x{value_data:08x}"
    if _TYPE_FIRST_INT <= value_type <= _TYPE_LAST_INT:
        if value_type == _TYPE_INT_BOOLEAN:
            return bool(value_data != 0)
        signed = value_data if value_data < 0x80000000 else value_data - 0x100000000
        return (
            -1 if value_type == _TYPE_INT_HEX and value_data == 0xFFFFFFFF else signed
        )
    if raw_value != 0xFFFFFFFF:
        return pool_at(raw_value, "raw value")
    return f"0x{value_data:08x}"


def _parse_start_element(
    data: bytes | memoryview,
    pos: int,
    chunk_size: int,
    pool: list[str],
    res_map: tuple[int, ...],
) -> XmlNode:
    chunk_end = pos + chunk_size
    _need(data, pos, 36, chunk_end, "start element header")
    ns_idx = _u32(data, pos + 16, chunk_end, "element namespace")
    name_idx = _u32(data, pos + 20, chunk_end, "element name")
    if ns_idx != 0xFFFFFFFF and ns_idx >= len(pool):
        raise AxmlError(f"element namespace index {ns_idx} outside string pool")
    attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, pos + 24)
    if name_idx >= len(pool):
        raise AxmlError(f"element name index {name_idx} outside string pool")
    if attr_count > MAX_ATTRIBUTES:
        raise AxmlError(f"too many attributes: {attr_count}")
    if attr_count and attr_size < 20:
        raise AxmlError(f"attribute size too small: {attr_size}")
    attrs_base = pos + 16 + attr_start
    if attr_count:
        _need(data, attrs_base, attr_size * attr_count, chunk_end, "attributes")

    attrs: list[XmlAttr] = []
    for i in range(attr_count):
        off = attrs_base + i * attr_size
        a_ns, a_name, a_raw, _v_size, _res0, v_type, v_data = struct.unpack_from(
            "<IIIHBBI", data, off
        )
        if a_name >= len(pool):
            raise AxmlError(f"attribute name index {a_name} outside string pool")
        if a_ns != 0xFFFFFFFF and a_ns >= len(pool):
            raise AxmlError(f"attribute namespace index {a_ns} outside string pool")
        local_name = pool[a_name]
        resource_id: int | None = None
        if a_name < len(res_map):
            resource_id = res_map[a_name]
            if not local_name:
                local_name = _ATTR_RESOURCE_NAMES.get(
                    resource_id, f"attr_0x{resource_id:08x}"
                )
        if not local_name:
            local_name = f"attr_{a_name}"
        namespace = pool[a_ns] if a_ns != 0xFFFFFFFF else None
        value = _resolve_value(data, a_raw, v_type, v_data, pool)
        attrs.append(XmlAttr(namespace, local_name, value, resource_id))
    return XmlNode(name=pool[name_idx], namespace=None, attrs=attrs)


def _parse_end_element(
    data: bytes | memoryview, pos: int, chunk_size: int, pool: list[str]
) -> str:
    chunk_end = pos + chunk_size
    _need(data, pos, 24, chunk_end, "end element")
    ns_idx = _u32(data, pos + 16, chunk_end, "end namespace")
    name_idx = _u32(data, pos + 20, chunk_end, "end name")
    if name_idx >= len(pool):
        raise AxmlError(f"end element name index {name_idx} outside string pool")
    if ns_idx != 0xFFFFFFFF and ns_idx >= len(pool):
        raise AxmlError(f"end element namespace index {ns_idx} outside string pool")
    return pool[name_idx]


def parse_axml(data: bytes) -> XmlNode:
    """Parse a compiled XML document and return the root element."""
    if len(data) < 8:
        raise AxmlError("AXML data shorter than file header")
    doc_type, doc_header, doc_size = struct.unpack_from("<HHI", data, 0)
    if doc_type != RES_XML_TYPE:
        raise AxmlError(f"not an AXML document (chunk type 0x{doc_type:04x})")
    if doc_header < 8 or doc_size < doc_header:
        raise AxmlError(f"invalid AXML header size {doc_header} / doc size {doc_size}")
    if doc_size > len(data):
        raise AxmlError(f"AXML declares {doc_size} bytes, buffer has {len(data)}")
    view = memoryview(data)
    pos = doc_header
    pool: list[str] | None = None
    res_map: tuple[int, ...] = ()
    root: XmlNode | None = None
    stack: list[XmlNode] = []

    while pos < doc_size:
        if pos + 8 > doc_size:
            raise AxmlError(f"trailing {doc_size - pos} bytes after last chunk")
        chunk_type, chunk_header, chunk_size = struct.unpack_from("<HHI", view, pos)
        if chunk_size < 8 or chunk_header < 8 or chunk_header > chunk_size:
            raise AxmlError(
                f"invalid chunk at {pos}: type=0x{chunk_type:04x} "
                f"header={chunk_header} size={chunk_size}"
            )
        if pos + chunk_size > doc_size:
            raise AxmlError(
                f"chunk at {pos} runs past AXML end ({pos + chunk_size} > {doc_size})"
            )
        if chunk_type == RES_STRING_POOL_TYPE:
            if pool is not None:
                raise AxmlError("multiple string pool chunks")
            pool = _parse_string_pool(view, pos, chunk_header, chunk_size)
        elif chunk_type == RES_XML_RESOURCE_MAP_TYPE:
            count = (chunk_size - chunk_header) // 4
            res_map = tuple(
                struct.unpack_from("<I", view, pos + chunk_header + i * 4)[0]
                for i in range(count)
            )
        elif chunk_type == RES_XML_START_ELEMENT_TYPE:
            if pool is None:
                raise AxmlError("element chunk before string pool")
            node = _parse_start_element(view, pos, chunk_size, pool, res_map)
            if stack:
                stack[-1].children.append(node)
            elif root is None:
                root = node
            else:
                raise AxmlError("multiple root elements in AXML document")
            stack.append(node)
            if len(stack) > MAX_DEPTH:
                raise AxmlError(f"element nesting exceeds {MAX_DEPTH}")
        elif chunk_type == RES_XML_END_ELEMENT_TYPE:
            if pool is None or not stack:
                raise AxmlError("end element without matching start element")
            name = _parse_end_element(view, pos, chunk_size, pool)
            opened = stack.pop()
            if name != opened.name:
                raise AxmlError(f"mismatched end element {name!r} for {opened.name!r}")
        elif chunk_type in (RES_XML_START_NAMESPACE_TYPE, RES_XML_END_NAMESPACE_TYPE):
            _need(view, pos, 24, pos + chunk_size, "namespace chunk")
        elif chunk_type == RES_XML_CDATA_TYPE:
            _need(view, pos, 28, pos + chunk_size, "CDATA chunk")
        else:
            raise AxmlError(f"unsupported XML chunk type 0x{chunk_type:04x} at {pos}")
        pos += chunk_size

    if pool is None:
        raise AxmlError("AXML document has no string pool")
    if root is None:
        raise AxmlError("AXML document has no root element")
    if stack:
        raise AxmlError(f"unclosed element {stack[-1].name!r}")
    return root
