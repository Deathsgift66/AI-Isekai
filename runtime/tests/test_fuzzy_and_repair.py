"""RapidFuzz matching (same answers as difflib, faster) and the guarded repair of a model's JSON (runtime/jsonfix.py)."""
import difflib
import json
import random
import time

import pytest

from runtime import intent as I
from runtime import interpret as IP
from runtime import jsonfix as JF
from runtime import llm
from runtime import names as N
from runtime import referee as R
from runtime import turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def _difflib_close(w):
    """The matcher as it was before RapidFuzz: the reference."""
    lex = I.lexicon()
    m = difflib.get_close_matches(w, [x for x in lex if abs(len(x) - len(w)) <= 1], n=1, cutoff=0.8)
    return m[0] if m else None


def _slips(n, seed=7):
    rnd = random.Random(seed)
    words = sorted(x for x in I.lexicon() if x.isalpha() and 4 <= len(x) <= 10)
    out = []
    for _ in range(n):
        w = rnd.choice(words)
        i, k, c = rnd.randrange(len(w)), rnd.choice("dsit"), rnd.choice("abcdefghijklmnopqrstuvwxyz")
        out.append(w[:i] + w[i + 1:] if k == "d" else w[:i] + c + w[i + 1:] if k == "s" else w[:i] + c + w[i:] if k == "i"
                   else w[:i] + w[i + 1:i + 2] + w[i] + w[i + 2:])
    return out + ["lanturn", "sng", "windwo", "debate", "gauntlet", "plinth", "swrod", "dor", "inventroy", "xq"]


def test_close_match_is_exactly_difflibs():
    for w in _slips(400):
        assert IP._close_match(w) == _difflib_close(w), w


def test_close_match_keeps_difflibs_tie_break():
    assert IP._close_match("sng") == _difflib_close("sng")       # several words score alike: difflib takes the greatest
    assert IP._closest_word("lanturn") == "lantern" and not IP._looks_misspelt("debate")


def test_close_match_is_faster():
    ws = _slips(150, seed=3)
    t = time.perf_counter(); [_difflib_close(w) for w in ws]; old = time.perf_counter() - t
    t = time.perf_counter(); [IP._close_match(w) for w in ws]; new = time.perf_counter() - t
    assert new < old / 3, (old, new)


def test_levenshtein_matches_the_pure_version_and_caps():
    rnd = random.Random(11)
    for _ in range(3000):
        a = "".join(rnd.choice("aeinrst") for _ in range(rnd.randint(0, 8)))
        b = "".join(rnd.choice("aeinrst") for _ in range(rnd.randint(0, 8)))
        for cap in (2, 3):
            d = N.levenshtein(a, b, cap)
            assert d == N._levenshtein_py(a, b, cap) and d <= cap + 1, (a, b, cap)
    assert N.levenshtein("mara", "tobin") == 3 and N.levenshtein("mara", "marra") == 1


GOOD = {"feasible": True, "skill": "other", "difficulty": "easy", "factors": [], "target": None}


@pytest.mark.parametrize("text", [
    '```json\n{"feasible": true, "skill": "other", "difficulty": "easy", "factors": [], "target": null}\n```',
    'Here you go: {"feasible": true, "skill": "other", "difficulty": "easy", "factors": [], "target": null} Done.',
    '{"feasible": true, "skill": "other", "difficulty": "easy", "factors": [], "target": null,}',
    "{'feasible': True, 'skill': 'other', 'difficulty': 'easy', 'factors': [], 'target': None}",
    '{feasible: true, skill: "other", difficulty: "easy", factors: [], target: null}',
    '{"feasible": true, // sure\n "skill": "other", "difficulty": "easy", "factors": [], "target": null}',
])
def test_slips_of_syntax_are_repaired_to_the_meant_object(text):
    assert JF.repair_object(text) == GOOD


@pytest.mark.parametrize("text", [
    '{"type": "pc_hurt", "am',                                    # cut off: would repair to a hurt with no amount
    '{"feasible": true, "outcomes": {"success": {"effects": [',  # open brackets at the end
    '{"a": "unterminated',
    '{"a": [1, 2}',                                               # mismatched
    "no json at all",
    "",
    "[1, 2, 3]",
    "{}",
])
def test_unsafe_or_empty_answers_are_not_repaired(text):
    assert JF.repair_object(text) is None


def test_an_answer_cut_by_the_token_limit_is_not_repaired():
    assert JF.repair_object('{"feasible": true,}', stop_reason="max_tokens") is None
    assert JF.repair_object('{"feasible": true,}', stop_reason="end_turn") == {"feasible": True}


def test_junk_and_depth_fail_fast():
    t = time.perf_counter()
    assert JF.repair_object("{[}]" * 2000) is None                 # the repairer's slow case never reaches it
    assert JF.repair_object("{" + '"a":' * 20000 + "1" + "}" * 20000) is None   # over the length cap
    assert JF.repair_object("[" * 5000 + "{" + "]" * 5000) is None
    assert time.perf_counter() - t < 0.5


def test_interpreter_reply_with_a_slip_is_read():
    d = IP.parse_reply('```json\n{"act": "do", "verb": "wait",}\n```')
    assert d["act"] == "do" and d["verb"] == "wait"
    with pytest.raises(IP.ProviderUnavailable):
        IP.parse_reply('{"act": "do", "verb": "wa')


def _proposal_text():
    return json.dumps({**GOOD, "outcomes": {b: {"beats": [{"kind": "change", "fact": "x"}], "effects": []} for b in ("success", "partial", "failure")}})


def test_referee_repairs_a_slip_without_a_second_call():
    calls = []

    def script(req):
        if req.purpose == "referee":
            calls.append(1)
            return "```json\n" + _proposal_text()[:-1] + ",}\n```"     # a trailing comma
        return "The moment passes."
    g = turn.Game.create(":memory:", BRIEF, "jf1", llm.ScriptedProvider(script), now_fn=NOW)
    prop, responses = R._model_proposal(g.world(), "I try to hum.", None, llm.ScriptedProvider(script), "claude-haiku-5-5")
    assert prop is not None and prop["feasible"] is True and len(calls) == 1 and len(responses) == 1


def test_referee_retries_a_cut_off_answer():
    calls = []

    def script(req):
        if req.purpose == "referee":
            calls.append(1)
            return _proposal_text()[:120]                              # cut off mid-object
        return "The moment passes."
    g = turn.Game.create(":memory:", BRIEF, "jf2", llm.ScriptedProvider(script), now_fn=NOW)
    prop, _ = R._model_proposal(g.world(), "I try to hum.", None, llm.ScriptedProvider(script), "claude-haiku-5-5")
    assert prop is None and len(calls) == 2
