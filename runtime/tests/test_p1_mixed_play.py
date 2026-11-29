"""Phase 1 mixed-play differential: three seeds, sixty turns each, of ordinary play no phase 1 item is meant to change
(moves, looks, purchases with their yes, waits, talk, searches, confirmed and refused risky deeds). The expected rows
were generated from a base checkout (integ-next f20cc33) into fixtures/p1_mixed_play_base.json: per turn the result
kind, the shown text, the event kinds, a hash of every event's payload and a hash of the whole projected state. Identity
is asserted after every item.

One row's text was updated after the base, for two deliberate presentation fixes with its events and state unchanged:
p1-mix-b turn 22, a climb that rolled a failure, now reads "You try to climb the wall." (narration phase 1: a failed
deed is never shown as done) and "you fall and are bruised" (referee.plainify verb agreement).

Sixteen rows' events hash was updated for P2 (acquisition provenance): every transfer now carries an optional `method`
(purchase, sale, gift, ...) the projector never reads. Each row was accepted only because its events hash with `method`
removed equals the base hash exactly, and the state hash is unchanged.

Events and state hashes were regenerated for causal S1 and S2 (2026-11-21, owner-approved world semantics), accepted only
because the result kind and shown text of all 180 rows are unchanged, and the event kinds differ on 9 rows alone, by
world life: the town tick's report to the watch is made in person after the walk (D6), so it moves from turn 0 to turn 6
on every seed; a pickpocket's talk is an event claim plus an attribution claim (S1); and on p1-mix-b the witnesses' report
and the case move from the theft's turn to turn 48, when they reach the watch. The gate script asserted exactly that.

State hashes (all 180 rows) and 21 events hashes were regenerated for baking (owner ruling 2026-11-23: flour, an oven,
the recipe): stallholders and merchants now stock flour, so every state differs from turn 0, and a relate event's reason
code cites an event whose seeded wares changed. Accepted only because the result kind, event kinds and shown text of all
180 rows are unchanged and every row's events are byte-identical to the base once the `§` reason codes are set aside.
The first attempt moved a seeded noble's household (retinue wares shared the retinues stream); seed.py now draws a good
added since on its own stream, as step 7 always did, and the rows above were compared only after that fix.

Rows were regenerated again on 2026-11-22 for two owner-directed world additions: the well-off and their guards seeded
last on their own stream (theft step 2, rules/theft.json `retinues`), and goods added to role_sells (economy step 1;
their seeded stock drawn on a per-person stream, rules/economy.json `stock_goods_first_stream`). Accepted only because,
with the retinues off, turns 0 to 30 of all three seeds equal the previous rows exactly, state hash included; and every
other difference traces to those additions: the retinue's create events shift every later sequence number (the
`reason_code` of a relate, and the sequence-keyed choice of a speech filler or a scene hook), the merchant's or noble's
party heads out at dawn and in at dusk (one extra "heads off" in two rows' text), and the new sellers (a smith with iron,
a midwife with remedies, ...) trade through the days on the town's tick. No row's result kind changed.

State hashes (all 180 rows) were regenerated on 2026-11-26 for the P0 performance fix (project.apply copies a person's
row on first touch instead of every row per event): project.py is replay code, so rules_version changed (4653d758e2d8 to
c06ddb9291bc) and every event row in the state carries it. Accepted only because with that one string set back, every
row's state hash equals the base, and its result kind, event kinds, events hash and shown text are unchanged."""
import hashlib
import json
from pathlib import Path

import pytest

from runtime import llm, narration as N, turn as TURN
from runtime.tests.p1_util import BRIEF, patch_clock
from runtime.tests.test_p01_narration import NOW

FIX = json.loads((Path(__file__).parent / "fixtures" / "p1_mixed_play_base.json").read_text())


def _h(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:16]


@pytest.mark.parametrize("seed", sorted(FIX["seeds"]))
def test_sixty_turns_of_ordinary_play_are_byte_identical_to_the_base(seed, monkeypatch):
    patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", True)
    g = TURN.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    diffs = []
    for n, (line, want) in enumerate(zip(FIX["lines"], FIX["seeds"][seed])):
        seq0 = g.state["seq"]
        r = g.play(line)
        evs = list(g.store.events(seq0 + 1))
        got = {"kind": r.kind, "kinds": [e["kind"] for e in evs], "events": _h([[e["kind"], e["payload"]] for e in evs]),
               "state": _h(g.state), "text": r.text}
        bad = [k for k in got if got[k] != want[k]]
        if bad:
            diffs.append((n, line, bad, {k: (want[k], got[k]) for k in bad if k != "state"}))
            break                                         # later turns follow from the first difference
    assert not diffs, diffs


def test_the_fixture_is_three_seeds_of_sixty_turns():
    assert len(FIX["lines"]) == 60 and len(FIX["seeds"]) == 3 and all(len(v) == 60 for v in FIX["seeds"].values())
