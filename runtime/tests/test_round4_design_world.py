"""Round 4 owner decisions G7, G9, G10, G12, G14, G15, G16 and the graduation-age quirk
(docs/systems/audits/round_4/E_owner_decisions.md)."""
import copy

import pytest

from runtime import calendar as cal, factions as FAC, lifecourse as LIFE, offscreen as OFF, opportunity as OPP, progression as PROG
from runtime import project, referee as RF, region as R
from runtime.tests.test_p40_offscreen import game, run, town

DPY = cal.DAYS_PER_YEAR


@pytest.fixture
def healthy(monkeypatch):
    """No sickness below the old-age curve, so what a test watches is the rule under test."""
    monkeypatch.setitem(LIFE.LC, "bands", [dict(b, onset_yearly=0.0) for b in LIFE.LC["bands"]])


@pytest.fixture
def sixty_year_budget():
    """W7-R2: the 60-year simulations below cost about 30 s of CPU on an idle core (about 70 s under a profiler) because every
    event copies the state, which grows over the decades. conftest's per-test watchdog is wall-clock (setitimer ITIMER_REAL,
    120 s), so on a loaded shared machine, or when the suite runs beside other jobs, they intermittently died with TimeoutError
    in the middle of `run`: not an assertion failure, and not shared state (the rule tables they touch are restored by every
    other test; a GC or heap-size effect measured at under 10%). Re-arm the same watchdog with a budget that fits the work.
    The assertions are unchanged, and a real hang still fails, after 10 minutes instead of 2."""
    import signal
    import threading
    if hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread():
        armed = signal.getitimer(signal.ITIMER_REAL)[0]
        if armed > 0:                                              # the watchdog is on (ISEKAI_TEST_TIMEOUT > 0): extend it, never enable it
            signal.setitimer(signal.ITIMER_REAL, max(armed, 600.0))
    yield


def _folk(g, st=None):
    return OFF.townsfolk(st or g.state, g.region, town(g))


# ---------- G7: vacated trades are refilled, settlements receive newcomers ----------

def test_an_adult_apprentice_takes_a_vacated_essential_trade(healthy):
    g = game("g7a")
    st = copy.deepcopy(g.state)
    folk = _folk(g, st)
    inn = next(k for k in folk if st["entities"][k].get("role") == "innkeeper")
    appr = next(k for k in folk if k != inn and st["entities"][k].get("role") not in ("innkeeper", "child"))
    d = cal.day(st["clock"])
    st["entities"][inn] |= {"status": "dead", "partner": None, "children": None}
    st["entities"][appr] |= {"role": "apprentice", "master": None, "partner": None, "born_day": d - 19 * DPY}
    st2, props, news = run(g, st, d, d + 14)
    e = st2["entities"][appr]
    assert e["role"] == "innkeeper" and not e.get("master")
    assert e["routine"]["day"] == st["entities"][inn]["routine"]["day"]
    assert any(p["payload"].get("step") == "took_trade" for p in props if p.get("kind") == "life")
    assert any("innkeeper" in n["statement"] for n in news)


def test_a_young_apprentice_does_not_take_the_trade(healthy):
    g = game("g7a2")
    st = copy.deepcopy(g.state)
    folk = _folk(g, st)
    inn = next(k for k in folk if st["entities"][k].get("role") == "innkeeper")
    appr = next(k for k in folk if k != inn and st["entities"][k].get("role") not in ("innkeeper", "child"))
    d = cal.day(st["clock"])
    st["entities"][inn]["status"] = "dead"
    st["entities"][appr] |= {"role": "apprentice", "master": None, "born_day": d - 15 * DPY}
    st2, _, _ = run(g, st, d, d + 14)
    assert st2["entities"][appr]["role"] == "apprentice"


def _depopulate(g, keep=2):
    st = copy.deepcopy(g.state)
    adults = [k for k in _folk(g, st) if st["entities"][k].get("role") != "child"]
    for k in adults[keep:]:
        st["entities"][k] |= {"status": "dead", "partner": None, "children": None}
    for k in adults[:keep]:
        st["entities"][k] |= {"partner": None, "children": None}
    return st


def test_a_newcomer_arrives_when_the_town_falls_below_its_seeded_adults(monkeypatch, healthy):
    monkeypatch.setitem(LIFE.LC["refill"], "newcomer_chance", 1.0)
    g = game("g7b")
    st = _depopulate(g)
    d = cal.day(st["clock"])
    st2, props, news = run(g, st, d, d + 95)
    made = [p["payload"]["entity"] for p in props if p.get("kind") == "create_entity" and p["payload"]["entity"].get("arrived_day")]
    assert len(made) >= 3
    months = [tuple(LIFE.month_key(e["arrived_day"] * cal.MIN_PER_DAY)) for e in made]
    assert len(set(months)) == len(months)                             # at most one a month
    for e in made:
        assert st2["entities"][e["id"]]["status"] == "alive" and 22 <= LIFE.age(e, g.seed, e["arrived_day"]) <= 41
    assert any("come to town" in n["statement"] for n in news)
    again = run(g, st, d, d + 95)[1]
    assert again == props                                              # deterministic: it replays


