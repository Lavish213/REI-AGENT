# Session Log — 2026-12-01

Wiring verification, CI repair, and a production-blocking auth defect found and
fixed. Written at the point where all three pull requests are green and the
remaining work is owner decisions plus external data procurement.

## 1. State at close

| PR | Repo | Head | CI |
| --- | --- | --- | --- |
| [#9](https://github.com/Lavish213/bob-intelligence-/pull/9) | Bob-Intelligence- | `98fc872` | regression, valuation-research — green |
| [#22](https://github.com/Lavish213/The-Dashboard/pull/22) | The-Dashboard | `808583d` | backend, frontend, production-config — green |
| [#29](https://github.com/Lavish213/REI-AGENT/pull/29) | REI-AGENT | `4610b00` | local-integration — green |

All three report `mergeable_state=clean`. None is merged.

## 2. The auth defect — the important finding

`/api/bob/insights` was absent from the source-command-secret branch of
`OperatorAuthentication` in `backend/api/security.py`, so it fell through to the
operator Bearer-token branch. The dashboard reaches that endpoint through
`source_request`, which sends only `X-Source-Command-Secret` and no
`Authorization` header.

Proven by booting the real app and sending exactly what the dashboard sends:

```
exactly what the dashboard sends  -> 401 Operator authentication required
no credentials at all             -> 401 Operator authentication required
```

The dashboard converts that 401 into a 503, so the Bob insights panel would have
reported evidence permanently unavailable, with nothing in the logs pointing at a
wiring fault.

Why no test caught it: the existing coverage in
`tests/test_bob_insights_endpoint.py` calls `db.bob_opportunity_overview`
directly or inspects the route's source text with `inspect.getsource`. Neither
`tests/test_security.py` nor `tests/test_project_connections.py` referenced the
path at all. The cross-repo script built for exactly this class of fault,
`verify_project_connections.py`, exercises only `/api/operations/integration`,
which was already allowlisted.

Fixed in `4610b00`: the path was added to the allowlist, and five tests now drive
real HTTP through the middleware. Reverting the one-line change fails two of
them, so it cannot regress silently.

After the fix:

```
exactly what the dashboard sends  -> 200
no credentials at all             -> 401 Source service authentication required
```

## 3. Dashboard CI — pre-existing dependency drift

Three tests covering atomic Redis Lua scripts failed with
`AttributeError: 'method_descriptor' object has no attribute '__closure__'`:

- `tests/test_forensic_lockdown.py::test_refresh_replay_and_session_revocation`
- `tests/test_instantdm_rate_limit_boundary.py::test_webhook_budget_is_atomic_under_concurrency_and_expires`
- `tests_safety/test_forensic_lockdown.py::test_auth_limit_is_shared_atomic_and_fails_closed`

Cause: `backend/requirements-dev.txt` pinned `fakeredis[lua]==2.39.0` while
`lupa`, pulled in transitively by the `[lua]` extra, was left at `lupa>=2.1`. CI
resolved lupa 2.8, which is incompatible with that fakeredis version.

Established as pre-existing by cloning the dashboard at the PR base commit
`dc2b54d19a90fdf9d42fc04d775ba3719458d42f`, installing the versions CI resolved,
and reproducing all three failures there. The base branch's last green run
predated lupa 2.8.

Both candidate fixes were tested rather than assumed:

| Combination | Result |
| --- | --- |
| `fakeredis==2.39.0` + `lupa==2.7` | still fails |
| `fakeredis==2.41.0` + `lupa==2.8` | passes |

So pinning lupa downward does not fix it. Landed as `808583d`:
`fakeredis[lua]==2.41.0` plus an explicit `lupa==2.8` so the transitive extra
cannot reintroduce the break. Both packages are test-only — neither appears in
`requirements.txt` nor is imported outside the test suites.

Because the job had been dying at the `pytest` step, its last four steps had
never run on the branch. All were verified locally against the workflow's pinned
contract checkouts (`_rei-contract` at `5b6a2f5e`, `_bob-contract` at
`7d265ab`): ruff clean, 1299 passed / 0 failed, schema roundtrip verified 44
tables and 46 enums, `alembic current` at head, and both contract scripts passed.

## 4. Cross-repo wiring — verified, not assumed

The chain was traced mechanically rather than from notes:

```
Bob bob_opportunity_overview (SQL RPC)
  -> REI db.bob_opportunity_overview()      schema/authority validation
  -> REI GET /api/bob/insights
  -> dashboard source_request
  -> dashboard GET /insights                field whitelist, 503 on authority
  -> frontend BobInsights.tsx
```

All 38 fields whitelisted by the dashboard exist in Bob's RPC. All 42 frontend
interface fields are served by the route. Zero drift at any definition point.

## 5. Environment configuration audit

The backend reads 76 distinct environment variables. AGENTS.md documents 18.
**59 are read but undocumented**, including ones whose absence breaks the system
silently:

- `PUBLIC_URL` and `SIGNALWIRE_SIGNING_KEY` — without them every voice webhook
  returns 403, because signature validation builds the signed URL from
  `PUBLIC_URL`
- `TENANT_ID` — 7 files, all database scoping
- `SOURCE_COMMAND_SECRET` — dashboard-to-REI authentication, both sides
- `REI_COMMAND_URL` — dashboard side
- `KARPATHYS_URL`, `KARPATHYS_WEBHOOK_SECRET` — REI-to-dashboard events
- `OPERATOR_API_TOKEN`, `REDIS_URL`, `CARTESIA_API_KEY`, `CARTESIA_VOICE_ID`

One stale entry in the other direction: **`AGENT_NAME` is documented but read
nowhere**. The code reads `AGENT_FULL_NAME` (`backend/api/routes/health.py:123`).

## 6. The MAO formula is already env-configurable

`backend/comps/calculator.py:7-10`:

```
MAO_MULTIPLIER     default 0.70
MAO_REPAIR_BUFFER  default 25000    dollars, becomes 2500000 cents
```

These defaults reproduce the AGENTS.md formula `(ARV * 0.70) - 2500000` exactly.
The over-reservation measured earlier — $43,709 held back on a deal earning
$25,684 — is therefore tunable by environment variable, with no code change.

## 7. Sophia identity — seller-facing prompts are clean

Checked directly against the identity rules. `backend/voice/prompts/sophia_core.md`
line 1 opens with the required disclosure: not human, never claims to be, answers
identity questions plainly, never invents a personal history, never says "I buy
houses". The 2026-09-11 removal held across all nine prompt files. The two
apparent backstory hits in `sophia_scenarios.md` are seller quotes in scenario
triggers, not Sophia's own biography. No compliance exposure.

Two loose threads, neither seller-facing, left unchanged pending an owner call:

- `backend/voice/agent.py:170`, `_load_boss_prompt` — the owner check-in prompt
  says "You are Sophia Reyes, acquisitions coordinator". A surname and a human
  job title. Only Angelo hears it, so SB 1001 is not engaged, but AGENTS.md says
  not to reintroduce a fabricated identity in any form.
- `backend/api/routes/health.py:123` — `AGENT_FULL_NAME` defaults to
  `"Sophia Reyes"` in the `/health` payload.

## 8. Live database state

Checked `pg_proc` on the `rei-agent` Supabase project (`wklzcpmftcxftslsydtj`),
which is where Bob's schema lives.

`bob_opportunity_overview` **does not exist in the live database.** Every
dependency it needs is present: `bob_decisions`, `intel_packets.valuation_inputs`,
`leads`, `properties`. The migration
`supabase/migrations/20261108_bob_opportunity_overview.sql` is ready to apply but
has not been applied. Until it is, the insights chain is wired but serves nothing.

Separately, the `Bob` Supabase project (`ryfgdxfoxryxhfwzdbgr`) rejects
connections with `password authentication failed for user "postgres"`. It may be
unused given the schema lives in `rei-agent`, but if a separate database is
expected there, it is broken.

## 9. Local environment note

This container lacks `pipecat`, so 13 voice test modules fail to import and 59
tests fail locally. Verified irrelevant to the changes: the failure set is
**identical** with and without them (1778 passed with, 1773 without — the
difference is exactly the five new tests). CI installs the voice dependencies and
the full suite passes there.

## 10. Open items

Owner decisions:

1. Apply `20261108_bob_opportunity_overview.sql` to the live database. This is the
   only thing between wired and serving.
2. Merge the three pull requests.
3. The `MAO_MULTIPLIER` / `MAO_REPAIR_BUFFER` values, now known to be env-tunable.
4. Whether to strip the "Sophia Reyes" surname from the owner prompt and health
   payload.
5. Document the deployment-critical environment variables in AGENTS.md.

Blocked on external procurement:

6. Licensed sold-sale data. Without it, comparable evidence classifies as
   `operator_attested` and never `independently_retrieved`. The engine reports
   this honestly rather than hiding it.
7. San Joaquin calibration cohort. `scripts/build_san_joaquin_cohort.py` is
   written and proven leak-free over 290 comparables, but has no licensed data to
   build from, so IAAO ratio statistics cannot be calibrated against real sales.
