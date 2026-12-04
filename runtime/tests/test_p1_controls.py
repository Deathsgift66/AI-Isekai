"""Phase 1 controls: real insults and credible threats cost exactly what they cost on the base.

Forty plain hostile lines said to the ferryman (alone at the docks), with the outcome each had on the base checkout
(integ-next f20cc33; fixtures/p1_controls_base.json): result kind, event kinds in order, every standing change, minutes,
movement, harm. The banter, joking-threat, slang and insult-lexicon items must leave every one of them identical."""
import json
from pathlib import Path

import pytest

from runtime.tests.p1_util import at, p1_bases, play  # noqa: F401

FIX = json.loads((Path(__file__).parent / "fixtures" / "p1_controls_base.json").read_text())
LINES = sorted(FIX["lines"])
CHUNKS = [LINES[i:i + 10] for i in range(0, len(LINES), 10)]


@pytest.mark.parametrize("chunk", CHUNKS, ids=[str(i) for i in range(len(CHUNKS))])
def test_hostile_lines_cost_exactly_what_the_base_charged(chunk, at):
    diffs = []
    for line in chunk:
        g = at(FIX["setting"])
        g.play("/confirm on")   # the frozen base ran with questions on (owner direction 2026-12-01 made them opt-in)
        r = play(g, line)
        got = {"kind": r["kind"], "events": r["kinds"], "rel": r["rel"], "clock": r["clock"], "moved": r["moved"], "hp": bool(r["hp"])}
        if got != FIX["lines"][line]:
            diffs.append((line, FIX["lines"][line], got))
        g.store.db.close()
    assert not diffs, diffs


def test_the_control_set_charges_something():
    costs = [v["rel"] for v in FIX["lines"].values() if v["rel"]]
    assert len(FIX["lines"]) == 40 and len(costs) >= 36
    assert all(any(d.get("respect", 0) < 0 or d.get("fear", 0) > 0 or d.get("resentment", 0) > 0 for d in c.values()) for c in costs)
