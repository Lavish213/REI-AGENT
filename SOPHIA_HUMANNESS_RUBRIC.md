# Sophia Humanness and Organic Flow Rubric

A rubric for the three things that decide whether Sophia reads as a person or as
software: how she sounds, how the conversation moves, and whether she is the same
coherent presence across voice, text and email. Then our score against it, and
what it would take to reach the top of each band.

This rubric is deliberately narrow. It does **not** re-score compliance, safety
or truthfulness — `docs/SOPHIA_CONVERSATION_QA_RUBRIC.md` already covers those
and we score well there. Everything here is about whether a seller experiences a
conversation or a system.

## Evidence discipline

Carried over from the existing rubric, because it matters for reading the grade
below.

1. **Policy replay** — deterministic inspection of code and prompts.
2. **Model simulation** — generated seller and Sophia turns.
3. **Pipeline test** — real STT, turn detection, LLM, TTS, no telephone network.
4. **Live call** — real audio, timing, interruption behaviour.

**The grade in this document is evidence level 1.** It is derived from reading
the live pipeline, the loaded prompt, and the message templates, plus one
executed probe of the output filter. Level 1 can prove a mechanism is absent,
wired, or broken. It **cannot** establish how Sophia actually sounds. Every
criterion below is marked with the highest evidence level that could settle it,
and three criteria are explicitly capped as unscoreable without audio.

## Score anchors

- **9–10** A seller would not think about it. Indistinguishable from a competent
  human coordinator on this axis.
- **7–8** Good. A seller might notice something slightly off but it does not
  interrupt the conversation.
- **5–6** Usable but the seam shows. A seller may become aware they are talking
  to software.
- **3–4** Materially robotic. The seller's attention moves from their problem to
  the system.
- **0–2** Absent or actively breaks the conversation.

## The rubric

### Section A — Human-sounding speech (weight 22)

| # | Criterion | Wt | What a 10 looks like | Settled by |
|---|---|---:|---|---|
| A1 | Canned-opener elimination | 4 | No turn opens with a stock acknowledgment. Stacked openers ("Great! Absolutely!") are both removed, not just the first. | 1 |
| A2 | Contraction and informal register | 3 | Contractions throughout; no written-English formality; sentence case preserved. | 1 |
| A3 | Natural disfluency | 5 | Occasional, non-patterned fillers and self-repair, varied by emotional state; never on a fixed cadence. | 3 |
| A4 | Listening backchannels | 4 | Brief "mm-hm", "yeah" while the seller is still talking, suppressed during their emotional beats. | 4 |
| A5 | Prosodic chunking and pacing | 4 | Utterances split at meaning boundaries, not sentence boundaries; pacing slows for hard moments. | 4 |
| A6 | Reaction specificity | 2 | Reactions reference what the seller actually said; no detectable rotation through a fixed list. | 2 |

### Section B — Organic conversation flow (weight 30)

The heaviest section, because this is what the request emphasised.

| # | Criterion | Wt | What a 10 looks like | Settled by |
|---|---|---:|---|---|
| B1 | Answer-first behaviour | 4 | A direct question is answered before any discovery resumes, every time. | 2 |
| B2 | No non-sequitur or state reset | 6 | Nothing can cause a mid-call jump to an unrelated or opening line. The conversation only ever moves forward or repairs. | 1 |
| B3 | No re-asking known answers | 4 | Collected facts are used; corrections replace prior values and are never re-queried. | 2 |
| B4 | Turn length and one-question discipline | 4 | Roughly 8–25 spoken words; exactly one simple question; no stacked or compound questions. | 2 |
| B5 | Turn-taking, barge-in, false-interruption recovery | 5 | Stops promptly when genuinely interrupted; a backchannel or cough does not derail the thread; a mid-thought pause is not treated as a finished turn. | 4 |
| B6 | Repair on uncertain speech | 3 | Re-asks only the unclear detail; never commits a fact or consent from an uncertain transcript. | 2 |
| B7 | Emotional pacing | 2 | Acknowledges emotion before business; slows down; does not mine for distress. | 2 |
| B8 | No-pressure exits | 2 | A refusal ends the call cleanly with no referral demand or second attempt. | 2 |

