# Wilderness encounters and events: research and plan (v1, design only)

Scope: everything that can happen outside a town, village or city: on the road, at a roadside stop, in the wild, in a cave
or ruin. Nothing here is built yet beyond what section 1 lists. Builds on the temporary road location
(docs/systems/47_survival.md section 4a).

## 0. Summary

- The engine already has six one-move encounters (bandits, stranded merchant, injured traveller, peddler, pilgrims,
  wolves) and seven day-stage road events (weather delay, toll, lame foot, lost item, travellers, ford, wolves). The
  encounters put their people at the **destination town's** edge; the road events are text plus time, coin or fatigue.
- Four systems are missing, and almost every encounter below needs at least one of them:
  1. **Hostile initiative**: nothing lets a person or beast act against the PC on its own. Bandits only stand there.
  2. **Creatures**: `creature` is a valid entity type but has no hp, attacks, behaviour or spawn table (only pets).
  3. **Encounter state over several turns**: a fight is one roll per player action; flight is narrated, not pursued.
  4. **Discoverable sites**: there is no cave, ruin, lair or shrine kind, and no way to find a place off the road.
- Recommended order: put the existing encounters at the roadside location (cheap, uses Phase 1), then hostile
  initiative + creatures (unlocks bandit ambushes and monster attacks), then discoverable sites (caves, ruins), then
  hazards, then world-pack magical content after Phase 3 (magic).

## 1. What exists (file references)

| System | Where | What it does today |
|---|---|---|
| One-move encounters | runtime/encounters.py, rules/encounters.json, called from mechanics._move | 6 kinds; chance by level (easy .15, moderate .30, realism .35); bandits not on easy; people are real NPCs (`create_entity`, `_engine: encounter`), linger by role then depart |
| Bandit demand | encounters.demand | half the PC's purse (1-20) is **narrated only**; nothing collects it |
| Wolves | encounters.scene, effects.road_bite | no creature entity; a torch prevents harm, else 0/1/2 damage by level, never the last hp |
| Day-stage road events | rules/survival.json `road.events`, survival._road_event | 7 kinds by terrain and weather; time, coin, fatigue, a lost item; no entities |
| Gathering | survival.gathering, `road.gathering` | forage, fish (needs water), hunt; weather bars them |
| Roadside location | survival.open_camp / keep_camp / road_guard / road_where | a real `loc` per stop; whoever stands there is present; nothing spawns there yet |
| Fight | rules/referee.json family `fight`, referee.py | 2d6, bands success/partial/failure, hurt 1-3; NPC at 0 hp is down, a further blow kills; PC never below 1 hp unless lethal is confirmed |
| Flee | referee family `flee` (hard) | narration only; no pursuit |
| Wounds | rules/conditions.json | bruise / wound / grave wound, body sites, healing |
| Finds | effects `discover` / `find`, referee.json `discover` | copper, bread, torch, rope, herb, arrow; one per place per day |
| Place features | effects `place.feature`, known_features | hide, cache, route, roofway, perch: claims about a place |
| Crime and bounties | watch.py, rules/law.json, theft.json, factions.json | heat, patrols, bounties for unsolved cases; "bandit" is an underworld role |
| Route danger | region.py routes `danger` 0-3 | computed per route, **not read** by any encounter chance |
| Difficulty | rules/difficulty.json | easy / moderate / realism / unset; gates bandits and survival |

## 2. Catalogue

Tier: 0 harmless, 1 costly (time, coin, an item), 2 hurtful, 3 can kill in Realism (and only with lethal risk confirmed,
as now). "Missing" names the system from section 0 it waits on: **HI** hostile initiative, **CR** creatures, **ST**
multi-turn state, **SI** discoverable sites, **HZ** hazard events, **WP** world-pack content, **M** magic (Phase 3).

