"""Round 6 batch R6E: context budget, visits and returns, world grounding, hooks (PIPE-05, PIPE-06, ENV-01..06, 10,
CRED-08, LIT-01, ENV rest family)."""
import json

import pytest

from runtime import turn, llm, narration as N, security as SEC, cost as COST, recall as RCL, project
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def mk(seed="r6e"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


class Stage:
    """Commit hand-built events through the real projector in ONE turn (the same route the engine takes)."""
    def __init__(self, g, dt=0):
        self.g, self.t, self.n, self.st, self.evs = g, g.state["clock"] + dt, g.store.last_turn() + 1, g.state, []
        g._triples = []

    def raw(self, kind, payload, parts=(), changes=(), loc=None, summary="", vis="local", t=None, dur=0):
        t = self.t if t is None else t
        self.st, e = self.g._raw(self.st, kind, payload, t, t + dur, self.n, parts=parts, changes=changes, loc=loc, summary=summary, vis=vis)
        self.evs.append(e)
        self.t = max(self.t, t + dur)
        return e

    def commit(self):
        g = self.g
        g.store.commit_turn(request_id=None, turn=self.n, base_seq=g.state["seq"], events=self.evs, scene_text="fixture",
                            segments=[], scene_meta={}, usage=[], response={})
        g.memory.after_commit(g._triples)
        g.state = self.st


def sites(g):
    here = g.state["entities"][g.pc]["loc"]
    return here, [l for l in g.world().places() if l["id"] != here and l.get("type") == "loc"]


# ---------- ENV-01: pc_moves counts only the PC's own moves ----------

def _witnessed_npc_move(g, toward=None):
    """An NPC walks somewhere in front of the PC (PC is a witness, not the actor)."""
    here = g.state["entities"][g.pc]["loc"]
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == here) \
        if any(e.get("type") == "npc" and e.get("loc") == here for e in g.state["entities"].values()) else \
        next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") != toward)
    src = npc["loc"]
    other = next(l for l in g.world().places() if l["id"] not in (src, here) and l.get("type") == "loc")
    st = Stage(g)
    st.raw("move", {"entity": npc["id"], "from": src, "to": other["id"], "mode": "walk"},
           parts=[(npc["id"], "actor"), (g.pc, "witness")], changes=[(npc["id"], "loc", "set", src, other["id"])],
           loc=other["id"], summary=f"{npc['name']} goes to {other['name']}")
    st.commit()
    return npc, other


def test_witnessed_npc_moves_are_not_pc_moves():
    g = mk("e01a")
    here, others = sites(g)
    g.play(f"go to {others[0]['name']}")
    own = [m[1] for m in RCL.pc_moves(g.memory, g.world())]
    _witnessed_npc_move(g)
    after = RCL.pc_moves(g.memory, g.world())
    assert [m[1] for m in after] == own == [others[0]["id"]]      # oracle: the PC's own go-to commands


def test_witnessed_move_does_not_make_a_new_place_look_visited():
    g = mk("e01b")
    here, others = sites(g)
    npc, dest = _witnessed_npc_move(g)
    assert RCL.last_visit(g.memory, g.world(), dest["id"]) is None   # the PC never went there: first visit
    g.play(f"go to {dest['name']}")
    c = g.store.get_meta("last_contract")["contract"]
    assert c["familiarity"] == "first_visit"


def test_visit_count_ignores_witnessed_moves_each_time():
    g = mk("e01c")
    here, others = sites(g)
    a = others[0]
    g.play(f"go to {a['name']}")
    g.play(f"go to {g.state['entities'][here]['name']}")
    for _ in range(3):
        _witnessed_npc_move(g)
    v = RCL.last_visit(g.memory, g.world(), a["id"])
    assert v and v["visits"] == 1


# ---------- CRED-08 / ENV-11: a visit to any site is a visit to the town ----------

