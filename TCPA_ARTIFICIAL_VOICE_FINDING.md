# Artificial-Voice Call Requirements — Verified Finding

One verified compliance gap in outbound voice, plus one question that needs a
lawyer rather than an engineer. Written 2026-12-02.

## Source

47 CFR 64.1200, read from the eCFR versioner API at title 47, issue date
**2026-11-25** (the latest issue date available; the title is up to date as of
2026-11-30). The public eCFR page redirects to an unblock host and could not be
read directly, so the text below comes from the structured API rather than the
HTML page. Quotations are verbatim.

Paragraph (b) opens: **"All artificial or prerecorded voice telephone messages
shall:"**. AGENTS.md already records the February 2024 FCC position that
AI-generated voices are artificial voices under the TCPA, so paragraph (b)
reaches every Sophia call.

## What the regulation requires

### (b)(1) — identity, at the beginning

> At the beginning of the message, state clearly the identity of the business,
> individual, or other entity that is responsible for initiating the call. If a
> business is responsible for initiating the call, the name under which the
> entity is registered to conduct business with the State Corporation Commission
> (or comparable regulatory authority) must be stated

### (b)(2) — a callback number, during or after

> During or after the message, state clearly the telephone number (other than
> that of the autodialer or prerecorded message player that placed the call) of
> such business, other entity, or individual. The telephone number provided may
> not be a 900 number or any other number for which charges exceed local or long
> distance transmission charges. For telemarketing messages and messages made
> pursuant to an exemption under paragraphs (a)(3)(ii) through (v) of this
> section to residential telephone subscribers, such telephone number must
> permit any individual to make a do-not-call request during regular business
> hours

### (b)(3) — the two-second opt-out mechanism

> In every case where the artificial or prerecorded-voice telephone message is
> made pursuant to an exemption under paragraphs (a)(3)(ii) through (v) of this
> section or includes or introduces an advertisement or constitutes telemarketing
> and is delivered to a residential telephone line or any of the lines or
> telephone numbers described in paragraphs (a)(1)(i) through (iii) of this
> section, provide an automated, interactive voice- and/or key press-activated
> opt-out mechanism for the called person to make a do-not-call request,
> including brief explanatory instructions on how to use such mechanism, within
> two (2) seconds of providing the identification information required in
> paragraph (b)(1) of this section. When the called person elects to opt out
> using such mechanism, the mechanism must automatically record the called
> person's number to the caller's do-not-call list and immediately terminate the
> call. When the artificial or prerecorded-voice telephone message is left on an
> answering machine or a voice mail service, such message must also provide a
> toll free number that enables the called person to call back at a later time
> and connect directly to the automated, interactive voice- and/or key
> press-activated opt-out mechanism and automatically record the called person's
> number to the caller's do-not-call list.

Note that (b)(3) is not limited to residential lines: it also reaches "any of
the lines or telephone numbers described in paragraphs (a)(1)(i) through (iii)",
which covers wireless numbers.

## Where we stand

### (b)(1) — satisfied, with one thing to confirm

`backend/voice/agent.py:103` and `:106` build the greeting:

```
Hey, this is Sophia, the automated assistant with San Joaquin House Buyers.
```

This identifies the business in the first sentence and discloses automation.

One item for the owner: (b)(1) requires the name under which the entity is
**registered**. If the registered entity name is not literally "San Joaquin
House Buyers", the registered name is what must be stated.

### (b)(2) — NOT satisfied

**Sophia never states a callback telephone number.** Searched the loaded prompt
(`sophia_runtime.md`), the Spanish prompt (`sophia_extended.md`) and the greeting
builder in `agent.py` for any number, for `AGENT_PHONE`, and for callback
phrasing. Nothing provides one.

(b)(2) carries no telemarketing qualifier — it applies to all artificial-voice
messages — so this is a gap on every outbound call.

Fixing it needs an owner decision, not just code, because the regulation
constrains which number qualifies:

- it may **not** be the number that placed the call, so if `SIGNALWIRE_PHONE` is
  the dialing line it cannot be used
- it may not be a 900 number or any premium-rate number
- where the telemarketing or exemption clause applies, it must permit a
  do-not-call request during regular business hours, which means a line that is
  actually answered

AGENTS.md records a business phone of +1 209 881 4144 and an `AGENT_PHONE`
variable. Whether that line is distinct from the dialing line, and whether it is
answerable during business hours, has not been confirmed here.

### (b)(3) — scope is a legal question

(b)(3) applies only where the message falls under an (a)(3)(ii)–(v) exemption,
or includes or introduces an advertisement, or constitutes telemarketing.

Whether a cold call offering to **buy** a homeowner's property constitutes
telemarketing is genuinely arguable: the definition turns on encouraging the
called party to purchase, rent or invest in property, goods or services, and here
the called party would be selling rather than buying. This is a question for
counsel, not an engineering judgment. It is recorded here undecided rather than
resolved in either direction.

If counsel concludes (b)(3) does apply, the build is substantial: an interactive
opt-out offered within two seconds of the identification, key-press and voice
activated, that writes the number to the do-not-call list and terminates the call
immediately, plus a toll-free callback path for voicemail.

## What was not changed

Nothing. The identity rules in AGENTS.md are marked as legally reviewed and not
to be softened, the (b)(2) fix depends on which number the owner nominates, and
the (b)(3) scope question is unresolved. Recording the finding is the deliverable.

## Already in good shape

Worth noting so the gaps above are read in proportion. Stop handling is strong:
`backend/alerts/drip.py` stages suppression, writes the do-not-call list, marks
the lead, and raises if persistence was not acknowledged, so it fails closed.
`honor_stop_request` is required to work in every degraded state. The greeting
discloses automation in the first sentence on every outbound call, and the
seller-facing prompts forbid claiming to be human or inventing a personal
history.