def test_no_newcomer_while_the_town_holds_its_seeded_adults(monkeypatch, healthy):
    monkeypatch.setitem(LIFE.LC["refill"], "newcomer_chance", 1.0)
    g = game("g7c")
    d = cal.day(g.state["clock"])
    props = run(g, g.state, d, d + 95)[1]
    assert not [p for p in props if p.get("kind") == "create_entity" and p["payload"]["entity"].get("arrived_day")]


def test_a_town_no_longer_empties_over_decades(sixty_year_budget):
    g = game("p2")
    here = town(g)
    start = len([k for k in _folk(g)])
    st, d = g.state, cal.day(g.state["clock"])
    for _ in range(60):                                                # sixty years of seasons, as rests would run them
        st, _, _ = run(g, st, d, d + DPY)
        d += DPY
    alive = [k for k in OFF.townsfolk(st, g.region, here)]
    assert len(alive) >= start // 2


# ---------- G9: old age ----------

def test_illness_onset_rises_with_age_after_sixty_five():
    seq = [LIFE.onset_yearly(a) for a in (30, 64, 65, 70, 80, 90, 100)]
    assert seq[0] == LIFE.band(30)["onset_yearly"] and seq[1] == LIFE.band(64)["onset_yearly"]
    assert seq[2:] == sorted(seq[2:]) and seq[-1] >= 0.9 and LIFE.onset_yearly(90) >= 0.5


