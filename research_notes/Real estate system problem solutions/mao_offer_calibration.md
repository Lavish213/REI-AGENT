# MAO Offer Calibration: Does the Flat 70%-of-ARV Rule Survive Scrutiny?

Research date: 2026-12-01. Geography emphasis: California Central Valley / San Joaquin County.

**Context for the report writer:** the REI-AGENT codebase currently hardcodes `MAO = (ARV * 0.70) - 2500000` cents, i.e. 70% of ARV minus a flat $25,000 repair allowance, with no price-tier adjustment, no repair estimate, and no cost itemization. Findings below bear directly on whether that constant is defensible.

**Research constraint encountered:** WebFetch was DNS-blocked for every host attempted in this session (`www.attomdata.com`, `leginfo.legislature.ca.gov`, `www.realestateskills.com`, `goliathdata.com` all failed with `getaddrinfo ENOTFOUND`). All findings below therefore come from WebSearch's synthesized result summaries rather than primary-page reads. **Primary sources — ATTOM's own press releases and the official California legislative site — could not be read directly and should be verified before publication.** Those hosts need to be allowed in the session's network settings.

## What is the actual standard formula set, and which do experienced operators use?

### Takeaway
There are three distinct formulations in circulation: the 70% rule (a one-line screen), the 70–75% band (a price-tier and market adjustment to the same screen), and an itemized target-profit model that subtracts every cost line and the required profit from ARV. Practitioner and lender sources converge on the view that the percentage rules are triage screens and the itemized model is the only defensible basis for a real offer.

