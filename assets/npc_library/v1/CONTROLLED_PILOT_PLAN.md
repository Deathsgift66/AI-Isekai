# Controlled NPC pilot — preparation and release gates

Superseded 2026-11-25 (NPC rulings, `docs/systems/DECISIONS.md` NPC-01): pilot withdrawn; kept for history. Do not treat any gate below as current.

Status: **BLOCKED — preparation only**. No authoring, image generation, world mutation,
or production reservation is authorized by this document.

## Source audit (2026-11-24)

Repository review started at PR #52 head
`928c6547cce64367152aaca2fa21601b8047e564`.

- All 46 primary category Markdown files were retrieved and compared with their
  compiled source blob hashes.
- All 1,991 role source lines were checked for the role ID, exact role-specific
  guidance, each motif, and age/species guidance when present.
- Category 05 intentionally omits role-local age/species columns and inherits
  category/primary occupation guidance.
- Zero source-revision or checked source-line mismatches. Catalogue quantities
  and original source files were not changed.
- This establishes source fidelity, not semantic conversion completeness or
  independent approval. The compiler's author must not impersonate a reviewer.
- Audit found missing category-wide adulthood enforcement and additional
  explicit minor roles; fixes are on this PR. Review all age policies against
  category and master requirements before approval.
- Conditional-source flag inventory: 132 role rows; 64 explicitly reference
  world/feature support. Flags are a starting point, not exhaustive semantics.
  Category-wide conditional requirements also require review.

## Review workflow

Use `npc_library.py contract-review-packet --role ROLE_ID` for every role,
including inherited category constraints. Review the original Markdown, master
standards, naming standards, actual schema, canonical species and world feature
definitions. Record concrete findings and any corrections. Each approved overlay
requires its actual independent reviewer and all seven review dimensions.
Do not bulk-fill the review fields, approve unresolved modes, treat preferred
guidance as a hard requirement, or infer support from a placement tag.

Priority blockers: feature-gated species and representations (especially
categories 38–39 and 43); actual enabled institutions and magic; inherited
prerequisites; mixed-age roles; conditional motifs. Preserve unsupported
coverage as blocked, never substitute an unrelated species or invent mechanics.
The nervous first-time adventurer's time_magic prerequisite and unusual
construction prerequisites need owner resolution; do not modify catalogue
prerequisites without explicit approval.

## Proposed 80-profile pilot matrix

Ten units of eight profiles, organized into four disjoint groups. Counts are
test-design targets, not catalogue edits or authorization. A blocked profile
does not count as generated or approved.

| Group | Profiles | Required coverage |
|---|---:|---|
| Core occupational quality | 32 | 8 guild receptionists, 8 senior receptionists, 4 guild masters, 4 martial adventurers, 4 bakers, 4 innkeepers |
| Species and naming | 24 | Aim for all 23 canonical species where the chosen supported world allows them, plus one distinct comparison identity; verify lifespan, anatomy, culture, naming and all four beastkin kindreds across the whole pilot |
| Families, children and overlays | 16 | 8 age-appropriate Category 35 profiles, 4 members of two independently linked pairs (one adult pair and one PG sibling pair), 4 compatible occupational profiles with genuine archetype/relationship overlays |
| Rare and signature roles | 8 | 1 signature beloved aristocratic princess adventurer, 3 distinct other royal/court roles, 4 supported frontier/intelligent-monster/rare occupations |
| **Total** | **80** | No image jobs |

Species coverage is a pilot-wide target and may be distributed across groups.
A species that the chosen world cannot support must be reported as blocked.
Relationship records and motifs must be planned atomically. Atomic multi-occupation batches now support distinct primary-role profiles.
Overlay and pair production reservation are still blocked, so the complete
pilot matrix cannot execute. Do not simulate pairs with unlinked individual
reservations.

A pilot sample is not a full role cohort: the planner must first establish
feasibility of the remaining full cohort quotas and motifs. Candidate briefs
can be planned without authoring any final profile. Do not mark a partial
receptionist sample as satisfying the 39/48 or 20/24 full-cohort quotas.

## Negative fixtures (not part of 80)

Exercise duplicate IDs/names; invalid maturity and visual ratings; unsupported
pack species and feature gates; stale source and review hashes; wrong motif or
missing quota evidence; incomplete units; nonreciprocal pairs; concurrent
oversubscription; unauthorized image exports; synthetic unsupported creature
representation. No actual production profile or image is needed for these.

## Release checklist

1. All 1,991 contracts independently reviewed against current source and rules.
2. Every relevant conditional requirement resolved, with explicit setting
   evidence or a documented blocked state. No unsupported representation.
