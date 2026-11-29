"""Round 5 batch B3: NPC memory, relationship expression, returns after absence (NPC-01..07, 09, 10 partly, 16 n/a,
17, 19; ARC-03; WLD5-07, 08, 11)."""
import pytest

from runtime import turn, llm, narration as N, security as SEC, cost as COST, relationships as REL, recall as RCL
from runtime import portrait as POR, consequence as CQ, context as CTX, project
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def mk(seed="b3a"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def innkeeper(g):
    return next(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e["role"] == "innkeeper")


def meet(g, k):
    """Walk to wherever the person is today (routines move people between day and night places)."""
    there = g.state["entities"][k]["loc"]
    if g.state["entities"][g.pc]["loc"] != there:
        g.play(f"go to {g.state['entities'][there]['name']}")


@pytest.fixture(scope="module")
def gifted():
    mp = pytest.MonkeyPatch()
    mp.setattr(SEC, "rate_ok", lambda *a, **k: True)
    mp.setattr(COST, "admit", lambda *a, **k: None)
    yield _gifted()
    mp.undo()


def _gifted():
    """The innkeeper after a first hello and 12 days of daily gifts and thanks."""
    g = mk()
    k = innkeeper(g)
    nm = g.state["entities"][k]["name"].split()[0]
    before = POR.describe(g.state, k, g.pc, g.memory.db, g.region)
    g.play(f'say "hello" to {nm}')
    mid = POR.describe(g.state, k, g.pc, g.memory.db, g.region)
    for _ in range(12):
        meet(g, k)
        g.play(f"give 2 copper to {nm}")
        g.play(f'say "thank you" to {nm}')
        g.play("wait a day")
    return g, k, before, mid


def test_12_days_of_gifts_change_the_greeting_and_descriptor(gifted):
    g, k, before, mid = gifted
    after = POR.describe(g.state, k, g.pc, g.memory.db, g.region)
    assert mid["stage"] in ("stranger", "acquaintance")
    assert after["stage"] == "fond"
    assert after["greet"] != mid["greet"] and "warm" in after["greet"]
    assert after["text"] != mid["text"] and g.state["entities"][k]["role"] in after["text"]
    # the narrator's reference sheet carries the descriptor, not the raw stage tag
    meet(g, k)
    g.play(f'say "hello" to {g.state["entities"][k]["name"].split()[0]}')
    ref = next(r for r in g.store.get_meta("last_contract")["contract"]["refs"] if r["id"] == k)
    assert ref["stance"] == POR.describe(g.state, k, g.pc, g.memory.db, g.region)["text"]
    assert "acquaintance" not in ref["stance"]


def test_do_you_remember_me_is_attributed_to_the_right_party(gifted):
    g, k, *_ = gifted
    w = g.world()
    pk = RCL.packet(g.memory, w, k, RCL.cues(w, "do you remember me?", [w.pc]), 3)
    texts = [e.text for e in pk]
    assert pk and pk[0].kind in ("transfer", "utterance")
    assert "this stranger gives 2 copper to" in texts[0] or "this stranger said" in texts[0]
    assert not any(t.startswith("you ") or " you " in f" {t} " for t in texts)            # nobody is "you" in an NPC packet
    assert not any('Name\'s' in t for t in texts)                                          # the NPC's own introduction is not the PC's memory
    # asked to remember, the cumulative history comes with it
    assert any(e.kind == "history" and "exchange" in e.text and "changing hands" in e.text for e in pk)
    plan = __import__("runtime.speech", fromlist=["plan"])
    p = plan.plan(w, k, "do you remember me?", None, w.turn, [])
    assert p.act == "answer" and p.say.startswith("remembers: this stranger")


def test_gifts_outrank_chatter_and_the_current_conversation_is_excluded(gifted):
    g, k, *_ = gifted
    meet(g, k)
    g.play(f'say "hello" to {g.state["entities"][k]["name"].split()[0]}')
    w = g.world()
    pk = RCL.packet(g.memory, w, k, RCL.cues(w, "hello", [w.pc]), 2)
    assert pk and pk[0].kind == "transfer"
    assert all(e.t < w.now - RCL.RC["conversation_minutes"] for e in pk if e.kind == "utterance")


def test_mechanical_summaries_are_not_memories(gifted):
    g, k, *_ = gifted
    w = g.world()
    pk = RCL.packet(g.memory, w, k, RCL.cues(w, "hello", [k]), 10)
    assert pk and not any(e.kind in ("relate", "learn", "adapt", "agenda") for e in pk)
    assert not any("shifts" in e.text or "grown more" in e.text or "someone saw" in e.text for e in pk)


def test_promise_events_render_from_their_payload():
    g = mk("dc3")
    k = next(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e["role"] == "porter")
    nm = g.state["entities"][k]["name"]
    g.state["relationships"][f"{k}|{g.pc}"] = {"affection": 1, "trust": 1, "respect": 1, "fear": 0, "resentment": 0, "count": 5,
                                               "first_seq": 0, "last_seq": 0, "reasons": {}}
    g.play(f'I say "could you lend me 5 copper" to {nm}')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    item = next(i for i in g.state["open_items"].values() if i["status"] == "open")
    w = g.world()
    text = RCL.render_text(w, "promise", "a promise is made", {"holder": item["holder"], "counterparty": item["counterparty"],
                                                               "wording": item["wording"]}, k)
    assert "Repay 5 copper" in text and text.startswith("this stranger promised")
    text = RCL.render_text(w, "break_promise", "a promise goes unkept", {"item_id": item["id"]}, g.pc)
    assert text.startswith("you broke the promise to") and "Repay 5 copper" in text


def test_render_text_verbs_agree_after_you():
    g = mk("b3v")
    w = g.world()
    pcn = g.state["entities"][g.pc]["name"]
    assert RCL.render_text(w, "move", f"{pcn} goes to Menstead Market", {}, g.pc) == "you go to Menstead Market"
    assert RCL.render_text(w, "transfer", f"{pcn} gives 2 copper to X", {}, g.pc).startswith("you give 2 copper")
    assert RCL.render_text(w, "move", f"{pcn} goes to Menstead Market", {}, "NPC-000001").startswith("this stranger goes")


# ---------- returns after absence ----------

def _walk_away_and_back(g, waits):
    here = g.state["entities"][g.pc]["loc"]
    other = next(l for l in g.world().places() if l["id"] != here and l.get("type") == "loc")
    g.play(f"go to {other['name']}")
    for _ in range(waits):
        g.play("wait 60 days")
    g.play(f"go to {g.state['entities'][here]['name']}")
    return here


def test_start_location_counts_as_visited():
    g = mk("b3s")
    here = g.state["entities"][g.pc]["loc"]
    assert RCL.last_visit(g.memory, g.world(), here) is None            # never left yet
    other = next(l for l in g.world().places() if l["id"] != here and l.get("type") == "loc")
    g.play(f"go to {other['name']}")
    v = RCL.last_visit(g.memory, g.world(), here)
    assert v and v["visits"] == 1 and v["last_t"] > 0


def test_five_year_absence_names_real_changes():
    g = mk("b3y")
    here = g.state["entities"][g.pc]["loc"]
    other = next(l for l in g.world().places() if l["id"] != here and l.get("type") == "loc")
    g.play(f"go to {other['name']}")
    visit = RCL.last_visit(g.memory, g.world(), here)
    # five years pass in the world, with the lifecourse and agendas running as in a long rest
    from runtime import lifecourse as LC
    before = g.store.state_at(visit["last_seq"])
    after = project.replay([e for e in g.store.events()])
    npcs = [k for k, e in after["entities"].items() if e.get("type") == "npc" and after["entities"][k].get("home_loc") == here]
    assert npcs
    victim, groom = npcs[0], npcs[-1]
    after["entities"][victim]["status"] = "dead"
    if groom != victim:
        after["entities"][groom]["improvements"] = list(after["entities"][groom].get("improvements") or []) + ["a covered stall"]
    after["clock"] += 5 * 365 * 1440
    w = g.world()
    w.state = after
    out = RCL.since_last_visit(g.memory, g.store, w, g.region, visit)
    names = after["entities"]
    assert out, "a five-year absence must report something"
    met = set(after.get("names_known", {}).get(g.pc, ()))         # RV5-02: people never met go by what they are
    label = names[victim]["name"] if victim in met else f"the {names[victim].get('role') or 'stranger'}"
    assert any(f"{label} died" == x for x in out)
    if groom != victim:
        assert any("covered stall" in x for x in out)
    assert RCL.since_last_visit(g.memory, g.store, w, g.region, dict(visit, last_t=after["clock"] - 60)) == []   # a short stay: nothing
    assert LC and before


def test_return_reaches_the_narrator_and_drops_as_you_left_it():
    g = mk("b3z")
    _walk_away_and_back(g, 6)
    c = g.store.get_meta("last_contract")["contract"]
    assert c["familiarity"] == "return_after_absence"
    assert c["return_diff"], "weeks of world time must show up as changes"
    names = {e["name"] for e in g.state["entities"].values() if e.get("type") == "npc"} \
        | {f"the {e.get('role') or 'stranger'}" for e in g.state["entities"].values() if e.get("type") == "npc"}
    town_news = {cl["statement"] for cl in g.state["claims"].values() if cl.get("kind") == "news"}        # R6 ENV-05: office/law/plan news names a faction, not a person
    assert all(line in town_news or any(n in line for n in names) for line in c["return_diff"])      # every other line names a real person (by epithet if unmet, RV5-02)
    import json
    from pathlib import Path
    tpl = json.loads((Path(__file__).resolve().parents[2] / "rules" / "variety.json").read_text())["templates"]["arrive_familiar"]
    assert not any("left it" in t for t in tpl)


def test_visit_habit_line_counts_visits():
    assert RCL.visit_habit({"visits": 2}, ["A"]) == ""
    assert RCL.visit_habit({"visits": 5}, ["A", "B"]) == "You have been here 5 times; regulars you know: A, B"


# ---------- reputation ----------

def test_a_reputation_line_disappears_once_its_decay_has_run_its_course():
    g = mk("b3h")
    st = g.state
    here = st["entities"][g.pc]["loc"]
    town = CQ._settlement(g.region, here)
    k = innkeeper(g)
    st.setdefault("names_known", {}).setdefault(k, []).append(g.pc)     # causal S1 (D1): the innkeeper knows who the PC is
    st["claims"]["CLM-X"] = {"id": "CLM-X", "statement": "Ren never repaid Tobb", "about": g.pc, "deed": "default",
                             "sensitivity": "local", "credibility": 1.0}
    st.setdefault("place_claims", {}).setdefault(town, {})["CLM-X"] = {"arrived": st["clock"], "hops": 0}
    fresh = POR.heard_lines(st, g.region, g.pc, here, [k], st["clock"], 2)
    assert fresh == ["Ren never repaid Tobb (unconfirmed)"]
    assert POR.describe(st, k, g.pc, g.memory.db, g.region)["text"].count("did not repay a debt") == 1
    later = st["clock"] + 274 * 1440
    assert POR.heard_lines(st, g.region, g.pc, here, [k], later, 2) == []
    assert "did not repay" not in POR.describe(dict(st, clock=later), k, g.pc, None, g.region)["text"]
    assert POR.heard_lines(st, g.region, g.pc, here, [], st["clock"], 2) == []        # alone: nobody to hear it from
    ctx = CTX.build(g.world(), [], [])
    assert any("Said about the PC" in x for x in ctx.lines()) == bool(ctx.talk_about_pc)


# ---------- stages ----------

def test_new_read_side_stages():
    g = mk("b3t")
    st = g.state
    k = innkeeper(g)
    key = f"{k}|{g.pc}"
    rel = lambda **ax: st["relationships"].__setitem__(key, {"affection": 0, "trust": 0, "respect": 0, "fear": 0, "resentment": 0, "count": 5,
                                                              "first_seq": 0, "last_seq": 0, "reasons": {}} | ax)
    rel(affection=2, trust=-1)
    assert POR.stage(st, k, g.pc) == "estranged" and REL.stage(st, k, g.pc) != "estranged"
    st["open_items"]["P1"] = {"id": "P1", "kind": "promise", "holder": g.pc, "counterparty": k, "status": "broken", "wording": "repay"}
    assert POR.stage(st, k, g.pc) == "betrayed"
    del st["open_items"]["P1"]
    st["entities"][k]["partner"] = g.pc
    assert POR.stage(st, k, g.pc) == "partner"
    del st["entities"][k]["partner"]
    st["entities"][k]["parents"] = [g.pc]
    assert POR.stage(st, k, g.pc) == "family"