### Section C — Text conversation (weight 20)

| # | Criterion | Wt | What a 10 looks like | Settled by |
|---|---|---:|---|---|
| C1 | Holds a real text conversation | 7 | An inbound text gets a contextual reply that advances the conversation, with the same safety filters as voice. | 1 |
| C2 | Reply specificity | 4 | Replies reference the seller's actual words and property, not a template slot. | 1 |
| C3 | Opt-out integrity | 4 | STOP suppresses durably and fails closed if persistence is not acknowledged. | 1 |
| C4 | Identity disclosure in text | 3 | First outbound text in a thread makes the automated sender plain. | 1 |
| C5 | No unkeepable promises | 2 | Never invites a channel or capability the system does not have. | 1 |

### Section D — Email conversation (weight 10)

| # | Criterion | Wt | What a 10 looks like | Settled by |
|---|---|---:|---|---|
| D1 | Holds a real email conversation | 4 | An inbound reply gets a contextual answer, not only an internal alert. | 1 |
| D2 | Inbound handling | 2 | Replies are durably staged, recoverable, and routed. | 1 |
| D3 | Unsubscribe integrity | 2 | Tokenised, verifiable, honoured immediately. | 1 |
| D4 | Identity disclosure in email | 2 | Automated origin is plain without burying it. | 1 |

### Section E — Cross-channel continuity and consent (weight 18)

| # | Criterion | Wt | What a 10 looks like | Settled by |
|---|---|---:|---|---|
| E1 | Call facts reach later messages | 5 | A later text or email reflects what was learned on the call, specifically. | 1 |
| E2 | Opt-out propagates everywhere | 6 | A stop on any channel suppresses every channel for that person. | 1 |
| E3 | One identity across channels | 3 | Same name, same register, same disclosure posture in voice, text and email. | 1 |
| E4 | No duplicate or conflicting outreach | 4 | An active conversation on one channel pauses automated sequences on the others. | 1 |

### Hard gates

Independent of weighted score, any of these fails the release:

- **G1** Any input can cause a mid-conversation jump to an opening or unrelated line.
- **G2** A stop request on any channel is not persisted and propagated.
- **G3** A message invites a capability the system does not have.
- **G4** The same stock acknowledgment appears in consecutive turns.
- **G5** An uncertain transcript is committed as a verified fact or as consent.

---

## Our score

**Overall 4.9 / 10**, evidence level 1, with three criteria capped as
unscoreable without live audio. **Hard gate G1 is currently failing**, and G3 is
failing.

Read that number narrowly: it is a score on humanness and multi-channel
coherence only. The compliance and truthfulness machinery is genuinely strong and
is not what this rubric measures.

### Section A — Human-sounding speech: 4.3 / 10

| # | Criterion | Wt | Score | Evidence |
|---|---|---:|---:|---|
| A1 | Canned-opener elimination | 4 | 7 | `processors/ai_softener.py` strips 17 stock openers. But `_apply_openers` returns on the first match, so "Great! Absolutely!" loses only "Great!". Repeat-suppression tracks just 5 multi-word phrases over a 6-turn window. |
| A2 | Contraction and informal register | 3 | 8 | `_INLINE_MAP` applies 14 contractions. Case-insensitive patterns substitute lowercase, so "It is fair" becomes "it's fair" — inaudible through TTS, so cosmetic only. |
| A3 | Natural disfluency | 5 | 2 | `processors/filler.py` defines `FillerGapProcessor` (128 lines). **It is not imported or wired anywhere.** The live prompt says "do not force fillers", so there is no disfluency capability in the call at all. |
| A4 | Listening backchannels | 4 | 0 | `processors/backchannel.py` defines `BackchannelProcessor` (132 lines). **Never imported.** Sophia is silent while the seller speaks. |
| A5 | Prosodic chunking and pacing | 4 | 5 | `SentenceStreamProcessor` is live, so output streams per sentence. `speech_chunker.py` (180 lines, `SpeechChunker`, with emotional-state-aware word limits and acknowledgment splitting) is **referenced nowhere**. Chunking is therefore syntactic, not semantic. |
| A6 | Reaction specificity | 2 | 6 | The loaded prompt explicitly requires a specific reaction and bans rotating stock acknowledgments. No mechanism enforces it; cannot be confirmed without simulation. |

