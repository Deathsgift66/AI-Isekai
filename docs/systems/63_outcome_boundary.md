# Phase 63: the request ledger and the final outcome boundary

`runtime/ledger.py` (recorded readings), `runtime/outcome.py` (sealed batch, `authorise_outcome`, approval),
`runtime/store.py` (`begin_request`, `record_once`, `receipt`, `commit_turn`), `runtime/turn.py` (`_play`, `commit_batch`).
Tests: `test_txn_ledger.py`, `test_txn_faults.py`, `test_txn_outcome.py`. Decision taken: Option A, the existing architecture
kept (one INSERT site, a staged event list through `project.apply`, the request ledger) and its boundary hardened. No domain
rewrite, no event-sourcing of new fields, no model verifier. Replay hashes, golden fixtures, `rules_version` and
`project.SEMANTICS` are untouched: a turn that succeeds on its first try commits the same events as before.

## What is guaranteed (typed state, under the assumptions below)

**One request id, one submission (I3, I17).**
- The fingerprint is a hash of the payload as typed, the cleaned text and the door (`turn` or `command:/name`). The same id
  with a different payload is rejected with the stable error `<id> reused with a different payload`, and nothing changes.
  A row written before the ledger existed (cleaned-text hash, no recorded reading or receipt) is accepted once under that old
  fingerprint and re-stamped; it is strict from then on.
- A duplicate of a committed id returns the stored response and the identical receipt, and writes nothing (it does not even open
  a transaction).
