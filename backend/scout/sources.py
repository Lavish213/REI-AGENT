from loguru import logger

APPROVED = "approved"
BLOCKED = "blocked"
PENDING_ATTORNEY = "pending_attorney"
STATUSES = (APPROVED, BLOCKED, PENDING_ATTORNEY)

CHECKED = "2026-12-17"

SOURCES = {
    "csv_propwire": {
        "name": "Propwire CSV exports",
        "url": "https://propwire.com",
        "data": "parcel, owner, distress tags, equity, list price",
        "uses": ("mail", "call", "text"),
        "status": APPROVED,
        "notes": "Licensed export. Calls and texts still need DNC scrub and TCPA consent rules.",
    },
    "sjgov_tax_auction": {
        "name": "San Joaquin County tax-defaulted auction list",
        "url": "https://www.sjgov.org/department/ttc/tax/redemption/public-auction",
        "data": "APNs on the published auction list",
        "uses": ("mail",),
        "status": APPROVED,
        "notes": "Published public record.",
    },
    "sjmap_parcels": {
        "name": "San Joaquin County assessor parcel layer (sjmap.org)",
        "url": "https://sjmap.org/arcgis/rest/services/Assessor/Assessor_Parcels/MapServer/0",
        "data": "situs address, owner name, mailing address, land and improvement values",
        "uses": ("mail",),
        "status": APPROVED,
        "notes": "Public GIS service, used to resolve APNs and enrich records.",
    },
    "crmls": {
        "name": "CRMLS RESO feed (expired, withdrawn, price-reduced)",
        "url": "https://api.crmls.org/reso/odata",
        "data": "listing status, price history, days on market",
        "uses": ("mail", "call"),
        "status": PENDING_ATTORNEY,
        "notes": "Use is governed by the CRMLS data license; confirm owner outreach from expired listings is allowed.",
    },
    "court_probate": {
        "name": "San Joaquin Superior Court probate filings",
        "url": "https://www.sjcourts.org",
        "data": "case number, decedent, property resolved by APN",
        "uses": ("mail",),
        "status": PENDING_ATTORNEY,
        "notes": "Ask the attorney about contacting estates and personal representatives.",
    },
    "court_divorce": {
        "name": "San Joaquin Superior Court family law filings",
        "url": "https://www.sjcourts.org",
        "data": "case number, party names, property resolved by APN",
        "uses": ("mail",),
        "status": PENDING_ATTORNEY,
        "notes": "Sensitive. Ask the attorney before any outreach.",
    },
    "court_eviction": {
        "name": "San Joaquin Superior Court unlawful detainer filings",
        "url": "https://www.sjcourts.org/divisions/civil/civil-case-search/",
        "data": "case number, parties",
        "uses": ("mail",),
        "status": PENDING_ATTORNEY,
        "notes": "California masks most unlawful detainer records for 60 days (CCP 1161.2). Scraper currently saves party names as the address.",
    },
    "craigslist": {
        "name": "Craigslist Stockton real estate by owner",
        "url": "https://stockton.craigslist.org",
        "data": "post URL, title, asking price",
        "uses": ("mail",),
        "status": PENDING_ATTORNEY,
        "notes": "Craigslist terms prohibit automated collection.",
    },
    "rss_price_reductions": {
        "name": "Configured listing RSS feeds",
        "url": "",
        "data": "price reductions",
        "uses": (),
        "status": PENDING_ATTORNEY,
        "notes": "Feeds are set by environment; each feed needs its own terms check.",
    },
    "realtor_homeharvest": {
        "name": "Realtor.com sold data via HomeHarvest",
        "url": "https://www.realtor.com",
        "data": "sold comps for valuation only",
        "uses": (),
        "status": PENDING_ATTORNEY,
        "notes": "Valuation only, never outreach. Realtor.com terms restrict scraping.",
    },
    "nots_newspaper": {
        "name": "Published notices of trustee sale (legal notice pages)",
        "url": "",
        "data": "APN, sale date, unpaid balance, property address",
        "uses": ("mail",),
        "status": PENDING_ATTORNEY,
        "notes": "Pages set in TRUSTEE_NOTICE_URLS. Buying from owners in foreclosure falls under Civil Code 1695 and 2945; confirm contract and outreach rules first.",
    },
    "census_geocoder": {
        "name": "US Census Bureau geocoder",
        "url": "https://geocoding.geo.census.gov",
        "data": "latitude and longitude for an address",
        "uses": (),
        "status": APPROVED,
        "notes": "Free public API; valuation only.",
    },
}


def status(key: str) -> str:
    source = SOURCES.get(key)
    return source["status"] if source else BLOCKED


def may_create_leads(key: str, would_have: str | None = None) -> bool:
    current = status(key)
    if current == APPROVED:
        return True
    logger.info("source_not_approved source={} status={} would_have={}", key, current, would_have or "")
    return False


def may_contact(key: str, channel: str) -> bool:
    source = SOURCES.get(key)
    return bool(source) and source["status"] == APPROVED and channel in source["uses"]
