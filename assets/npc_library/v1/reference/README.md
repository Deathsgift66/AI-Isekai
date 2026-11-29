# Reference packages (NPC-15)

Testing fixtures and the gold standard authors imitate. They are not production content: they live outside `NPC/`
and `households/`, so `validate`, `manifest`, `coverage`, `relocate`, `reserve` and `master_quality_audit.py` never
read them (`npc_library.REFERENCE_DIR`). `test_reference_packages.py` validates all six together in a temporary copy
of the library and runs the production sequence end to end on packages 2 and 6. Update them whenever the schema or a
validator changes.

| Package | Unit | Characters | Shows |
|---|---|---|---|
| `p1-guild-receptionist` | u90001 | Imrisa Halun (human, `s01-guild-receptionist`) | single, open, very attractive adult whose romance style is shy, not forward; both receptionist quota tokens |
| `p2-married-merchants` | u90002 | Gammet and Sorrel Nettlebank (halfling; `s22-general-store-owner`, `s21-food-preserver-pickler`) | married couple, one household, reciprocal spouse links, a plain abrasive adult |
| `p3-minor-and-guardians` | u90003 | Iolan Hendrach (9), Annedd Hendrach, Maelan Pentrell (human, west) | a PG minor with both guardians authored, parent/child links, steading names |
| `p4-dwarven-household` | u90004 | Maudra Ordsdottir, Skeld Harnsson, Dunrik Maudrason (dwarf) | two generations, patronymic and matronymic, spouses keep their clans |
| `p5-inn-cat` | u90005 | Bellows (`kind:cat`, entity class animal, `s43-inn-mascot`) | the nature block in place of the living-person checklist; PG only; human-equivalent apparent age |
| `p6-rival-partners` | u90006 | Bresna Zelvany (human, east), Tobbel Kettlegate (gnome) | pair role `s44-business-partners-with-a-long-rivalry`, reciprocal `business_partner` links, a pair review |

## Layout of a package

- `NPC/...` and `households/...`: the profiles and household files, at the paths the tool expects.
- `reservation.json`: the linked reservation (`obligations`, `pairs`). The `--candidates` file for `reserve` is this
  object plus `"profiles": {id: profile}`.
- `review_bodies/contracts/<role>.json`: example `approve-contract` bodies (seven evidence dimensions, findings).
- `review_bodies/characters/<id>.json`: example `review-character` bodies (evidence tokens, role evidence per role,
  overlays and pair roles included, findings).
- `review_bodies/pairs/<role>.json`: example `review-pair` body (package 6).

Every body carries an `_example` marker. `review-character` keeps extra keys in the record, so remove `_example` before
using a body for real. Bodies never carry hashes or timestamps; the tool computes them. Every record field, evidence
token, approval state and hash rule is in `../REVIEW_RECORDS.md`.

## Sequence (from the repository root, on a library you may write)

```
npc_library.py approve-world --world-id W --author A --reviewer B --evidence TEXT
npc_library.py approve-contract --role R --author A --reviewer B --record review_bodies/contracts/R.json   # per role
npc_library.py reserve --unit u90002 --candidates CANDIDATES.json
# copy the package's NPC/ and households/ into the library
npc_library.py validate --unit u90002
npc_library.py review-character --id npc-x --author A --reviewer B --record review_bodies/characters/npc-x.json
npc_library.py review-pair --role R --members npc-a npc-b --author A --reviewer B --record review_bodies/pairs/R.json
npc_library.py close --unit u90002
npc_library.py coverage-details          # profile coverage counts them; visual coverage stays 0
npc_library.py stages --unit u90002      # ... character_review_passed, image_prompts_complete
```

Author and reviewer must differ (case-insensitive). An unapproved or unclosed profile never counts; any edit after
review makes the review stale and drops the profile from coverage.

## Known findings

- `validate` warns `no naming standard for species 'kind:cat'`: the naming validator has no row for `packs.json`
  kinds (animals take call-names, `noncore_policy`).
- `master_quality_audit.py` reports `missing engine personality` for the cat: it demands `personality.engine` of every
  complete profile, while the schema and validator require it only of people.
