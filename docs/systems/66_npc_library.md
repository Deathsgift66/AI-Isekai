# 66: the NPC template library

Status: **Content and tooling; production proceeds under the owner rulings of 2026-11-25 (`DECISIONS.md` NPC-01..NPC-16), gated by automated checks and independent reviews; not read by the runtime.** The controlled pilot is withdrawn. No profile or image has been produced yet; images are not generated yet. Standards: `MASTER_GENERATION_STANDARDS.md`, `NAMING_CONVENTIONS.md`, `RELATIONSHIP_STANDARDS.md`, `AUTHORING.md`, `VISUAL_PRODUCTION.md` (all in `assets/npc_library/v1/`). Content: `assets/npc_library/v1/` (`NPC/`,
`households/`, `role_catalog.json`, `style.json`, `schema/character.schema.json`, `roster/units/`, generated
`manifest.json` and `coverage.json`). Tool: `assets/npc_library/v1/npc_library.py` (`validate [--unit U]`, `manifest`, `approve-world`, `approve-contract`,
`contract-review-packet [--launch]`, `contract-status`, `apply-launch-scope`, `approve-launch-contract`, `lock-contracts`, `world-capabilities`, `reserve`, `review-character`, `review-pair`, `close`, `stages`,
`coverage-details`, `romance-audit`, `review-image`, `export`). Authoring standard: `assets/npc_library/v1/AUTHORING.md`;
review records, evidence tokens, approval states and hash rules: `assets/npc_library/v1/REVIEW_RECORDS.md`; library-only
packs and kinds: `assets/npc_library/v1/packs.json`. Tests: `runtime/tests/test_npc_library.py`.

Owner directives (2026-11-23): build a library of fully authored, original NPCs, each with one authoritative appearance
record and eight image-generation descriptions (slots below); no cap on the number; the master catalogue of roles and quantities is the
planned roster; text only, no image generation, no R2 upload. The 28 draft characters of pull request 12
(`assets/npc_library/v0`) were removed and are not part of v1; v0 is superseded and its Cloudflare worker is not carried over.

## Templates and instances

A file in `NPC/` is a **template**: a person's default identity, look, temperament, history and voice. A person in a
campaign is an **instance**: an `npc` entity created by events, whose state is owned by the event log. The library is not
imported by `runtime/`, is not in `project.REPLAY_RULES` or `REPLAY_CODE`, and so cannot change `rules_version`, seeding
or replay (a test asserts it). Procedural seeding (`runtime/seed.py`) is unchanged and remains the only source of
campaign NPCs until instantiation is built.

| Data | Owner |
|---|---|
| Default name, people, age, look, wardrobe, temperament, voice, authored history | the template file |
| Location, inventory, injuries, relationships with the PC, what the person knows, anything that has happened | the campaign's event log |
| Fixed look shown in play | `scenecraft.look` (derived from seed and entity id) until the override below is approved |
| Image prompts | `visuals.variants` in the template; `export` expands them |
| Image files | Cloudflare R2 only, never git. Each variant has one destination key, `prefabs/npcs/<npc id>/rev<revision>/<pg|pg13|r>/<variant id>.webp` in bucket `isekai-prefab-assets` (`style.json` `storage`; `export` writes it as `r2_key`). None exist yet: `asset` is null and `status` is `not_generated` everywhere, and the validator rejects any image file in the library |

Template ids are `npc-<slug>`; campaign ids stay `NPC0001…`. A template id never changes; a material change to a
template raises its `revision`.

Files are foldered by primary role (the first id in `identity.roles`): `NPC/<NN-section-title>/<role-name>/<full name>/<id>.json`; `relocate` moves any file to its folder.

## What a template holds

