# Repo sweep — 113 listed repositories, 2026-12-10

## What was swept

Two GitHub topic listings (`real-estate-tech`, 32 repos; `real-estate-platform`,
81 repos) plus four named projects: `morluto/rea`, `ZeroPointRepo/zillapi-n8n-templates`,
`jmvestal/dealfinder`, `ZeroPointRepo` deal-finder workflow.

## Honest triage

Of 113 repositories, **105 have no bearing on this system**. They fall into
groups that share our topic tags and nothing else: WordPress virtual-staging
plugins (5), student MERN or .NET listing sites (14), virtual tour and listing
video generators (3), CRE underwriting and lease-abstraction skill packs (2),
regional RAG search for Dubai, UAE and Australia (3), property-tax appeal and
UK crime scoring (2), GitHub profile config repos (2), and marketplace or
rental booking platforms (unnumbered remainder). None addresses seller
acquisition by voice, SMS compliance, or ARV accuracy in a California county.

Two named tools were also set aside on their merits. **`morluto/rea`** inspects
binaries, .NET assemblies and minified web bundles to recover behaviour without
source. We hold source for everything we run, so it answers a question we do
not have. **`omkarcloud/realtor-com-scraper`** offers a second listing source,
which we already have — `backend/comps/homeharvest.py` runs alongside
`backend/comps/redfin.py`.

The remaining mechanisms were worth checking against our code. Four are real
gaps. Three were already covered, and saying so is part of the finding.

---

## Finding 1 — the scorer reads a field nothing writes

**Source idea:** `openarsenalspecs/CasaBot` tracks price and status changes on
watched listings. **Status: real defect, decisive evidence.**

`backend/scout/scorer.py:165` reads `price_drop_count`:

```
dom = prop.get("days_on_market") or 0
price_drops = prop.get("price_drop_count") or 0
if dom >= 30 and price_drops >= 2:
    score += 15
elif dom >= 30:
    score += 5
elif price_drops >= 2:
    score += 5
```

No migration in `supabase/migrations/` creates a `price_drop_count` column, and
no module in `backend/` writes one — the only occurrence in the repository is
that read. Supabase rejects inserts naming an unknown column, so the field can
never be present on a row read back from `properties`. The scorer reads it at
the top level, so a nested JSON blob would not reach it either.

**Consequence:** two of the four branches are unreachable. A listing with long
days-on-market *and* repeated price cuts — the strongest motivated-seller signal
the listing world produces — scores **+5 instead of +15**, the same as a stale
listing that never moved its price. `days_on_market` is real: written by
`backend/scout/crmls_scraper.py:84` and created by two migrations.

**Cost to close:** a migration, a writer that diffs asking price against the
prior observation on re-ingest, and a scorer test. Not a one-line fix, because
the value is in the change tracking, not the column.

**Closed 2026-12-15.** `supabase/migrations/20261215_price_drop_count.sql` adds
the column and backfills 1 for any row already flagged `price_reduced`, so
existing history is not thrown away. The writer went into
`upsert_listing_candidate` in `backend/lib/db.py`, which was already the
read-then-update path for a re-observed parcel but selected only `id`; it now
also reads `last_list_price`, `price_drop_count` and `price_reduced`, and
increments the count when the new asking price is a real cut.

Two judgment calls worth recording. A cut must be at least
`PRICE_DROP_MIN_FRACTION` (1%) of the prior price to count, so a staging
artifact or a hundred-dollar tweak does not read as seller motivation; at 1% a
$400,000 listing needs a $4,000 cut. And `price_reduced` was being overwritten
on every re-ingest from the source's own `distress_type` label, which could
flip a true flag back to false on the next quiet observation — it is now true
if the source says so, or a drop was detected, or it was already true.

The scoring consequence is the point: a listing with long days-on-market and
two or more cuts now scores +15 from `_move_score` instead of +5.

## Finding 2 — `backend/lib/census.py` is dead code with a scoring function in it

**Source idea:** `jmvestal/dealfinder` added "bedroom-specific Census ACS data"
as a free fallback when paid rent data is unavailable. **Status: we already
wrote this and never wired it.**

The module exposes `get_census_data(lat, lng)` against the Census geocoder and
the ACS 5-year API, and `get_census_motivation_bonus(census_data) -> int`. It
has **zero importers** — the only references anywhere are
`REBUILD_MAP.md:302`, which marks it `KEEP`, and this report.

