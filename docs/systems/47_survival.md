# Phase 47: survival (Realism)

Status: **Implemented, Tested (offline)**. Code: `runtime/survival.py` (all logic), single-line hooks in `runtime/turn.py`,
`runtime/mechanics.py`, `runtime/referee.py`, `runtime/continuity.py`, `runtime/narration.py`; the opening and the switch in
`runtime/character.py` (`ask`, `description_fields`) and `runtime/play.py`. Tunables: `rules/survival.json` (not a replay
rule). The switch: `rules/difficulty.json` + `runtime/difficulty.py`. Tests: `runtime/tests/test_survival_switch.py`,
`test_survival_needs.py`, `test_survival_road.py`, `test_survival_soak.py`.

Owner direction (2026-11-11): hunger, fatigue and the road as a hardship, chosen at the start like a hard mode; every action
has consequences; full freedom; hard but fun, never busywork; model output never writes canon; no paid calls; with the mode
off the game plays exactly as before. Revised the same day: the switch is one of three difficulty levels, and survival runs
only on **Realism**.

## 1. The switch

| Level | Survival | Set by |
| --- | --- | --- |
| Easy, Moderate | off | the opening's second question, the brief's `difficulty:`, `runtime.play --difficulty <level>` |
| Realism | on | the same, or `--hard` |
| none recorded | off (every campaign made before this, every test world) | - |

