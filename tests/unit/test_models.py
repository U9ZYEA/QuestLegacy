from __future__ import annotations

import pytest

from questlegacy.database.models import Application, Firmware, ServiceRecord
from questlegacy.errors import EvidenceViolation
from questlegacy.research.confidence import Confidence, Result


def test_firmware_from_dict() -> None:
    firmware = Firmware.from_dict(
        {
            "id": "v28",
            "version": "28.0.0.221.359.284529906",
            "source_id": "S-01",
            "confidence": "observed",
            "build_date": "2021-04-21",
            "codename": "vr_monterey",
        }
    )
    assert firmware.id == "v28"
    assert firmware.confidence is Confidence.OBSERVED


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "-v28"),
        ("version", "   "),
        ("source_id", ""),
        ("confidence", "certain"),
        ("build_date", "21/04/2021"),
    ],
)
def test_firmware_rejects_invalid_values(field: str, value: object) -> None:
    payload: dict[str, object] = {
        "id": "v28",
        "version": "28.0.0.221.359.284529906",
        "source_id": "S-01",
        "confidence": "observed",
    }
    payload[field] = value
    with pytest.raises(EvidenceViolation):
        Firmware.from_dict(payload)


def test_application_validates_numeric_fields() -> None:
    application = Application(
        id="A-001",
        package_name="com.example.game",
        source_id="S-01",
        confidence=Confidence.OBSERVED,
        version_code=7,
        min_sdk=29,
    )
    assert application.version_code == 7
    with pytest.raises(EvidenceViolation):
        Application(
            id="A-002",
            package_name="com.example.game",
            source_id="S-01",
            confidence=Confidence.OBSERVED,
            version_code=True,
        )


def test_service_rejects_confirmed_default() -> None:
    with pytest.raises(EvidenceViolation):
        ServiceRecord(
            id="SV-001",
            category="entitlement",
            verification_status=Result.CONFIRMED_WORKING,
            source_id="S-01",
            confidence=Confidence.DOCUMENTED,
        )


def test_service_accepts_untested_status() -> None:
    service = ServiceRecord(
        id="SV-001",
        category="entitlement",
        verification_status=Result.NOT_TESTED,
        source_id="S-01",
        confidence=Confidence.DOCUMENTED,
    )
    assert service.verification_status is Result.NOT_TESTED
