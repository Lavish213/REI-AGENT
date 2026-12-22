# REI Four-Repository Forensic Audit — Ledger (2026-12-21)

Branch: `audit/four-repo-forensic-20261221` in REI-AGENT (docs only; no production code touched).
Machine-readable companions: `findings.json`, `verification.json`, `state.json`.
Resume instructions: `RESUME.md`.

## Scope note — master prompt not available

The user referenced an attached "REI Four-Repository Ultimate Forensic Audit Master Prompt".
**No such file was present in the session** (working dir empty; filesystem search and repo grep for
"ultimate forensic", "four-repository", "master prompt" found nothing matching). The audit follows the
phases stated in the user's message (Phase 0 inventory → verification of repos, branches, runtime config,
integrations, contracts, tests, evidence) and the structure of prior in-repo audits. If the prompt is
re-attached, reconcile its phase list against `state.json.phases`.

## Phase 0 — Inventory (VERIFIED 2026-12-21)

| Repo | Default branch | HEAD | HEAD date | Tracked files | Branches |
|---|---|---|---|---|---|
| Lavish213/Sophia-Agent | `main` | `6d95844` | 2026-10-13 | 181 | 2 |
| Lavish213/REI-AGENT | `master` | `7fd2444` | 2026-12-19 | 514 | 34 |
| Lavish213/Bob-Intelligence- | `master` | `be5b233` | 2026-10-22 | 88 | 10 |
| Lavish213/The-Dashboard | **`phase6-transcript-runtime`** (not main/master) | `fda4b44` | 2026-12-18 | 1208 | 24 |

### Unmerged work (commits on branch not in default; history fetched depth 400)

| Repo | Branch | Ahead | Behind | Last commit | Note |
|---|---|---|---|---|---|
| Bob | `claude/project-visibility-8cah98` | **16** | 0 | 2026-11-08 | Holds `20261108_bob_opportunity_overview.sql`, `scoring/opportunity.py`, `rehab/*`, `valuation/finance.py`, cohort builder. **REI and Dashboard already merged their halves (F-001).** |
| REI | `fix/signalwire-sha256-webhooks` | 26 | 97 | 2026-12-17 | Webhook signature work unmerged — needs diff review (NEXT) |
| REI | `fix/sophia-live-output-safeguards` | 3 | 129 | 2026-11-07 | Live-output safety unmerged — needs diff review (NEXT) |
| REI | `repair/scout-scheduler-isolation-20261024` | 3 | 143 | 2026-10-24 | needs review |
| Dashboard | `repair/login-rate-limit-20261024` | 8 | 26 | 2026-10-25 | Security fix unmerged — needs review |
| Dashboard | `security/zod4-lockfile-upgrade-20261025` | 6 | 26 | 2026-10-25 | Dependency security unmerged — needs review |
| Dashboard | `audit/remaining-gaps-20261014` | 4 | 60 | 2026-10-14 | Audit docs unmerged |
| Sophia | `repair/system-reliability` | 0 | 1 | — | merged |

All other branches are fully merged (ahead=0).

### Existing audit materials found (read before repeating work)

- REI root: `THREE_REPO_AUDIT.md` (2026-11-07; graded Bob A−, Dashboard B+, REI C−; findings 82/83/84),
  `HANDOVER_20261108.md`, `SESSION_LOG_20261201.md` (auth defect on `/api/bob/insights` fixed; 59 undocumented env vars;
  `bob_opportunity_overview` not live), `PLAN_20261202.md` (phased plan; owner decisions 0.1–0.5), `AUDIT_AND_GRADE.md`,
  `PROJECT_GRADE.md`, `SECOND_AUDIT_VERIFICATION.md`, `EMERGENCY_CONTAINMENT.md`, `TCPA_ARTIFICIAL_VOICE_FINDING.md`, 17 `SOPHIA_*.md` specs.
- REI `docs/system-audit/`: `MASTER-ISSUES.md` (SYS-01..SYS-34, Oct 13–14), `VERIFICATION.md`, `ARCHITECTURE.md` (four-repo), file-map.
- REI `docs/VOICE-AUDIT-LEDGER.md` + `VOICE-AUDIT-FINDINGS.json`, `docs/FORENSIC-LOCKDOWN.md`, `docs/BOB-RECOVERY-REAUDIT.md`.
- Bob `docs/BOB-AUDIT.md`, `BOB-FINDINGS.{md,json}` (51-finding ledger), `SAN-JOAQUIN-SOURCE-AUDIT-20261014.json`.
- Dashboard `docs/FORENSIC-GAPS-20261014.{md,json}`, `docs/SYSTEM-AUDIT.md`, `docs/visual-audit/*`, `docs/runtime/*`.
- Sophia `docs/test-evidence/system-audit/sophia-recovered-tests.txt`.

Prior audits are treated as **claims to re-verify**, not facts. Status of each re-check is in `verification.json`.

## Runtime configuration — live Supabase (READ-ONLY metadata queries only)

Projects visible: `rei-agent` (`wklzcpmftcxftslsydtj`, ACTIVE), `Bob` (`ryfgdxfoxryxhfwzdbgr`, ACTIVE), `Crave` (INACTIVE, out of scope).

- `rei-agent`: 30 recorded migrations. Bob RPCs present: `bob_accept_brief_event, bob_accept_call_facts, bob_claim_brief_jobs,
  bob_claim_events, bob_complete_brief_job, bob_fail_brief_job, bob_finish_event, bob_integration_health, bob_record_call_facts,
  bob_report_worker_run, bob_source_snapshot`. **`bob_opportunity_overview` ABSENT** (re-confirms SESSION_LOG §8, still true 20 days later).
