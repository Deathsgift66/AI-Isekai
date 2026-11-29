# 20 World Consistency

Phase 20 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `consistency.py`, `mechanics._move`, `psychology.py`, `referee.py`, `turn.py`, `narration.py` · Rules: `rules/law.json` · Tests: `test_p20_consistency.py` (7)

## 1. Executive assessment

Earlier phases made individual changes lawful (conservation, bounds, stale-write checks, the effect whitelist, discovery budgets, routes and travel time). What was missing was the world's own law at the level a player notices: shops have hours and some doors are locked, a pack has a limit, the world's whole state must be lawful after every turn, the referee should know the campaign's rules of magic, and narration must not invent towns or people. This phase adds those, and makes the state check fail a turn closed.

## 2. Ideal player experience

The market stalls are shut at night; the warehouse is locked; the guildhall admits you only if a friend inside vouches. You cannot carry thirty ropes. Magic that the world says is rare does not answer a casual spell. The narrator never mentions a "Grimhold gate" that does not exist. If something unlawful ever slipped through a bug, the turn is refused rather than saved.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Places open at all hours to everyone | Site hours (day, night, always) and access (public, paid, members, invited, locked); friends inside vouch for members-only places |
| Unlimited carrying | Item weights and a carry limit applied to purchases and discoveries |
| Unlawful state after a turn | `check_state` on the staged world: dead actors acting, people at non-places, hp out of range, negative stock, obligations naming unknown parties; any finding fails the turn with nothing written |
| Magic beyond the world's rules | Campaign rules passed to the referee as `LAW` lines; the effect whitelist has no magical effects in any case |
| Invented geography and people | Mid-sentence proper nouns checked against entities, calendar, sacred and local words |

## 4. Decisions

1. **Fail closed at the turn level** in addition to per-event checks, so cross-event inconsistencies cannot commit.
2. **Paid places are treated as open** for now; entry fees as a transaction need a consent step that phase 21 defines.
3. **Proper-noun check is repair-level**, because legitimate names (a horse, a song) can appear; it triggers rewriting, not refusal.

## 5-8. Components and data

`open_now`, `entry`, `carry_weight`, `can_carry`, `check_state`, `invented_names`, `known_names`, `law_lines`. Rules: hours windows, access policies, item weights, carry limit, allowed proper words. Contract continuity gains `known_names`; World gains `law`.

## 9-20. Integration, examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Integrates with movement (1), referee (3), psychology (14), continuity (9). Examples in section 2. The state check is one pass over entities and open items per turn. No model calls. Tests: hours and access rules; locked places refuse entry in play; carry limit on purchases; invariant failure leaves the head unchanged and the request failed; violation detection; invented names; law lines reach the referee. Risk: physical law is coarse (no weather effects on travel, no injuries limiting actions beyond referee factors). Live acceptance: zero unlawful states across a 10,000-turn soak; fewer than 1 invented name per 200 scenes after repair. Implemented and tested offline. Adopt.

## Round 4 decision: search yields coin once a week (G14)

`rules/referee.json` `discover.per_location_per_week` (1) caps finds per location over any 7 days, on top of the per-day cap; `referee.discover_budget_left` applies to the grammar `search` and to model-proposed `discover` effects alike.