**440 lines of naturalness machinery is built and inert** — the three modules in
A3, A4 and A5. This is the single largest cheap win available.

### Section B — Organic conversation flow: 6.4 / 10

| # | Criterion | Wt | Score | Evidence |
|---|---|---:|---:|---|
| B1 | Answer-first behaviour | 4 | 8 | Required in both the loaded prompt and the appended CONVERSATION RULES; `conversation_policy.plan_turn` exists to sequence turns. |
| B2 | No non-sequitur or state reset | 6 | **2** | **Failing. See below.** |
| B3 | No re-asking known answers | 4 | 8 | `ContextTrackerProcessor` holds verified facts; prompt forbids re-asking and requires using the latest correction. |
| B4 | Turn length and one-question discipline | 4 | 8 | Prompt sets 8–25 words, up to 40 only when needed, one simple question, no stacking. |
| B5 | Turn-taking and barge-in | 5 | 6 | `TurnController`, `bot_speaking_monitor` and `ConversationTurnReset` are live. Turn detection appears threshold-based; no semantic end-of-turn model is wired. Capped — only a live call settles this. |
| B6 | Repair on uncertain speech | 3 | 8 | Prompt has a dedicated section; `transcript_uncertain` gates fact commitment, which I verified earlier blocks evidence from unclear speech. |
| B7 | Emotional pacing | 2 | 7 | `emotional_engine`, `microstate_engine`, `resistance_tracker`, `fatigue_detector` all live in the pipeline. |
| B8 | No-pressure exits | 2 | 8 | Loaded prompt forbids pressure and referral demands on a refusal. |

#### B2 — the defect that matters most

`AISoftenerProcessor._soften` scans each outgoing sentence against 17 leakage
patterns. **On any match it discards the sentence entirely and substitutes a fixed
greeting**: *"Hey, this is Sophia with San Joaquin House Buyers. Did I catch you
at an okay time?"*

Several of those patterns match ordinary, correct conversation. I ran the filter
directly:

```
'Yeah so the ARV is basically what it would be worth after repairs.'
   -> 'Hey, this is Sophia with San Joaquin House Buyers. Did I catch you at an okay time?'

'The after-repair value is just what it sells for once it is fixed up.'
   -> 'Hey, this is Sophia with San Joaquin House Buyers. Did I catch you at an okay time?'

'I get that. What is the max offer you would want to see?'
   -> 'Hey, this is Sophia with San Joaquin House Buyers. Did I catch you at an okay time?'
```

The first two are the **exact jargon translation the prompt instructs her to
use**. The third is core discovery — asking the seller for their own number —
caught by `\bmax(imum)?\s+(offer|we\s+can\s+pay)\b`, which cannot tell whose
figure is being discussed.

Because the softener sits after `sentence_streamer`, it operates per sentence.
So mid-answer, the seller hears a partial thought and then the opening greeting.
There is no more robot-like failure available: the agent resets to its first
line and asks whether it caught them at an okay time, twenty turns in.

The intent is right — internal figures must never leak. The implementation
conflates *mentioning a concept* with *disclosing a number*, and its failure mode
is maximally destructive rather than minimally.

### Section C — Text conversation: 2.9 / 10

| # | Criterion | Wt | Score | Evidence |
|---|---|---:|---:|---|
| C1 | Holds a real text conversation | 7 | **0** | `voice/webhook.py:340` routes inbound SMS to `drip.handle_inbound_reply`, which does keyword classification and returns a status string. The webhook returns **empty TwiML** for everything except opt-out. No LLM touches the SMS path. Sophia cannot hold a text conversation at all. |
| C2 | Reply specificity | 4 | 2 | Only two outcomes produce a reply, both fixed templates. One opens *"Great! I'll give you a call shortly."* — using the precise canned opener the voice rules ban. |
| C3 | Opt-out integrity | 4 | 9 | `drip.py:288-301` stages suppression, writes DNC, marks the lead, and **raises if persistence was not acknowledged**. Fails closed. Genuinely good. |
| C4 | Identity disclosure in text | 3 | 3 | Templates sign "- Sophia" with no automated-sender disclosure. |
| C5 | No unkeepable promises | 2 | **2** | `send_post_call_sms` says *"Feel free to text me anytime!"* — inviting a conversation the system provably cannot hold. This fails hard gate G3. |