This matters more than an unused helper, because `_motivation_score` in the
scorer computes its own motivation points from hardcoded additive constants and
never consults the census bonus that was written for exactly that purpose.

Related and separate: `RENTCAST_MONTHLY_CAP` rations RentCast to at most 50
calls a month (`backend/comps/rentcast.py:9`, `HARD_CAP = 50`). The DealFinder
idea — a free public fallback once the paid cap is spent — has no implementation
here. `census.py` is not that fallback as written; it returns tract demographics,
not rent. The gap is genuine, the module does not close it.

### Resolved 2026-12-15 — not wired, and the scoring half removed

The recommendation to wire this module was wrong, and acting on it would have
been worse than leaving it dead.

`get_census_motivation_bonus` awarded +5 for a tract median household income
under $45,000, +5 for owner occupancy under 40%, and +8 for a vacancy rate over
15%. Measured by invocation: a low-income, low-ownership tract scored **18
distress points**, an affluent high-ownership tract scored **0**. Distress score
drives who gets called and prioritised, and those leads are then approached with
below-market cash offers — so the function is a ready-made instrument for
targeting by neighbourhood income and tenure, which is the reverse-redlining
pattern the Fair Housing Act reaches. This repository already runs a
`FairHousingFilter` and `is_fair_housing_violation` on the voice and text paths,
so the standard is not in doubt; the hazard was that the function sat one import
away from the scorer with a name inviting exactly that import.

It is removed. `get_census_data` is left intact and inert, because
`REBUILD_MAP.md:302` marks the module `KEEP` and a tract lookup that only
reports is not itself a problem. `tests/test_no_demographic_scoring.py` locks
the decision in: no scout module may reference census at all, and no module
outside `lib/census.py` may reference `median_household_income` or
`owner_occupancy_rate`.

**One defect left deliberately unfixed.** `get_census_data` reads
`B25002_002E` into a variable named `total_units_str` and divides vacancy by it.
On the ACS table definitions, `B25002_002E` is *Occupied* units and the total is
`B25002_001E`, which would make the computed vacancy rate vacant-over-occupied
rather than vacant-over-total, overstating it and tripping the old 15% threshold
early. This is a reading of the variable definitions, **not verified against the
live API** — `api.census.gov` is blocked by this environment's network policy.
It is recorded rather than fixed because the function now has no consumer, and
an unverified correction to an external API contract is worse than a documented
suspicion.

## Finding 3 — assessed value is scraped, stored, and never used

**Source idea:** `openarsenalspecs/AppealRight` scores an assessment against
recent comparable sales. **Status: real gap, free signal already in hand.**

`backend/scout/tax_scraper.py:88` computes `assessed_cents` from land plus
improvement value and emits it as `assessed_total_value:118`. `backend/lib/db.py`
persists it. **`backend/scout/scorer.py` never reads it** — `grep assessed`
over the scorer returns nothing.

The assessed-to-market ratio is a cheap second opinion on our own ARV: a
property whose ARV lands far from its assessment is either a comp problem or a
condition story, and both are worth knowing before a call. Proposition 13 means
a California assessment tracks purchase date rather than market value, so this
is a sanity check and a tenure proxy, **not** a valuation input. It must not be
fed into ARV.

### Correction, 2026-12-15 — this finding was wrong and no change was made

"Never read" was false, and the suggested use runs against a decision this
project already made deliberately.

`data_quality_report()` in `backend/lib/db.py:3067` selects
`assessed_total_value` and counts `assessed_based_arv`: properties whose
`estimated_arv` equals `round(assessed_total_value / 0.80)` to within a cent.
That is a detector for ARV that was derived from the assessment instead of from
comps. `supabase/migrations/20261031_arv_truth.sql` nulled `estimated_arv` and
`mao` for every row matching that signature and reset `arv_confidence` to
`needs_comps`, then added floor constraints requiring any non-zero ARV and MAO
to be at least 1,000,000 cents.

So the field is read, deliberately, and the established position is that
assessment must not influence ARV — it is tracked precisely to catch
contamination reappearing. Adding an assessment-versus-ARV check into the
pricing path, as this finding proposed, would reintroduce the coupling that
migration was written to eliminate. No code was added. The honest finding is
that there was no gap here.

## Finding 4 — no retry and no minimum-comp guard in the comps path

**Source idea:** the zillapi deal-finder retries every API call three times, and
falls back to nearby sold homes when an area has too few sales. **Status: real
gap on both halves.**

`grep -rn "retry|attempt|backoff|tenacity" backend/comps/` returns **nothing**.
A single transient failure at Redfin or HomeHarvest yields no comps for that
address, with no second attempt.