The level is campaign meta (`difficulty`), written by `Game.create` only when the brief carries one; the opening's default is
`default_new_game` (Moderate). Survival runs iff `difficulty.on(game, "survival")`. In Realism `Game.create` appends one
`author` event (the PC's `survival` section, "counted from now") to the turn-0 commit, after everything else.

`/difficulty` shows the level and what each switches; `/difficulty <level>` changes it with a recorded log entry (an
`author` patch on the PC's `difficulty` section, "Moderate to Realism at <date>"). Changing **to** Realism starts the clocks
at that moment (a fresh `survival` record); changing **away** writes the record with `mode: off`, after which nothing more is
written and the roll penalty is 0. A change is refused while the PC is on the road. `/status` shows the body in words.

**Off means nothing.** Every hook returns before reading anything unless the flag is on (`turn.world` sets `w.survival`;
the step, `reply`, `journey_question` check `active`; `roll_mod`, `cue`, `allowed_body` read a record that does not exist).
`test_with_survival_off_a_60_turn_session...` plays a 60-turn scripted session (meals, sleeps, waits of days, a journey
there and back) on unset, Moderate and Easy, and again with every phase-47 hook replaced by the identity: the event logs and
the shown text are identical. `test_the_hooks_are_never_entered...` makes the inner functions raise and plays 40 turns.
The phase-46 byte-identity hash (`test_a_campaign_without_answers_is_byte_identical_to_before`) still holds.

## 2. Canon design: one record, ordinary events

No new event kind, no projector change, no `SEMANTICS` bump. Two choices were weighed:

- *Derived from the log alone* (last meal, last sleep): the projected `state["events"]` keeps no payloads, so a per-turn
  derivation would query the store for every turn's history and could not cite one atom for the roll.
- *Chosen: a record plus ordinary events.* The PC carries an `author` section `survival`, rewritten (retcon) whenever it
  changes: the two loads (hours-equivalent) as of a reference time `at`, the stages last told, the last meal and sleep,
  hunger harm owed back, collapses and an open journey. Between writes a load grows at the plain awake rate, so the record
  plus the clock gives the state at any moment (`loads_at`). What moves a clock is an event the turn writes anyway or that
  the survival step stages through existing kinds:

| What | Event (existing kind) |
| --- | --- |
| Eating carried food | `consume` of an edible itype (`hunger.edible`: bread) |
| A meal bought | `transfer` from the PC `for: meal` (the one-meal-one-charge rule of the world audit holds: "eat the meal" after "buy a meal" charges nothing and is not a second meal) |
| Foraging | `discover` of one bread at the PC's place, then its `consume` (inside the referee's per-place-per-day discover budget) |
| Sleeping | the wait's `time_pass` with reason `the PC sleeps: full|partial|poor[, exposed][, where]` |
| Travel | `time_pass` "the PC is on the road ..." per day-stage, and the arrival `move` |
| Hunger harm, its mending | `damage` (`source: hunger`), `heal` (`source: fed again`); active wounds get `condition` events with a later `heals_t` |
| Forced sleep and its cost | `time_pass` with the PC as target; a `consume` of copper if robbed |
| Collapse and rescue | `time_pass` (PC target, rescuer actor), `transfer` of coin `for: care` to the rescuer, `promise` "Repay N copper to X." (a real debt: `mechanics.debt_owed` reads it) |
| A toll, a bed on the road, a torch burned, a thing lost | `consume` |

The PC-affecting events the step stages are world acts (like an estate after a death) and are marked authority-checked;
the journey's own walking and camping are the move's `time_pass` and `move`, inside the move intent's ledger.
`project.apply` never reads `rules/survival.json`, so the file is **not** in `REPLAY_RULES`; replay re-applies the events
and the record as written. Weather stays a pure function of `(seed, day)` (`calendar.weather`), so it is already a canon
fact anyone can read; the sleep reason records `exposed` when it mattered. Existing weather text is unchanged.

## 3. The clocks

**Fed** (one clock: thirst is folded in; in a settlement water is free and drunk without asking, on the road the faster road
rate stands for it). Stages by load: well-fed 0, peckish 8, hungry 30, starving 72. Rates per hour: awake 1, asleep 0.5, on
the road 1.5; an attempt of the work or craft family adds 3 hours, a fight 2. A meal resets the load to 0.

**Rest.** Stages: rested 0, tired 18, exhausted 32. Rates: awake 1, road 1.5; work/craft +2, fight +2. A sleep of at least
5 hours sets the load to the place's residual: full 0, partial 6, poor 10 (+6 exposed to foul or cold weather); a shorter
sleep is a nap (load minus twice its hours, not below the residual). A wait of 12 hours or more that is not a sleep counts as
days awake and nights asleep rough; one of 20 days or more (a season of rest) is provisioned.

**Where one sleeps.** One's own room (a rented room counts, `home.is_home_here`) is full rest; an inn's common-room floor is
partial if the innkeeper is absent or does not distrust the PC (`relationships.axes` trust ≥ 0), otherwise the PC is turned
out (poor); anywhere else is rough (poor), exposed when outdoors in rain, snow or cold (≤ 4 C). "I sleep", "nap", "camp",
"lie down", or a wait until morning that starts at night is a sleep.

**Effects.** Roll penalty from the record's stages: hungry -1, starving -2, tired -1, exhausted -2, summed and floored at -2
(the roll schema caps one modifier at ±2), then trimmed into `mechanics.json` `mod_total_clamp` with `character.within_clamp`.
The roll's `mods` entry cites the code of the PC's `prose.survival` atom, so replay checks it and never recomputes.
Starving: each day starving costs 1 hp (`damage`) and pushes active wounds' healing back a day (slower healing); when the next
day would leave the PC at 1 hp, the PC **collapses** instead (below). Fed again, the hp hunger took comes back.

**Forced sleep.** Past 40 hours' load, each hour awake carries a chance that sleep takes the PC (4% plus 1% per hour past
the limit, at most 50% an hour, compounded over the turn's hours): staying awake for days is possible, and costly. The PC
sleeps 6 hours where they are: at home or an inn, nothing more; in a public place with `crime`, `shadow`, `crowd` or `trade`
tags, a thief may lift up to 5 copper (deterministic draw); where the watch stands, a watchman moves the PC on.

**Collapse, never death.** The engine kills the PC only after a risk the player confirmed under standard mortality
(phase 41), so starvation never does. A collapse costs 12 hours; the PC is found and fed by someone at the place (an
innkeeper, a chapel keeper, ... first), else someone in the same town; the care costs 8 copper, paid from the purse first and
the rest owed as a promise due in 14 days. On the road, travellers who find the PC take what coin there is and no debt is
made. Ignored again and again, collapses repeat; the PC lives (`test_starving_ends_in_collapse...`).

Every stage change is told once in plain engine text after the scene ("You are hungry now: it will tell on what you do until
you eat."); a meal after hunger and a night after weariness are told too. An innkeeper at the PC's place, seeing the PC grow
hungry or starving, says what a meal costs (words only: buying stays the player's).

## 4. The road

In Realism a move between settlements (today one turn, one `move` of 7-68 hours) is walked by **day-stages**:

1. "I travel to X" asks once (a confirmation of kind `journey`): days on foot, the towns on the way, how many days of food
   the PC carries, nights in the open. **yes** goes straight through; **stages** stops at each day's end; anything else stays.
2. Each stage walks up to 10 hours (a remainder of 3 hours or less is walked on); the day ends early or late at a town on the
   route when one lies near (a bed at its inn for 4 copper, full rest; without an inn or coin, a barn, partial); otherwise the
   PC camps rough, exposed if the day's weather is foul or cold, unless a carried torch is burned for a fire. Travellers met
   on the road share their fire (partial rest).
3. Each evening the PC eats one carried loaf; with none, they forage (by terrain: forest 30%, plains and hills 20%, marsh
   15%, mountain 10%, plus a people's forage gift) or go to sleep hungry.
4. A deterministic draw per stage (35%) may bring a road event, by terrain and weather: foul weather (4 hours lost), a toll (2
   copper, or 2 hours round), a turned ankle (3 hours), a lost item (one carried good), travellers, a washed-out ford (5
   hours), wolves (an exposed night). Every one is bounded: an unprepared traveller arrives hungry, tired and poorer, not dead.
5. The journey stops at a stage end when the player chose stages, or when the PC is starving or exhausted. While a journey
   is open the PC is **on the road**: canon keeps their `loc` at the place they set out from until they arrive (one `move`, as
   today) or turn back; nobody there is with them (`world.present` is empty), nobody comes or goes in their scene. The PC
   plays on a **road scene** (section 4a); going on, camping and turning back (walked home over the distance covered) are
   the road's own answers.
6. Arrival tells it truthfully: "Three days of walking, two nights out; one night you went to sleep hungry; 2 copper spent
   on the way." The narrator also gets each day (`the journey, told truthfully: ...`).

With survival off, travel is exactly as before.

Example (seed `road47`, Relford, 27 hours of walking by way of Nimotham):

- Prepared (4 loaves, a torch): "Three days of walking, two nights out; 2 copper spent on the way. You come to Relford." —
  /status: "Fed; you last ate yesterday afternoon. Rested."
- Unprepared: "Three days of walking, two nights out; one night you went to sleep hungry; 2 copper spent on the way. You come
  to Relford." (You are getting peckish.) — the tests compare the fed loads of the two.

## 4a. The road scene (travel, phase 1)

**Persistent location vs active location.** Canon's `loc` stays at the place the journey began (one `move` on arrival).
The *active* place is the road. Where the journey stands still at a turn's end (a stage's end, a forced stop), the turn's
survival step opens a **temporary road location**: an ordinary `loc` entity of kind `roadside` (`create_entity`), named for
the road ("the road to Relford"), with that stretch's terrain, whether a stream runs beside it, `road`/`outdoors`/`wild`
tags, the traveller, the journey's ends and its stop (`origin>dest@minutes walked`). When the PC goes on, turns back or
arrives, it is closed (`status_change` active to closed) and the next stop opens a new one: at most one is open per PC, and
none outlives the journey as a live place. A closed one stays in canon with whatever was left there. Before the first stop
is opened (the turn that sets out, an old save) the same stretch is shown as a transient view whose id is no entity's.
`turn.world` sets the active place as `w.road`; `World.here()` returns it; `World.present()` is whoever is at the roadside
location (nobody yet); `World.places()` lists only the journey's two ends and the map's settlements, never a street or shop
of the town left behind. Old saves need no migration: they hold no roadside location until their next stop.

**What can be done out there.** Ordinary deeds run through the normal interpreter, referee and effects against the road
scene: look around (the road, the hour, the weather, water), rest, camp ("make camp" is a camp's sleep), eat and drink from
the pack, cook and craft with carried tools and materials, sharpen and mend carried gear, practise a skill, read what is
carried, sing, search, forage. **Fishing** needs water on this stretch and **hunting** open country (every stretch is);
`rules/survival.json` `road.gathering` lists the weather that bars each (thunderstorm, blizzard; fog for hunting; snow for
foraging). A success finds a day's food, eaten at once and told plainly.

**What cannot, and is answered free.** Town services (buy, sell, rent, store, work for, trade), anyone not in the road party
(by name or "the <role>"), a built thing the road does not have (a door, a bench, a well), a walk anywhere but on or back,
and fishing or hunting the land here cannot give (no water, the weather).

**The guarantee.** Two layers, so no path through the interpreter, referee or effects can reach the town:
1. `turn.stage` runs `survival.road_guard` on every proposed event of the action while the journey is open: an event that
   changes or involves anything but the PC, what they carry, or something new is refused whole (`RoadRefused`, told as
   "Out here on the road you can only use what you carry; <town> and everything in it are behind you."). A thing set down is
   never left in the town. The journey's own `move` and the world's `_engine` events (encounters) pass.
2. Every event the PC takes part in while on the road happens at the roadside location (`survival.road_where`, from
   `turn.stage` for the action and `turn._raw` for the world and body steps; private and placeless before one is open), so
   perception (which reads `local`/`public` events by place) shows it only to whoever is at that roadside, never to the
   town; and witness lists of town comings and goings skip a PC who is out on the road (`survival.away_on_road`). Which
   turns count as on the road is decided once per turn (`Game.road_turn`: on the road when the turn begins and still when
   its first action ends), so a turn that arrives is the town's from the arrival on.

**Built for later, not built now.** A travelling companion or someone met on the road is an NPC whose `loc` is the open
roadside location: they are then present, addressable, perceive what happens there and are in the guard's allowed set,
with no new rule. Road combat is the ordinary fight path against them; magic is an ordinary deed at the roadside. None of
these needs a permanent road location.

Foraging, fishing and hunting draw on the roadside location's own daily find budget, never the town's.

**Known limits.** Returning to an earlier (closed) roadside location is not built: journeys run between settlements, so a
point part-way along a road cannot yet be a destination. Encounters still meet the PC on the road into the destination town
(runtime/encounters.py), not at a roadside location. Setting a thing down is not an offline verb anywhere (in town either);
when a referee does place one, it stays at the roadside. Reading has no time cost yet.

## 5. Peoples

A tiny adapter (`survival._traits`) reads the PC's recorded feature and burden ids (`character.recorded`) and works without
them. `rules/survival.json` `peoples`: `deathless_frame` (vampire) has no fed clock (fatigue stays; the vampire's thirst is
another system's); `short_stride` (dwarf) and `land_legs` (merfolk) walk a fifth longer; `ember_blood` and `mountain_born`
are not exposed by cold (wet still counts); `green_hand` and `scavenger` add 25% to foraging. Carrying limits
(`small_frame`, `great_frame`), merfolk drying and cold-blooded roll penalties are not applied here.

## 6. Player and narrator

`/status`: "Difficulty: Realism. Hungry; you last ate yesterday morning. Tired; you last slept last night." (words, never
numbers or bars; on the road it adds how far there is still to go). The narrator gets one line in the place the PC's fresh
wounds go (`turn._wound_lines`): "Your body now: hungry: an empty stomach, a little light-headed; tired: heavy limbs, slow to
think". The prose check (`continuity.check_prose`, new `body` argument, only in Realism) lets truthful mentions pass and
marks invented hunger or weariness on "you"/"your" (hungry, starving, stomach growls, exhausted, weary, yawning, ...) as
`body_unsupported` (repair) unless the record or this turn's beats give it. Collapse and forced-sleep beats open only the
falling, waking and coming-to verbs (`prose.INVOLUNTARY` hurt, rest, arrival).

## 7. Tunables (`rules/survival.json`)

Hunger stages, rates, labour and fight hours, penalties, edible goods, harm and heal-delay hours; fatigue stages, rates,
penalties, minimum sleep, nap factor, residuals, exposure, forced-sleep threshold, chance and length; long-wait and season
spans; sleep words; outdoor kinds; keeper role and trust; exposure weather and cold; forced-sleep robbery and watch tags;
collapse floor, length, cost, due days and rescuer roles; road stage hours, stretch, camp length, inn price, forage chances,
fire good, the road-event table and chance; peoples; the engine texts.

## 8. Deliberately not simulated

Separate thirst meter, water skins, spoilage and cooking; daylight on the road (a stage is walked whenever it starts);
carrying limits by people; mounts, carts and caravans (the route's `cart` hours and caravans do not exist yet); new goods (a
bedroll or cloak would change every seeded stock list, so the torch is the only camp good); an innkeeper's meal on credit
(the offer is words; buying is the player's); NPC hunger. Income is not part of this phase (world audit item 5): the
sensible-player soak gives the PC 200 copper.

## 9. Section to code to test

| Section | Code | Test |
| --- | --- | --- |
| 1 switch | `difficulty.py`, `turn.Game.create`, `play.main`, `character.ask`, `survival.command` | `test_the_brief_sets_realism...`, `test_the_flag_and_hard...`, `test_the_opening_asks_how_to_play...`, `test_difficulty_command...`, `test_with_survival_off...` (3), `test_the_hooks_are_never_entered...`, `test_interactive_answers_and_the_brief_give_the_same_sheet` |
| 2 canon | `survival.record`, `step`, `_write`, `_stage_plan` | replay equality in every survival test |
| 3 hunger | `pieces`, `advance`, `Clock`, `_harm`, `_mend` | `test_hunger_stages...`, `test_a_bought_meal...`, `test_carried_bread...`, `test_a_people_that_needs_no_food...`, `test_food_mends...` |
| 3 fatigue | `sleep_quality`, `mark_sleep`, `_forced_sleep` | `test_fatigue_stages...`, `test_where_the_pc_sleeps...` (2), `test_ones_own_room...`, `test_exhaustion_ends_in_sleep...` |
| 3 effects | `roll_mod`, `referee.resolve_attempt` | `test_penalties_reach_the_roll...` |
| 3 collapse | `_collapse` | `test_starving_ends_in_collapse...` |
| 4 road | `journey_question`, `reply`, `journey_outcome`, `away` | `test_a_prepared_and_an_unprepared...`, `test_the_question_is_asked_once...`, `test_by_stages...`, `test_turning_back...`, `test_camping_on_the_road...` |
| 6 player, narrator | `status_text`, `cue`, `allowed_body`, `body_claims` | `test_status_says_it_in_words...`, `test_the_narrator_gets_the_body...` |
| long play | all | `test_a_hard_mode_life_of_150_turns...` (3 seeds), `test_a_sensible_player_never_collapses...` (5 seeds, 30 days), `test_a_negligent_player_suffers` (2) |
