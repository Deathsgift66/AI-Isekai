"""Round-4 review, second batch: payments are not gifts, help is recorded through the action's roll, the heir
inherits a rented room on the fatal turn, /renarrate is exactly-once under a takeover race, and a referee outcome with a
rejected effect changes nothing."""
import copy
import dataclasses
import time

from runtime import adaptation as ADA, lifecourse as LIFE, project, referee as RF, turn
from runtime.tests.test_p22_consequences import game, stall


def _restamp(events, semantics):
    out = []
    for e in events:
        e = copy.deepcopy(e)
        e["semantics"] = semantics
        out.append(e)
    return out


# 1: copper paid for goods (a `for` purpose) is commerce, not a gift; campaigns recorded before the fix replay as played
def test_purchases_are_not_counted_as_gifts():
    g = game("cx2-gift")
    s = stall(g)
    n0 = len(g.store.events())
    for _ in range(4):
        assert g.play("buy one bread").kind == "turn"
    paid = [e for e in g.store.events(n0) if e["kind"] == "transfer" and e["payload"].get("from") == g.pc]
    assert len(paid) == 4 and all(e["payload"].get("for") == "bread" for e in paid)
    assert g.state.get("experience", {}).get(s["id"], {}).get("gifts_from_pc", {}).get("n", 0) == 0
    assert not [p for p in ADA.proposals(g.state, g.state["clock"]) if p["payload"].get("trait") == "warmth"]
    old = project.replay(_restamp(g.store.events(), 3))                       # recorded under SEMANTICS 3: unchanged
    assert old["experience"][s["id"]]["gifts_from_pc"]["n"] == 4
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_a_real_gift_still_counts():
    g = game("cx2-gift2")
    s = stall(g)
    g.play("talk to the stallholder")
    g.play("give 1 copper to the stallholder")
    assert g.state["experience"][s["id"]]["gifts_from_pc"]["n"] == 1


# 5: successful work resolved by the grammar records help: the relate follows the action's roll, not the time_pass
def test_successful_help_is_recorded_as_experience():
    g = game("cx-help")
    s = stall(g)
    for _ in range(12):
        n0 = len(g.store.events())
        g.play("help the stallholder")
        rel = [e for e in g.store.events(n0) if e["kind"] == "relate" and e["payload"]["axis"] == "affection"]
        if rel:
            break
    assert rel, "no successful help in 12 tries"
    evs = g.store.events(n0)
    assert [e["kind"] for e in evs[:2]] == ["roll", "time_pass"] and evs[0]["summary"].startswith("labor")
    assert g.state["experience"][s["id"]]["helped_by_pc"]["n"] == 1
    # R7 MEM7-08: a relate now cites its real cause (here the labor roll), not the event staged just before it. Events
    # recorded under SEMANTICS 3 cited the time_pass before the relate, so the restamped copy carries that, as they did.
    olds = _restamp(g.store.events(), 3)
    for e in olds:
        if e["kind"] == "relate" and e["seq"] in {r["seq"] for r in rel}:
            e["payload"]["reason_code"] = g.state["events"][e["seq"] - 1]["code"]
    old = project.replay(olds)                                               # recorded under SEMANTICS 3: unchanged
    assert "helped_by_pc" not in old.get("experience", {}).get(s["id"], {})
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


