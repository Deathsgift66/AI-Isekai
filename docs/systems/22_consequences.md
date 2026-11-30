# 22 Consequences

Phase 22 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `consequence.py`, `turn.py` (`consequences`, `world_life`, `/standing`), `world.py` (`notable` deeds), `psychology.py` (reputation term), `context.py` (talk in scene context), `project.py` (`covert` side table, surfacing claims), `referee.py` (covert flag) · Rules: `rules/consequences.json` · Tests: `test_p22_consequences.py` (6)

## 1. Executive assessment

Before this phase every act had an immediate effect: a bruise, a shifted bond, a feeling, and for public incidents some talk in town (phase 19). But nothing read that talk. A debt could sit unpaid forever without anyone minding. A pickpocketing that went unnoticed stayed unnoticed for good. The player could brawl in the market and buy bread from the same stall a minute later. Consequences are what make choices feel real, and they have to reach the systems the player touches every turn, which are decisions, conversations and access, not just a log. This phase does that with three rules, all producing ordinary canon events with causes.

## 2. Ideal player experience

Strike the miller's son at the market, and the stallholder who saw it will not sell to you. A day later the whole town has heard, and strangers are warier. Borrow five copper and forget it: on the seventh day the debt breaks on its own, the lender is angry, and the town hears you do not pay. Repay it, and the town hears that too. Lift a purse unseen, and hours later the owner finds it light; if they knew your face and the street was quiet, they suspect you, and you are treated as a thief by them and, once the talk spreads, by others. `/standing` tells you what people here are saying and what you owe.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Deeds forgotten outside the scene | Talk claims carry a `deed`; every NPC decision adds a reputation term computed from the talk they hold or hear |
| Consequences feel arbitrary | Each consequence is an event with `causes` back to the deed (promise code, theft event code); causality (11) explains it |
| Gossip becomes omniscience | Reputation only counts what the NPC witnessed or suspects (beliefs) and talk that reached their settlement (phase 19 spread); talk is local and fades with a 30-day half-life |
| Every theft is caught | Suspicion is a deterministic roll: base 0.45, +0.3 if the victim knows the PC, −0.1 per other person present, floor 0.1, ceiling 0.9 |
| A suspicion becomes a fact | A suspect learns the claim by route `inferred` at confidence 0.6, weighted 0.8; the claim is true in canon only because the theft happened |
| Double punishment | A covert taking surfaces exactly once: the projector opens it on the covert transfer and the surfacing claim must close it (`not_covert` otherwise) |
| Reputation dominates character | The term is clamped to [−2.0, +0.4]; one witnessed blow makes cold merchants refuse but warm ones still trade; three make even warm ones refuse |
| The player cannot see it coming | `/standing` lists talk about the PC in this town and open promises; scene context gives narration one or two lines of town talk |

## 4. Decisions

1. **Reputation is computed, never stored.** Talk (claims, beliefs, place claims) is canon; the score is a pure function of it plus age. No reputation number can drift from what people actually know.
2. **Per viewer, not per town.** A town-wide meter is a common shortcut that makes every NPC react identically and instantly. Here, the witness reacts at once, the town after the rumor dwell, and the next town only if the talk travels the road.
3. **Overdue promises break themselves** at their deadline (inside the turn that crosses it), so the existing bond and feeling rules (phases 6, 15) react with no new logic. Debts additionally become `default` talk held by the creditor.
4. **Covert acts surface on a timer** (180 minutes) rather than at a random moment, so the result is replay-stable and the player gets a window to leave town.
5. **Kept word travels too.** A repaid debt becomes `repaid` talk (+1), told by the creditor. Consequences are not only punishment.
6. **Not built (owner decision):** a town watch that fines or arrests. It needs watch NPCs, fines and a jail location; the reputation term already makes violence costly. Proposed for phase 24 (emergent play) or a later content pass.

## 5-8. Components, lifecycle, data

