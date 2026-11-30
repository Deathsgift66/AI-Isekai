# 19 World Simulation

Phase 19 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `world.py`, `project.py` (`economy`, `rumor` kinds), `index.py` (place layer), `turn.world_life`, `psychology.py`, `speech.py` · Rules: `rules/world.json` · Tests: `test_p19_world.py` (5)

## 1. Executive assessment

Autonomy (16) moves people; this phase moves the town. Three slow processes run whenever time advances: trade (stock and coin change daily, prices follow scarcity), talk (public incidents become claims witnesses hold, the rest of town hears by evening, and neighbouring towns hear later), and news (a faction whose clock fills becomes public knowledge). Everything is a canon event and reaches the player only through the knowledge systems.

## 2. Ideal player experience

Buy out the baker's bread and the price climbs; come back in two days and she has restocked. Strike someone in the market and by evening the whole town has heard; travel to the next town and the story got there first. When the River Company finally stops its barges, everyone is talking about it. None of this is narrated as omniscient summary: people know it because they saw it or heard it.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Static economy | Daily restock bounded by coin and maximum stock; seeded daily sales |
| Prices that never respond | Price scales with the seller's stock between 0.6 and 2.0 times base |
| Instant omniscient gossip | In-town dwell (3 hours), road travel time plus dwell, two hops at most |
| Secrets spreading as gossip | Only public and local claims spread; secrets move only by tell |
| Repeated incidents flooding talk | The same incident on the same day is one claim |
| Simulation cost | Trade only in the player's settlement (level of detail), at most three days per settle; rumors are few and computed from claims |

## 4. Decisions

1. **Economy as bounded daily events** (`economy`, changes limited to the trader's own inventory) rather than full supply chains; enough for scarcity and recovery without a market model.
2. **Rumors use the place layer** that `knows()` already queried (phase 12), so residents "heard" without one belief row per person.
3. **Incidents carry an origin** (place and time) on the claim, from which arrivals are computed deterministically.

## 5-8. Components and data

`price`, `economy`, `notable`, `spread`, `faction_news`; `Game.world_life`. Claims gain `origin {place, t}` and kinds `incident`, `faction_news`. State `place_claims[place][claim] = {arrived, hops}`; index `place_claim` rows for the settlement and its sites. Rules: restock, sales, scarcity, dwell times, hop limit, statement templates.

## 9. Integration

Knowledge (12: `knows` layer 3), recall (8), speech (2: prices), psychology (14: prices), autonomy (16: same settle pass), consequences (22: reputation from rumors), emergence (24: rumors and scarcity create situations).

## 10-20. Examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Examples in section 2. Fully replayed; the live index equals a rebuild. A few dozen events per day at seed scale. No model calls. Tests: scarcity prices; daily trade within bounds; incident with witnesses, delayed spread in town and to a neighbour, residents at the rumor layer; faction news; replay and index parity. Risks: rumors do not distort yet (the design's variant chains); production has no inputs; only the player's settlement trades. Live acceptance: in a 300-turn playtest players encounter consequences of their public acts in other towns. Implemented and tested offline. Adopt.