def _away_for_years(g, years):
    from runtime import region as R
    here = g.state["entities"][g.pc]["loc"]
    sett = R.settlement_of(g.region, here)
    far = R.neighbors(g.region, here)[0][0]
    g.play("go to " + g.state["entities"][far]["name"])
    st = Stage(g)
    st.raw("time_pass", {"reason": f"{years} years away"}, t=g.state["clock"], dur=years * 365 * 1440)
    st.commit()
    return here, sett


def test_twenty_years_away_then_back_by_town_name_is_a_return_not_a_first_visit():
    g = mk("c08a")
    here, sett = _away_for_years(g, 20)
    assert here != sett["id"]                                   # the PC lived at a site, not the town node
    g.play("go to " + sett["name"])
    assert g.state["entities"][g.pc]["loc"] == sett["id"]
    c = g.store.get_meta("last_contract")["contract"]
    assert c["familiarity"] == "return_after_absence"
    assert c["return_diff"], "twenty years of off-screen life must be reported"


def test_a_site_the_pc_never_entered_is_still_new_and_the_visited_site_counts_once():
    g = mk("c08b")
    here, sett = _away_for_years(g, 1)
    w = g.world()
    sibling = next(x["id"] for x in sett["sites"] if x["id"] != here)
    assert RCL.last_visit(g.memory, w, sibling) is None
    v = RCL.last_visit(g.memory, w, here)
    assert v and v["visits"] == 1


def test_hopping_between_a_towns_sites_is_one_stay():
    from runtime import region as R
    g = mk("c08c")
    here = g.state["entities"][g.pc]["loc"]
    sett = R.settlement_of(g.region, here)
    other = next(x for x in sett["sites"] if x["id"] != here)
    g.play("go to " + other["name"])
    g.play("go to " + g.state["entities"][here]["name"])
    g.play("go to " + g.state["entities"][R.neighbors(g.region, here)[0][0]]["name"])
    v = RCL.last_visit(g.memory, g.world(), sett["id"])
    assert v and v["visits"] == 1                               # start place, a sibling, back: one stay in town


# ---------- ENV-05: office, law and plan_done news reach the returning traveller ----------

def _returned_with_news(seed, claims):
    from runtime import region as R
    g = mk(seed)
    here = g.state["entities"][g.pc]["loc"]
    other = next(l for l in g.world().places() if l["id"] != here and l.get("type") == "loc")
    g.play(f"go to {other['name']}")
    visit = RCL.last_visit(g.memory, g.world(), here)
    after = project.replay([e for e in g.store.events()])
    town = R.settlement_of(g.region, here)["id"]
    after["clock"] += 4 * 365 * 1440
    after["claims"] = dict(after.get("claims", {}))
    after["place_claims"] = dict(after.get("place_claims", {}))
    after["place_claims"][town] = dict(after["place_claims"].get(town, {}))
    for i, (deed, text, arrived, sens) in enumerate(claims):
        cid = f"CLM-9{i:05d}"
        after["claims"][cid] = {"statement": text, "about": "FAC-000001", "kind": "news", "deed": deed, "truth": "true", "sensitivity": sens}
        after["place_claims"][town][cid] = {"arrived": visit["last_t"] + arrived, "hops": 0}
    w = g.world()
    w.state = after
    return g, w, visit, after


def test_office_law_and_plan_news_reach_since_last_visit():
    g, w, visit, after = _returned_with_news("e05a", [
        ("office", "The Chapel Chapter won the council seat of Town", 1000, "public"),
        ("law", "a new law in Town: no iron after dusk", 2000, "public"),
        ("plan_done", "The River Company got their way in Town", 3000, "local")])
    out = RCL.since_last_visit(g.memory, g.store, w, g.region, visit)
    assert "a new law in Town: no iron after dusk" in out and "The River Company got their way in Town" in out
    assert len([x for x in out if "Town" in x]) == RCL.RC["return_news_items"]          # at most two, newest first