### A. Hostile people
| # | Encounter | Where / when | Tier | Carried by | Missing |
|---|---|---|---|---|---|
| A1 | Bandit toll: pay, talk down, refuse, fight | any road; not easy | 1-2 | encounters `bandits`, talk, transfer, fight | collect on refusal (HI), place at roadside |
| A2 | Bandit ambush: they strike first | forest, hills; dusk, night | 2-3 | fight | HI, surprise, ST |
| A3 | Night raid on the camp (theft while asleep; a watch prevents it) | camp, night | 1-2 | theft, AWAKE_RE watch | HI (theft by an NPC at camp) |
| A4 | Outlaw camp off the road (avoid, sneak past, raid, join) | forest, hills | 2 | talk, stealth, fight | SI, HI |
| A5 | Lawful patrol checks travellers (a wanted PC is pursued) | near towns | 0-2 | watch, bounties | HI for arrest, reading wanted status on the road |
| A6 | Bounty hunter after a wanted PC | any | 2-3 | justice | HI, pursuit across stops |
| A7 | Kidnappers or slavers (Realism, campaign lines permitting) | remote | 3 | capture outcome | HI, capture consequences (combat spec section 8) |
| A8 | Two parties feuding ask the PC to take a side | any | 1 | talk, factions, quests | none beyond roadside placement |

### B. Beasts and monsters
| # | Encounter | Where / when | Tier | Carried by | Missing |
|---|---|---|---|---|---|
| B1 | Wolf pack: drive off with fire, climb, fight, flee | forest, hills, mountain; night | 1-2 | wolves (one-shot today) | CR, HI, ST |
| B2 | Bear drawn by food at camp | forest, hills; spring to autumn | 2-3 | fight, flee | CR (flees when hurt), HI |
| B3 | Boar charge | forest, plains | 2 | fight, dodge | CR, HI |
| B4 | Snakebite, poisonous insects | marsh, plains; summer | 1-2 | conditions | HZ, a poison condition |
| B5 | Giant spiders and cave beasts | caves | 2-3 | fight | CR, SI |
| B6 | Restless dead | graveyards, ruins; night | 2-3 | fight, magic | CR, WP, M |
| B7 | Troll or ogre at a bridge (talks, demands, can be tricked) | river crossings, mountain | 3 | talk, pay, fight | CR that speaks, WP |
| B8 | Dragon or great beast seen far off (a sighting, a rumour) | mountain; rare | 0 / 3 | rumours, flee | WP |
| B9 | Hunted animal turns on the hunter | any | 1 | hunt outcome | a hurt band on a failed hunt |
| B10 | Vermin spoil the food | marsh; summer | 1 | consume | HZ |

