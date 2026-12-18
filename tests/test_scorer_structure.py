import pathlib
import re

import pytest

from backend.scout import scorer
from backend.scout.scorer import (
    SCORER_FIELDS_WITHOUT_A_WRITER,
    SCORER_READ_FIELDS,
    VACANT_TAX_DELINQUENT_BONUS,
    _motivation_score,
    calculate_distress_score,
    score_breakdown,
)

PRODUCTION = [path for path in pathlib.Path("backend").rglob("*.py")]


def _base(**extra):
    prop = {"beds": 3, "sqft": 1400, "property_type": "single family", "years_owned": 12}
    prop.update(extra)
    return prop


def test_vacancy_and_tax_delinquency_together_beat_either_alone():
    vacant = _motivation_score(_base(vacant=True))
    delinquent = _motivation_score(_base(distress_type="tax_delinquent"))
    both = _motivation_score(_base(vacant=True, distress_type="tax_delinquent"))
    assert both > vacant
    assert both > delinquent
    assert both - vacant >= VACANT_TAX_DELINQUENT_BONUS


@pytest.mark.parametrize(
    "flags",
    [
        {"vacant": True},
        {"distress_type": "tax_delinquent"},
        {"tax_delinquent_amount": 50000},
        {},
    ],
)
def test_the_coincidence_bonus_needs_both_halves(flags):
    scored = _motivation_score(_base(**flags))
    both = _motivation_score(_base(vacant=True, distress_type="tax_delinquent"))
    if flags.get("vacant") and flags.get("distress_type") == "tax_delinquent":
        assert scored == both
    else:
        assert scored < both


def test_tax_delinquency_is_recognised_from_an_amount_as_well_as_a_type():
    by_type = _motivation_score(_base(vacant=True, distress_type="tax_delinquent"))
    by_amount = _motivation_score(_base(vacant=True, tax_delinquent_amount=50000))
    assert by_amount == by_type


@pytest.mark.parametrize(
    "pair",
    [
        "vacant and absentee",
        "vacant and pre_fc",
        "vacant and free_clear",
        "absentee and tax_del",
        "vacant and tax_del",
        "tax_del and free_clear",
    ],
)
def test_every_documented_interaction_is_still_present(pair):
    source = pathlib.Path("backend/scout/scorer.py").read_text()
    assert f"if {pair}:" in source, f"interaction {pair!r} was removed"


def test_the_score_stays_inside_its_declared_range():
    everything = _base(
        vacant=True,
        absentee_owner=True,
        free_and_clear=True,
        pre_foreclosure=True,
        nts_date="2026-01-01",
        nod_date="2026-01-01",
        distress_type="tax_delinquent",
        tax_delinquent_amount=900000,
        lien_amount=90000000,
        equity_pct=95,
        auction_date="2026-02-01",
        price_reduced=True,
        price_drop_count=4,
        days_on_market=200,
        years_owned=40,
        owner_mailing_state="NV",
    )
    assert _motivation_score(everything) == 100
    assert 0 <= calculate_distress_score(everything) <= 100


def test_the_breakdown_agrees_with_the_published_score():
    prop = _base(vacant=True, distress_type="tax_delinquent", estimated_arv=40000000)
    breakdown = score_breakdown(dict(prop))
    assert breakdown["disqualified"] is False
    assert breakdown["motivation"] == _motivation_score(prop)
    assert 0 <= breakdown["distress_score"] <= 100


def test_the_breakdown_reports_a_disqualification_rather_than_a_score():
    breakdown = score_breakdown({"beds": 0, "sqft": 1400})
    assert breakdown["disqualified"] is True
    assert breakdown["disqualified_reason"] == "no_beds"
    assert breakdown["distress_score"] == 0


def test_the_breakdown_never_raises_on_junk():
    for junk in [{}, {"beds": 3, "sqft": 1400, "equity_pct": "x"}, _base(estimated_arv="40000000")]:
        result = score_breakdown(dict(junk))
        assert "distress_score" in result


def _has_writer(field: str) -> bool:
    needle = f'"{field}"'
    alt = f"'{field}'"
    for path in PRODUCTION:
        if path.as_posix() == "backend/scout/scorer.py":
            continue
        text = path.read_text()
        if needle in text or alt in text:
            return True
    return False


@pytest.mark.parametrize("field", SCORER_READ_FIELDS)
def test_no_new_phantom_field_enters_the_scorer(field):
    if field in SCORER_FIELDS_WITHOUT_A_WRITER:
        pytest.skip(f"{field} is a known unpopulated field, recorded in the sweep report")
    assert _has_writer(field), (
        f"the scorer reads {field!r} but nothing writes it; "
        "either populate it or add it to SCORER_FIELDS_WITHOUT_A_WRITER with a note"
    )


def test_the_known_phantom_list_stays_honest():
    for field in SCORER_FIELDS_WITHOUT_A_WRITER:
        assert field in SCORER_READ_FIELDS
        assert not _has_writer(field), (
            f"{field} now has a writer and should be removed from SCORER_FIELDS_WITHOUT_A_WRITER"
        )


def test_the_read_field_list_covers_what_the_scorer_actually_reads():
    source = pathlib.Path("backend/scout/scorer.py").read_text()
    body = source.split("SCORER_FIELDS_WITHOUT_A_WRITER")[-1]
    read = set(re.findall(r'prop\.get\("([a-z_]+)"\)', body))
    structural = {"property_type", "land_use", "address", "beds", "sqft", "distress_type", "apn", "estimated_arv", "comp_count", "price_per_sqft", "city", "state", "baths", "latitude", "longitude", "zip"}
    assert read - structural - set(SCORER_READ_FIELDS) == set()
