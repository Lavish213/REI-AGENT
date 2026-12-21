# Synthesis — four-repository audit, 2026-12-21

Measured at: Sophia-Agent `6d95844` (main), REI-AGENT `7fd2444` (master), Bob-Intelligence- `be5b233` (master) plus PR #9 branch `98fc872`,
The-Dashboard `fda4b44` (default branch `phase6-transcript-runtime`). Every number below was executed or queried in this session;
evidence files are in `evidence/`, the claim-by-claim record is in `verification.json`.

## What runs and passes (executed here)

| Suite | Result |
|---|---|
| Bob master pytest | 3455 passed, 17 skipped, 0 failed |
| Bob PR #9 branch pytest | 3735 passed, 17 skipped, 0 failed; SQL contract checks pass |
| REI master pytest (hashed deps, pipecat 1.12.0) | **4868 passed, 2 skipped, 0 failed** |
| REI Node DB / cross-repo contracts (13 scripts) | all pass, against Bob master and Bob PR #9 |
| Dashboard backend pytest (local PG16 + Redis) | 1299 passed, 0 failed; ruff clean; schema roundtrip 44 tables / 46 enums; alembic at head |
| Dashboard cross-repo scripts at **current** REI/Bob heads | outbox restart/recovery PASS; project connections PASS |
| Dashboard frontend typecheck / lint / tests | pass |
| Dashboard frontend **build** | **FAIL** (F-011) |
| REI embedded dashboard **build** | **FAIL** (F-011) |
| Sophia-Agent pytest, fresh dependency resolve | 447 passed, **3 failed** (F-007) |
| Sophia-Agent pytest, pipecat pinned 1.12.0 | 450 passed |

## What is actually wrong, in priority order

1. **F-011 (high)** — Both Next.js frontends pin `next` 16.4.2, which now has 7 published advisories, and its build refuses to run.
   The last green CI runs (Dec 18/19) predate this; the next CI run or redeploy of either dashboard will fail.
2. **F-007 (high)** — Sophia-Agent has no pinned dependencies; today's pipecat (1.19.0) breaks call-pipeline construction in both the
   smart-turn and fallback paths. A redeploy produces a runtime that cannot set up a call. Pinning 1.12.0 restores 450/450.
3. **F-001 (high)** — The Bob → REI → Dashboard insights chain is merged on two sides and unmerged on the producer side. The RPC is
   still absent live (as on Dec 1). Merging Bob PR #9 is now **verified contract-safe** (V-018). This is an owner action plus one idempotent migration.
4. **F-012 (medium)** — Sophia-Agent is a second voice runtime with its own schema that is not in the live REI database; its database
   could not be found (the Bob Supabase project rejects authentication). Whether it is deployed is unknown, and that is the risk.
5. **F-002 (medium)** — Cross-repo CI pins are stale (REI pinned 144 commits back). Current heads were verified compatible here, so this is a coverage gap, not a break.
6. **F-004 (medium)** — Live migration history and repo migrations diverge both ways (6 repo files unrecorded although applied; 4 live-only migrations, including RLS/revoke hardening, absent from the repo).
7. Low: F-005 (trigger functions flagged by advisor; no practical exposure), F-008 (REI unit test hits realtor.com), F-009 ("Sophia Reyes" in owner prompt/health), F-010 (calling-hours default 8 vs 9), F-013 (undocumented env vars incl. `BUSINESS_POSTAL_ADDRESS`).

## Corrections to earlier audits

- **THREE_REPO_AUDIT finding 82 was wrong when written.** REI's loader has validated `schema_version`, `ready_for_call` (rejects `True` as forged authority),
  `created_at`/`expires_at` with a 168 h cap and `blocked_reasons` since `c792b14` (2026-10-11). Suppression in `blocked_reasons` injects a hard stop instruction.
- Finding 83 (enum divergence) is resolved: the loader accepts both vocabularies.
- 9.16 (`priority_callback` unread) is resolved: it orders the outbound queue.
- "REI suite cannot run" is superseded: 4868 pass with the hashed requirements installed.
- F-006 "stranded security fixes" is refuted: every unmerged REI/Dashboard branch is already content-merged. REI `fix/signalwire-sha256-webhooks`
  is really a staging-deploy branch, and its tree is about 17k lines older than master. Confirm what Railway staging deploys from.

## Grades (evidence-bound; not production readiness)

| Repo | Grade | Basis |
|---|---|---|
| Bob-Intelligence- | **A−** (unchanged) | 3455/3735 pass, exact-oracle tests, fail-closed config; held back only by PR #9 sitting unmerged while consumers depend on it |
| The-Dashboard | **B** (from B+) | Backend 1299/1299, schema roundtrip, cross-repo scripts pass at current heads; frontend cannot build today (F-011) |
| REI-AGENT | **B−** (from C−) | 4868/4868, 13 DB/contract scripts pass, prior defects 82/83/9.16 closed; embedded dashboard build broken (F-011), migration drift (F-004), 221 `.table(` vs 78 `.limit(` |
| Sophia-Agent | **D+** | Code is tested (450 when pinned) but unpinned and broken on fresh install, no CI since Oct 13, deployment and database unknown |

None of these grades certify production readiness. Real-phone, provider-outage, TCPA/legal and licensed-data gates (PLAN_20261202 Phase 0) remain open and were not tested here.

## Not done in this session (explicit)

- Master prompt file was never provided (B-001); phases were inferred from the user's message.
- No per-route authentication sweep of REI's 104 routes or Dashboard RBAC re-audit.
- MASTER-ISSUES SYS-13..SYS-20 (Sophia-Agent) not individually re-verified.
- Bob Supabase project not inspectable (B-002); `gh` token invalid (B-003), so CI was read through the anonymous API.
- Dashboard tests ran on PostgreSQL 16 locally; CI uses 17.
- No production code changed, no migration applied, no message or call sent. The `next upgrade --agent=security` command suggested by the build output was deliberately not run.