# 2: the PC dies while renting a room: the heir takes the room and the dead PC's home is cleared in the same event
def test_the_fatal_turn_commits_when_the_dead_pc_rented_a_room(monkeypatch):
    from runtime.tests.test_p36_home import game as home_game, rent
    from runtime.tests.test_p41_lifecourse import commit
    g = home_game()
    inn = rent(g)
    old = g.pc
    assert g.state["entities"][old]["home"]["status"] == "rented"

    def frail(st, t, n):
        hp = st["entities"][g.pc]["hp"]
        st, e = g._raw(st, "damage", {"entity": g.pc, "amount": hp - 1, "source": "a fever"}, t, t, n, parts=[(g.pc, "target")],
                       changes=[(g.pc, "hp", "inc", hp, 1)])
        return st, [e]
    commit(g, frail)
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [1, 1])
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    assert g.play("I punch the innkeeper").kind == "confirm"
    r = g.play("yes")
    assert r.kind != "error", g.store.db.execute("select reason from request where state='failed' order by started_at desc").fetchone()
    st = g.state
    assert st["entities"][old]["status"] == "dead" and st["entities"][g.pc]["heir_of"] == old
    assert st["entities"][old].get("home") is None
    assert st["entities"][g.pc]["home"]["landlord"] == inn["id"]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_tenancy_may_clear_only_the_predecessor_home():
    from runtime.tests.test_p36_home import game as home_game, rent
    g = home_game()
    rent(g)
    assert g.state["entities"][g.pc]["home"]["status"] == "rented"
    st = copy.deepcopy(g.state)
    props, _ = LIFE.heir_events(st, g.pc, g.seed, st["clock"])
    t = st["clock"]
    for p in props:
        if p["kind"] == "tenancy":
            other = next(k for k, e in st["entities"].items() if e.get("type") == "npc")
            bad = [(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]] + [(other, "home", "set", None, None)]
            try:
                g._raw(st, "tenancy", p["payload"], t, t, 99, changes=bad)
                raise AssertionError("a tenancy cleared someone else's home")
            except project.ProjectError as e:
                assert e.reason == "change_scope"
        st, _ = g._raw(st, p["kind"], p["payload"], t, t, 99, parts=[(x["id"], x["role"]) for x in p["participants"]],
                       changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]])
    assert st["entities"][g.pc].get("home") is None


# 3: a stale execution of /renarrate whose request another process took over and committed adds nothing
def test_renarrate_takeover_race_commits_once(tmp_path):
    from runtime.tests.test_round4_replay import Paid, new, reopen
    seen = {}

    class Racing(Paid):
        race = False

        def complete(self, req):
            r = super().complete(req)
            if self.race:                               # while A waits on its model call, B takes the request over
                self.race = False
                time.sleep(0.01)
                gb = reopen(path)
                seen["b"] = gb.play("/renarrate", "R1")
                gb.store.db.close()
                gb.memory.db.close()
            return r

    prov = Racing()
    path, g = new(tmp_path, prov)
    g.play("go to the market", "w1")
    prov.race = True
    ra = g.play("/renarrate", "R1")
    assert seen["b"].kind == "command" and not seen["b"].replayed
    db = g.store.db
    assert db.execute("select count(*) from scene_revision").fetchone()[0] == 1
    assert db.execute("select count(*) from usage where purpose='renarrate'").fetchone()[0] == 1
    assert ra.text == seen["b"].text and ra.replayed                         # the committed answer is kept


# 4: an outcome with a rejected effect drops its valid effects too: the fallback narration is then true
def test_a_rejected_effect_drops_the_whole_outcome():
    g = game("cx2-ref")
    s = stall(g)
    fx = [{"type": "take_pc", "npc": s["id"], "qty": 2}, {"type": "teleport", "npc": s["id"]}]
    prop = {"feasible": True, "skill": "other", "difficulty": "standard", "factors": [], "target": s["id"], "family": "other",
            "outcomes": {b: {"beats": [{"kind": "change", "fact": "two copper change hands"}], "effects": fx}
                         for b in ("success", "partial", "failure")}}
    w = dataclasses.replace(g.world(), proposal=prop)
    res, _ = RF.resolve_attempt(w, "ponder the sky", s, None)
    assert res.source == "model" and res.dropped
    assert res.beats[0].plain == "It comes to nothing."
    assert [e["kind"] for e in res.events] == ["roll"]
    assert not [e for e in res.events if e["kind"] == "transfer"]
