"""conv2 F2 (A5-02): calling the listener by name does not make them the subject of the question.

Before: '"Gan, is the north road safe?"' made the innkeeper describe themself ("I'm the innkeeper at ...") because the
speaker's own name anywhere in the line set the topic `self` (CNV-03). The oracle is the committed speech plan (act and
brief) of the same question put with and without the vocative, in two identical campaigns."""
import json

import pytest

from runtime import llm, narration as N, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def plan_of(g, line):
    r = g.play(line)
    sc = g.store.recent_scenes(1)[0]
    meta = sc["meta"] if isinstance(sc["meta"], dict) else json.loads(sc["meta"])
    beats = (meta.get("contract") or {}).get("beats", [])
    return r, next((b["speech"] for b in beats if b.get("speech")), {})


def pair(seed, q, form):
    out = []
    for vocative in (False, True):
        g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        inn = next(i for i, e in g.state["entities"].items() if e.get("role") == "innkeeper")
        n = g.state["entities"][inn].get("short")
        g.play(f'I ask {n}, "What is your name?"')
        line = (form.format(n=n, q=q[0].lower() + q[1:], Q=q.rstrip("?"), end="?" if q.endswith("?") else ".") if vocative
                else f'I ask {n}, "{q}"')
        out.append(plan_of(g, line))
    return out


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
@pytest.mark.parametrize("q", ["Is the north road safe?", "What's the news?", "Where can I find work?", "Who runs this town?"])
@pytest.mark.parametrize("form", ['"{n}, {q}"', '"{Q}, {n}{end}"'])
def test_a_vocative_answers_the_same_as_the_plain_question(seed, q, form):
    (r0, p0), (r1, p1) = pair(seed, q, form)
    assert r1.kind == r0.kind == "turn"
    assert p1.get("act") == p0.get("act")
    assert not str(p1.get("say", "")).startswith("is the innkeeper at")


@pytest.mark.parametrize("line", ['"{n}, tell me about yourself."', '"Tell me about yourself, {n}."'])
def test_asking_about_them_still_gets_them(line):
    g = turn.Game.create(":memory:", BRIEF, "cv1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    inn = next(i for i, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    n = g.state["entities"][inn].get("short")
    g.play(f'I ask {n}, "What is your name?"')
    _, p = plan_of(g, line.format(n=n))
    assert p.get("act") == "answer" and str(p.get("say", "")).startswith("is the innkeeper at")
