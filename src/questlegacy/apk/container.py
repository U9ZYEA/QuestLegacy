"""Read-only, bounded access to an APK zip container.

Nothing is extracted to disk. Every entry is validated against a path policy,
a count ceiling, and per-entry/total size ceilings before it is read; reads are
also bounded at the stream so a lying central directory cannot exhaust memory.
"""

from __future__ import annotations

import hashlib
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from .errors import ContainerError


@dataclass(frozen=True, slots=True)
class ContainerLimits:
    max_entries: int = 100_000
    max_entry_uncompressed: int = 256 * 1024 * 1024
    max_total_uncompressed: int = 1024 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Entry:
    name: str
    uncompressed_size: int
    compressed_size: int
    is_dir: bool


def sha256_bytes(data: bytes | bytearray | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _path_is_safe(name: str) -> bool:
    if not name or "\x00" in name:
        return False
    if name.startswith(("/", "\\")):
        return False
    if "\\" in name:
        return False
    if len(name) >= 2 and name[1] == ":":
        return False
    for part in name.split("/"):
        if part in ("..", "."):
            return False
        if part == "" and not name.endswith("/"):
            # Empty segments produce ambiguous normalization; reject.
            return False
    return True


class ApkContainer:
    """Validated, read-only view over an APK file."""

    def __init__(self, path: str | Path, limits: ContainerLimits | None = None) -> None:
        self._path = Path(path)
        self._limits = limits or ContainerLimits()
        if not self._path.is_file():
            raise ContainerError(f"APK not found: {self._path}")
        try:
            self._zip = zipfile.ZipFile(self._path, mode="r")
        except (zipfile.BadZipFile, OSError) as exc:
            raise ContainerError(f"not a readable zip/APK: {exc}") from exc
        try:
            self._entries = self._validate()
        except Exception:
            self._zip.close()
            raise

    @property
    def path(self) -> Path:
        return self._path

    def _validate(self) -> tuple[Entry, ...]:
        infos = self._zip.infolist()
        if len(infos) > self._limits.max_entries:
            raise ContainerError(
                f"entry count {len(infos)} exceeds limit {self._limits.max_entries}"
            )
        total = 0
        seen: set[str] = set()
        entries: list[Entry] = []
        for info in infos:
            name = info.filename
            if not _path_is_safe(name):
                raise ContainerError(f"unsafe entry path: {name!r}")
            if name in seen:
                raise ContainerError(f"duplicate entry: {name!r}")
            seen.add(name)
            if info.flag_bits & 0x1:
                raise ContainerError(f"encrypted entry not supported: {name!r}")
            if info.file_size > self._limits.max_entry_uncompressed:
                raise ContainerError(
                    f"entry {name!r} declares {info.file_size} bytes, "
                    f"limit is {self._limits.max_entry_uncompressed}"
                )
            total += info.file_size
            if total > self._limits.max_total_uncompressed:
                raise ContainerError(
                    f"total uncompressed size exceeds limit "
                    f"{self._limits.max_total_uncompressed}"
                )
            entries.append(
                Entry(
                    name=name,
                    uncompressed_size=info.file_size,
                    compressed_size=info.compress_size,
                    is_dir=info.is_dir(),
                )
            )
        return tuple(entries)

    def entries(self) -> tuple[Entry, ...]:
        return self._entries

    def names(self) -> tuple[str, ...]:
        return tuple(entry.name for entry in self._entries)

    def has(self, name: str) -> bool:
        return name in self._zip.NameToInfo

    def iter_matching(self, predicate: Callable[[str], bool]) -> Iterator[Entry]:
        for entry in self._entries:
            if not entry.is_dir and predicate(entry.name):
                yield entry

    def read(self, name: str, *, max_bytes: int | None = None) -> bytes:
        """Read one entry with a hard ceiling on returned bytes."""
        limit = self._limits.max_entry_uncompressed
        if max_bytes is not None:
            limit = min(limit, max_bytes)
        try:
            info = self._zip.getinfo(name)
        except KeyError as exc:
            raise ContainerError(f"entry not found: {name!r}") from exc
        if info.file_size > limit:
            raise ContainerError(
                f"entry {name!r} declares {info.file_size} bytes, limit is {limit}"
            )
        chunks: list[bytes] = []
        read = 0
        try:
            with self._zip.open(info, "r") as handle:
                while True:
                    chunk = handle.read(min(1024 * 1024, limit - read + 1))
                    if not chunk:
                        break
                    read += len(chunk)
                    if read > limit:
                        raise ContainerError(
                            f"entry {name!r} exceeds read limit {limit} bytes"
                        )
                    chunks.append(chunk)
        except (zipfile.BadZipFile, OSError, RuntimeError, EOFError) as exc:
            raise ContainerError(f"cannot read entry {name!r}: {exc}") from exc
        return b"".join(chunks)

    def read_stream(self, name: str) -> Iterator[bytes]:
        """Stream an entry in bounded chunks (for hashing without loading)."""
        try:
            info = self._zip.getinfo(name)
        except KeyError as exc:
            raise ContainerError(f"entry not found: {name!r}") from exc
        limit = self._limits.max_entry_uncompressed
        read = 0
        try:
            with self._zip.open(info, "r") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    read += len(chunk)
                    if read > limit:
                        raise ContainerError(
                            f"entry {name!r} exceeds limit {limit} bytes"
                        )
                    yield chunk
        except (zipfile.BadZipFile, OSError, RuntimeError, EOFError) as exc:
            raise ContainerError(f"cannot read entry {name!r}: {exc}") from exc

    def hash_entry(self, name: str) -> str:
        digest = hashlib.sha256()
        for chunk in self.read_stream(name):
            digest.update(chunk)
        return digest.hexdigest()

    def close(self) -> None:
        self._zip.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