def test_news_before_the_last_visit_private_news_and_other_deeds_stay_out():
    g, w, visit, after = _returned_with_news("e05b", [
        ("office", "The Old Guild won the council seat of Town", -500, "public"),         # arrived before the PC left
        ("law", "a secret decree in Town", 1000, "secret"),
        ("wedding", "Two people wed in Town", 1000, "public")])
    out = RCL.since_last_visit(g.memory, g.store, w, g.region, visit)
    assert not any(x in out for x in ("The Old Guild won the council seat of Town", "a secret decree in Town"))


def test_news_naming_someone_unmet_is_masked_like_other_returns():
    probe = mk("e05c")
    npc = next(e for e in probe.state["entities"].values() if e.get("type") == "npc" and e["id"] not in probe.state.get("names_known", {}).get(probe.pc, ()))
    nm, role = npc["name"], npc.get("role") or "stranger"
    g, w, visit, after = _returned_with_news("e05c", [("law", f"{nm} proposed a new law in Town", 1000, "public")])
    out = RCL.since_last_visit(g.memory, g.store, w, g.region, visit)
    line = next(x for x in out if "new law" in x)
    assert nm not in line and role in line


# ---------- LIT-01: an offered hook is on cooldown whether or not the narrator showed it ----------

def test_unshown_hook_is_recorded_as_offered_and_not_repeated():
    g = mk("lit01")
    g.hook_shown = lambda *a, **k: False                 # a narrator that always skips the optional clause
    g.play("go to the market")
    keys = []
    for i in range(36):
        g.play(["talk to the stallholder", "look around", "wait an hour", "go to the inn", "talk to the innkeeper", "go to the market"][i % 6])
        m = g.store.recent_scenes(1)[0]["meta"]
        assert m["hooks"] == []                          # nothing was shown
        keys += [h["key"] for h in m.get("offered", [])]
    assert len(keys) >= 2, "the offline world offers hooks in this walk"
    assert len(keys) == len(set(keys)), f"the same hook was offered again inside its cooldown: {keys}"


def test_offered_history_applies_cooldown_without_counting_ignored():
    from runtime import opportunity as OPP
    meta = [{"hooks": [], "offered": [{"key": "thread:T:N", "motif": "thread_echo", "via": "N"}]}, {"hooks": []}]
    last, since, ignored = OPP.offered_history(meta)
    assert last == {"thread:T:N": 0} and ignored == 0 and since == 2     # not shown: no debt, no "turns since hook" reset
    shown = [{"hooks": [{"key": "a", "motif": "m", "via": "x"}]}, {"hooks": []}]
    assert OPP.offered_history(shown) == ({"a": 0}, 1, 1)               # shown behaviour is unchanged


def test_choose_skips_an_offered_but_unshown_candidate(monkeypatch):
    from runtime import opportunity as OPP
    cand = [OPP.Candidate("k1", "thread_echo", ["x"], "f", "p", urgency=1.0, relevance=1.0),
            OPP.Candidate("k2", "guarded", ["y"], "f", "p", urgency=0.9, relevance=0.9)]
    monkeypatch.setattr(OPP, "candidates", lambda w: cand)
    assert OPP.choose(None, [], True).key == "k1"
    assert OPP.choose(None, [{"hooks": [], "offered": [{"key": "k1", "motif": "thread_echo", "via": None}]}], True).key == "k2"
    both = [{"hooks": [], "offered": [{"key": "k1", "motif": "thread_echo", "via": None}]},
            {"hooks": [], "offered": [{"key": "k2", "motif": "guarded", "via": None}]}]
    assert OPP.choose(None, both, True) is None


# ---------- PIPE-05: recent lines are the current conversation, not a years-old one ----------

def _talk_to_local(g, lines):
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == g.state["entities"][g.pc]["loc"])
    nm = npc["name"].split()[0]
    for t in lines:
        g.play(f'say "{t}" to {nm}')
    return npc, nm


def _speech_recent(g):
    c = g.store.get_meta("last_contract")["contract"]
    return [b["speech"].get("recent") for b in c["beats"] if b.get("speech")]


def test_same_day_conversation_lines_stay_in_recent():
    g = mk("p05a")
    _talk_to_local(g, ["hello", "how is business"])
    got = _speech_recent(g)
    assert got and any("hello" in x for x in got[0])


