"""Corrective stage, 2026-11-21 (audit finding A-4, reproduced): Isekai's own rule caps what wages and lifts bring the PC in one day
(rules/effects.json budget.per_day_copper). The day's total is read back from canon by the summary every wage or lift path writes
("N copper lifted"); the referee's legacy steal path wrote "N copper change hands", so its lifts went uncounted and never checked the cap:
250 attempts on a rich target lifted 195 copper in one day. Both paths now write the same summary.
Owner direction, 2026-11-21 (test_s8_theft_realism): a lift is no longer bounded by a daily allowance but by what the victim carries
today (rules/theft.json), so the same 150 attempts on one rich target now stop at that person's purse."""
import json
from pathlib import Path

import pytest

from runtime import effects as FX, turn as TURN
from runtime.tests import p1_util as U

PURSE_MAX = json.loads((Path(__file__).resolve().parents[2] / "rules" / "theft.json").read_text())["stations"]["trade"]["purse"][1]


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("s6bases"), settings=("market",))
    finally:
        mp.undo()


def test_lifts_from_one_person_stop_at_what_they_carry_and_are_read_back(bases, tmp_path, monkeypatch):
    U.patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    g = U.fresh(bases["market"], str(tmp_path / "g.db"))
    mark = next(e["id"] for e in g.state["entities"].values() if e.get("role") == "stallholder")
    g.state["entities"][mark]["inventory"]["copper"] = 900          # a target with more than a day's worth to lose
    day0, lifted, lifts = g.state["clock"] // 1440, 0, 0
    for _ in range(150):
        cu = g.state["entities"][g.pc]["inventory"].get("copper", 0)
        U.play(g, "I steal 5 copper from the stallholder")
        if g.state["clock"] // 1440 != day0:
            break
        d = g.state["entities"][g.pc]["inventory"].get("copper", 0) - cu
        if d > 0:
            lifted, lifts = lifted + d, lifts + 1
    assert lifts >= 1, "control: the steal must succeed for the bound to be tested"
    assert lifted <= PURSE_MAX, (lifted, PURSE_MAX)
    assert FX.day_gains(g.state, g.pc, g.state["clock"]) == lifted       # every lift is read back by the cap


def test_the_legacy_lift_writes_the_summary_the_cap_reads():
    fx = FX.TB["theft"]["summary"].format(qty=5, itype="copper")
    assert FX.SUMMARY_RE.match(fx)