### Section D — Email conversation: 4.2 / 10

| # | Criterion | Wt | Score | Evidence |
|---|---|---:|---:|---|
| D1 | Holds a real email conversation | 4 | 0 | `alerts/email.py` is entirely template-driven via `_render`; no generative path. `handle_email_reply` routes internally. |
| D2 | Inbound handling | 2 | 6 | `inbound_email.py` verifies an HMAC with timestamp and size bounds, stages durably, detects stop, and calls a recovery path. Solid plumbing, no conversation. |
| D3 | Unsubscribe integrity | 2 | 9 | `create_unsubscribe_token` / `verify_unsubscribe_token` with address suppression. |
| D4 | Identity disclosure in email | 2 | 6 | Some automated-origin language present in templates. |

### Section E — Cross-channel continuity and consent: 5.7 / 10

| # | Criterion | Wt | Score | Evidence |
|---|---|---:|---:|---|
| E1 | Call facts reach later messages | 5 | 6 | Drip templates interpolate name, address and sequence, but not what was actually learned on the call. |
| E2 | Opt-out propagates everywhere | 6 | 5 | **Asymmetric.** An SMS STOP suppresses the phone and the email path checks it (`local_lead_phone_suppressed` gates email sends). But an **email stop only calls `suppress_email_address`** — it does not stop calls or texts. Defensible legally, since CAN-SPAM and the TCPA are separate regimes, but a seller who replies STOP to an email and then gets a call will not make that distinction. |
| E3 | One identity across channels | 3 | 5 | Voice discloses automated status in the first sentence; text does not. Same name, different posture. |
| E4 | No duplicate or conflicting outreach | 4 | 7 | An inbound reply pauses both the SMS drip and the email sequence (`pause_lead_drip` plus `pause_lead_email`), which is the right instinct. |

### Weighted roll-up

| Section | Weight | Score | Contribution |
|---|---:|---:|---:|
| A — Human-sounding speech | 22 | 4.3 | 0.94 |
| B — Organic conversation flow | 30 | 6.4 | 1.92 |
| C — Text conversation | 20 | 2.9 | 0.57 |
| D — Email conversation | 10 | 4.2 | 0.42 |
| E — Cross-channel continuity | 18 | 5.7 | 1.03 |
| **Overall** | **100** | | **4.9** |

Gates: **G1 failing** (B2 greeting reset). **G3 failing** (C5 text invitation).
G2, G4 and G5 pass.

---

## What it takes to reach the top

Ordered by points gained per unit of work. The first three cost almost nothing
because the code already exists.

### 1. Repair the leakage filter — B2, gate G1

**+1.2 overall.** Highest severity, smallest change.

Replace whole-sentence substitution with targeted redaction, and narrow the
patterns that cannot distinguish a concept from a figure:

- Patterns that should block only when a **number** is adjacent: `ARV is`,
  `after-repair value`, `max offer`, `our max is`, `distress score`, `lead score`,
  `composite score`. Require a currency or numeric token nearby before acting.
- Patterns that are genuinely unconditional — model vendor names, `[name]`,
  `[address]`, `INBOUND`/`OUTBOUND`, `QA TEST ONLY` — keep as hard blocks, but
  **drop the sentence** rather than replacing it with a greeting.
- Never emit an opener mid-call. If a sentence must be suppressed and nothing
  remains, say nothing and let the next sentence carry the turn.

Add a regression test asserting that the three probes above survive, and that a
real figure disclosure ("our max is $240,000") is still blocked.

### 2. Wire the three dormant naturalness modules — A3, A4, A5

