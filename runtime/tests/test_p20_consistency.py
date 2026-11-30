"""Phase 20 (World Consistency) acceptance tests: hours and access, carry limits, invariants failing closed,
invented names flagged, world law reaching the referee."""
import copy

from runtime import consistency as CON, llm, narration as N, psychology as PSY, region as R, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    return turn.Game.create(":memory:", BRIEF, "p20", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def test_hours_and_access():
    day_site = {"type": "loc", "name": "Stall", "hours": "day", "access": "public", "id": "L1"}
    st = {"entities": {}, "relationships": {}}
    assert CON.entry(st, "PC", day_site, 600)[0] and not CON.entry(st, "PC", day_site, 1380)[0]
    assert not CON.entry(st, "PC", day_site | {"access": "locked", "hours": "always"}, 600)[0]
    st = {"entities": {"N": {"type": "npc", "loc": "L1"}},
          "relationships": {"N|PC": {"affection": 1, "trust": 1, "respect": 0, "fear": 0, "resentment": 0, "count": 3}}}
    assert CON.entry(st, "PC", day_site | {"access": "members"}, 600)[0]
    st["relationships"]["N|PC"].update(affection=0, trust=0)
    assert not CON.entry(st, "PC", day_site | {"access": "members"}, 600)[0]


def test_closed_places_refuse_entry_in_play():
    g = game()
    here = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    locked = next((x for x in here["sites"] if x["access"] == "locked"), None)
    if locked is None:
        return
    seq = g.state["seq"]
    r = g.play(f"go to {locked['name']}")
    assert "cannot go in" in r.text.lower() and g.state["entities"][g.pc]["loc"] != locked["id"]


def test_carry_limit():
    assert CON.can_carry({"copper": 20}, "rope", 2) and not CON.can_carry({"rope": 9}, "rope", 2)
    g = game()
    g.play("go to the market")
    s = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["inventory"] = {"copper": 500, "rope": 10}
    d = PSY.decide(g.world(st), s["id"], "sell", "bread", 2)
    assert d.choice == "decline" and "carry" in d.say


def test_invariants_fail_closed(monkeypatch):
    g = game()
    head = g.store.head()
    monkeypatch.setattr(CON, "check_state", lambda state, events: ["synthetic violation"])
    r = g.play("wait an hour", "inv-1")
    assert r.kind == "error" and g.store.head() == head and g.store.request_state("inv-1") == "failed"


def test_check_state_finds_violations():
    st = {"entities": {"N": {"type": "npc", "loc": "NOWHERE", "hp": 5, "hp_max": 4, "inventory": {"copper": -1}},
                       "D": {"type": "npc", "status": "dead", "loc": None}}, "open_items": {"OI-1": {"holder": "X"}}}
    probs = CON.check_state(st, [{"id": "E1", "kind": "move", "participants": [{"id": "D", "role": "actor"}, {"id": "N", "role": "target"}]}])
    assert len(probs) == 5                                    # only entities the events touch are checked (N, D)


def test_invented_names():
    known = {"Danil", "Weanwedford", "Thaw"}
    assert CON.invented_names("You see Danil near the Grimhold gate.", known) == ["Grimhold"]
    assert CON.invented_names("Rain falls on Weanwedford. The Thaw is cold.", known) == []


def test_world_law_reaches_the_referee():
    seen = []
    g = turn.Game.create(":memory:", BRIEF, "p20b", llm.ScriptedProvider(
        lambda req: (seen.append(req.messages[-1]["content"]), N.scripted_narrator(req) if req.purpose != "referee"
                     else '{"feasible": false, "why_not": "no", "skill": "other", "difficulty": "extreme", "factors": [], '
                          '"outcomes": {"success": {"beats": [{"kind": "observe", "fact": "x"}], "effects": []}, '
                          '"partial": {"beats": [{"kind": "observe", "fact": "x"}], "effects": []}, '
                          '"failure": {"beats": [{"kind": "observe", "fact": "x"}], "effects": []}}}')[1]), now_fn=NOW)
    g.play("I try to cast a spell to fly")  # R7 INT7-01: an unknown verb is never adjudicated without the explicit attempt form
    # MA-004 Stage 3: the old assertion pinned bare "LAW ..." lines, the undelimited structure through which player-written
    # world rules read as engine law; the rule still reaches the referee, now inside the encoded world_rules data section
    assert any("Magic is rare" in m.split("<world_rules>")[1].split("</world_rules>")[0] for m in seen if "<world_rules>" in m)
    assert not any("LAW Magic is rare" in m for m in seen)
