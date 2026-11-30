"""conv3 verification: a "who told you / how do you know" question about something the listener saw for themself.

Before: speech.frame_answer built contracts.MemoryAnswer("saw", ...), an act MemoryAnswer rejects, so the turn failed with
"Something went wrong" (the witness scenario B hit it three times). The oracles are the turn's result kind, the committed
plan's typed answer (claim and route from the raw belief) and the rendered line."""
import json

import pytest

from runtime import cost as COST, project, security as SEC, speech as SP
from runtime.tests.test_round6_a_answers import Stager, mk, next_claim, role, short, go_to


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def _witness(seed):
    g = mk(seed)
    inn = role(g, "innkeeper")
    go_to(g, inn)
    E = g.state["entities"]
    cul = next(k for k, e in sorted(E.items()) if e.get("type") == "npc" and k != inn)
    st = Stager(g)
    cid = next_claim(g.state)
    st.add("claim", {"id": cid, "statement": f"{E[cul]['name']} smashed the sluice gate and let the millpond drain", "truth": "true",
                     "sensitivity": "local", "about": cul, "kind": "incident", "deed": "damage"}, summary="the sluice gate")
    st.add("learn", {"entity": inn, "claim_id": cid, "route": "witnessed"}, parts=[(inn, "actor")], vis="private")
    st.commit()
    return g, inn, cid


def _ask(g, who, line):
    r = g.play(line)
    if r.kind != "turn":
        return r, {}
    m = g.store.recent_scenes(1)[0]["meta"]
    m = m if isinstance(m, dict) else json.loads(m)
    return r, next((b["speech"] for b in m["contract"]["beats"] if b.get("speech") and b["speech"].get("speaker") == who), {})


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
@pytest.mark.parametrize("q", ["Who told you about the sluice gate, {n}?", "{n}, how do you know about the sluice gate?",
                               "{n}, where did you hear about the sluice gate?"])
def test_a_witnessed_fact_answers_where_it_came_from_without_failing(seed, q):
    g, inn, cid = _witness(seed)
    assert project._holds(g.state, inn, cid) is not None
    line = q.format(n=short(g, inn))
    ans = SP.plan(g.world(), inn, line, line, 999, []).answer or {}   # the plan's code-only typed answer (MEM7-14), built
    assert ans.get("claim_id") == cid and ans.get("route") == "witnessed" and not ans.get("by"), ans   # without raising
    r, p = _ask(g, inn, f'"{line}"')
    assert r.kind == "turn", r.text                                    # never "Something went wrong"
    if p.get("act") == "answer":                                       # (patience or willingness may still decline)
        body = r.text.split("\n\n", 1)[-1].lower()
        assert "sluice" in body and "myself" in body and "told me" not in body, body


@pytest.mark.parametrize("seed", ["cv1", "cv3"])
def test_words_said_but_read_as_something_else_are_still_remembered_by_the_listener_only(seed):
    """Before: "my wife is sick; I need cheap bread" was answered as a price (no telling held), and frame_answer then said
    "I don't remember you saying anything about that" to "what did I tell you about my wife?" (a false denial). The
    oracle: the listener's own perceived utterance of the PC (raw event) and the rendered answer; an absent NPC knows nothing."""
    g = mk(seed)
    st = role(g, "stallholder")
    go_to(g, st)
    n = short(g, st)
    seq0 = g.state["seq"]
    g.play(f'"{n}, my wife is sick; I need cheap bread this week."')
    said = [e for e in g.store.events(seq0 + 1) if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
    assert said and said[0]["payload"]["listener"] == st and "wife" in said[0]["payload"]["text"]
    for line in (f'"{n}, is the market busy today?"', "I buy a loaf of bread.", f'"{n}, am I a good customer?"'):
        g.play(line)
    r, p = _ask(g, st, f'"{n}, what did I tell you about my wife?"')
    body = r.text.split("\n\n", 1)[-1].lower()
    if p.get("act") in ("refuse", "leave"):                          # patience may end the talk; then nothing is claimed
        return
    assert p.get("act") == "answer" and "sick" in body and "don't remember" not in body, (p, body)
    assert not any(x in body for x in (n.lower() + ",", "the stallholder,")), body   # the vocative is not spliced in
    away = next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc"
                and e.get("loc") != g.state["entities"][st]["loc"])
    q = "What did I tell you about my wife?"
    pa = SP.plan(g.world(), away, q, q, 999, [])
    assert "sick" not in pa.say and "wife" not in pa.say, pa.say               # knowledge isolation: never heard it


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
def test_what_happened_is_told_as_seen_not_as_hearsay(seed):
    """'what happened at the sluice gate?' about something the listener saw: their own account, never "so I hear. I saw it
    myself" (the event branch said a witnessed claim as hearsay)."""
    g, inn, cid = _witness(seed)
    line = f"{short(g, inn)}, what happened at the sluice gate?"
    p = SP.plan(g.world(), inn, line, line, 999, [])
    assert p.act == "answer" and (p.answer or {}).get("route") == "witnessed" and p.say.startswith("tells what they saw"), p.say
    out = SP.spoken_memory(p.say, inn).lower()
    assert "sluice" in out and "hear" not in out and "talk about town" not in out, out


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
@pytest.mark.parametrize("q", ["{n}, what happened at the granary?", "{n}, who told you about the granary fire?"])
def test_a_denial_the_listener_holds_is_never_answered_as_the_claim(seed, q):
    """The PC told the listener a claim is FALSE (stance "false"): the framed-question routes ("what happened", "who told
    you") must not answer with the claim's statement as if it were held true, as the ordinary recall pool already skips it."""
    g = mk(seed)
    inn = role(g, "innkeeper")
    go_to(g, inn)
    st = Stager(g)
    cid = next_claim(g.state)
    st.add("claim", {"id": cid, "statement": "A fire destroyed the granary", "truth": "false", "sensitivity": "local",
                     "about": inn, "kind": "incident", "deed": "damage"}, summary="the granary fire")
    st.add("tell", {"speaker": g.pc, "listener": inn, "claim_id": cid, "stance_asserted": "false"},
           parts=[(g.pc, "actor"), (inn, "target")], vis="private")
    st.commit()
    b = [x for x in g.state["beliefs"] if x["holder_id"] == inn and x["claim_id"] == cid]
    assert b and b[-1]["stance"] == "false" and b[-1]["valid_to"] is None
    line = q.format(n=short(g, inn))
    p = SP.plan(g.world(), inn, line, line, 999, [])
    assert "fire destroyed" not in (p.say or "").lower() and (p.answer or {}).get("claim_id") != cid, (p.act, p.say, p.answer)
