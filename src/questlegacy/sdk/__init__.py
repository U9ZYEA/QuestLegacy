"""SDK release-train registry and comparison."""

from .compare import SdkComparison, compare_trains
from .models import (
    ApiEntry,
    ApiKind,
    ApiStatus,
    SdkVersion,
    normalize_release_train,
)
from .registry import SdkRegistry, load_sdk_registry, parse_registry, require_train
from .report import (
    REGISTRY_LIMITATIONS,
    render_comparison_json,
    render_comparison_markdown,
    render_registry_json,
    render_registry_markdown,
    select_registry,
)
from .usage import SCHEMA_VERSION as USAGE_SCHEMA_VERSION
from .usage import (
    USAGE_LIMITATIONS,
    MatchedApi,
    ObservedEvidence,
    SdkUsageReport,
    UnobservedApi,
    UnregisteredSymbol,
    build_sdk_usage,
)
from .usage_report import render_usage_json, render_usage_markdown

__all__ = [
    "REGISTRY_LIMITATIONS",
    "USAGE_LIMITATIONS",
    "USAGE_SCHEMA_VERSION",
    "ApiEntry",
    "ApiKind",
    "ApiStatus",
    "MatchedApi",
    "ObservedEvidence",
    "SdkComparison",
    "SdkRegistry",
    "SdkUsageReport",
    "SdkVersion",
    "UnobservedApi",
    "UnregisteredSymbol",
    "build_sdk_usage",
    "compare_trains",
    "load_sdk_registry",
    "normalize_release_train",
    "parse_registry",
    "render_comparison_json",
    "render_comparison_markdown",
    "render_registry_json",
    "render_registry_markdown",
    "render_usage_json",
    "render_usage_markdown",
    "require_train",
    "select_registry",
]