3. Complete full-suite execution on the exact clean release-candidate commit:
   `python assets/npc_library/v1/run_regressions.py --full`.
   Preserve raw output, exit codes, test counts and tested commit.
4. Resolve all failures and rerun; do not rely on algorithm-only checks.
5. Verify world-feature support, multi-role and pair reservation, cancellation
   and closure before any pilot that exercises those paths.
6. Owner explicitly approves the exact pilot scope, contract revisions,
   maximum 80 profiles, and applicable setting. No approval file is created
   by this plan. Keep image export disabled.
7. Each unit independently reviewed, exact reservation verified and closed;
   publish separate completed/blocked/rejected/reserved counts. Review pilot
   quality before any scale-up. No automatic bulk authorization.

## Current execution blocker

Hosted GitHub Actions runs fail before runner allocation (runner_id 0 and
no test steps). The isolated allocation tests can run locally and passed
7 named functions on matching committed source; full checkout and runtime
pytest have not executed in this environment. Use an authenticated existing
repository checkout or repair GitHub runner/billing/permission availability.
Do not provision unrelated infrastructure or claim a full regression pass.

## Additional local regression evidence (2026-11-24)

- Reconstructed the complete planning and allocation modules plus the exact
  planner dependencies (contract predicates, quotas, approval checks, maturity
  checks and SQLite reservation class) from the GitHub connector. The rest of
  the contract compiler and runtime were not loaded into the local environment.
- All 19 existing allocation and planner tests passed, including exact
  reservation closure and stale approval rejection.
- Added five multi-occupation batch regressions; all 24 allocation/planner
  tests passed. Tested planning module Git blob:
  `9f07d8121e85362c22a739c367581e390c1c710e`.
  Tested batch regression Git blob:
  `25cfec2c382928ecae2929eaaaa62bf471024207`.
- Four isolated CLI-function tests using real temporary SQLite and mocked
  repository dependencies passed, including preview without writes, missing
  authorization, pending reviews and pilot cap. The extracted function was
  verified against the committed source (apart from terminal newline).
- Final combined local run: **28 named tests passed**, with resource warnings
  treated as errors. This was a reconstructed subset, not a full checkout.
- New command: `npc_library.py plan-reviewed-batch --requests requests.json
  --unit u00001 --candidates candidates.json`. The requests file maps primary
  occupational role IDs to requested counts. Preview does not write production
  reservations; `--reserve` still requires full independent approval and owner
  authorization. No authorization record exists or was created in this work.
- Pair and overlay planning and full regression execution remain outstanding.


## Linked-unit verification (2026-11-24)

The internal `production_linked.py` API now reserves primary occupations,
archetype/relationship overlays, and reciprocal pair identities in one SQLite
transaction. Exact per-role quota/motif commitments and pair evidence are
required at closure. Missing approved pair records and stale population
snapshots block further reservations. The legacy CLI closure path refuses
linked units.

Local execution on reconstructed planner dependencies: **37/37 named tests
passed**, with resource warnings treated as errors. This includes nine new
linked-unit tests and the existing 28 allocation/planner/isolated CLI tests.
The two thread-concurrency tests were also repeated 20 times:
16 simultaneous authors competing for two pair slots, and eight authors
competing for the same two identities. Each round reserved exactly two and
one pair respectively. Eight independently spawned Python processes also
competed for two pair slots; two succeeded, six were rejected, and four
identities were stored. No partial transactions.

Verified Git blob hashes for locally tested files:
- `production_linked.py`: `01c2c1ed2562e1471744b44c26d8b2b392bc7e62`
- `test_production_linked.py`: `984b0ccf7abb92f2ceba729d3e0dfbee9159c2e9`

Limitations: explicit linked assignments, residual per-role capacity lower
bounds (not a global multi-role feasibility solver), pairs between two new
identities in the same unit, and supplied feature-set validation only.
Pair-level demographic quota predicates are not supported by this API.
Production CLI reservation and closure integration are not authorized or
enabled. The new legacy closure guard has not been exercised against the full
CLI in an authenticated checkout. Actual full schema validation, world-feature
resolution, source compiler validation, current complete review ledger, and
full repository pytest must be verified before enabling the linked API in
production. Hosted CI still fails before runner allocation. No production NPC,
authorization, image or world-state mutation was performed.


## Linked CLI preview and world-feature gate (2026-11-24)

`npc_library.py plan-linked --unit u00001 --candidates candidates.json --world world.json`
now previews an explicitly assigned linked unit using the real reservation
transaction on an in-memory copy of the reservation database. It cannot reserve
or close production units. Existing production write commands must not be used
for linked units. Input JSON has exactly the keys `profiles` (identity-to-brief
map), `obligations` (identity-to-role-to-commitment map), and `pairs` (pair
reservation list). Candidate briefs are not final schema-validated profiles.

