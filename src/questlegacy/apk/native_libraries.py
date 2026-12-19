"""Minimal ELF reader for Android native libraries plus SDK library markers.

Reads class/endianness, machine, SONAME, DT_NEEDED entries, and exported dynamic
symbols from section headers. Pure standard library, fully bounds-checked.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

from ..protocols.redaction import redact_text
from .container import sha256_bytes
from .errors import ElfError

MAX_SECTIONS = 4096
MAX_DYNAMIC_ENTRIES = 100_000
MAX_SYMBOLS = 1_000_000
MAX_NOTABLE_SYMBOLS = 100

SHT_DYNAMIC = 6
SHT_NOBITS = 8
SHT_DYNSYM = 11
SHN_UNDEF = 0
STB_GLOBAL = 1
STB_WEAK = 2

_MACHINES = {
    3: "x86",
    40: "arm",
    62: "x86_64",
    183: "aarch64",
}

_NOTABLE_SYMBOL = re.compile(
    r"^(?:ovr_|ovrMessage_|vrapi_|VRAPI_|ovrTouch_|ovrVideo|Unity|il2cpp_|"
    r"JNI_OnLoad|ANativeActivity|GameActivity)"
)

# Shared libraries whose names are themselves platform SDK indicators.
SDK_NATIVE_LIBRARIES: dict[str, str] = {
    "libovrplatformloader.so": "platform_loader",
    "libovrplatform.so": "platform",
    "libOVRPlugin.so": "unity_plugin",
}


@dataclass(frozen=True, slots=True)
class ElfInfo:
    bitness: int
    endian: str
    machine: str
    soname: str | None
    needed: tuple[str, ...]
    exported_symbol_count: int
    notable_symbols: tuple[str, ...]
    issues: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class NativeLibrary:
    path: str
    abi: str
    size: int
    sha256: str
    info: ElfInfo


def classify_sdk_library(filename: str) -> str | None:
    for known, kind in SDK_NATIVE_LIBRARIES.items():
        if filename.lower() == known.lower():
            return kind
    return None


def abi_from_path(path: str) -> str:
    parts = path.split("/")
    if len(parts) == 3 and parts[0] == "lib" and parts[1]:
        return parts[1]
    return "unknown"


def _cstring(data: bytes, start: int, offset: int, limit: int, what: str) -> str:
    if offset < 0 or offset >= limit:
        raise ElfError(f"{what}: string offset {offset} outside table ({limit})")
    end = data.find(b"\x00", start + offset, start + limit)
    if end < 0:
        raise ElfError(f"{what}: unterminated string at offset {offset}")
    return redact_text(data[start + offset : end].decode("utf-8", errors="replace"))


def parse_elf(data: bytes) -> ElfInfo:
    """Parse ELF metadata; raise ElfError on structural corruption."""
    if len(data) < 16 or data[:4] != b"\x7fELF":
        raise ElfError("missing ELF magic")
    ei_class = data[4]
    ei_data = data[5]
    if ei_class not in (1, 2):
        raise ElfError(f"unsupported ELF class {ei_class}")
    if ei_data not in (1, 2):
        raise ElfError(f"unsupported ELF data encoding {ei_data}")
    bitness = 32 if ei_class == 1 else 64
    endian = "<" if ei_data == 1 else ">"
    issues: list[str] = []

    if bitness == 64:
        if len(data) < 64:
            raise ElfError("truncated 64-bit ELF header")
        (
            _ident,
            _e_type,
            e_machine,
            _e_version,
            _e_entry,
            _e_phoff,
            e_shoff,
            _e_flags,
            _e_ehsize,
            _e_phentsize,
            _e_phnum,
            e_shentsize,
            e_shnum,
            _e_shstrndx,
        ) = struct.unpack_from(f"{endian}16sHHIQQQIHHHHHH", data, 0)
    else:
        if len(data) < 52:
            raise ElfError("truncated 32-bit ELF header")
        (
            _ident,
            _e_type,
            e_machine,
            _e_version,
            _e_entry,
            _e_phoff,
            e_shoff,
            _e_flags,
            _e_ehsize,
            _e_phentsize,
            _e_phnum,
            e_shentsize,
            e_shnum,
            _e_shstrndx,
        ) = struct.unpack_from(f"{endian}16sHHIIIIIHHHHHH", data, 0)

    machine = _MACHINES.get(e_machine, f"machine_{e_machine}")
    if e_shnum > MAX_SECTIONS:
        raise ElfError(f"section count {e_shnum} exceeds limit {MAX_SECTIONS}")
    expected_sh = 64 if bitness == 64 else 40
    if e_shnum and e_shentsize < expected_sh:
        raise ElfError(f"section header size {e_shentsize} too small for ELF{bitness}")

    sections: list[dict[str, int]] = []
    if e_shoff and e_shnum:
        if e_shoff + e_shnum * e_shentsize > len(data):
            raise ElfError("section header table runs past end of file")
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            if bitness == 64:
                (
                    sh_name,
                    sh_type,
                    _flags,
                    _addr,
                    sh_offset,
                    sh_size,
                    sh_link,
                    _info,
                    _addralign,
                    sh_entsize,
                ) = struct.unpack_from(f"{endian}IIQQQQIIQQ", data, off)
            else:
                (
                    sh_name,
                    sh_type,
                    _flags,
                    _addr,
                    sh_offset,
                    sh_size,
                    sh_link,
                    _info,
                    _addralign,
                    sh_entsize,
                ) = struct.unpack_from(f"{endian}IIIIIIIIII", data, off)
            # SHT_NOBITS (.bss) occupies address space only; its sh_offset may
            # sit at or past end of file and it carries no file bytes.
            if sh_type != SHT_NOBITS and sh_offset + sh_size > len(data):
                raise ElfError(f"section {i} runs past end of file")
            sections.append(
                {
                    "name_off": sh_name,
                    "type": sh_type,
                    "offset": sh_offset,
                    "size": sh_size,
                    "link": sh_link,
                    "entsize": sh_entsize,
                }
            )
    else:
        issues.append("no section header table; dynamic metadata unavailable")

    def section_string(section: dict[str, int], index: int) -> str:
        if section["type"] == SHT_NOBITS:
            raise ElfError("string table section has no file data")
        return _cstring(data, section["offset"], index, section["size"], "string table")

    soname: str | None = None
    needed: list[str] = []
    exported_count = 0
    notable: list[str] = []

    dyn_sections = [s for s in sections if s["type"] == SHT_DYNAMIC]
    dynsym_sections = [s for s in sections if s["type"] == SHT_DYNSYM]
    if sections and not dyn_sections:
        issues.append(
            "no PT_DYNAMIC/SHT_DYNAMIC section; SONAME and DT_NEEDED unavailable"
        )
    if sections and not dynsym_sections:
        issues.append("no dynamic symbol table; exported symbols unavailable")

    for dyn in dyn_sections:
        link = dyn["link"]
        if link >= len(sections):
            raise ElfError(f"dynamic section links to missing string table {link}")
        strtab = sections[link]
        entry_size = dyn["entsize"] or (16 if bitness == 64 else 8)
        if entry_size < (16 if bitness == 64 else 8):
            raise ElfError("dynamic entry size too small")
        count = min(dyn["size"] // entry_size, MAX_DYNAMIC_ENTRIES)
        fmt = f"{endian}qQ" if bitness == 64 else f"{endian}iI"
        for i in range(count):
            tag, val = struct.unpack_from(fmt, data, dyn["offset"] + i * entry_size)
            if tag == 0:  # DT_NULL terminates the table
                break
            if tag == 1:  # DT_NEEDED
                needed.append(section_string(strtab, val))
            elif tag == 14:  # DT_SONAME
                soname = section_string(strtab, val)
        break

    for dynsym in dynsym_sections[:1]:
        link = dynsym["link"]
        if link >= len(sections):
            raise ElfError(f"dynsym links to missing string table {link}")
        strtab = sections[link]
        entry_size = dynsym["entsize"] or (24 if bitness == 64 else 16)
        minimum = 24 if bitness == 64 else 16
        if entry_size < minimum:
            raise ElfError("symbol entry size too small")
        count = min(dynsym["size"] // entry_size, MAX_SYMBOLS)
        for i in range(count):
            off = dynsym["offset"] + i * entry_size
            if bitness == 64:
                st_name, st_info, _st_other, st_shndx, _value, _size = (
                    struct.unpack_from(f"{endian}IBBHQQ", data, off)
                )
            else:
                st_name, _value, _size, st_info, _st_other, st_shndx = (
                    struct.unpack_from(f"{endian}IIIBBH", data, off)
                )
            if i == 0 and st_name == 0:
                continue
            binding = st_info >> 4
            if (
                st_shndx != SHN_UNDEF
                and binding in (STB_GLOBAL, STB_WEAK)
                and st_name != 0
            ):
                name = section_string(strtab, st_name)
                if name:
                    exported_count += 1
                    if len(notable) < MAX_NOTABLE_SYMBOLS and _NOTABLE_SYMBOL.match(
                        name
                    ):
                        notable.append(name)

    return ElfInfo(
        bitness=bitness,
        endian="little" if ei_data == 1 else "big",
        machine=machine,
        soname=soname,
        needed=tuple(needed),
        exported_symbol_count=exported_count,
        notable_symbols=tuple(sorted(set(notable))),
        issues=tuple(issues),
    )


def analyze_native_library(path: str, data: bytes) -> NativeLibrary:
    return NativeLibrary(
        path=redact_text(path),
        abi=abi_from_path(path),
        size=len(data),
        sha256=sha256_bytes(data),
        info=parse_elf(data),
    )