`consequence.views / reputation / decision_part / talk_here / overdue / unnoticed_thefts / suspects / statement`. Turn order inside `world_life`: economy and rumor spread, then `Game.consequences` (overdue breaks and theft surfacing, returning talk drafts), then `notable` deeds and faction news; each draft becomes a `claim` (+ `deed`, `source_seq`) with `learn` events for witnesses (route `witnessed`) and suspects (route `inferred`, plus `relate` trust −2 and resentment +1). Projector: `state.covert[seq] = {from, to, qty, itype, t, loc}` from transfers with `covert: true`; a claim with `source_seq` must close one. Schema: `p_claim.deed`, `p_claim.source_seq`, `p_transfer.covert`.

## 9. Integration

Phase 3 referee marks covert takings; phase 6 affect and 15 relationships react to broken promises; phase 11 causality links every consequence to its cause; phase 12 knowledge keeps suspicion a belief; phase 14 decisions read reputation; phase 19 rumor spread carries talk between towns; phase 10 context and phase 1 narration see local talk; phase 21 confirmation guards the risky acts that start most of this.

## 10-14. Examples, persistence, performance, cost, security

Example: a lucky pickpocket for 5 copper at 08:12; at 11:12 the stallholder finds it, knows the PC's face, the street is quiet, roll 0.31 < 0.65: suspected. Trust −2, resentment +1, the claim "Mira says Ren lifted coin from them at the market" becomes town talk after three hours, and later sales are refused. Everything persists as events; replay is byte-identical (tested). Cost: no model calls; reputation reads at most the beliefs and place claims of one NPC per decision. Security: covert events stay private (phase 7); the PC learns of a suspicion only through behaviour or talk.

## 15. Testing

Seen outweighs heard and fades; talk is local; a brawler is refused and a good payer gains standing; an overdue debt breaks at its deadline with a cause, becomes held talk, lowers trust and reputation; covert thefts across seven seeds surface exactly once with both outcomes (suspected and not) and replay identically; a surfacing claim must name an open covert taking; talk reaches `/standing` and the scene context.

## 16. Risks

Weights are authored, not measured. Reputation reads the belief list linearly, which grows with campaign length (phase 27 will index beliefs by holder). Suspicion ignores whether the victim saw the PC leave; a richer rule would use phase 7 observations. Positive deeds are limited to repaid debts.

## 17-20. Roadmap, acceptance, status, recommendation

Next: progression (23) can use reputation as a gate for opportunities. Live acceptance: in playtests, at least 80% of players who commit a public crime notice a later reaction without being told, and fewer than 10% call a reaction unfair in survey. Implemented and tested offline. Adopt.

## Causal S1 (2026-11-20)
Recognition before attribution: a belief that was not witnessed, and town talk, count toward an NPC's view of the PC only if they have met the PC or hold their name (`world.recognises`); to anyone else the deed belongs to "a stranger (<look>)", which is how talk names the PC when no witness knows the name (`world.actor_label`). A covert theft is suspected by name only by a victim who knows the PC, and the people about are counted at the moment of the theft (`Game._present_at`). The scene context still lists talk said in town (`views(recognised_only=False)`).

## Causal S2 (2026-11-20)
- A witnessed crime is two claims: the event (about the victim, no doer) and the attribution (who did it, `of` the event, `by` a holder). Reputation counts attributions, so knowing what happened is not knowing who. A suspected covert theft is the loss plus the victim's inferred attribution.
- Epistemic labels are derived when talk is read (`consequence.label`): factual (seen), alleged (heard), speculative (inferred or unsure), mistaken (false, to a reader who knows the truth). /standing shows talk about the PC as "unconfirmed" or "untrue"; a speaker passes on what they saw, what they heard, or a suspicion.
- Known limit (S1, kept): recognition is read at read time (`world.recognises`). Once the PC is introduced to someone, older talk they heard about a stranger counts against the PC from then on, as if they had always known.
