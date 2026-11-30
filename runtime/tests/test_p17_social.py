"""Phase 17 (Social Intelligence) acceptance tests: lies told and recorded, lies caught, probing, private
matters kept from public earshot, rank and manners."""
import copy

from runtime import llm, narration as N, personality as PER, psychology as PSY, relationships as REL, social as SOC, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p17", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def holder(g):
    """A secret-holding NPC alone with the PC."""
    cid, c = next((k, v) for k, v in g.state["claims"].items() if v["sensitivity"] == "secret")
    st = copy.deepcopy(g.state)
    npc = st["entities"][c["about"]]
    for e in st["entities"].values():
        if e.get("type") == "npc" and e["id"] != npc["id"] and e.get("loc") == st["entities"][g.pc]["loc"]:
            e["loc"] = e.get("home_loc") if e.get("home_loc") != st["entities"][g.pc]["loc"] else "LOC-000001"
    npc["loc"] = st["entities"][g.pc]["loc"]
    return st, npc, cid, c


def ask(c):
    return " ".join(sorted(w for w in SP.P.content_words(c["statement"]) if len(w) >= 5)[:3]) + "?"


def test_low_honesty_denies_and_the_lie_is_canon():
    g = game()
    st, npc, cid, c = holder(g)
    npc["traits"] = dict.fromkeys(PER.NAMES, 0) | {"honesty": -2}
    g.state = st
    p = SP.plan(g.world(), npc["id"], ask(c), ask(c), 9, [])
    assert p.act == "deny" and p.denied == [cid] and "lie" in p.voice
    # R7-F2: the old two-step ("talk to X", then a bare quote) let the world run between the lines; X walked off, the quote drew a
    # clarification and the `if` below never held. One addressed line reaches the NPC, and the `if` is now a precondition.
    g.play(f'ask the {npc["role"]} "{ask(c)}"')
    utt = g.store.utterances(npc["id"], g.pc)
    assert utt and utt[-1]["act"] == "deny", "the liar was not reached: the path under test was not exercised"
    assert utt[-1]["claims"] == [cid]


def test_private_matters_wait_for_privacy(monkeypatch):
    from runtime import place as _PL
    monkeypatch.setattr(_PL, "crowded", lambda *a, **k: False)     # R6 ENV-03: this test is about named bystanders; a packed room is tested in test_round6_e
    g = game()
    st, npc, cid, c = holder(g)
    st["relationships"][f"{npc['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 0, "fear": 0, "resentment": 0,
                                                  "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 3}
    alone = g.world(st)
    assert SP.plan(alone, npc["id"], ask(c), ask(c), 9, []).act == "reveal"
    crowd = copy.deepcopy(st)
    other = next(e for e in crowd["entities"].values() if e.get("type") == "npc" and e["id"] != npc["id"])
    other["loc"] = crowd["entities"][g.pc]["loc"]
    assert SP.plan(g.world(crowd), npc["id"], ask(c), ask(c), 9, []).act == "not_here"


def test_probing_is_noticed():
    g = game()
    st, npc, cid, c = holder(g)
    npc["traits"] = dict.fromkeys(PER.NAMES, 0)
    hist = [{"speaker": g.pc, "act": "question", "topic": cid, "text": "x"}] * 2
    assert SP.plan(g.world(st), npc["id"], ask(c), ask(c), 9, hist).act == "confront"


def test_lies_about_identity_are_caught():
    g = game()
    s = next(e for e in g.world().present())
    g.play(f"talk to the {s['role']}")
    pc = g.state["entities"][g.pc]["name"].split()[0]
    g.play(f'"Hello, I\'m {pc}."')
    assert SP.plan(g.world(), s["id"], "I'm Bartholomew.", "I'm Bartholomew.", 9, []).act == "doubt"


def test_insults_rank_and_flattery():
    assert SOC.manner("You idiot.") == "insult" and SOC.manner("You are the finest smith in town") == "flattery"
    assert SOC.rank({"role": "steward"}) > SOC.rank({"role": "porter"})
    g = game()
    s = next(e for e in g.world().present())
    r0 = REL.axes(g.state, s["id"], g.pc)
    g.play(f"talk to the {s['role']}")
    g.play('"You idiot."')
    r1 = REL.axes(g.state, s["id"], g.pc)
    assert r1["respect"] < r0["respect"] or r1["resentment"] > r0["resentment"]
    assert g.store.utterances(s["id"], g.pc)[-1]["act"] == "rebuke"


def test_rank_makes_favours_dearer_for_strangers():
    g = game()
    s = next(e for e in g.world().present())
    lo, hi = copy.deepcopy(g.state), copy.deepcopy(g.state)
    for st, role in ((lo, "porter"), (hi, "steward")):
        st["entities"][s["id"]]["role"] = role
        st["entities"][s["id"]]["inventory"]["copper"] = 50
    assert PSY.decide(g.world(hi), s["id"], "lend", None, 5).score < PSY.decide(g.world(lo), s["id"], "lend", None, 5).score
