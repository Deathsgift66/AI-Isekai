# 43 Faction Strategy and Politics (38C2-C3)

Phase 43 · Status: **Implemented, Tested, Integrated (offline)**

- **Modules:**
  - `factions.py`
  - `offscreen.py` (the daily advance runs factions)
  - `speech.py` (exposing a scheme, accepting an invitation)
  - `mechanics.py` (amends)
  - `turn.py` (`faction_standing`, `/standing`)
  - `consistency.py` (curfew, barred halls)
  - `psychology.py` (banned goods)
  - `project.py` (`faction` kind)
- **Rules:** `rules/factions.json`
- **Tests:** `test_p43_factions.py` (10)

## 1. Executive assessment

Factions are institutions. Each has a treasury, influence per settlement, offices, laws and a standing with the PC. Once a week of world time, each faction with no plan in hand (and not resting after the last one) picks one from a typed plan library. Plans run step by step inside the daily advance (phase 40), so they go on off-screen and are caught up on return, exactly.

Every step announces itself before it acts. Its signal is town talk at the faction's home, made when the step starts. Its effect lands when the step ends, at least a day later.

The player can expose a scheme, make amends, or join. Offices are won by influence. Laws are passed only by a plan step and bind from that event on. The model narrates signals and visible steps; it never picks a plan, a target or an effect.

## 2. Ideal player experience

Carts are loaded at the docks day and night for the River Company. A few days later, Company men are leaning on the stallholders, and bread grows scarce and dear. The PC heard the talk and tells the gate warden what the Company is up to. The scheme falls through, the Company is wary of the PC, and the Chapter is pleased.

Months later the Chapter wins the council seat and proclaims a curfew. From that night on, the market streets are closed after dark.

## 3. The plan library

