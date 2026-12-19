from __future__ import annotations

from pathlib import Path

import pytest

from questlegacy.apk.container import ApkContainer, ContainerLimits, sha256_file
from questlegacy.apk.errors import ContainerError
from questlegacy.testing.synthetic import build_synthetic_apk, build_zip


def _write(tmp_path: Path, data: bytes, name: str = "test.apk") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_container_reads_entries_and_hashes(tmp_path: Path) -> None:
    path = _write(tmp_path, build_zip([("a.txt", b"alpha"), ("b/c.bin", b"beta")]))
    with ApkContainer(path) as container:
        assert container.names() == ("a.txt", "b/c.bin")
        assert container.has("a.txt")
        assert not container.has("missing.txt")
        assert container.read("a.txt") == b"alpha"
        assert container.read("b/c.bin") == b"beta"
        entries = {entry.name: entry for entry in container.entries()}
        assert entries["a.txt"].uncompressed_size == 5
        assert not entries["a.txt"].is_dir
        assert sha256_file(path) == sha256_file(path)
        listed = list(container.iter_matching(lambda n: n.endswith(".bin")))
        assert [entry.name for entry in listed] == ["b/c.bin"]


def test_hash_entry_matches_known_digest(tmp_path: Path) -> None:
    import hashlib

    path = _write(tmp_path, build_zip([("x.bin", b"payload")]))
    with ApkContainer(path) as container:
        assert container.hash_entry("x.bin") == hashlib.sha256(b"payload").hexdigest()


@pytest.mark.parametrize(
    "name", ["../evil.txt", "/abs.txt", "a/../../b.txt", "C:evil.txt", "a//b.txt"]
)
def test_container_rejects_unsafe_paths(tmp_path: Path, name: str) -> None:
    path = _write(tmp_path, build_zip([(name, b"x")]))
    with pytest.raises(ContainerError, match="unsafe entry path"):
        ApkContainer(path)


def test_path_policy_rejects_backslash_and_nul_names() -> None:
    # zipfile normalizes backslashes on read, so exercise the policy predicate
    # directly for the names a foreign archive can carry.
    from questlegacy.apk.container import _path_is_safe

    assert not _path_is_safe("a\\b.txt")
    assert not _path_is_safe("a\x00b.txt")
    assert _path_is_safe("lib/arm64-v8a/libexample.so")


def test_container_rejects_duplicate_entries(tmp_path: Path) -> None:
    path = _write(tmp_path, build_zip([("same.txt", b"1"), ("same.txt", b"2")]))
    with pytest.raises(ContainerError, match="duplicate entry"):
        ApkContainer(path)


def test_container_missing_file_and_non_zip(tmp_path: Path) -> None:
    with pytest.raises(ContainerError, match="APK not found"):
        ApkContainer(tmp_path / "missing.apk")
    path = _write(tmp_path, b"not a zip at all")
    with pytest.raises(ContainerError, match="not a readable zip"):
        ApkContainer(path)


def test_container_entry_count_limit(tmp_path: Path) -> None:
    path = _write(tmp_path, build_zip([("a", b"1"), ("b", b"2"), ("c", b"3")]))
    with pytest.raises(ContainerError, match="entry count"):
        ApkContainer(path, ContainerLimits(max_entries=2))


def test_container_declared_entry_size_limit(tmp_path: Path) -> None:
    path = _write(tmp_path, build_zip([("big.bin", b"A" * 100)]))
    limits = ContainerLimits(max_entry_uncompressed=50)
    with pytest.raises(ContainerError, match="declares"):
        ApkContainer(path, limits)


def test_container_total_size_limit(tmp_path: Path) -> None:
    path = _write(tmp_path, build_zip([("a.bin", b"A" * 80), ("b.bin", b"B" * 80)]))
    limits = ContainerLimits(max_entry_uncompressed=100, max_total_uncompressed=100)
    with pytest.raises(ContainerError, match="total uncompressed"):
        ApkContainer(path, limits)


def test_container_read_max_bytes_is_enforced(tmp_path: Path) -> None:
    path = _write(tmp_path, build_zip([("a.bin", b"1234567890")]))
    with ApkContainer(path) as container:
        assert container.read("a.bin", max_bytes=10) == b"1234567890"
        with pytest.raises(ContainerError, match="limit"):
            container.read("a.bin", max_bytes=5)
        with pytest.raises(ContainerError, match="entry not found"):
            container.read("nope")


def test_synthetic_apk_opens_and_contains_expected_entries(tmp_path: Path) -> None:
    path = _write(tmp_path, build_synthetic_apk())
    with ApkContainer(path) as container:
        names = set(container.names())
        assert {
            "AndroidManifest.xml",
            "classes.dex",
            "lib/arm64-v8a/libovrplatformloader.so",
            "lib/armeabi-v7a/libovrplatformloader.so",
            "assets/config.json",
        } <= names
        assert container.hash_entry("AndroidManifest.xml")
