from __future__ import annotations

import pytest

from questlegacy.errors import EvidenceViolation, MalformedInputError
from questlegacy.research.confidence import Confidence, Layer, ReproStatus, Result
from questlegacy.research.observations import Observation


def _valid_kwargs() -> dict[str, object]:
    return {
        "id": "T-001",
        "layer": Layer.ENTITLEMENT,
        "feature": "entitlement check returns a result offline",
        "result": Result.NOT_TESTED,
        "source_id": "S-01",
        "repro_status": ReproStatus.DOC_ONLY,
        "confidence": Confidence.DOCUMENTED,
    }


def _valid_dict() -> dict[str, object]:
    return {
        "id": "T-001",
        "layer": "entitlement",
        "feature": "entitlement check returns a result offline",
        "result": "not_tested",
        "source_id": "S-01",
        "repro_status": "doc_only",
        "confidence": "documented",
    }


def test_observation_accepts_unverified_record() -> None:
    observation = Observation(**_valid_kwargs())
    assert observation.layer is Layer.ENTITLEMENT
    assert observation.test_date is None


def test_confirmed_working_requires_test_date() -> None:
    kwargs = _valid_kwargs()
    kwargs.update(
        {
            "result": Result.CONFIRMED_WORKING,
            "confidence": Confidence.OBSERVED,
            "repro_status": ReproStatus.REPRODUCED,
        }
    )
    with pytest.raises(EvidenceViolation, match="requires a test_date"):
        Observation(**kwargs)


def test_confirmed_working_accepts_full_evidence() -> None:
    kwargs = _valid_kwargs()
    kwargs.update(
        {
            "result": Result.CONFIRMED_WORKING,
            "confidence": Confidence.OBSERVED,
            "repro_status": ReproStatus.REPRODUCED,
            "test_date": "2026-12-18",
            "environment": "Quest 1 v28, offline",
        }
    )
    observation = Observation(**kwargs)
    assert observation.result is Result.CONFIRMED_WORKING


def test_hypothesis_cannot_be_confirmed_working() -> None:
    kwargs = _valid_kwargs()
    kwargs.update(
        {
            "result": Result.CONFIRMED_WORKING,
            "confidence": Confidence.HYPOTHESIS,
            "repro_status": ReproStatus.REPRODUCED,
            "test_date": "2026-12-18",
        }
    )
    with pytest.raises(EvidenceViolation):
        Observation(**kwargs)


def test_documented_confidence_cannot_be_confirmed_working() -> None:
    kwargs = _valid_kwargs()
    kwargs.update(
        {
            "result": Result.CONFIRMED_WORKING,
            "confidence": Confidence.DOCUMENTED,
            "repro_status": ReproStatus.REPRODUCED,
            "test_date": "2026-12-18",
        }
    )
    with pytest.raises(EvidenceViolation, match="confidence 'observed'"):
        Observation(**kwargs)


def test_confirmed_working_requires_reproduced_status() -> None:
    kwargs = _valid_kwargs()
    kwargs.update(
        {
            "result": Result.CONFIRMED_WORKING,
            "confidence": Confidence.OBSERVED,
            "repro_status": ReproStatus.NOT_REPRODUCED,
            "test_date": "2026-12-18",
        }
    )
    with pytest.raises(EvidenceViolation, match="repro_status 'reproduced'"):
        Observation(**kwargs)


def test_reproduced_requires_test_date() -> None:
    kwargs = _valid_kwargs()
    kwargs["repro_status"] = ReproStatus.REPRODUCED
    with pytest.raises(EvidenceViolation, match="requires a test_date"):
        Observation(**kwargs)


def test_reported_confidence_cannot_be_confirmed_working() -> None:
    kwargs = _valid_kwargs()
    kwargs["result"] = Result.CONFIRMED_WORKING
    kwargs["confidence"] = Confidence.REPORTED
    kwargs["repro_status"] = ReproStatus.NOT_REPRODUCED
    with pytest.raises(EvidenceViolation):
        Observation(**kwargs)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("layer", "auth-everything"),
        ("result", "works"),
        ("confidence", "certain"),
        ("repro_status", "maybe"),
        ("test_date", "tomorrow"),
        ("feature", "  "),
        ("id", ""),
        ("source_id", ""),
    ],
)
def test_observation_rejects_invalid_values(field: str, value: object) -> None:
    payload = _valid_dict()
    payload[field] = value
    with pytest.raises(EvidenceViolation):
        Observation.from_dict(payload)


def test_observation_from_dict_unknown_field_is_malformed() -> None:
    payload = _valid_dict()
    payload["layers"] = "entitlement"
    with pytest.raises(MalformedInputError, match="unknown field"):
        Observation.from_dict(payload)


def test_observation_from_dict_missing_required_field() -> None:
    payload = _valid_dict()
    del payload["source_id"]
    with pytest.raises(MalformedInputError, match="missing required field"):
        Observation.from_dict(payload)
