# Review records

Every approval in the library is a JSON record written by `npc_library.py`, never by hand. The tool computes every hash and timestamp; a review body that supplies one is refused (`production_records.HASH_FIELDS`). Author and reviewer are required, and the reviewer must differ from the author (case-insensitive). A finding with `severity: blocking` and `resolved: false` blocks the record. Code is truth: `production_records.py`, `production_contracts.py`, `production_planning.py`, `production_ledger.py`.

Findings, in every body: `[{"id", "severity": "blocking" | "warning", "resolved": bool, "note"}]`.

## Records

| Record | Written by | Path | Read by |
|---|---|---|---|
| World policy | `approve-world` | `reviews/world_policy.json` | `production_world.load_world_policy` |
| Contract approval | `approve-contract` | `contracts/executable/<role>.json` | `production_contracts.load_contracts` |
| Character review | `review-character` | `reviews/characters/<id>.json` | `production_planning.approved_profiles` |
| Pair review | `review-pair` | `reviews/pairs/<role>--<a>--<b>.json` | `production_contracts.valid_pair` |
| Image review | `review-image` | `reviews/visuals/<variant id>.json` | `npc_library.visual_findings` |
| Unit closure and stages | `close`, `stages --record` | `roster/reservations.sqlite3` | `production_ledger.closed_ledger`, `counted` |

### World policy

Fields: `version` 1, `status` approved, `world_id`, `author`, `reviewer`, `reviewed_at`, `setting_evidence`, `allowed_species` (default all canonical species), `enabled_features` (always `[]`: no optional mechanic is enabled to pass validation, NPC-13), `species_sha256` (sha256 of `rules/species.json`), `capabilities_sha256` (sha256 of `rules/world_capabilities.json`). Either hash going stale invalidates the policy, and every unit bound to it stops counting.

### Contract approval

The body (`--record`) holds `source_rule_evidence` with non-empty text for each of the seven review dimensions (`category_and_role_requirements`, `demographics_and_maturity`, `canonical_species_and_world_features`, `motif_minimums_and_distinctness`, `occupation_or_overlay_and_relationships`, `naming_visuals_and_safety`, `conditional_requirements_and_exclusions`), `findings`, and optionally strengthened `mandatory`, `quotas`, `motif_minimums`, `relationship_types`, `conditional_mode` with `conditional_evidence`. Rules can be added or strengthened, never removed or weakened. The tool adds `status` approved, `author`, `reviewer`, `reviewed_at`, `source_digest` and `inherited_standards`.

Hashes: `source_digest` is the sha256 of the role's own source row plus its section number and category context (not the whole category file), so editing one role's row invalidates only that role. `inherited_standards` holds sha256 of the category context, `MASTER_GENERATION_STANDARDS.md` and, for pair roles and sections 33 and 44, `RELATIONSHIP_STANDARDS.md`. A mismatch in either marks the approval stale (`contract-status` lists `stale_approvals`) and the role falls back to unreviewed. Executable rule revisions are hashed again into the contract's runtime `source_digest`, so a rule change also invalidates character approvals.

### Character review

The body holds `evidence` (a list of evidence tokens, below), `role_evidence` and `findings`. `role_evidence` has one entry per role in `identity.roles`: `{"status": "approved", "occupational_or_overlay_evidence": text, "source_standard_evidence": text, "motif_indices": [int, ...]}`; motif indices refer to the contract's motif list. The tool adds `character_id`, `status` approved, `author`, `reviewer`, `timestamp`, `content_hash` and `contracts`. Extra body keys are kept.

Hashes: `content_hash` is `production_contracts.digest(profile)`: sha256 of the profile JSON with sorted keys and compact separators, `_*` keys dropped, and every variant's `status` and `asset` normalized to `not_generated`/null, so image progress never invalidates authoring. `contracts` maps each role to the approved contract's current `source_digest`. Any profile edit or contract change makes the review stale.

The body also holds `scores`, the NPC-28 rubric sheet, exactly these categories with integer scores from 0 to the maximum: `role_and_trope` 15, `naming_and_species` 10, `appearance_and_demographics` 10, `personality_depth_and_consistency` 15, `historical_accuracy_and_continuity` 10, `household_and_relationships` 10, `story_hook_quality_and_factual_grounding` 10, `dialogue` 5, `routines_ambitions_and_independent_life` 5, `originality_and_diversity` 5, `technical_completeness` 5 (total 100). The tool computes `score_total`, `status` and, for an approval, `grade` (a body supplying any of them is refused):

