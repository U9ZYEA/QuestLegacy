from __future__ import annotations

import hashlib
import struct

import pytest

from questlegacy.apk.errors import ElfError
from questlegacy.apk.native_libraries import (
    analyze_native_library,
    classify_sdk_library,
    parse_elf,
)
from questlegacy.testing.synthetic import build_elf


@pytest.mark.parametrize(("bitness", "machine"), [(64, "aarch64"), (32, "arm")])
def test_elf_roundtrip_both_bitnesses(bitness: int, machine: str) -> None:
    data = build_elf(
        soname="libovrplatformloader.so",
        needed=("libdl.so", "liblog.so"),
        exported_symbols=(
            "ovr_PlatformInitializeAndroidAsynchronous",
            "ovr_Entitlement_GetIsViewerEntitled",
            "regular_symbol",
        ),
        bitness=bitness,
    )
    info = parse_elf(data)
    assert info.bitness == bitness
    assert info.endian == "little"
    assert info.machine == machine
    assert info.soname == "libovrplatformloader.so"
    assert info.needed == ("libdl.so", "liblog.so")
    assert info.exported_symbol_count == 3
    assert info.notable_symbols == (
        "ovr_Entitlement_GetIsViewerEntitled",
        "ovr_PlatformInitializeAndroidAsynchronous",
    )
    assert info.issues == ()


def test_nobits_section_does_not_fail_bounds_check() -> None:
    info = parse_elf(build_elf(soname="libexample.so", nobits_size=500_000))
    assert info.issues == ()
    assert info.soname == "libexample.so"


def test_analyze_native_library_records_path_abi_size_hash() -> None:
    data = build_elf(soname="libexample.so", exported_symbols=("JNI_OnLoad",))
    library = analyze_native_library("lib/arm64-v8a/libexample.so", data)
    assert library.path == "lib/arm64-v8a/libexample.so"
    assert library.abi == "arm64-v8a"
    assert library.size == len(data)
    assert library.sha256 == hashlib.sha256(data).hexdigest()
    assert library.info.soname == "libexample.so"


def test_analyze_native_library_unknown_abi_path() -> None:
    library = analyze_native_library("libx.so", build_elf(soname="libx.so"))
    assert library.abi == "unknown"


@pytest.mark.parametrize(
    ("filename", "kind"),
    [
        ("libovrplatformloader.so", "platform_loader"),
        ("libovrplatform.so", "platform"),
        ("libOVRPlugin.so", "unity_plugin"),
        ("libunity.so", None),
        ("", None),
    ],
)
def test_classify_sdk_library(filename: str, kind: str | None) -> None:
    assert classify_sdk_library(filename) == kind


def test_elf_missing_section_table_reports_issue() -> None:
    data = bytearray(build_elf(soname="libx.so"))
    struct.pack_into("<Q", data, 40, 0)  # e_shoff
    struct.pack_into("<H", data, 60, 0)  # e_shnum
    info = parse_elf(bytes(data))
    assert info.soname is None
    assert info.exported_symbol_count == 0
    assert any("no section header table" in issue for issue in info.issues)


def _dynamic_section_header(data: bytearray) -> tuple[int, int, int]:
    shoff = struct.unpack_from("<Q", data, 40)[0]
    shnum = struct.unpack_from("<H", data, 60)[0]
    for i in range(shnum):
        base = shoff + i * 64
        sh_type = struct.unpack_from("<I", data, base + 4)[0]
        if sh_type == 6:
            offset = struct.unpack_from("<Q", data, base + 24)[0]
            link = struct.unpack_from("<I", data, base + 40)[0]
            return offset, base, link
    raise AssertionError("builder did not emit .dynamic")


def test_elf_rejects_truncated_or_bad_headers() -> None:
    with pytest.raises(ElfError, match="missing ELF magic"):
        parse_elf(b"")
    with pytest.raises(ElfError, match="unsupported ELF class"):
        parse_elf(b"\x7fELF" + bytes([9, 1, 1]) + bytes(9))
    with pytest.raises(ElfError, match="unsupported ELF data encoding"):
        parse_elf(b"\x7fELF" + bytes([2, 9, 1]) + bytes(9))
    with pytest.raises(ElfError, match="truncated 64-bit ELF header"):
        parse_elf(b"\x7fELF" + bytes([2, 1, 1]) + bytes(9))
    with pytest.raises(ElfError, match="truncated 32-bit ELF header"):
        parse_elf(b"\x7fELF" + bytes([1, 1, 1]) + bytes(9))


def test_elf_rejects_excessive_section_count() -> None:
    data = bytearray(build_elf(soname="libx.so"))
    struct.pack_into("<H", data, 60, 5000)
    with pytest.raises(ElfError, match="exceeds limit"):
        parse_elf(bytes(data))


def test_elf_rejects_small_section_header_entry() -> None:
    data = bytearray(build_elf(soname="libx.so"))
    struct.pack_into("<H", data, 58, 16)
    with pytest.raises(ElfError, match="too small"):
        parse_elf(bytes(data))


def test_elf_rejects_section_table_past_eof() -> None:
    data = bytearray(build_elf(soname="libx.so"))
    struct.pack_into("<Q", data, 40, len(data) + 10)
    with pytest.raises(ElfError, match="section header table runs past end"):
        parse_elf(bytes(data))


def test_elf_rejects_section_data_past_eof() -> None:
    data = bytearray(build_elf(soname="libx.so"))
    shoff = struct.unpack_from("<Q", data, 40)[0]
    first_section = shoff + 64
    struct.pack_into("<Q", data, first_section + 24, len(data))
    struct.pack_into("<Q", data, first_section + 32, 4096)
    with pytest.raises(ElfError, match="runs past end of file"):
        parse_elf(bytes(data))


def test_elf_rejects_dynamic_link_outside_sections() -> None:
    data = bytearray(build_elf(soname="libx.so", needed=("libdl.so",)))
    _offset, dynamic_header, _link = _dynamic_section_header(data)
    struct.pack_into("<I", data, dynamic_header + 40, 999)
    with pytest.raises(ElfError, match="links to missing string table"):
        parse_elf(bytes(data))


def test_elf_rejects_needed_string_offset_outside_table() -> None:
    data = bytearray(build_elf(soname="libx.so", needed=("libdl.so",)))
    offset, _dynamic_header, _link = _dynamic_section_header(data)
    struct.pack_into("<Q", data, offset + 8, 99_999)
    with pytest.raises(ElfError, match="outside table"):
        parse_elf(bytes(data))