def test_people_do_not_routinely_live_past_a_hundred_and_five(sixty_year_budget):
    g = game("w1")
    st, d = g.state, cal.day(g.state["clock"])
    for _ in range(60):
        st, _, _ = run(g, st, d, d + DPY)
        d += DPY
    ages = [LIFE.age(e, g.seed, d) for e in st["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"]
    assert ages and max(ages) < 105


# ---------- G10: faction dues ----------

def test_a_faction_earns_dues_for_each_living_member_under_the_cap(monkeypatch):
    monkeypatch.setitem(FAC.FR, "act_every_days", 10 ** 6)             # no plans: only the dues move the treasury
    g = game("g10")
    st = copy.deepcopy(g.state)
    fid = next(f for f in FAC.homed(st, g.region, town(g)))
    members = FAC.members(st, fid)
    assert members
    st["entities"][fid]["treasury"] = 5
    d = cal.day(st["clock"])
    st2, props, _ = run(g, st, d, d + 100)
    paid = [p for p in props if p.get("kind") == "faction" and p["payload"]["step"] == "dues" and p["payload"]["faction"] == fid]
    assert len(paid) >= 3
    assert st2["entities"][fid]["treasury"] == 5 + len(paid) * len(members) * FAC.FR["dues_per_member_monthly"] or \
        st2["entities"][fid]["treasury"] > 5
    st["entities"][fid]["treasury"] = FAC.FR["treasury_cap"] - 1
    st3, _, _ = run(g, st, d, d + 100)
    assert st3["entities"][fid]["treasury"] == FAC.FR["treasury_cap"]


def test_rival_factions_act_again_in_later_decades():
    g = game("w1")
    st, d = g.state, cal.day(g.state["clock"])
    seen = []
    for year in range(40):
        st, props, _ = run(g, st, d, d + DPY)
        d += DPY
        if year >= 10:
            seen += [p for p in props if p.get("kind") == "faction" and p["payload"]["step"] not in ("dues",)]
    assert len(seen) >= 10


# ---------- G12: seeded main threads lapse ----------

def test_seeded_threads_close_as_missed_with_news_and_a_chronicle_line():
    g = game("g12")
    inn = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    g.play(f"go to {g.state['entities'][inn['home_loc']]['name']}")
    threads = {k: e for k, e in g.state["entities"].items() if e.get("type") == "thread" and e.get("anchor")}
    assert len(threads) == 3 and all(t["stage"] == "open" for t in threads.values())
    assert g.play("/rest season").kind == "confirm"
    r = g.play("yes")
    after = g.state["entities"]
    missed = [k for k in threads if after[k]["stage"] == "missed"]
    assert missed and all(after[k]["anchor"] != "none" for k in missed)
    regret = next(k for k, t in threads.items() if t["anchor"] == "regret")
    assert after[regret]["stage"] == "missed"                          # its seeded deadline has passed
    ev = [e for e in g.store.events() if e["kind"] == "thread_update" and e["payload"]["thread"] == regret]
    assert ev and ev[0]["payload"]["stage"] == "missed"
    assert "came to nothing" in g.play("/chronicle all").text
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_a_thread_that_has_progressed_does_not_lapse(healthy):
    g = game("g12b")
    st = copy.deepcopy(g.state)
    regret = next(k for k, t in st["entities"].items() if t.get("anchor") == "regret")
    st["entities"][regret]["clock"] = 1
    d = cal.day(st["clock"])
    st2, _, _ = run(g, st, d, d + 60)
    assert st2["entities"][regret]["stage"] == "open"


# ---------- G14: search yields coin at most once a week per place ----------

def test_search_finds_coin_at_most_once_per_location_per_week():
    g = game("g14")
    here = g.world().here()["id"]
    day = g.state["clock"] // 1440
    assert RF.discover_budget_left(g.state, here, g.state["clock"])
    g.state.setdefault("discoveries", {})[f"{here}|{day - 3}"] = 1
    assert not RF.discover_budget_left(g.state, here, g.state["clock"])
    w = g.world()
    assert "nothing hidden" in str(RF.grammar_proposal(w, "I search the stalls", None)["outcomes"]["success"])
    g.state["discoveries"][f"{here}|{day - 3}"] = 0
    g.state["discoveries"][f"{here}|{day - 7}"] = 1
    assert RF.discover_budget_left(g.state, here, g.state["clock"])


# ---------- G15: a daily practice cap per skill ----------

def test_practice_is_capped_per_skill_per_day():
    pc = {"id": "PC-1", "skills": {}, "practiced_at": {}}
    now = 10 * 1440
    gains = 0
    for i in range(10):
        t = now + i * 90
        gain = PROG.practice_gain(pc, "craft", "failure", "hard", t)
        if gain:
            ev = PROG.event(pc, "craft", gain, "practice", t)
            for c in ev["changes"]:
                path = c["path"].split(".")
                if path[0] == "skills":
                    pc["skills"]["craft"] = c["after"]
                elif path[0] == "practiced_at":
                    pc["practiced_at"]["craft"] = c["after"]
                else:
                    pc.setdefault("practice_today", {})["craft"] = c["after"]
            gains += 1
    assert gains == PROG.PG["daily_practice_cap"]
    assert PROG.practice_gain(pc, "craft", "failure", "hard", now + 1440 + 10) > 0       # a new day, a new allowance
    assert PROG.practice_gain(pc, "lore", "failure", "hard", now + 10 * 90) > 0           # another skill is untouched


def test_the_daily_cap_event_applies_and_replays():
    g = game("g15")
    pc = g.state["entities"][g.pc]
    t = g.state["clock"]
    ev = PROG.event(pc, "craft", 2, "practice", t)
    changes = [(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in ev["changes"]]
    st, e = g._raw(g.state, "progress", ev["payload"], t, t, g.store.last_turn() + 1, parts=[(g.pc, "actor")], changes=changes, summary="x")
    assert st["entities"][g.pc]["practice_today"]["craft"] == [t // 1440, 1]


# ---------- G16: a longer hook cooldown ----------

def test_the_same_hook_is_not_offered_again_within_a_long_cooldown(monkeypatch):
    cand = OPP.Candidate("thread:T:N", "thread_echo", ["T", "N"], "f", "p", urgency=1.0, relevance=1.0)
    monkeypatch.setattr(OPP, "candidates", lambda w: [cand])
    meta = [{"hooks": [{"key": "thread:T:N", "motif": "thread_echo"}]}] + [{} for _ in range(60)]
    assert OPP.choose(None, meta, True) is None
    assert OPP.choose(None, meta[:1] + [{} for _ in range(OPP.OP["cooldown_scenes"] + 1)], True) is cand
    assert OPP.OP["cooldown_scenes"] >= 60


# ---------- graduation keeps the person's age ----------

def test_a_seeded_apprentice_keeps_their_age_when_they_graduate(healthy):
    g = game("grad")
    st = copy.deepcopy(g.state)
    folk = [k for k in _folk(g, st) if st["entities"][k].get("role") not in ("child", None)]
    master, appr = folk[0], folk[1]
    d = cal.day(st["clock"])
    st["entities"][appr] |= {"role": "apprentice", "master": master, "partner": None}
    st["entities"][appr].pop("born_day", None)
    bd = LIFE.born_day(st["entities"][appr], g.seed)
    st2, props, _ = run(g, st, d, d + 9 * DPY)
    e = st2["entities"][appr]
    assert e["role"] != "apprentice"
    assert e["born_day"] == bd
    assert LIFE.age(e, g.seed, d + 9 * DPY) == (d + 9 * DPY - bd) // DPY