| Total | Status | Grade | Outcome |
|---|---|---|---|
| 100 | `approved` | `exceptional` | every rubric category at its maximum; no identifiable deficiency |
| 98-99 | `approved` | `outstanding` | approve |
| 95-97 | `approved` | `excellent` | approve; no unresolved defect |
| 90-94 | `minor_corrections` | - | revise |
| 80-89 | `substantial_revision` | - | substantial revision |
| under 80 | `regenerate` | - | regenerate |

The category maxima total exactly 100, so 100 requires exceptional quality in every category, not merely nothing found wrong (NPC-30). Only `approved` approves, and only when the profile has no mandatory contract violation, no validate error and no unresolved finding: `review-character` refuses an approving record while any finding of any severity lacks `"resolved": true`, and `rubric_approved` re-checks this on every read (NPC-30). The other statuses are written as records of the outcome, never as approvals. `production_contracts.rubric_approved` re-checks the sheet and total on every read (`review_current`), so a record without scores (every record written before NPC-28, including the 100 batch-1 reviews) or with a doctored total approves nothing until it is re-reviewed.

Reviewer checklist (the reviewer confirms each, and deducts or raises a blocking finding when one fails):

1. **Calendar (NPC-27 rule 1).** Every weekday reference in the profile, history, schedule, routines, dialogue, hooks and image prompts uses only the canonical weekdays of `rules/calendar.json` (Moonday, Tyrday, Midweek, Thornday, Freyday, Market, Restday); no real-world weekday and no invented day name.
2. **Grounded hooks (NPC-27 rule 2).** Every hook is supported by at least one explicit `history.facts` entry of this character (biography alone is not enough); every specific in the hook (quantity, deadline, duration, concealment, suspicion, promise) is in a fact; the hook agrees with the character's relationships, motivations, occupation, culture and past events, and with the other members of the household; it may introduce a future development but does not fabricate an undocumented past event.
3. **Coin and feasts (NPC-29).** Coin names are only those of `rules/economy.json` (copper, silver, gold); named feasts only those of `rules/place.json`; no real-world coin (shilling, penny, crown, mark, florin ...) or religious feast (Michaelmas, Lady Day, Christmas ...).
4. **Word quantities and time expressions in hooks (NPC-27 rule 2).** Fractions, counted time, "next year", "by midsummer", "past midwinter", "every winter", "the only", "nobody but", "already ..." in a hook are stated by a fact in the same or an equivalent expression.
5. **NPC-30.** Slot 05 clothing is an exact copy of slot 01 clothing; an adult is never described or named (aliases, titles, preferred name, "known as") as a boy, girl, lad, child or youngster in the present; a concealment in a hook ("has told no one", "nobody knows") is stated by a fact; the signature scene follows the priority order (established defining moment, accomplishment, habit, personality scene, hypothetical last); premise candidates from `npc_library.py premises --candidates FILE` naming this character are adjudicated (rewrite one of a substantially duplicated pair, keeping the stronger).
6. The rubric scores reflect these: an unbacked or invented hook costs `story_hook_quality_and_factual_grounding` and `historical_accuracy_and_continuity`.

