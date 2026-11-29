"""conv3 phase 1: what a question asks, by structure, answered from what the listener holds.

The oracles are the raw claim table (what the listener holds from the PC, and from whom), the committed speech plan's act,
and the rendered line; never the question reader itself."""
import json
import re

import pytest

from runtime import interpret as IP, llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def told_game(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    inn = next(i for i, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    n = g.state["entities"][inn]["short"]
    for line in ("my name is Wren.", "my sister Juno blows glass in the capital.", "I lost a brass compass by the well this morning.",
                 "between us: I owe the moneylender twenty silver."):
        g.play(f'"{n}, {line}"')
    g.play("I wait for three hours.")
    return g, inn, n


def ask(g, who, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    m = g.store.recent_scenes(1)[0]["meta"]
    m = m if isinstance(m, dict) else json.loads(m)
    p = next((b["speech"] for b in m["contract"]["beats"] if b.get("speech") and b["speech"].get("speaker") == who), {})
    lis = [e["payload"]["listener"] for e in g.store.events(seq0 + 1) if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
    return r.text.split("\n\n", 1)[-1].lower(), p, lis


ALL = {"sister": ("glass",), "lost": ("compass",), "name": ("wren",), "debt": ("moneylender",)}


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
@pytest.mark.parametrize("key,line", [
    ("sister", '"Hey {n}, remember what I said about my sister?"'),            # greeting first
    ("sister", '"{n}, what did I tell you about my sister"'),                  # no question mark
    ("name", '"What is my name, {n}?"'),                                       # a fact about the PC
    ("lost", '"{n}, what did I lose?"'),                                       # a fact about the PC, by its lemma
    ("debt", '"{n}, what did I confess to you?"'),
])
def test_the_question_gets_the_memory_it_asks_for(seed, key, line):
    g, inn, n = told_game(seed)
    body, p, lis = ask(g, inn, line.format(n=n))
    assert lis == [inn] and p.get("act") == "answer"
    assert any(w in body for w in ALL[key])
    assert not any(w in body for k, ws in ALL.items() if k != key for w in ws)   # never another telling's content


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
def test_provenance_names_the_pc_as_the_source(seed):
    g, inn, n = told_game(seed)
    held = [c for cid, c in g.state["claims"].items() if project._holds(g.state, inn, cid) is not None and "Juno" in c["statement"]]
    assert held and held[0].get("by") == g.pc                                 # raw state: they had it from the PC
    body, p, _ = ask(g, inn, f'"Who told you about my sister, {n}?"')
    assert p.get("act") == "answer" and re.search(r"\byou (?:did|told|said)\b", body) and "glass" in body


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
def test_nothing_told_nothing_invented(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    inn = next(i for i, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    n = g.state["entities"][inn]["short"]
    real = g.state["entities"][g.pc]["name"].split()[0].lower()
    for line, banned in ((f'I ask {n}, "What is my name?"', real), (f'I ask {n}, "What did I lose?"', "compass"),
                         (f'I ask {n}, "Who told you about my sister?"', "glass")):
        body, p, _ = ask(g, inn, line)
        assert p.get("act") == "dont_know" and banned not in body, line
    body, p, _ = ask(g, inn, f'I ask {n}, "What happened at the well?"')   # what they know of the well, if anything; never the
    assert "compass" not in body and p.get("act") != "small_talk"             # PC's compass, which the PC never mentioned


@pytest.mark.parametrize("seed", ["cv1", "cv3"])
def test_false_premises_and_others_knowledge_are_never_confirmed(seed):
    g, inn, n = told_game(seed)
    other = next(p["id"] for p in g.world().present() if p["id"] != inn)
    o = g.state["entities"][other]["short"]
    body, p, _ = ask(g, inn, f'"{n}, why did I break the window last night?"')
    assert p.get("act") == "dont_know" and "because" not in body
    for q in ("why did I insult you yesterday?", "when did I steal the bread?"):   # a deed nobody told them of: plainly not
        body, p, _ = ask(g, inn, f'"{n}, {q}"')                       # known, never a role or price answer (conv3 verification)
        assert p.get("act") == "dont_know" and "such thing" in p.get("say", "") and "because" not in body, (q, p.get("say"))
    body, p, _ = ask(g, inn, f'"{n}, how did I lose the brass compass?"')   # what the PC told them is the PC's word, said back
    told = [cid for cid, c in g.state["claims"].items() if c.get("kind") == "pc_said" and "compass" in c["statement"]]
    assert p.get("act") == "answer" and "compass" in body and re.search(r"\byou (?:told|said|mentioned)\b", body), body
    assert "don't know that you did" not in body and "because" not in body and told
    body, p, _ = ask(g, inn, f'"Does {o} know about my sister, {n}?"')
    assert p.get("act") == "dont_know" and not re.search(r"\b(?:yes|aye|knows)\b", body)
    body, p, lis = ask(g, inn, f'"{n}, did {o} tell you about my sister?"')
    assert lis == [inn] and not re.search(rf"\b(?:yes|aye)\b|{o.lower()} (?:told|said)", body)


@pytest.mark.parametrize("line", ["I know who attacked Mara.", "Well, I saw a fox by the millpond.", "The bridge, they say, is out."])
def test_statements_stay_statements(line):
    f = IP.question_frame(line, {"gan"})
    assert not f.question
    g, inn, n = told_game("cv1")
    before = len([c for c in g.state["claims"].values() if c.get("kind") == "pc_said"])
    body, p, _ = ask(g, inn, f'"{n}, {line[0].lower() + line[1:]}"')
    assert len([c for c in g.state["claims"].values() if c.get("kind") == "pc_said"]) == before + 1
    assert p.get("act") not in ("answer", "dont_know")


@pytest.mark.parametrize("text,source,pc_said,about_pc,premise", [
    ("Who told you about the gate?", True, False, False, False),
    ("How do you know about the gate, Gan?", True, False, False, False),
    ("Hey Gan, remember what I said about my sister?", False, True, False, False),
    ("What is my name?", False, False, True, False),
    ("Why did I break the window?", False, False, True, True),
    ("Udker smashed the sluice gate, didn't he?", False, False, False, True),
    ("Did you see the fox?", False, False, False, False),
    ("Gan, what did I find?", False, False, True, False),                # "find" is a deed here, not "find out" (conv3 verify)
])
def test_the_frame_by_structure(text, source, pc_said, about_pc, premise):
    f = IP.question_frame(text, {"gan"})
    assert f.question and (f.source, f.pc_said, f.about_pc, f.premise is not None) == (source, pc_said, about_pc, premise)


@pytest.mark.parametrize("text,knower", [
    ("Does Bramorn Meham know that you saw it, Gan?", "Bramorn Meham"),   # a two-word name (witness scenario B)
    ("Does Res know about my sister, Gan?", "Res"),
    ("Does he know?", "he"),
    ("Do you know who did it?", ""),                                    # the listener's own knowledge: not another's
    ("Did Mara tell you about it?", ""),
])
def test_another_persons_knowledge_by_structure(text, knower):
    assert IP.question_frame(text, {"gan"}).knower == knower


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
def test_a_greeting_only_opens_the_line(seed):
    """conv3 phase 1: "Hey Gan, my cousin keeps bees." is a telling after a greeting, not a greeting: the listener holds the
    PC's words (raw claim and belief); "Oh, Gan, do you know where the smithy is?" asks of the smithy, never of a telling."""
    g, inn, n = told_game(seed)
    body, p, _ = ask(g, inn, f'"Hey {n}, my cousin keeps bees by the river."')
    held = [cid for cid, c in g.state["claims"].items() if c.get("kind") == "pc_said" and "bees" in c["statement"]]
    assert p.get("act") not in ("greet", "introduce") and held and project._holds(g.state, inn, held[-1]) is not None
    body, p, _ = ask(g, inn, f'"Oh, {n}, do you know where the smithy is?"')
    assert not any(w in body for ws in ALL.values() for w in ws), body   # no telling of the PC's answers it
