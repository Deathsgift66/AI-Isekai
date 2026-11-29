"""D2 stage 0 (c): the metrics module for the statistical consistency test (absent_town_catchup_v1 5.2), and the daily
kernel kept as the reference arm (`offscreen.advance_daily`).

The statistics are checked against values worked by hand; the town metrics against counts read straight off the event
log here; and the comparison against itself (two seed sets of the same kernel agree) and against a biased kernel (more
illness: the comparison must notice), so the D2 acceptance test that stage 2 runs has teeth before the kernel exists."""
import math

import pytest

from runtime import calendar as cal, catchup_metrics as CM, lifecourse as LIFE
from runtime.tests.test_w7_xs import game, town


def test_welch_z_matches_a_hand_worked_value():
    a, b = [1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 6.0, 8.0]
    # means 2.5 and 5; variances 5/3 and 20/3; se = sqrt(5/12 + 20/12) = sqrt(25/12)
    assert CM.welch_z(a, b) == pytest.approx(2.5 / math.sqrt(25 / 12))
    assert CM.welch_z([3.0, 3.0], [3.0, 3.0]) == 0.0
    with pytest.raises(ValueError):
        CM.welch_z([1.0], [1.0, 2.0])


def test_ks_d_matches_a_hand_worked_value():
    assert CM.ks_d([1, 2, 3, 4], [1, 2, 3, 4]) == 0.0
    assert CM.ks_d([1, 2, 3, 4], [5, 6, 7, 8]) == 1.0
    assert CM.ks_d([1, 2, 3, 4], [3, 4, 5, 6]) == pytest.approx(0.5)      # at x = 2: 2/4 against 0/4
    assert CM.ks_critical(100, 100) == pytest.approx(1.949 * math.sqrt(2 / 100))


def test_wilson_interval_matches_a_hand_worked_value():
    lo, hi = CM.wilson(5, 10)
    assert (round(lo, 4), round(hi, 4)) == (0.2366, 0.7634)
    assert CM.wilson(0, 0) == (0.0, 1.0) and CM.wilson(0, 20)[0] == 0.0


def _years(seed, days, monkeypatch=None):
    g = game(seed)
    here = town(g)
    st, evs = CM.reference(g.state, g.region, here, days, g.seed, pc=g.pc, recorded_at=g.now_fn())
    return g, here, st, evs


def test_town_metrics_count_what_the_log_records():
    g, here, st, evs = _years("cm1", 720)
    m = CM.town_metrics(evs, st, here, g.seed, cal.day(g.state["clock"]) + 720)
    folk = CM.folk_of(st, here)
    # the oracle: the log, read here directly
    assert m["deaths"] == sum(1 for e in evs if e["kind"] == "status_change" and e["payload"]["to"] == "dead" and e["payload"]["entity"] in folk)
    assert m["onsets"] == sum(1 for e in evs if e["kind"] == "life" and e["payload"]["step"] == "onset")
    assert m["weddings"] == sum(1 for e in evs if e["kind"] == "agenda" and e["payload"]["agenda"] == "court" and e["payload"]["step"] == "complete")
    assert m["alive"] == sum(1 for k in folk if st["entities"][k].get("status", "alive") == "alive")
    assert m["alive"] == len(m["ages"]) and len(m["age_at_death"]) == m["deaths"]
    assert 0.0 <= m["partnered_share"] <= 1.0 and m["mean_age"] > 0
    assert m["trader_coin"] and m["improvements_per_trader"] >= 0
    assert set(m) == set(CM.COUNTS + CM.LEVELS + CM.SHAPES)


def test_the_reference_arm_lives_every_day_uncapped_and_leaves_the_input_alone():
    g = game("cm2")
    here = town(g)
    from runtime import project
    before = project.records(g.state)
    st, evs = CM.reference(g.state, g.region, here, 500, g.seed, pc=g.pc)          # past today's 400-day cap
    assert project.records(g.state) == before
    last = max(e["t_start"] for e in evs)
    assert cal.day(last) > cal.day(g.state["clock"]) + 400, "the reference is not capped"


def _arm(seeds, days):
    out = []
    for s in seeds:
        g, here, st, evs = _years(s, days)
        out.append(CM.town_metrics(evs, st, here, g.seed, cal.day(g.state["clock"]) + days))
    return out


def test_the_comparison_passes_the_kernel_against_itself_and_catches_a_biased_one(monkeypatch):
    """Eight seeds a side, two years: far fewer than the 40 the spec's CI slice uses, so only the Welch and KS parts are
    asserted for the kernel against itself (the closeness bound is meant for 40+ seeds); a kernel with ten times the
    illness must fail outright."""
    ref = _arm([f"cmr{i}" for i in range(8)], 730)
    same = _arm([f"cms{i}" for i in range(8)], 730)
    res = CM.consistent(ref, same)
    assert [m for m in CM.COUNTS + CM.LEVELS if abs(res[m]["stat"]) >= 3.3] == []
    assert [m for m in CM.SHAPES if not res[m]["ok"]] == []
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, onset_yearly=min(1.0, 10 * x["onset_yearly"])) for x in LIFE.LC["bands"]])
    biased = _arm([f"cms{i}" for i in range(8)], 730)
    res2 = CM.consistent(ref, biased)
    assert not res2["onsets"]["ok"] and res2["onsets"]["stat"] >= 3.3, res2["onsets"]
