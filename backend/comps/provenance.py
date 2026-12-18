from loguru import logger

LICENSED_FEED = "licensed_feed"
PAID_API = "paid_api"
PUBLIC_RECORD = "public_record"
SCRAPE = "scrape"
OPERATOR = "operator"
UNKNOWN = "unknown"

LICENSE_TIERS = (LICENSED_FEED, PAID_API, PUBLIC_RECORD, SCRAPE, OPERATOR, UNKNOWN)

_SOURCE_TIERS = {
    "metrolist": LICENSED_FEED,
    "bridge": LICENSED_FEED,
    "bridge_avm": LICENSED_FEED,
    "crmls": LICENSED_FEED,
    "rentcast": PAID_API,
    "batchdata": PAID_API,
    "realestateapi": PAID_API,
    "attom": PAID_API,
    "assessor": PUBLIC_RECORD,
    "recorder": PUBLIC_RECORD,
    "tax_scraper": PUBLIC_RECORD,
    "court_scraper": PUBLIC_RECORD,
    "homeharvest": SCRAPE,
    "redfin": SCRAPE,
    "realtor": SCRAPE,
    "zillow": SCRAPE,
    "operator": OPERATOR,
    "manual": OPERATOR,
}

INDEPENDENT_VALUATION_TIERS = frozenset({LICENSED_FEED, PUBLIC_RECORD})


def license_tier_for(source) -> str:
    if not isinstance(source, str):
        return UNKNOWN
    key = source.strip().lower()
    if not key:
        return UNKNOWN
    tier = _SOURCE_TIERS.get(key)
    if tier is None:
        logger.warning("comp_source_without_license_tier source={}", source)
        return UNKNOWN
    return tier


def permits_independent_valuation(tier) -> bool:
    return isinstance(tier, str) and tier in INDEPENDENT_VALUATION_TIERS


def describe(source) -> dict:
    tier = license_tier_for(source)
    return {
        "source": source if isinstance(source, str) else None,
        "license_tier": tier,
        "permits_independent_valuation": permits_independent_valuation(tier),
    }
