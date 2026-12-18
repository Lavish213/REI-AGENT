# Not loaded at runtime

Nothing in the pipeline reads these files. `_load_system_prompt` in
`backend/voice/agent.py` loads `sophia_runtime.md`, and `sophia_extended.md`
as well when Spanish is detected. That is the whole live prompt, plus the
verified call context, the intel slice, and the conversation rules appended
inline in `agent.py`.

They were moved here on 2026-12-02 because sitting in `prompts/` made them look
live. Nothing imported them then and nothing imports them now; the only code
reference was a local variable in `backend/voice/simulator.py` that happens to
share a name with `sophia_system.md`.

## Why this matters rather than being tidying

`sophia_core.md` contradicts the live prompt on the behaviour that decides
whether Sophia reads as a person:

| `sophia_core.md` says | `sophia_runtime.md` says |
| --- | --- |
| "React before you respond. Every single time", from a fixed list | "do not force fillers, laughter, accents, greetings, or acknowledgments into every response" |
| "Filler words are correct" | "Use a specific reaction to the caller's words, not a rotating stock acknowledgment" |
| Every dead call ends with a referral ask, "No exceptions ever" | "If the caller is not interested, respect that; do not pressure them or demand referrals" |

Reacting every single time from a fixed list is the mechanism that makes an
agent sound robotic, so loading this file would work directly against the
humanness rubric.

It also carries four outbound openers of which only one discloses that Sophia
is an AI assistant, against a rotation instruction. The live greeting in
`agent.py` discloses in the first sentence on every outbound call, and
AGENTS.md records that disclosure as a legal requirement, not a preference.
None of that is live, so there is no exposure today — but anyone who loaded
this file believing it active would reintroduce both the robotic cadence and a
disclosure gap.

## If you want this material back

Load it deliberately, and reconcile the contradictions above first. Do not
restore it wholesale. The conversational craft in `sophia_scenarios.md`,
`sophia_scripts.md` and `sophia_market.md` is the part worth mining; the
cadence rules and the openers in `sophia_core.md` are the part that should not
return as written.

See `SOPHIA_HUMANNESS_RUBRIC.md` and `PLAN_20261202.md` item 1.6.