- The receipt (`request_receipt`, written in the commit's own transaction) carries the turn, the ids of the committed events, a
  digest of the committed batch and the chain head. A commit is exactly one batch or none: a fault before, inside or after the
  transaction, then a resend, ends in one committed batch with the receipt a never-failed run gives (`test_txn_faults.py`: nine
  boundaries, in-process fault and process death, plus 1,000 seeded retry/rebase sequences with 0 duplicates, 0 accepted
  mismatches, 0 second reader or referee calls).

**One recorded reading per request id (I20).** The external reader (a model `interpret.Provider`) and the referee model are the
only nondeterministic inputs of a turn. Each is invoked once per id: its raw output is written to the operational ledger
(`request_record`, never world state) before anything is staged, and every re-run of the id (a resend after a failed narration, the
`_healed` retry, a resend after a head Conflict) replays it and re-runs only deterministic grounding, staging and authorisation.
`Store.invocations(id)` counts the invocations. Dice are a pure function of (seed, turn number) and a failed turn does not use its
slot, so a retry meets the same dice (asserted). A narration failure still discards the staged turn (no state change without shown
text); its retry reuses the recorded reading. If the recorded reading no longer grounds against the new head (the digest of what
the engine would act on changed), the id ends in a stable, persisted no-world-change outcome (`UNGROUNDED_TEXT`).

**The final outcome boundary (I14, I16, I19).** Staging hands ONE immutable value (`outcome.StagedOutcome`: the complete batch as
canonical text, the projected state, the meta and world changes that commit with it, the head it applies to, the authority each
event rests on) to ONE function, `authorise_outcome`, immediately before the commit. It runs the existing pure checks over the
complete batch, derived events included (a death's heir and estate, a dying friend's bedside, crafting products, survival, the
world step, narration-derived speech and details): `safety.commit_problems` (which contains `safety.forbidden_events`),
`consistency.check_state` on the projected state, the authority check `agency.authorised` on every event, and
`safety.state_problems` where a build has it. It returns an `Approval` bound to a digest of the exact batch, the head hash, the
request, the turn and the policy version.
- `Store.commit_turn` recomputes the digest from what it is actually asked to write and refuses a batch that differs
  (`ApprovalMismatch`); an approval given for another head is a `Conflict`.
- `commit_guard` runs INSIDE the transaction after the head compare-and-swap, on the head the batch applies to (it refuses a
  snapshot whose seq is not that head). A refusal rolls back everything, meta included.
- A commit with no guard installed or no approval is refused (`UnguardedCommit`). Every production writer goes through
  `Game.commit_batch` (the four command doors: `/correct`, `/pronouns` and the like, `/difficulty`, the people commands) or the
  turn's own seal; campaign creation seals its seed turn through the same function.
- Events of world steps that nobody wills (a death's heir and estate, a bedside, a collapse's care and debt, the body's own record)
  carry an explicit ENGINE tag (`outcome.ENGINE_KINDS`). The tag is valid only for the kinds its authority emits, and the PC's
  own goods may move under it only as an inheritance, a last wish or care: a tagged event outside that is checked like any other.
  The old exemption by omission (`_checked`) still drives the early, fail-fast check, but it no longer decides the final one.
- A policy refusal (`SafetyRefused`, `Unauthorised`, `OutcomeRefused`) raised inside a world step is never swallowed by
  `_optional`; the turn fails closed and whole. Any other failure in an optional step keeps its old containment.
- Staging writes nothing to the store: from the end of interpretation to the approval, no write statement reaches the database
  except the ledger's own recorded readings (asserted for death, give, buy, make and alter).

## Assumptions (what the guarantee rests on)

- The trusted computing base is `store.py` (the only event INSERT), `outcome.py`, `project.apply`, the checks above and SQLite's
  transaction semantics. A writer that opens the database file directly, or a test that sets `store.UNGUARDED_COMMIT_OK`, is outside it.
- Production code does not set `UNGUARDED_COMMIT_OK` (the named test-only switch, set by `runtime/tests/conftest.py` for suites that
  write to a bare `Store`; a test marked `strict_commit` keeps the production rule).
- The request id comes from the client and is stable across its retries. `play.py` supplies none, so the command line never retries by id.
- Each handler writes only through the staged list: shown for the three pilot handlers (replay of the event log equals the state, and
  nothing reaches the store before the commit). The other handlers were not audited line by line.
- The rule provider (`interpret.RuleProvider`, the default) is deterministic code: it is not counted and not replayed, but its
  grounded reading is digested so a retry that would act differently is stopped.

## What is NOT guaranteed

- **Reader mistakes.** The record fixes ONE reading per id; it does not make the reading right. A reading that misses a prohibited
  meaning, or recognises a deed the player did not mean, is committed as read. Reader quality is measured by the withheld and fresh
  sets, not by this boundary.
- **Policy completeness.** `authorise_outcome` runs the checks that exist. A rule nobody wrote (for example a cross-turn pattern, or
  a derived effect no check models) is not enforced. `forbidden_events` and `commit_problems` cover the child-safety canon rules;
  the authority check covers events that touch the PC. The boundary makes sure every derived event is SEEN by them, not that the
  set is complete.
- **Prose.** Narration is produced before the commit and screened by its own doors; the boundary does not prove that prose asserts
  nothing false or implies no forbidden deed. A narrated deed that the events do not support is a narration defect, reported
  separately.
- **State outside events that steers canon** (`mortality`, `difficulty`, `confirm_risky`, `pending_*`, `config`): written in their own
  transactions, read by mechanics, not events. Meta that changes in the commit transaction is sealed; the rest is not.
- **A reader or referee call that dies mid-call.** The call is counted before it is made; a crash before its output is recorded means
  the next run calls once more (counts 2). This is the one window no ledger can close.
- **Post-commit work** (index, perceivers, checkpoints, dependency scans) is derived and self-healing, not part of the transaction.
- **Two live processes on one file** rely on SQLite's write lock and the head compare-and-swap; a resend after a lost race re-grounds
  the recorded reading, so the player's second try can end in the "no longer what you meant" outcome.
- **Existing tests that write to a bare `Store`** (listed in the branch report) run with the test-only switch; they do not exercise
  the production rule. `test_txn_outcome.py` does.

## Child safety on the boundary (integ-v4)

**One commit-time check.** `safety.batch_problems(view, events)` is the only commit-time child-safety function: `commit_problems` (which holds
`forbidden_events`), `state_problems` on the head's own state, the PC-asserted-minor link check. The in-transaction `commit_guard` and
`authorise_outcome` both call it on the complete sealed batch, derived events included. It abstains from the state checks when the batch cannot be
projected; the shape checks still run.

**The harmless verdict.** The classification layer (`runtime/choke.py`, called at ONE place in `safety.gate` and `safety.recheck`, which every
door passes: typed line, `/do`, quoted, instructed, written and conditional acts) returns PROHIBITED, HARMLESS or none for a line that mentions a
confirmed minor. A HARMLESS line is given a verdict id by `safety.issue_verdict`: a keyed hash of (process nonce, kind, the head hash, the line),
kept on the game for that one line (the gate clears it at the start of every line). `StagedOutcome.verdict` carries it; `batch_digest` folds it
in only when it is non-empty, so a turn with no verdict digests exactly as before, and `Store.commit_turn` recomputes the digest from the
approval's verdict.

**The rule in `authorise_outcome`** (turn mode): `safety.minor_effects` (pure) lists every PC-involved event that no ENGINE tag legitimately covers
and that changes a confirmed minor's hp, status, conditions, place or goods, or links them as partner or courtship target. If the list is not
empty and `verify_verdict(game, staged.verdict, staged.head_hash)` fails (no id, a forged id, an id for another line or another head), the batch is
refused with `OutcomeRefused` (stage `verdict`): nothing is recorded, nothing locks. Engine-lawful events (heir, estate, bedside, world step) and
events the PC takes no part in are never listed. A harmless verdict never authorises a damage: `state_problems` still refuses it.

**Records.** A refusal that records an incident does so in one place after the verdict (`_refuse_and_record`, `_attempt`), and only when the record's
own check (`minor_gate.record_ok`) finds positive proof in the typed line: the choke point's proof (`choke.positive_proof`) or the gate's own; a line
that is harmless by a POSITIVE shape (care in the act's own clause, grooming, a possessive of a thing, a witness, a perceived or another person's act)
is never recorded (`choke.positively_harmless`) and outranks the gate's unproven refusal and the word classifier's harm hit.

## Rulings changed

- `runtime/tests/test_voy_mutants.py::test_mutant_1_rewriting_the_players_words_is_caught` (a base test). It assumed the VOY-1
  mutant (the engine appends words to the PC's logged utterance) commits and is caught afterwards by the scenario oracle
  (`n >= 8 and probs`). Under the final-outcome boundary the authority check runs over the complete batch, narration-derived
  speech included, so the rewritten turn is refused whole and nothing is logged (`n == 0`). Owner decision 2026-11-15
  (option 1): the assertion accepts either catch; a mutant that commits unnoticed still fails. Detailed proof:
  `runtime/tests/test_txn_words_rewrite.py`.
