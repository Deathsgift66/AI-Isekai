# Phase 65: /review, the last turn redone as the player meant it

`runtime/review.py` (the command, extraction, quota, review mode), `runtime/supersede.py` (`turn_superseded`, `Fold`, `replay`), `runtime/turn.py` (`_play_line`, the review hooks), `runtime/store.py` (`superseded`, `live_clause`,
`hiding`, the free meter), `runtime/index.py` and `runtime/memory.py` (void rows, `rewind`), `rules/review.json`,
`rules/account.json` (`review_free`), `runtime/schemas/event.schema.json`. Tests: `runtime/tests/test_review_command.py`.

## For the player

`/review <what you meant>` (or `/reinterpret`) redoes your last turn the way you meant it.

- Say what you meant plainly: `/review I meant I punch the knight, not the king`, `/review I meant 2 copper, not 3`,
  `/review what I meant was to go to the South Gate`, `/review I meant to say "Good night."`, or just the line again
  (`/review I punch the knight`). If only the misread part is given with what it was confused with ("I meant the knight, not
  the king"), it takes that part's place in your original line.
- The answer says that your last turn was redone and tells the new turn; the old one is not shown again and, in the story, it
  never happened.
- Only your most recent turn, and only while nothing has happened since (no other turn, no command that changed the world).
  A turn can be redone once: a redone turn cannot itself be redone.
- If what you wrote is not a plain deed or line, the game says what to type, and nothing is changed or charged. If it means
  the same deed as what happened (the same kind of deed, the same people or place, the same amounts), the answer is "That is
  what happened.", and nothing is charged.
- If your last line got a question back (and no turn), `/review` simply answers that question with your line.
- The dice are your old turn's dice: redoing a turn never rerolls it.
- Every 50 turns you use give you one free reinterpretation. Without a free one, a reinterpretation costs one turn of your
  plan; with no turn left this month it is refused and nothing changes. `/usage` and every redo show "Free
  reinterpretations left: N".
- Safety is never undone: a refused line stays refused and recorded; a line a review would play is judged like any line; a
  campaign locked for safety cannot be reviewed.

## Engine semantics

**One commit, two parts.** A review commits ONE batch as a new turn of the log (turn N+1 when turn N is superseded):
`turn_superseded` first, then the replacement turn's events. If anything refuses the replacement (a clarification, the same
meaning, a safety door, `authorise_outcome`, a narration failure, a head conflict), nothing commits: there is never a
supersession without its replacement.

**`turn_superseded` (a new kind; `project.SEMANTICS` stays 6).** Payload: `turn` (superseded), `first_seq`..`last_seq`
(its batch, which must end right before the marker), `event_ids` (checked against the log on replay), `request_id` (the
original request), `reason: player_reinterpretation`, `explanation` (the player's words, at most 600 characters),
`replacement_request_id`. Its projection (`supersede._supersede`) is the state at `first_seq - 1`, exactly: entities,
inventories, hp, places, atoms and the atom counter, beliefs, relationships and their log, open items, schedule, claims,
names known, affect and adaptation, clock. The history list keeps one row per seq (the index reads it by seq): the
superseded seqs and the marker hold void rows (`kind` `superseded` / `turn_superseded`, no place, no summary, no atom).
`supersede.apply(state, marker)` without `base=` raises `supersede_base` (and `project.apply` has no handler for it at
all); every full-stream reader (store, chain, checkpoint, compat, memory, index) replays through `supersede.replay` /
`supersede.Fold`, which keeps one copy of the state before each superseded batch. A stream with no marker replays exactly as
before (`test_golden_replay_guard`, `test_old_fixtures_replay_unchanged`); the fixtures and golden hashes are unchanged and
were not regenerated.

**Why no SEMANTICS bump (lead decision, the `attempt` precedent).** docs/systems/INSTRUCTIONS.md requires a bump only when the projection of
PAST events changes. `turn_superseded` is a new kind: no existing campaign contains one, and no earlier kind projects
differently, so every stored stream projects byte-identically under this code. The handler is gated on the kind's presence
only, exactly as `attempt` was added (`test_round7_memory.py::test_attempt_is_a_new_kind_only`). `rules_version` changes
with any edit of a `REPLAY_CODE` module: the projection lives in `runtime/supersede.py`, which is in `project.REPLAY_CODE`
(fingerprinted like `project.py`), so `rules_version` changed (ce8e4e9fada3 to 4653d758e2d8 at the time of writing) and older
checkpoints are rebuilt, as after any replay-code change. Ordinary play is otherwise identical: a masked comparison of the three
p1-mix seeds, sixty turns each, on f1ac616 and on this branch (every event, projected state, scene text, segments and meta,
response, stored response and index row, with `rules_version` and `presentation_version` masked) is identical (480 events,
9,876 index rows; digest 0892c44474c1e310 on both); the one other difference, the index anchor (the chain hash), recomputes
exactly from the base events with only `rules_version` replaced.

**A refused replacement supersedes nothing.** The supersession commits only together with an accepted replacement: if the
replacement is refused at any door (input, canon, the confirm gate's question, a clarification, the same meaning, the outcome
boundary, a narration failure), nothing is written, the superseded turn stands, nothing is charged, and a safety refusal is
recorded as an attempted incident like any line.

**Review mode** (`review.enter` / `leave`). Before the replacement is read, the game stands on the projection of the marker
(the world before turn N), its PC is the PC before turn N (a death the superseded turn ended in is undone with it; `pc_id`
is written back in the commit), its index is rewound to `first_seq - 1` (`MemoryService.rewind`, one rebuild), the store hides
the superseded range (`Store.hiding`) and the world's dice slot is turn N (`Game._dice_turn`, read by `world()`, so
`referee.roll(seed, N)`). The replacement then runs through `Game._play_line` unchanged: reader, discretion and safety
doors, interpretation, the confirm gate, mechanics, world steps, narration, `outcome.authorise_outcome` over the complete
batch (marker included), the digest-sealed `commit_turn` on the real head. A question the replacement raises (a risk to
confirm, an amount, a journey) is stored bound to the real head with the review it belongs to (`kind: review`); the answer
plays the review again with that answer; any other line cancels it.

