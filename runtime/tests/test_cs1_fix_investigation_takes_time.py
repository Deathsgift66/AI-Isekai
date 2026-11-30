"""Causal S1 fix: the watch names a mystery's suspect only on a day it works the case (the day after the report at the
earliest, `investigate_daily`), as before S1. D4 changed whom it suspects (the clues it holds), never when. Without the gate,
a seeded clue held by a watch member had the victim's first report jail the suspect ten minutes into a new game."""
from runtime.tests import p1_util as U


def test_a_report_on_the_first_turn_opens_no_case_that_day(tmp_path):
    base = U.build_bases(tmp_path, settings=("market",))["market"]
    g = U.fresh(base, str(tmp_path / "x.db"))
    reported = [e for e in g.state["events"] if e["summary"] == "someone reports to the watch"]
    assert reported, "the seeded theft is reported on the walk to the market"
    day = reported[0]["t_start"] // 1440
    early = [(e["seq"], e["summary"]) for e in g.state["events"] if e["t_start"] // 1440 <= day
             and (e["summary"] == "the watch opens a case" or e["kind"] == "sentence")]
    assert not early, early