Identity; `appearance` (the single authority for the look, with `master`, the description every image prompt repeats);
wardrobe; `personality` (the engine's eight traits at -2..2 plus values, fears, goals, public face, private self and a
contradiction); `personality.engine` (the fields the psychology and speech code read from an NPC today: three ordered values and one or two fears from the engine's vocabularies, `shows_emotion`, `slant`, a verbal `tic`); abilities; `history` (`biography` for authors, and `facts`, each tagged `public`, `local`, `private` or
`secret`); speech; relationships (family as reciprocal links to real files, a household, others); schedule; hooks; a
content rating; and `visuals` (eight ordered image slots, owner ruling NPC-10: 01 `master_portrait` primary portrait, 02 `occupation` occupational activity, 03 `daily_life` everyday life, 04 `personal_hobby` personal interests, 05 `emotional` emotional variation, 06 `social_environmental` social environment, 07 `alternative_appearance` alternative appearance, 08 `signature_scene` signature scene; a complete profile needs all eight). The primary is generated and approved first; the other seven use it as direct visual reference. Minors are all PG. See `assets/npc_library/v1/VISUAL_PRODUCTION.md` for approval and QA.
Engine-driven selection, trusted review-ledger integration and R2 generation remain separate future work.

## The roster and coverage

`role_catalog.json` is the owner's master catalogue: 46 sections, 1,991 roles, 18,285 coverage slots (15,089 occupational people slots, 2,004 archetype people slots,
922 relationship people slots, 270 pair slots). Overlays can reuse identities; 18,555 is an all-slots-expanded planning estimate, not a verified unique NPC count. A quantity is a
coverage target, not a cap.

### Launch tier (NPC-32, owner 2026-11-28)

Launch target: 5,034 role slots (sum of `launch_qty` in `role_catalog.json`, applied 2026-11-28, NPC-32); expansion target 18,285 role slots (`qty`).

The initial commercial launch targets about 5,000 role slots (all row kinds count). Each role's `qty` stays as the
deferred long-term expansion target; `launch_qty` (int >= 0) is the launch target, `launch` holds
`{decision: keep|reduce|consolidate|defer, into, reason}` and optional `launch_motifs` lists the motif indices kept at
launch (absent: every motif). The catalogue's `launch` block records the applied total, which must equal the sum of
`launch_qty` and the line above (`validate` and `contract-status` fail otherwise). `apply-launch-scope --map FILE
[--dry-run]` applies a reviewers' map `{role: {launch_qty, decision, into, launch_motifs, reason}}` in one atomic
command: every role covered; `keep` = `qty`, `reduce` 0 < `launch_qty` < `qty`, `defer` 0, `consolidate` needs an
existing `into` role that is not deferred or consolidated and counts the same unit; `launch_qty` may exceed `qty` only
for a consolidation target, up to `qty` plus the roles folded into it; `launch_qty` >= approved holders plus open
reservations (pair rows count verified pairs; open linked units count their secondary roles and pair rows); a
`consolidate` role keeps `launch_qty` 0 or exactly its approved holders, and only the slots it gives up count toward
its target's ceiling; `launch_motifs` keep every motif approved holders cover; launch maximums are not already
exceeded; every launch contract is feasible and can still be filled given its approved holders (one holder counts
toward one motif; the free slots must cover the uncovered motif slots and the jointly counted quota deficits; the
error names the minimum raise as `fill: +n`). `approve-launch-contract` applies the same fill check. It writes the catalogue, this line and the one in
`AUTHORING.md`, `contracts/expansion/compiled.json` and `manifest`/`coverage.json`, and restores everything on failure.