There is also no minimum-count guard. `backend/comps/redfin.py:67` logs how many
comps it found and passes them on; `backend/comps/calculator.py` computes
`weighted_ppsf` and a `confidence` from whatever arrives. A two-comp ARV and a
twelve-comp ARV both become an integer MAO that the rest of the system treats
identically. The calculator does emit `confidence` and `comp_strength` — the gap
is that nothing refuses to price on thin evidence.

This is the finding with the most money attached, because ARV feeds
`MAO = ARV * 0.70 - 25000` directly.

### Correction, 2026-12-15 — the paragraph above was wrong

Reading the comps path properly before building against this finding showed the
claim that "nothing refuses to price on thin evidence" is false, and the retry
half was pinned on the wrong module.

**The floor already existed, in both paths.** `_confidence()` in the calculator
opens with `if comp_count < 3: return "low"`, so a one-comp or two-comp set can
never report better than low, `comp_strength` reads `weak`, and every
`calculate_arv` result carries `method: "unreviewed_ppsf_diagnostic"` with
`quote_authorized`, `offer_authorized` and `production_ready` all false. On the
other path, `trigger_arv_computation` in `homeharvest.py` returns without
writing unless confidence is medium or high. Verified by invocation: one comp
yields `confidence='low'`, `comp_strength='weak'`; five yield `'high'` and
`'strong'`, and neither is quote-authorized.

**The retry gap was misattributed.** `redfin._get_comps_from_region` is a stub
that logs `legacy_redfin_comps_disabled_missing_verified_region_contract` and
returns `[]` unconditionally, so `redfin.get_comps` can only ever return empty
and there is nothing there to retry. The only live comp fetch is
`scrape_property` inside `homeharvest.get_comps`, where a single transient
failure fell straight through to `_fallback` with confidence `NONE` and no
second attempt. That gap was real and is what got fixed.

**The sweep missed the guard that actually was absent.**
`backend/api/routes/properties.py` wrote ARV on `if result["arv"]:` — any
truthy value, with no confidence or comp-count check. It is unreachable today
only because its comps come from the disabled Redfin stub, so `calculate_arv`
always receives an empty list and returns `arv: None`. Restoring Redfin would
have armed it: a one-comp, low-confidence ARV would have been written and fed
to `MAO = ARV * 0.70 - 25000`.

**Closed 2026-12-15.** `_scrape_with_retry` in `homeharvest.py` makes
`SCRAPE_ATTEMPTS` (3) attempts with lengthening backoff and returns a distinct
failure sentinel, so an exhausted retry is no longer indistinguishable from a
genuine no-results answer. `arv_is_publishable` in `calculator.py` requires a
positive integer ARV, medium-or-high confidence, and at least
`MIN_COMPS_TO_PUBLISH` (3) comps; the route now calls it instead of testing
truthiness. The predicate lives in the comps layer rather than the route,
because AGENTS.md forbids business logic in API routes.

---

## Already covered — three ideas that need no work

**Per-item error isolation in the cron.** The zillapi workflow isolates a failed
area so the run carries on. `backend/scout/cron.py` already does this: six
`try/except ... continue` blocks across the per-property loop (lines 60-142).

**A second comp source.** Already two: `homeharvest.py` and `redfin.py`.

**Budget exhaustion handling.** `BudgetExhausted` is raised at
`rentcast.py:73` and caught at `:102`. The only caller of `value_estimate` is
inside the same module, so nothing can currently see it uncaught. Latent, not
live — worth a note if `value_estimate` ever gains an external caller.

---

## What this sweep did not find

No repository in the 113 addressed the three problems that actually gate this
system: AI-voice disclosure under CA SB 1001 and the 2024 FCC ruling, the
§64.1200(b)(2) callback-number requirement, or MetroList data licensing for San
Joaquin County. The listing-site and staging projects do not place outbound
calls, and the agent frameworks are advisory rather than conversational. Those
remain owner decisions, not engineering ones.

## Standing contradiction this sweep resurfaced

`_motivation_score` is purely additive — every branch is `score += n`. Our own
prior research (`reports/Real estate system problem solutions.md`) found that
the Cleveland Fed treats vacancy, tax delinquency **and their coincidence** as
the distress measure, which argues for a multiplicative interaction between
those two flags rather than additive points for each. The scorer has not been
restructured to match. Noting it here because Finding 1 touches the same
function and a fix should not entrench the additive shape.
