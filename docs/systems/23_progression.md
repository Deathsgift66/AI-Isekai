# 23 Progression

Phase 23 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `progression.py`, `referee.py` (practice modifier), `mechanics._attempt` (practice), `psychology.py` (teach), `speech.py` (request routing), `project.py` (`progress` kind), `turn.py` (rank-up line, `/progress`) · Rules: `rules/progression.json` (hashed into `rules_version`) · Tests: `test_p23_progression.py` (7)

## 1. Executive assessment

A persistent world needs the player's character to change over months of play, or the game stops being about them. The usual answers are experience points and levels. They turn a story game into a grind, they reward repeating cheap actions, and they let a model hand out "you feel stronger" without any rule behind it. Here growth is earned only by doing things that the rules actually resolve, it is bounded and auditable, and its effect on later play is a small, visible modifier on the same dice that decide every attempt. Everything else that matters (friends, places, standing, means) already lives in canon and is simply read back.

## 2. Ideal player experience

You fail to climb the mill wall twice and the third time you make it; a while later, one plain line: "Your climbing and running has grown: familiar." You ask the stallholder to teach you how to haggle, spend an hour at her stall, and come away with the basics; after that she says the rest comes with practice. Searching the same stall forty times in a row teaches you nothing more than searching it once an hour would. `/progress` tells you what you have become: skills by name and rank, who counts you a friend, how many places you know, your coin, and what is said of you here.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Grinding cheap actions | At most one gain per skill per in-game hour; easy tasks stop teaching once a skill is familiar |
| Invisible or arbitrary growth | Every gain is a `progress` event caused by the roll or the lesson; a rank gained is shown in one line |
| Model-granted power | Only the projector-validated `progress` kind writes `skills.*`; skill names come from the referee list; steps are bounded |
| Power creep that breaks challenge | Five ranks, thresholds 0/5/15/35/70; modifiers 0/+1/+1/+2/+2, recorded in the roll as an audited mod |
| Teaching replaces play | Teaching gives +3 and takes an hour, needs a willing teacher whose role covers the skill, and stops at "practiced" |
| Number-heavy presentation | Rank names, not numbers; players can ask for `/progress` but are never shown points |

## 4. Decisions

1. **Use-based skills, no XP or levels.** Growth follows what the player actually does, so a talker becomes persuasive and a climber becomes agile, without a class choice up front.
2. **Failure teaches more than success** (2 vs 1), and hard or extreme attempts add 1. This rewards attempting difficult things, which is what makes stories.
3. **The practice clock is canon** (`practiced_at.<skill>`), so the hourly limit replays exactly. The projector checks the clock never moves backwards or into the future.
4. **The modifier cites its source.** The roll's `mods` holds `{src_code, value}` pointing at the skill atom, so causality and audits can show why a roll succeeded.
5. **Teachers are people.** Teaching is a phase 14 decision, so trust, feelings, reputation (22) and the teacher's own goals decide it. The role-to-skill map is authored in rules.
6. **Rejected:** stat points, perks, gear scores. They suit combat-centred games; this one is words-only and social, and those systems would add rules the referee then has to respect everywhere.

## 5-8. Components, lifecycle, data

`progression.points / rank / rank_of / mod / rested / practice_gain / event / teaches / rank_ups / summary`. Lifecycle: the referee rolls with the practice modifier, then `_attempt` adds a `progress` event (cause: the roll) when practice is due. A teach request goes through `decide`, which yields a `progress` event with `source: taught` and `teacher`. After staging, `rank_ups` compares the PC before and after and appends the line to the turn's note. Data: PC `skills.{skill}` (int), `practiced_at.{skill}` (minute). Event `progress {entity, skill, delta 1..5, source practice|taught, teacher?, rank?}`.

## 9. Integration

Phase 3 referee (skills, rolls, mods), phase 14 decisions (teach), phase 2 speech (request routing), phase 22 reputation (a feared brawler finds no teacher), phase 11 causality (progress caused by rolls), phase 15 relationships and phase 19 world (summary). Phase 24 can use ranks to unlock opportunities.

## 10-14. Examples, persistence, performance, cost, security

Example: three failed climbs over three hours (2+2+2) give 6 points, rank familiar, +1 to the next climb. Persistence is canon events; replay is identical (tested). Cost: no model calls; one atom lookup per roll. A player cannot assert growth in text; only rolls and lessons produce `progress`.

## 15. Testing

Rank thresholds and gain rules (failure, difficulty, easy cap, hourly clock, unknown skills); twelve searches across hours raise "eye for detail" to familiar with a told rank-up, causes on every gain, and identical replay; an hourly limit across eight consecutive searches; the roll modifier cites the skill atom and adds exactly +1; projector rejects unknown skills, mismatched deltas, non-PC entities and a clock in the future; teaching gives the basics, takes an hour and stops at practiced; `/progress` reads canon.

## 16. Risks

Gain rates are authored and unmeasured: live playtests should show the first rank-up within the first hour of play and "skilled" only after weeks. The role-to-skill map covers common roles only; unmapped roles cannot teach. The `other` skill (model referee catch-all) can grow, which may feel vague.

## 17-20. Roadmap, acceptance, status, recommendation

Next: emergent gameplay (24). Live acceptance: in a 300-turn playtest, at least one rank-up per 60 turns of active play, and fewer than 10% of players report grinding. Implemented and tested offline. Adopt.

## Round 4 decision: daily practice cap (G15)

`rules/progression.json` `daily_practice_cap` (3) limits practice gains per skill per game day, on top of the hourly rest. The count is kept on the PC as `practice_today.<skill> = [day, n]`, written by the `progress` event. Teaching is not capped. Reaching expert in one skill now takes days of play, not 84 turns.