def test_lines_from_three_years_ago_are_not_the_current_conversation():
    g = mk("p05b")
    npc, nm = _talk_to_local(g, ["hello", "how is business", "good weather"])
    st = Stage(g)
    st.raw("time_pass", {"reason": "three years"}, t=g.state["clock"], dur=3 * 365 * 1440)
    st.commit()
    g.play(f'say "hello old friend" to {nm}')
    got = _speech_recent(g)
    assert got and not got[0]          # R6A: the plan's own time window already leaves `recent` empty, so the key is omitted


def test_a_conversation_resumed_within_the_window_keeps_its_older_lines():
    g = mk("p05c")
    npc, nm = _talk_to_local(g, ["hello", "how is business"])
    g.play("wait an hour")
    g.play(f'say "and the weather?" to {nm}')
    got = _speech_recent(g)
    assert got and any("how is business" in x for x in got[0])


# ---------- PIPE-06: when the budget binds, trim item by item in order of value ----------

def _crafted(g, lane="express"):
    import dataclasses
    _talk_to_local(g, ["hello"])
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    beats = [dict(b) for b in c.beats]
    for b in beats:
        if b.get("speech"):
            b["speech"] = {**b["speech"], "recent": [f"you: chatter line {i} about the fair weather" for i in range(6)],
                           "remembers": ["Tarda remembers the ring you gave her", "she remembers a small favour", "she remembers a dull Tuesday"]}
    return dataclasses.replace(
        c, lane=lane, beats=beats, familiarity="familiar", sense="smell", ambient=["awnings snap gently over heaped goods"],
        context=["Place: a market town of some size, fair weather.", "Today: Tuesday; people here: a few.", "Strangers see you: plainly but sensibly dressed",
                 "Your condition: bruised"],
        return_diff=["the miller died"],
        remembered=["You gave Tarda a ring in the spring", "The mill race took a child", "You bought bread once", "You asked after the road"])


def _where(view):
    sp = next(b["speech"] for b in view["beats"] if b.get("speech"))
    return {"remembered": view.get("remembered", []), "context": view.get("context", []), "recent": sp.get("recent", []),
            "remembers": sp.get("remembers", []), "ambient": view.get("ambient"), "sense": view.get("sense"),
            "familiarity": view.get("familiarity"), "since": view.get("since_last_visit")}


# R7-F2: 350, 375 and 400 are the budgets at which the recent chatter is trimmed PARTIALLY (1, 2 and 5 of 6 lines); at 180/330/520/5000 it is
# all gone or all kept, so the partial-trim assertion at the end never ran.
@pytest.mark.parametrize("budget", [180, 330, 350, 375, 400, 520, 5000])
def test_trim_keeps_relevant_memories_over_boilerplate_at_every_budget(budget, monkeypatch):
    g = mk("p06a")
    c = _crafted(g)
    monkeypatch.setitem(N.EF["uncached_budget_tokens"], "express", budget)
    view, trimmed = N.budgeted_view(c, 0)
    kept = _where(view)
    if budget >= 5000:
        assert trimmed == [] and len(kept["recent"]) == 6 and len(kept["remembered"]) == 4
        return
    assert llm.estimate_tokens(json.dumps(view, ensure_ascii=False)) <= budget or not any(kept[k] for k in ("ambient", "since", "recent", "context"))
    # boilerplate goes before any memory is touched
    if any(m not in kept["remembered"] for m in c.remembered[:3]) or any(m not in kept["remembers"] for m in c.beats[0].get("speech", {}).get("remembers", [])[:1]):
        assert not kept["ambient"] and not any("Strangers see" in x for x in kept["context"])
    # the top memories are the last things to go
    if budget >= 330:
        assert "You gave Tarda a ring in the spring" in kept["remembered"]
        assert "Tarda remembers the ring you gave her" in kept["remembers"]
    # old chatter goes before the newest lines, and relevant memory outlasts chatter
    if kept["recent"]:
        assert kept["recent"][-1].endswith("line 5 about the fair weather")
    if budget in (350, 375, 400):
        assert 0 < len(kept["recent"]) < 6, "the budget trims the chatter partially: the path under test was not reached"
    if len(kept["recent"]) < 6 and kept["recent"]:
        assert kept["recent"] == [f"you: chatter line {i} about the fair weather" for i in range(6 - len(kept["recent"]), 6)]


