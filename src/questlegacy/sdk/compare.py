"""Compare two SDK release trains from documented registry entries only."""

from __future__ import annotations

from dataclasses import dataclass

from ..errors import MalformedInputError
from .models import ApiEntry, ApiKind, SdkVersion
from .registry import SdkRegistry, require_train

COMPARISON_LIMITATIONS = (
    (
        "Compares only entries explicitly present in the registry for each release "
        "train; absence from release notes or from this registry is not evidence that "
        "an API is absent from the SDK."
    ),
    (
        "Component versions and API entries are transcribed from cited release notes; "
        "no SDK binaries or headers were inspected for this comparison."
    ),
    (
        "Community-mapped versions carry 'reported' confidence and are not verified "
        "against archived SDK packages."
    ),
    (
        "Archive-wide API entries without a release-train binding are excluded from "
        "train-to-train deltas."
    ),
)


@dataclass(frozen=True, slots=True)
class ComponentDelta:
    component: str
    a: SdkVersion | None
    b: SdkVersion | None
    change: str


@dataclass(frozen=True, slots=True)
class ApiStatusDelta:
    symbol: str
    kind: ApiKind
    area: str
    a: ApiEntry
    b: ApiEntry


@dataclass(frozen=True, slots=True)
class SdkComparison:
    registry_version: str
    a: str
    b: str
    components: tuple[ComponentDelta, ...]
    only_in_a: tuple[ApiEntry, ...]
    only_in_b: tuple[ApiEntry, ...]
    status_changes: tuple[ApiStatusDelta, ...]
    unchanged_api_count: int
    limitations: tuple[str, ...] = COMPARISON_LIMITATIONS


def _component_delta(
    a_row: SdkVersion | None, b_row: SdkVersion | None, component: str
) -> ComponentDelta:
    if a_row is not None and b_row is None:
        change = "only_in_a"
    elif a_row is None and b_row is not None:
        change = "only_in_b"
    elif (
        a_row is not None
        and b_row is not None
        and (a_row.version_label, a_row.internal_version)
        == (b_row.version_label, b_row.internal_version)
    ):
        change = "same"
    else:
        change = "changed"
    return ComponentDelta(component=component, a=a_row, b=b_row, change=change)


def _index_entries(
    entries: tuple[ApiEntry, ...], train: str
) -> dict[tuple[str, str, str], ApiEntry]:
    index: dict[tuple[str, str, str], ApiEntry] = {}
    for entry in entries:
        key = (entry.symbol, entry.kind.value, entry.area)
        if key in index:
            raise MalformedInputError(
                f"release train {train}: duplicate API entry key {key!r}"
            )
        index[key] = entry
    return index


def compare_trains(registry: SdkRegistry, a_token: str, b_token: str) -> SdkComparison:
    a = require_train(registry, a_token)
    b = require_train(registry, b_token)

    a_versions = {row.component: row for row in registry.versions_for_train(a)}
    b_versions = {row.component: row for row in registry.versions_for_train(b)}
    components = tuple(
        _component_delta(
            a_versions.get(component), b_versions.get(component), component
        )
        for component in sorted(set(a_versions) | set(b_versions))
    )

    a_entries = _index_entries(registry.api_entries_for_train(a), a)
    b_entries = _index_entries(registry.api_entries_for_train(b), b)
    only_in_a = tuple(
        sorted(
            (a_entries[key] for key in a_entries.keys() - b_entries.keys()),
            key=lambda entry: (entry.symbol.lower(), entry.kind.value, entry.area),
        )
    )
    only_in_b = tuple(
        sorted(
            (b_entries[key] for key in b_entries.keys() - a_entries.keys()),
            key=lambda entry: (entry.symbol.lower(), entry.kind.value, entry.area),
        )
    )
    changed: list[ApiStatusDelta] = []
    unchanged = 0
    for key in sorted(a_entries.keys() & b_entries.keys()):
        a_entry = a_entries[key]
        b_entry = b_entries[key]
        if (a_entry.status, a_entry.description) == (
            b_entry.status,
            b_entry.description,
        ):
            unchanged += 1
        else:
            changed.append(
                ApiStatusDelta(
                    symbol=key[0], kind=a_entry.kind, area=key[2], a=a_entry, b=b_entry
                )
            )

    return SdkComparison(
        registry_version=registry.registry_version,
        a=a,
        b=b,
        components=components,
        only_in_a=only_in_a,
        only_in_b=only_in_b,
        status_changes=tuple(changed),
        unchanged_api_count=unchanged,
    )
