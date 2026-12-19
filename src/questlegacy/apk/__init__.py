"""APK analyzer package: read-only static inspection of user-supplied APKs."""

from .analyzer import ApkAnalysis, analyze_apk
from .errors import (
    ApkAnalysisError,
    AxmlError,
    ContainerError,
    DexError,
    ElfError,
    ManifestError,
)
from .evidence import Finding, Method
from .report import render_json, render_markdown

__all__ = [
    "ApkAnalysis",
    "ApkAnalysisError",
    "AxmlError",
    "ContainerError",
    "DexError",
    "ElfError",
    "Finding",
    "ManifestError",
    "Method",
    "analyze_apk",
    "render_json",
    "render_markdown",
]
