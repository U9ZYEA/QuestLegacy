from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from questlegacy.database.repository import QuestLegacyRepository

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[QuestLegacyRepository]:
    repository = QuestLegacyRepository.open(tmp_path / "questlegacy.db")
    try:
        yield repository
    finally:
        repository.close()


@pytest.fixture
def data_dir() -> Path:
    return DATA_DIR
