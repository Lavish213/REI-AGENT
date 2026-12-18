import pathlib

import pytest

import backend.lib.census as census

SCORING_MODULES = [
    "backend/scout/scorer.py",
    "backend/scout/cron.py",
    "backend/scout/parser.py",
    "backend/scout/crmls_scraper.py",
    "backend/scout/expired.py",
    "backend/scout/tax_scraper.py",
    "backend/scout/court_scraper.py",
]

DEMOGRAPHIC_TERMS = [
    "median_household_income",
    "owner_occupancy_rate",
    "get_census_motivation_bonus",
]


def test_the_demographic_scoring_bonus_is_gone():
    assert not hasattr(census, "get_census_motivation_bonus")


@pytest.mark.parametrize("module", SCORING_MODULES)
def test_no_scoring_module_imports_census(module):
    source = pathlib.Path(module).read_text()
    assert "census" not in source.lower(), f"{module} reaches for census data"


@pytest.mark.parametrize("term", DEMOGRAPHIC_TERMS)
def test_no_module_turns_tract_demographics_into_points(term):
    hits = []
    for path in pathlib.Path("backend").rglob("*.py"):
        if path.as_posix() == "backend/lib/census.py":
            continue
        if term in path.read_text():
            hits.append(path.as_posix())
    assert hits == [], f"{term} is referenced outside the census module: {hits}"


def test_census_still_only_reports_and_never_scores():
    exported = [name for name in dir(census) if not name.startswith("_")]
    assert "get_census_data" in exported
    assert not any("bonus" in name or "score" in name for name in exported)
