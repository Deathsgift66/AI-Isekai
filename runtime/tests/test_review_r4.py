"""Round-4 review findings: age pinned across succession/agenda, revisions shown on presentation reads,
obligations to the dead, named-but-unresolved interlocutor."""
import copy

from runtime.tests.test_p22_consequences import game, stall


def _lend_setup(seed):
    g = game(seed)
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["inventory"]["copper"] = 40
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    g.state = st
    return g, s


# 3: the lender dies before the debt falls due: the turn still commits and the debt is settled (never left open, never an error)
# W7-R2 FA-1: the lender now dies through a real event (a lifecourse death off-screen, logged as a status_change), not by editing a
# copied state dict. What the debt becomes (D1: it passes to the lender's estate) is asserted in test_w7_xs.py (XS-03) and
# test_d1_estate.py: the old assertion here,
# `status != "open"`, also accepted "broken", i.e. the PC blamed for a promise to a dead man.
def test_debt_to_a_dead_lender_does_not_wedge_the_turn(monkeypatch):
    from runtime import lifecourse as LIFE
    from runtime.tests.test_w7_xs import make_dying
    g, s = _lend_setup("cx3")
    g.play("talk to the stallholder")
    g.play('"Could you lend me 5 copper?"')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    debt = next(i for i in g.state["open_items"].values() if i["wording"].startswith("Repay"))
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])
    make_dying(g, s["id"])
    for _ in range(9):
        r = g.play("wait a day")
        assert r.kind != "error", r.text
        if g.state["open_items"][debt["id"]]["status"] != "open":
            break
    assert g.state["entities"][s["id"]]["status"] == "dead"                      # the death really happened, in the log
    assert any(e["kind"] == "status_change" and e["payload"]["entity"] == s["id"] for e in g.store.events())
    assert g.state["open_items"][debt["id"]]["status"] != "open"
    assert g.play("wait a day").kind != "error"


# 4: an explicitly named, unresolved interlocutor is not swapped for the only NPC present
def test_named_unresolved_listener_is_not_replaced_by_the_sole_npc():
    g, s = _lend_setup("cx4")
    st = copy.deepcopy(g.state)
    for e in g.world().present():
        if e["id"] != s["id"]:
            st["entities"][e["id"]]["loc"] = None
    g.state = st
    assert [e["id"] for e in g.world().present()] == [s["id"]]
    n0 = len(g.store.events())
    g.play('ask the nonexistent king "Could you lend me 5 copper?"')
    assert not [i for i in g.state["open_items"].values() if i["wording"].startswith("Repay")]
    assert not [e for e in g.store.events(n0) if e["kind"] in ("utterance", "transfer", "promise")]


# 2: a re-narration is what presentation reads show; the hashed original is untouched
def test_revision_overlays_presentation_reads_but_not_the_original():
    g = game("cx2")
    t = g.play("look around").turn
    before = g.store.recent_scenes(1)[-1]
    assert before["turn"] == t and "REVISED" not in before["text"]       # primes the per-turn memo
    orig = g.store.scene(t)["text"]
    g.store.add_revision(t, "REVISED prose.", [{"kind": "narration", "text": "REVISED prose."}], {"reason": "renarrate"}, [])
    after = g.store.recent_scenes(1)[-1]
    assert after["text"] == "REVISED prose." and after["segments"][0]["text"] == "REVISED prose."
    assert after["meta"] == before["meta"]
    assert g.play("/recap").text == "REVISED prose."
    g.store.add_revision(t, "REVISED again.", [], {"reason": "renarrate"}, [])
    assert g.store.recent_scenes(1)[-1]["text"] == "REVISED again."
    assert g.store.scene(t)["text"] == orig
    assert g.store.verify()["ok"]


def _heir_age_case(g, here):
    from runtime import calendar as cal, lifecourse as L, offscreen as OFF
    folk = OFF.townsfolk(g.state, g.region, here)
    trader = next(k for k in folk if OFF._sells(g.state["entities"][k].get("role")))
    other = next(k for k in folk if k != trader and not OFF._sells(g.state["entities"][k].get("role")))
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][other] |= {"role": "apprentice", "master": trader}
    st["entities"][other].pop("born_day", None)
    for x in (trader, st["entities"][trader].get("partner")):     # D5: no seeded spouse to inherit first; the case is the apprentice's
        if x:
            st["entities"][x]["partner"] = None
    st["entities"][trader] |= {"illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying",
                                           "dying_since": d - 1, "treated_until": None}}
    return trader, other, d, st


# 1: an heir who takes over the dead master's role keeps the age they had as an apprentice
def test_succession_keeps_the_heirs_age():
    from runtime import lifecourse as L
    from runtime.tests.test_p40_offscreen import game as g40, run, town
    g = g40("cx1")
    trader, other, d, st = _heir_age_case(g, town(g))
    a0 = L.age(st["entities"][other], g.seed, d)
    bands = [dict(b, death_daily=1.0, recover_daily=0.0) for b in L.LC["bands"]]
    L.LC["bands"], saved = bands, L.LC["bands"]
    try:
        st2, props, news = run(g, st, d, d + 1)
    finally:
        L.LC["bands"] = saved
    e = st2["entities"]
    assert e[other]["heir_of"] == trader and e[other]["role"] != "apprentice"
    assert L.age(e[other], g.seed, d + 1) in (a0, a0 + 1)


# 1b: opening a stall (a role change by agenda) does not re-roll the person age either
def test_open_stall_keeps_the_age():
    from runtime import calendar as cal, lifecourse as L, offscreen as OFF
    from runtime.tests.test_p40_offscreen import game as g40, run, town
    g = g40()
    here = town(g)
    folk = OFF.townsfolk(g.state, g.region, here)
    porter = next(k for k in folk if not OFF._sells(g.state["entities"][k].get("role")) and g.state["entities"][k].get("role") not in OFF.WATCH_ROLES)
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][porter].pop("born_day", None)
    st["entities"][porter]["role"] = "sexton"             # a role whose age range differs from a stallholder's
    st["entities"][porter]["inventory"]["copper"] = 25
    st["entities"][porter]["agenda"] = {"kind": "open_stall", "since": d, "cost": 20}
    a0 = L.age(st["entities"][porter], g.seed, d)
    st2, props, news = run(g, st, d, d + 1)
    assert st2["entities"][porter]["role"] == "stallholder"
    assert L.age(st2["entities"][porter], g.seed, d + 1) in (a0, a0 + 1)
