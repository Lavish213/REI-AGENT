# Open-source scrapers and data tools for real estate

Checked on GitHub 2026-12-17 (stars, last push and license from GitHub's search API).
About 300 repositories came back from 50 searches. Most are one-off tutorials, abandoned,
or for other countries. This list keeps the ones that are maintained, widely used, or the
only option in their category.

**Fit** is for this project (San Joaquin County, Python, Supabase):
**Use** = worth adding or already in use · **Maybe** = useful later or with a caveat ·
**Pattern** = read for the approach, too small or too specific to depend on.

**Before scraping any listing site:** Zillow, Redfin, Realtor.com, Facebook and LoopNet
forbid scraping in their terms of service, and block it. Government sources (assessor,
recorder, courts, open-data portals) are public records, but check each source's
allowed uses first (see Step 8 of `docs/DEAL_FINDING_PLAN.md`).

## 1. Listings and sold comps (portals)

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [ZacharyHampton/HomeHarvest](https://github.com/ZacharyHampton/HomeHarvest) | 775 | 2026-11-24 | MIT | Realtor.com: for sale, sold, pending, rentals, with coordinates and listing text | **Use** (already our comps source) |
| [johnbalvin/pyzill](https://github.com/johnbalvin/pyzill) | 107 | 2026-12-04 | MIT | Zillow search and property details (incl. Zestimate) | Maybe: second opinion on value; terms of service risk |
| [johnbalvin/gozillow](https://github.com/johnbalvin/gozillow) | 11 | 2026-12-04 | MIT | Same as pyzill, in Go | Skip (Go) |
| [ryansherby/RedfinScraper](https://github.com/ryansherby/RedfinScraper) | 101 | 2023-08-01 | MIT | Redfin listings and sold data | Skip: stale; we have `backend/comps/redfin.py` |
| [omkarcloud/realtor-com-scraper](https://github.com/omkarcloud/realtor-com-scraper) | 2 | 2026-11-17 | MIT | Realtor.com homes for sale and sold | Skip: HomeHarvest covers it |
| [RealEstateWebTools/property_web_scraper](https://github.com/RealEstateWebTools/property_web_scraper) | 133 | 2026-07-21 | MIT | Web UI to configure scrapers for any listing site | Pattern |
| [luticuzokz53/real_estate_leadbot_public](https://github.com/luticuzokz53/real_estate_leadbot_public) | 13 | 2026-10-12 | none | Zillow FSBO listings, daily email | Pattern: FSBO leads |

## 2. MLS feeds (need MLS membership and a feed key)

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [tylercollier/openresync](https://github.com/tylercollier/openresync) | 55 | 2025-09-14 | MIT | Copies a whole MLS (RESO Web API) into your own database | Maybe: once CRMLS access exists, replaces `crmls_scraper.py` polling |
| [troydavisson/PHRETS](https://github.com/troydavisson/PHRETS) | 457 | 2026-10-06 | MIT | Older RETS protocol client | Skip (PHP; RETS is being retired) |

## 3. Craigslist and Facebook Marketplace (FSBO, rentals)

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [irahorecka/pycraigslist](https://github.com/irahorecka/pycraigslist) | 56 | 2026-11-02 | MIT | Craigslist search through its JSON API, filters by category | **Use**: replace HTML scraping in `backend/scout/social_scraper.py` (check terms) |
| [irahorecka/craigslist-housing-miner](https://github.com/irahorecka/craigslist-housing-miner) | 9 | 2026-11-13 | MIT | Housing posts across all Craigslist sites | Pattern |
| [juliomalegria/python-craigslist](https://github.com/juliomalegria/python-craigslist) | 394 | 2022-08-19 | MIT-0 | Craigslist HTML wrapper | Skip: stale |
| [passivebot/facebook-marketplace-scraper](https://github.com/passivebot/facebook-marketplace-scraper) | 408 | 2024-04-29 | none | Marketplace listings via Playwright | Skip: needs a logged-in account, against Facebook's terms |

## 4. County assessor, parcels and GIS (public records)

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [openaddresses/pyesridump](https://github.com/openaddresses/pyesridump) | 365 | 2026-12-12 | MIT | Dumps any ArcGIS MapServer/FeatureServer layer, paging past record limits | **Use**: bulk-pull every San Joaquin parcel from sjmap.org instead of one APN at a time; also FEMA flood zones |
| [Bolton-and-Menk-GIS/restapi](https://github.com/Bolton-and-Menk-GIS/restapi) | 103 | 2026-11-24 | GPL-2.0 | Query and extract ArcGIS REST services | Maybe (GPL: use as a tool, don't vendor) |
| [openaddresses/openaddresses](https://github.com/openaddresses/openaddresses) | 3320 | 2026-12-17 | BSD-3 | Free address, building and parcel datasets, incl. many CA counties | Maybe: offline geocoding fallback |
| [caesarw0/lancaster-property-tax-scraper](https://github.com/caesarw0/lancaster-property-tax-scraper) | 3 | 2025-06-16 | MIT | Delinquent tax list from a county site | Pattern (PA) |
| [domfahey/regrid](https://github.com/domfahey/regrid) | 0 | 2026-12-17 | MIT | Python client for Regrid's paid nationwide parcel API | Maybe: if we buy Regrid |

## 5. Courts, foreclosures, auctions and tax sales

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [open-austin/indigent-defense-stats](https://github.com/open-austin/indigent-defense-stats) | 31 | 2026-11-18 | MIT | Case records from Tyler Technologies Odyssey court portals | Maybe: only if San Joaquin Superior Court's portal is Odyssey (verify). Would fix our probate, divorce and eviction scrapers |
| [freelawproject/juriscraper](https://github.com/freelawproject/juriscraper) | 677 | 2026-12-16 | BSD-2 | Appellate and federal court opinions and dockets | Skip: not county trial-court filings |
| [mikaelschivi/realauction_data_scraper](https://github.com/mikaelschivi/realauction_data_scraper) | 4 | 2026-01-13 | none | Tax-deed and foreclosure auctions on RealAuction | Pattern: only if SJ uses RealAuction |
| [Fir666as/auctions-scraper](https://github.com/Fir666as/auctions-scraper) | 1 | 2026-10-12 | MIT | Foreclosure and tax-deed auctions from several sites | Pattern |
| [BlackFalconData-org/auction-com-scraper](https://github.com/BlackFalconData-org/auction-com-scraper) | 0 | 2026-12-05 | none | Auction.com foreclosure and REO listings by state | Pattern: bank-owned inventory |
| [xhimatty/auctioncom-foreclosure-monitor](https://github.com/xhimatty/auctioncom-foreclosure-monitor) | 1 | 2026-08-02 | none | Daily Auction.com foreclosure listings | Pattern |
| [terrellkday/Coweta-Leads-Scraper](https://github.com/terrellkday/Coweta-Leads-Scraper) (and Cherokee, Clayton) | 0 | 2026-12-17 | none | Daily county tax sales and legal notices to leads | Pattern: same idea as trustee-sale notices (plan Step 7a) |
| [masond84/Florida-Foreclosure-Web-Scraper](https://github.com/masond84/Florida-Foreclosure-Web-Scraper) | 7 | 2024-10-03 | none | Daily Florida foreclosure auctions | Skip (FL) |
| [jersey-mike/civilview-salesweb-scraper](https://github.com/jersey-mike/civilview-salesweb-scraper) | 1 | 2026-05-02 | MIT | Sheriff sales on CivilView | Skip (NJ/PA platform) |

## 6. Permits and code violations

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [afeld/sodapy](https://github.com/afeld/sodapy) | 433 | 2026-07-06 | MIT | Client for Socrata open-data portals (permits, violations, 311 in many cities) | Maybe: check whether Stockton, Tracy or Lodi publish on Socrata |
| [mzhc1/building-permit-scraper](https://github.com/mzhc1/building-permit-scraper) | 1 | 2026-09-11 | MIT | City permit portals with no API, with output checks | Pattern |
| [ceadigital/building-permits-code-violations-scraper](https://github.com/ceadigital/building-permits-code-violations-scraper) | 0 | 2026-11-13 | MIT | Permits and code violations from open-data portals | Pattern |

## 7. Rentals (rent estimates for landlord buyers)

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| HomeHarvest (above) | | | MIT | `listing_type="for_rent"` | **Use**: rent comps without a new tool |
| [adinutzyc21/apartments-scraper](https://github.com/adinutzyc21/apartments-scraper) | 72 | 2025-05-14 | Apache-2.0 | Apartments.com listings | Skip: HomeHarvest covers rentals |

## 8. Commercial (not our market today)

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [omkarcloud/loopnet-scraper](https://github.com/omkarcloud/loopnet-scraper) | 5 | 2026-11-17 | MIT | LoopNet listings | Skip |
| [logiover/crexi-scraper](https://github.com/logiover/crexi-scraper) | 3 | 2026-07-13 | MIT | Crexi listings, cap rates | Skip |

## 9. Public datasets and APIs (no scraping needed)

| Project | ★ | Updated | License | Gets | Fit |
|---|---|---|---|---|---|
| [datamade/census](https://github.com/datamade/census) | 684 | 2026-05-15 | BSD-3 | Census API: income, vacancy, owner-occupancy by tract | Maybe: neighborhood context for scoring |
| [mmann1123/pytidycensus](https://github.com/mmann1123/pytidycensus) | 17 | 2026-12-03 | MIT | Census ACS plus geometry | Maybe |
| [casonk/zillow-public-data](https://github.com/casonk/zillow-public-data) | 2 | 2026-12-01 | MIT | Downloads Zillow Research's free CSVs (home value and rent indexes by ZIP) | Maybe: ZIP-level market trend |
| [mvexel/overpass-api-python-wrapper](https://github.com/mvexel/overpass-api-python-wrapper) | 401 | 2026-01-08 | none | OpenStreetMap queries | Skip: `backend/lib/osm.py` already does this |
| US Census geocoder | | | public | Address to coordinates | **Use** (built in `backend/lib/geocoder.py`) |
| FEMA National Flood Hazard Layer | | | public | Flood zone per parcel, via its ArcGIS REST service | **Use** with pyesridump: flood zone changes insurance cost and ARV |

## 10. General scraping frameworks

| Project | ★ | Updated | License | Use it for | Fit |
|---|---|---|---|---|---|
| [scrapy/scrapy](https://github.com/scrapy/scrapy) | 65,919 | 2026-12-16 | BSD-3 | Large multi-page crawls with retries and rate limits | Maybe: if scrapers multiply |
| [D4Vinci/Scrapling](https://github.com/D4Vinci/Scrapling) | 109,732 | 2026-12-13 | BSD-3 | Selectors that survive site redesigns; built-in browser fetcher | Maybe: for court and county pages that keep changing |
| [unclecode/crawl4ai](https://github.com/unclecode/crawl4ai) | 89,104 | 2026-12-16 | Apache-2.0 | Pages to clean markdown for LLM extraction | Maybe: newspaper legal notices |
| [firecrawl/firecrawl](https://github.com/firecrawl/firecrawl) | 221,290 | 2026-12-17 | AGPL-3.0 | Same, hosted or self-hosted | Skip: AGPL; use crawl4ai |

## What to do with this

1. **pyesridump on sjmap.org:** pull every San Joaquin parcel (owner, mailing address,
   land and improvement values) into Supabase once a month. That powers the
   portfolio-owner and land-ratio signals (plan Step 7b) and finds out-of-state and
   long-held owners across the whole county, not just the APNs a list hands us.
2. **pycraigslist** in place of HTML scraping in `social_scraper.py`.
3. **FEMA flood zone** per parcel through the same ArcGIS tool.
4. **Find out which court case system San Joaquin uses.** If it's Tyler Odyssey,
   open-austin's scraper is the starting point for probate and eviction leads. Compliance
   check first.
5. Leave Zillow, Facebook and LoopNet scrapers alone: terms-of-service risk, and
   HomeHarvest plus public records cover what we need.
