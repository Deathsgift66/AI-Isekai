# Phase 51: the peoples in play

Status: **Implemented, Tested (offline)**. Content: `rules/species.json` (`fx` on every feature and burden, `roles` on
every people), `rules/peoples.json` (the fx vocabulary, conditions, places, audiences, topics, materials, the NPC table;
not a replay rule), `rules/calendar.json` `moon`. Code: `runtime/peoples.py` (the one interpreter), with one-line hooks in
`referee.py`, `conditions.py`, `mechanics.py`, `progression.py`, `consistency.py`, `effects.py`, `inspection.py`,
`codex.py`, `speech.py`, `psychology.py`, `turn.py`, `play.py`, `calendar.py` (`moon`, `next_full`). Tests:
`runtime/tests/test_peoples_traits.py`, `test_peoples_npcs.py`, `test_peoples_soak.py`.

Owner direction (2026-11-11): "wire all the traits and give NPCs species. Dwarves make the best miners and blacksmiths."
Bounded: no overpowered character; vampires and werewolves are kept in check by their burdens and are few and hidden;
model output never writes canon. Gated by the campaign's difficulty (`runtime/difficulty.py`): burdens only where
`weaknesses` is on, every judgement by people (first impressions, regard cues, law burdens) only where `prejudice` is
on, once-a-day gifts `difficulty.daily_uses` times a day. A burden with a softer and a harder reading writes
`{"moderate": a, "realism": b}` and `peoples.lv` picks by level (realism: the thirst every 2 days, the sun every 5 minutes).

## 1. One vocabulary, one interpreter

Every feature and burden carries `fx`, a list of typed effects (`rules/peoples.json` `fx_kinds`): `roll_mod`, `sense`,
`knows`, `time_factor`, `severity_shift`, `first_impression`, `reception_floor`, `carry_factor`, `travel_factor`,
`cooldown_factor`, `daily`, `need`, `exposure`, `forced`, `reveal`, `invite_required`, `cannot`, `oath`, `law`,
`immune`, `night_mending`, `ageless`, `grant`. Conditions (`when`/`unless`) are facts the engine already has or can read
cheaply: time of day, open air (`place.open_air`), the sky (`calendar.weather`), the local temperature, the settlement's
terrain and water, the place kind (consecrated, cramped, a forge, a private home), the referee's chosen and present
factors, the attempt's words (`topics`), the target's role and people, who is hostile, armour carried, the PC's look
(hidden horns), the full-moon night (`calendar.moon`, a 28-day sky the same in every campaign), an unmet need, a broken
promise (the existing promise machinery), a temper, a night's chains. An id is mechanical when its fx list is non-empty and
every kind is implemented (`peoples.wired_ids`); `character.json` `mechanical` is computed from that at import, so
`described_only()` and the `[described]` mark stay truthful.

