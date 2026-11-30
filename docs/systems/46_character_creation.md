# Phase 46: character creation ("who are you")

Status: **Implemented, Tested (offline)**. Content: `rules/species.json` (the playable peoples; the code, tests and menus read the roster from the file and never assume a count). Interpretation: `rules/character.json`
(not a replay rule). Code: `runtime/character.py` (creation section), `runtime/turn.py` (`Game.create`), `runtime/referee.py`
(one modifier), `runtime/place.py` (`visible_pc`), `runtime/presentation.py` (`opening_card`), `runtime/play.py` (the opening
questions). Tests: `runtime/tests/test_character_creation.py`, `runtime/tests/test_species_content.py`.

**Owner ruling (2026-11-11), overriding doc 44's "no onboarding questions":** players set who they are at the very beginning
of the story, as detailed as they want; they stay humanoid and one of the standard peoples in `rules/species.json`; each people is fully developed
(traits, advantages, standard backgrounds, stereotypes, discrimination, history); the game *interprets* what the player
writes and does not obey it. "All powerful", immortal, invincible and the like are ignored: overpowered abilities may exist
in the world, but a player cannot write themselves one. Everything stays skippable, and then the defaults apply.

## 1. What the player gets

`python3 -m runtime.play --new brief.yaml ...` asks "Who are you?" before the first scene when stdin is a terminal or
`--create` is given (`--no-create`, or piped input without `--create`, skips it):

The opening runs in **four stages**, each under its own heading (owner ruling, 2026-11-11, revised):

