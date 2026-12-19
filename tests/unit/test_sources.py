from __future__ import annotations

import pytest

from questlegacy.errors import EvidenceViolation, MalformedInputError
from questlegacy.research.confidence import Reliability
from questlegacy.research.sources import Source


def _valid_dict() -> dict[str, object]:
    return {
        "id": "S-99",
        "url": "https://example.org/page",
        "title": "Example source",
        "accessed_at": "2026-12-18",
    }


def test_source_from_dict_defaults_reliability_to_medium() -> None:
    source = Source.from_dict(_valid_dict())
    assert source.reliability is Reliability.MEDIUM
    assert source.publisher is None
    assert source.sha256 is None


def test_source_from_dict_full() -> None:
    payload = _valid_dict()
    payload.update(
        {
            "publisher": "Example",
            "reliability": "high",
            "archived_url": "https://web.archive.org/example",
            "sha256": "a" * 64,
            "notes": "note",
        }
    )
    source = Source.from_dict(payload)
    assert source.reliability is Reliability.HIGH
    assert source.archived_url == "https://web.archive.org/example"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("url", "ftp://example.org/file"),
        ("url", ""),
        ("title", "   "),
        ("accessed_at", "18/12/2026"),
        ("id", "-bad"),
        ("sha256", "xyz"),
        ("sha256", "A" * 64),
        ("reliability", "very-high"),
        ("archived_url", "web.archive.org/x"),
    ],
)
def test_source_rejects_invalid_values(field: str, value: object) -> None:
    payload = _valid_dict()
    payload[field] = value
    with pytest.raises(EvidenceViolation):
        Source.from_dict(payload)


def test_source_rejects_missing_field() -> None:
    payload = _valid_dict()
    del payload["url"]
    with pytest.raises(MalformedInputError, match="missing required field"):
        Source.from_dict(payload)


def test_source_rejects_unknown_field() -> None:
    payload = _valid_dict()
    payload["reliabilty"] = "high"
    with pytest.raises(MalformedInputError, match="unknown field"):
        Source.from_dict(payload)


def test_source_rejects_non_mapping() -> None:
    with pytest.raises(MalformedInputError):
        Source.from_dict(["not", "a", "mapping"])
