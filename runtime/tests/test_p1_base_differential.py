"""Phase 1 base-differential: the 261 corpus lines that already worked on the base (integ-next f20cc33) do exactly what
they did there. The expected outcomes were generated from a base checkout (docs/working/phase1/
base_differential_signatures.json): result kind, event kinds in order, whether the PC moved, whether the inventory
changed, every standing change, and the minutes that passed. NPC wording is not compared. Asserted after every item."""
import json
from pathlib import Path

import pytest

from runtime.tests.p1_util import AXES, at, fresh, p1_bases, patch_clock, play  # noqa: F401

SIG = json.loads((Path(__file__).resolve().parents[2] / "docs" / "working" / "phase1" / "base_differential_signatures.json").read_text())
KEYS = sorted(SIG, key=int)
# Listed exceptions. The signature LINE does what it did; its PRELUDE is a line an approved item changed, so the town's
# once-a-day tick (advance, tell: staged by the first committed turn of the day) now lands on the prelude's turn instead
# of on the line's. For these keys the tick kinds are left out of the comparison; everything else is compared.
#   prelude "I try to lift the big table over my head." (three signatures) asked to STEAL on the base (nothing
#   committed); P1-A3 reads it as the feat of strength it is, which commits a turn.
PRELUDE_CHANGED = {"I try to lift the big table over my head.": "P1-A3"}
TICK = ("advance", "tell")
# Causal S1, D6 (approved): a report to the watch is made in person, after the walk to the watch house, so the town tick's
# report (the `tell` right after `advance`) no longer lands on the first committed turn but after the walk to the watch
# house. That tick report alone is left out on both sides: on the base, a `tell` right after `advance`; on this run, an
# event summarised as a report right after `advance`. Any other report or tell is compared, as is every other field (all
# 161 lines that differed, differed by that tick report alone).
REPORT = "someone reports to the watch"
# Owner-directed "when" work (2026-12-02): "a while" is half an hour, no longer the ten minutes of a bare wait (a blind
# generator's reading of "rest a while" was 15 to 240 minutes). Only the minutes differ; everything else is compared.
CLOCK_CHANGED = {"I rest a while.": 30}


def _without_tick_report(kinds: list[str]) -> list[str]:
    return [k for i, k in enumerate(kinds) if not (k == "tell" and i and kinds[i - 1] == "advance")]
CHUNKS = [KEYS[i:i + 29] for i in range(0, len(KEYS), 29)]


@pytest.mark.parametrize("chunk", CHUNKS, ids=[f"{c[0]}-{c[-1]}" for c in CHUNKS])
def test_lines_that_worked_on_the_base_are_unchanged(chunk, at):
    diffs = []
    for k in chunk:
        s = SIG[k]
        g = at(s["setting"], *(s["prelude"] or []))
        r = play(g, s["line"])
        evs = r["events"]
        got = {"kind": r["kind"], "events": [e["kind"] for i, e in enumerate(evs)
                                             if not (e["summary"] == REPORT and i and evs[i - 1]["kind"] == "advance")],
               "moved": r["moved"], "inv": r["inv"], "rel": r["rel"], "clock": r["clock"]}
        want = dict(s, events=_without_tick_report(s["events"]))
        if s["line"] in CLOCK_CHANGED:
            want["clock"] = CLOCK_CHANGED[s["line"]]
        if any(p in PRELUDE_CHANGED for p in (s["prelude"] or [])):
            want["events"] = [e for e in want["events"] if e not in TICK]
            got["events"] = [e for e in got["events"] if e not in TICK]
        bad = {f: (want[f], got[f]) for f in got if got[f] != want[f]}
        if bad:
            diffs.append((k, s["line"], bad))
        g.store.db.close()
    assert not diffs, diffs


def test_the_signature_set_is_whole():
    assert len(SIG) == 261
