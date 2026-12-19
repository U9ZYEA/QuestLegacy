from __future__ import annotations

from questlegacy.testing.validation import validate_fixtures


def test_validate_fixtures_all_pass() -> None:
    results = validate_fixtures()
    assert len(results) >= 14
    failed = [result for result in results if not result.ok]
    assert failed == []
    names = {result.name for result in results}
    assert "synthetic apk analysis" not in names  # precondition, not a check row
    assert "synthetic manifest" in names
    assert "synthetic ELF + native SDK libraries" in names
    assert "synthetic endpoints + redaction" in names
    assert "protocol trace redaction" in names
    assert "compatibility matrix unknown propagation" in names
    assert "adapter interfaces and simulated mock probes" in names
    assert "sdk usage correlation" in names
    assert "quest1 fit triage" in names
    assert "malformed:truncated_zip" in names
    assert "malformed:corrupt_dex" in names
    assert "malformed:corrupt_elf" in names
    assert "malformed:bad_axml" in names