### Cited Findings
- The canonical 70% rule is `MAO = (ARV x 0.70) - repair costs`; the retained 30% is explicitly intended to cover purchase and sale closing costs, holding costs, agent commissions, and profit as a single undifferentiated block — [realestateskills.com, 70% rule guide](https://www.realestateskills.com/blog/what-is-70-rule-in-house-flipping); [usfinancecalculators.com BRRRR calculator](https://usfinancecalculators.com/mortgages/brrrr-method-calculator/)
- The itemized form is given as `MAO = ARV - Repairs - Fixed Costs - Desired Profit` — [realestateskills.com MAO formula](https://www.realestateskills.com/blog/mao-formula)
- A wholesaler-specific decomposition inserts the assignment fee explicitly: `MAO = ARV - Buyer's profit - Holding costs - Closing costs - Repairs - Your fee`, where "closing costs" covers both the purchase-side and resale-side closings — [dealrun.ai](https://dealrun.ai/blog/maximum-allowable-offer)
- Selling costs (agent commissions plus resale closing) are commonly budgeted at 6–8% of ARV as a distinct line item — [simpledeals.io](https://www.simpledeals.io/blogs/how-to-calculate-your-maximum-allowable-offer-mao-on-a-fix-and-flip-property)
- Critics of the shortcut argue that a calculator subtracting repairs alone "can make an offer look safe while hiding a weak net return" — [selltohomepros.com MAO formula 2026](https://www.selltohomepros.com/blog/maximum-allowable-offer-mao-formula-real-estate-2026)
- Lender and practitioner sources state the rule was designed for cash buyers and omits hard-money interest and carrying costs entirely; one puts non-rehab costs at 15–18% of ARV — [limaone.com](https://www.limaone.com/70-rule-real-estate/)
- Experienced-operator adaptations reported: market-specific profit targets, cash-on-cash thresholds, or an absolute dollar profit floor instead of a fixed percentage; dropping the effective ratio to 65% or 60% when rates are high; working at 72–75% only when carrying costs are low (all cash) or the dollar cushion is large (higher-value homes) — [goliathdata.com](https://goliathdata.com/the-70-rule-is-broken-here-s-what-flippers-should-use-instead); [bondstreetloans.com](https://www.bondstreetloans.com/blog/investor-loans/how-the-70-percent-rule-applies-when-using-fix-and-flip-financing-a-guide-for-investors/)
- One source is explicit that the multiplier "was calibrated for mid-priced flips" and should be treated as a starting point, not a fixed law — [privatemoni.com](https://www.privatemoni.com/learning-center/seventy-percent-rule)

### Screening threshold vs final underwriting number
- Sources agree the 70% rule "is a screening starting point rather than a final decision tool" and recommend a full deal analysis after a lead passes it — [reikit.com](https://www.reikit.com/house-flipping-guide/70-percent-rule-when-flipping-houses); [limaone.com](https://www.limaone.com/70-rule-real-estate/)
- On rental-exit screens, the 1% rule is described in the same terms: "a screening shortcut, not a qualification test" — [dscrauthority.com](https://dscrauthority.com/tools/brrrr-modeler/)

### Inferences
- The three formulations are not competing theories; the percentage rule is the itemized model with every cost line collapsed into one constant. The percentage is only correct where the collapsed costs happen to equal 30% of ARV — which is an empirical question about price tier, financing, hold time, and market, not a universal truth.
- A system that triages hundreds of CSV rows needs the percentage screen (it requires only ARV and a repair proxy). A system that produces a number a seller is told over the phone needs the itemized model. These should be two separate code paths with two separate names, not one constant.
- Because the retained 30% block bundles profit with costs, a flat-percentage MAO cannot report *how much* of the margin is profit — which means it cannot be audited, stress-tested, or tuned against realized outcomes.

### Gaps
- No survey data on what percentage of active operators actually use which formula. All "experienced operators say" claims trace to forum posts, lender marketing, and investor blogs, not to any sampled population.
- Could not read BiggerPockets' own published calculator methodology or its official 70%-rule guidance page directly (WebFetch blocked).

## Where does a flat percentage demonstrably break — the low end and the high end?

### Takeaway
Multiple independent sources identify the same structural failure: fixed dollar costs do not scale with ARV, so a single percentage is simultaneously too aggressive at low ARVs and too conservative at high ARVs. Note this contradicts the premise in the assignment — at the low end the flat-percentage-plus-fixed-buffer problem is reported as *under*-reserving on a percentage basis, not over-reserving, because the fixed costs consume a larger fraction of a small deal.

### Cited Findings
- The mechanism, stated by a lender on BiggerPockets: "some expenses only go up a small amount as ARV increases, [so] they take a bigger bite out of lower dollar homes" — [BiggerPockets, "Is the 70% Rule Too Aggressive in High-ARV Markets?"](https://www.biggerpockets.com/forums/67/topics/297181-is-the-70-rule-too-aggressive-in-high-arv-markets)
- Low end: "fixed costs eat a far bigger share of a small deal, so 70% is routinely too aggressive at the low end"; high end: "70% is often too conservative" — [maonow.com](https://www.maonow.com/blog/70-percent-rule-when-it-breaks/)
- Worked low-ARV example: ARV $90,000 with $20,000 repairs caps the offer at $43,000 under the standard formula; sources argue "cheap houses may need 65% or lower (a $10,000 surprise is devastating on a $90,000 ARV)" — [privatemoni.com](https://www.privatemoni.com/learning-center/seventy-percent-rule)
- Explicit tier breakpoint: "investors commonly tighten to 60 to 65 percent below roughly $150,000 of ARV, where fixed costs eat a larger share" — [privatemoni.com](https://www.privatemoni.com/learning-center/seventy-percent-rule); a second source recommends "lower-priced, slower areas start at 60–65% of ARV, but only after itemizing every cost" — [realestateskills.com fix-and-flip formula](https://www.realestateskills.com/blog/fix-and-flip-formula)
- High end: a Los Angeles lender reportedly applies 75% above roughly $250k ARV — [BiggerPockets](https://www.biggerpockets.com/forums/67/topics/297181-is-the-70-rule-too-aggressive-in-high-arv-markets)
- Practitioner tiering reported verbatim: "If it's a low end house (below 120k ARV) to stay safe we stick to it. If it's higher end, say $180k+ then we may operate on the 75-80% rule" — [BiggerPockets](https://www.biggerpockets.com/forums/67/topics/297181-is-the-70-rule-too-aggressive-in-high-arv-markets)
- Market-direction effect, independent of price tier: "in hot markets right now, 70% is too aggressive. In cold markets, it might be too conservative" — [BiggerPockets](https://www.biggerpockets.com/forums/67/topics/297181-is-the-70-rule-too-aggressive-in-high-arv-markets); another source says 80–85% MAOs can still produce healthy profits in competitive markets — [goliathdata.com](https://www.goliathdata.com/how-to-replace-the-70-rule-with-smarter-analysis)
- Also noted at the low end: rehab surprises are more frequent and resale is slower, compounding both the repair and holding-cost exposure on the same deal — [privatemoni.com](https://www.privatemoni.com/learning-center/seventy-percent-rule)

### Inferences
- The assignment's framing of the low-end failure needs correcting for the report: the finding in the literature is that a flat 70% *plus a flat dollar repair buffer* is doubly wrong at the low end, but in opposite directions — the 70% is too loose relative to the fixed costs the 30% has to absorb, while a flat dollar buffer like $25,000 can simultaneously swamp a cheap property's actual repair need. On a $150,000 ARV, `0.70 x 150,000 - 25,000 = $80,000`, i.e. 53% of ARV; on a $450,000 ARV the same arithmetic gives $290,000, i.e. 64% of ARV. The *effective* discount of a flat-dollar-buffer formula is strongly regressive in ARV, which is the exact opposite of the tiering practitioners describe (tighter percentages at the low end, looser at the high end). This is the most concrete criticism available of the formula as currently implemented in this codebase.
- Stockton's median list price of $459,000 ([Casa Robles Realty, Nov 2026](https://www.casaroblesrealty.com/stockton/)) sits far above the ~$150k breakpoint where practitioners tighten, so for most San Joaquin County inventory the relevant adjustment direction is *upward* from 70%, not downward — but the fixed $25k buffer is already doing a large downward adjustment at that price point.
- Because the literature's breakpoints ($120k, $150k, $180k, $250k) were quoted across different years and markets, they should be read as evidence that a breakpoint exists, not as a calibration to adopt. The defensible construction is to compute the fixed-cost block in dollars and let the implied percentage fall out, rather than to pick a percentage per tier.

### Gaps
- No source provides a side-by-side worked comparison of the same deal at low and high ARV with full cost itemization. The $90,000/$20,000 example is the only arithmetic found, and it is unsourced beyond the blog publishing it.
- No data on realized loss rates by ARV tier, which is what would actually prove the tiering claim.

## Realistic cost components for California's Central Valley / San Joaquin County in 2026

### Takeaway
2026 conditions are materially worse than the environment the 70% rule was calibrated in: hard money at roughly 9–12.5% plus 1.5–3 points, Stockton median days on market at ~72 and rising year over year, and California seller costs of 6–10% of sale price. A realistic San Joaquin hold is long enough that financing and holding costs alone consume a substantial share of the 30% block.

### Cited Findings
**Hard money (California, 2026)** — all figures are from lender/broker marketing pages, which advertise their best tiers:
- Roughly 9.5–12.5% with 1.5–3 points — [iloanca.com, hard money rates CA 2026](https://www.iloanca.com/insights/hard-money-loan-rates-california-2026/)
- A wider quote: 10–15% in 2026 plus 2–5 origination points — [loangoatinc.com](https://www.loangoatinc.com/blog/hard-money-loan-rates-california/)
- A lower quote: ~8–12% with 1–3 points — [mycahomeloan.com](https://mycahomeloan.com/hard-money-loans-california/)
- Lender-published examples: fix-and-flip 9.99–12.00%; another "starting at 9.25% in California with 1.5 points" — [hardmoneyscout.com rates](https://www.hardmoneyscout.com/rates); [fidelityfundingcorp.com](https://fidelityfundingcorp.com/california-hard-money-rates/)
- Leverage: commonly up to 85% of purchase, 100% of rehab, capped at 75% of ARV; terms 6–18 months with 12 months most common — [clearhouselending.com](https://www.clearhouselending.com/commercial-loans/california/hard-money-loans)
- DSCR/rental refinance rates cited around 6.5–8.5% with 3–6 month seasoning, varying by lender — [jakenfinancegroup.com](https://jakenfinancegroup.com/blog/dscr-vs-conventional-loan-for-brrrr/)

**Days on market (Stockton, local, not national)**
- Median 72 days on market in Stockton in November 2026 — [Movoto Stockton](https://www.movoto.com/stockton-ca/)
- Movoto's market-trends page reports 72 days average "compared to 51 days last year", a +21 day year-over-year change, with 920 active listings as of 2026-11-25 — [Movoto market trends](https://www.movoto.com/stockton-ca/market-trends/)
- Casa Robles Realty snapshot dated 2026-11-10: average DOM 64 across 437 listings, median list price $459,000 — [casaroblesrealty.com](https://www.casaroblesrealty.com/stockton/)
- **Conflict flagged:** the two Movoto pages are internally inconsistent on the year-over-year comparison (one implies flat versus Nov 2025, the other a +21 day increase). Neither is an MLS report. Treat ~65–75 days as the defensible range and the YoY direction as "lengthening but unquantified."

**Selling and closing costs (California, 2026)**
- Total seller costs including commission estimated at 6–10% of sale price — [realestatewitch.com CA seller closing costs](https://www.realestatewitch.com/seller-closing-costs-calculator/california/); a second source gives 6–9% — [listwithclever.com](https://listwithclever.com/real-estate-blog/seller-closing-costs-in-california/)
- Total commission estimates cluster near 5%: one reports 5.47% average, another 5.03% for 2026, a third says most California sellers budget 4–6% — [realestatewitch.com](https://www.realestatewitch.com/seller-closing-costs-calculator/california/); [listwithclever.com](https://listwithclever.com/real-estate-blog/seller-closing-costs-in-california/); [ibuyer.com CA seller closing costs](https://ibuyer.com/blog/california-seller-closing-costs/)
- County documentary transfer tax is $1.10 per $1,000 (0.11%); cities can add more, with one source listing a 0.50% city rate for sale prices $250,000–$999,999 in some jurisdictions — [calclogix.com](https://calclogix.com/library/california-closing-costs-guide)
- Seller concessions are negotiated, not fixed; FHA concession cap cited at up to 6% — [maplehomebuyers.com](https://www.maplehomebuyers.com/blog/closing-costs-in-california-2026/)

**Rehab cost (weakest evidence in this section)**
- National flip benchmarks: $20–$45/sq ft cosmetic, $45–$90/sq ft moderate, $90–$150+/sq ft full gut; California labor "typically higher by 20–40%" — [arvcalc.com](https://arvcalc.com/blog/cost-to-rehab-a-house/)
- Stockton-area construction quotes found are for additions/ADUs/custom builds, not flip rehabs: $240–$420/sq ft renovation ([buildwithaplan.com](https://www.buildwithaplan.com/floor-plans/california/stockton)), $225–$315/sq ft additions, $135–$360/sq ft detached ADU ([backyardadu.net Stockton](https://backyardadu.net/california/stockton/)), $200–$350/sq ft custom build versus $450–$750 in the Bay Area ([blockrenovation.com Stockton](https://www.blockrenovation.com/guides/custom-home-building-stockton-ca-local))
- One of those vendor pages carries a contractor's own caveat that the ~$300/sq ft figure is a state-level estimate rather than a locally verified number — [buildwithaplan.com](https://www.buildwithaplan.com/floor-plans/california/stockton)

### Inferences
- Order-of-magnitude holding-cost arithmetic for a representative Stockton deal, derived from the cited figures (this arithmetic is mine, not sourced): on a $300,000 purchase at 80% LTC with hard money at 11% interest-only, interest is roughly $2,200/month; add property tax (California ~1.1–1.25% of value annually, ~$300/month), vacant-property insurance, and utilities, and all-in carry lands near $2,800–$3,200/month. At a 72-day DOM plus a 60–90 day rehab plus ~30 days to close escrow, a realistic hold is 5–7 months, i.e. roughly $14,000–$22,000 of holding cost, before any points.
- Adding 2 points on that loan (~$4,800) plus purchase-side closing (~1–1.5% of purchase) plus 7–8% of ARV in selling costs produces a non-rehab cost block in the ballpark of 13–17% of ARV — consistent with the 15–18% claim from [limaone.com](https://www.limaone.com/70-rule-real-estate/). That leaves only ~12–17 points of the 30% block for actual profit, and that is before any repair overrun.
- **Rate-environment flag for the report:** the 70% rule circulated widely in the 2012–2021 period when hard money ran closer to 7–9% with shorter DOM. At 9–12.5% plus points and a 72-day Stockton DOM that is lengthening, the same 30% block buys materially less profit. Practitioner advice to drop to 60–65% "when interest rates are high" ([goliathdata.com](https://goliathdata.com/the-70-rule-is-broken-here-s-what-flippers-should-use-instead)) is the direct expression of this.
- Post-NAR-settlement commission structure means the listing-side commission is more negotiable than the 5–6% historical convention, but the Central Valley averages cited above (5.03–5.47%) suggest very little actual compression had shown up by 2026. Underwriting at 5% plus 1–1.5% resale closing (so 6–6.5%, toward the low end of the 6–8% convention) is defensible; underwriting at 0% because "we'll sell it ourselves" is not supported by any source found.

### Gaps
- **No San Joaquin County MLS data obtained.** All DOM figures are listing-aggregator estimates. The county MLS or a local brokerage monthly report is the figure that should actually drive a holding-cost model.
- **No Central Valley flip rehab cost per square foot found from any source.** This is the single biggest data gap. The Stockton $/sq ft numbers located are for new construction, additions, and ADUs — categorically different work from a cosmetic-to-moderate flip rehab, and roughly 3–5x higher than national flip benchmarks. Do not use them as rehab inputs. Local contractor bids are the only reliable route.
- No San Joaquin County or Stockton city-specific documentary transfer tax rate confirmed; only the statewide county base of $1.10/$1,000 and a generic city-tier example.
- No vacant-property insurance or utility carry figures specific to the Central Valley.
- No 2026 hard money rate sheet from a non-marketing source (no lender rate survey or trade association data found).

## Academic and industry-quantitative work on flip profitability and offer calibration

### Takeaway
ATTOM provides the best industry time series but reports *gross* margin (resale minus purchase, before rehab and holding), and its 2026 figures show margins compressing hard — 21.5% gross nationally in Q2 2026, and only ~10.5% ROI statewide in California. The academic literature is genuinely informative on one point directly relevant to offer calibration: flip returns come predominantly from buying at a discount, not from renovation value-add.

### Cited Findings
**ATTOM industry data (national unless noted)**
- Q2 2026 (released 2026-10-01): typical gross margin 21.5%, down from 25.7% in Q1 2026 and 27.6% a year earlier; typical gross profit $60,526, versus $66,932 prior quarter and ~$71,000 a year earlier — [ATTOM via wrenews.com](https://wrenews.com/home-flipping-returns-q2-2026-attom-profit-margin/); [ATTOM press release (could not fetch directly)](https://www.attomdata.com/news/market-trends/flipping/home-flipping-profits-continue-gradual-two-year-decline/)
- Q2 2026 volume: 77,991 single-family homes and condos flipped, 6.2% of all home sales, down from 8% in Q1 2026 and 7.3% a year earlier — [wrenews.com](https://wrenews.com/home-flipping-returns-q2-2026-attom-profit-margin/)
- Margins declined quarter over quarter in 126 of 186 metros (67.7%); among metros over 1M population, margins ranged from 81.5% (Pittsburgh) to a 0.3% *loss* (San Antonio) — [wrenews.com](https://wrenews.com/home-flipping-returns-q2-2026-attom-profit-margin/)
- **ATTOM's own caveat:** gross profit is purchase-to-resale price only, before rehab and holding costs — so 21.5% gross is not 21.5% net — [wrenews.com](https://wrenews.com/home-flipping-returns-q2-2026-attom-profit-margin/)
- **Data conflict flagged:** HousingWire's coverage of the Q1 2026 report gives a Q1 gross return of 25.4% (up from 24.7% in Q4 2025), while later ATTOM-sourced coverage cites 25.7% for Q1. The Q1 figure appears revised or variously reported — [housingwire.com Q1 2026](https://www.housingwire.com/articles/attom-q1-2026-home-flipping/) vs [wrenews.com](https://wrenews.com/home-flipping-returns-q2-2026-attom-profit-margin/)
- No Q3 2026 or full-year 2026 ATTOM figure was found.

**California and Central Valley specifics**
- California statewide Q2 2026: flippers "made a modest $75,000 profit... or a return on investment of a rather small 10.5%" — [calhomenews.com, 2026-10-10](https://www.calhomenews.com/2026/10/10/sellers-bend-flippers-fold-californias-housing-market-tilts-toward-buyers/)
- Bakersfield (~34%) and Fresno (~23%) were reportedly the only California metros beating the national average in Q2 2026; "only two midsize metros – Bakersfield and Fresno – enjoyed profit margins of more than 20%" — [calhomenews.com](https://www.calhomenews.com/2026/10/10/sellers-bend-flippers-fold-californias-housing-market-tilts-toward-buyers/)
- Bakersfield Q1 2026 reported near 40% (194 flips, $95,000 gross profit) — [calhomenews.com, 2026-07-02](https://www.calhomenews.com/2026/07/02/1-million-starter-homes-a-flipping-rebound-and-californias-quiet-boomtowns/)
- **Stockton full-year 2025: 464 flips, $108,000 typical gross profit, 32.5% ROI**, just above the national average that year — [calhomenews.com](https://www.calhomenews.com/2026/07/02/1-million-starter-homes-a-flipping-rebound-and-californias-quiet-boomtowns/)
- A lender notes ATTOM does not publish a Stockton-specific flip margin in its quarterly metro tables, so Stockton rankings rest on sales momentum and entry price instead — [lantzmanlending.com](https://www.lantzmanlending.com/california-flip-markets-2026/)
- Gross-to-net haircut, quantified by the same outlet: rehab and holding costs often take "as much as 50% to 65% of the money" — [calhomenews.com](https://www.calhomenews.com/2026/10/10/sellers-bend-flippers-fold-californias-housing-market-tilts-toward-buyers/)
- Modesto: no flip data found in any source.

**Peer-reviewed literature**
- Depken, Hollans & Swidler (Las Vegas; *Journal of Real Estate Finance and Economics*, 2009): economic profits from flipping peaked near $26,000 around 2004 and dropped sharply by 2005 — [Chicago Fed hosted PDF](https://www.chicagofed.org/-/media/others/research/research-calendar-attachments/seminars-2009/sem-swidler070709-pdf.pdf)
- McLaughlin, "A Wild Flipping Ride: Economic Returns to U.S. House Flipping, 2002–2018": annualized economic profits ranged from 4.3% at the start of the period to 91.2% in 2011Q4; house price increases and flipping activity Granger-cause each other — [Semantic Scholar](https://www.semanticscholar.org/paper/A-Wild-Flipping-Ride-:-Economic-Returns-to-U-.-S-.-McLaughlin/dfdeb8399e993d8af1195e995e081852eecaf230)
- Guntermann & Horenstein (2011): flippers earn above-market returns "by purchasing properties at a discount from distressed sellers"; realized excess appreciation is *inversely* related to the investor's time horizon; flippers earn positive excess returns in both hot and cold markets — [Cornell eCommons](https://ecommons.cornell.edu/entities/publication/7fd27f8e-11f1-4caf-a676-c2dd2b77aeca)
- Chicago metro study: flippers realized higher returns than long-term holders, especially 2000–2006, but at higher risk — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S1703494915302231)
- Chamier Cieminski, *Real Estate Management and Valuation*, 2026 (Poland): flipper profits "stem primarily from arbitrage rather than from real investments in improvements," with up to 50% of flips conducted without substantial improvements — [REMAV](https://reference-global.com/article/10.2478/remav-2026-0033)

### Inferences
- Two independent academic findings — Guntermann & Horenstein's discount-from-distressed-sellers result and Chamier Cieminski's arbitrage result — both say the profit is made at acquisition. This is the strongest available theoretical justification for enforcing a hard MAO discipline at all: the offer *is* the deal.
- Guntermann & Horenstein's inverse relationship between excess return and time horizon independently corroborates that holding cost and time risk should be first-class terms in the offer, not buried inside a flat percentage.
- The ATTOM national gross margin at 21.5% is **below** the 30% block the 70% rule retains. Since ATTOM's gross margin measures exactly the same quantity the 70% rule's 30% block is supposed to create (resale price minus purchase price, as a fraction), a median 2026 flip is currently transacting at roughly 78–79% of resale price, not 70%. Combined with CalHomeNews' claim that rehab and holding take 50–65% of that gross, the median flip's net margin in 2026 is roughly 7–11% of resale — thin enough that a flat screening percentage with no cost itemization is an unacceptable basis for a real offer.
- California's statewide 10.5% Q2 2026 ROI sits far below the national 21.5% gross margin, and Bakersfield/Fresno being the only California metros above 20% suggests the Central Valley's low-price-point metros currently outperform coastal California on flip margin — relevant tailwind for a San Joaquin operator, but Stockton's own 2025 32.5% figure is a year stale.
- Stockton's 2025 gross profit of $108,000 against a current median list price near $459,000 implies a historical gross margin in the ~30%+ range locally. If 2026 compression in Stockton tracked the national pattern (21.5/27.6, a ~22% relative decline), a current Stockton gross margin near 25% would be the reasonable working estimate. **This is an extrapolation, not a sourced figure.**

### Gaps
- Could not read any ATTOM press release or data table directly (host DNS-blocked). All ATTOM figures are second-hand through trade and local press. **Verify before publication.**
- No ATTOM Q3 2026 report and no full-year 2026 figure exists yet.
- No Stockton or Modesto metro-level 2026 flip margin. The most recent Stockton figure is full-year 2025.
- Only abstracts/summaries of the academic papers were obtainable; methodologies, sample sizes, and definitions of "economic profit" were not verified. The Poland study's applicability to California is unestablished.
- **Found no academic or quantitative work on offer calibration itself** — i.e. nothing that derives or validates an optimal acquisition discount. The literature measures realized returns; it does not prescribe offer formulas. This is a genuine void, not a search failure.

## How should repair uncertainty be handled in an offer?

### Takeaway
Practitioner consensus is a percentage contingency inside the rehab line — 10–15% baseline, rising to 20% for unseen interiors, pre-1970 stock, or gut jobs. No source found uses a distributional or probabilistic approach, and no source supports a flat dollar buffer.

### Cited Findings
- Baseline contingency of 10–15% of total hard costs is the common recommendation; some sources widen the range to 10–20% — [pimlicogroup.com](https://pimlicogroup.com/blog/fix-and-flip-rehab-budget)
- 20% is recommended specifically for "older properties, gut renovations, and any project where you haven't seen inside the walls" — [reiprime.com rehab budget template](https://reiprime.com/glossary/rehab-budget-template)
- 20% also recommended for pre-1970 homes or full gut renovations — [calcbee.com rehab cost estimator](https://calcbee.com/calculators/real-estate/flipping/rehab-cost-estimator/)
- Placement matters: the contingency belongs *inside* the rehab number fed into the 70% rule, not added on top of it — [pathwaize.com](https://pathwaize.com/resources/calculators/rehab-cost-estimator/)
- Overrun risk is price-tier dependent: at low ARV "surprises during the rehab are more common, and a slower sale means more months of holding costs" — [privatemoni.com](https://www.privatemoni.com/learning-center/seventy-percent-rule)
- Beginners' misjudgment of rehab costs is cited as the leading cause of the 70% rule producing "wildly inaccurate" margins — [limaone.com](https://www.limaone.com/70-rule-real-estate/)

### Inferences
- A flat dollar buffer (the $25,000 constant currently in this codebase) is the one approach *no* source endorses, and it is structurally indefensible for the reason given in Q2: it makes the effective ARV discount regressive in price. A percentage contingency on a per-square-foot or per-scope repair estimate is the minimum defensible construction.
- The sources' 10–15% vs 20% split maps cleanly onto an information-state model: 20% when the interior is unseen (which is every Propwire-sourced lead before a walkthrough), 10–15% once a property has been walked. That is an implementable two-state rule and is the closest thing in the literature to a probabilistic treatment.
- A genuinely distributional approach (estimating a repair *distribution* and offering at a chosen percentile, e.g. P75 of repair cost rather than a point estimate plus a buffer) is mathematically equivalent to a percentage contingency only if repair overruns are symmetric. They are not — overruns are one-sided and fat-tailed (opened walls reveal problems; they do not reveal savings). This argues for a contingency that is asymmetric by design, which is what the 20%-on-unseen rule approximates. **This reasoning is mine; no source makes it.**
- For an automated screening pipeline where no interior has been seen, the honest output is a *range* with an explicit confidence state, not a single MAO — the offer should widen as information narrows.

### Gaps
- **No source found using a probabilistic, Monte Carlo, or distributional repair model.** This appears to be absent from practitioner literature entirely, not merely missed by these searches.
- No data on realized repair-overrun distributions (mean overrun, variance, tail behavior) from any source — which is exactly what would be needed to calibrate a contingency empirically rather than by convention.
- All contingency percentages come from investor blogs and calculator vendors, not from standards bodies or construction-industry cost data (e.g. no RSMeans or AIA contingency guidance found).

## How does MAO differ by exit strategy — wholesale, flip, rental?

### Takeaway
Wholesale MAO is the flip MAO minus the assignment fee (the wholesaler must leave the end buyer's full margin intact). Rental-exit MAO is set by whichever is lower of a value test (refinance LTV against ARV) and a rent test (DSCR), and the binding constraint in 2026 is usually DSCR, not value.

### Cited Findings
- Wholesale MAO explicitly nets out the assignment fee and the end buyer's profit: `MAO = ARV - Buyer's profit - Holding costs - Closing costs - Repairs - Your fee` — [dealrun.ai](https://dealrun.ai/blog/maximum-allowable-offer)
- For BRRRR, the same 70%-of-ARV-minus-rehab formula is used, but the 30% is described as covering "the lender's LTV cap, profit, closing costs, and holding costs" — i.e. the retained block serves a different function (refinance headroom) than in a flip (resale profit) — [usfinancecalculators.com](https://usfinancecalculators.com/mortgages/brrrr-method-calculator/); [realcostiq.com](https://realcostiq.com/brrrr-calculator/)
- Two tests apply jointly on a BRRRR refinance and "the smaller result caps the cash-out" — [lendmire.com](https://www.lendmire.com/brrrr-exit-dscr-refinance-actually-releases/)
- DSCR can bind even when value does not: "a fully leveraged refinance can fail the DSCR test even when the ARV supports the loan amount" — [realcostiq.com](https://realcostiq.com/brrrr-calculator/)
- DSCR minimums vary by source: ~1.0–1.25, with 1.25 cited for best pricing — [jakenfinancegroup.com](https://jakenfinancegroup.com/blog/dscr-vs-conventional-loan-for-brrrr/); [ultimatefinancecalculator.com](https://www.ultimatefinancecalculator.com/calculators/brrrr-strategy-calculator/)
- 1% rule mapped onto DSCR: properties near 1% rent-to-value "often reach a DSCR of about 1.10–1.30, while those at 0.7–0.9% often fail"; sub-1% coastal markets "can work if appreciation is strong, though they tend to produce negative cash flow" — [dscrauthority.com](https://dscrauthority.com/tools/brrrr-modeler/)
- The 1% rule is characterized as "a screening shortcut, not a qualification test" — [dscrauthority.com](https://dscrauthority.com/tools/brrrr-modeler/)
- Cap rate functions as a quality check on the stabilized asset rather than an offer formula: "if the stabilized property is a weak rental, recovering your capital just leaves you with a weak rental"; 2026 benchmarks cited at 6–8% paired with a 1.25 DSCR threshold — [realcostiq.com](https://realcostiq.com/brrrr-calculator/); [ultimatefinancecalculator.com](https://www.ultimatefinancecalculator.com/calculators/brrrr-strategy-calculator/)

### Inferences
- The three exits produce a strict ordering of MAO on the same property, highest to lowest: flip (keeps all margin), rental/BRRRR (margin constrained by refinance proceeds and debt service, but no resale selling costs), wholesale (flip MAO minus the assignment fee). A wholesaler's MAO is therefore the most conservative number of the three and is the right default for a lead-generation system that may assign rather than close.
- Because DSCR is the binding constraint and DSCR depends on the *refinance rate* (cited 6.5–8.5% in 2026, versus ~4–5% in 2020–2021), the rental-exit MAO has compressed far more than the flip MAO since the rules of thumb were written. The 1% rule in particular was calibrated when 1% rent-to-value comfortably cleared DSCR; the cited 1.10–1.30 DSCR at 1% RTV shows the margin is now thin, and 0.7–0.9% fails outright.
- Stockton at a ~$459,000 median list price would need ~$4,590/month rent to clear the 1% rule — implausible for median single-family stock. The rental exit is therefore likely non-binding at Stockton's median price point and only relevant at the low end of local inventory. **This is my inference from the cited median price; no source computes Stockton rent-to-value.**
- A rental-exit limit expressed as a *maximum* is best written as: `MAO_rental = min(ARV x refi_LTV, NOI / (DSCR_min x annual_debt_constant)) - rehab - closing`, taking the lower of the value and rent tests. No source states this as a single formula; it is assembled from the two-test description.

### Gaps
- No San Joaquin County rent data or rent-to-value ratios obtained, so no local rental-exit calibration is possible.
- "Found no clear critical literature on the 1% rule or on cap-rate use in BRRRR" — the search explicitly turned up none, so the 1%-rule criticism in the report will rest on the DSCR-mapping argument rather than on published critique.
- No San Joaquin County cap rate data found.

## Offer acceptance rate versus discount — is there any data?

### Takeaway
There is one reasonably credible data point on the size of the cash discount (Cotality: 9% average in 2025, up from 4% in 2021) but **no data at all on the acceptance-rate-versus-discount curve.** The relationship practitioners assume — that acceptance collapses past some discount — is undocumented in anything found here.

### Cited Findings
- Cotality (February 2026 analysis, as reported second-hand): average cash discount versus financed sales was 9% in 2025, up from 4% in 2021, with 6.2% (2022), 6.8% (2023), 7% (2024) in between — [stairtop.com reporting Cotality](https://www.stairtop.com/content/cash-offer-on-a-house); the Cotality report itself was not accessible
- Typical cash-offer discounts cited at 3–12% below market value, and separately at 5–15% below market — [stairtop.com](https://www.stairtop.com/content/cash-offer-on-a-house); [ibuyer.com, should I accept a cash offer](https://ibuyer.com/blog/should-i-accept-a-cash-offer-for-my-house/)
- Condition-stratified figures: move-in-ready homes draw ~80–90% of market value; properties with significant deferred maintenance, fire/water damage, or title complications land at 60–70% of ARV — [selltohomepros.com, fair cash offer](https://www.selltohomepros.com/blog/what-is-fair-cash-offer-house); [selltodynasty.com](https://selltodynasty.com/blog/how-is-a-cash-offer-calculated/)
- Fix-and-flip investors "typically offer 10 to 25% below market"; iBuyer offers cited at 70–85% of fair market value — [stairtop.com](https://www.stairtop.com/content/cash-offer-on-a-house); [ibuyer.com](https://ibuyer.com/blog/why-do-sellers-prefer-cash-offers/)
- Counter-evidence on cash preference: "52% of sellers who had at least one all-cash offer still sold to a mortgage buyer" — [ibuyer.com](https://ibuyer.com/blog/should-i-accept-a-cash-offer-for-my-house/)
- One source claims cash offers have a 4x higher close rate with 7–14 day closings, but it is a marketing page with no methodology — [tidbitsofexperience.com](https://www.tidbitsofexperience.com/why-sellers-choose-cash-offers/)
- **Source-quality warning:** nearly every source in this section is a cash-buyer or iBuyer marketing page with a direct commercial interest in the number it publishes.

### Inferences
- The condition-stratified figures (80–90% of market value for move-in-ready, 60–70% of ARV for heavily distressed) are the most useful material here because they are the only figures expressed as a function of property state rather than as a flat convention. They imply the acceptable discount is driven by the seller's alternatives: a move-in-ready seller can list, so the discount must stay small; a seller with fire damage and title clouds cannot list, so a 60–70% offer clears.
- Note the 60–70%-of-ARV figure for heavily distressed property coincides almost exactly with the 70% rule — which suggests the rule may have originated as an observation about *what distressed sellers accept*, not as a derivation of what an investor needs. If so, it is a market-clearing price observation masquerading as an underwriting formula, and using it as both simultaneously is circular.
- The rising cash discount (4% to 9%, 2021 to 2025) is consistent with the rate environment: as mortgage rates rose, the option value of a cash close rose with them. If so, the discount a cash buyer can command in 2026 is wider than the pre-2022 rules of thumb assume — the one factor in this research that works in the operator's favor.

### Gaps
- **No data found on acceptance rate as a function of discount.** No offer-level dataset, no A/B test, no practitioner-published conversion funnel by offer-to-ARV ratio. This is the clearest void in the whole research scope. Any claim in the report about "how aggressive an offer can be before acceptance collapses" would have to be flagged as unevidenced.
- Could not access the Cotality February 2026 report directly; the 9%/4% figures are second-hand through a single commercial blog.
- No NAR data on cash discounts obtained.
- No San Joaquin County or California-specific acceptance or discount data.

## California assignment-fee and wholesaling legality as of 2026

### Takeaway
Wholesaling by contract assignment remains legal in California without a real estate license as of December 2026, but the margin for error is narrow: *marketing the property* (rather than the contract) can constitute unlicensed brokerage under B&PC 10130, with penalties cited up to $20,000 and six months in county jail, and the DRE has brought enforcement actions against purported wholesalers. AB 1850, which would have required a license, stalled in committee in May 2026 and did not become law.

### Cited Findings
- No California statute specifically requires a license to assign a purchase contract you signed as buyer, but "marketing the property itself can count as unlicensed brokerage under Business and Professions Code Section 10130" — [resimpli.com wholesaling laws by state 2026](https://resimpli.com/blog/wholesaling-laws-and-regulations/)
- Penalties for unlicensed broker activity cited at up to $20,000, up to six months in county jail, or both (B&PC 10139) — [realestateskills.com, is wholesaling legal in California](https://www.realestateskills.com/blog/wholesaling-real-estate-legal-california)
- The DRE "has also taken enforcement action against individuals and/or entities purported to be engaged in 'wholesaling'", per the AB 1850 bill analysis — [CalMatters Digital Democracy, AB 1850](https://calmatters.digitaldemocracy.org/bills/ca_202520260ab1850)
- AB 1850 (Irwin), introduced 2026-02-11, would have prohibited wholesaling unless conducted by a licensed real estate professional and would have required written disclosure to property owners that the wholesaler will not take title — [CalMatters Digital Democracy](https://calmatters.digitaldemocracy.org/bills/ca_202520260ab1850); [govbuddy.com AB 1850](https://www.govbuddy.com/california/bills/ab-1850/)
- AB 1850 would also have required that any advertisement or offer to sell or assign a contract "clearly disclose in writing that the person making the offer does not hold legal title to the property" — [CalMatters Digital Democracy](https://calmatters.digitaldemocracy.org/bills/ca_202520260ab1850)
- Multiple secondary sources report the bill was stalled in committee on 2026-05-14 and never became law — [realestateskills.com](https://www.realestateskills.com/blog/wholesaling-real-estate-legal-california); [mypropertyatlas.com](https://www.mypropertyatlas.com/post/ab-1850-real-estate-wholesaling)
- The bill analysis itself flagged a drafting problem: use of the word "intent" "may instead further complicate enforcement actions against potential unlicensed actors" — [CalMatters Digital Democracy](https://calmatters.digitaldemocracy.org/bills/ca_202520260ab1850)
- Contract mechanics: one source says DRE guidance holds that wholesaling needs no license if you are the original buyer and the contract clearly states "or assigns"; another says any assignment of the standard CAR Residential Purchase Agreement must use the Assignment of Agreement Addendum (AOAA) — [realestateskills.com, how to wholesale in California](https://www.realestateskills.com/blog/how-to-wholesale-california); search summary could not locate the underlying DRE guidance document
- Sixteen states now have wholesaling-specific rules; California is not among them, and Ohio SB 155's disclosure rule is cited as the 2026 trend direction — [ispeedtolead.com](https://ispeedtolead.com/blog/wholesaling-laws-by-state-2026/)

### Inferences
- The operative legal distinction for an automated lead system is *what is advertised*. Advertising "we buy houses" and an equitable interest in a contract is defensible; advertising a specific property the operator does not own, to a buyer list, is the conduct B&PC 10130 reaches. Any AI voice agent or SMS flow should be constrained accordingly — this is the compliance-relevant output of this section.
- AB 1850's disclosure provisions, though not law, are the clearest statement of what the California legislature considers the bare minimum, and the DRE's existing enforcement posture means a voluntarily adopted written disclosure ("we do not hold title; we may assign this contract") is cheap insurance and would survive the bill's revival. Two of the 16 states that have acted used disclosure rather than licensing, so disclosure is the likely shape of any future California requirement.
- Because AB 1850 stalled in committee rather than being voted down on the floor, it can be revived in the 2027–2028 session. A system that structures its business around unlicensed assignment is carrying unhedged legislative risk; a double-close structure (taking title, then reselling) is not exposed to the licensing question at all, at the cost of two sets of closing costs.
- **An operator-level MAO consequence:** if assignment legality is uncertain, the operator should underwrite to the double-close cost structure (two closings, roughly 1–2% of price in extra transfer tax and escrow fees) rather than the assignment structure, which lowers MAO by that amount. No source makes this point.

### Gaps
- **Could not read the official AB 1850 bill text or status page** (leginfo.legislature.ca.gov DNS-blocked). The 2026-05-14 stall date, the authorship, and the "died in committee" characterization are all second-hand from commercial blogs and one legislative-tracking site. **Verify on leginfo before publication.**
- **Could not locate the underlying DRE guidance document** on wholesaling that multiple blogs cite. It may not exist as a standalone publication; the citation may be a blog artifact.
- No DRE enforcement case names, counts, or penalty amounts actually assessed were found — only the bill analysis's general statement that enforcement has occurred.
- Could not confirm whether the CAR Assignment of Agreement Addendum (AOAA) is mandatory or merely the standard form; CAR's own form library was not accessible.
- No 2024–2025 California legislation on assignment contracts was surfaced; the searches returned only AB 1850 (2026). Absence here is weak evidence, not confirmation that none exists.