**Accepted repetitions.** Library repetition warnings (the same liked or disliked food, hobby or plot device in more profiles than `repetition_standards.json` allows, or a side-character name in more than two profiles) may be resolved by the independent reviewer when the shared interest is ordinary and the personalities, motives and histories differ. The body lists them: `"accepted_repetitions": [{"warning": "hobby:fishing", "reason": "a sentence of at least three words"}]`; `warning` is the key the warning prints after "a reviewer may accept it as" (`liked food:<key>`, `disliked food:<key>`, `hobby:<key>`, `concept:<id>`, `plot device:<name>`, `side name:<name>`). While the review is current (its `content_hash` is the profile's digest) `validate` does not count that profile toward the limit, so the warning disappears once enough profiles accept it; a stale review accepts nothing. Only these warnings can be accepted: errors, and any other warning, never. A malformed entry is a validate error and accepts nothing (`npc_library.accepted_repetitions`), and `review-character` refuses it.

A profile is approved only when every role contract is reviewed, every role has current role evidence, `individual_errors` is empty, the review is current and carries an approving rubric sheet (total 95+), the author differs from the reviewer, and an open, attractive adult carries `reviewed_romance_candidate`.

### Pair review

The body holds `relationship_evidence` (text), optional `motif_indices`, `findings`. The tool adds `role`, `members` (sorted), `status`, `author`, `reviewer`, `timestamp`, `contract_hash` (the pair contract's `source_digest`) and `content_hashes` (`digest` of each member). Both members need current character reviews, reciprocal relationship links of an allowed type, and the pair rules.

### Image review

Fields: `variant_id`, `npc_id`, `revision`, `slot`, `status` (`generated`, `approved`, `rejected`), `author`, `reviewer`, `reviewed_at`, `image_sha256` (sha256 of the image bytes), `asset` (the variant's R2 key), `profile_sha256` (`digest(profile)`), `style_sha256`; the primary adds `bucket` and `r2_key`; a derivative adds `primary_image_sha256`, the approved primary's image hash.

Image status rule (NPC-10): a variant is `not_generated` with `asset` null, or `generated`/`approved`/`rejected` backed by a current image review whose status, variant id, character id, revision, profile hash and R2 key all match. `approved` and `rejected` need an independent reviewer. A derivative is recorded only after the current primary is approved, and must cite that primary's image hash. There is no `queued` status.

### Unit closure and stages

`close` records the closing time and who closed, plus each identity's reached stages (NPC-02: `profile_complete`, `household_relationships_complete`, `mechanical_validation_passed`, `character_review_passed`, `image_prompts_complete`, `primary_portrait_approved`, `derivatives_approved`, `production_ready`). Reservation rows bind the unit to the world id, the world policy sha256 and each role's contract hash; an identity counts toward coverage only in a closed unit of the current world whose reserved contract hashes are still current. Where the plan records a relationship status, the reservation binds it (table `reservation_availability`, written by `reserve` from each candidate's `relationships.availability.status`, or by `bind-availability --plan FILE` for units reserved earlier; batch 1 is bound from its plan); `validate`, `verify_unit_rows` and `close_linked` reject a profile whose status differs.

## Evidence tokens

A quota with an evidence token counts a character only when its character review lists the token in `evidence` **and** the profile fields below support it (`production_contracts.EVIDENCE_SUPPORT`, checked by `Quota.matches`). A review that lists a known token its profile does not support is not an approval (`production_planning.approved_profiles` via `evidence_errors`). The reviewer asserts what the token says from the actual character details; the author never sets it. Tokens are compiled from the role's own words (`production_demographics.TOKENS`): a combined demographic is one joint quota; when its words need two unrelated tokens ("experienced compassionate") the quota's `evidence` is the joint set `a+b` (`Quota.tokens`) and the same person must carry both (NPC-18, NPC-21).

| Token | Meaning | Profile fields that must support it | Compiled from |
|---|---|---|---|
| `reviewed_romance_candidate` | open, attractive adult reviewed as a credible romance candidate | `relationships.availability.interest` open, `.presentation` attractive, `appearance.attractiveness` attractive+ | every open attractive adult (`production_romance.EVIDENCE`); receptionist quotas |
| `reviewed_beautiful_presentation` | conventionally beautiful presentation in the role's own sense | `appearance.attractiveness` in attractive, very_attractive, exceptional (adult) | "beautiful" |
| `reviewed_attractive_presentation` | attractive, handsome, striking, distinguished, refined, elegant, well-presented or polished presentation | `appearance.attractiveness` in attractive, very_attractive, exceptional (adult) | those words; "beautiful/handsome" mixed |
| `reviewed_attractive` | older spelling of `reviewed_attractive_presentation` (alias in `EVIDENCE_ALIASES`) | as above | approved records only |
| `reviewed_graceful` | graceful bearing or movement | `appearance.posture`, `.build` or `.master` describes grace or poise (graceful, poised, elegant, upright, composed, lithe...) | "graceful" |
| `reviewed_graceful_or_attractive_presentation` | graceful or attractive presentation | the `reviewed_graceful` text check or attractiveness attractive+ | "graceful or attractive", "beautiful or graceful" |
| `reviewed_stylish_presentation` | deliberate, fashionable personal style | `wardrobe.everyday`, `.formal`, `.quality` or `.palette` describes style (tailored, fashionable, silk, embroidered...) | "stylish" |
| `reviewed_compassionate` | compassionate conduct in the role | `personality.traits.warmth` >= 1, or compassion/mercy/kindness in `personality.living.value_tags` (or mercy in engine values) | "compassionate" |
| `reviewed_sturdy_or_muscular` | sturdy, rugged or muscular build | `appearance.body_build` in muscular, sturdy, stocky, broad, heavy | "sturdy", "muscular", "rugged" |
| `reviewed_physically_capable_or_weathered` | physically capable or weathered by work | `appearance.body_build` in athletic, muscular, sturdy, stocky, broad, lean, heavy, or weathered/calloused/scarred `appearance.skin` or `.marks` | "physically capable", "weathered" |
| `reviewed_welcoming_or_capable` | welcoming host or capable proprietor | `personality.traits` warmth >= 1 or sociability >= 1, or 3+ `abilities.skills` | "welcoming", "capable" |
| `reviewed_warm_or_dependable` | warm or dependable character | `personality.traits` warmth, honesty or caution >= 1 | "warm", "dependable" |
| `reviewed_experienced_in_role` | experienced in the occupation | `history.biography` or `history.facts` give years, seasons or decades in it (or "veteran"), and apparent age 25+ | "experienced" (midwife, housekeeper, maid) |
| `reviewed_former_adventurer` | actual former adventurer with rank history | `history.biography` or `history.facts` record an adventuring career | "former adventurers" (guild master) |
| `reviewed_original_signature_identity` | original, non-derivative signature identity | reviewer judgement; no structured field | signature princess |
| `reviewed_signature_public_private_contrast` | real public/private contrast | `personality.public_face` set and different from `personality.private_self` | signature princess |
| `reviewed_signature_canonical_rank_and_competence` | rank and competence supported by canon | reviewer judgement; no structured field | signature princess |

No schema enum was added for these tokens: every supporting field already exists in `schema/character.schema.json`. Attractiveness and availability are authoring classifications checked by a reviewer, never a biometric score. Minors carry no attractiveness classification, romance or adult variant, and no adult evidence token applies to them (NPC-11): the attractiveness checks require apparent age 18+.

## Compiled contract rules (NPC-18..NPC-21)

`production_demographics.extract` compiles each role's own row deterministically; `contracts/demographic_rules.json` holds only curated rules it cannot read (each row's `source_evidence` must occur in the role's `specific_standard`; `origin` names the reviewer whose approved strengthening it carries). Rules are merged by implication (`production_contracts._merge_rules`): a rule already enforced by an existing one is skipped, nothing is removed or weakened.

- "Target", "Proposed", "at least" with a count: hard minimum quota. "exactly" is encoded as a minimum and noted; a source range of shares ("70-80% male") sets `Quota.maximum` as well, checked by feasibility and by `quota_state` when approved people exceed it. "Preferred", "prefer", "recommended", "design target" (also a category gate that calls a cohort a design target): soft note only (`Contract.notes`, `compiled.compiler_notes` in the review packet).
- A combined demographic ("four attractive adult women apparent 20-30"): one joint quota with gender, apparent-age band and token. "including K ..." and a comma subgroup without its own gender inherit the parent group's predicates.
- "balanced genders": each binary gender at least round-half-up(40% x people) (NPC-18), skipped where the clause gives explicit counts. "mixed genders", "both sexes", "across genders", "include men and women", a category standard requiring both "in each role": one of each. "majority": more than half. "N men/women represented": at least one.
- Fixed gender: "adult women/men", "women only", "female/male adults", "gay adult man", "male religious office", and gendered titles and kin words in the role id (grandmother, aunt, daughter, princess, queen, goddess, matriarch, nun, priestess, villainess, bachelor...), unless the id pairs both genders (king-queen, widow-widower, master-mistress) or the row counts the other gender.
- Species: "X required"/"X only", a role title naming a species its guidance is limited to, and "enabled X definition" guidance (library kinds in `packs.json`).
- Marital status (`relationships.availability.status`): widow/widower/widowed, divorced-separated, any "married" title, unmarried pair roles, and the titles in `production_demographics.MARITAL_TITLES` (single parents, eligible bachelors, matchmaking and marriage candidates, consorts and royal spouses, fiancés and engagement partners, step-parents, spouse-partners). Rows that allow a non-marital link ("relationship or business contract", "engagement or eligible scenario") get no status rule.
- Apparent-age column (`production_demographics.age_column`): a plain range is a hard bracket for every holder; a qualified range ("dominant", "default adult") is a majority quota inside the range; mixed adult/minor ranges compile through the age policy; anything without a number is a note. Brackets are only ever added: an existing narrower bracket is kept, the 20+ floor never replaces a bracket, and elder brackets keep their bounds.
- Category-level targets mapped to roles live in `contracts/demographic_rules.json` `category_rules` (role, exact category sentence as `source_evidence`, `mapping` rule): section 16 heavy forge (men 70-80%, 75% sturdy or muscular) and section 18 fashion (women majority) and leatherwork/tanning (men majority).
- Ratings: every section 43 role, and any role whose row says "PG only" for the whole role, is PG.
- Age floor (NPC-19): every adult-only contract has mandatory apparent age 20+ unless a narrower bracket already implies it; elder brackets are untouched.
- People-unit reciprocal links: a people-unit row that demands reciprocal kinship compiles `Contract.people_relationship` (allowed relation pairs, same-role partner, adult counterpart). `people_relationship_errors` enforces it in `validate`, `verify_unit_rows` (batch closing) and `close_linked`.
- Joint feasibility: `production_feasibility.role_feasibility` checks quotas, motif minimums and mandatory rules together (an exact cover over compatible predicate cells); `contract-status` lists `infeasible_roles`, and batch planning bounds remaining capacity by the joint need.
