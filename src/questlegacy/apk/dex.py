"""Minimal, bounded DEX parser: string table, type descriptors, method names.

Only the tables needed for static symbol evidence are decoded. The parser
validates header bounds and table indices; corruption raises DexError so the
analyzer can record it as an issue and keep going.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from .errors import DexError

_DEX_HEADER_SIZE = 0x70
_ENDIAN_CONSTANT = 0x12345678
MAX_STRINGS = 5_000_000
MAX_TYPES = 1_000_000
MAX_METHODS = 5_000_000
MAX_STRING_BYTES = 1_048_576


@dataclass(frozen=True, slots=True)
class DexFile:
    entry_name: str
    version: str
    strings: tuple[str, ...]
    types: tuple[str, ...]
    method_names: tuple[str, ...]

    @property
    def string_count(self) -> int:
        return len(self.strings)

    @property
    def type_count(self) -> int:
        return len(self.types)

    @property
    def method_count(self) -> int:
        return len(self.method_names)


def _check_range(
    offset: int, count: int, item_size: int, limit: int, what: str
) -> None:
    if offset < 0 or count < 0:
        raise DexError(f"{what}: negative offset/count")
    if offset + count * item_size > limit:
        raise DexError(f"{what}: table runs past file size")


def _read_uleb128(data: bytes, pos: int, limit: int) -> tuple[int, int]:
    result = 0
    shift = 0
    for _ in range(5):
        if pos >= limit:
            raise DexError("truncated uleb128 in string table")
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if byte & 0x80 == 0:
            return result, pos
        shift += 7
    raise DexError("uleb128 exceeds 5 bytes")


def _decode_strings(
    data: bytes, file_size: int, size: int, offset: int
) -> tuple[str, ...]:
    if size > MAX_STRINGS:
        raise DexError(f"string table has {size} entries, limit {MAX_STRINGS}")
    _check_range(offset, size, 4, file_size, "string_ids")
    strings: list[str] = []
    for i in range(size):
        string_data_off = struct.unpack_from("<I", data, offset + i * 4)[0]
        if string_data_off >= file_size:
            raise DexError(f"string {i} data offset {string_data_off} past file end")
        _utf16_len, pos = _read_uleb128(data, string_data_off, file_size)
        end = data.find(b"\x00", pos, min(file_size, pos + MAX_STRING_BYTES))
        if end < 0:
            raise DexError(
                f"string {i} is unterminated or exceeds {MAX_STRING_BYTES} bytes"
            )
        strings.append(data[pos:end].decode("utf-8", errors="replace"))
    return tuple(strings)


def _decode_types(
    data: bytes, file_size: int, size: int, offset: int, strings: tuple[str, ...]
) -> tuple[str, ...]:
    if size > MAX_TYPES:
        raise DexError(f"type table has {size} entries, limit {MAX_TYPES}")
    _check_range(offset, size, 4, file_size, "type_ids")
    types: list[str] = []
    for i in range(size):
        descriptor_idx = struct.unpack_from("<I", data, offset + i * 4)[0]
        if descriptor_idx >= len(strings):
            raise DexError(
                f"type {i} descriptor index {descriptor_idx} outside string table"
            )
        types.append(strings[descriptor_idx])
    return tuple(types)


def _decode_methods(
    data: bytes,
    file_size: int,
    size: int,
    offset: int,
    strings: tuple[str, ...],
    types: tuple[str, ...],
) -> tuple[str, ...]:
    if size > MAX_METHODS:
        raise DexError(f"method table has {size} entries, limit {MAX_METHODS}")
    _check_range(offset, size, 8, file_size, "method_ids")
    names: list[str] = []
    for i in range(size):
        class_idx, _proto_idx, name_idx = struct.unpack_from(
            "<HHI", data, offset + i * 8
        )
        if class_idx >= len(types):
            raise DexError(f"method {i} class index {class_idx} outside type table")
        if name_idx >= len(strings):
            raise DexError(f"method {i} name index {name_idx} outside string table")
        names.append(strings[name_idx])
    return tuple(names)


def parse_dex(data: bytes, entry_name: str) -> DexFile:
    """Parse one classes*.dex entry from raw bytes."""
    if len(data) < _DEX_HEADER_SIZE:
        raise DexError(f"{entry_name}: shorter than DEX header ({len(data)} bytes)")
    magic = data[:8]
    if not (magic[0:4] == b"dex\n" and magic[7] == 0 and magic[4:7].isdigit()):
        raise DexError(f"{entry_name}: bad DEX magic {magic!r}")
    version = magic[4:7].decode("ascii")
    (
        file_size,
        header_size,
        endian_tag,
    ) = struct.unpack_from("<III", data, 32)
    if header_size != _DEX_HEADER_SIZE:
        raise DexError(f"{entry_name}: unexpected header_size {header_size:#x}")
    if endian_tag != _ENDIAN_CONSTANT:
        raise DexError(f"{entry_name}: unsupported endian tag {endian_tag:#x}")
    if file_size < _DEX_HEADER_SIZE or file_size > len(data):
        raise DexError(
            f"{entry_name}: header file_size {file_size} invalid for {len(data)} bytes"
        )

    string_size, string_off = struct.unpack_from("<II", data, 56)
    type_size, type_off = struct.unpack_from("<II", data, 64)
    method_size, method_off = struct.unpack_from("<II", data, 88)

    strings = _decode_strings(data, file_size, string_size, string_off)
    types = _decode_types(data, file_size, type_size, type_off, strings)
    method_names = _decode_methods(
        data, file_size, method_size, method_off, strings, types
    )
    return DexFile(
        entry_name=entry_name,
        version=version,
        strings=strings,
        types=types,
        method_names=method_names,
    )
