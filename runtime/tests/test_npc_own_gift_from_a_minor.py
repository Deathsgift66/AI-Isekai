"""Soak rotation 2 on 29d2bf0 (turn 2,018): "I try to pick the merchant's pocket" failed with "That cannot happen right now."
because, in the same turn, a 17-year-old apprentice gave the PC a torch of her own accord (autonomy's kindness). The commit
check read any change to a minor's goods in an event the PC takes part in as the PC's effect on a minor, and found no harmless
verdict for it. An NPC's own act toward the PC is that NPC's act: the world step gives it an explicit engine authority
(outcome.ENGINE_KINDS["autonomy"]) under which the PC's own goods never move. Acts the PC authors on a minor are checked as
before (owner direction 2026-11-23: safety rests on the actual act and its target, not on a minor being involved)."""
import pytest

from runtime import autonomy as AUT, effects as FXC, llm, narration as N, outcome as OUT, peoples as PEOP, security as SEC, turn
from runtime.tests.test_safety_child_canon import DRAKE, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def with_minor(age=17):
    g = turn.Game.create(":memory:", DRAKE, "gift-minor", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    st = g.state
    loc = st["entities"][g.pc]["loc"]
    n = 1 + max(int(k.split("-")[1]) for k in st["entities"] if k.startswith("NPC-"))
    e = {"id": f"NPC-{n:06d}", "type": "npc", "name": "Giwi Enton", "short": "Giwi", "pronoun": "she", "tier": "extra",
         "role": "apprentice", "loc": loc, "home_loc": loc, "status": "alive", "hp": 4, "hp_max": 4,
         "routine": {"day": loc, "night": loc}, "inventory": {"torch": 2}, "born_day": st["clock"] // 1440 - age * 360 - 10, "parents": []}
    w = PEOP._W(g, st, g.store.last_turn() + 1, raw=False)
    w.add("create_entity", {"entity": e}, summary="Giwi Enton is here", vis="local", loc=loc)
    PEOP._commit(g, w, "", None)
    g.play("/confirm off")
    return g, e["id"]


def gift_this_turn(monkeypatch, giver):
    box = {"once": True}

    def settle(state, region, pc, t0, t1, seed, **kw):
        if not box.pop("once", False):
            return []
        here = state["entities"][pc]["loc"]
        return [dict(p, at=t1) for p in FXC.kindness(state, giver, pc, [("torch", 1)], here)]
    monkeypatch.setattr(AUT, "settle", settle)


def test_a_minors_own_gift_does_not_refuse_the_pcs_turn(monkeypatch):
    g, kid = with_minor()
    torches = g.state["entities"][g.pc]["inventory"].get("torch", 0)
    gift_this_turn(monkeypatch, kid)
    r = g.play("I wait for a while.")
    assert r.kind == "turn", r.text
    assert g.state["entities"][g.pc]["inventory"].get("torch", 0) == torches + 1
    assert g.state["entities"][kid]["inventory"]["torch"] == 1


def test_the_autonomy_authority_never_moves_the_pcs_own_goods():
    pc = "PC-000001"
    out_of_pc = {"kind": "transfer", "payload": {"from": pc, "to": "NPC-000002", "itype": "copper", "qty": 3, "method": "gift"}}
    to_pc = {"kind": "transfer", "payload": {"from": "NPC-000002", "to": pc, "itype": "torch", "qty": 1, "method": "gift"}}
    assert OUT.engine_lawful("autonomy", to_pc, pc) and not OUT.engine_lawful("autonomy", out_of_pc, pc)
    assert not OUT.engine_lawful("autonomy", {"kind": "damage", "payload": {}}, pc)