Launch contracts are the executable contracts (`load_contracts` default; `scope="expansion"` gives full scale, archived
in `contracts/expansion/compiled.json`, rewritten by `manifest`). `production_launch.scale` derives them from the
approved expansion contract: quota minimums scale to `launch_qty` rounded up and maximums rounded down (never below
the minimum, NPC-26); where the rounded-up minimums cannot be met together (judged jointly, so a subset quota such as
attractive women within women is never summed) they are lowered one unit at a time, smallest remainder first, never
below the floor of the exact share (>= 1 where the source minimum is >= 1), until they fit. Motif multiplicities
scale down (floor), each kept motif at least once, so holders who share a motif leave slack. A motif's gender is
read from its text by a conservative word list (`production_launch.motif_gender`: princess, queen, female, ... /
prince, king, male, ...; ambiguous titles such as priest, master, mistress, maid, host and two-gender wording stay
ungendered); the kept motifs' gender demand is counted jointly with the quotas, so the re-rounding tie-break keeps the
gender the motifs need, and `launch_feasibility` and the fill check count it against gender quotas, gender maximums
and the approved holders' genders. Motifs not kept get minimum 0 (indices keep their meaning). Mandatory rules, relationship
types and age policy never change, so character and pair reviews (bound to `source_digest`) stay valid. A launch
contract that differs from its expansion contract has its own `launch_digest` and needs an independent launch approval
(`contract-review-packet --role R --launch`, then `approve-launch-contract --author A --reviewer B (--role R ...
--evidence TEXT | --record FILE)` with `{role: evidence}`), stored in `contracts/launch/approvals.json`; until then
`contract-status` lists it under `launch.needs_reapproval` and reservation refuses it. Deferred roles (`launch_qty` 0)
need no approval and are never reservable. `lock-contracts [--write]` checks or rewrites `contracts/lock.json`
(expansion digest and approval hash, launch digest, status and approval hash per role); `test_contract_lock` fails
while any role is unapproved or differs from the lock. Planning and reservation (`plan-reviewed`,
`plan-reviewed-batch`, `plan-linked`, `reserve`, feasibility and allocation) use `launch_qty` and refuse a role that is
deferred, awaiting launch re-approval or already met at launch. Cohort-completion checks (sub-category mix, romance
cohort minima, personality distributions) still trigger at the full `qty`; launch cohorts are held to the launch
contracts' quotas and motifs. Close and stages are unchanged.

Roles that need something the base rules lack (a people outside `rules/species.json`,
deities, airships, portals) carry `requires` tags, copied to the character's `placement.requires`; a people outside the
rules is written `pack:<name>`.

Completion is staged and tracked separately (NPC-02): profile, household and relationships, mechanical validation, character review, image prompts, primary portrait approval, derivatives approval, production ready (`stages --unit U [--record]`). Every role contract gets one independent review (NPC-16).

Production sequence (commands from the repository root, `python3 assets/npc_library/v1/npc_library.py ...`):

1. `approve-world --world-id W --author A --reviewer B --evidence TEXT [--species ...]`: the reviewed library world (all canonical species by default, no optional feature enabled).
2. `contract-review-packet --role R`, then `approve-contract --role R --author A --reviewer B --record FILE`: one independent review per role; `contract-status` reports the backlog and stale approvals.
3. `reserve --unit u00001 --candidates FILE [--requests FILE]`: a world-bound batch (requests map primary role ids to counts) or a linked household/pair unit, reserved atomically before authoring.
4. Author; `validate --unit u00001` until clean.
5. `review-character --id npc-x ...` per character and `review-pair --role R --members a b ...` per pair (`--author`, `--reviewer`, `--record FILE`).
6. `close --unit u00001 [--world FILE] [--by NAME]`: validates, verifies each identity against its reservation and approval, records closure and stages in the ledger.
7. `manifest` (rewrites `manifest.json`, `coverage.json` and `contracts/expansion/compiled.json`); `coverage-details` prints live motif and quota deficits.
8. Images later: `review-image --variant npc-x.v01 --image FILE --status generated|approved|rejected --author A --reviewer B`, primary first.

