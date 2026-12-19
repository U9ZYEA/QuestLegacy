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

__all__ = [
    "REGISTRY_LIMITATIONS",
    "ApiEntry",
    "ApiKind",
    "ApiStatus",
    "SdkComparison",
    "SdkRegistry",
    "SdkVersion",
    "compare_trains",
    "load_sdk_registry",
    "normalize_release_train",
    "parse_registry",
    "render_comparison_json",
    "render_comparison_markdown",
    "render_registry_json",
    "render_registry_markdown",
    "require_train",
    "select_registry",
]
