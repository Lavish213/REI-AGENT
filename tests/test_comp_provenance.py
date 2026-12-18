import pathlib
import re

import pytest

from backend.comps.provenance import (
    INDEPENDENT_VALUATION_TIERS,
    LICENSE_TIERS,
    describe,
    license_tier_for,
    permits_independent_valuation,
)

MIGRATION = pathlib.Path("supabase/migrations/20261215_comp_license_tier.sql")


@pytest.mark.parametrize(
    "source,tier",
    [
        ("metrolist", "licensed_feed"),
        ("bridge_avm", "licensed_feed"),
        ("crmls", "licensed_feed"),
        ("rentcast", "paid_api"),
        ("batchdata", "paid_api"),
        ("assessor", "public_record"),
        ("tax_scraper", "public_record"),
        ("homeharvest", "scrape"),
        ("redfin", "scrape"),
        ("operator", "operator"),
        ("manual", "operator"),
    ],
)
def test_known_sources_map_to_a_tier(source, tier):
    assert license_tier_for(source) == tier


@pytest.mark.parametrize("source", ["RentCast", "  rentcast  ", "REDFIN", "MetroList"])
def test_source_matching_ignores_case_and_padding(source):
    assert license_tier_for(source) != "unknown"


@pytest.mark.parametrize("source", ["", "   ", None, 7, [], {}, "some_new_vendor"])
def test_an_unrecognised_source_is_unknown_not_assumed_licensed(source):
    assert license_tier_for(source) == "unknown"
    assert permits_independent_valuation(license_tier_for(source)) is False


@pytest.mark.parametrize("tier", LICENSE_TIERS)
def test_only_licensed_feed_and_public_record_permit_independent_valuation(tier):
    expected = tier in ("licensed_feed", "public_record")
    assert permits_independent_valuation(tier) is expected


def test_a_paid_api_does_not_count_as_independent_valuation_evidence():
    assert permits_independent_valuation("paid_api") is False
    assert permits_independent_valuation("scrape") is False


@pytest.mark.parametrize("tier", [None, 7, "", "LICENSED_FEED", "licensed feed"])
def test_malformed_tiers_are_refused(tier):
    assert permits_independent_valuation(tier) is False


def test_the_migration_constraint_matches_the_python_tier_set():
    sql = MIGRATION.read_text()
    match = re.search(r"license_tier IN \(([^)]*)\)", sql)
    assert match, "no CHECK constraint found in the migration"
    in_sql = {value.strip().strip("'") for value in match.group(1).split(",")}
    assert in_sql == set(LICENSE_TIERS)


def test_every_tier_the_migration_backfills_is_a_known_tier():
    sql = MIGRATION.read_text()
    assigned = set(re.findall(r"SET license_tier = '([a-z_]+)'", sql))
    assert assigned
    assert assigned <= set(LICENSE_TIERS)


def test_describe_reports_source_tier_and_permission_together():
    assert describe("rentcast") == {
        "source": "rentcast",
        "license_tier": "paid_api",
        "permits_independent_valuation": False,
    }
    assert describe("metrolist")["permits_independent_valuation"] is True
    assert describe(None)["source"] is None


def test_independent_tiers_are_a_subset_of_declared_tiers():
    assert INDEPENDENT_VALUATION_TIERS <= set(LICENSE_TIERS)


class _Table:
    def __init__(self):
        self.inserted = None

    def insert(self, payload):
        self.inserted = payload
        return self

    def execute(self):
        return type("R", (), {"data": [{"id": "comp-1"}]})()


class _Client:
    def __init__(self):
        self.comps = _Table()

    def table(self, name):
        assert name == "comps"
        return self.comps


def test_insert_comp_derives_the_tier_from_the_source(monkeypatch):
    from backend.lib import db

    client = _Client()
    monkeypatch.setattr(db, "_get_client", lambda: client)
    db.insert_comp({"subject_property_id": "p1", "source": "homeharvest"})
    assert client.comps.inserted["license_tier"] == "scrape"


def test_insert_comp_does_not_override_an_explicit_tier(monkeypatch):
    from backend.lib import db

    client = _Client()
    monkeypatch.setattr(db, "_get_client", lambda: client)
    db.insert_comp({"subject_property_id": "p1", "source": "homeharvest", "license_tier": "operator"})
    assert client.comps.inserted["license_tier"] == "operator"


def test_insert_comp_does_not_mutate_the_callers_dict(monkeypatch):
    from backend.lib import db

    client = _Client()
    monkeypatch.setattr(db, "_get_client", lambda: client)
    original = {"subject_property_id": "p1", "source": "rentcast"}
    db.insert_comp(original)
    assert "license_tier" not in original


def test_the_live_rentcast_writer_records_a_tier():
    source = pathlib.Path("backend/lib/db.py").read_text()
    assert "'license_tier': license_tier_for('rentcast')" in source
