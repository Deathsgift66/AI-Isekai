# 24 Emergent Gameplay

Phase 24 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `emergence.py`, `speech.py` (offer and acceptance acts), `mechanics.py` (`_give` delivery, goods giving, `Outcome.consent`), `intent.py` (give goods), `opportunity.py` (`in_need` hooks), `turn.py` (offer carried between scenes, consent to the authority check, let-down talk), `world.py` (kept-word talk) · Rules: `rules/emergence.json` · Tests: `test_p24_emergence.py` (7)

## 1. Executive assessment

Emergent play is what happens when independent systems meet and produce a situation nobody wrote. The runtime already has the systems: an economy that sells shelves empty (19), violence that leaves people hurt (3), promises with deadlines that break on their own (22), talk that carries deeds between towns (19, 22), roads that take time (19), decisions that weigh trust and reputation (14, 22), and growth by doing (23). What was missing was the coupling. Nothing turned one system's state into something another system, or the player, could act on. This phase adds one general bridge. A **need** is read from canon. The person who has it can **ask** when the PC offers help, the player's own **agreement** becomes a promise, and **delivery** or **failure** feeds back into money, health, bonds and talk. No errand is authored, and whether one exists at all is a fact about the world at that moment.

## 2. Ideal player experience

You punched the innkeeper last week; today she is still nursing the bruise. If you ask whether she needs anything, she asks for a herb from the market within three days and offers three copper. You agree, buy the herb from the stallholder, bring it, and she uses it then and there and feels better. The market hears that you keep your word, which matters to the next person deciding whether to trust you. Had you forgotten, the deadline would have passed, she would have been angry, and the town would hear you let her down. If she still hated you, she would not ask at all.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Quests feel authored and generic | Needs are derived only from canon (stock at zero, hp below max); terms come from prices, stock and the asker's own purse |
| Impossible errands | A need is offered only if someone in the world can supply it now, and only if the asker can pay at least the minimum |
| The game commits the PC to a task | An offer binds nobody; only the player's own agreement (`agree_words`) to a live offer creates the promise, passed as consent to the phase 21 authority check |
| Stale offers accepted later | An offer lives 120 minutes, must still be needed, and only one errand per person may be open |
| Errands nag the player | Offers come only when the player asks for work; the hook is an optional `in_need` beat under phase 3 cooldowns and pacing |
| No stakes | Deadline 3 days; failure breaks the promise (bonds, feelings) and becomes `let_down` talk; delivery pays and becomes `kept` talk |
| Exploits (deliver junk, deliver twice) | Delivery must match item and quantity; the promise closes once; payment is capped by the asker's actual coin |
| Enemies hand out work | People at enemy or rival stage, or whose view of the PC is below −0.3, do not ask |

## 4. Decisions

1. **One bridge, not a quest system.** A general need-to-promise path keeps every outcome inside existing kinds (promise, fulfil, break_promise, transfer, consume, heal, claim). No new canon kind, so replay and audits are unchanged.
2. **The player asks; the world answers.** NPCs do not push errands unprompted; the narration may show the need as an optional hook. This keeps agency and avoids the quest-board feel.
3. **Offers are words, not canon.** The offer lives in the scene's speech plan (presentation metadata) and is carried into the next turn. Only the accepted promise is canon, with full terms in its wording, as debts are.
4. **Remedies are used at once.** A hurt person receiving the remedy consumes it and heals, so the coupling closes visibly.
5. **Owner decision (world density):** seeds populate only the starting city, one person per trade, so supply errands (restocking a sold-out seller from a rival) are rare until other settlements are peopled. Proposed: populate a settlement deterministically on the PC's first visit (phase 27, scalability).

## 5-8. Components, lifecycle, data

`emergence.need_of / offer / accept / open_errand / terms / willing / wording / hook_fact`. Lifecycle:

1. The player asks for work ("do you need anything?"). The speech plan calls `offer`; act `offer_errand`, with terms in `say` and `offer`.
2. The next turn's `World.last_offer` is read from the last scene's beats.
3. The player agrees. The plan calls `accept`; act `accept_errand` proposes `_promise(pc, npc, "Bring Q item to N for R copper.", due)`, and `Outcome.consent = ["promise"]`.
4. Delivery is "give Q item to N". `_give` matches the open errand and emits `fulfil` plus a `transfer` of the reward. For a remedy it also emits `consume` and `heal`.
5. If the deadline passes first, phase 22 breaks the promise and the `let_down` talk follows.

Rules hold quantities, premium 50%, minimum reward 2, due 3 days, offer TTL, refusal stages, agreement and work patterns, and hook texts.

## 9. Integration

Economy and prices (19), injuries (3), decisions and reputation (14, 22), promises, deadlines and talk (22), authority and consent (21), opportunities and pacing (3, 4), bonds and feelings on kept or broken promises (6, 15), speech plans and history (2), give parsing (1).

## 10-14. Examples, persistence, performance, cost, security

The remedy example above runs offline in the test suite: offer, agreement, purchase, delivery, payment of 3 copper, heal, kept-word talk. All state changes are canon events; the offer is presentation. Cost: no model calls; `need_of` scans the NPC's own inventory and the sellers list. A player cannot fabricate an errand: the wording is generated by code from a need present in canon, and the promise needs a live offer.

## 15. Testing

Needs from canon with a source and a payer (remedy, supply with and without a rival seller); full offer, accept, deliver, pay, heal and talk loop; agreement without a live offer or after it lapses binds nothing; promise authority with and without consent; unwilling people do not ask; a missed deadline breaks the errand and becomes let-down talk; needs appear as optional hooks.

## 16. Risks

Agreement detection is lexical; "sure" alone is not counted (deliberately conservative), so some players will need to say "yes". Need kinds are two (remedy, supply); more couplings (a message to a friend in another town, a debt one NPC owes another) are natural next steps once more settlements are peopled.

## 17-20. Roadmap, acceptance, status, recommendation

Next: group 4 audit, then phases 25-30. Live acceptance: in playtests, at least half of players who ask for work take an errand, and at least 70% of accepted errands are completed or knowingly abandoned (not forgotten). Implemented and tested offline. Adopt.