Coverage (`coverage.json`, version 3) counts only independently approved profiles in units closed in the reservation ledger for the current world, whose reserved contract revisions are still current. Launch figures are primary. Per role: `launch_qty`, `launch_decision` (and `launch_into`), `unit`, `filled`, `missing`, `visual_filled` (all eight images approved, counted separately) against the launch contract, and `expansion_qty`, `expansion_filled`, `expansion_missing`, `expansion_visual_filled` against the full-scale contract; `deployable` (false when a prerequisite mechanic is not enabled in the world); in `coverage-details` `missing_motif_indices`, `quota_deficits` and their `expansion_` counterparts. Per section `launch_qty`, `filled`, `visual_filled`, `complete` and the `expansion_` counterparts; in total `slots`, `filled`, `percent`, `visual_filled`, `complete` (launch), `expansion` (the same for `qty`), `launch_scope_applied` and `world_id`. Pairs count only with a verified pair review. An empty library does not establish production readiness.

## Entity classes

`identity.entity_class` (absent = humanoid): humanoid, nonhuman_intelligent, intelligent_monster, shapeshifter, divine, spirit, construct, animal, familiar, creature (NPC-12). The schema makes requirements conditional on it: people take the full profile; a humanoid body takes hair, eyes, face and wardrobe; animals, familiars and creatures take a compact `nature` block (behaviour, temperament, routine, bond, diet) and need no hair, clothes, speech or surname; constructs take a `construct` block (material, power source); spirits and divine beings a `supernatural` block; shapeshifters list alternative `forms`, each with its own look. Nonhumanoid designs are PG only. `identity.age_class` (mortal, long_lived, ageless, undying; ageless and undying need `age_basis`) replaces the old `ageless` placement tag. Peoples outside `rules/species.json` (`pack:<name>`) and nonhuman kinds (`kind:<name>`) are defined in `packs.json` with maturity, lifespan and anatomy; they are library content, never deployable, and an unknown one fails closed. Details: `AUTHORING.md`.

## Validation

Schema; file path; unique ids and full names; people in the rules (or a pack or kind in `packs.json`), the entity class allowed for it, and an age within the lifespan or an explicit age class;
the eight traits in range; role ids in the catalogue; depth by tier; eight ordered variants for a complete profile; no
variant rated above its character; image status `not_generated` with asset null, or
`generated`/`approved`/`rejected` backed by a current image review record (derivatives cite the approved primary); an anachronism
list; no placeholder text; reciprocal family links with elders older; household membership both ways; no speech sample
used twice; no shared eight-word runs between two people's descriptions; and the engine's own fixed-look check
(`scenecraft._contradicts`) run over every image description against `appearance.look`, so no prompt can give a person a
different hair or eye colour.

**Ratings.** PG: ordinary. PG-13: scars, wounds, a grim look, fashionable adult dress, cleavage. Generic rating/cohort targets are advisory unless independently reviewed for the role.

**Minors.** Strictly PG, age-appropriate, normally clothed, nonsexual portraits of minors are allowed (SAF-09 as amended by NPC-11); no adult attractiveness classification, romance or adult variants, documented and automatically validated. A minor is anyone under 18, or under their people's adult age in `rules/species.json`, or drawn to look under
18. A minor's profile and every variant is PG, with no romance, no orientation and none of a list of suggestive words in
appearance, wardrobe, hooks or visuals. Phase 49's absolute lines are untouched and apply to anything instantiated.

Automated checks do not establish quality. Each production wave is sampled and read by a person or a reviewing model for
realism, distinct voices and distinct looks; findings go back into `AUTHORING.md`.

## Not built (needs separate approval)

1. **Instantiation.** Turning a template into `create`, claim and `learn` events at seeding or later: `facts` become
   claims with their sensitivity, only the holder learns a secret, family links become kin fields, and nothing
   overwrites an existing entity. Needs a design for determinism (selection by seed), `placement.requires` against the
   campaign's world, and the minor gate.
2. **Explicit-appearance override.** `scenecraft.look` would return a template's `appearance.look` for an entity that
   records a template id, instead of the hash. Presentation-side, so it needs a `presentation_version` bump, not a
   `SEMANTICS` bump. Until then an instance would show a hashed look that may differ from its portrait.
3. **Image generation and storage.** `export` writes one fully expanded job per variant (`image_jobs.jsonl`); a later,
   separately authorised service reads it and writes back `status` and `asset`.
