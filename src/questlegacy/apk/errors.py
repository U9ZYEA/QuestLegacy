"""Exceptions raised by the APK analyzer.

All of these are malformed-input conditions: the CLI reports them and exits 2.
Per-library ELF and per-DEX parse failures are downgraded to analysis issues
for the caller, while container corruption and an unparseable manifest stop
the analysis.
"""

from __future__ import annotations

from ..errors import MalformedInputError


class ApkAnalysisError(MalformedInputError):
    """Base class for APK analyzer failures on malformed input."""


class ContainerError(ApkAnalysisError):
    """The APK zip container is corrupt, unsafe, or over limits."""


class AxmlError(ApkAnalysisError):
    """The binary AndroidManifest.xml (AXML) could not be parsed."""


class ManifestError(ApkAnalysisError):
    """The manifest parsed but lacks required structure."""


class DexError(ApkAnalysisError):
    """A DEX file could not be parsed."""


class ElfError(ApkAnalysisError):
    """An ELF shared object could not be parsed."""