- Repo migrations `20261014_bob_valuation_inputs`, `20261215_property_coordinates`, `20261217_arv_basis`, `20261218_property_sources`,
  `20261219_score_reasons`, `20261220_assessor_signals` are **not in the migration history**, but every column/table they create
  **exists live** (applied out-of-band, e.g. `master_property_columns_catchup`). → F-004 migration-history drift.
- Security advisor: 25 tables RLS-enabled with no policy (service-role only — acceptable if intentional), `btree_gist` in public,
  **`realtyapi_calls_hard_ceiling()` and `rentcast_calls_hard_ceiling()` are SECURITY DEFINER and executable by `anon` and
  `authenticated` via PostgREST** (F-005).
- Approx live row counts: properties ~421, leads ~254, calls ~33, transcript_chunks ~104, bob_decisions ~760, bob_outbox ~798.
- `Bob` project: `list_migrations` fails `PAM authentication failed for user "postgres"` — same failure SESSION_LOG §8 saw on 2026-12-01 (B-002).

## Findings (summary; full records in findings.json — table generated)

| ID | Sev | Status | Title |
|---|---|---|---|
| F-001 | high | verified | Bob opportunity-overview producer unmerged while consumers are merged and RPC is absent live |
| F-002 | medium | verified | Cross-repo contract CI pins stale commits |
| F-003 | medium | verified | Default branch is phase6-transcript-runtime |
| F-004 | medium | verified | Live migration history diverges from repo migrations |
| F-005 | low | verified | SECURITY DEFINER budget-ceiling functions executable by anon/authenticated |
| F-006 | info | refuted | Security/safety fixes on unmerged branches |
| F-007 | critical | fix-prepared | Sophia-Agent dependencies are completely unpinned; current pipecat breaks voice pipeline assembly |
| F-008 | low | verified | REI unit test performs live network lookups |
| F-009 | low | verified | Fabricated surname/job title persist in owner prompt and health payload (open since SESSION_LOG 2026-12-01 item 4) |
| F-010 | low | verified | Inconsistent CALLING_HOURS_START defaults (8 vs 9) |
| F-011 | high | verified | Both Next.js frontends (Next 16.4.2) now refuse to production-build: published security advisories |
| F-012 | high | fix-prepared | Sophia-Agent is a second, separately-persisted voice runtime whose database could not be located |
| F-013 | low | verified | Deployment-relevant env vars still undocumented |

## Verification of prior claims and test runs (generated from verification.json)

| ID | Claim | Result |
|---|---|---|
| V-001 | bob_opportunity_overview absent in live rei-agent DB (SESSION_LOG 2026-12-01 §8) | CONFIRMED still absent |
| V-002 | Bob project DB auth failing (SESSION_LOG §8) | CONFIRMED: PAM authentication failed for user postgres |
| V-003 | Three PRs (Bob#9, Dashboard#22, REI#29) unmerged (SESSION_LOG §1) | PARTLY SUPERSEDED: REI#29 and Dashboard#22 merged (branches 0 ahead); Bob#9 branch still 16 ahead -> unmerged |
| V-004 | THREE_REPO_AUDIT #82: REI call_brief_loader reads ready_for_call/expires_at/blocked_reasons/schema_version 0 times | REFUTED: _valid_brief checks schema_version=='2.0', ready_for_call is False (rejects True as forged authority), created<=now<expires, ttl<=168h, blocked_reasons; present since c792b14 (2026-10-11), i.e. before the Nov 7 audit. Suppression reason sets bob_suppression_flagged which injects a hard SUPPRESSION ON RECORD instruction (context_tracker.py:381) |
| V-005 | #83 missing_box enum divergence | RESOLVED: loader accepts union {right_person, property_confirmed, identity, occupancy, condition, timeline, motivation, next_step, none} |
| V-006 | #9.16 priority_callback read by 0 files | RESOLVED: backend/lib/db.py:562 orders outbound queue by priority_callback desc |
| V-007 | #9.23 unbounded queries | STILL OPEN (heuristic): 221 .table( vs 78 .limit( in backend |
| V-008 | /api/bob/insights missing from source-secret allowlist (SESSION_LOG §2) | FIXED on master |
| V-009 | 'Feel free to text me anytime!' in drip.py (PLAN 1.1) | FIXED: no occurrences |
| V-010 | AGENT_NAME documented but unread | FIXED: AGENTS.md now documents AGENT_FULL_NAME and notes AGENT_NAME is unread |
| V-011 | Bob suite 3,455 passed (THREE_REPO_AUDIT) | REPRODUCED: 3455 passed, 17 skipped, 0 failed (evidence/bob-pytest.txt) |
| V-012 | Dashboard backend 1299 passed (SESSION_LOG §3) | REPRODUCED: 1299 passed, 0 failed; ruff clean; schema roundtrip 44 tables/46 enums; alembic head 001_enum_additions. Note PG16 locally vs PG17 in CI |
| V-013 | REI suite cannot run (pipecat missing) / 59 failures | SUPERSEDED: 4868 passed, 2 skipped, 0 failed on master 7fd2444 (evidence/rei-pytest.txt) |
| V-014 | Sophia offline suite 450 passed (VERIFICATION.md) | Fresh resolve: 447 passed 3 failed (F-007); with pipecat 1.12.0: 450 passed |
| V-015 | Cross-repo contract scripts pass | PASS at current heads (not just stale pins) |

## Blockers

- B-001: Master prompt file not provided in session (see scope note).
- B-002: Bob Supabase project rejects management-API DB auth (PAM failure); cannot verify Bob project schema.
- B-003: `gh` token invalid (GH_TOKEN rejected); PR/CI-run status must use anonymous api.github.com (60 req/h) or remain unverified.
- B-004: Session worker restarted three times; files persisted after each step.

## Next actions (exact)

See `state.json.next_actions` (ordered) and `SYNTHESIS.md`.
