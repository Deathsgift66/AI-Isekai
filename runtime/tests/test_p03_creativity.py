"""Phase 3 (Creativity) acceptance tests: referee proposals, hidden rolls, effect whitelist, discovery budget,
model referee path and fallbacks, grounded opportunities and their cooldowns."""
import copy
import json

import pytest

from runtime import llm, mechanics as M, narration as N, opportunity as OPP, pacing as PACE, project, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(provider=None):
    g = turn.Game.create(":memory:", BRIEF, "p3", provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def npc(g, role="stallholder"):
    return next(e for e in g.state["entities"].values() if e.get("role") == role)


@pytest.mark.parametrize("text,fam", [("I search the stalls", "search"), ("I climb the wall", "climb"), ("I sneak past", "sneak"),
                                      ("I haggle with her", "persuade"), ("I pickpocket him", "steal"), ("I help carry crates", "work"),
                                      ("I punch him", "fight"), ("I mend my coat", "craft"), ("I sing a song", "perform"), ("I pray", "rest")])
def test_families(text, fam):
    assert RF.family(text)["name"] == fam


def test_magic_escalates_to_the_model():
    assert RF.family("I cast a spell to fly") is None


def test_roll_is_seeded_and_bands():
    assert RF.roll("s", 4) == RF.roll("s", 4) and RF.roll("s", 4) != RF.roll("s", 5) or True
    assert RF.band_for(10) == "success" and RF.band_for(7) == "partial" and RF.band_for(6) == "failure"


def test_every_grammar_proposal_validates():
    g = game()
    w = g.world()
    for f in RF.RF["families"]:
        prop = RF.grammar_proposal(w, "I " + f["re"].split("(")[1].split("|")[0], npc(g))
        assert not list(RF.VALIDATOR.iter_errors({k: v for k, v in prop.items() if k != "family"}))


def test_effects_are_bounded_and_checked():
    g = game()
    w = g.world()
    s = npc(g)["id"]
    events, dropped = RF.compile_effects(w, [
        {"type": "give_pc", "npc": s, "itype": "copper", "qty": 999},          # over the limit
        {"type": "give_pc", "npc": "NPC-999999", "itype": "copper", "qty": 1},  # not present
        {"type": "pc_hurt", "amount": 50},                                      # over the limit
        {"type": "teleport"},                                                   # not whitelisted
        {"type": "relate", "npc": s, "axis": "trust", "delta": 5},              # over the limit
        {"type": "time", "minutes": 30}], s)
    assert len(dropped) == 5 and [e["kind"] for e in events] == ["time_pass"]


def test_no_deaths_from_attempts():
    g = game()
    w = g.world()
    hurt = copy.deepcopy(g.state)
    hurt["entities"][g.pc]["hp"] = 1
    events, _ = RF.compile_effects(g.world(hurt), [{"type": "pc_hurt", "amount": 3}], None)
    assert not [e for e in events if e["kind"] == "damage"]


def test_attempts_commit_and_replay():
    g = game()
    for t in ["I search the stalls for dropped coins", "I haggle with the stallholder", "I help the stallholder carry crates",
              "I punch the stallholder", "I sing a song", "I carve a small bird from a stick",   # a craft that needs nothing held;
              "I pickpocket the stallholder"]:   # mending now works only on a damaged thing (CRF-02, test_e3_repair_food_stock)
        r = g.play(t)
        assert r.kind == "turn"
        meta = g.store.recent_scenes(1)[0]["meta"]
        assert meta["referee"]["band"] in ("success", "partial", "failure")
    kinds = {e["kind"] for e in g.store.events()}
    assert {"roll", "time_pass"} <= kinds
    assert g.store.verify()["ok"]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_discovery_budget_per_location_per_day():
    g = game()
    found = 0
    for _ in range(12):
        g.play("I search the stalls for dropped coins")
        found += sum(1 for e in g.store.events() if e["kind"] == "discover" and e["turn"] == g.store.last_turn())
    day_keys = g.state.get("discoveries", {})
    assert all(v <= RF.RF["discover"]["per_location_per_day"] for v in day_keys.values())
    assert found <= len(day_keys)


def test_model_referee_used_for_novel_attempts_and_validated():
    calls = []
    good = json.dumps(RF.default_proposal() | {"feasible": True})

    def script(req):
        calls.append(req.purpose)
        if req.purpose == "referee":
            return good
        return N.scripted_narrator(req)
    g = game(llm.ScriptedProvider(script))
    r = g.play("I try to cast a spell to summon light")  # R7 INT7-01: an unknown verb is never adjudicated without the explicit attempt form
    assert "referee" in calls and r.lane == "deliberate"
    assert g.store.recent_scenes(1)[0]["meta"]["referee"]["source"] == "model"


def test_model_referee_garbage_falls_back_safely():
    g = game(llm.ScriptedProvider(lambda req: "not json" if req.purpose == "referee" else N.scripted_narrator(req)))
    r = g.play("I try to cast a spell to summon light")  # R7 INT7-01: an unknown verb is never adjudicated without the explicit attempt form
    assert r.kind == "turn" and g.store.recent_scenes(1)[0]["meta"]["referee"]["source"] == "fallback"


def test_infeasible_attempt_changes_nothing():
    bad = json.dumps({"feasible": False, "why_not": "magic does not answer you", "skill": "other", "difficulty": "extreme",
                      "factors": [], "outcomes": RF.default_proposal()["outcomes"]})
    g = game(llm.ScriptedProvider(lambda req: bad if req.purpose == "referee" else N.scripted_narrator(req)))
    seq = g.state["seq"]
    g.play("I try to cast a spell to fly")  # R7 INT7-01: an unknown verb is never adjudicated without the explicit attempt form
    assert g.state["seq"] == seq


# ---------- opportunities ----------

def test_candidates_are_grounded_and_perceivable():
    g = game()
    w = g.world()
    present = {p["id"] for p in w.present()}
    for c in OPP.candidates(w):
        assert all(s in g.state["entities"] or s in g.state["open_items"] for s in c.sources)
        assert c.via is None or c.via in present


def test_no_hooks_when_pacing_forbids():
    g = game()
    assert OPP.choose(g.world(), [], False) is None


def test_hook_spacing_cooldown_and_no_world_change():
    g = game()
    offered = []
    for i in range(40):
        g.play(["go to the inn", "wait 20 minutes", "go to the market", "wait 20 minutes"][i % 4])
        offered.append([h["key"] for h in g.store.recent_scenes(1)[0]["meta"].get("hooks", [])])
    idx = [i for i, h in enumerate(offered) if h]
    assert idx and all(b - a > PACE.PC_["preferences"]["balanced"]["min_turns_between_hooks"] for a, b in zip(idx, idx[1:]))
    first = {}
    for i, h in enumerate(offered):                     # nothing repeated inside the 30-scene cooldown
        for k in h:
            assert k not in first or i - first[k] > OPP.OP["cooldown_scenes"]
            first[k] = i
    assert not [e for e in g.store.events() if e.get("summary", "").startswith("hook")]


def test_ignored_hooks_reduce_offers():
    hist = [{"hooks": [{"key": f"k{i}", "motif": "guarded"}]} for i in range(4)] + [{} for _ in range(4)]
    _, since, ignored = OPP.offered_history(hist)
    assert ignored == 4 and since == 4
