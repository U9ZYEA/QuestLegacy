from __future__ import annotations

import struct
import zlib

import pytest

from questlegacy.apk.dex import parse_dex
from questlegacy.apk.errors import DexError
from questlegacy.testing.synthetic import build_dex


def test_dex_builder_roundtrip() -> None:
    data = build_dex(
        ["literal", "https://graph.oculus.com/graphql"],
        types=["Lcom/oculus/platform/Platform;", "Lcom/example/Game;"],
        methods=[
            ("Lcom/oculus/platform/Platform;", "ovr_PlatformInitializeAndroid"),
            ("Lcom/example/Game;", "onCreate"),
        ],
    )
    dex = parse_dex(data, "classes.dex")
    assert dex.entry_name == "classes.dex"
    assert dex.version == "035"
    assert dex.string_count == len(dex.strings)
    assert dex.type_count == 2
    assert dex.method_count == 2
    assert "literal" in dex.strings
    assert "Lcom/oculus/platform/Platform;" in dex.types
    assert dex.method_names == ("ovr_PlatformInitializeAndroid", "onCreate")


def test_dex_builder_header_checksum_and_signature_are_valid() -> None:
    data = build_dex(["x"])
    assert data[:8] == b"dex\n035\x00"
    assert struct.unpack_from("<I", data, 8)[0] == zlib.adler32(data[12:]) & 0xFFFFFFFF
    import hashlib

    assert data[12:32] == hashlib.sha1(data[32:]).digest()


def test_parse_dex_rejects_bad_magic() -> None:
    with pytest.raises(DexError, match="bad DEX magic"):
        parse_dex(b"not a dex" + b"\x00" * 200, "classes.dex")


def test_parse_dex_rejects_truncated_header() -> None:
    with pytest.raises(DexError, match="shorter"):
        parse_dex(b"dex\n035\x00", "classes.dex")


def test_parse_dex_rejects_bad_endian_tag() -> None:
    data = bytearray(build_dex(["x"]))
    struct.pack_into("<I", data, 40, 0xDEADBEEF)
    with pytest.raises(DexError, match="endian"):
        parse_dex(bytes(data), "classes.dex")


def test_parse_dex_rejects_file_size_mismatch() -> None:
    data = bytearray(build_dex(["x"]))
    struct.pack_into("<I", data, 32, len(data) + 500)
    with pytest.raises(DexError, match="file_size"):
        parse_dex(bytes(data), "classes.dex")


def test_parse_dex_rejects_string_table_beyond_file() -> None:
    data = bytearray(build_dex(["x"]))
    struct.pack_into("<II", data, 56, 1, len(data) - 2)
    with pytest.raises(DexError, match="string_ids"):
        parse_dex(bytes(data), "classes.dex")


def test_parse_dex_rejects_descriptor_index_outside_strings() -> None:
    data = bytearray(build_dex(["x"], types=["Lx;"]))
    type_ids_off = struct.unpack_from("<I", data, 68)[0]
    struct.pack_into("<I", data, type_ids_off, 9999)
    with pytest.raises(DexError, match="descriptor index"):
        parse_dex(bytes(data), "classes.dex")
