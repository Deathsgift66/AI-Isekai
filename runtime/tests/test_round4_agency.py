"""Round-4 agency / consequence / progression audit: regression tests. Each FAILS on the audited commit (4d07554).
Run:  nice -n 19 python3 -m pytest -q test_round4_agency.py     (ISEKAI_REPO=<repo root> to point at another checkout)
"""
import collections, json, os, pathlib, random, sys

REPO = str(pathlib.Path(__file__).resolve().parents[2])
sys.path.insert(0, REPO)
import pytest
from runtime import llm, narration as N, seed as S, security as SEC, cost as COST, turn
from runtime import agency as AGN, watch as W, progression as PG

BRIEF = S.load_brief(pathlib.Path(REPO) / "runtime/tests/fixtures/brief_example.yaml")
NOW = lambda: "2026-11-04T00:00:00Z"  # noqa: E731


@pytest.fixture(autouse=True)
def _open_gates(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def game(seed, fn=None):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(fn or N.scripted_narrator), now_fn=NOW)


def npcs_here(g):
    loc = g.state["entities"][g.pc]["loc"]
    return [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == loc and e.get("status", "alive") == "alive"]


def locs(g):
    return [e for e in g.state["entities"].values() if e.get("type") == "loc"]


def step(g, t):
    r = g.play(t)
    return g.play("yes") if r.kind == "confirm" else r


def events(g, since=0, kinds=None):
    for (b,) in g.store.db.execute("SELECT body FROM event WHERE seq>? ORDER BY seq", (since,)):
        e = json.loads(b)
        if kinds is None or e["kind"] in kinds:
            yield e


# ---- AR-01 (P1): a named absent target is replaced by whoever is present -------------------------------------
def test_ar01_absent_named_target_is_not_substituted():
    g = game("sub3")
    one = None
    town = [l for l in locs(g) if l["id"] != "LOC-000001" and l.get("parent") == "LOC-000001"]
    for _ in range(6):
        for l in town:
            g.play("go to " + l["name"])
            if len(npcs_here(g)) == 1:
                one = npcs_here(g)[0]
                break
        if one:
            break
        g.play("wait 3 hours")
    assert one, "fixture: no place with exactly one person"
    other = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("role") and e["role"] != one["role"])
    s0 = g.state["seq"]
    step(g, f"attack the {other['role']}")
    hurt = [e["payload"]["entity"] for e in events(g, s0, ("damage",)) if e["payload"]["entity"] != g.pc]
    assert one["id"] not in hurt, f"the {one['role']} was struck for an attack on the absent {other['role']}"


# ---- AR-02 (P2): the confirmation gate is keyed to a verb list, and escalate words switch it off ----------------
@pytest.mark.parametrize("text", ["stab the innkeeper while invisible", "curse the innkeeper and strike him", "kill the innkeeper",
                                  "murder the innkeeper", "strangle the innkeeper", "shoot the innkeeper", "rob the innkeeper",
                                  "mug the innkeeper", "cut the innkeeper's throat"])
def test_ar02_violent_text_asks_confirmation(text):
    assert AGN.risky_family(text) is not None


# ---- AR-03 (P2): clarification options leak unmet names and can be indistinguishable ------------------------------
def test_ar03_clarify_options_mask_unmet_names_and_differ():
    g = game("er3")
    for _ in range(30):
        g.play("wait a day")
    g.play("go to " + next(l["name"] for l in locs(g) if l["name"].endswith("Market")))
    w = g.world()
    unmet = {e["name"] for e in npcs_here(g) if not w.met(e["id"])}
    assert unmet, "fixture"
    here = [e for e in npcs_here(g) if not w.met(e["id"])]
    dup = here[0].get("role")
    other = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != here[0]["id"]
                 and not w.met(e["id"]) and e.get("status", "alive") == "alive" and e.get("loc") != here[0]["loc"])
    import copy
    st = copy.deepcopy(g.state)                                     # a second stranger with the same trade, here
    st["entities"][other["id"]].update(loc=here[0]["loc"], role=dup)
    g.state = st
    unmet |= {other["name"]}
    r = g.play(f'say to the {dup} "hello"')
    assert r.kind == "clarify"
    assert not any(n in r.text for n in unmet), r.text
    r2 = g.play('say "thank you"')     # R7-F1: a bare greeting now goes to the room; a thanks lands on the listener, so it asks
    opts = r2.text[r2.text.index("(") + 1:r2.text.rindex(")")].split(" / ")
    assert len(set(opts)) == len(opts), f"indistinguishable options: {opts}"


# ---- AR-06 (P2): "pay the fine" to a watchman who has just demanded it is a dead end ------------------------------
def test_ar06_pay_the_fine_settles_or_asks():
    g = game("sub3")
    step(g, "go to " + next(l["name"] for l in locs(g) if "Gate" in l["name"]))
    for _ in range(12):
        if any(g.state["entities"][c]["stage"] == "confronted" for c in W.cases(g.state, g.pc)):
            break
        step(g, "attack the gate warden")
    assert any(g.state["entities"][c]["stage"] == "confronted" for c in W.cases(g.state, g.pc)), "fixture: no demand"
    r = g.play("pay the fine")
    assert "Nothing changes hands" not in r.text and (r.kind == "clarify" or W.record(g.state, g.pc) >= 1), r.text




# ---- AGY-10: "you is struck back" and OOC commands cancel a pending confirmation -------------------------------------
def test_agy10_plainify_agrees_with_you():
    from runtime import referee as RF
    assert RF.plainify("the foe sees it coming; the PC is struck back") == "The foe sees it coming; you are struck back."


def test_agy10_command_cancels_pending_confirmation(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    g = game("sub3")
    assert g.play("kill the innkeeper").kind == "confirm"
    g.play("/help")
    assert g.store.get_meta("pending_confirm") is None
    assert g.play("yes").kind != "confirm"
