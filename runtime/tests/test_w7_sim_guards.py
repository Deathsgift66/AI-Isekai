"""W7-R2 world-simulation protections the W7 audit found unguarded (SIM mutations M6, M10, M11).

(test_w7_simulation.py belongs to W7-R1 and is not touched.)"""
import copy

from runtime import calendar as cal, lifecourse as LIFE, offscreen as OFF
from runtime.tests.test_p40_offscreen import game, run, town


# ---------- M6: the catch-up cap (decision G11) ----------

def test_a_long_absence_is_caught_up_for_at_most_the_cap_and_a_short_one_in_full():
    """Kills SIM M6 (no catch-up cap): a town the PC returns to after a long absence lives only the last
    max_catchup_days; a short absence is lived whole (control)."""
    cap = OFF.AG["max_catchup_days"]
    g = game("w7cap")
    here = town(g)
    d_sim = g.state["entities"][here]["sim_day"]
    d_sim = d_sim if d_sim is not None else cal.day(g.state["clock"])

    def back_after(days):
        st = copy.deepcopy(g.state)
        st["entities"][here]["sim_day"] = d_sim
        t = st["clock"] + days * cal.MIN_PER_DAY
        st, e = g._raw(st, "time_pass", {"reason": "away"}, st["clock"], t, 99, summary="away")
        g._news, g._triples = [], []
        out, events = g.offscreen(st, [], 99)
        return out, events, cal.day(t)
    out, events, d1 = back_after(cap + 60)
    lived = [cal.day(e["t_start"]) for e in events if e["kind"] in ("agenda", "economy", "life", "faction")]
    assert lived, "the town should have lived some days"
    assert min(lived) > d1 - cap, (min(lived) - (d1 - cap), "days lived beyond the cap")
    assert out["entities"][here]["sim_day"] == d1                          # and it is marked as simulated up to now
    out2, events2, d1b = back_after(25)                                    # control: a short absence is lived from the first day
    lived2 = [cal.day(e["t_start"]) for e in events2 if e["kind"] in ("agenda", "economy", "life", "faction")]
    assert lived2 and min(lived2) <= d_sim + 3


# ---------- M10: the jailed live no off-screen life ----------

def test_a_jailed_trader_does_not_trade_off_screen_and_a_free_one_does():
    """Kills SIM M10 (jailed NPCs trade and pursue agendas)."""
    g = game("w7jail")
    folk = OFF.townsfolk(g.state, g.region, town(g))
    sellers = [k for k in folk if OFF._sells(g.state["entities"][k].get("role"))]
    assert len(sellers) >= 2
    jailed, free = sellers[0], sellers[1]
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][jailed]["jailed_until"] = (d + 30) * cal.MIN_PER_DAY
    st2, props, _ = run(g, st, d, d + 5)
    touched = {p["payload"].get("entity") for p in props if p.get("kind") in ("economy", "agenda", "life")}
    assert jailed not in touched
    assert st2["entities"][jailed].get("inventory") == st["entities"][jailed].get("inventory")
    assert free in touched                                                  # control: the same span moves a free trader


# ---------- M11: one inheritance per heir ----------

def test_someone_who_already_carries_on_another_place_is_passed_over_not_proposed():
    """Kills SIM M11 (succession ignores who is already an heir): the proposal would be refused by the projector and the
    whole span silently dropped (SIM-18), so the dead person would stay 'alive' and an incident would be logged."""
    g = game("lc6")
    folk = OFF.townsfolk(g.state, g.region, town(g))
    sellers = [k for k in folk if OFF._sells(g.state["entities"][k].get("role"))]
    dead = sellers[0]
    heir = next(k for k in folk if k not in sellers[:1] and not OFF._sells(g.state["entities"][k].get("role")))
    other = next(k for k in folk if k not in (dead, heir))
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    home = st["entities"][dead].get("home_loc")
    st["entities"][dead] |= {"partner": heir, "routine": {"day": home, "night": home},
                             "illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying", "dying_since": d - 1,
                                         "treated_until": None, "routine_before": st["entities"][dead]["routine"]}}
    st["entities"][heir]["partner"] = dead
    st["entities"][heir]["heir_of"] = other                                # already carries on someone else's place
    st["entities"][other]["status"] = "dead"
    before = len(g.store.get_meta("incidents", []))
    saved = LIFE.LC["bands"]
    LIFE.LC["bands"] = [dict(b, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for b in saved]
    try:
        st2, props, _ = run(g, st, d, d + 1)
    finally:
        LIFE.LC["bands"] = saved
    assert st2["entities"][dead]["status"] == "dead", "the span must apply: the death stands"
    assert not [p for p in props if p.get("kind") == "succession" and p["payload"]["heir"] == heir]
    assert st2["entities"][heir]["heir_of"] == other
    assert len(g.store.get_meta("incidents", [])) == before