def test_small_budget_drops_one_word_hints_and_the_stranger_line_before_the_ring_memory(monkeypatch):
    g = mk("p06b")
    c = _crafted(g)
    monkeypatch.setitem(N.EF["uncached_budget_tokens"], "express", 360)
    view, trimmed = N.budgeted_view(c, 0)
    kept = _where(view)
    assert "You gave Tarda a ring in the spring" in kept["remembered"] and "Tarda remembers the ring you gave her" in kept["remembers"]
    assert "ambient" in trimmed and "sense" in trimmed
    assert not any("Strangers see" in x for x in kept["context"])
    assert any("Your condition" in x for x in kept["context"])


def test_scene_card_is_not_charged_against_the_uncached_budget():
    g = mk("p06c")
    c = _crafted(g)
    import dataclasses
    fat = dataclasses.replace(c, location="x " * 3000, refs=c.refs)
    req = N.build_request(fat)
    assert req.metadata["trimmed"] == [] or "remembered" not in req.metadata["trimmed"]


# ---------- ENV-04 / ENV-03: indoors and outdoors; the crowd is the one the card shows ----------

def _site_of_kind(g, kind):
    from runtime import region as R
    here = g.state["entities"][g.pc]["loc"]
    sett = R.settlement_of(g.region, here)
    return next((x["id"] for x in sett["sites"] if x["kind"] == kind), None), sett


def _at(g, loc):
    import copy
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["loc"] = loc
    return st


STORM = {"state": "thunderstorm", "temp_c": -4}


def test_a_storm_exposes_you_in_the_street_not_by_the_hearth():
    from types import SimpleNamespace
    g = mk("e04a")
    inn, sett = _site_of_kind(g, "inn")
    market, _ = _site_of_kind(g, "market")
    out = SimpleNamespace(verb="wait")
    indoors = set(g.involuntary(out, _at(g, inn), [], STORM))
    outdoors = set(g.involuntary(out, _at(g, market or sett["id"]), [], STORM))
    cold = {"shake", "drip", "huddle"}
    assert cold & outdoors, "the open street in a storm opens the exposure reactions"
    assert not (cold & indoors) and not ({"slip", "skid", "trip", "stumble"} & indoors)


def test_indoor_temperature_is_mild_and_outdoor_is_not():
    from runtime import place as PL
    g = mk("e04b")
    inn, sett = _site_of_kind(g, "inn")
    market, _ = _site_of_kind(g, "market")
    assert PL.open_air(g.region, sett["id"]) and not PL.open_air(g.region, inn)
    if market:
        assert PL.open_air(g.region, market)
    out = PL.local_temp(g.seed, g.region, sett["id"], {"temp_c": -4})
    inside = PL.local_temp(g.seed, g.region, inn, {"temp_c": -4})
    assert out <= -4 and 8 <= inside <= 16 and inside > out + 8


def test_contract_location_says_indoors_with_the_weather_outside():
    g = mk("e04c")
    inn, _ = _site_of_kind(g, "inn")
    g.play(f"go to {g.state['entities'][inn]['name']}")
    loc = g.store.get_meta("last_contract")["contract"]["location"]
    assert "indoors" in loc and "outside it is" in loc


def test_a_house_off_the_map_is_indoors():
    from runtime import place as PL
    g = mk("e04d")
    assert not PL.open_air(g.region, "LOC-NOT-ON-THE-MAP")


