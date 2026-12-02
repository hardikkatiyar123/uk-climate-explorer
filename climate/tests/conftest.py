from pathlib import Path

import pytest

from climate.models import Parameter, Region
from climate.services.loader import save_text

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_text():
    return (FIXTURES / "Tmax_UK_sample.txt").read_text(encoding="utf-8")


@pytest.fixture
def loaded(db, sample_text):
    """Database containing the UK Tmax sample (regions/parameters are seeded by migration)."""
    uk = Region.objects.get(slug="UK")
    tmax = Parameter.objects.get(code="Tmax")
    save_text(uk, tmax, sample_text, "https://example.test/Tmax/date/UK.txt")
    return uk, tmax
