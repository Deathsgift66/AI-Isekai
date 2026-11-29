"""conv2 F5: "What did Vur say about the bridge?" when the PC told the listener what Vur said.

Before: `_teller_answer` only searched what Vur told the listener in person, so it answered flatly "does not recall the
gate warden telling them anything like that" although the listener held the PC's report of Vur's words. The answer
must keep the source honest: the listener had it from the PC, never from Vur. The oracles are the raw claim table
(who said what to whom) and the committed speech plan's memory reference."""
import json
import re

import pytest

from runtime import llm, narration as N, project, security as SEC, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def setup(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    inn = next(i for i, e in E.items() if e.get("role") == "innkeeper")
    here = {p["id"] for p in g.world().present()}
    src, never = [i for i, e in sorted(E.items()) if e.get("type") == "npc" and i not in here][:2]
    n = E[inn]["short"]
    g.play(f'I ask {n}, "What is your name?"')
    g.play(f'I say to {n}, "I told the porter that {E[src]["name"]} said the bridge was unsafe."')
    g.play("I wait for three hours.")
    return g, inn, src, never


def ask(g, who, q):
    r = g.play(f'I ask {g.state["entities"][who]["short"]}, "{q}"')
    m = g.store.recent_scenes(1)[0]["meta"]
    m = m if isinstance(m, dict) else json.loads(m)
    return r, next(b["speech"] for b in m["contract"]["beats"] if b.get("speech") and b["speech"].get("speaker") == who)


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3", "cv4"])
def test_the_report_is_recalled_with_the_pc_as_its_source(seed):
    g, inn, src, _ = setup(seed)
    held = {cid: c for cid, c in g.state["claims"].items() if project._holds(g.state, inn, cid) is not None and "bridge" in c["statement"]}
    assert held and all(c.get("by") == g.pc for c in held.values())    # raw state: the listener has it from the PC only
    q = f'What did {g.state["entities"][src]["short"]} say about the bridge?'
    ans = SP.plan(g.world(), inn, q, q, 999, []).answer or {}     # the plan's code-only memory reference (MEM7-14)
    assert ans.get("claim_id") in held and ans.get("by") == g.pc and ans.get("route") == "told"
    r, p = ask(g, inn, q)
    assert p["act"] == "answer" and "bridge" in p["say"] and p["say"].endswith("the PC told them")
    body = r.text.split("\n\n", 1)[-1].lower()
    # conv3 phase 3 renders the PC's words as reported speech in varied forms ("You mentioned ..."), so the oracle is the
    # source, not one wording: the reported words are said, and outside them the line credits "you" (the PC), never Vur
    words = SP._pc_words(g.state["claims"][ans["claim_id"]])
    ind = SP.indirect(words).lower().rstrip(".")
    assert "bridge" in body and ind in body, (ind, body)
    frame = body.replace(ind, "")
    assert re.search(r"\byou (?:told|said|mentioned)\b|as you told it|what you said|from you", frame), body
    src_n = {g.state["entities"][src]["name"].lower(), (g.state["entities"][src].get("short") or "").lower()} - {""}
    assert not any(re.search(rf"\b{re.escape(x)} (?:told|said to) me\b", body) for x in src_n), body


@pytest.mark.parametrize("seed", ["cv1", "cv3"])
def test_a_teller_never_mentioned_or_another_subject_is_not_invented(seed):
    g, inn, src, never = setup(seed)
    _, p = ask(g, inn, f'What did {g.state["entities"][never]["short"]} say about the bridge?')
    assert p["act"] == "dont_know" and "bridge" not in p["say"]
    _, p = ask(g, inn, f'What did {g.state["entities"][src]["short"]} say about the harvest?')
    assert p["act"] == "dont_know"


@pytest.mark.parametrize("seed", ["cv1", "cv3"])
def test_someone_the_pc_did_not_tell_does_not_know_it(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    inn = next(i for i, e in E.items() if e.get("role") == "innkeeper")
    other = next(p["id"] for p in g.world().present() if p["id"] != inn)
    src = next(i for i, e in sorted(E.items()) if e.get("type") == "npc" and i not in (inn, other))
    g.play(f'I say to {E[inn]["short"]}, "I told the porter that {E[src]["name"]} said the bridge was unsafe."')
    assert not [cid for cid in g.state["claims"] if project._holds(g.state, other, cid) is not None and "bridge" in g.state["claims"][cid]["statement"]]
    q = f'What did {E[src]["short"]} say about the bridge?'
    p = SP.plan(g.world(), other, q, q, 999, [])
    assert p.act in ("dont_know", "small_talk") and "bridge" not in p.say and not (p.answer or {}).get("claim_id")
