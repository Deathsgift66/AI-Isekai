"""conv3 F3: a reported telling ("I tell Mara that Elias said the bridge is unsafe") is stored as what happened, decided
before running:

  - the PC told the listener (exactly one `tell`, PC -> listener, on a claim of kind pc_said by the PC);
  - the listener heard it (holds that claim, sourced told_by the PC);
  - the PC attributed it to Elias (claim ids.attributed_to = Elias);
  - the content is the PC's words;
  - NOT that Elias said it (no claim by or held from Elias), NOT that it is true (truth unknown, no true claim of it),
    NOT the listener's belief in the content (they hold only the PC's report), NOT any other NPC's knowledge.

The past ("I told Mara yesterday that ..."), a question ("I ask Mara whether ..."), a denial ("I never told ...") and a
hypothetical ("I might tell ...") stage no telling; the quoted form ('I tell Mara, "Elias claims ..."') does. The oracle is
the committed event log and the projected claims and beliefs; mechanics.consent, the turn's authorisation and the speech
plan agree, or the turn would be refused."""
import pytest

from runtime import interpret as IP, llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def setup(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    mara = next(i for i, e in E.items() if e.get("role") == "innkeeper")
    other = next(p["id"] for p in g.world().present() if p["id"] != mara)
    here = {p["id"] for p in g.world().present()}
    elias = next(i for i, e in sorted(E.items()) if e.get("type") == "npc" and i not in here)
    return g, mara, other, elias


def staged(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    return r, g.store.events(seq0 + 1)


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3", "cv4"])
@pytest.mark.parametrize("form", ["I tell {m} that {e} said the bridge is unsafe.", 'I tell {m}, "{e} claims the bridge is unsafe."',
                                  "I say to {m} that {e} said the bridge is unsafe."])
def test_a_reported_telling_is_the_pcs_report_and_nothing_more(seed, form):
    g, mara, other, elias = setup(seed)
    E = g.state["entities"]
    r, evs = staged(g, form.format(m=E[mara]["short"], e=E[elias]["name"]))
    assert r.kind == "turn"
    tells = [e for e in evs if e["kind"] == "tell" and g.pc in (e["payload"]["speaker"], e["payload"]["listener"])]
    assert len(tells) == 1 and tells[0]["payload"]["speaker"] == g.pc and tells[0]["payload"]["listener"] == mara
    cid = tells[0]["payload"]["claim_id"]
    c = g.state["claims"][cid]
    assert c["kind"] == "pc_said" and c["by"] == g.pc and c["truth"] == "unknown" and "bridge is unsafe" in c["statement"]
    assert (c.get("ids") or {}).get("attributed_to") == elias
    b = project._holds(g.state, mara, cid)
    assert b is not None and b["source_kind"] == f"told_by:{g.pc}"
    bridge = [k for k, v in g.state["claims"].items() if "bridge" in v["statement"]]
    assert bridge == [cid]                                                # no claim of Elias's own, none taken as true
    for npc in (elias, other):
        assert project._holds(g.state, npc, cid) is None                  # nobody else holds the PC's report


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
@pytest.mark.parametrize("form", ["I told {m} yesterday that {e} said the bridge is unsafe.", "I ask {m} whether {e} said the bridge is unsafe.",
                                  "I never told {m} that {e} said the bridge is unsafe.", "I might tell {m} that {e} said the bridge is unsafe."])
def test_no_telling_for_the_past_a_question_a_denial_or_a_maybe(seed, form):
    g, mara, other, elias = setup(seed)
    E = g.state["entities"]
    r, evs = staged(g, form.format(m=E[mara]["short"], e=E[elias]["name"]))
    assert not [e for e in evs if e["kind"] in ("tell", "claim") and g.pc in (e["payload"].get("speaker"), e["payload"].get("by"))]
    assert not [k for k, v in g.state["claims"].items() if "bridge" in v["statement"]]


def test_the_three_gates_read_one_predicate():
    g, mara, other, elias = setup("cv1")
    E = g.state["entities"]
    from runtime import mechanics as M
    for line, expect in ((f"I tell {E[mara]['short']} that {E[elias]['name']} said the bridge is unsafe.", True),
                         (f"I might tell {E[mara]['short']} that {E[elias]['name']} said the bridge is unsafe.", False),
                         (f"I told {E[mara]['short']} yesterday that {E[elias]['name']} said the bridge is unsafe.", False),   # the past
                         (f"I told {E[mara]['short']} that {E[elias]['name']} said the bridge is unsafe.", False)):
        it = IP.interpret(g, line)
        assert IP.tells(it) is expect
        assert ("tell" in M.consent(g.world(), it)) is expect


@pytest.mark.parametrize("seed", ["cv1", "cv3"])
def test_the_report_is_answered_as_the_pcs_word(seed):
    g, mara, other, elias = setup(seed)
    E = g.state["entities"]
    g.play(f"I tell {E[mara]['short']} that {E[elias]['name']} said the bridge is unsafe.")
    g.play("I wait for three hours.")
    body = g.play(f'I ask {E[mara]["short"]}, "What did {E[elias]["short"]} say about the bridge?"').text.split("\n\n", 1)[-1].lower()
    assert "bridge" in body and "you" in body and E[elias]["name"].split()[0].lower() in body


def test_a_past_telling_is_not_a_telling_whichever_reading_carries_it():
    """tells() reads the frame from the words said aloud when the reading has them, else from the line itself: both
    readings of the PC's account of an earlier telling ("I told Mara that ...") are not a telling now (conv3 verify)."""
    import dataclasses
    g, mara, other, elias = setup("cv1")
    E = g.state["entities"]
    for verb, expect in (("told", False), ("said to", False), ("tell", True), ("tells", True)):
        it = IP.interpret(g, f"I {verb} {E[mara]['short']} that {E[elias]['name']} said the bridge is unsafe.")
        if IP.primary(it) is None or IP.primary(it).act != "report":
            continue
        assert IP.tells(dataclasses.replace(it, said=None)) is expect, verb
        if it.said:
            assert IP.tells(it) is expect, verb