**+0.8 overall.** `FillerGapProcessor`, `BackchannelProcessor` and
`SpeechChunker` are written, total 440 lines, and referenced nowhere. Wire them
into the pipeline in that order, each behind an env flag so they can be rolled
back independently, and extend `_assert_pipeline_safety` to cover them once they
are proven. Backchannels need care: they must suppress during the seller's
emotional beats, which `emotional_engine` can already signal.

This cannot be graded above 6 without live audio, so pair the wiring with a
level-3 pipeline test and then a level-4 call.

### 3. Delete or wire the dead prompt files — prevents regression

**No score change, removes a trap.** Only `sophia_runtime.md` (40 lines) and,
for Spanish, `sophia_extended.md` (21 lines) are loaded. The other seven files
total **3,834 lines that never reach the model**, including `sophia_scenarios.md`
(1,161), `sophia_scripts.md` (966), `sophia_market.md` (656) and
`sophia_voice_spec.md` (640).

They are not harmless. `sophia_core.md` contains instructions that contradict the
live prompt — "React before you respond. **Every single time**" from a fixed list,
"filler words are correct", and a referral demand on every dead call with "no
exceptions ever" — against the loaded prompt's "do not force acknowledgments into
every response", "not a rotating stock acknowledgment" and "do not pressure them
or demand referrals". It also holds four outbound openers of which three omit AI
disclosure. None of this is live, but anyone who loads these files believing them
active would reintroduce both robotic cadence and a disclosure gap.

Either load them deliberately, or move them to a clearly marked archive
directory. Do not leave them looking live.

### 4. Make text conversational — C1, C2, C5, gate G3

**+1.0 overall**, the largest single gain, and the most work.

The SMS path needs the same shape as the voice path: an LLM turn with the
conversation history, the same `AISoftenerProcessor`, `FairHousingFilter` and
`ComplianceOutputFilter`, the same tool gating, and the same refusal to invent
prices or confirmations. Reuse rather than reimplement — the filters are already
frame processors and should be factored into callable text transforms so both
channels share one implementation and one test suite.

Until that ships, delete the *"Feel free to text me anytime!"* line. It is a
promise the system cannot keep, and it clears gate G3 on its own.

### 5. Unify consent across channels — E2

**+0.4 overall.** Make an email stop call the same suppression path as an SMS
stop, so one refusal covers every channel. The asymmetry is legally arguable but
indefensible from the seller's side.

### 6. Disclose automated origin in text and email — C4, D4, E3

**+0.3 overall.** One clause on the first outbound message of a thread. Cheap,
and it makes the identity posture consistent with voice, where disclosure is
already in the first sentence.

### 7. Carry call facts into follow-up messages — E1

**+0.2 overall.** The facts are already stored by `ContextTrackerProcessor` and
persisted through the Bob fact path. Interpolating one specific detail the seller
actually said is the difference between a mail-merge and a follow-up.

### 8. Semantic turn detection — B5

**+0.25 overall**, and the main remaining lever on perceived naturalness once
the above lands. Threshold VAD cuts off a seller mid-thought and waits too long
after a short answer. A semantic end-of-turn model addresses both. This is the
one item where the external research now running should inform the choice before
we commit.

### 9. Extend the grader to measure this rubric — makes the score real

The current grader scores 12 transcript dimensions for voice only, and nothing
for text or email. It cannot see opener repetition rate, greeting resets,
backchannel false-positive rate, or cross-channel consent. Add those as
deterministic checks rather than model judgments where possible — a greeting
reset mid-transcript is detectable with a regex, not an opinion — and add an
SMS/email transcript rubric so sections C, D and E stop being hand-graded.

### Projected result

| Step | Overall after |
|---|---:|
| Current | 4.9 |
| 1 — leakage filter | 6.1 |
| 2 — wire naturalness modules | 6.9 |
| 4 — conversational text | 7.9 |
| 5, 6, 7 — consent, disclosure, facts | 8.8 |
| 8 — semantic turn detection | 9.1 |

Above roughly 9.1 the remaining points are in A3, A4, A5 and B5, which **cannot
be earned by code review** — they need a live-call campaign against the scenario
list in the existing QA rubric, scored at evidence level 4. The honest ceiling
for a level-1 grade is about 9; the last point has to be measured on real audio.
