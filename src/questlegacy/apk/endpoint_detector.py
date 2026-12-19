"""Candidate endpoint extraction from DEX strings, native strings, and assets.

Every candidate URL passes through `redact_url` before it is recorded, so
credentials embedded in query strings or userinfo never reach a report.
Host-family classification covers the Meta/Oculus domains called out in the
Phase 0 report; everything else that appears as an http(s) URL is third_party.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..protocols.redaction import redact_text, redact_url
from ..research.confidence import Confidence
from .dex import DexFile
from .evidence import Method

MAX_ENDPOINTS = 1000
MAX_SOURCES_PER_ENDPOINT = 8
MAX_NATIVE_STRING_SCAN = 32 * 1024 * 1024
MAX_ASSET_TEXT_BYTES = 2 * 1024 * 1024

_TEXT_ASSET_SUFFIXES = (
    ".json",
    ".xml",
    ".txt",
    ".cfg",
    ".ini",
    ".yaml",
    ".yml",
    ".html",
    ".htm",
    ".js",
    ".csv",
    ".properties",
    ".plist",
)

_URL_RE = re.compile(r"https?://[^\s\"'<>\\`{}|^]+")
_HOST_RE = re.compile(
    r"(?<![A-Za-z0-9.-])"
    r"((?:[A-Za-z0-9-]+\.)*(?:graph\.oculus\.com|oculus\.com|oculuscdn\.com"
    r"|meta\.com|facebook\.com|fbcdn\.net))"
    r"(?![A-Za-z0-9.-])",
    re.IGNORECASE,
)
_PRINTABLE_RUN = re.compile(rb"[\x20-\x7e]{6,}")
_TRAILING_PUNCTUATION = ").,;:!?"


def classify_host(host: str) -> str:
    host = host.lower().rstrip(".")
    if host == "graph.oculus.com":
        return "graph.oculus.com"
    if host == "oculus.com" or host.endswith(".oculus.com"):
        return "oculus.com"
    if host.endswith(".oculuscdn.com") or host == "oculuscdn.com":
        return "oculus.com"
    if host == "meta.com" or host.endswith(".meta.com"):
        return "meta.com"
    if host in ("facebook.com", "fb.me", "fbcdn.net", "facebook.net") or host.endswith(
        (".facebook.com", ".fbcdn.net", ".facebook.net")
    ):
        return "facebook"
    return "third_party"


def _valid_host(host: str) -> bool:
    if not host or len(host) > 253:
        return False
    if "." not in host:
        return False
    labels = host.split(".")
    if any(not label or len(label) > 63 for label in labels):
        return False
    return all(re.fullmatch(r"[A-Za-z0-9-]+", label) for label in labels)


@dataclass(frozen=True, slots=True)
class Endpoint:
    value: str
    host: str
    family: str
    sources: tuple[str, ...]
    methods: tuple[Method, ...]
    confidence: Confidence = Confidence.OBSERVED

    def to_dict(self) -> dict[str, object]:
        return {
            "value": self.value,
            "host": self.host,
            "family": self.family,
            "sources": list(self.sources),
            "methods": [m.value for m in self.methods],
            "confidence": self.confidence.value,
        }


class _Collector:
    def __init__(self) -> None:
        self._data: dict[str, dict[str, object]] = {}

    def add(self, value: str, host: str, source: str, method: Method) -> None:
        key = value
        source = redact_text(source)
        record = self._data.get(key)
        if record is None:
            if len(self._data) >= MAX_ENDPOINTS:
                return
            record = {
                "host": host,
                "sources": [],
                "methods": [],
            }
            self._data[key] = record
        sources: list[str] = record["sources"]  # type: ignore[assignment]
        methods: list[Method] = record["methods"]  # type: ignore[assignment]
        if source not in sources and len(sources) < MAX_SOURCES_PER_ENDPOINT:
            sources.append(source)
        if method not in methods:
            methods.append(method)

    def build(self) -> tuple[Endpoint, ...]:
        endpoints: list[Endpoint] = []
        for value in sorted(self._data):
            record = self._data[value]
            host = str(record["host"])
            sources = tuple(sorted(record["sources"]))  # type: ignore[arg-type]
            methods = tuple(sorted(record["methods"], key=lambda m: m.value))  # type: ignore[arg-type]
            endpoints.append(
                Endpoint(
                    value=value,
                    host=host,
                    family=classify_host(host),
                    sources=sources,
                    methods=methods,
                )
            )
        endpoints.sort(key=lambda e: (e.family, e.host, e.value))
        return tuple(endpoints)


def _scan_text(text: str, source: str, method: Method, collector: _Collector) -> None:
    for match in _URL_RE.finditer(text):
        raw = match.group(0).rstrip(_TRAILING_PUNCTUATION)
        try:
            parts = urlsplit(raw)
        except ValueError:
            continue
        host = (parts.hostname or "").lower()
        if not _valid_host(host):
            continue
        value = redact_url(raw)
        collector.add(value, host, source, method)
    # Bare hosts only: mask full URLs before host scanning so a URL does not
    # also produce a duplicate bare-host endpoint.
    host_text = redact_text(_URL_RE.sub(" ", text))
    for match in _HOST_RE.finditer(host_text):
        host = match.group(1).lower().rstrip(".")
        if not _valid_host(host):
            continue
        collector.add(host, host, source, method)


def extract_endpoints(
    dex_files: tuple[DexFile, ...],
    native_strings: tuple[tuple[str, bytes], ...],
    asset_texts: tuple[tuple[str, str], ...],
) -> tuple[Endpoint, ...]:
    """Extract URL/host candidates from every text-bearing container."""
    collector = _Collector()
    for dex in dex_files:
        source = f"dex:{dex.entry_name}"
        for value in dex.strings:
            if "http" in value or "." in value:
                _scan_text(value, source, Method.DEX_STRING, collector)

    for path, data in native_strings:
        source = f"native:{path}"
        bound = data[:MAX_NATIVE_STRING_SCAN]
        for run in _PRINTABLE_RUN.finditer(bound):
            text = run.group(0).decode("ascii", errors="ignore")
            if "http" in text or "." in text:
                _scan_text(text, source, Method.ELF_STRING, collector)

    for path, text in asset_texts:
        source = f"asset:{path}"
        _scan_text(text, source, Method.ASSET_STRING, collector)

    return collector.build()


def is_text_asset(path: str) -> bool:
    lowered = path.lower()
    return lowered.endswith(_TEXT_ASSET_SUFFIXES)
