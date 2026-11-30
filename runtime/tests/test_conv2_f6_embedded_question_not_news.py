"""conv2 F6: "do you know who drained the millpond?" asks; it does not bring news.

Before: the news rule (MA-022) read "do you know" + a past event as the PC announcing news, and `primary` ranks news
over a question, so the innkeeper "takes in the news with interest" instead of answering. The oracle is the committed
speech plan's brief, never the interpreter's reading."""
import json

import pytest

from runtime import llm, narration as N, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def plan(seed, line):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("talk to the innkeeper")
    r = g.play(line)
    m = g.store.recent_scenes(1)[0]["meta"]
    m = m if isinstance(m, dict) else json.loads(m)
    return r, next(b["speech"] for b in m["contract"]["beats"] if b.get("speech"))


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
@pytest.mark.parametrize("line", ['"Do you know who drained the millpond?"', '"Have you heard who broke the sluice gate?"',
                                  '"so who wrecked the gate at the mill pond"', '"Do you know where the smith went?"'])
def test_an_embedded_question_is_not_news(seed, line):
    r, p = plan(seed, line)
    assert r.kind == "turn" and "news" not in p["say"]


@pytest.mark.parametrize("line", ['"Did you hear the mill burned down last night?"', '"Have you heard? The smith died yesterday."'])
def test_real_news_is_still_news(line):
    r, p = plan("cv1", line)
    assert r.kind == "turn" and "news" in p["say"]
