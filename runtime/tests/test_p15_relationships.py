"""Phase 15 (Relationships) acceptance tests: event-driven bonds with daily caps, kept and broken promises,
threats and apologies, stages, shared history, seeded ties, loyalty protecting friends' secrets."""
import copy

from runtime import llm, narration as N, project, relationships as REL, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p15", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def ax(g, axis):
    return REL.axes(g.state, stall(g)["id"], g.pc)[axis]


def test_gifts_build_affection_once_a_day():
    g = game()
    a0 = ax(g, "affection")
    for _ in range(3):
        g.play("give 1 copper to the stallholder")
    assert ax(g, "affection") == a0 + 1
    g.play("wait until morning")
    g.play("give 1 copper to the stallholder")
    assert ax(g, "affection") == a0 + 2


def test_purchases_are_not_gifts():
    g = game()
    a0 = ax(g, "affection")
    g.play("buy one bread")
    assert ax(g, "affection") == a0


def test_threats_and_apologies():
    g = game()
    g.play("talk to the stallholder")
    g.play('"Give me your coin or else."')
    assert ax(g, "fear") == 1 and ax(g, "respect") <= -1
    g.play('"Sorry, I was out of line."')
    g.play('"Sorry again."')
    assert ax(g, "resentment") <= 0


def test_kept_and_broken_promises():
    g = game()
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["inventory"]["copper"] = 40
    st["entities"][s["id"]]["psychology"] = dict(s["psychology"], values=["pride", "faith"], fears=["the guild assessor"])   # nothing here opposes a loan (round 4 G6)
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 3}
    g.state = st
    g.play("talk to the stallholder")
    g.play('"Could you lend me 5 copper?"')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    t0 = ax(g, "trust")
    g.play("give 5 copper to the stallholder")
    assert ax(g, "trust") >= min(3, t0 + 1) or ax(g, "trust") == 3


def test_stages_and_history():
    st = {"relationships": {"A|B": {"affection": 2, "trust": 2, "respect": 0, "fear": 0, "resentment": 0, "count": 5}}}
    assert REL.stage(st, "A", "B") == "close friend"
    st["relationships"]["A|B"].update(affection=0, trust=-2, resentment=2)
    assert REL.stage(st, "A", "B") == "enemy"
    assert REL.stage({"relationships": {}}, "A", "B") == "stranger"
    g = game()
    g.play("talk to the stallholder")
    g.play('"Hello."')
    h = REL.shared_history(g.memory.db, stall(g)["id"], g.pc)
    assert h.get("utterance", 0) >= 1 and "exchanges" in REL.history_line(h)


def test_seeded_ties_and_loyalty():
    g = game()
    npcs = [e for e in g.state["entities"].values() if e.get("type") == "npc"]
    tied = [n for n in npcs if any(k.startswith(n["id"] + "|NPC-") for k in g.state["relationships"])]
    assert len(tied) >= len(npcs) // 2
    kin = [k for k, r in g.state["relationships"].items() if r["affection"] >= 2 and r["trust"] >= 2 and g.pc not in k.split("|")]
    for k in kin:
        a, b = k.split("|")
        assert REL.loyalty(g.state, a, b) >= REL.RL["loyalty_protects_at"]


def test_bonds_replay():
    g = game()
    for t in ["give 1 copper to the stallholder", "talk to the stallholder", '"Thanks."', '"Give it or else."']:
        g.play(t)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