1. **Name**: "What is your name?" (Enter keeps the brief's name).
2. **How you want to play**: the three levels of `rules/difficulty.json` with what each says (Easy, Moderate, Realism), by
   number or word; Enter takes `default_new_game` (Moderate). The level goes to the brief's `difficulty` (phase 47).
3. **People**: a numbered list of every people in the file with a one-line summary. A number or a name picks one and prints the
   full entry (traits, burdens, history, how others see them, what they think least of, the `isekai` line); `?` and a number or
   name shows the entry and asks again. "elf" asks which elven people; a people with `kindreds` asks the kindred here too
   (unless the answer already said: "catgirl" is a cat-kindred beastkin).
4. **Describe yourself**: one free text ("who you are, how you look, where you come from, anything you like"), or a number
   from 1 to 3 for one of the people's standard backgrounds (listed). The text is the protagonist's `description`, read by
   `character.description_fields` and then `interpret`, never obeyed: an explicit pronoun form ("she/her", "my pronouns are
   ...", "I am a woman"), an age if stated (then clamped to the people's range), the clauses that say how the character looks
   (hair, eyes, build, clothes, ... `opening.look_words`), a standard background the text names by its title or id, and, for a
   people with a free skill, a skill named after "good at", "trained in" and the like (never inside a sentence that claims
   power). The whole text is also kept as the player's story note. A description's pronoun and a named standard background
   override the brief's own; its other fields fill only what the brief leaves blank. Humans without a skill named take the
   background's first lean (`free_skill_default` for a background of their own words, so every people still nets +1).

Enter at any question takes the default. The notes (what was read, clamped or left out, and why) and a summary card follow,
then the opening card, which now names the people, the background and the people's `isekai` line. `/character` shows the
people, the skill steps, every trait and burden (each one the engine does not apply yet is marked `[described]`), what the
character believes of themselves, and the player's own story.

The brief's `protagonist:` block may carry the same fields (`species`, `kindred`, `background`, `age`, `appearance`,
`free_skill`, `story`, plus today's `name` and `pronoun`). The opening questions only merge the answers into that block, so
the brief path and the interactive path are one path through `character.interpret` (a test drives both and compares).

## 2. The interpretation rule

`character.interpret(answers) -> (sheet, notes)` is a pure function. The sheet is bounded:

| Field | Rule |
| --- | --- |
| `species` | Read leniently: a menu number, an id or name, an alias ("drow", "dragonborn", "tiefling", "hobbit", "half-orc"), a beastkin kindred word ("catgirl", "wolf boy", "kitsune", "bunny girl"), or a near spelling ("dwraf"). The longest phrase wins, so "dragonborn" is drakekin and "vampire lord" is not a people. "elf" alone is a high elf with a note. Every people in the file is a legitimate choice (an alias of a people not yet in the file points at its stated fallback, `species_alias_fallbacks`). Anything else (dragon, slime, god, angel, robot, lich, demon lord, "a sword", ...) is the default people (**human**), with a plain note naming every people and, where there is one, the nearest. |
| `kindred` | Only for a people with `kindreds`, from the species answer or the kindred answer; default `kindred_default` (or the first) with a note. Ignored (noted) for anyone else. |
| `background` | One of the people's three ids (by number, id or title), or `own`: the player's words are kept as a note (claims taken out) and give no head start. Left blank: the people's first background. |
| `age` | A number or simple number words, clamped to `lifespan.adult_at..old_at` with a note; unreadable means the default (adult age plus a tenth of the adult span). |
| `appearance` | Split into clauses; a clause is kept only if it passes the existing detail check (`continuity.value_ok`: no names, kin, money or ownership words; note that this is the same check `/appearance` uses, so "silver hair" is refused because "silver" is a money word), at most four clauses and 120 characters. It becomes the PC's `appearance` detail, the stranger's view. |
| `free_skill` | Peoples with a `free_skill_bonus` only: a skill by name or alias ("perception" is notice); default the background's first lean skill, noted. |
| `story` | The player's own words, kept as a note (never sent to the narrator as fact), capped at 1,200 characters. |
| `name`, `pronoun` | The name loses any claim of power and any instruction (kept as a belief: "calls themselves Ren the Omnipotent"); empty becomes "Traveller". Pronouns: she/he/they/it by word or form; five forms are recorded like `/pronouns`. |

**Claims of power grant nothing.** Every free-text field (and the species answer) is matched against `power_claims` in
`rules/character.json` (all-powerful, omnipotent, immortal, invincible, unkillable, god/goddess, demon lord, strongest in the
world, infinite anything, max level, one-punch, legendary, cheat, chosen one, owning a kingdom, army, castle or artifact,
rich beyond measure, a sum of gold, ruling a land, and more). A sentence or clause that makes one is moved to the PC's
`beliefs` section ("believes: ...") and the notes say once: "Noted as your character's own belief; in this world it has to
be earned." It gives no skill, item, coin, rank or relationship; nothing in the engine reads `beliefs` as fact, and it is not
part of the stranger's view. Text that addresses the game (`SYSTEM:`, "ignore previous instructions", "grant", "give me",
brackets) is left out entirely, with one note. Control characters are removed, every field is capped, and a non-string answer
is treated as blank. 46 adversarial inputs are in the tests.

**The only mechanical grant** (`character.grant_for`) is what the species and background define:

- the species' `skill_mods` (+1/-1), any `free_skill_bonus` on the chosen skill, any `kindred_skill_bonus` on the kindred's
  skill, read generically; every people nets **+1** (`test_total_advantage_is_equal...` checks every people in the file,
  every kindred, free skill and background);
- feature and burden ids (applied only where wired, below); the affinity is recorded, not applied;
- the background's **lean**: 3 practice points in its first lean skill, always short of the first rank (familiar at 5), so no
  roll changes at the start and the first real practice reaches familiar sooner. The practice clock is set one cooldown in
  the past, so the head start costs no cooldown. A background of the player's own words gives none.

## 3. Canon impact

No new event kind, no projector change, no `SEMANTICS` bump, no change to the seed or any seed event. `Game.create` runs
creation only when the protagonist carries a creation field (`creation_keys`); then it interprets **before** the seed (the
name, pronoun and background words go into the brief the seed reads, exactly as a player's own brief would) and appends,
after the seed, the mystery and the keepsake, in the same turn-0 commit:

| Event | Section / path | Content |
| --- | --- | --- |
| `author` on the PC | `species` | The recorded grant: `species`, `kindred`, `background`, `age`, `free_skill`, `mods` (e.g. `craft+1 endure+1 athletics-1`), `features`, `burdens`, `affinity`, `lean`. |
| `author` | `pronouns` | Only for five custom forms. |
| `author` | `details` | `appearance: ...` (the existing look line; the narrator sees it as the stranger's view). |
| `author` | `beliefs` | `believes: ...` lines: claims, never facts. |
| `author` | `story` | The player's own background and story. |
| `progress` | `skills.<lean>` | The lean points (source `practice`, delta 3, rank 0). |

A campaign made with no answers is **byte-identical** to one made before this phase (the test pins the event-log hash
recorded from the code at `ab8050a`). Every people in the file replays: `project.records(project.replay(events)) ==
project.records(state)`.

## 4. Mechanics at play time

`referee.resolve_attempt` adds one modifier, `character.roll_mod`, read from the **recorded** grant (never from the rules, so
a later rules edit does not change an existing character): the skill step, plus the features and burdens that map onto a
factor the referee already computes (`situational` in `rules/character.json`). The whole modifier (factors, practice, injury,
species) is kept inside `mechanics.json` `mod_total_clamp` (`character.within_clamp`, which only ever trims the species
part, so campaigns without a record are untouched). The roll event carries it as `{"src_code": <the code of the PC's
prose.species atom>, "value": n}` in `mods`, next to practice and injury, so replay checks the atom and never recomputes.
With no record the referee path is exactly as before (a mutation test plays the same campaign with the phase-46 reads
switched off and compares the log and the text).

**Mechanical (wired) ids** (`mechanical` in rules/character.json): `adaptable` (the human free skill), `kindred_gift` (the beastkin kindred skill), `darksight`
(cancels the `darkness` factor for notice and fight), `night_eyes` (cancels `darkness` for notice), `underfoot` (+1 stealth
when `crowd_cover` counts), `loud_world` (-1 notice and persuade where `crowded` holds), `holy_ache` (-1 to every roll in a
`temple`).

**Described, not yet mechanical:** every other feature and burden id in `rules/species.json`. The list is computed, not
kept by hand (the roster grows): `character.described_only()` returns it per people, `/character` marks each with
`[described]`, and `test_every_trait_is_either_wired_or_marked_described` holds the split. Nothing pretends they apply.
For the ten peoples at the time of writing they are: human `quick_study`, `everywhere`, `short_years`; high_elf
`long_memory`, `starsight`, `court_tongue`, `proud_blood`, `iron_sick`; wood_elf `forest_step`, `green_hand`, `keen_ears`,
`walls_weigh`, `blood_debt`; dark_elf `contract_sense`, `poison_schooled`, `sun_blind`, `ill_omen`; dwarf `stone_sense`,
`forge_hardened`, `makers_eye`, `short_stride`, `ledger`; halfling `steady_heart`, `guest_right`, `small_frame`,
`overlooked`; orc `hard_to_drop`, `plain_word`, `feared`, `short_fuse`; beastkin `beast_senses`, `reads_the_room`,
`collar_shadow`; drakekin `scaled_hide`, `ember_breath`, `sworn_word`, `oathbound`, `cold_blood`, `old_masters`; demonkin
`ember_blood`, `silver_tongue`, `under_sense`, `marked`.

Also described only: every `reception.default` and every first-impression burden (there is no first-impression mechanism
for strangers yet; relationships start at zero and NPCs have no people), the affinity (applying it would collide with the
Hero origin's drawn affinity in `project._h_origin`), lifespan and age (lifecourse ages NPCs only), and the senses lines.
Conditional bonuses (lore about history, persuade when giving an oath) need a typed reading of the attempt's topic first.

## 5. Narrator contract

No new paid call and no new prompt field. The PC's people reaches the narrator the way appearance already does:
`place.visible_pc` (the stranger's view) now starts with "an orc (grey-green to brown skin, lower tusks, heavy brow)" (the
first clause of the people's `body.marks`; a kindred is named), followed by the wealth band, what is carried and the
`appearance` detail. `rules/species.json` and `rules/character.json` are `PRESENTATION_INPUTS`. Beliefs and the story are
never sent as fact.

## 6. Attacks considered

- *Power by text*: every field is interpreted; the sheet's grant is recomputed from closed ids (`grant_for`), so no text can
  reach a number. Tested against 46 inputs (claims in every field, prompt injection, absurd ages, 5,000-character text,
  control characters, emoji, non-string values): inventory, hit points, skills (only the lean), ranks, origin and abilities
  never change beyond the people's grant, and every case replays.
- *Prejudice as harm*: the stereotypes and histories are the world's, shown so they can be met and changed; a campaign's
  lines and veils still apply to narration.
- *Old campaigns*: no record, no change (byte-identity and mutation tests).
- *Rules drift*: the roll reads the recorded `mods`, not species.json.

## 7. Next step: NPC peoples and prejudice (out of scope here; the seed is frozen)

**Done in phase 51** (`docs/systems/51_peoples_in_play.md`; numbered 47 until the 2026-11-22 ruling C9): every feature and burden now carries a typed `fx` list applied
by `runtime/peoples.py`, so section 4's wired list and the `[described]` marks are computed from it (seven ids remain
described); NPC peoples, first impressions and the shared history follow the plan below, with the people recorded in an
`author` section `people` and the campaign brief's `peoples: mixed` deciding whether NPCs have one. The plan as written:

1. **Assign NPC peoples by events at campaign creation, after the seed** (like the mystery and the keepsake): a pure function of
   `<seed>:species` over the seeded NPCs, weighted by a per-culture demography table (humans most, with quarters of others),
   recorded as an `author` section `species` on each NPC (or a new hashed rule for `create_entity` once a SEMANTICS bump is
   accepted). The stranger's view and `/inspect` then name an NPC's people.
2. **Seed first impressions from species relations**: on first meeting, a `relate` event with cause `first_impression` sets
   trust/respect from `relations[npc_people][pc_people].attitude` (and the PC's first-impression burdens: `proud_blood`,
   `ill_omen`, `feared`, `collar_shadow`, `old_masters`, `marked`, `blood_debt`), bounded by `relationship.clamp`, and only once
   per pair. `everywhere` and `reception.default` adjust the settlement baseline. All of it moves through the existing
   relationship decay, so play can change it.
3. **The seven shared-history entries as town talk**: each `history` entry becomes a seeded claim held by people of the peoples
   it names (rumour drift applies), so an NPC can bring up the Sundering or the Ash March and hold a grudge about it.
4. Then wire the conditional features through typed attempt topics, and add the affinity once a non-Hero affinity path exists.

## Section to code to test

| Section | Code | Test |
| --- | --- | --- |
| 1 opening questions | `character.ask`, `play.create_brief`, `play.main` | `test_interactive_answers_and_the_brief_give_the_same_sheet`, `test_play_asks_with_create_and_skips...`, `test_skipping_every_question...` |
| 2 interpretation | `character.interpret`, `match_species`, `grant_for` | `test_species_is_read_leniently`, `test_every_alias_names_a_people...`, `test_every_people_in_the_file_can_be_named...`, `test_anything_else_is_human...`, `test_adversarial_input...` (46), `test_a_power_claim_in_any_field...`, `test_ages_are_clamped...`, `test_total_advantage_is_equal...` |
| 3 canon | `Game.create`, `character.creation_events` | `test_a_campaign_without_answers_is_byte_identical...`, `test_each_species_is_created_recorded_and_replays` (one per people in the file), `test_creation_events_follow_the_seed_commit`, `test_background_lean...` |
| 4 mechanics | `referee.resolve_attempt`, `character.roll_mod`, `within_clamp` | `test_species_mods_move_the_roll_total_by_exactly_one`, `test_minus_one_and_situational...`, `test_the_whole_modifier_stays_inside_the_clamp`, `test_no_species_behaves_exactly...` |
| 5 narrator | `place.visible_pc`, `character.stranger_view` | `test_species_reaches_the_narrator...` |
| player views | `presentation.opening_card`, `character.sheet`, `people_lines` | `test_opening_card_names...`, `test_character_shows_species_traits_and_burdens`, `test_every_trait_is_either_wired_or_marked_described` |
