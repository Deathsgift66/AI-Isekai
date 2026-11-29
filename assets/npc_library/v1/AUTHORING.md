# Authoring an NPC template

## Master standards and preflight

Before authoring, consult `MASTER_GENERATION_STANDARDS.md`, `NAMING_CONVENTIONS.md` and the species entry in `naming_standards.json`. These standards supplement the category documents and canonical species definitions; the binding rulings are `docs/systems/DECISIONS.md` NPC-01..NPC-16. Production is gated by the automated checks and independent reviews, not by owner approval per batch. Authors receive the compiled role contract plus the relevant standards only. Category-specific approved quotas override generic cohort defaults where applicable; unresolved conflicts block the affected role. Run `python3 assets/npc_library/v1/master_quality_audit.py` in addition to the existing validator. The read-only preflight does not replace semantic review, approved role contracts or pair evidence.

Read this and the character schema, then the applicable category document under `trope_standards/`. Category-specific approved requirements override general appearance and cohort defaults; do not use deleted profiles as examples. Every character is one
JSON file (id `npc-<slug of full name>`), valid against `schema/character.schema.json`. Files are foldered by the
person's primary role, which is the FIRST id in `identity.roles` (put the occupational slot role first, overlays after):
`NPC/<NN-section-title>/<role-name>/<full name>/<id>.json`, for example
`NPC/32-political-factions-diplomacy-and-espionage/diplomatic-ambassador/Example Name/npc-example-name.json`. You may write the file
anywhere under `NPC/` and then run `python3 assets/npc_library/v1/npc_library.py relocate` from the repository
root, which moves every file to its proper folder. A household is `households/<hh-id>.json`:
`{"id", "name", "kind", "members": [ids], "home", "shared": [things held in common], "note", "economy", "routine", "traditions", "goals", "tensions", "reputation", "history", "external_connections": [{"id": npc_or_household_id, "relation": description}]}`. Text fields must describe the actual household; an empty list is appropriate for no shared property or external connections. The household validator checks shape, membership, references and placeholders; the independent reviewer checks plausibility.

## What a template is

A template fixes a person's default identity, look, temperament and history. It is not campaign state. Nothing in it is
known to anyone in a campaign until an instantiation step seeds it; `history.facts` are the only statements meant to
become claims, each tagged `public`, `local`, `private` (close circle only) or `secret`. Do not script how the person
reacts to the player; describe tendencies and let the engine decide.

## People, not roles

- Most people are ordinary. Few are beautiful, few are secretly powerful, few had a tragic childhood. Include the plain,
  the unpleasant, the content, the mediocre and the incompetent. A person's wants should be theirs: rent, a daughter's
  marriage, a rival's stall, a bad knee.
- `personality.traits` are the engine's eight, integers from -2 to 2. Spread them: no two characters in a unit may share
  a vector, and most people have at least one -2 or 2 and several 0s. The prose must agree with the numbers.
- `personality.engine` is what the game's psychology and speech code reads when a template is instantiated
  (`runtime/psychology.py`, `rules/psychology.json`, `runtime/seed.py`); it must agree with the prose:
  `values`: exactly three, most important first, from loyalty, order, mercy, profit, pride, faith, freedom, family,
  knowledge, safety (what the person acts on, not what they claim); `fears`: one or two from "being found out",
  "poverty", "losing standing", "dying unremembered"; `shows_emotion`: "never in public", "only to family" or
  "to anyone, loudly"; `slant` toward strangers: neutral, suspicious, hopeful or bitter; `tic`: one small verbal habit
  in a few words (as "counts things", "trails off", "ends sentences with questions"), different for each person.
- `public_face`, `private_self` and `contradiction` must say different things. The contradiction is a real tension
  between belief and conduct, not a quirk.
- Depth by `tier`: `major` (rulers, leaders, signature figures; 600+ character biography, 3+ facts, 3-5 speech samples),
  `named` (most people with a trade; 350+, 2+, 2+), `extra` (background people; 200+, 1+, 1+). Speech samples show the
  voice; they are not catchphrases and must not repeat across characters.
- Every character is unique. Given names may recur, within the frequency limits the naming validator enforces (NAMING_CONVENTIONS.md, `naming_standards.json`); exact full names never repeat. Generic cohort diversity and rating suggestions are advisory; reviewed role-specific contracts and age/species safeguards take precedence. Within one role, no two people share the same eight trait values, or the same people, gender, hair colour and eye colour together. Give each person a different face, body, voice, trouble and want; do not reuse a plot device (secret ledger, dead spouse, hidden debt) inside a unit.
- Names: follow NAMING_CONVENTIONS.md and the validator's uniqueness and frequency limits; invent original names within the culture's rules, never from a fixed list. Before writing a file, check that the path does not already exist.
- Original characters only. No names, costumes, signature looks, lines or life stories of existing fiction.

## Ratings (owner definition, 2026-11-23)

