# RESUME — how to continue this audit without repeating work

## Environment recreation (≈5 min)
```
# repos (default branches; Dashboard default is phase6-transcript-runtime)
for r in sophia-agent rei-agent bob-intelligence- the-dashboard; do git clone --depth 1 https://github.com/Lavish213/$r /home/user/$r; \
  git -C /home/user/$r config remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'; git -C /home/user/$r fetch --depth=400 origin; done
# python envs (uv, py3.12): /opt/venv-{bob,sophia,rei,dash}
#   bob:    uv pip install -r requirements.txt pytest==9.0.2 ruff==0.15.7
#   sophia: uv pip install -r requirements.txt pytest pytest-asyncio httpx
#   rei:    uv pip install -r requirements.txt -r requirements-test.txt
#   dash:   (cd backend) uv pip install -r requirements-dev.txt
# local services available in container: postgres 16 (/usr/lib/postgresql/16), redis-server, docker, node 22
```
Audit artifacts live in REI-AGENT branch `audit/four-repo-forensic-20261221`, dir `docs/forensic-audit-20261221/`.

## Rules followed
- No production code edits. No migrations applied. No calls/SMS/email. Supabase: read-only catalog/metadata SELECTs only, no row content from PII tables.

## Phase status
See state.json `phases`.

## Next actions
Kept in state.json `next_actions` (ordered). Update both when you finish one.