**Out of every read.** The superseded events and scene stay in the log and the hash chain (the audit record; `verify` and the
chain walk see them). Meta `superseded` (written in the review's own commit, sealed) lists the ranges, and these reads leave
them out: `recent_scenes` (the narrator's scene record), `utterances` (conversations), `visits`, the debt ledger's
repayments (`_repayments`), chronicle and codex details, `/inspect` hand-overs, recall's neighbour lookups. The index holds
only void event rows for them (no observation, posting, text, cause, memory class or move), identically on rebuild and on
the incremental path (`index._update`), so `checksums` match.

**Checkpoints.** A checkpoint taken inside a superseded batch cannot project the marker (`supersede_base`): `Store.state_at`
passes over it to an older one (or a full replay), so it is never trusted past the supersession.

**Ledger.** The review is its own request id: its own fingerprint (door `command:/review`), its own recorded readings and
receipt (whose first event id is the marker). The original request's response, recorded readings and receipt are untouched.
A resend of the review id returns the stored response and the same receipt and writes nothing; the id with other words is
refused (`reused with a different payload`).

**Safety.** The input door judges the `/review` words, then the extracted line again (`safety.recheck`), then the turn's own
doors judge the replacement. Incidents, the safety window and the sealed log are append-only and never touched; when the
superseded turn's moment holds an incident, the log gains one `reinterpreted` entry (operator log, hash-chained). A locked
or cooled-down campaign refuses `/review` at the first door.

## Limits and quota

- Quota (`rules/review.json` `free_every_turns` = 50): free credits = floor(turns used / 50) - free reviews used, where turns
  used is the campaign billing meter's turn count summed over every month it keeps (`cost.record`, about a year). A free
  review commits with `meter.turn = False` (its tokens are still counted) and adds 1 to meta `free_reviews_used` in its own
  commit. A paid review counts as one turn used on the meter (so it can itself complete a block of 50). Same-meaning,
  guidance, refused and failed reviews charge nothing.
- With no free credit, a review needs a turn of the plan (`cost.admit`); with none left it is refused (`limit`) before
  anything is staged. A free review is allowed with the plan's turns used up; the token cap still applies.
- Account ledger: `/review` is held like a gameplay turn; a free review is classified `review_free` (campaign turn 1,
  billable 0); a paid one is classified like any played turn.
- At most one review per turn: the replacement's scene carries `review`, and such a turn cannot be reviewed.
- Cost: entering review mode rebuilds the index up to the superseded turn (proportional to the campaign's history), once per
  review.

## Not covered

- Reading quality: the extraction is structural (a meaning frame, a trailing contrast, a bare restatement) and the line then
  goes through the normal reader; a misreading of the explanation is a reader error like any other, and the same-meaning
  check compares the readings, not the player's intent.
- Meta outside events that the superseded turn's commit changed is restored only for what the turn writes about itself
  (`last_breach`, `discretion_proposal`, `turn_limit_notice`, `pc_id`); `last_contract` is replaced by the replacement's.
  Scene-hook cooldowns (`scene_hook`) of the superseded scene stay (presentation only).
- A bridged history (rules that can no longer replay a superseded batch) is not handled beyond the general bridge.

## Rulings changed

- `runtime/tests/fixtures/p1_mixed_play_base.json` regenerated (lead decision under the owner's delegated authority) because
  `rules_version` changed with the new replay code (`supersede.py` in `REPLAY_CODE`); the rows' `state` hashes include every
  event's `rules_version`. The fixture had no builder in the repository, so one was reconstructed from the test's own row recipe
  and committed: `runtime/tests/fixtures/build_p1_mixed_play.py` (`python3 -m runtime.tests.fixtures.build_p1_mixed_play`).
  Evidence before regenerating: the masked comparison of ordinary play (base f1ac616 against this branch, `rules_version` and
  `presentation_version` masked: every event, state, scene, response and index row) is identical, digest 0892c44474c1e310 on
  both sides. The regeneration changed exactly the 180 `state` hashes (3 seeds x 60 rows); kind, event kinds, event payload
  hashes and text: 0 changes; the line list is unchanged. `runtime/tests/golden` and the base projector fixtures are untouched.
