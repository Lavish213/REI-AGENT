# Centralization and wiring proposal — 2026-12-22

Status: **PROPOSAL, not decided.** The owner must approve before any step that deletes or archives anything.

## Duplication measured at audit heads

| Concern | Copies today | Evidence |
|---|---|---|
| Voice agent "Sophia" | 3: REI `backend/voice/` (primary), Sophia-Agent (whole repo), Dashboard `backend/sophia/` (17 files: session, turn, handoff, replay, tools…) | ls; THREE_REPO_AUDIT §2; ARCHITECTURE.md |
| Bob planner | 2: Bob-Intelligence-, Sophia-Agent `bob/` (12 files) | ls |
| Operator UI (Next.js 16.4.2) | 2: REI `dashboard/` (11 pages), The-Dashboard `frontend/` (24 pages) | find page.tsx; both broken by F-011 |
| Call-brief contract | 3 hand-written versions: Bob dataclass `backend/contracts/call_brief.py`, REI validator `backend/voice/call_brief_loader.py`, Dashboard 38-field whitelist | findings 82/83 history |
| Shared-DB migrations | 2 repos write to one Supabase DB; e.g. `20261014_bob_valuation_inputs.sql` exists identically in REI and Bob; plus live-only migrations (F-004) | diff |
| Shared secret | `KARPATHYS_WEBHOOK_SECRET` signs Bob→REI events (`bob config.py:45`) **and** REI→Dashboard events | env-matrix.json |
| Databases | rei-agent Supabase (REI+Bob), Dashboard Postgres (Alembic), Sophia-Agent DB (unlocated), Bob Supabase project (unreachable) | Supabase MCP |
| Cross-repo CI | per-repo copies; pins months stale (F-002) | verify.yml, voice-regression.yml |

## Target shape

```
                 ┌──────────────────────── contracts (one source) ───────────────────────┐
                 │ JSON Schema: call_brief v2, valuation report, events, insights        │
                 │ → generated Python validators + TS types, versioned                   │
                 └───────────────┬─────────────────────┬─────────────────────┬───────────┘
                                 │                     │                     │
  Bob worker (advisory) ──RPC──► rei-agent Supabase ◄── REI: the only voice runtime ──outbox/HTTP──► The-Dashboard (the only UI,
  writes briefs/decisions        (one migrations dir,   (calls, SMS, email,        per-link HMAC   governance, approvals)
                                  owned by REI)          suppression, DNC)
```

## Phased steps (smallest risk first)

1. **Stop the bleeding** (audit fixes #3, #4): Next 16.5.3 in both UIs; pin Sophia-Agent deps or archive it.
2. **One voice runtime.** Owner confirms Sophia-Agent is not deployed → archive repo (read-only). Classify Dashboard `backend/sophia/`:
   if it is a display/replay mirror of REI calls, keep it read-only; if it can place or steer calls, remove that path.
3. **One UI.** Map REI `dashboard/` 11 pages to The-Dashboard routes; port any missing (likely `upload`, `queue`, `live`); then delete REI `dashboard/`.
   Removes one Next app from patching, auditing and building.
4. **One contract source.** New `contracts/` (own repo or folder in Bob) with JSON Schemas; generate Python (pydantic) and TS types;
   each consumer pins a contract version; schema_version bump = CI-enforced. Replaces three hand-written copies.
5. **One migrations owner.** All shared-DB SQL lives in REI `supabase/migrations/` (Bob PRs SQL there); import the live-only migrations (F-004);
   CI replays every migration on empty Postgres and diffs against live catalog read-only.
6. **Per-link secrets.** `BOB_TO_REI_SECRET`, `REI_TO_DASHBOARD_SECRET`, `DASHBOARD_TO_REI_SECRET` (existing `SOURCE_COMMAND_SECRET`) — compromise of one link no longer opens all three.
   One `ENVIRONMENT.md` manifest listing every variable, which service reads it, and which pairs must match.
7. **One CI contract job.** A reusable workflow that checks out all repos at their **default HEADs** nightly (plus pinned on PR), runs the existing
   contract scripts (already proven to pass at current heads, V-015/V-016/V-018), and fails loudly on drift.
8. **Optional, later: monorepo** (REI + Bob + Dashboard + contracts). Solves pins and migrations ownership outright, at the cost of a migration
   of history/CI/Railway services. Only worth it after 2–5 shrink the surface.

## Not recommended
- Merging Bob into REI's process: Bob's advisory-only, lease-based worker boundary is the cleanest part of the system (A−) and keeps
  "Bob never authorizes contact" structurally true.
- Moving the Dashboard onto Supabase: its Alembic schema, roundtrip check and governance tables are its strength; keep the HTTP/event boundary.
