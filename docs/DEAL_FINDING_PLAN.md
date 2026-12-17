# Deal-Finding Plan: what to borrow from open source, and exactly how

Written 2026-12-17 after reading the source of seven projects (not just READMEs).
Builds on branch `phase3/price-spread` (spread scoring, CSV list price, wider comps,
Census geocoding, distance-preferred comps).

## Projects read, and what we may take

| Project | License | What we may do | What it gave us |
|---|---|---|---|
| [mariov7757/arv-mcp](https://github.com/mariov7757/arv-mcp) | MIT | Copy code, keep the notice | Comp similarity scoring with hard floors, confidence rings, renovated range, bad-record filters |
| [stlagency/bandbox](https://github.com/stlagency/bandbox) | AGPL-3.0 | Ideas only | Search-widening ladder, versioned decomposable distress score, arm's-length rules |
| [jasonmanuel-cmd/real-estate-system](https://github.com/jasonmanuel-cmd/real-estate-system) | MIT (README says private use; confirm) | Copy small pieces | California signals (portfolio owner, land ratio), "top 3 reasons", newspaper legal-notice scraping |
| [Noctivoro/openhomeleads](https://github.com/Noctivoro/openhomeleads) | AGPL-3.0 | Ideas only | List stacking, week-over-week change flags, never overwrite known data with blanks |
| [larsiusprime/openavmkit](https://github.com/larsiusprime/openavmkit) | AGPL-3.0 dual | Ideas only (formulas are public IAAO standards) | How to measure whether our values are accurate |
| [manynames3/probate-bot](https://github.com/manynames3/probate-bot) | none | Ideas only | Per-source compliance registry |
| [InsulaCRM/InsulaCRM](https://github.com/InsulaCRM/InsulaCRM) | MIT | Not needed yet | Buyer matching, for later |

Rule: AGPL and unlicensed code is never pasted in. We write our own version of the idea.

---

## Step 0 — Fix: later lists wipe earlier lists' data (do first)

**Found while comparing with openhomeleads.** `backend/scout/parser.py` sets every
missing column to `None`, and `backend/lib/db.py:upsert_property` sends every key.
Upserting on `apn` then overwrites known values with null. Import a tax-delinquent list,
then a vacant list for the same parcel, and the tax amount, NOD date, equity and the
original `distress_type` are gone. List stacking cannot work until this is fixed.

**How** (pattern from openhomeleads `src/services/ingest.ts`: `rec.x ?? existing.x`):
1. In `upsert_property`, drop keys whose value is `None` before the upsert. Columns that
   must be cleared on purpose (the ARV truth migration) already use explicit updates.
2. Stop overwriting `distress_type`: keep the existing scalar, and record every list in
   the new `property_sources` table from Step 5.
3. Rescore from the merged row, not the incoming CSV row: read the stored row, merge the
   non-null incoming values over it, then score.

**Tests:** import two CSVs for one APN with different columns; assert the first list's
values survive and the score uses both.
**Effort:** half a day.

---

## Step 1 — Comp scoring with similarity weights and hard floors

**Source:** arv-mcp `src/arv_mcp/scoring.py` and `arv.py` (MIT: copy with notice).

Today every surviving comp gets an equal vote. arv-mcp scores each comp 0–1 on several
factors and excludes any comp that fails a factor's floor, however good it is otherwise.

**Factors and bands** (full credit inside the first number, zero by the second):

| Factor | Weight | Full credit | Zero credit | Floor |
|---|---|---|---|---|
| Sqft | 17 | ±10% | ±30% | Must be within 10% at 0.5 mi or more; floor ramps from 0 next door |
| Year built | 14 | ±6 yrs | ±15 yrs | About ±11 yrs at 0.5 mi or more, ramps the same way |
| Property type | 8 | same | — | Must match (single-family vs condo etc.) |
| Beds/baths | 8 | ±1 | ±3 | None: HomeHarvest often reports 0 beds as missing data |
| Lot size | 8 | ±20% | ±50% | ~42% at range; none for condos and townhomes |
| Date sold | 8 | half-life 60 days | — | Score ≥ 0.15 (rejects sales older than ~164 days) |
| Distance | 5 | half-life 0.25 mi | — | None (tiebreak) |
| Condition | 8 | — | — | None: distress keywords only lower the weight |

**Estimate:** similarity-weighted median of $/sqft × subject sqft (`_weighted_median`).

**Bad-record filters** (also from arv-mcp `comps.py`):
- Drop $/sqft more than 5× off the pool median (garbage records). Keep our ±25% outlier band after it.
- Drop "bulk sale" records: two or more sales at the same building for the identical price.

**Distressed comps:** HomeHarvest's `text` column holds the listing description. Flag
comps containing `fixer, as-is, tlc, needs work, investor special, reo, bank owned,
short sale, foreclosure, cash only, tear down, fire damage, mold` (arv-mcp
`DISTRESS_KEYWORDS`). Give them a 0.3 condition score and keep them out of the
renovated range (Step 2). bandbox goes further and only accepts arm's-length sales; we
can't see deed types from HomeHarvest, so the keyword flag is the practical version.

**Where:** split `backend/comps/homeharvest.py` into fetching (keep) and a new
`backend/comps/scoring.py` (copied and adapted, MIT notice at the top). Request the
extra columns we need (`year_built`, `lot_sqft`, `text`, `style`), which HomeHarvest
0.8.18 already returns.
**Effort:** 2 days including tests.

**Built.** `backend/comps/scoring.py` scores every comp on the factors above, with the
distance-scaled floors; `estimate_from_sales` now prices on the similarity-weighted
median of the comps that pass every floor. Differences from arv-mcp:
- Property type is still a hard style filter before scoring (single-family only).
- Pool, basement and subdivision are skipped: HomeHarvest's frame doesn't carry them.
- Beds ±1 stays a pre-filter, but comps with 0 or missing beds are now scored instead of dropped.
- Recency and size are weights and floors now, not "keep the 3 best" filters. Comps
  within 0.5 mi are still preferred when at least 3 of them pass.
- With fewer than 3 comps passing the floors, it falls back to all comps and marks the
  result `floors_relaxed` with LOW confidence, so nothing is saved from it.
- Extra distress words: REO, bank owned, short sale, foreclosure, probate sale, trust sale.

New output fields: `excluded_by_floors`, `excluded_examples` (address + the failed
floor), `floors_relaxed`, `average_similarity`, `distress_comps`, `bulk_sales_removed`,
`extreme_ppsf_removed`. The license notice is in `docs/THIRD_PARTY_NOTICES.md`.

---

## Step 2 — Use the renovated range as ARV (affects every offer)

**Source:** arv-mcp `arv.py:renovated_range` (MIT).

Our ARV today is the median sale, which describes a *typical-condition* house. "After
repair value" should be what a *fixed-up* house sells for. With 5+ eligible comps,
arv-mcp takes the similarity-weighted 75th–90th percentile of $/sqft as the renovated
range.

**Change:**
- `estimated_arv` = renovated range low (75th percentile) when 5+ comps; otherwise the
  median, with `arv_basis = 'median'` recorded so we know which it was.
- Keep the median as `typical_value`: it's the as-is anchor Sophia can quote against.
- MAO stays `ARV × 0.70 − repairs`, now on the renovated number.

**Expected effect:** ARVs rise somewhat, so MAO and the spread rise too. Using the median
was understating ARV and making the system pass on real deals. Check with Step 4 before
and after.
**Effort:** half a day.

**Built.** With 5+ comps passing the floors (and none of the fallback), the ARV is the
similarity-weighted 75th percentile of $/sqft × sqft, and `renovated_high` is the 90th.
Comps with distress words are left out of that range. Otherwise the ARV is the weighted
median and `arv_basis = 'median'`. `typical_value` is always the median. The backtest
compares `typical_value` with the sale price, and records the ARV alongside it.
Migration `20261217_arv_basis.sql` adds `arv_basis`, `typical_value`, `renovated_high`
(and `comp_count`, `price_per_sqft` if missing). **Run it before deploying**: the scorer
now writes those fields.

---

## Step 3 — Confidence rings and a micro-market check

**Source:** arv-mcp `arv.py` `CONFIDENCE_TIERS` and `classify_comps` (MIT).

**Confidence 1–5** from how far you must reach for corroborating comps:

| Tier | Rule | Our label |
|---|---|---|
| 5 | 5+ eligible comps within 0.25 mi | HIGH |
| 4 | 5+ within 0.5 mi | HIGH |
| 3 | 3+ within 1 mi | MEDIUM |
| 2 | at least 1 with a known distance | LOW |
| 1 | none with a known distance | no ARV |

arv-mcp calibrated these on ~8,000 Phoenix homes. Stockton is less dense, so recalibrate
with Step 4.

**Micro-market check:** compute an anchor $/sqft from the 8 nearest comps (or the
subdivision median when it has 3+ sales). Drop any comp whose $/sqft is more than 20%
from the anchor, so a good physical match in a pricier pocket (Brookside vs. south
Stockton) can't inflate the value.

**Then make the scorer use only MEDIUM/HIGH values** (the open item from last session):
LOW sets `arv_confidence` but leaves `estimated_arv` empty.
**Effort:** 1 day.

**Built.** `scoring.confidence_tier` applies the rings to the final comp pool; tiers 4–5
are HIGH, 3 MEDIUM, 1–2 LOW (`confidence_tier` is returned too). A result that fell back
to relaxed floors is always tier 1. The anchor is the median $/sqft of the 8 nearest comps
(no subdivision data from HomeHarvest); a comp more than 20% off it is excluded with the
reason listed. Without coordinates there is no anchor and no tier above 1, so the old
±25% trim still runs and the result is LOW. The scorer now discards LOW results and sets
`arv_confidence = 'low_confidence'`. Geocoding (already in the scorer) is what makes
MEDIUM/HIGH possible.

---

## Step 4 — Measure accuracy before trusting any of this

**Source:** openavmkit `ratio_study.py`, `utilities/stats.py` (AGPL: reimplement the
public IAAO formulas, don't copy).

There is currently no way to know if our ARVs are right. Build a backtest:

1. `scripts/backtest_comps.py`: pull ~300 San Joaquin single-family sales from the last
   6 months via HomeHarvest.
2. For each sale, run the comps engine **as of the day before it sold**: exclude the
   house itself and any comp that sold after it. Without this cutoff the test leaks the
   answer.
3. Ratio = our value ÷ actual sale price. Report:

| Statistic | Formula | Target (IAAO, older residential) |
|---|---|---|
| Median ratio | median(value / price) | 0.90 – 1.10 |
| COD | 100 × mean(\|ratio − median\|) / median | ≤ 15 |
| PRD | mean(ratio) / (Σvalue / Σprice) | 0.98 – 1.03 |
| Within ±10% | share of ratios in 0.90–1.10 | higher is better |

4. Report each statistic by confidence tier: HIGH should beat MEDIUM, or the tiers are
   wrong.
5. Run it before and after Steps 1–3, and commit the report in `docs/test-evidence/`.

Typical-value accuracy is what this measures. The renovated range can't be backtested the
same way: check it by hand against 10 known flips.
**Needs:** realtor.com access, so it runs on Railway or a laptop, not in this sandbox.
**Effort:** 1 day.

**Built.** The logic is in `backend/comps/accuracy.py` (`ratio_study`, `summarize`,
`subjects_from_frame`, `run_backtest`). The comps engine is split into `fetch_sold`
(network) and `estimate_from_sales` (pure, with an `as_of` cutoff that drops sales on or
after that day, and undated sales). Run from the repo root:

```bash
python scripts/backtest_comps.py --sample 300
```

```bash
python scripts/backtest_comps.py --sample 50 --location "Stockton, CA"
```

It writes `docs/test-evidence/comps-backtest-<date>-<commit>.md` and `.json`. Keep the
same `--seed` (default 7) for before/after runs so the same houses are tested.

---

## Step 5 — List stacking and change flags

**Source:** openhomeleads `src/services/ingest.ts` and `src/db/schema.ts` (AGPL: ideas
only). Needs Step 0.

**Schema** (new migration):
```sql
CREATE TABLE public.property_sources (
  property_id uuid NOT NULL REFERENCES public.properties(id),
  source_label text NOT NULL,          -- e.g. 'csv:tax_delinquent_2026-12', 'crmls_expired', 'sjgov_tax_auction'
  distress_type text,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  tenant_id uuid NOT NULL DEFAULT '00000000-0000-0000-0000-000000000001' REFERENCES public.tenants(id),
  PRIMARY KEY (property_id, source_label)
);
ALTER TABLE public.properties
  ADD COLUMN IF NOT EXISTS source_count integer NOT NULL DEFAULT 1,
  ADD COLUMN IF NOT EXISTS last_delta text;   -- new | stacked | status_changed | updated
```

**Ingest:** for each upsert, insert or touch `(property_id, source_label)`. Set
`last_delta`: `new` (first time), `stacked` (seen before, new list), `status_changed`
(MLS status changed), else `updated`. `source_count` = number of distinct labels.

**Scoring:** +10 for 2 lists, +20 for 3 or more. That's on top of the existing
signal-combination bonus, which only counts flags within one record.
**Alerts:** text the operator on `stacked` and `status_changed`, not only on new leads.
**Effort:** 1 day.

**Built.** Each CSV gets a label from its file name (`csv:tax_delinquent_2026-12`), from
the scout cron and the upload endpoint alike. `merge_stored_rows` looks up the stored
row and its labels, sets `source_count` and `last_delta`, and the label is saved to
`property_sources` after the upsert. `status_changed` means the distress type or the list
price changed. The stacking bonus goes into the motivation score. Change alerts
(`format_change_alert`) go to the operator for properties that already have a lead or
score at least half the alert threshold. Migration `20261218_property_sources.sql`
must run before deploy. The MLS/court scrapers don't pass a label yet, so they don't
count toward stacking.

---

## Step 6 — A score that explains itself

**Sources:** bandbox `packages/core/src/scoring/config.ts` and `distress.ts` (ideas);
real-estate-system `backend/src/services/scoringEngine.ts` "top 3 reasons" (MIT).

Today `_motivation_score` returns one number. Change it to return components:

```python
{"key": "tax_delinquent", "label": "Taxes unpaid 3+ years", "raw": 3, "points": 45}
```

- Store `score_components` (jsonb) and `score_reasons` (top 3 labels by points) on
  `properties`, plus `score_version` (e.g. `"motivation-2026-12-17.v1"`). Bump the
  version whenever a weight changes, so old and new scores aren't compared blindly.
- Move weights into one dict in `backend/scout/scoring_config.py`.
- Sophia's call brief and the dashboard show the reasons ("Vacant · Out-of-state owner ·
  Taxes unpaid 3 years").
- The total must equal today's score for the same input (regression test on fixtures).

**Effort:** 1 day.

**Built.** Weights and labels live in `backend/scout/scoring_config.py`;
`scorer.motivation_components` returns `{key, label, points}` and the motivation score
is their capped sum. The scorer stores `score_components`, `score_reasons` (a big price
spread leads, then the top components) and `score_version`. A regression test runs 400
random properties through the old and new code and requires identical totals. Lead
SMS alerts end with "Why: …". Migration `20261219_score_reasons.sql` must run before
deploy. Not done: the dashboard and Sophia's call brief don't show the reasons yet.

Found while testing: a property whose only signal is `distress_type = tax_delinquent`
(no `tax_year`) gets 0 motivation points; tax delinquency only scores through the year
count or combinations. Left unchanged so totals stay identical; worth a weight decision.

---

## Step 7 — New lead sources and signals

**a. Trustee sale notices in newspapers** (pattern: real-estate-system
`private-seller-system/scrapers/newspaper_auctions.py`, MIT). California requires trustee
sale notices to be published in a newspaper of general circulation. These are free
pre-foreclosure leads with sale dates, our highest-scoring signal (`nts_filed`, +65).
- Find which papers carry San Joaquin County notices (the Stockton Record and local
  legal-notice papers; confirm).
- Parse APN (`\d{3}-\d{3}-\d{2}`), address, sale date and amount; match to sjmap parcels
  with the existing `tax_scraper` lookup; set `nts_date` and `auction_date`.
- Store under source label `nots_newspaper` (Step 5).
- **Effort:** 1–2 days, mostly finding the right pages.

**b. Assessor-derived signals** (real-estate-system `signalsEngine.ts`, MIT). The sjmap
parcel layer `backend/scout/tax_scraper.py` already queries returns `LAND_VALUE`,
`IMPROVEMENT_VALUE`, `OWNENAME` and `MAILADDRESS`:
- `PORTFOLIO_OWNER`: owner holds 2+ parcels (tired landlords). Query sjmap by `OWNENAME`.
- `HIGH_LAND_RATIO`: `LAND_VALUE` ≥ 70% of land + improvement (house adds little:
  teardown or lowball candidate).
- `BELOW_MARKET_VALUE`: assessed value well under the area median (long Prop 13 hold).
- **Effort:** 1 day.

**c. Craigslist through its JSON search endpoint** instead of HTML scraping, as
real-estate-system `config.py` does (`sapi.craigslist.org/web/v8/postings/search/full`).
Less breakage than `social_scraper.py`. Check Craigslist's terms first. Low priority.

**d. Fix the eviction scraper bug** (party names saved as the address) or switch it off.

**Built (a, b, d).**
- a: `backend/scout/trustee_notices.py` parses notice text (APN, T.S. number, sale date,
  unpaid balance, address), looks each APN up in sjmap, and saves the property as
  `nts_filed` with `auction_date` and `lien_amount`, under source label
  `nots_newspaper`. It runs daily at 06:30 on the pages listed in `TRUSTEE_NOTICE_URLS`
  (comma-separated, https only) and does nothing until that is set. Still to do: find
  which pages carry San Joaquin notices. Leads wait on the registry: `nots_newspaper`
  is `pending_attorney` because of Civil Code 1695/2945.
- b: `backend/scout/assessor_signals.py` adds `land_ratio`, `high_land_ratio` (≥ 70%)
  and `owner_parcel_count` (sjmap count query by owner; public owners skipped) to
  tax-auction parcels. Score weights: portfolio owner +15, high land ratio +15;
  `score_version` is now `.v2`. `BELOW_MARKET_VALUE` is not built (needs area medians).
- d: eviction candidates keep party names in `parties` and the case number in
  `source_ref`; no address is invented.
- c (Craigslist JSON) not built: the source is `pending_attorney`.

Migration `20261220_assessor_signals.sql` must run before deploy.

---

## Step 8 — Source compliance registry (before turning on court sources)

**Source:** probate-bot `docs/source-registry.md` (ideas).

- `docs/SOURCE_REGISTRY.md`: one entry per source with URL, date checked, data used,
  allowed uses (mail / call / text), legal notes, and status: `approved | blocked |
  pending_attorney`.
- Mirror it in code: `backend/scout/sources.py` with the same statuses. Every scraper
  checks its source is `approved` before creating leads; `blocked` sources still log what
  they would have found, so nothing is silently lost.
- Take the registry to the TCPA attorney call (ROADMAP immediate list, item 4). Probate,
  divorce and eviction filings are the sources to ask about.

**Effort:** half a day plus the attorney's answers.

**Built.** `backend/scout/sources.py` and `docs/SOURCE_REGISTRY.md` (a test keeps their
statuses in step). Propwire CSVs, the county tax auction list, sjmap parcels and the
Census geocoder are `approved`; CRMLS, court probate/divorce/eviction, Craigslist, RSS
feeds and Realtor.com are `pending_attorney`. The court scraper no longer creates
probate or divorce leads until its source is approved; it logs `source_not_approved`
with the APN instead. The scout cron checks `csv_propwire` the same way. The other
scrapers already write to the review queue (`save_source_candidate`,
`persist_mls_candidate`) rather than creating leads. The registry ends with the
questions to take to the attorney.

---

## Order and effort

| Order | Step | Effort | Depends on |
|---|---|---|---|
| 1 | 0 · Stop lists wiping data | 0.5 day | — |
| 2 | 4 · Backtest (baseline, before other comp changes) | 1 day | realtor.com access |
| 3 | 1 · Similarity comps | 2 days | — |
| 4 | 2 · Renovated ARV | 0.5 day | 1 |
| 5 | 3 · Confidence rings, micro-market, MEDIUM+ only | 1 day | 1 |
| 6 | 4 again · Backtest after; recalibrate rings | 0.5 day | 1–3 |
| 7 | 5 · List stacking | 1 day | 0 |
| 8 | 6 · Explainable score | 1 day | — |
| 9 | 8 · Compliance registry | 0.5 day | — |
| 10 | 7a/7b · Newspaper notices, assessor signals | 2–3 days | 5, 8 |

About two weeks of engineering. Steps 0–6 need no new accounts or services.

## Not worth copying now
- ML valuation models (openavmkit, Cook County): they need thousands of local sales and
  a feature pipeline; comps plus a backtest get most of the value.
- Full CRM, buyer matching and direct mail (InsulaCRM, openhomeleads): useful later,
  when there are deals to sell.
- Zillow and LoopNet scrapers: terms-of-service risk, and they duplicate HomeHarvest.


## Follow-up: seller approach and tax weight (2026-12-17)

Research notes: practitioners advise opening about the property and letting the owner
raise their situation; California's Home Equity Sales Contract Act (Civ. Code 1695,
including 1695.6 on misleading value statements) and the foreclosure-consultant law
(2945) make value talk with owners in foreclosure the riskiest point.

- `backend/voice/approach.py` turns a distress type into tone guidance. Sophia's call
  context (preloader and context tracker) and the two SMS writers (`drip.py`,
  `sophia_loop.py`) now get "Approach: Owner may be under financial pressure…" plus a rule
  never to raise debts, taxes, foreclosure, court cases, deaths or family matters unless
  the seller does. They no longer receive "Situation: pre-foreclosure" and the like.
- For foreclosure types (pre-foreclosure, NOD, NTS), Sophia is told not to state a value,
  price, offer or net, and the context tracker withholds ARV and MAO from her prompt.
- Tax delinquent with no known year count now scores +15 (was 0). `score_version` v3.