| Hook | Where | What the event carries |
| --- | --- | --- |
| roll | `referee.resolve_attempt` -> `character.roll_mod` -> `peoples.roll_mod` (inside `mod_total_clamp`, `species_mod_range`) | `{src_code: the PC's species atom, value}` in the roll's mods |
| knows / time_factor | `peoples.adjust` on the proposal | the roll's difficulty, the time effect's minutes |
| wound | `conditions.from_damage` -> `peoples.shift_severity` (material from the damage source and the attacker's role) | the condition's kind and `shifted: [ids]` |
| impression | the turn's peoples step, on first meeting (no relationship before the turn) | `relate` events, reason code the species atom |
| travel / carry / practice | `mechanics` move, take; `effects` give/discover/hand-over; `progression.rested` | the move's minutes; the refusal; the progress event |
| threshold | `consistency.entry` | the refusal |
| speech | `turn._play` -> `peoples.refuse_speech` (a false own name; denying an open promise) | nothing is committed |
| clocks | the turn's peoples step (before injuries): sunlight, dawn mending, moonrise, temper, a broken promise felt, a need coming on | `damage`, `condition`, `roll`, `author` (`moon`, `moods`, `revealed`), `claim`/`learn`, `relate`, and a beat |
| gifts and needs | `/gift <id> [who or words]`, `/feed <who>` / `/feed <who> pay` / `/feed animal`, `/restrain` | `author` (`gifts`, `fed`, `restraint`), `damage`/`condition`/`relate` (ember breath), `transfer` (paid blood) |
| information | `/inspect` (consecrated ground, tomorrow's wind, a read of the room, an exact value), `/character` (needs, gifts left, the moon) | nothing |

No new event kind, no projector change, no `SEMANTICS` bump. Replay never reads `rules/species.json` or `rules/peoples.json`.

**The vampire.** By day `-1` to every roll; outdoors under an uncovered sky a `damage` event (source `sunlight`) per 10
minutes exposed (5 on realism), at most 3 a turn, never past 1 hp. The thirst: unfed past 3 days (2), `-1` a day to every
roll (cap 1, 2 on realism), and Beguile and Night-gifted stop. `/feed` drinks from someone who trusts or likes the PC, from
someone paid 5 copper who is not hostile, or from an animal where there are animals (it holds a day); anything else is
refused with a clarification, never a silent taking, and anyone else present sees it (`revealed`, fear +1, trust -1). A
fed vampire's wounds short of grave are due at dawn. A private home (a manor) admits them only on a resident's welcome
(trust or affection 1). Strangers see a human (`stranger_view`) until revealed.

**The werewolf.** On the three full-moon nights, at moonrise (19:00), unless chained (`/restrain` that day) or far from
people (a waypoint): an endure roll (`roll` event); anyone present sees the change. On a failure the engine picks, from
`(seed, day)`, a fright (fear and a rumour), a killed animal (a rumour its owner holds), torn property (a rumour), or the PC
hurt (2 damage, never past 1 hp); never anyone's death. `-1` to every roll but a fight on a full-moon night.

**The fae.** A false own name, or denying a promise they hold open, in typed speech is refused. A broken promise not made
good stops Glamour (drakekin: Ember breath) until a later promise to the same person is kept. An iron-bound door (forge,
warehouse) needs a welcome. They feel a promise to them break.

## 2. NPCs of a people

A brief with `peoples: mixed` (`runtime.play --new` sets it unless `--humans-only`; a brief that does not say is all
human, so every pinned test world is unchanged) records, after everything else of turn 0, an `author` section `people` on
every NPC: a pure function of `<seed>:species:<id>` over `population.per_thousand_in_a_human_town` times the role's fit
(`roles.excel` 8, `common` 1.5, `rare` 0.25, otherwise 1; fae a quarter as likely; merfolk only in a settlement on the
coast; at most one vampire, one werewolf and one fae to a settlement). The section has no colon (no details reader takes it
for a look line); a vampire or werewolf is written `human ~<code>` and passes as human everywhere. Townsfolk who come into
canon later (populated towns, newcomers) get theirs in the same turn; a child takes a parent's. NPC regard for each other
is seeded where the seed made a relationship; the shared history becomes claims (`kind: history`, learned as a people's
own story) held by two of the peoples it names, told when asked ("What happened in the Ash March?").

Measured over 50 peopled worlds (1,405 NPCs): human 73.0%, halfling 4.3, beastkin 3.8, half-elf 3.1, half-orc 2.7, dwarf
2.4, goblin 2.4, orc 2.0, gnome 1.6, the rest under 1% each; the median town over 70% human; dwarves 10% of smiths (6 of
61) against 2.4% of everyone.

**Best at their trade.** An NPC in a role their people excel at, for a skill in `roles.skill_bonus`, teaches one rank
further (`peoples.teach_extra` in `psychology.decide`): a dwarf smith still teaches a PC who is practiced in craft, where a
human smith says the rest comes with practice. The speech plan's voice card says "people: a dwarf; a master of the trade".

**Regard.** On first meeting, `peoples.impression` sums the NPC's people's attitude to the people the PC passes for (+1
for one's own people, not for humans) and the PC's first-impression traits, floored by a reception floor, within +-2,
recorded as `relate` events through the existing system, so deeds move it (a cold -2 is back to 0 after two days of help).
The voice card carries a closed regard cue ("regard by people: cold (Karn Dural, nine hundred drowned)").

`/codex` and `/inspect` name a person's people once the PC has met them or is with them; a hidden kind only once revealed.

## 3. Still described (no fx; each needs an engine fact)

`sworn_word` (NPC credence of a sworn promise; also `test_character_creation.py::test_character_shows_species_traits_and_burdens`
pins a `[described]` mark on the drakekin sheet), `true_name` (no true-name/use-name split, no record of who heard the PC's
name), `cannot_leave_it` (no typed "unexplained device" on a place), `no_hearth` (no guest-right, kin-band or clan
protection to be excluded from), `slow_to_start` (no surprise or initiative order), `claimed` (no temple-order agent),
`debt_bound` (no typed record of favours the PC accepted).

Read in part (the fx covers the main clause; the rest needs a fact the engine lacks): `small_frame` (tall folk's tools
are not -1 until fitted), `guest_right` (warmer halflings, no free bed), `too_big` (lodging costs as usual), `blood_debt`
(no kin-band call), `feared` and `kicked_first` (no watch suspicion), `silver` (heavier, not slower to mend), `hunted`
(no temple or bounty hunter acts), `collar_shadow` (persuading officials, not a court), `marked` (a cooler guard, no brand
demanded), `iron_bane` (-1 to craft at a forge, not burns), `held_to_it` (cooler after a broken promise, not twice as
fast), `deathless_frame` (`ageless` holds by construction until the survival layer, which must read it). The halfling's
carrying limit is not applied when an NPC buys from the PC (`psychology.decide`, another phase's file).

## 4. Attacks considered

- *Power by gifts*: a gift is a closed effect (a +1 boon for its minutes, a step of mending, a look, a singe of 1 harm
  that never kills); no gift creates coin, items or obedience; uses are counted in canon per day.
- *Prejudice as harm*: bounded (+-2), recorded, moved by deeds, off on easy.
- *Leaking a hidden kind*: the record is a code; the stranger's view says human; contracts and `/codex` are tested clean.
- *Old campaigns*: no record, no change (a mutation run switches every hook off and compares the log and the text).

## Section to code to test

| Section | Code | Test |
| --- | --- | --- |
| 1 vocabulary | `peoples.IMPLEMENTED`, `wired_ids`, `character.CC["mechanical"]` | `test_every_fx_kind_in_the_file_is_implemented_and_documented`, `test_described_only_is_truthful_and_short` |
| 1 hooks | `roll_parts`, `adjust`, `shift_severity`, `impression`, `travel_minutes`, `carry_limit`, `cooldown_factor`, `threshold`, `refuse_speech` | one test per kind in `test_peoples_traits.py` |
| 1 vampire, werewolf | `step`, `_clock`, `_moonrise`, `_feed`, `_gift` | `test_vampire_day_thirst_and_threshold_cycle_in_play`, `test_feeding_on_a_willing_donor...`, `test_werewolf_moon_cycle...`, `test_a_lost_moon_night...` (4), `test_restrained...` |
| 1 balance, difficulty | `lv`, `flags_of` | `test_balance_...`, `test_vampire_by_day_and_werewolf_at_full_moon_are_worse_off...`, four gate tests at four levels |
| 2 NPC peoples | `draw`, `weights`, `npc_events`, `creation_events`, `teach_extra`, `voice_line`, `seen_people` | `test_peoples_npcs.py` |
| soak | all | `test_peoples_soak.py` (3 seeds x 100 turns) |
