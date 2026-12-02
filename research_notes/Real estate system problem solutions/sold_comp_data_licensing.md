# Legally Obtaining Verified SOLD Residential Comparables for San Joaquin County, CA

> **Research conditions / reliability caveat.** This session's outbound network allowed DNS for only a handful of
> domains (github.com resolved; `go.crmls.org`, `irp.cdn-website.com`, `prospector.metrolist.net`,
> `www.attomdata.com`, `simplyrets.com`, `www.sjgov.org`, `www.propseek.com`, `www.realestateskills.com` all failed
> to resolve). Primary-document *fetches* of the CRMLS rulebook, the MetroList rulebook, the ATTOM pricing page, the
> SimplyRETS pricing page and the San Joaquin County Assessor fee schedule were therefore **not possible**. Findings
> below come from the search layer's extraction of those same documents plus secondary sources, and each is cited.
> Where only a secondary source supports a number, that is stated. **Every dollar figure in this document should be
> re-verified against the vendor/MLS directly before it is relied on for a build or a budget.**

---

## 0. THRESHOLD FINDING — The MLS for San Joaquin County is MetroList, not CRMLS

### Takeaway
The repo's `CRMLS_API_KEY` / `CRMLS_MEMBER_ID` environment variables are probably pointed at the wrong MLS. Stockton,
Lodi, Tracy and Manteca are **MetroList Services, Inc.** (Sacramento-based, Central Valley) territory. CRMLS's
confirmed core footprint is Southern California; San Joaquin County does not appear in CRMLS county lists. Getting
this wrong means an executed CRMLS data license would return little or no San Joaquin inventory.

