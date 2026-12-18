# Source compliance registry

Every source the system reads, what we take from it, what outreach it may feed, and
whether it is cleared. `backend/scout/sources.py` holds the same table; scrapers check it
before creating leads. A source that isn't `approved` still logs what it would have
created (`source_not_approved` lines), so nothing is lost while it waits.

Statuses: `approved` (leads may be created), `pending_attorney` (logged only, waiting on
the TCPA attorney call, ROADMAP immediate list item 4), `blocked` (never used).

Last checked: 2026-12-17. Change a status only in `sources.py`, then update this file.

| Key | Source | Data used | Outreach once approved | Status | Notes |
|---|---|---|---|---|---|
| `csv_propwire` | [Propwire CSV exports](https://propwire.com) | parcel, owner, distress tags, equity, list price | mail, call, text | `approved` | Licensed export. Calls and texts still need DNC scrub and TCPA consent rules. |
| `sjgov_tax_auction` | [San Joaquin County tax-defaulted auction list](https://www.sjgov.org/department/ttc/tax/redemption/public-auction) | APNs on the published auction list | mail | `approved` | Published public record. |
| `sjmap_parcels` | [San Joaquin County assessor parcel layer (sjmap.org)](https://sjmap.org/arcgis/rest/services/Assessor/Assessor_Parcels/MapServer/0) | situs address, owner name, mailing address, land and improvement values | mail | `approved` | Public GIS service, used to resolve APNs and enrich records. |
| `crmls` | [CRMLS RESO feed (expired, withdrawn, price-reduced)](https://api.crmls.org/reso/odata) | listing status, price history, days on market | mail, call | `pending_attorney` | Use is governed by the CRMLS data license; confirm owner outreach from expired listings is allowed. |
| `court_probate` | [San Joaquin Superior Court probate filings](https://www.sjcourts.org) | case number, decedent, property resolved by APN | mail | `pending_attorney` | Ask the attorney about contacting estates and personal representatives. |
| `court_divorce` | [San Joaquin Superior Court family law filings](https://www.sjcourts.org) | case number, party names, property resolved by APN | mail | `pending_attorney` | Sensitive. Ask the attorney before any outreach. |
| `court_eviction` | [San Joaquin Superior Court unlawful detainer filings](https://www.sjcourts.org/divisions/civil/civil-case-search/) | case number, parties | mail | `pending_attorney` | California masks most unlawful detainer records for 60 days (CCP 1161.2). Scraper currently saves party names as the address. |
| `craigslist` | [Craigslist Stockton real estate by owner](https://stockton.craigslist.org) | post URL, title, asking price | mail | `pending_attorney` | Craigslist terms prohibit automated collection. |
| `rss_price_reductions` | Configured listing RSS feeds | price reductions | none (valuation only) | `pending_attorney` | Feeds are set by environment; each feed needs its own terms check. |
| `realtor_homeharvest` | [Realtor.com sold data via HomeHarvest](https://www.realtor.com) | sold comps for valuation only | none (valuation only) | `pending_attorney` | Valuation only, never outreach. Realtor.com terms restrict scraping. |
| `nots_newspaper` | Published notices of trustee sale (legal notice pages) | APN, sale date, unpaid balance, property address | mail | `pending_attorney` | Pages set in TRUSTEE_NOTICE_URLS. Buying from owners in foreclosure falls under Civil Code 1695 and 2945; confirm contract and outreach rules first. |
| `census_geocoder` | [US Census Bureau geocoder](https://geocoding.geo.census.gov) | latitude and longitude for an address | none (valuation only) | `approved` | Free public API; valuation only. |

## Questions for the attorney

1. Probate: may we mail personal representatives named in public probate filings? Call or text?
2. Family law: may filings be used for outreach at all?
3. Unlawful detainer: given CCP 1161.2 masking, is any use allowed after the record unmasks?
4. CRMLS: does our license allow contacting owners of expired or withdrawn listings?
5. Craigslist and Realtor.com: is collecting public listing pages for internal use acceptable given their terms?
6. Trustee sale notices: what do Civil Code 1695 (home equity sales) and 2945 (foreclosure consultants) require before we mail or buy from owners in foreclosure?
7. Propwire lists: what consent do we need before calls and texts (DNC scrub, TCPA 1:1 consent rule)?