def test_crowd_cover_and_privacy_follow_the_card_footfall(monkeypatch):
    from runtime import place as PL, referee as RF, social as SOC
    g = mk("e03a")
    w = g.world()
    here = w.here()["id"]
    monkeypatch.setattr(PL, "crowded", lambda *a, **k: True)
    assert RF.factors(w, None).get("crowd_cover") == 1 and SOC.public(w, next(iter(w.present()))["id"])
    monkeypatch.setattr(PL, "crowded", lambda *a, **k: False)
    assert "crowd_cover" not in RF.factors(w, None)
    assert here


def test_a_lit_inn_at_night_is_not_dark_but_the_street_is():
    import copy
    from runtime import referee as RF
    g = mk("e03b")
    inn, sett = _site_of_kind(g, "inn")
    st = copy.deepcopy(g.state)
    st["clock"] = (st["clock"] // 1440) * 1440 + 2 * 60                  # 2 a.m.
    st["entities"][g.pc]["loc"] = inn
    assert "darkness_hides" not in RF.factors(g.world(st), None)
    st["entities"][g.pc]["loc"] = sett["id"]
    assert RF.factors(g.world(st), None).get("darkness_hides") == 1


def test_an_empty_closed_market_gives_no_crowd_cover():
    import copy
    from runtime import referee as RF
    g = mk("e03c")
    market, sett = _site_of_kind(g, "market")
    if not market:
        pytest.skip("no market in this settlement")
    st = copy.deepcopy(g.state)
    st["clock"] = (st["clock"] // 1440) * 1440 + 3 * 60                  # 3 a.m.
    st["entities"][g.pc]["loc"] = market
    assert "crowd_cover" not in RF.factors(g.world(st), None)


# ---------- ENV rest family: eat, drink, pray, wash each have their own outcome ----------

def _inv(g):
    return dict(g.state["entities"][g.pc].get("inventory", {}))


def test_each_quiet_act_has_its_own_words():
    g = mk("rest1")
    texts = {t: g.play(t).text for t in ("pray", "wash my hands", "meditate", "stretch")}
    assert not any("quiet stretch of time" in x for x in texts.values())
    assert len({x.split("  ", 1)[-1] for x in texts.values()}) == 4        # four acts, four different outcomes
    assert "pray" in texts["pray"].lower() and "wash" in texts["wash my hands"].lower()


def test_eating_a_carried_bread_consumes_it_and_eating_twice_leaves_none():
    g = mk("rest2")
    g.play("go to the market")
    g.play("buy 2 bread")
    assert _inv(g).get("bread") == 2
    t = g.play("eat the bread").text
    assert "eat" in t.lower() and _inv(g)["bread"] == 1
    g.play("eat the bread")
    assert _inv(g).get("bread", 0) == 0                                        # oracle: bought 2, ate 2


def test_eating_where_a_meal_is_sold_pays_for_it():
    g = mk("rest3")
    before = _inv(g)["copper"]
    t = g.play("eat a meal").text
    assert "meal" in t.lower() and _inv(g)["copper"] == before - 2          # economy.json: a meal is 2 copper, the innkeeper's
    ev = [e for e in g.store.events() if e["kind"] == "transfer"][-1]
    assert ev["payload"]["itype"] == "copper" and ev["payload"]["qty"] == 2


def test_eating_a_named_thing_that_is_not_there_is_refused_and_costs_nothing():
    g = mk("rest4")
    before = _inv(g)["copper"]
    r = g.play("eat the roast goose")
    assert _inv(g)["copper"] == before and "cannot be done" in r.text.lower()
    assert not any(e["kind"] in ("consume", "transfer") for e in list(g.store.events())[-3:])


def test_nothing_to_eat_and_nobody_selling_is_refused():
    import copy
    from runtime import referee as RF
    g = mk("rest5")
    st = copy.deepcopy(g.state)
    for e in st["entities"].values():                                      # a quiet room: nobody here to sell anything
        if e.get("type") == "npc" and e.get("loc") == st["entities"][g.pc]["loc"]:
            e["loc"] = "LOC-ELSEWHERE"
    p = RF.grammar_proposal(g.world(st), "eat", None)
    assert p["feasible"] is False and "nothing to eat" in p["why_not"]


def test_drinking_water_is_free_and_ale_costs_one():
    g = mk("rest6")
    c0 = _inv(g)["copper"]
    g.play("drink the water")
    assert _inv(g)["copper"] == c0
    g.play("drink an ale")
    assert _inv(g)["copper"] == c0 - 1


def test_a_beggar_cannot_buy_a_meal():
    import copy
    from runtime import referee as RF
    g = mk("rest7")
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["inventory"]["copper"] = 0
    p = RF.grammar_proposal(g.world(st), "eat a meal", None)
    assert p["feasible"] is False and "only 0" in p["why_not"]


# ---------- ENV-02: fixtures ----------

def test_truth_card_and_inspect_list_the_same_fixtures():
    from runtime import referee as RF, place as PL
    g = mk("fx1")
    here = g.state["entities"][g.pc]["loc"]
    fx = PL.fixtures(g.seed, g.region, g.state, here)
    assert fx
    card = RF.truth_card(g.world(), None)
    assert "FIXTURES " in card and all(f in card for f in fx)
    shown = g.play("/inspect").text
    assert "Fixtures: " in shown and all(f in shown for f in fx)


def test_a_pinned_detail_becomes_a_fixture_everywhere():
    from runtime import referee as RF, place as PL
    g = mk("fx2")
    here = g.state["entities"][g.pc]["loc"]
    prose = g.state.get("prose", {})
    g.state["prose"] = {**prose, here: {**prose.get(here, {}), "details": "well: a stone well, green with moss"}}   # as the engine stores a pin
    assert "well: a stone well, green with moss" in PL.fixtures(g.seed, g.region, g.state, here)
    assert "well: a stone well" in RF.truth_card(g.world(), None)
    assert PL.fixture_gap(g.seed, g.region, g.state, here, "draw water from the well") is None


def test_a_named_fixture_the_place_lacks_is_not_there_but_an_ordinary_one_is():
    from runtime import place as PL
    g = mk("fx3")
    inn, sett = _site_of_kind(g, "inn")
    assert PL.fixture_gap(g.seed, g.region, g.state, inn, "climb onto the roof") is None            # an inn has a roof
    assert PL.fixture_gap(g.seed, g.region, g.state, inn, "draw water from the well") == "there is no well here"
    assert PL.fixture_gap(g.seed, g.region, g.state, inn, "I do well here") is None                  # 'well' as an adverb is not a fixture
    assert PL.fixture_gap(g.seed, g.region, g.state, inn, "go to the market") is None
    square, _ = _site_of_kind(g, "square")
    if square:
        assert PL.fixture_gap(g.seed, g.region, g.state, square, "draw water from the well") is None


def test_the_referee_refuses_a_fixture_that_is_not_there_and_never_grants_an_item():
    from runtime import referee as RF
    g = mk("fx4")
    inn, _ = _site_of_kind(g, "inn")
    g.play(f"go to {g.state['entities'][inn]['name']}")
    before = _inv(g)
    r = g.play("I try to draw water from the well")  # R7 INT7-01: an unknown verb is never adjudicated without the explicit attempt form
    assert "cannot be done" in r.text.lower()
    assert _inv(g) == before
    assert "no object, fixture or atmospheric detail ever becomes an item" in RF.REFEREE_SYSTEM


# ---------- ENV-10: the dead config key and transient details ----------

def test_transient_ambience_cannot_be_pinned_and_the_dead_key_is_gone():
    from runtime import continuity as CT
    assert "ambience_keys_not_pinned" not in CT.CR
    for k in ("smell", "scent", "light", "lamp", "fire", "sound", "noise", "view"):
        assert not CT.key_ok(k), k
    for k in ("well", "door", "sign", "hair"):
        assert CT.key_ok(k), k


# ---------- ENV-06: a shortage shows differently by seller ----------

def test_shortage_response_follows_the_sellers_traits_and_goals():
    from runtime import opportunity as OPP
    base = dict.fromkeys(("warmth", "assertiveness", "honesty", "caution", "curiosity", "temper", "pride", "sociability"), 0)
    st = {"claims": {}}

    def npc(values=(), **tr):
        return {"id": "NPC-X", "role": "stallholder", "traits": {**base, **tr}, "psychology": {"values": list(values)}}
    assert OPP.shortage_response(st, npc(), "s") == "ask"                                  # nothing marked: the plain errand
    assert OPP.shortage_response(st, npc(["mercy"], warmth=2), "s") == "share"
    assert OPP.shortage_response(st, npc(["pride"], warmth=-2, caution=2), "s") == "hoard"
    assert OPP.shortage_response(st, npc(["freedom"], pride=2), "s") == "make_do"


def test_shortage_hook_text_varies_and_make_do_offers_none(monkeypatch):
    from runtime import opportunity as OPP
    g = mk("short1")
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("role") == "stallholder")
    g.state["entities"][npc["id"]]["inventory"] = {k: 0 for k in ("bread", "herb", "torch", "rope")} | {"copper": 40}
    g.state["entities"]["NPC-999999"] = {"id": "NPC-999999", "type": "npc", "name": "Far Seller", "role": "stallholder", "loc": "LOC-ELSEWHERE",
                                         "status": "alive", "inventory": {"bread": 9, "herb": 9, "torch": 9, "rope": 9}}
    g.state["entities"][g.pc]["loc"] = npc["loc"]
    seen = {}
    for how in ("ask", "share", "hoard", "make_do"):
        monkeypatch.setattr(OPP, "shortage_response", lambda *a, _h=how, **k: _h)
        c = [x for x in OPP.candidates(g.world()) if x.motif == "in_need" and x.via == npc["id"]]
        seen[how] = c[0].fact if c else None
    assert seen["make_do"] is None
    assert len({v for v in seen.values() if v}) == 3 and "empty spot" in seen["ask"]
    assert "neighbouring stall" in seen["share"] and "costs these days" in seen["hoard"]


def test_real_sellers_do_not_all_answer_a_shortage_the_same_way():
    from runtime import opportunity as OPP
    answers = set()
    for i in range(24):
        g = mk(f"short-seed-{i}")
        for e in g.state["entities"].values():
            if e.get("type") == "npc":
                answers.add(OPP.shortage_response(g.state, e, g.seed))
    assert len(answers) >= 3, answers


# ---------- ENV-01: the town is not a first visit once the PC has been in it ----------

def test_arriving_at_the_town_the_pc_lived_in_is_not_labelled_a_first_visit():
    from runtime import region as R
    g = mk("fv1")
    here = g.state["entities"][g.pc]["loc"]
    sett = R.settlement_of(g.region, here)
    assert here != sett["id"]
    other = next(x for x in sett["sites"] if x["id"] != here)
    g.play(f"go to {other['name']}")
    g.play(f"go to {sett['name']}")
    assert g.state["entities"][g.pc]["loc"] == sett["id"]
    fact = g.store.get_meta("last_contract")["contract"]["beats"][0]["fact"]
    assert "first visit" not in fact


def test_a_packed_market_is_not_private_and_gives_cover():
    import copy
    from runtime import calendar as cal, place as PL, referee as RF, social as SOC
    g = mk("pack1")
    market, sett = _site_of_kind(g, "market")
    if not market:
        pytest.skip("no market")
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["loc"] = market
    for e in st["entities"].values():                    # nobody named is here: only the crowd the card shows
        if e.get("type") == "npc":
            e["loc"] = "LOC-ELSEWHERE"
    npc = next(e for e in st["entities"].values() if e.get("type") == "npc")
    npc["loc"] = market
    day = cal.day(st["clock"])
    packed = next((t for t in range(day * 1440, (day + 8) * 1440, 60)
                   if PL.crowded(g.seed, g.region, market, t, cal.weather(g.seed, cal.day(t))["state"])), None)
    assert packed is not None, "a market is packed at some hour in a week"
    st["clock"] = packed
    w = g.world(st)
    assert SOC.public(w, npc["id"]) and RF.factors(w, None).get("crowd_cover") == 1