The selected world policy requires version 1, status approved, world_id,
distinct actual author and reviewer, reviewed_at, setting_evidence, a nonempty
allowed_species subset of canonical species, species_sha256 matching the
actual bytes of rules/species.json, and enabled_features equal to an empty
list. This is a conservative authoring selection, not proof of runtime
capabilities. No owner/world approval record has been created. Optional
feature grants are deliberately rejected: repository inspection did not
locate an authoritative enabled-world capability registry. The catalogue
has 32 distinct prerequisite tags across 190 gated roles (2,815 coverage
slots); those roles remain blocked in the linked preview. Ungated roles
still require semantic world compatibility review. Legacy single-occupation
and batch write paths are not yet integrated with this world-policy gate.

Locally reconstructed suite: 48/48 named tests passed with ResourceWarning
treated as an error, including six new world-policy/preview tests and five
new isolated CLI-function tests. The complete three new Python files have
verified matching Git blob hashes. The CLI function excerpt also matched
its committed text; the CLI test imports the real npc_library in the repo
but imported the extracted function in the local harness.

Compiler input preflight checked 1,991 unique role IDs, explicit child age
range formats, and the required non-null age/species fields for the category
branches inspected. No findings in these limited checks. This was not
execution of load_contracts on the full package set, not full repository
pytest, and not independent semantic review. All 1,991 approvals remain
outstanding; no approval claims were generated. The full authenticated
checkout remains required to complete verification. Do not authorize the
pilot based on the isolated test counts.


## Canonical prerequisite inventory and unified previews (2026-11-24)

`rules/world_capabilities.json` contains all 32 catalogue prerequisite tags.
Reconciliation against the real role catalogue found no missing or extra tags.
190 roles / 2,815 coverage slots have one or more prerequisites. Eleven
species tags lack canonical species representations; the remaining 21 tags
are unverified for NPC authoring. No tag is enabled. This is the canonical
authoring prerequisite inventory, not an executable setting-capability
registry. Player origin contracts alone do not establish NPC feature support.

World policies now require `capabilities_sha256` in addition to
`species_sha256`. The shared gate checks the selected species subset, registry
vocabulary and actual prerequisite union for all candidates and approved
profiles. `plan-reviewed` and `plan-reviewed-batch` require `--world` and use
the same world gate; `plan-linked` uses the same gate through its adapter.
All three are read-only. A nonempty reservation database is rejected until
the world binding/reconciliation design is verified. Legacy and reviewed
production closure are disabled pending reconciliation. Internal transaction
APIs are not production entry points and are not authorization mechanisms.

Eight new world registry unit tests actually executed locally using Python
unittest, all passed. Git blob hashes matched committed code and tests:
- production_world.py: aeb35dc7e0d92a052fb1bcef89af044b04325fef
- test_production_world.py: c89525069ce6349066aa4131549d9d1b553306ff

The changed CLI, linked preview integration, adapted regression fixtures
and full compiler changes have NOT been run together in an authenticated
checkout. The historical 48-test subset is not a result for this revision.
The new registry is conservative, and runtime feature grants still require
actual implementation evidence and independent review.

Additional source audit fixes: reserved signature princess contract now
requires human, female, apparent 22–28, canonical adulthood, and separate
independently reviewed original-character, public/private misunderstanding
and canonically supported competence/prestige evidence. No unsupported rank
enum was added. The under-18 PG minor helper no longer excludes 16–17-year-old
profiles solely because the species adulthood threshold is lower than 18.
These compiler changes and their new fixtures remain unexecuted on the full
catalogue. No semantic approvals were written. The audit of the signature
brief is an author-side correction, not independent approval.

The regression runner now explicitly invokes contract-status and
world-capabilities before production tests and the audit. It requires the
full suite, unchanged Git HEAD and clean tracked worktree at both endpoints
before reporting clean_revision_verified. A direct local clone attempt failed
with Git exit 128: Could not resolve host: github.com. Hosted CI continues to
fail before runner assignment, with no executed steps. Full repository
execution and independent semantic approvals are still blocking release.
No additional infrastructure should be presumed to resolve these external
blockers. Repair GitHub Actions or use an authorized authenticated checkout,
run `python assets/npc_library/v1/run_regressions.py --full`, then correct
actual failures and obtain independent review before releasing production.

## Integrated NPC system audit (2026-11-25)
Use the life-focused visual revision 3, canonical NPC/<category>/<role>/<full name>/ path, and the approved primary-reference workflow. This integration reconciles the review/world/planner branch with the image branch, not authorization to run production. All independent semantic reviews and trusted image-provider/ledger wiring remain required. Focused and full CI must pass.