### Cited Findings
- MetroList MLS coverage explicitly includes **San Joaquin County** and the cities **Lodi, Manteca, Stockton and Tracy** — [Diverse Solutions MetroList coverage](https://www.diversesolutions.com/coverage/metrolist-mls/); [Realtyna, What is MetroList MLS?](https://realtyna.com/blog/what-metrolist-mls/); [Dombroski / MetroList-NORCAL alliance coverage](https://www.camlsonly.com/coverage/metrolist-norcal-mls-alliance/)
- MetroList's own history cites the **Lodi and Stockton Associations of REALTORS®** among its constituent associations — [Realtyna](https://realtyna.com/blog/what-metrolist-mls/)
- Live MetroList search pages return Stockton/Lodi/Tracy/Manteca inventory tagged with multiple MLS IDs (#382, #400, #418), suggesting more than one underlying feed/association — [MetroList San Joaquin County search](https://www.metrolist.com/search/For_Sale/San%20Joaquin%20County_4_CA/map_9q9w3yqxd;9qccxcx33/PropertyTypes_0-1)
- CRMLS describes itself as serving ~99,000 subscribers across **Southern California, the Central Valley, and portions of the Central Coast and Northern California** through ~40 participating associations/boards — [iHomefinder CRMLS service details](https://www.ihomefinder.com/resources/idx-coverage/crmls-idx-service-details/)
- CRMLS **confirmed core counties**: Los Angeles, Orange, Riverside, San Bernardino, San Diego, Ventura — [mlsimport CRMLS guide](https://mlsimport.com/california-regional-mls/)
- A broader third-party CRMLS county list (Alameda, Butte, Contra Costa, Fresno, Glenn, Lake, LA, Mariposa, Merced, Monterey, Orange, Riverside, San Benito, San Bernardino, San Diego, San Luis Obispo, San Mateo, Santa Clara, Santa Cruz, Ventura) **does not include San Joaquin** — [Realtyna CRMLS coverage](https://realtyna.com/mls-coverage/mls/california-regional-mls-crmls/)
- Coverage is layered: CRMLS maps include ZIP-code-level "additional service areas," data-share and reciprocal-access arrangements, and partial counties (e.g. Tehama partial, Riverside partial) — [CRMLS 2021 coverage map](https://go.crmls.org/wp-content/uploads/2021/06/2021_CoverageArea_Map_Numbers-Participating-DataShare-ReciprocalAccess-AdditionalServiceAreas152k.pdf); [bridgeMLS coverage areas](https://bridgemls.com/mls-coverage-areas)
- MetroList is present in CoreLogic Trestle's data model: Trestle's June 2025 release notes list **Metrolist** among AOR lookup values "Added" — [Trestle content patch, June 10 2025](https://trestle-documentation.corelogic.com/release_notes/Trestle%20Content%20Patch%20June102025.pdf)
- MetroList eligibility is broad on the licensure axis: "any California licensed real estate **broker, agent, or appraiser** may submit an application to become a participant or subscriber in MetroList Services, Inc." — per MetroList's site as extracted in [search of MetroList IDX/participant terms](https://www.idxbroker.com/mls/metrolist-sacramento-metrolist)

### Inferences
- The correct licensing counterparty for this project is **MetroList Services, Inc.** (and possibly also Bay East / bridgeMLS for the Tracy–Altamont commuter fringe, given bridgeMLS publishes a multi-county coverage list). CRMLS is at best a secondary/data-share source for this county.
- Because MetroList is wired into Trestle, a Trestle-mediated MetroList feed is a plausible technical path once a license exists.
- The multiple MLS IDs visible on MetroList search results imply San Joaquin properties may surface through more than one association feed; a single feed may under-cover, which matters for comp density in Tracy/Mountain House.

### Gaps
- Could not fetch MetroList's own rulebook (`prospector.metrolist.net/documents/mls_rules/MLS_Rules.pdf`, **effective June 1, 2026** per search index) — this is the single most load-bearing primary document for this project and should be retrieved first once the domain is allowed.
- MetroList's official published fee schedule for data feeds was not located; no official MetroList statement on sold-data retention, redistribution or AVM use was retrieved.
- Whether CRMLS data-share makes San Joaquin sold records available *through* a CRMLS license is unconfirmed.

---

## 1. CRMLS RESO Web API: what it provides, how access is granted, what a key + member ID entitles you to

### Takeaway
CRMLS offers a read-only RESO Web API (OData/JSON), but an API key is worthless without an executed, board-approved
CRMLS data licensing agreement, and CRMLS routes feed provisioning through **CoreLogic Trestle**. Access is
structurally tied to a **Broker Participant** — vendors/developers are onboarded as approved vendors *under* a broker,
not independently. Closed/sold data exists in the compilation and is explicitly contemplated for comparable and
valuation use, but display of it is governed by IDX/VOW rules and (per 2026 rules) CRMLS reserves commercial
licensing rights and is moving to restrict AI-training use.

### Cited Findings
- **RESO itself grants nothing.** RESO states it does not provide MLS real estate data, property records, or access to other organizations' APIs; credentials come from the MLS, working with that MLS's technical staff — [RESO FAQ: Can I get MLS data or Web API access from RESO?](https://www.reso.org/ht-faq/new-faq-question-156/); [RESO Web API](https://www.reso.org/reso-web-api/)
- **A data licensing agreement precedes access.** CRMLS's IDX page states the person or company requesting the feed must enter into a data licensing agreement with CRMLS *prior to* obtaining access — [CRMLS IDX Resources](https://go.crmls.org/idx-resources/) (page indexed as ~6.5 years old; terms may have changed)
- **Developers are treated as IDX vendors.** CRMLS says if you work with a developer or a new IDX vendor, the request is handled as a general **IDX Vendor Request** — [CRMLS IDX Resources](https://go.crmls.org/idx-resources/)
- **The API surface.** CRMLS offers a RESO Web API using OData/JSON at **version 1.0.3**, read-only and standards-based, alongside a legacy RETS option; access requires a board-approved CRMLS data-licensing agreement arranged through CRMLS Data Licensing or CoreLogic Trestle — [mlsimport: Get Live CRMLS Listings via the CRMLS API](https://mlsimport.com/california-regional-mls/)
- **Broker gating.** You must be, or join under, a **CRMLS Broker Participant** at a participating Association/Board, then request access through CoreLogic Trestle and select CRMLS as the data source — [mlsimport CRMLS guide](https://mlsimport.com/california-regional-mls/). Several MLSs including CRMLS accept feed requests from **brokers only** — [mlsimport: Trestle credentials](https://mlsimport.com/corelogic-trestle-getting-credentials/)
- **The license runs between the company and the board**, with the broker typically applying and signing; developers get in via an approved-vendor agreement involving a data use agreement and the MLS's vendor approval process — [Datafiniti: How real estate platforms access MLS database APIs](https://www.datafiniti.co/blog/how-real-estate-platforms-access-mls-database-apis)
- **CRMLS-published fees (dated).** CRMLS lists a standard IDX monthly fee of **$7 per website URL serviced** (first 2 URLs free), and Trestle service fees of **$85/month for an IDX data feed** and **$25 for a Broker feed**; CRMLS brokers get **two data feeds at no charge** from Trestle — [CRMLS IDX Resources](https://go.crmls.org/idx-resources/) (page ~6.5 years old — treat as historical)
- **IDX vs VOW distinction (CRMLS).** IDX feeds are for public display; VOWs require registration and are for clients only; both must clearly credit the listing broker. The 2026 rules state IDX is available only to **Participants and Subscribers** — [CRMLS Rules & Policies](https://www.crm-ls.com/rules/); [2026 CRMLS Rules and Policies](https://irp.cdn-website.com/425b69ab/files/uploaded/2026_CRMLS_Rules_And_Policies_rev-1.pdf)
- **Sold data is in scope and dated.** CRMLS rules provide that the MLS may accept reporting of sales information **for comparable purposes**, and define *publicly accessible sold data* as sold listing data **closed after January 1, 2012** — [2026 CRMLS Rules and Policies](https://irp.cdn-website.com/425b69ab/files/uploaded/2026_CRMLS_Rules_And_Policies_rev-1.pdf)
- **Rule 12.13 — non-participant purchase of sold data.** The 2026 CRMLS rules state that members who do **not** participate in the MLS may still obtain, **by purchase or lease**, all information other than *current listing* information generated wholly or partly by the MLS — expressly including **"comparable" information, "sold" information, and statistical reports** — but use is limited and the information is "provided for the exclusive use of AOR/MLS members and related individuals in the real estate business" — [2026 CRMLS Rules and Policies, §12.13](https://irp.cdn-website.com/425b69ab/files/uploaded/2026_CRMLS_Rules_And_Policies_rev-1.pdf)
- **Rule 12.15.5 — Sold Information / AVM.** The California Model MLS Rules redline records that "Section 12.15.5 Sold Information has been revised to adopt NAR's mandated **Automated Valuation Model ('AVM')** changes" — [California Model MLS Rules redline](https://assets.inman.com/wp-content/uploads/2015/09/California-Model-MLS-Rules-Effective-5-15-redline-version.pdf). The 2025 CRMLS version limits valuation use of lawfully-held listing/sold data to **"estimating value on a particular property for a particular client,"** and only to information the MLS has deemed **non-confidential** — [2025 CRMLS Rules and Policies](https://srcar.org/wp-content/uploads/2025/01/2025-CRMLS-Rules-and-Policies.pdf)
- **AVM parity for participants.** Bay East AOR rules (eff. 2024) state that any MLS content in data feeds available to participants for brokerage purposes **must also be available to participants for valuation purposes, including automated valuations** — [Bay East MLS Rules](https://bayeast.org/wp-content/uploads/MLSRules.pdf)
- **Pending Rule 19 overhaul.** CRMLS has proposed changes to Rule 19 that would "significantly reshape how data is licensed and displayed," reportedly including a **ban on feeding listing data to AI training platforms** and language under which **CRMLS retains the right to license data commercially**; commentary describes merging IDX and VOW into a single **Advertising Data Exchange (ADX)** — [CRMLS Rules & Policies](https://www.crm-ls.com/rules/); [The Data Advocate: Under All Is The Data](https://thedataadvocate.com/under-all-is-the-data-special-edition-001-the-first-draft-of-the-next-decade/); [The Data Advocate: Two Licenses, One Compilation](https://thedataadvocate.com/two-licenses-one-compilation-part-3-of-8/) — **adoption status unconfirmed; treat as pending**
- **Separate 2025 policy note.** CRMLS announced it would **not** adopt NAR's Multiple Listing Options policy, and declined to add listing-level IDX or syndication limits — [CRMLS: Important News Regarding New NAR Policy](https://go.crmls.org/wp-content/uploads/2025/04/2025_Important_News_Regarding_New_NAR_Policy_and_CRMLS-1-1.pdf)

### Inferences
- **An API key + member ID alone entitles a developer to nothing.** The entitlement is created by the signed data license, which specifies feed type (IDX / VOW / BBO / Data Access) and permitted use. The key is just an authentication artifact for whatever that license already authorized.
- Rule 12.13 is the most important discovered provision for a non-participant: it establishes a **legitimate purchase/lease channel for sold and comparable data** that does not require MLS participation — but the "exclusive use of AOR/MLS members … in the real estate business" qualifier strongly implies the buyer must still be an **association member**, which in practice means holding a DRE license (salesperson/broker) or a BREA appraiser credential. It is a licensure-adjacent route, not a licensure-free one.
- Rule 12.15.5's "particular property for a particular client" framing is a meaningful constraint on an automated valuation system: it supports *per-deal* ARV computation for an identified subject property and client, and cuts against building a **persistent, pre-computed valuation index** over the whole county from MLS sold data.
- The proposed AI-training prohibition and CRMLS's reservation of commercial licensing rights point the same direction across the industry: MLS sold data is becoming *more* restricted for model-training and productization, not less. A system that stores MLS-derived sold records in Supabase indefinitely should assume a contractual retention/purge obligation exists and must be read in the signed license.

### Gaps
- **Exact retention/purge terms** (how long sold records may be cached, whether purge-on-termination is required) were not retrievable — these live in the signed CRMLS/MetroList data license, which is not public.
- **Current (late-2026) CRMLS fee schedule** not retrievable; the $7/URL, $85/mo Trestle IDX and $25/mo broker-feed figures are from a ~6.5-year-old page.
- Whether CRMLS/MetroList will license a **non-display "Data Access"/BBO feed to an unlicensed principal-buyer operation** at all is unconfirmed; no public evidence either way was found.
- Whether proposed Rule 19 / ADX has been adopted as of December 2026 is unconfirmed.

---

## 2. Trestle (CoreLogic/Cotality) and Bridge Interactive (Zillow Group) as gateways

### Takeaway
Both are **distribution plumbing, not data vendors**: neither can sell you MLS data. Access is always initiated and
approved by the MLS, and the license is between you and the MLS. Bridge charges no service fee; Trestle charges a
per-feed service fee on top of MLS fees. Published Trestle numbers conflict badly across sources.

### Cited Findings — Trestle
- **Zero cost for an MLS to join**, and Trestle can bill data recipients directly — [Trestle](https://trestle.corelogic.com/)
- **Pricing is not published**; it is governed by the MLS–Cotality contract and the MLS–vendor data-share agreement; rates are not publicly published — [apis.io CoreLogic/Cotality plans](https://apis.io/plans/corelogic/corelogic-plans-pricing/)
- **Conflicting reported fees:** one MLS reports a variable monthly Trestle cost plus a **$500 setup fee** to the MLS — [GNMLS IDX/Data Feeds, Nov 2025](https://northwoodsrealtors.org/GNMLS_IDX_RETS-Information.pdf); a 2026 cost guide puts Trestle at **$30/mo for broker data feeds and $100/mo for other feeds** — [Peregrine: MLS and IDX Integration Cost in 2026](https://peregrine-it.com/blog/mls-idx-integration-cost); another source says **plans starting at $100/month** — [HiCentral MLS Data](https://members.hicentral.com/index.php/mls/mls-data); CRMLS's own (dated) page says **$85/mo IDX, $25 broker feed** — [CRMLS IDX Resources](https://go.crmls.org/idx-resources/). **These do not reconcile; verify directly.**
- **Billing falls on the tech provider:** "All billing is assessed against the Tech Provider. The Tech Provider may opt to pass this cost onto the client." — [Trestle for MLS Managers](https://trestle.corelogic.com/Content/Trestle%20for%20Multiple%20Listing%20Managers%20Release%20v2.pdf)
- **Credentials come from the MLS.** Brokerages and tech vendors receive **OAuth2 Client Credentials** from an MLS that has licensed Trestle — [apis.io CoreLogic provider profile](https://apis.io/providers/corelogic/)
- **Three-way agreement is typical:** create a Trestle provider account, find the MLS, select the appropriate IDX dataset, then a 3-way agreement signed electronically by vendor, broker, and MLS — [mlsimport: Trestle credentials](https://mlsimport.com/corelogic-trestle-getting-credentials/)
- **Free developer-portal signup gives documentation only** — it does not include live data access; credentials must be provisioned by an MLS data-share agreement or enterprise contract — [apis.io CoreLogic provider profile](https://apis.io/providers/corelogic/)
- Onboarding contacts: `TrestleSupport@corelogic.com` — [Trestle for MLS Managers v3](https://trestle.corelogic.com/Content/Trestle%20for%20Multiple%20Listing%20Managers%20Release%20v3.pdf); `trestlesupport@cotality.com` — [Trestle](https://trestle.corelogic.com/)
- **CRMLS routes through Trestle**, and CRMLS brokers get **two feeds at no charge** from Trestle — [CRMLS IDX Resources](https://go.crmls.org/idx-resources/)
- **MetroList is present in Trestle's data model** (June 2025 release notes AOR lookup "Added") — [Trestle content patch June 2025](https://trestle-documentation.corelogic.com/release_notes/Trestle%20Content%20Patch%20June102025.pdf)
- Vendor marketing claims nationwide coverage "including CRMLS, NWMLS, MRED, and more" — [Selly Agent, Powered by Trestle](https://sellyagent.com/features/powered-by-trestle/) (treat as marketing)
- CoreLogic **rebranded to Cotality in 2025** — [Cotality, Wikipedia](https://en.wikipedia.org/wiki/Cotality)

### Cited Findings — Bridge Interactive
- Bridge (Bridge Interactive / Bridge Data Output) is a **Zillow Group** company running a **RESO Platinum-certified** MLS data distribution service used by MLSs and brokerages across the US and Canada; API served from `api.bridgedataoutput.com`; data refreshed **every 10 minutes or less** per MLS feed — [api-evangelist/bridge-mls](https://github.com/api-evangelist/bridge-mls); [Bridge Web API docs](https://bridgedataoutput.com/docs/platform/API/bridge)
- **Access is MLS-initiated**: contact the MLS first to request an invite to the platform; the MLS approves the application for specific feed types (**IDX, VOW, BBO**) and all access is at its discretion — [apis.io Bridge profile](https://apis.io/providers/bridge-mls); [Bridge data access docs](https://bridgedataoutput.com/docs/platform/Dashboard/data-access)
- **Steps:** start at your MLS, complete its agreement, register/sign in at bridgedataoutput.com, set up your API application, request your MLS dataset under Data Access — [mlsimport: Bridge Interactive credentials](https://mlsimport.com/bridge-interactive-getting-credentials/); [Introducing the Bridge API (MIAMI REALTORS)](https://www.miamirealtors.com/wp-content/uploads/bsk-pdf-manager/2019/12/Get-started-with-the-Bridge-API-in-4-easy-steps.pdf)
- **No Bridge service fee:** "Bridge does not charge service fees for accessing MLS data through their platform, but your license agreement is between you and your MLS, not between you and Bridge." — [zillapi: Zillow API vs Bridge Interactive](https://zillapi.com/compare/zillow-api-vs-bridge-interactive/)
- **Combined feeds:** MLSs can approve multiple feed types in one application; a **`FeedTypes` field** indicates whether each record came from IDX, VOW, BBO, **AVM**, or PDAP; combined feeds are set on request at the MLS's discretion — [Bridge updates](https://updates.bridgedataoutput.com/author/kevinre/)

### Inferences
- The presence of a distinct **`AVM` feed type** in Bridge's `FeedTypes` enumeration is direct evidence that MLSs issue a *purpose-specific valuation* feed class separate from IDX/VOW/BBO. For an automated ARV system, **"AVM feed"** is likely the correct product to ask the MLS for by name — not IDX.
- Bridge is cheaper than Trestle at the gateway layer (no service fee), so the economically rational path is: ask the MLS which gateway it uses, and prefer Bridge where offered.
- Because neither gateway can grant data, the entire cost and eligibility question collapses back to the MLS. Time spent on Trestle/Bridge pricing pages is largely wasted until a broker relationship exists.

### Gaps
- No confirmation of **which gateway MetroList uses for third-party/AVM feeds**, or whether MetroList offers an AVM feed class at all.
- Trestle's actual current per-feed price is unresolved (figures range $25–$100/mo plus possible setup).
- No evidence found on whether Bridge or Trestle will provision an unlicensed-principal (non-brokerage) data recipient.

---

## 3. Public-record and county-level alternatives (San Joaquin County; California Prop 13)

### Takeaway
California is effectively a **non-disclosure-by-recording** state: the San Joaquin County Recorder does **not** record
sale prices. Price must be *reverse-engineered* from the Documentary Transfer Tax on the deed at $1.10 per $1,000, a
method that is lossy (assumed loans excluded, city taxes confound it, exempt transfers show nothing). Prop 13 makes
assessed value unusable as a market-value proxy. County data is cheap and legally unencumbered but low-fidelity and
lagged.

### Cited Findings
- **The Recorder does not keep sale prices.** "The Recorder's Office does not keep a record of sale prices. Sale prices can be estimated from the amount of Documentary Transfer Tax shown on a deed." — [UC Berkeley Multimedia Report: Recorder's Office](https://multimedia.report/tutorials/recorders-office/)
- **DTT rate and formula.** County Documentary Transfer Tax is **$1.10 per $1,000 of sales price** statewide, equivalently **$0.55 per $500 of value or part thereof**; applies only when value exceeds $100. Implied price ≈ county DTT ÷ 0.0011 (e.g. $110 DTT → $100,000 price) — [Placer County FAQ: Documentary Transfer Tax](https://www.placer.ca.gov/Faq.aspx?QID=343); [Viva Escrow: California Documentary Transfer Tax Explained](https://www.vivaescrow.com/california-documentary-transfer-tax/)
- **Use the county amount only** — do not include city transfer tax, which would inflate the implied price — [UC Berkeley Multimedia Report](https://multimedia.report/tutorials/recorders-office/)
- **DTT under-states price when loans are assumed.** "The Documentary Transfer Tax amount may not accurately reflect the true purchase price, since Documentary Transfer Tax is not charged on assumed loan amounts." — [UC Berkeley Multimedia Report](https://multimedia.report/tutorials/recorders-office/)
- The DTT method **does not work for sales before 1968** — [UC Berkeley Multimedia Report](https://multimedia.report/tutorials/recorders-office/)
- **San Joaquin County Assessor map/record fees:** computer screen copies, building record copies, 8.5×11 and 11×17 map copies, and emailed maps at **$3 each**; a complete CD set of Assessor Parcel Maps at **$60**. The Assessor's page links to a separate **"Assessor's Data File Fees Schedule"** — the likely home of bulk-data pricing — [San Joaquin County Assessor Parcel Maps](https://www.sjgov.org/department/assessor/property-information/homeowners/parcel-maps)
- **Recorder copy fees:** self-assisted copies **$1/page**, staff-assisted **$3/page**, certification **$2/document** — [San Joaquin County Recorded Copy Fees](https://www.sjgov.org/department/assessor/recorder-county-clerk-information/recorder/fees)
- **Recording fees (not data fees):** 2026 schedule shows **$99.00** first page/one title (including the $75 SB2 fee); Gov. Code §27388.2 prohibits Recorders charging the AB 1466 fee after Dec 31, 2027 unless reauthorized — [SJC Recorder-County Clerk Fee Schedule 2026](https://www.sjgov.org/docs/default-source/assessor-county-clerk-documents/recorder-county-clerk-fee-schedule_2026.pdf?sfvrsn=61a40cbb_1); [SJC Notice of Fee Changes for AB1466](https://www.sjgov.org/docs/default-source/assessor-county-clerk-documents/notice-of-fee-changes-for-ab1466.pdf?sfvrsn=acc5375f_6)
- Clerk-Recorder phone for bulk-data quotes: **209-468-3939** — per search extraction of [SJC Recorder pages](https://www.sjgov.org/department/assessor/recorder-county-clerk-information/recorder/fees); see also [Deeds.com San Joaquin County Recorder](https://www.deeds.com/recorder/california/san-joaquin/)
- **Prop 13 breaks assessed value as a market proxy.** Assessed value starts from purchase price (or a 1975 base) and can rise no more than **2% per year**; identical properties bought years apart carry different assessed values. "Even though the current market value of both properties may now be $740,000, because of Proposition 13's limitation on inflationary increases, your assessment cannot be pushed up to match." — [Sacramento County Assessor Prop 13 chart](https://assessor.saccounty.gov/Forms1/Prop13Chart.pdf); [BOE Publication 800-10](https://aws.boe.ca.gov/pdf/pub800-10.pdf)
- **Reassessment only on change of ownership or new construction** — [Sacramento County Assessor: Prop 13 and Real Property Assessments](https://assessor.saccounty.gov/TopicsAtoZ/Pages/Prop13andRealPropertyAssessment.aspx)
- **Prop 8 exception:** when market value falls below the Prop 13 factored base, assessment is temporarily reduced to market value, and the 2% cap does **not** apply to Prop 8 adjustments, so those assessments can rise faster during recovery; the Prop 13 value is reinstated when market value exceeds it — [BOE: Decline in Value – Proposition 8](https://aws.boe.ca.gov/proptaxes/decline-in-value); [Stanislaus County Assessor: About Your Value Increase](https://www.stancounty.com/assessor/HowPropValues.shtm)
- Tax rate is fixed at **1% of assessed value** plus voter-approved bond amounts — [SLO County Assessor: History and Impact of Proposition 13](https://slocounty.ca.gov/departments/assessor/services/assessment-and-real-property-valuation/history-and-impact-of-proposition-13)
- County records as a comp source are **free but slow**: "free, updated monthly to quarterly," while Zillow/Redfin sold pages "typically lag the MLS by 30-90 days" — [PropSeek: MLS comps without a license](https://www.propseek.com/blog/mls-comps-without-a-license-every-legitimate-source-and-where-each-falls-short)

### Inferences
- A deed-derived pipeline for San Joaquin County is **legally the cleanest option** — public records carry no MLS licensing, no redistribution restriction, and no retention limit — but it is the **lowest-fidelity** option. For this system specifically, DTT-derived prices will be wrong exactly where it matters most: distressed/subject-to/assumption deals, intrafamily transfers, and trustee's deeds, many of which are DTT-exempt and will return a null or misleading price.
- The project's existing rule `MAO = (ARV * 0.70) - 2500000` is sensitive to ARV error; a ±5% ARV error on a $400k Stockton house moves MAO by ~$14k. DTT-only ARV is probably not accurate enough to drive automated offers unaided, though it is adequate as a **cross-check / sanity bound** on an MLS- or aggregator-derived ARV.
- Prop 13 means **assessed value must not be used as an ARV input at all** in California — the dispersion between assessed and market value is a function of tenure length, not of property characteristics, and will inject a systematic bias correlated with exactly the long-tenure owners a distressed-property scout targets.
- Prop 8 reduced assessments are a genuinely useful *distress signal* (they indicate an owner who bought near a peak and is underwater or was), even though they are useless for valuation. Worth considering as a `distress_score` feature rather than a comp input.
- The county route's 30–90+ day lag makes it unsuitable as the sole source in a fast-moving market, but acceptable for a 6-hourly scout cron whose comps refresh weekly.

### Gaps
- **The actual contents and prices of San Joaquin County's "Assessor's Data File Fees Schedule" could not be retrieved** (sjgov.org did not resolve). Bulk secured-roll pricing, format (fixed-width/CSV), delivery cadence and any use restrictions are unknown. This requires a direct call to 209-468-3939 or the Assessor's office.
- No information found on whether San Joaquin County offers a **bulk recorded-document index** (grantor/grantee + DTT) in machine-readable form, at what price, or with what refresh.
- No confirmation of whether the county imposes any **redistribution restriction** on bulk assessor data (some CA counties do, via a data-use agreement, despite CPRA).
- Whether California is formally classified a "non-disclosure state" was not confirmed by any authoritative source; the operative fact (Recorder does not record price) is confirmed.

---

## 4. Commercial aggregators

### Takeaway
Deed-derived sold price is widely available commercially and **requires no real estate license**, but published pricing
is scarce and mostly quote-gated. The credible entry points are roughly: PropStream/Propwire at ~$0–$199/mo for a UI
(not an API), SimplyRETS ~$49–$199/mo but only as a *wrapper on your own MLS license*, Estated/PropMix ~$449–$499/mo
for API, and ATTOM at **$500/mo published floor**. Internal-underwriting vs consumer-display vs redistribution rights
are almost never stated publicly and are set in the contract.

### Cited Findings — ATTOM
- **Official published floor:** "Basic Property API plans start at **$500 per month**"; Premium (more comprehensive property, historical, valuation, **transaction** and boundary data) is **quote-based** — [ATTOM Property Data API Pricing](https://www.attomdata.com/solutions/delivery/property-data-api/pricing/)
- **Per-report economics at volume:** ATTOM's own help-center example uses **$1,000/month for 100,000 API Reports at $0.10 per report** — [ATTOM pricing page](https://www.attomdata.com/solutions/delivery/property-data-api/pricing/) (note: the example as extracted is internally inconsistent — $1,000 ÷ 100,000 = $0.01, not $0.10; **flagging this as a source ambiguity**)
- **Third-party figures conflict with ATTOM's own page:** several blogs cite ~**$95/month** entry, and one cites production tiers from **$1,000+/month** billed per API report — [marketintelligencetools: ATTOM Data Pricing 2026](https://marketintelligencetools.com/reports/attom-data-pricing/); [homesage.ai: ATTOM API Pricing 2026](https://homesage.ai/resources/blog/homesage-ai-or-attom-data-when-to-use-each-real-estate-api/); [zillapi: ATTOM API in 2026](https://zillapi.com/blog/attom-api/). **Prefer the official $500 figure.**
- **$499 Navigator seat** is a separate UI product, not API — [marketintelligencetools](https://marketintelligencetools.com/reports/attom-data-pricing/)
- **Licensing opacity:** one analysis notes ATTOM's *website* terms bar copying and redistribution of site materials, but those are website terms, **not the API data licence, which is not public** — [zillapi: ATTOM API in 2026](https://zillapi.com/blog/attom-api/)
- Access is **quote-based and sales-assisted**, not instant self-serve — [zillapi](https://zillapi.com/blog/attom-api/); [Dwellsy IQ: ATTOM Data Overview 2026](https://blog.iq.dwellsy.com/attom-data-overview-2026-property-ownership-and-market-data-explained/)

### Cited Findings — Estated
- G2-hosted price sheets conflict: one lists **$449/mo (Essential) and $549/mo (Enhanced) for 5,000 calls**; another lists **$499/mo for 5,000 calls, $749 for 10,000 ($0.075 overage), $999 for 25,000 ($0.040 overage)** — [Estated API Pricing PDF](https://images.g2crowd.com/uploads/pricing/file/25436/Estated-API-Pricing.pdf); [Estated API Pricing PDF (2)](https://images.g2crowd.com/uploads/pricing/file/25436/Estated-API-Pricing-_2_.pdf)
- Datarade says **"Estated has not published pricing information for their data services"** — [Datarade: Estated profile](https://datarade.ai/data-providers/estated/profile)
- **Estated is migrating onto ATTOM's infrastructure**, and one review states "the Estated API is set for deprecation in 2026 — new builds should evaluate ATTOM's unified API instead" — [ConversionGems: Estated Review](https://www.conversiongems.com/tools/estated)
- Coverage includes **deeds and sales history** — [Datarade: Estated](https://datarade.ai/data-providers/estated/profile)
- **Do not build on Estated.** (inference, see below)

### Cited Findings — Datafiniti
- Paid plans reported from **$119/mo for 1,000 records** up to **$3,999/mo for 1,000,000 records**, Enterprise at **$60,000/year** — [forage.ai: Real Estate API Pricing](https://forage.ai/blog/real-estate-api-pricing/)
- Contradicted: Zenrows says Datafiniti uses credit-based plans (monthly or custom) with a free trial and **does not publish a price list** — [Zenrows: 7 Best Real Estate Data Providers 2026](https://www.zenrows.com/blog/real-estate-data-providers)
- Lists **transaction and sale history fields "where available"** — [forage.ai](https://forage.ai/blog/real-estate-api-pricing/)

### Cited Findings — PropMix
- Third-party comparison lists PropMix at **$495/month with $30.00 per 1,000 addresses**, plus a free plan of 50 calls; the provider's pages do not state rate limits or data freshness — [proptechusa.ai: PropData vs RentCast vs ATTOM vs Cotality](https://www.proptechusa.ai/editorial/data-api-honest-comparison)
- PropMix's own site describes **deed data including county recording dates, document identifiers and document type, which helps identify whether a transaction is arm's length** — [PropMix Data & Insights](https://propmix.io/data-insights)

### Cited Findings — Regrid
- **No reliable pricing found.** An API directory explicitly notes its Regrid entry is "Not yet checked against Regrid's own pricing page" — [apis.io Regrid provider](https://apis.io/providers/regrid/). Regrid is primarily a **parcel-geometry/boundary** provider; no confirmation it carries deed-derived sold price.

### Cited Findings — CoreLogic/Cotality, Black Knight, First American
- Cotality's API is "built for environments that require bulk data, with **custom enterprise pricing**"; "pricing is product-specific and quote-based" — [proptechusa.ai](https://www.proptechusa.ai/editorial/data-api-honest-comparison); [datacircle.dev: Best property records APIs](https://datacircle.dev/best-property-records-api)
- CoreLogic and First American **split into two separate legal entities in 2010**; CoreLogic **rebranded to Cotality in 2025** — [Cotality, Wikipedia](https://en.wikipedia.org/wiki/Cotality)
- **No public pricing or licensing terms were found for Black Knight (now part of ICE) or First American** property-data products.

### Cited Findings — SimplyRETS
- Tiers widely reported as **$49/mo (Basic), $99/mo (Premium), $199/mo (Enterprise)**, each with a **one-time $99 connection fee per MLS feed** — [cresoftware: SimplyRETS Review 2026](https://cresoftware.tech/products/simplyrets/); [SourceForge: SimplyRETS Reviews](https://sourceforge.net/software/product/SimplyRETS/)
- **Sold data is a Premium-tier feature:** Basic covers residential/condo/rental with **active and pending** statuses; **Premium adds multifamily, commercial and land plus closed-status data** — [cresoftware: SimplyRETS Review 2026](https://cresoftware.tech/products/simplyrets/) (single source — verify)
- Add-ons reported: geocoding **$15/mo per feed**, market analytics API **$40/mo per feed**, agents API **$40/mo per feed**; extra feeds from **$25/mo** on Basic — [cresoftware](https://cresoftware.tech/products/simplyrets/)
- **Critically: "You need your own MLS membership or credentials, and the larger costs are per-MLS data licence fees, which each MLS sets independently."** — [cresoftware](https://cresoftware.tech/products/simplyrets/)
- Free **sandbox with test data** available — [cresoftware](https://cresoftware.tech/products/simplyrets/)

### Cited Findings — PropStream / Propwire (relevant: the repo already ingests Propwire CSVs)
- **PropStream base ~$99/mo**; published rate card reported as **Essentials $99, Pro $199, Elite $699**; skip tracing **$0.12/contact** on Essentials and Pro; **160M+ properties nationwide** — [realestateskills: PropStream Review 2026](https://www.realestateskills.com/blog/propstream); [PropStream pricing-tier announcement](https://www.businesswire.com/news/home/20250602015911/en/PropStream-Unveils-New-Pricing-Tiers-and-Free-Skip-Tracing%E2%80%94All-at-No-Additional-Cost)
- One source reports a **comps add-on at +$69/month**; another says comps are included and come **"from public records and the MLS,"** with PDF comp reports, rehab/fix-and-flip/rental calculators and automated value estimates — [dealrun: PropStream vs PropWire](https://dealrun.ai/compare/propstream-vs-propwire); [realestateskills: PropStream Review](https://www.realestateskills.com/blog/propstream). **Sources conflict on whether comps cost extra.**
- **PropStream data sources: "county records, MLS listings and private sources."** — [realestateskills: PropStream Review](https://www.realestateskills.com/blog/propstream)
- **Propwire:** property searches, list building, downloads, **comps**, and lead alerts reported as **free**, with skip tracing sold separately at ~**$0.10/trace**; paid tier reported inconsistently as **Gold $119/mo** or **$97/mo** — [goliathdata: Propstream vs Propwire 2026](https://goliathdata.com/propstream-vs-propwire-comparison-2026); [resimpli: Propwire vs PropStream](https://resimpli.com/blog/propwire-vs-propstream/) (**note: ReSimpli is a PropStream competitor — not a neutral source**)
- Propwire parcel data described as "sourced directly from each county or whom they designate as the official source" — [propertyreach: Best PropStream Alternatives](https://www.propertyreach.com/blog/best-propstream-alternatives/)
- **Comps quality degrades in non-disclosure states** ("comps are estimates in non-disclosure states: such as Texas and Utah") — [plotbook: PropStream Alternatives 2026](https://plotbook.io/alternatives/propstream)

### Cited Findings — general licensing-scope warning
- "That distinction determines whether a team can legally and operationally use the data, which is why licensing terms matter before building on any property data source." — [datacircle.dev](https://datacircle.dev/best-property-records-api)

### Inferences
- **(a) internal underwriting only** is the easy tier: essentially every aggregator will license deed-derived sold data for internal analytics, and that is the tier this project actually needs for ARV/MAO computation. **(b) consumer display** and **(c) redistribution** are the expensive, negotiated tiers and are where MLS-sourced fields trigger IDX/VOW attribution rules. A system that computes MAO internally and never shows a comp table to a seller stays in tier (a) and avoids most of the hard problems — this is a design lever worth taking deliberately.
- **PropStream's data explicitly blends "MLS listings"** into its comps. That means PropStream/Propwire-derived comps are *indirectly MLS-derived* and almost certainly carry a contractual prohibition on redistribution and possibly on automated/bulk extraction — using them to populate a Supabase `comps` table that drives an automated offer engine may exceed the consumer-tool license even though it is "internal." The project is **already** ingesting Propwire CSVs, so the Propwire/PropStream terms of service are a live compliance question for this repo regardless of what else is chosen.
- **Estated should be eliminated** from consideration: deprecation reported for 2026 and migration onto ATTOM. Building on it is building on a sunset.
- **SimplyRETS is not an alternative to an MLS license — it is a convenience layer on top of one.** It solves the RESO/RETS plumbing problem, not the entitlement problem. Its $49–$199/mo is additive to MLS fees, not a substitute.
- **ATTOM at $500/mo published** is the realistic reference price for a license-free, API-delivered, legally clean deed-sold-price feed with national coverage. PropMix (~$495/mo per one third-party source) is in the same band. For a single-operator budget this is the main cost wall.
- **Regrid is the wrong tool** for this requirement — parcel geometry, not transactions.
- No vendor in this set publishes its data licence. Every internal/display/redistribute question must be answered by reading the executed contract. **Report this as a structural finding, not a research failure.**

### Gaps
- **No published licensing terms** (internal vs display vs redistribute) for ATTOM, PropMix, Datafiniti, Cotality, Black Knight/ICE or First American. All are contract-gated.
- Black Knight/ICE and First American: **no pricing, no product names, no terms** retrieved. Genuine gap.
- Whether ATTOM's $500/mo Basic tier actually includes **deed/transaction sale price** (vs that being Premium-only) is unconfirmed — the pricing page language puts "transaction" data in the Premium description.
- PropStream/Propwire terms of service were not retrieved; whether automated/bulk use of their comps for an offer engine is permitted is **unknown and material to this repo**.
- Whether Regrid carries any sale-price field at all is unconfirmed.

---

## 5. What open-source projects actually use; scraping exposure

### Takeaway
There is no open-source project that legitimately licenses MLS sold data — they all either scrape consumer portals
(HomeHarvest and the large Redfin-scraper ecosystem) or train on open datasets (OpenAVMKit, Ames-based models). The
scraping route is **not criminal** after *Van Buren*/*hiQ* but is **reliably a contract breach**, and *hiQ* itself
ended in a permanent injunction plus mandatory deletion of scraped data — which is the outcome that should actually
worry a business building on it.

### Cited Findings — projects
- **HomeHarvest** (MIT, Python ≥3.11): 765 stars, 178 forks, 314 commits; `scrape_property` with `listing_type="sold"`; repo topics include **zillow, redfin, realtor**. Returns `sold_price`, `last_sold_date`, `last_sold_price`, `sold_date` sort, `property_history` (incl. sold events), `tax_history`, `tax_assessed_value`, `price_per_sqft`, `zip_median_rent`, `neighborhood_median_rent`, and buyer-side fields on sold homes (`buyer_agent_*`, `buyer_agent_mls_set`, `buyer_broker_name`, `buyer_office_name`); a **`radius` option searches around a specific address** (i.e. native comp pull) — [github.com/Bunsly/HomeHarvest](https://github.com/Bunsly/HomeHarvest)
- **HomeHarvest contains no terms-of-service disclaimer.** Its docs instead handle blocking: a 403 means "you may be blocked; wait, or use a proxy," and repeated 429s raise `RateLimitError` — [github.com/Bunsly/HomeHarvest](https://github.com/Bunsly/HomeHarvest)
- HomeHarvest sold mode returns sold price, sold date, beds, baths, sqft for a city, ZIP or **address radius**, and supports median sold price and $/sqft computation; one guide reports testing against versions **0.8.18 and 0.9.0** — [homeharvestdata: Sold home prices and comps in Python](https://homeharvestdata.com/sold-home-prices)
- The PyPI listing surfaced in search was **v0.2.7, ~3 years old** — [homeharvest 0.2.7 on PyPI](https://pypi.org/project/homeharvest/0.2.7/)
- **OpenAVMKit** — the most mature open AVM toolkit: Python, **dual-licensed AGPLv3 + commercial**, aimed at assessors/researchers, feature list includes **layered comparable sales models** alongside gradient boosting — [github.com/larsiusprime/openavmkit](https://github.com/larsiusprime/openavmkit); [openavmkit.com](https://www.openavmkit.com/)
- **arv-mcp** — an MCP server that "estimates a home's ARV from scored, gated sold comps and returns the evidence behind the number"; published on PyPI with a Claude install command; outputs a **range from renovated comps**, not a point estimate — [github.com/mariov7757/arv-mcp](https://github.com/mariov7757/arv-mcp)
- **home-value-model** (MIT) — hedonic + gradient boosting on **Ames, Iowa** data, time-split, AVM metrics (PPE10, MdAPE, COD); author states it is "an analysis tool, not an appraisal" — [github.com/chasebuilds/home-value-model](https://github.com/chasebuilds/home-value-model)
- A commercial **Redfin-scraper ecosystem** exists: multiple paid Apify actors for "Redfin Sold Comps," and a ScrapeUnblocker CLI/Python library supporting sold windows from one week to five years — [Apify: Redfin Sold Comps Scraper](https://apify.com/fanndev/redfin-sold-comps-scraper/api/python); [Apify: Redfin Sold Homes Scraper](https://apify.com/swerve/redfin-sold-comps/api/python); [github.com/ScrapeUnblocker/redfin-scraper](https://github.com/ScrapeUnblocker/redfin-scraper)
- AVMs divide into **Comparables-Based AVMs and Hedonic Models** — [Automated valuation model, Wikipedia](https://en.wikipedia.org/wiki/Automated_valuation_model)

### Cited Findings — Redfin terms
- Redfin's Terms of Use, reported **updated September 29, 2025**, prohibit **automated crawling, querying, or database scraping without prior express written permission** — [scrapegraphai: Redfin API Documentation](https://scrapegraphai.com/blog/redfin-api) (**secondary source; Redfin's own ToU could not be fetched**)
- Other sources describe the same restriction, adding bans on **screen scraping, database scraping, commercial use, and manipulation of listing data** — [webscraping.cc: How to Scrape Redfin](https://webscraping.cc/blog/how-to-scrape-redfin/); [iproyal: How to Scrape Redfin](https://iproyal.com/blog/how-to-scrape-redfin/)
- Commentary notes listings on these portals are **MLS-sourced under licensing rules**, and agent details are **personal data** — separate exposure from the contract issue — [kanhasoft: Real Estate Data Scraping legal considerations](https://kanhasoft.com/blog/real-estate-data-scraping-use-cases-tools-legal-considerations/)
- **Redfin Data Center is free but aggregate only:** downloadable housing market data for metros, cities, neighborhoods and ZIPs; datasets include the weekly/monthly Housing Market Tracker; data is subject to revision — [Redfin Data Center](https://redfin.com/news/data-center/); [Redfin Data Center Download Hub](https://www.redfin.com/news/?p=85151). A third-party write-up confirms it provides "aggregate market CSVs, **not property-level listing data**" — [scrapegraphai](https://scrapegraphai.com/blog/redfin-api)

### Cited Findings — case law
- **CFAA (hiQ / Van Buren):** after *Van Buren*, the Ninth Circuit again held that scraping **public** LinkedIn profiles likely does **not** violate the CFAA; commentators read *Van Buren* as making the CFAA a narrow **"gates-up-or-down"** test — [HiQ Labs v. LinkedIn, Wikipedia](https://en.wikipedia.org/wiki/HiQ_Labs_v._LinkedIn); [Legal 500: Ninth Circuit reaffirms narrow CFAA interpretation](https://www.legal500.com/intelligence/united-states/privacy/data-scraping-in-hiq-v-linkedin-the-ninth-circuit-reaffirms-narrow-interpretation-of-cfaa)
- **Contract is where hiQ lost.** In **November 2022** the district court held hiQ had **breached LinkedIn's User Agreement** by scraping and by using fake accounts; the agreement was binding because hiQ accepted it to use the service — [HIQ LABS INC v. LINKEDIN CORPORATION (2022)](https://caselaw.findlaw.com/court/us-dis-crt-n-d-cal/2182242.html)
- **The remedy was severe.** The case settled in **December 2022** with hiQ accepting a judgment, a **permanent injunction against scraping LinkedIn, and an obligation to delete the scraped data** — [HiQ Labs v. LinkedIn, Wikipedia](https://en.wikipedia.org/wiki/HiQ_Labs_v._LinkedIn)
- The Ninth Circuit **left open state-law causes of action** for "victims of data scraping" — [apify blog: hiQ v. LinkedIn](https://blog.apify.com/hiq-v-linkedin/)
- The remaining risk line is **scraping without an account vs scraping after agreeing to terms** — [apiserpent: Is Scraping LinkedIn Legal in 2026](https://apiserpent.com/blog/is-scraping-linkedin-legal-2026)
- Separate exposure from **GDPR/CCPA** for personal data — [urltotext: Is Web Scraping Legal?](https://urltotext.com/blog/is-web-scraping-legal/)
- Contested commentary: one source argues browsewrap ("you implicitly agree by simply visiting") is unenforceable; another says scraping publicly displayed listing data any anonymous visitor can view "is generally defensible under current US case law" — [kanhasoft](https://kanhasoft.com/blog/real-estate-data-scraping-use-cases-tools-legal-considerations/); [webscraping.cc](https://webscraping.cc/blog/how-to-scrape-redfin/). **These are commentary, not holdings.**
- **No court decision applying hiQ/Van Buren to a real estate listing portal was found.**

### Inferences
- The repo's planned `comps/redfin.py` (Redfin scrape) sits squarely in the *hiQ* risk pattern: not a CFAA crime, but a probable breach of Redfin's ToU, and the realistic downside is not damages but **injunction plus forced deletion of the comps corpus** — which for an automated pricing system is an existential, not cosmetic, outcome. It also means the ARV engine's entire evidentiary basis could vanish on a cease-and-desist.
- The scraping risk is **compounded, not isolated**: Redfin's sold records are MLS-derived, so scraping them is arguably an end-run around the MLS licence as well as Redfin's ToU. A third party (the MLS) has an independent interest.
- A meaningful mitigation exists: scraping **without creating an account or clicking through terms** keeps the claim in contested browsewrap territory rather than the clear clickwrap breach that sank hiQ. This is a weak defence, not a safe harbour, and should not be the basis of a business.
- **HomeHarvest's lack of any ToS disclaimer is itself a signal** — the ecosystem treats this as a technical blocking problem (proxies, rate limits) rather than a legal one. Adopting that posture inherits the risk silently.
- `arv-mcp`'s design choice — return a **range plus the evidence**, gated and scored — is the right pattern for this project regardless of data source, because it makes the MAO auditable and degrades gracefully when comp density is thin (relevant for Mountain House / rural San Joaquin).
- **Redfin Data Center is safe and free but useless for comps** — ZIP-level aggregates cannot price an individual house. It is, however, a legitimate free source for a **market-trend adjustment factor** (time-adjusting older comps), which is a real need in an ARV pipeline.

### Gaps
- Redfin's actual current Terms of Use text could not be fetched; the September 29, 2025 update date and clause wording rest on a single secondary source.
- Redfin Data Center's **licence and attribution requirements were not found** in any source, including Redfin's own pages (contact given for data questions: `blog@redfin.com`).
- HomeHarvest's **last commit date / current maintenance status** could not be determined from the repo page, and whether its Redfin path still functions in December 2026 is unverified.
- No real-estate-portal scraping case law found; the legal analysis is by analogy to *hiQ* only.
- No open-source project was found that legitimately licenses MLS sold data — searched and not found, which is itself the finding.

---

## 6. Practitioner reports (BiggerPockets, Reddit) and workarounds

### Takeaway
Practitioners converge on four routes: (1) become an unlicensed assistant under a sponsoring broker — commonly
described but reportedly **against MLS rules in some markets**; (2) pay a paid investor platform (PropStream et al.);
(3) pay an agent per-comp; (4) use Zillow/Redfin sold pages and accept the gaps. Experienced agents in these threads
insist non-MLS sources systematically miss off-MLS sales. All of this is anecdotal.

### Cited Findings
- **Unlicensed assistant route** is the most-cited: described as giving **"read only" access to MLS**, with one member describing a partner who used it to pull his own comparables — [BiggerPockets: How to obtain access to the MLS without a RE license](https://www.biggerpockets.com/forums/311/topics/1140861-how-to-obtain-access-to-the-mls-without-a-re-license); [BiggerPockets: Access to MLS for non-Real Estate Agent](https://www.biggerpockets.com/forums/311/topics/1015440-access-to-mls-for-non-real-estate-agent)
- **Directly contradicted** in the same forum: another member states it **"is against MLS rules to give access to a non-licensed individual"**; access rules vary by MLS — [BiggerPockets: Obtaining access to NW Indiana MLS without a license](https://www.biggerpockets.com/forums/61/topics/747546-obtaining-access-to-nw-indiana-mls-without-a-real-estate-license)
- **Paid tools named by practitioners:** MLS IQ, Propelio, PropHawk, **PropStream**, and Red Bell Real Estate (one member claims Red Bell "pulls from 400+ MLSs nationally") — [BiggerPockets: Comps without the MLS?](https://www.biggerpockets.com/forums/311/topics/68618-comps-without-the-mls); [BiggerPockets: Looking for an easy way to pull comps on previously sold properties](https://www.biggerpockets.com/forums/88/topics/1092024-looking-for-an-easy-way-to-pull-comps-on-previously-sold-properties)
- **Free route with a caveat:** search Zillow for SOLD, but "sold data does not port to all of the sites and not all in several states" — [BiggerPockets: Comps without the MLS?](https://www.biggerpockets.com/forums/311/topics/68618-comps-without-the-mls)
- Some MLSs have **free public access**, varying by state and location — [BiggerPockets](https://www.biggerpockets.com/forums/311/topics/1140861-how-to-obtain-access-to-the-mls-without-a-re-license)
- **Paying an agent to run comps** is a named route, but one investor warns the agent's comps "placed the property at **275k ARV when I had it at 210K**" — [BiggerPockets: Hiring a realtor to run comps](https://www.biggerpockets.com/forums/12/topics/213764-hiring-a-realtor-to-run-comps)
- Portal sold data is **MLS-derived with lag**: "Redfin, Zillow, and Realtor.com pull sold data straight from the MLS, and county records show the actual price a home sold for"; county records are "free, updated monthly to quarterly," while portal sold pages "typically lag the MLS by **30-90 days**" — [PropSeek: MLS comps without a license](https://www.propseek.com/blog/mls-comps-without-a-license-every-legitimate-source-and-where-each-falls-short)
- PropStream-class platforms reported at **"usually $97-$199/month"** — [PropSeek](https://www.propseek.com/blog/mls-comps-without-a-license-every-legitimate-source-and-where-each-falls-short)
- **MLS assistant access under a broker** is described as a legitimate non-license route, but it "depends on a broker agreeing to sponsor you, so it's not a self-serve workaround" — [PropSeek](https://www.propseek.com/blog/mls-comps-without-a-license-every-legitimate-source-and-where-each-falls-short)
- **Method advice:** triangulate across sources rather than trust one feed, and note whether a sold property was updated or distressed, "because an aggregator will not flag that distinction for you" — [PropSeek](https://www.propseek.com/blog/mls-comps-without-a-license-every-legitimate-source-and-where-each-falls-short)
- **Licensure line is compensation-based:** looking up comps for yourself is generally fine; the licensing issue arises when you do real estate work **for others for compensation** — "The main feature of the requirement for having a license to perform those activities is the work done 'for compensation'" — [Real estate agent, Wikipedia](https://en.wikipedia.org/wiki/Real_estate_agent); California DRE enforcement decisions illustrate penalties for unlicensed solicitation/handling of transactions for compensation — [CA DRE hearing file H05506SAC](https://www2.dre.ca.gov/hearingfiles/H05506SAC_P.pdf); [CA DRE hearing file H06089SAC](https://www2.dre.ca.gov/hearingfiles/H06089SAC_140224_P.pdf)
- **Clerical carve-out exists in the rules:** clerical users doing only administrative work under a participant's direct supervision **do not need a real estate or appraiser license**, but must join through their employing participant/subscriber — [Santa Ynez Valley AOR MLS Rules, rev. January 2026](https://www.syvaor.com/uploads/4/9/6/9/49690945/mls_rules___regulations_-_revised_january_2026_approved.pdf)

### Inferences
- The clerical/unlicensed-assistant carve-out is **real in the rulebooks** (confirmed in the Santa Ynez Valley 2026 rules) but is scoped to *administrative work under direct supervision of a participant*. Using that access to feed an independent automated valuation system owned by the assistant is outside the carve-out's purpose and is the kind of use that gets credentials revoked. It is a route that works socially and fails on audit.
- Because a principal buying houses for its own account is buying **for itself, not for compensation from others**, the DRE licensure trigger is largely absent for this business model — but **MLS access eligibility is a separate, contractual gate** that MetroList sets independently of DRE law. "I don't need a license to buy houses" is true and irrelevant to getting a feed.
- The practitioner consensus and the vendor data converge on the same uncomfortable answer: for an *automated* system, there is no cheap legitimate API. The cheap routes (assistant access, paying an agent, portal browsing) are all **manual**, and the automatable routes (ATTOM, PropMix, licensed MLS feed) all cost $400–$500+/month or require licensure.
- The "aggregator will not flag distressed/updated condition" warning is the most actionable practitioner insight for this codebase: an ARV from unadjusted sold comps will be biased because the comp set mixes renovated and distressed sales. `arv-mcp`'s "scored, gated comps" and OpenAVMKit's "layered comparable sales models" are the two open-source patterns that address this.

### Gaps
- **No San Joaquin County / Stockton-specific practitioner threads were found.** All forum evidence is from other markets (Colorado, NW Indiana) or generic.
- No Reddit thread (r/realestateinvesting, r/realtors) was directly retrievable; search returned guides about Reddit topics rather than the threads themselves. Practitioner evidence is therefore **BiggerPockets-weighted**.
- Whether MetroList specifically permits unlicensed-assistant/clerical MLS access, and on what terms, is unconfirmed (MetroList rulebook not fetchable).
- Red Bell Real Estate's "400+ MLSs" claim is a single anonymous forum assertion and was not verified.

---

## 7. Cheapest legitimate route — unlicensed operator vs licensed operator

### Takeaway
**Unlicensed:** no legitimate automated MLS path exists; the cheapest legitimate automated route is a deed-derived
commercial API (ATTOM published floor **$500/mo**, PropMix ~**$495/mo** per third-party), with free county records +
DTT arithmetic as the genuinely zero-cost but low-fidelity fallback and Redfin Data Center for trend adjustment.
**Licensed:** a DRE salesperson license plus MetroList participation runs roughly **$1,100–$1,750/year in recurring
dues/MLS fees** (~$90–$145/mo) plus one-time licensing costs, which is **3–5× cheaper than ATTOM** and yields
higher-fidelity, faster data — but brings MLS rules (12.13/12.15.5, retention, no-AI-training, per-client valuation
scope) and brokerage affiliation onto the project.

### Cited Findings — the unlicensed route
- Deed-derived sold price requires **no real estate license** and is commercially available: ATTOM **Basic from $500/month** (Premium, incl. transaction data, quote-based) — [ATTOM Property Data API Pricing](https://www.attomdata.com/solutions/delivery/property-data-api/pricing/); PropMix reported at **$495/mo + $30/1,000 addresses**, with a free 50-call plan — [proptechusa.ai](https://www.proptechusa.ai/editorial/data-api-honest-comparison)
- County records are **free** but lag **monthly to quarterly** and carry **no price field** — price must be derived from DTT at **$1.10/$1,000** — [PropSeek](https://www.propseek.com/blog/mls-comps-without-a-license-every-legitimate-source-and-where-each-falls-short); [UC Berkeley Multimedia Report](https://multimedia.report/tutorials/recorders-office/); [Placer County FAQ](https://www.placer.ca.gov/Faq.aspx?QID=343)
- San Joaquin County per-item fees are nominal (**$3** per screen/map copy, **$60** full parcel-map CD; recorder copies **$1–$3/page**) — [SJC Assessor Parcel Maps](https://www.sjgov.org/department/assessor/property-information/homeowners/parcel-maps); [SJC Recorded Copy Fees](https://www.sjgov.org/department/assessor/recorder-county-clerk-information/recorder/fees)
- Propwire's comps are reported **free**; PropStream ~**$99/mo** base (comps possibly +$69/mo) — but both are UI/consumer tools blending MLS data, not APIs — [goliathdata](https://goliathdata.com/propstream-vs-propwire-comparison-2026); [realestateskills: PropStream Review](https://www.realestateskills.com/blog/propstream); [dealrun](https://dealrun.ai/compare/propstream-vs-propwire)
- Redfin Data Center is **free** but aggregate-only (metro/city/neighborhood/ZIP) — [Redfin Data Center](https://redfin.com/news/data-center/)
- **CRMLS §12.13** permits non-participants to **purchase or lease** sold/comparable information and statistical reports — but "for the exclusive use of **AOR/MLS members** and related individuals in the real estate business" — [2026 CRMLS Rules and Policies](https://irp.cdn-website.com/425b69ab/files/uploaded/2026_CRMLS_Rules_And_Policies_rev-1.pdf)
- A parallel provision in the Santa Ynez Valley rules extends this to appraisers who are **not** participants: they are "entitled to receive, by purchase or lease, all information other than current listing information," which covers **"sold" information** — [Santa Ynez Valley AOR MLS Rules, rev. January 2026](https://www.syvaor.com/uploads/4/9/6/9/49690945/mls_rules___regulations_-_revised_january_2026_approved.pdf)

### Cited Findings — the licensed route
- **MetroList eligibility:** "any California licensed real estate **broker, agent, or appraiser** may submit an application to become a participant or subscriber in MetroList Services, Inc." — per MetroList site, via [IDX Broker MetroList vendor page](https://www.idxbroker.com/mls/metrolist-sacramento-metrolist)
- **Recurring cost stack:** NAR **$156/yr + $45 special assessment = $201**; C.A.R. **$342/yr (2026)**; local association **$200–$500** (one board cited at ~$187); MLS access **$480–$650/yr** per one source, **~$495/yr** for CRMLS per Orange County REALTORS®, with other sources giving $150–$300 or $400–$800 — total roughly **$1,100–$1,750/year** — [jamilacademy: What It Costs to Be a Realtor 2026](https://www.jamilacademy.com/blog/what-it-costs-to-be-a-realtor); [OC REALTORS membership](https://www.ocrealtors.org/Membership/REALTOR); [premiercourses: CA agent total cost breakdown 2026](https://premiercourses.co/blogs/california-real-estate-licensing-resources/california-real-estate-agent-total-cost-breakdown-license-to-first-year-2026)
- **One-time DRE fees conflict:** one source says DRE collects **$499** in fixed fees for a salesperson license effective July 1, 2024; another lists the license fee at **$245 for four years** — [askboudin: CA license cost breakdown](https://askboudin.com/blog/california-real-estate-license-cost-breakdown); [usrealtytraining: CA license cost](https://www.usrealtytraining.com/blogs/real-estate-license-cost-california). Course costs are additional — [colibrirealestate: CA license cost 2026](https://www.colibrirealestate.com/real-estate/california/cost/)
- **MetroList feed fees (third-party, conflicting):** OSI IDX says MetroList IDX feed **$25/month**; IDX Broker lists **$35 setup + $15/month** data management; an undated FAQ says MetroList charges **$25 setup + $10/month**; Pipeline ROI lists a **$11.00** pass-through as of **February 18, 2024** — [osiidx: MetroList IDX](https://osiidx.com/mls-idx-sacramento-mls-metrolist/); [IDX Broker MetroList](https://www.idxbroker.com/mls/metrolist-sacramento-metrolist); [Denver IDX FAQ](https://denveridx.org/faq.shtml); [Pipeline ROI IDX pass-thru fees](https://www.pipelineroi.com/idx-pass-thru-fees/)
- **MetroList agreements:** a vendor must complete the **MetroList IDX Technical Partner Agreement**, and the broker must complete the **IDX Data Access Agreement** and return it to MetroList — [Denver IDX FAQ](https://denveridx.org/faq.shtml) (undated; verify)
- **Appraiser alternative to a salesperson license:** California MLS rulebooks define an **Appraiser Participant** by a valid certification/license from the **Bureau of Real Estate Appraisers (BREA)**; NAR states MLS participation is open to "individuals licensed or certified as appraisers, **with or without** broker or agent licensure," with access to **active, sold, expired and withdrawn** listings — [California Desert AOR MLS Rules](https://cdaronline.org/wp-content/uploads/2020/05/CDAR_MLS_Rules_and_Regulations.pdf); [NAR: Benefits for Appraiser Members](https://www.nar.realtor/appraisal-valuation/benefits-for-appraiser-members)
- A dual licensee (broker license **and** appraiser certification) **must join as a Broker Participant** to act as a listing or buyer broker — [California Model MLS Rules](https://icaor.com/wp-content/uploads/2024/08/California-Model-MLS-Rules-5-23-24-redline.pdf)
- **CRMLS brokers get two Trestle data feeds at no charge** — [CRMLS IDX Resources](https://go.crmls.org/idx-resources/)
- **SimplyRETS** can wrap the licensed feed for **$99/mo Premium** (closed-status data) + **$99 one-time connection fee**, on top of MLS fees — [cresoftware: SimplyRETS Review 2026](https://cresoftware.tech/products/simplyrets/)

### Inferences
- **Cheapest legitimate automated route, NOT licensed:** county recorder bulk/index data + DTT-derived prices (near-free) for the backbone, with **Redfin Data Center** (free) for market-trend time adjustment, and ATTOM or PropMix (~$500/mo) layered in only if DTT fidelity proves insufficient. This is legally the safest configuration in the whole report — pure public record, no MLS licence, no ToS breach, no retention obligation, fully redistributable. Its weakness is accuracy on exactly the distressed transactions this business targets.
- **Cheapest legitimate automated route, licensed:** get a **DRE salesperson license**, hang it with a MetroList-participating broker, and take the broker-sponsored data feed. At ~$1,100–$1,750/yr recurring (~$90–$145/mo) plus feed fees of roughly $10–$35/mo, this undercuts ATTOM's $500/mo by a factor of 3–5 while delivering better data (true MLS sold price, condition/remarks fields, same-day currency instead of 30–90 day lag). **This is almost certainly the correct answer for this project.**
- **A genuinely underrated third option: the BREA appraiser credential.** NAR confirms MLS participation is open to appraisers *with or without* broker/agent licensure, with access to sold records. For an operator who wants MLS sold data but does **not** want brokerage affiliation, agency duties, or a sponsoring broker's control over their data feed, an appraiser license is a cleaner fit than a salesperson license — and it aligns with what the business actually does (valuation), not with what a salesperson license authorizes (representing others).
- **CRMLS §12.13 / the Santa Ynez non-participant provision is the sleeper finding.** It means sold and comparable data can be *purchased* without MLS participation — but the "AOR/MLS members … in the real estate business" qualifier means the cheapest version of this still requires **association membership**, which requires a DRE or BREA credential. So §12.13 lowers the bar from *MLS participation* to *association membership*, not to zero. Worth asking MetroList directly what its equivalent provision costs.
- **Rule 12.15.5's "particular property for a particular client" scope is an architectural constraint, not a footnote.** Under a licensed MLS feed, the defensible design is: pull comps **on demand, per subject property, per live lead**, compute ARV/MAO, persist the *derived integers* and a minimal evidence trail — and **not** maintain a standing county-wide `comps` warehouse. That directly affects the `comps` table design in this repo.
- **Do not mix sources into one table without provenance.** Given that MLS-derived, Propwire-derived, scraped and public-record comps carry four different sets of rights, the `comps` table needs a `source` and `license_tier` column so that display and retention logic can be enforced per row. Without it, one MLS-licensed row contaminates the legal status of the whole dataset.

### Gaps
- **MetroList's actual participant/subscriber fee schedule and data-feed pricing were not obtainable** from any official source; all MetroList figures here are third-party and conflicting ($10–$25/mo, $25–$35 setup, $11 pass-through).
- Whether MetroList offers a **non-display / AVM / BBO feed class**, and whether it will license one to a broker whose business is buying for its own account rather than brokerage, is unconfirmed.
- The one-time DRE licensing cost is unresolved ($499 vs $245/4yr); the DRE's own fee page was not reachable.
- **BREA appraiser licensing cost, trainee requirements and time-to-credential were not researched** — this is a real gap given that the appraiser route is identified above as potentially the best fit.
- Whether MetroList has an equivalent of CRMLS §12.13 (non-participant purchase of sold data), and at what price, is unknown.
- No source was found stating whether any MLS, gateway, or aggregator will knowingly license sold data to power an **automated outbound-calling acquisition system** — a use case that may be separately restricted under the MLS's own rules on lead generation and solicitation.

---

## Appendix: Fetch failures (for re-running once network is opened)

These primary documents are the highest-value unretrieved sources, in priority order:

1. `https://prospector.metrolist.net/documents/mls_rules/MLS_Rules.pdf` — **MetroList MLS Rules, effective June 1, 2026**. The governing rulebook for this county.
2. `https://irp.cdn-website.com/425b69ab/files/uploaded/2026_CRMLS_Rules_And_Policies_rev-1.pdf` — 2026 CRMLS Rules (for §12.13, §12.15.5 exact text).
3. `https://www.sjgov.org/department/assessor/property-information/homeowners/parcel-maps` → the linked **Assessor's Data File Fees Schedule** (bulk data pricing).
4. `https://www.attomdata.com/solutions/delivery/property-data-api/pricing/` — confirm whether $500/mo Basic includes deed sale price.
5. `https://go.crmls.org/idx-resources/` — current CRMLS fees (indexed copy is ~6.5 years old).
6. `https://simplyrets.com/pricing` — confirm closed-status data is Premium-tier.
7. Redfin Terms of Use (current) and Redfin Data Center licence/attribution terms.
8. `https://www.propseek.com/blog/mls-comps-without-a-license-...` and `https://www.realestateskills.com/blog/mls-access-california` — practitioner cost detail.