### C. Discoveries (places)
| # | Discovery | Where | Tier | Carried by | Missing |
|---|---|---|---|---|---|
| C1 | Cave: shelter, lair or passage | hills, mountain, forest | 0-3 | search, explore | SI (a lasting place, not temporary) |
| C2 | Ruin: old tower, wall, shrine | any; rarer near towns | 0-2 | search, clues | SI, find table |
| C3 | Abandoned camp or wagon, signs of attack | any road | 0-1 | search, clues | leads to A4 |
| C4 | Shrine or standing stones (a better night's rest, a blessing) | hills, plains | 0 | pray, rest | SI, a small rest bonus |
| C5 | Spring, berry patch, herbs | any | 0 | forage | water and herb finds at the stop |
| C6 | Hidden path or shortcut | hills, forest | 0 | explore | journey time change |
| C7 | Hermit's hut or lone farm (lodging, trade, rumours) | forest, hills | 0 | talk, trade | an off-road NPC home (SI) |
| C8 | Lair or nest: beasts, eggs, a hoard | caves, mountain | 2-3 | fight, theft | CR, SI |
| C9 | A grave or a body with belongings (looting the dead is a deed with consequences) | any | 0-1 | search, ownership | find table |
| C10 | Dungeon: several rooms under ground | rare | 2-3 | explore room by room | SI with sub-locations, ST |

### D. Travellers and people in need
D1 injured traveller (exists); D2 stranded merchant and cart (exists); D3 peddler (exists); D4 pilgrims (exists); D5 a lost
or runaway child (protective handling only: every minor safety gate stays absolute); D6 travellers share a fire (exists as
a road event); D7 courier with letters and news; D8 refugees fleeing trouble ahead; D9 hunter or trapper who can teach;
D10 wandering scholar or mage who can teach (Phase 3). All are tier 0 and need only placement at the roadside; D4 and D9 to
travel alongside need a companion system.

### E. Environment and hazards
| # | Event | Where / when | Tier | Carried by | Missing |
|---|---|---|---|---|---|
| E1 | Foul weather delay (exists) | any | 1 | road events | none |
| E2 | Washed-out ford (exists) | marsh, plains, forest, hills | 1 | road events | a choice: swim, wait, go round (E7) |
| E3 | Rockslide or avalanche | mountain; rain, winter | 2-3 | damage, delay | HZ |
| E4 | Lost in fog or forest | forest, marsh; fog | 1 | delay | journey time change |
| E5 | Exposure, frostbite, heatstroke | winter, summer | 1-2 | survival exposure | conditions |
| E6 | Bog or quicksand | marsh | 2 | damage, a lost item | HZ |
| E7 | River crossing: ford, swim, raft | rivers | 1-2 | choice plus roll | HZ with a choice |
| E8 | Wildfire | forest, plains; summer | 2 | flee | HZ |
| E9 | Turned ankle (exists) | any | 1 | road events | none |
| E10 | Lost item (exists) | any | 1 | road events | none |

### F. Strange and magical (world-pack only, after Phase 3)
Lights that lead travellers off the road; cursed ground (a bad night); a ley line or portal; a magical beast; an omen in the
sky; a haunted crossroads. None belongs in a realistic world by default; each world pack opts in.

## 3. The four missing systems

1. **Hostile initiative** (HI). A world step at the roadside (and later anywhere): a hostile person or beast present
   chooses to act (demand, attack, steal, flee) from its behaviour, the PC's stance and the clock, deterministically
   (`{seed}:hostile:{entity}:{t}`). Its deed goes through the existing referee and effects as an attack *on* the PC,
   with the same caps: the PC never dies unless lethal risk is accepted (the confirm or /confirm none rule stands).
   Safety: the same choke points apply to deeds aimed at the PC. Biggest unlock: A1-A7 and B1-B3.
2. **Creatures** (CR). A bestiary in rules (per kind: hp, harm, morale, what drives it off (fire, noise, food), terrain,
   season, time, level), spawned as `creature` entities at the roadside location with `_engine` events, leaving when
   driven off, sated or killed. World packs extend it.
3. **Encounter state** (ST). One small record per encounter (who, stance, round, morale) so a fight, a stand-off or a
   chase lasts several turns; flight becomes a real chance to break away. The combat design (combat_system_v1.md
   sections 1 and 5) already specifies this; build only the part encounters need.
4. **Discoverable sites** (SI). A site found by searching or exploring at a stop becomes a lasting `loc` (kind cave, ruin,
   shrine, hut, lair), placed on the route at that point, so it can be returned to. This also answers "returning to a
   roadside camp": a place part-way along a route becomes a destination. A dungeon is a site with child locations.

Hazards (HZ) are the cheap fifth: data rows like the road events, plus a choice where one makes sense (E7).

## 4. The encounter director (where it all plugs in)

One deterministic draw per roadside stop and per watch of the night, from
`{seed}:wild:{stop}:{watch}`, weighted by: route `danger` (computed today, unused), terrain, weather, season, time of day,
difficulty level, whether a fire burns or a watch is kept, how loud and how laden the PC is, and the world pack's tables.
It returns nothing, a hazard, a discovery hint, or an encounter whose people or creatures are created **at the roadside
location** (so the Phase 1 guard, presence and perception rules apply unchanged). Rules data lives in a new
rules/wilderness.json (not a replay rules file: the events carry their results, so no rules_version churn).

## 4a. Creativity and spontaneity (owner direction)

Events must not feel mechanical: the same bandits with the same demand every third stop is boring. Code still decides
what happens (so it can be validated, remembered and replayed), but what it decides must be varied, surprising and tied
to the story. Six rules for the director:

1. **Composed, not picked.** An encounter is built from parts, not chosen whole from a list: *who* (a role or beast) x
   *what they want* (coin, food, shelter, help, revenge, to be left alone, to recruit) x *their situation* (hungry,
   hunted, lost, wounded, drunk, afraid, outnumbered) x *a twist* (the bandits are starving farmers; the merchant is a
   smuggler; the wolves are fleeing something worse; the injured man is bait) x *the place and hour*. Thousands of
   combinations from a few dozen rows per part, each part with its own conditions, so the same kind plays differently.
2. **Grown from the world.** The draw reads canon first: rumours about this road, factions at odds, an unsolved crime,
   someone the PC wronged or helped, a person who left town, the season and the weather. When one fits, it outweighs a
   random part: the thief the PC let go turns up with a gang; the merchant they saved sends a caravan their way.
3. **Written by the AI when one is connected.** With a model (full mode), the director asks it to *invent* the encounter
   as structured data drawn from the building blocks the engine can carry out (people or creatures with stats inside the
   level's caps, a demand, an offer, a hazard, a find, a twist). The engine checks it (safety lines, difficulty caps,
   the world pack, what the scene can hold) and records it as ordinary events, so it is remembered and replays exactly;
   a proposal that fails a check falls back to the composer. Offline, small-model and model-free play use the composer.
4. **People decide, not scripts.** Who is met acts from their own personality, needs and fear (the existing psychology
   and relationship systems): bandits may bargain, be bluffed, flee when one falls, or ask to join; a bear may leave if
   given the food.
5. **No repeats.** What the PC has met is remembered: a kind, want or twist met recently is less likely; never the same
   kind twice running; the strange stays rare.
6. **Quiet has value.** Many stops are empty; pacing (rules/pacing.json tension) spaces danger out, so an ambush comes
   after calm, not on a timer.

## 5. Build order (each a phase with its own gate)

| Phase | Content | Needs | Effort |
|---|---|---|---|
| 1b | Director with the composer (4a rules 1, 2, 5, 6) placing encounters at the roadside; existing kinds become parts | director | ~2 days |
| 1c | Hostile initiative + bestiary + encounter state: ambushes, night raids, wolves, bear, boar; people decide (4a rule 4) | HI, CR, ST | ~3-4 days |
| 1c+ | AI-written encounters (4a rule 3), validated, with the composer as fallback | 1b, 1c | ~1-2 days |
| 1d | Discoverable sites: caves, ruins, shrines, huts; returning to a found place or an old camp | SI | ~2-3 days |
| 1e | Hazards with choices: river crossings, rockslides, bog, getting lost, exposure conditions | HZ | ~1-2 days |
| after 3 | Dungeons; world-pack monsters and the strange (F) | SI, ST, M, WP | later |

Rough figures for planning, not commitments.

## 6. Decisions for the owner

1. **Lethality.** Today the PC never dies on the road unless lethal risk is confirmed. Should ambushes (where the PC did
   not choose the risk) keep that floor (recommended), or may Realism kill without a confirm?
2. **Frequency.** Today about one stop in three has a road event. With encounters added, should the total stay near
   that (recommended), or rise?
3. **Monsters by default.** Should a world without magic get only real animals (recommended), with monsters from world
   packs?
4. **Order.** Phase 1b to 1e before small models (Phase 2), or Phase 2 and 3 first?