- **PG**: ordinary dress and scenes, fit for any age. Every minor is PG in every field.
- **PG-13**: mature but not daring: scars, wounds, blood and grime of battle, a grim or frightening look, fashionable adult
  dress, a low bodice or cleavage, a large bust or bare arms and shoulders, a shirtless labourer.

## Lessons from review (binding)

- Most people have no secret. In a unit of eight, at most two may have a `secret` fact, and at most one each of: a sealed
  or unread letter, a hidden debt or mortgage, forged or hidden papers, a death they feel guilty for. Several people
  should simply be content, bored, busy or petty, with wants like a better pitch at market.
- Overused devices, at most one of each per unit and none if the role's claims file already shows it: secretly paying someone else's dues or debts; quietly fudging the books to help the poor; an adult who secretly cannot read; an unanswered or unopened letter; a hidden hand tremor; a leaking roof; an audit or inspector coming.
- Every hook is backed by a fact in the same file. A `public` or `local` fact never states what a `private` or `secret`
  fact hides (a false name's public fact gives only the false name). Nothing in `others` or hooks may show knowledge the
  person has no way to have.
- The numbers and the prose agree: someone who never asks for help is not pride 0; someone who reads other people's
  letters is not honesty 0 or above.
- Write faces differently. Do not reuse "large round eyes", "mobile brows", "sitting on the bed's edge", "at the frame's
  edge". Each expression and contextual view must reflect this particular person.
- Speech samples are things said in a situation, not maxims. No "I'm not X, I'm Y" jokes, no aphorisms.
- Plain prose only: no authoring notes ("as medieval hose"), no filter wording ("full-coverage", "opaque", "modest" as
  a label), no reference to earlier versions or ratings of the character. Describe clothes as clothes.
- `negative` lists name wrong hair, wrong props, wrong setting. They never contain exposure or body terms, for anyone;
  for a minor they must not contain "slipping", "neckline", "adult", "immodest" or anything of that kind.
- Keep the hairstyle in `constraints` consistent with `appearance.hair` unless the scene gives a reason, and keep
  `height_cm` and the height in `master` identical.
- An adult must read as an adult: do not write an adult as "little", girlish or looking eighteen or younger.

## Calendar and hooks (NPC-27, permanent)

- Weekdays are the canonical ones of `rules/calendar.json`: Moonday, Tyrday, Midweek, Thornday, Freyday, Market,
  Restday (one word, capitalised: "Restday", not "rest-day"). Never a real-world weekday (Monday ... Sunday) and never
  an invented day name (Firstday, "fifth-day", "Marketday") anywhere in the profile: schedules, routines, histories,
  dialogue, hooks and image prompts alike. Validate fails on real weekdays and ordinal day names and warns on any other
  capitalised "-day" word that is not canonical.
- No generic stand-in for a weekday either: "rest day", "rest-day", "restday", "chapel day", "temple day", "sabbath",
  "every seventh day", "the first/last day of the week" are errors. Write "on Restday", "every Restday", "Moonday".
  Ordinary phrases that name no weekday pass: "a day of rest after the harvest", "the first day of the month",
  "every seven days".
- Every hook is backed by an explicit `history.facts` entry: the biography alone never backs a hook. The fact shares a
  name or at least two content words with the hook, and carries every specific the hook states: numbers, quantities,
  durations, deadlines, concealments ("has not told", "secretly"), suspicions and promises. Write the fact first, then
  the hook from it.
- The same goes for word quantities and time expressions; each needs the same or an equivalent expression in a fact
  (errors otherwise). Examples, hook -> fact that backs it:
  - fractions: "half the children learned to read from her" -> "taught half the children of Sellreach to read";
    "the dam has halved the stream" -> "the dam took half the stream"; "a third gone" -> "a third of it spent".
  - counted time and coin: "ten winters" -> "ten years" (year, winter, summer, harvest are equal); "in a fortnight"
    -> "in two weeks"; "eight silver" -> "eight silver".
  - relative, anchored and recurring time: "next year", "tomorrow", "last winter" -> the same phrase; "by midsummer"
    -> "by/before/until midsummer"; "past midwinter" -> "past/after midwinter"; "every winter" -> "every winter".
  - exclusivity and completion: "the only honey", "nobody but him" -> a fact with "the only"/"nobody but";
    "already written their names" -> "has already written ..."; "will not take another winter" -> "another winter";
    "his years guarding barges" -> "twelve years guarding barges".
  "A third time" and "a third complaint" are ordinals, not fractions; "half-elf" and "half-brother" are not quantities.

## Coin and feasts (NPC-29, permanent)

- Coin is the currency of `rules/economy.json` only: copper, silver, gold ("four silver", "ten copper"). Never a
  real-world coin as money: shilling, penny/pence, farthing, groat, guinea, ducat, florin, crown ("two crowns",
  "silver crowns", "a crown a week"), mark ("a silver mark", "ten marks of silver"), sovereign ("gold sovereigns").
  Context decides, so ordinary words pass: the crown of a head, a royal crown, a braid wound into a crown, a kiln mark,
  a pound of flour, a sovereign ruler, oat groats, a penny-whistle (instrument name). "Penny adventure books" and
  "a penny in the shilling" are coin and fail.
- Named feasts come only from `rules/place.json` (`festivals`: Thaw Day, the Seed Blessing, the Flower Fair, Long
  Light, Harvest Home, the Reaping Fair, the Lamp Vigil, the Midwinter Feast; `local_fair.names`). Real-world religious
  feasts and holidays are errors: Michaelmas, Lady Day, Christmas, Easter, Candlemas, Lammas, Whitsun, Martinmas,
  Halloween/All Hallows, Midsummer Day/Eve. "Midsummer" and "Midwinter" alone are seasons and pass. Any other
  capitalised "<Name> Day", "-mas" or "-tide" name is a warning: use a registered festival or describe the day. A hook may look forward (what may happen next) but never invents a past event; a past-tense hook
  naming a person or place found in no fact or biography line is flagged for review. Keep hooks consistent with the
  character's relationships, motivations, occupation and culture, and with the other files of the household.
- Repetition across the library is reviewed (warnings): the same liked or disliked food, hobby, side-character given
  name (in more than two profiles) or stock plot device ("lives with her sister", "never mentions it again", "red to
  the ears", "secretly kind"; `repetition_standards.json`). A food or hobby counts under its head phrase and under a
  near key that drops serving vessels, cooking methods, temperature, word order, plurals and play or spectator verbs,
  so the same dish or pastime in other words pools ("grilled squid" / "squid grilled on a skewer"; "goat ribs
  roasted" / "goat ribs slow-roasted"; "plays knucklebones" / "knucklebones for coppers"; "refereeing the dockhands'
  wrestling bouts" / "wrestling at the fair rings"). A bare staple ("bread", "oatcakes", "fish", "anything boiled")
  never pools on its own. Distinctive regional ingredients listed in `repetition_standards.json` (`food.ingredients`,
  e.g. lingonberries) count wherever they appear in a food. Vary them. Shared ordinary interests (fishing, bread,
  gardening) are fine when personalities, motives and histories differ: the independent reviewer may accept such a
  warning in the review record (`accepted_repetitions`, REVIEW_RECORDS.md; accepting either key of an item accepts
  both); errors are never accepted.
- Concepts (batch-7 review; `contracts/repetition_concepts.json`): one hobby, food or possession in any wording counts
  once per profile across `living.hobby`, `food.favourite`, `food.disliked` and `living.possession` (kites flown,
  built or owned; a skiff, dinghy or coracle rowed or raced; bantams or show hens; naming clouds; hazelnut cakes or
  bread; razor clams; reed or pan pipes). Three or more profiles warn (`concept.max_profiles` 2 in
  `repetition_standards.json`); a reviewer accepts one as `concept:<id>`. Batch 1-6 users are grandfathered by id
  in that file and count toward the cap. Add a concept with a must-flag and a must-not-flag test when a review finds
  a pastime, dish or object repeated in different words.
- Saturated and banned devices from the batch lessons live in `contracts/saturated_devices.json` (id, label,
  severity, cap, field paths, patterns, ruling) and are checked by `validate` (`production_npc30.device_findings`).
  Ear notches and ear marks (a notched, nicked, torn, bitten, flopped, bent or scarred ear, or one carried lower) are
  a hard error in appearance and visual constraints; a birthmark or tattoo below or behind the ear, a pierced ear and
  hat slits for ears pass. The rest warn in every profile that uses them once more than `max_profiles` (2: at most one
  other profile) do, naming the matching field for the reviewer: a grandparent's heirloom as the possession, a
  possession bought with first wages or fees, a nephew as rival or successor, a divorced partner living with a
  sibling, a shy character who never asks for pay or a fair price, gruff with a concealed kindness, a missing or
  crooked little finger, counting under the breath, "came west with a drove", a hurdy-gurdy hobby. Patterns are
  context-bound (a nephew who is not a successor, a grandmother mentioned outside the possession, "will not ask for
  help" all pass). Add a device there with a must-flag and a must-not-flag test when a batch lesson saturates one.
- Grandfathering (owner decision 2026-11-26): profiles of batches 1-4 approved before these device and near-key
  repetition checks are listed by id under `grandfathered` in `contracts/saturated_devices.json` (per device) and
  `repetition_standards.json` (per "<label>:<key>"), noted "approved before NPC-30 device checks; owner may order
  retro-fix". They are not reported, but they count toward every cap, so any profile not listed (new units, and
  a listed profile that adds a different device) is enforced; ear marks stay an error for every unlisted profile.
  Never add an id to these lists to silence a new profile. Framing errors are not grandfathered.
- Mannerisms are each character's own (batch-6 lessons; `contracts/mannerism_families.json`,
  `production_mannerisms.py`, checked by `validate`). The engine tic, habits and speech gestures are compared across
  profiles; a profile's tic restating its own habit counts once. Concept families (taps a thing and listens; greets
  or talks to animals by name; greets or asks after everyone by name; scores things out of ten; dusts flour off the
  hands) and normalised verb:object keys ("pushes her spectacles up" -> push:spectacl) warn in every user once more
  than 2 profiles (the profile and at most one other) use them. Plain body language (hands, head, chin, ears ...)
  and plain speech verbs are never keyed. Two items of different profiles with nearly the same content words
  ("slaps her knee when she laughs" / "slaps his own knee when he laughs") are a hard error. Batch 1-5 hits are
  grandfathered by id under `grandfathered.items` ("family:<id>", "key:<verb>:<object>", "copy"); they count toward
  the caps. Add a family there with a must-flag and a must-not-flag test when a review finds a new repeated tic.

## Portraits, adult terms, concealments and premises (NPC-30, permanent)

- Slot 05 (`emotional`) `clothing` is an exact, character-for-character copy of slot 01 (`master_portrait`)
  `clothing`, and slot 05 never carries `wardrobe_change_reason`. The emotional portrait changes only expression,
  posture and fitting surroundings; hairstyle, physical
  features, clothing and accessories stay as in the primary. Copy the string; do not paraphrase it. Hard error.
- Adults are described in adult terms in their own descriptive fields (identity, appearance, personality, visual
  prompts), whatever the rating: "young man", "young woman", "the young fox-kindred clerk", never "boy", "girl",
  "lad", "lass", "child", "kid" or "youngster" for the adult themselves ("The shy elf girl at the herb row" -> "The
  shy young elf woman at the herb row"; "A homesick village lad" -> "A homesick young man from the village"). These
  stay: the past ("as a boy", "when she was a girl", "boyhood"), other people ("a baker's boy", "every child in
  Lesnice", "the pot-boy"), similes ("like a boy"), speech and quoted address ("calls everyone 'my lad'"),
  history facts and hooks, kid leather, and a minor's own profile. The check also reads `history.reputation` ("the
  shy hare girl" fails) and the adult's own group: "shares a loft with three other girls", "a bed in a dormitory of
  hill girls", "one of the stable lads", and, for a young adult (apparent age 30 or under), a plural naming her own
  culture or workplace ("hill girls", "desk girls"). A head cook's "kitchen girls" and a possessive type ("a farm
  girl's love of colour") pass. Hard error.
- What people call an adult is adult too (batch-7 review): `identity.aliases`, `identity.titles`,
  `identity.preferred_name` and naming phrases in the adult's own fields ("known on the quay as ...", "the drovers
  call him ...", "nicknamed ...") never put a juvenile noun at the head of the name: "Dimpsey's girl", "the post lad",
  "the bakehouse girl", "Dimpsey's Girl" all fail. A past name ("the mill girl (as a child)", "once the ferry girl"),
  another person ("Mother of the lane boys", "the girl's shadow"), a bare quoted address ("calls him 'boy'") and an
  opening place phrase that still names him ("At Pennarloch, the quiet post lad" fails) are read as such. Batch 1-6
  alias hits are grandfathered by id in `contracts/adult_terms.json` ("owner may order retro-fix"). Hard error.
- A hook asserting a concealment or omission ("has told no one", "nobody knows", "no one at the hall knows", "has not
  told", "kept it from", "without telling", "secretly") needs a history fact that states the same concealment about the
  same matter (a concealment expression plus a shared name or two content words). "Has not said whether/which/who" is an
  undecided choice, not a concealment. Hard error.
- Signature scene (slot 08) priority, no quota: (1) a defining established historical moment; (2) an established
  accomplishment; (3) a distinctive habit or activity; (4) a scene showing the defining personality; (5) a hypothetical
  event only where it genuinely represents the character best (marked hypothetical canon).
- Framing fits the required content, in every variant: a head-and-shoulders, bust or close-up framing never comes
  with a pose or constraint that needs something below the shoulders (a knee, lap, hips, belt, legs, feet or boots, a
  tail, kneeling, crouching or cross-legged, hands flat on a bench, counter, desk, table or vat, leaning over a vat,
  "full figure"). Widen the framing (half figure, waist up, head to knee) or keep the pose above the shoulders.
  Standing or sitting alone, hands at the face, on a rail, wall, window or gate bar, "knees drawn up", "chin on her
  knees", "at the foot of the stair", other people's boots and out-of-frame clauses pass. Hard error
  (`production_npc30.framing_findings`).
- Story premises: `registry/premises.json` holds, per character, the primary motivation, central conflict,
  significant flaw, defining historical event, hook premises and devices (possession, private self, habits) as short
  text drawn from the profile. It is derived: run `npc_library.py premises` after adding or changing a character (a
  test checks it is current), and `premises --candidates FILE` before review to list near-duplicate pairs
  (`--include-open` also screens open, in-progress units so a batch can check its own characters; the registry file
  still holds closed units only) (TF-IDF
  cosine over the whole premise; same-role pairs sharing rare device words such as "notebook"; same-section pairs
  sharing device concepts, synonym families in `production_npc30.DEVICE_CONCEPTS` such as vote/moot/hold-thing or
  overdue/not come back; and same-section pairs whose hooks match the other's conflict). When review confirms a
  duplicate the screen missed, add its concept family there with a regression test. Candidates are
  warnings for the independent reviewer, never validate errors. Common life experiences are fine (two gardeners, two
  who lost a parent, linked characters sharing an event, two rulers opposed for different reasons). Rewrite one of
  each pair of unrelated characters with the same narrative device, or nearly identical ambitions, obstacles and
  hooks, keeping the stronger. Linked characters are exempt only for the event or relationship they deliberately
  share (the screen drops sentences naming what both name and re-scores the rest); a household never exempts
  duplicated personalities or unrelated personal ambitions. Preserve identities, established relationships and
  occupational requirements when rewriting.

## Rules the validator enforces

- `species` is an id from `rules/species.json` (human, high_elf, wood_elf, dark_elf, dwarf, halfling, orc, beastkin,
  drakekin, demonkin, gnome, goblin, half_elf, half_orc, giantkin, lizardfolk, wingfolk, merfolk, vampire, werewolf,
  starborn, fae, oni). For beastkin set `kindred` (for example "fox beastkin"). A people outside the rules is
  `pack:<name>` with `species:<name>` in `placement.requires`; a nonhuman kind of being (wolf, golem, sentient object,
  ghost, deity...) is `kind:<name>` with the kind's own `requires` tags. Both must be defined in `packs.json`
  (maturity, lifespan, anatomy, allowed entity classes); an unknown pack or kind fails validation, and every pack or kind
  is library-only and never deployable (NPC-13). Copy a role's `requires` tags from the brief into
  `placement.requires`. A being older than its people's lifespan needs an explicit age classification (the ageless rule below).
- Adulthood by people: human 16, high_elf 80, wood_elf 50, dark_elf 50, dwarf 40, halfling 25, orc 14, beastkin 15,
  drakekin 20, demonkin 18, gnome 30, goblin 10, half_elf 20, half_orc 15, giantkin 18, lizardfolk 12, wingfolk 14,
  merfolk 20, vampire 18, werewolf 16, starborn 18, fae 30, oni 16. A minor is anyone under 18, or under their people's
  adult age, or whose `apparent_age` is under 18. Minors: `life_stage` child or adolescent, rating PG, every variant PG,
  ordinary age-appropriate clothing, no romance, no orientation field, nothing suggestive anywhere. Any role in a
  children's section, and any "younger" son, daughter, pupil or child role, is a minor with a guardian named in
  `relationships`. Every other role is an adult: do not write an adult who looks under 18.
- `identity.gender` uses `female`, `male` or `nonbinary`. Role contracts and quotas match `female`/`woman` and `male`/`man` (production_contracts.py, contracts/demographic_rules.json); write `female` and `male`, not synonyms, so quotas count. Nonbinary counts toward no binary quota. Entities without gender follow their entity-class profile; do not invent values to fill the field.
- `identity.roles` holds catalog role ids only (from the brief). `engine_role` is the nearest runtime role or null:
  innkeeper, stallholder, smith, gate warden, chapel keeper, guild clerk, steward, fence, night watchman, attendant,
  sexton, crier, ferryman, water carrier, fiddler, beggar, scribe, midwife, drover, porter, widow, apprentice.
- `appearance` is the one authority for the look. `master` is a 90-130 word description an image model can draw from
  alone: exact hair shade and style, eye colour and shape, face structure, build, skin, marks, people-specific features.
  `look` maps it to the engine's vocabulary: hair dark|brown|red|fair|grey, eyes green|blue|brown|grey|hazel|amber|black,
  build heavy|lean, mark scar|tooth|freckles|nose|birthmark|ear|fingers; use null where none applies (blue hair, violet
  eyes, average build, no such mark). Never describe a different hair or eye colour anywhere else in the file, and avoid
  putting a colour word directly before "hair", "braid", "beard" or "eyes" unless it is the person's own colour.
- Clothing is late-medieval to renaissance fantasy, fitted to wealth, trade, climate and culture. No modern garments or
  materials. Most outfits are ordinary. An adult may have at most two bolder outfits and only where it suits them.
- `visuals.variants`: exactly eight ordered slots, ids `<id>.v01` through `.v08`, in the owner order (NPC-10): `master_portrait` (01 primary portrait), `occupation` (02 occupational activity), `daily_life` (03 everyday life), `personal_hobby` (04 personal interests), `emotional` (05 emotional variation), `social_environmental` (06 social environment), `alternative_appearance` (07 alternative appearance), `signature_scene` (08 signature scene). `style.json` and `VISUAL_PRODUCTION.md` are canonical; the older happy/serious/full_body list is superseded. Role-specific adjustment of the allocation is allowed.
  Slots 02-06 and 08 show the NPC living independently; each carries `life_basis` naming the profile facts, schedule, preferences, relationships or role it rests on, and distinct activities, not repeated poses. Slot 07 is a clothing or situational variation and needs `wardrobe_change_reason`; slot 08 is one memorable moment that represents the personality. Children and nonhumanoid beings use age/species-appropriate content; no invented jobs, unsupported humanoid behaviour or compulsory company. An image never creates campaign facts. Every variant starts `status: not_generated`, `asset: null`; images are not generated yet.
  Generate and independently approve the primary (01) first; the seven others use its approved image bytes as direct visual reference, preserving face, hairstyle, age, proportions, species features, accessories and style. Never use a derivative as the anchor or a text description in its place. Minors are all PG (NPC-11). Extra art needs separate approval.
- Relatives look and sound related. Blood kin (parent, child, sibling, grandparent, grandchild) follow their culture's lineage convention for names (clan, house, patronymic source or shared family name, per NAMING_CONVENTIONS.md; never one universal surname) and have a visible likeness: at least one shared `look` value (hair, eyes, build or mark), and echoes in face, colouring, build, gestures or turns of phrase described in the prose, as real families do. Where the culture has married names, a spouse who took one shares it with the partner and children; her or his own parents and siblings keep the birth name. Where a link truly differs (adopted, step-kin, married name, a parent of another people), put the reason in that family link's `note` in both files.
- Ordinary families first. A child in a unit is normally a main character's own child, grandchild, niece, nephew or younger sibling; wards, foster children, foundlings and lodgers are the exception and need a role that calls for them.
- Family is explicit. `relationships.family` lists only people who exist as files, with the relation as seen from this
  person ("parent" means that id is my parent), and the other file must hold the inverse (parent/child, spouse/spouse,
  partner/partner, sibling/sibling, grandparent/grandchild, guardian/ward, aunt_uncle/niece_nephew, cousin/cousin,
  in_law/in_law, former_spouse/former_spouse). A parent, grandparent or guardian is older. `family_note` always states
  the whole family situation in words, including the dead, the estranged and "no known living family". People outside
  the library go in `others` with `"id": null`. Members of one home share a `household` id and its file lists them all.
- Spouse and partner: a married or partnered partner who is part of the playable world needs a full authored profile, reserved atomically with the household (NPC-09). Never leave a spouse as a bare name or `others` entry. A partner outside the world (dead, distant, unseen) is stated in `family_note` and not counted as a world member.
- Pair roles: both members carry the pair role id in `identity.roles`; pair evidence is the reciprocal relationship plus the independent pair review record (`reviews/pairs`), not two unrelated holders of the role.

## Review score (NPC-28)

Every character is scored by an independent reviewer on the owner rubric (`REVIEW_RECORDS.md`, character review):
100 exceptional, 98-99 outstanding, 95-97 excellent (all approve); 90-94 goes back for minor corrections, 80-89 for
substantial revision, under 80 is regenerated. 100 means every rubric category at its maximum, not merely nothing
found wrong (NPC-30). Any unresolved finding or mandatory-rule violation blocks approval whatever the score.
Write to the rubric: a reviewer deducts for unbacked or invented hooks and non-canonical calendar names.

## Finishing a unit

Run `python3 assets/npc_library/v1/npc_library.py validate --unit <unit id>` from the repository root and fix every
ERROR, including global contract and library errors. Do not edit other units' files, the manifest, the coverage file or the tool.

The production sequence (all commands `python3 assets/npc_library/v1/npc_library.py ...` from the repository root; every
record field, evidence token and hash rule is in `REVIEW_RECORDS.md`):

1. `approve-world --world-id W --author A --reviewer B --evidence TEXT` once: the reviewed library world policy.
2. `contract-review-packet --role R`, then `approve-contract --role R --author A --reviewer B --record FILE` once per role, by an independent reviewer. `contract-status` shows the backlog and stale approvals. A role whose launch-scale contract differs from its expansion contract (NPC-32) also needs `contract-review-packet --role R --launch`, then `approve-launch-contract --role R --evidence TEXT --author A --reviewer B` (or `--record FILE` for a batch); `contract-status` lists them under `launch.needs_reapproval`.

Targets (NPC-32): reserve and author against `launch_qty`, not `qty`; a role with `launch_qty` 0 (deferred, or consolidated into its `launch.into` role) is not reserved before the post-launch expansion.
Launch target: 5,034 role slots (sum of `launch_qty` in `role_catalog.json`, applied 2026-11-28, NPC-32); expansion target 18,285 role slots (`qty`).
3. `reserve --unit u00001 --candidates FILE --requests FILE` (a batch: primary role id -> count) or `reserve --unit u00001 --candidates FILE` (a linked household or pair unit). Reservation fixes personality, demographic and motif obligations before authoring.
4. Author the files; `validate --unit u00001` until clean.
5. `review-character --id npc-x --author A --reviewer B --record FILE` for each character; `review-pair --role R --members npc-a npc-b --author A --reviewer B --record FILE` for each pair.
6. `close --unit u00001`: validates, checks every identity against its reservation and independent approval, and marks the unit closed with its stages. `stages --unit u00001 [--record]` shows NPC-02 progress at any time.
7. `manifest` rewrites `manifest.json` and `coverage.json`; `coverage-details` prints live motif and quota deficits.
8. Later, images: `review-image --variant npc-x.v01 --image FILE --status generated|approved|rejected --author A --reviewer B`, primary first.

## Species and marriage checks

Read `RELATIONSHIP_STANDARDS.md` before assigning any spouse or partner. Interspecies links require reciprocal structured `cultural_context`; high elf and hostile pairings need the explicit rare couple role, and elf–dwarf romantic pairs are excluded from initial library authoring. Do not evade the check through `others` or a null target. Trade and friendship remain separate.

Every adult profile requires `relationships.availability` with status, interest and presentation; minors must omit it. Read the adult romance availability section of `RELATIONSHIP_STANDARDS.md` for enforceable cohort minima, the independent review evidence token, and the broad population planning guideline. Single NPCs have independent lives and preferences; no automatic player attraction or marriage.

## Staged completion (NPC-02)

Stages are tracked separately and each needs the one before: `profile_complete`, `household_relationships_complete`, `mechanical_validation_passed`, `character_review_passed`, `image_prompts_complete`, `primary_portrait_approved`, `derivatives_approved` (all seven), `production_ready`. Authoring ends at `image_prompts_complete`; no image is generated to finish a character. Profile coverage and visual coverage are reported apart. Only closed, approved units count toward coverage.

## Living-person checklist (NPC-05)

Every applicable NPC has, in its own words and consistent with the role: baseline mood; public and private personality; personal ambition; an immediate concern and a long-term concern; an everyday flaw and a significant flaw; a fear; a personal possession; a favourite and a disliked food; a hobby; a habit; a daily routine; social connections; a personal opinion; a contradiction; a speech pattern; emotional triggers; personal boundaries; a life outside the player. No one exists only for quests, shops or romance. Change while off screen comes from engine and world state, never from the narrator. Animals, spirits, constructs and other nonhumans take the items that apply to their kind (a wolf has routine, fear, food, habit, mood and bonds, not opinions on politics); omit the rest rather than invent them.

## Romance (NPC-04)

Availability (status, interest), attraction and forwardness are three separate things. Being single and open does not mean attracted to anyone, and attraction does not mean forward. Not every single NPC is seeking.

Every romance-eligible adult defines, independent of the player: courtship style; behaviour when attracted; relationship expectations; emotional openness; personal boundaries; jealousy tendency; interest in marriage; response to rejection. These are the fields of `relationships.romance` (schema `romance_profile`).

Default distribution of courtship style among romance-open adults, adjustable by role: shy/flustered 25%, reserved/slow 20, playful/teasing 15, confident/direct 10, oblivious 10, cautious/guarded 10, openly flirtatious 5, traditional courtship 5. The receptionist rule (at least 75% attractive, single and open, measured jointly) stands. Minors have none of this.

## Personality distributions (NPC-03)

Distributions are per role, not universal quotas; the owner defaults below apply to general cohorts as overlapping ranges and shift with occupation, species, culture and role: warm/approachable 20-35%, reserved/quiet 15-25, cold/distant 10-20, cheerful/energetic 10-20, shy/timid 10-20, abrasive 5-15, arrogant/vain 5-15, mischievous/deceptive 5-15, bold/assertive 10-25, reckless/impulsive 5-15, serious/disciplined 10-25, lazy/apathetic 5-15, eccentric 5-15, pessimistic/cynical 5-15.

Example, guild receptionists: friendly 25, professional-reserved 15, shy-flustered 15, playful-teasing 15, cold-strict 10, energetic 10, sarcastic-impatient 5, proud-sophisticated 5.

Difference is judged on the personality vector and also on behaviour, speech, motivations, fears and life experience. Identical vectors are rejected. A vector below the minimum distance is rejected or carries a written, reviewed exception. The runtime minimum (3) is reused only if authoring and runtime use the same dimensions and distance, and only after the combinations are shown to support the largest cohorts. Do not force artificial difference.

Authors may add richer descriptive tags now (NPC-06); they are descriptive, not mechanical, until the runtime vocabulary is expanded in its own reviewed task. Keep enums compact and text concise.

## Entity classes (NPC-12)

`identity.entity_class` is one of `humanoid` (the default when absent), `nonhuman_intelligent`, `intelligent_monster`, `shapeshifter`, `divine`, `spirit`, `construct`, `animal`, `familiar`, `creature`. The schema makes requirements conditional on it:

- People (`humanoid`, `nonhuman_intelligent`, `intelligent_monster`, `shapeshifter`, `divine`): the full profile: culture, social class, at least one language, pronoun she/he/they, speech with samples, the full personality and the living-person checklist.
- Humanoid body (no `appearance.physical_form`, or `humanoid`/`part_humanoid`, never a construct): hair, eyes, face, facial hair, grooming and wardrobe.
- `spirit`, `construct`, `animal`, `familiar`, `creature` state `appearance.physical_form` (humanoid, part_humanoid, beast, monstrous, object, elemental, incorporeal, amorphous); speech, culture and social class are optional, languages may be empty and the pronoun may be `it`.
- `animal`, `familiar`, `creature`: the compact `nature` block (behaviour, temperament, routine, bond, diet; optional territory, intelligence, communication) in place of the living-person checklist, with fears, habits and a schedule. A wolf needs no hair, clothes, speech or surname.
- `construct`: the `construct` block (material, power source, origin, upkeep); nonbiological, may lack hair and eyes. A sentient sword has no humanoid body.
- `spirit` and `divine`: the `supernatural` block (nature, manifestation, anchor, limits; optional domain, worship). A spirit's physical form is conditional: humanoid manifestations take the humanoid body fields.
- `shapeshifter`: `appearance` is the primary form; `forms` lists each alternative form with its own name, physical form, description, `look` and how the change happens.
- Pair roles keep their linked, reciprocal profiles whatever the class.

Ratings: animals, familiars, creatures, constructs and any beast, monstrous, object, elemental, incorporeal or amorphous form are PG only, character and every variant. A minor of any class is PG. Animals, familiars, creatures and constructs carry no romance, availability, attractiveness or orientation. Animals, familiars and creatures mature by their kind's `adult_at`; every other class keeps the 18-year floor.

Images keep the eight slot ids; for nonhumans each slot's `nonhuman_direction` in `style.json` adapts it (occupation becomes role or function, emotion is shown through posture and body, and so on).

## Age classes and the ageless rule

`identity.age_class` is `mortal` (default), `long_lived`, `ageless` or `undying`. `ageless` and `undying` need `identity.age_basis`, a sentence saying why the being has no natural lifespan.

- `mortal` and `long_lived`: the age stays within 1.25x the species, pack or kind lifespan; `long_lived` only for peoples living 150+ years.
- `ageless`: only spirits, divine beings, constructs, or a kind with no natural lifespan (`lifespan.years` null in `packs.json`, which then requires ageless or undying).
- `undying`: only vampires, beings with the `undead` prerequisite, spirits or divine beings.

Ageless is never a trope shortcut, a quota filler or a way around the adult-age checks; category notes defer to this rule. The old `ageless` placement tag is rejected.

## World: library versus deployment (NPC-13)

All 23 canonical species are supported in the library. The 21 world features are separate: library support is not campaign activation. Roles that need an unimplemented mechanic, and the 11 species-tag prerequisites outside `species.json`, are authored as library content with a pack or species gate, reviewed, and marked unavailable for runtime deployment until the mechanic is built and verified. Never enable an unimplemented mechanic to pass validation.

## Anti-sameness (NPC-14)

Hard failures (reject): identical personality vector; vector below minimum distance without an approved exception; identical distinctive tic within a role; excessive given-name frequency; identical public and private faces where a distinction is required; contradictory personality descriptions; hooks with no supporting fact; missing mandatory characteristics; humour style over its role limit.

Warnings (flag for review, never regenerate over one harmless phrase): repeated generic descriptions; repeated unusual histories; near-identical names; repeated hooks; speech inconsistent with personality; stock phrases such as "dry wit", "warm smile", "sharp tongue", "quiet strength", "hidden depths", "eyes that betray", "beneath her exterior", "fiercely loyal", "surprisingly gentle", "haunted by her past", "a soft spot for". Discouraged given names (Mara, Elowen, Liora, Thalia, Kael, Lyra, Seraphina, Aria, Lucien, Rowan and similar) are held to frequency limits, not banned unless excessively repeated.

## Efficiency and when checks run (NPC-16)

Each role gets one initial independent semantic review and stays approved until a requirement it inherits changes; the approval hash covers the applicable inherited standards, so a change invalidates only the affected contracts. Frequency: schema per character; names per reservation; relationships per connected group; semantic review of every character, batched; personality and demographic cohort checks incrementally and at cohort completion; duplicate detection per batch; category compliance at category completion; targeted regressions when code changes; the full suite at integration and release gates, not after each batch. Batches are 8-25 characters per author by complexity. Personality and demographic requirements are reserved before authoring.