| Plan | Who takes it up | Steps (signal → effect) |
| --- | --- | --- |
| Corner the market | Trade and guild factions with coin, where goods are sold | Stockpile (carts at the hall; −20 coin) → squeeze (stallholders leaned on; sellers' stock halved) → sell dear (+45 coin) |
| Win the council seat | Any, by nature, with coin, not holding it | Gifts (+10 influence) → endorsement (+5) → vote (the most influence wins; a sitting holder keeps the seat on a tie) |
| Pass a law | The holder of the council seat | Proposal → enactment. Faith and watch factions pass a curfew; guild and trade factions ban goods sold outside their mark. |
| Retaliate | Standing ≤ −30 | Warning (word sent to the PC) → shunning (members' resentment +1) → barring from the hall for 30 days |
| Recruit | Standing ≥ 30, not yet invited | Approach: an invitation sent to the PC |

Plan selection:
- **Score:** the nature weight (`kind_goals`) × seeded opportunity (0.5-1) × 0.9 risk, among plans whose preconditions hold in canon.
- **Precedence:** standing plans (retaliate, recruit) come first.
- **Pace:** after a plan ends, a faction rests 14 days.

## 4. Standing and counters

| Event | Standing |
| --- | --- |
| The PC exposes the faction's scheme | −25 (rivals +10) |
| An errand fulfilled for a member | +10 |
| The PC hurts a member | −15 |
| Copper given to a member while the faction is hostile | +1 per copper, up to 0; ends a reprisal once above −30 |
| Joining | +20 |

The counters:
- **Expose:** tell someone outside the faction, naming it and the scheme, a signal the PC holds of its current step. The plan ends, and the listener now holds the signal.
- **Amends:** give coin to a member.
- **Join:** after an invitation, say so to a member. The PC's `faction` and `faction_rank` are set.

`/standing` lists the factions the PC has dealings with: hostile, wary, neutral, warming or well disposed, and membership.

## 5. Laws

Laws live on the settlement (`laws`: id, text, by, `from_t`). The projector refuses a law whose `from_t` is not its own event's time, so no law can bind retroactively.

- **Curfew:** `consistency.entry` refuses public sites during the law's night parts, except exempt kinds (inn, temple or gate) and the PC's own room.
- **Banned goods:** sellers decline those goods.

Both apply only from the passing event on.

**Laws bind townsfolk too (owner decision D6).** Tunables in `rules/watch.json` `npc_law`; the code is `watch.py` (exemptions, defiance, the curfew's hold on the timetable, penalties) and `offscreen.py` (breaches, detection, rulings), so near and far towns run the same rules.

- **Exemptions:** offices (the watch's own roles keep the night), licences (a midwife called out, an innkeeper in their own house) and faction rules (members of the faction whose law bans a good may sell it: "no rope sold but the Company's").
- **Keeping the curfew:** `place.scheduled` sends anyone not exempt indoors in the curfew hours (their own roof if it is one, else the inn or another exempt house), unless they defy it that night.
- **Defying a law:** one fixed, seedless draw per person, law and day (the timetable and the advance must agree), against a chance from traits (low caution and honesty, high assertiveness and temper), needs (a night trade such as a fence; a courtship; poverty, for contraband) and record (deterrence), capped at 0.5. A trader who keeps a banned-goods law neither restocks nor sells those goods.
- **Detection:** the watch where it happened (0.6), a night-duty watch member on rounds through the streets (0.12), or a neighbour who was there and noticed (0.2, more for the curious), who tells the watch as often as people report crimes (`report_base` and traits). Contraband: the watch at the stall, or a buyer who talks (0.05).
- **Consequences:** the existing case and sentence events, on the PC's ladder: a warning first, then a fine growing with the record, paid to the watch member as a transfer, then the cells (2 days) for a habitual breaker or one who cannot pay. Contraband is taken. A neighbour who told thinks the less of them (respect −1), and a spell in the cells is town talk. A ruling on a broken law never settles a theft or a wound (`watch.settled_until` ignores law cases), but it is on the person's record.
- **Cost:** none while no law is in force; under a curfew one timetable look per person per night, under a ban one draw per trader per day. No per-minute simulation.

**Membership (QST-10, QST-11).** A faction that bars the PC from its hall puts them out at the same time (a new `expel` step; the projector accepts a member leaving only the faction named). A barred PC is not taken back while the bar lasts. Two factions homed in one settlement are rivals (`factions.rivals`): a member of one is neither invited nor taken by the other. Joining a faction elsewhere is a `leave` of the old one, at a cost of 40 standing with it, then the `join`, at rank 1.

## 9. Integration

- Off-screen life and its exact advance (40).
- Rumour spread and drift (19, 35): signals and news are talk.
- Knowledge (12): the PC hears signals; exposure is a `tell`.
- Errands (24) and consequences (22) feed standing.
- Consistency (20) and psychology (14) enforce laws.
- The watch (39) and lifecourse (41) share the advance.
- Codex factions (31) show the talk heard.

## 15. Testing

- Same seed, same plans; a 120-day advance equals four uneven spans in treasuries, plans, influence, standing, offices and laws.
- Every step's signal is made at its start, and harmful effects land a day or more later; a hostile faction's reprisal ends in a real bar.
- Standing gates reprisals and invitations: none at 0; an invitation at +50.
- Preconditions hold (treasury, office, an existing law).
- A sitting holder keeps the seat on a tie.
- Exposing a scheme in play ends it, moves standing both ways, passes on the signal, and replays.
- Joining after an invitation; `/standing` shows membership.
- Amends calm a reprisal.
- A curfew binds from its event and not before; a law cannot be backdated; banned goods are refused.
- The projector keeps faction events to their own fields, offices and laws.

## 16-20. Risks, roadmap, status

Factions act only where they are homed, and are caught up when the PC is in that town. That is the level-of-detail rule. A faction-to-faction feud plan, harbourmaster and watch-captain offices, and a PC rank ladder within a faction are natural extensions of the same library.

Acceptance: every harmful plan step is foreshadowed, and players report counterplay in over half of faction conflicts. Implemented and tested offline. Adopt.

## Round 4 decision: dues (G10)

On the first of every month each faction homed in the advanced town earns `dues_per_member_monthly` (`rules/factions.json`) per living member, as a `faction` event with step `dues`, never above `treasury_cap`. Before this, a faction that spent its treasury below the cheapest plan stayed idle for good (all events fell in the first decade). After it, factions plan and act through 100 years of season rests (about 700 faction events a decade, against 90 in decade 0 only). Newcomers (phase 41) may join a faction, so a faction is not left without members.

## Causal S1 (2026-11-20)
Harm to a member moves the faction's standing only once a member other than the victim holds the news and can tie it to the PC (`Game.faction_knows`), never straight from the blow. Each harm is weighed once (counted by its step's summary); a blow already weighed by the pre-S1 rule in its own turn is never weighed again. Errands for members still count at once.

## S1 fix (2026-11-20)
Each harm is weighed once by its key ("[EVT-...]" at the end of the standing step's summary), read from the steps in history, never from who knows it now. A step written before keys (67d8eae) stands for the earliest harm with its wording.
