# 17 Social Intelligence

Phase 17 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `social.py`, `speech.py`, `relationships.py`, `psychology.py`, `turn.record_speech` · Rules: `rules/social.json` · Tests: `test_p17_social.py` (6)

## 1. Executive assessment

Socially blind NPCs answer every question the same way in a crowded market as in a back room, never lie, never notice the player lying, and treat the steward and the porter alike. This phase adds the social reading people do without thinking: who else is listening, who outranks whom, whether they are being insulted or flattered, whether the player keeps pressing on something, whether what the player says matches what they remember, and whether they themselves would lie to protect something.

## 2. Ideal player experience

A friend who would confide in you says "not here" while others are listening. A slippery fence denies there is anything to tell, smoothly; an honest smith would rather refuse than lie. Ask twice about someone's secret and they ask why you keep pressing. Give a false name to someone who already knows yours and they call it out. Insult the steward and you are reminded who he is; praise a proud craftsman and he warms, a humble one shrugs it off. Strangers of high rank do not hand out favours lightly.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| NPCs never lie, or lie randomly | Lies only when there is something to protect and honesty is low; recorded as `deny` utterances citing the claim held |
| Lies indistinguishable from truth in prose | Voice card carries a tell by honesty ("a touch too quickly", "looking away") for the narrator to show |
| Player lies go unnoticed | `caught_lie`: false names to someone who knows the real one; "we've never met" to someone who remembers |
| Endless probing without reaction | Two probes of a secret topic in the recent window bring `confront` and lost trust |
| Secrets told in public | Reveal requires privacy; otherwise `not_here` |
| Flat hierarchy | Rank sets loop patience and the cost of favours for strangers |
| Manners ignored | Insults and flattery classified before other acts; bonds adjust respect, resentment, affection |

## 4. Decisions

1. **A lie is a canon act**, not hidden state: the `utterance` records `act: deny` with the claims denied, which the projector verifies the speaker holds. Later systems (consequences, recall) can expose it.
2. **Detection is grounded in canon**: names known and memories, never guesswork about the player's honesty.
3. **Social reactions change relationships through bond rules** (`insult`, `flattery`, `caught_lying`, `probing`), keeping the firewall between emotion and relationship.

## 5-8. Components and data

`rank`, `manner`, `public`, `will_lie`, `lie_tell`, `probing`, `caught_lie`. New speech acts: deny, doubt, confront, not_here, rebuke. Speech plans gain `denied`. Psychology gains a rank term for strangers and acquaintances.

## 9. Integration

Speech (2), knowledge (12: a liar holds what they deny, so the firewall allows it), relationships (15), psychology (14), recall (8: memories ground caught lies). Consequences (22) will let exposed lies cost reputation.

## 10-20. Examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Examples in section 2. Lies and reactions replay. Constant-time checks per line. No model calls. Tests: denial recorded as canon with the tell in the voice; privacy gate; probing; caught false name; insults, rank and flattery with bond effects; rank raises the cost of favours. Risk: detection covers two lie forms; deeper deception (misdirection, half-truths) needs model judgement with code verification, deferred. Live acceptance: blind raters identify which NPC lines are lies at above chance from tells, and judge reactions to insults and probing natural. Implemented and tested offline. Adopt.

## Round 4 design decisions (G4)

`social.public` counts only bystanders who are awake and not co-resident: an NPC who shares the holder home (`home_loc`) or routine, or who is in their own home during the night parts, does not make the room public. The `not_here` line (`rules/social.json` `private_hint`, and the scripted line) says the person would speak privately. Measured on three seeded towns over two days: holders reachable 27 percent of hours before, 76 percent after.
