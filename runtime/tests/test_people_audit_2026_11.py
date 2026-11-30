"""NPC behaviour defects a black-box audit confirmed on 2026-11-11, each as a played campaign (seeds from the audit).
Oracle: the event log and projected state, and the text shown."""
import itertools
import re
import time

import pytest

from runtime import llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def mk(seed):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))


def say(g, line, yes=False):
    s0 = g.state["seq"]
    r = g.play(line)
    if r.kind == "confirm":
        r = g.play("yes")
    evs = list(g.store.events(s0 + 1))
    us = [e["payload"] for e in evs if e["kind"] == "utterance" and e["payload"]["speaker"] != g.pc]
    return r, evs, us


def npc(g, role):
    return next(p for p in g.world().present() if p["role"] == role)


def kinds(evs, *k):
    return [e for e in evs if e["kind"] in k]


# ---- 1 ----
def test_promise_to_repay_accepts_the_open_loan_once():
    g = mk("b1")
    pcc = g.state["entities"][g.pc]["inventory"].get("copper", 0)
    say(g, 'I ask the fiddler "Could you lend me 5 copper?"')
    _, e1, _ = say(g, 'I say "I promise to repay you within a week."')
    assert not kinds(e1, "promise", "transfer")           # nothing committed by words alone
    _, e2, _ = say(g, "yes")
    assert len(kinds(e2, "transfer")) == 1 and len(kinds(e2, "promise")) == 1
    assert g.state["entities"][g.pc]["inventory"]["copper"] == pcc + 5
    g.play('I say "I promise to repay you within a week."')
    g.play("yes")
    assert len([i for i in g.state["open_items"].values() if i["counterparty"] == npc(g, "fiddler")["id"]]) == 1


def test_promise_to_repay_with_nothing_lent_binds_nothing():
    g = mk("b1")
    r, e1, u = say(g, 'I say to the fiddler "I promise to repay you within a week."')
    _, e2, _ = say(g, "yes")
    assert not kinds(e1 + e2, "promise", "transfer")
    assert not g.state["open_items"]


# ---- 2 ----
def test_an_unspecific_favour_is_asked_about_not_agreed():
    g = mk("b1")
    r, evs, us = say(g, 'I ask the fiddler "Can you do me a favour?"')
    assert us and us[0]["act"] != "decide", us
    assert not re.search(r"help where I can|lend a hand|I can do that", us[0]["text"]), us[0]["text"]
    assert "?" in us[0]["text"] or "what" in us[0]["text"].lower(), us[0]["text"]
    assert not kinds(evs, "promise") and not g.state["open_items"]


def test_introduce_me_names_a_person_the_speaker_knows_or_declines():
    for seed in ("b1", "a1", "c1"):
        g = mk(seed)
        k = g.world().present()[0]
        r, evs, us = say(g, f'I ask the {k["role"]} "Can you introduce me to someone?"')
        assert us and us[0]["act"] in ("answer", "dont_know"), us
        assert not re.search(r"help where I can|lend a hand", us[0]["text"]), us[0]["text"]
        if us[0]["act"] == "answer":
            others = [e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != k["id"]]
            assert any(e["name"].split()[0] in us[0]["text"] or e["role"] in us[0]["text"] for e in others), us[0]["text"]
        assert not kinds(evs, "promise", "transfer") and not g.state["open_items"]


def test_a_specific_request_for_help_is_still_decided():
    g = mk("b1")
    r, evs, us = say(g, 'I ask the fiddler "Could you do me a favour and watch my pack for an hour?"')
    assert us and us[0]["act"] == "decide", us


# ---- 3 ----
def test_a_custom_is_known_only_once_the_player_was_shown_it(monkeypatch):
    from runtime import language as LANG
    from runtime.tests import test_p42_language as T42
    monkeypatch.setitem(LANG.LG, "witness_daily", 1.0)
    g = T42.game("p42-audit3")
    name, areas = LANG.tongue_info(g.region, g.seed)
    far = next(s for s in g.region["settlements"] if areas.get(s["id"]) == "far" and s["kind"] in ("city", "town", "village"))
    n0 = g.state["seq"]
    r = g.play(f"go to {far['name']}")
    learnt = [e for e in g.store.events(n0 + 1) if e["kind"] == "learn" and e["payload"]["entity"] == g.pc and e["payload"]["route"] == "witnessed"]
    assert learnt
    for e in learnt:
        stmt = g.state["claims"][e["payload"]["claim_id"]]["statement"]
        assert stmt.rstrip(".") in r.text, (stmt, r.text)     # known only because the shown text told it


# ---- 4 ----
def test_do_you_remember_me_is_never_answered_with_their_own_words():
    g = mk("b1")
    k = npc(g, "innkeeper")
    say(g, "I greet the innkeeper.")
    r, evs, us = say(g, 'I ask the innkeeper "Do you remember me?"')
    own = [e["payload"]["text"] for e in g.store.events(1) if e["kind"] == "utterance" and e["payload"]["speaker"] == k["id"]
           and e["payload"]["act"] != "answer"]
    assert us and not any(t.rstrip(".") in us[0]["text"] for t in own), (us[0]["text"], own)
    assert "said:" not in us[0]["text"] or "you said" in us[0]["text"].lower(), us[0]["text"]


def test_do_you_remember_me_prefers_a_deed_to_small_talk():
    g = mk("b1")
    say(g, "I greet the innkeeper.")
    say(g, 'I ask the innkeeper "How are you?"')
    say(g, "I buy an ale.")
    r, evs, us = say(g, 'I ask the innkeeper "Do you remember me?"')
    assert us and re.search(r"ale|pa(?:y|id)|bought|coin|copper", us[0]["text"], re.I), us[0]["text"]


# ---- 5, 6 ----
def test_my_room_is_answered_from_the_tenancy_and_the_price_matches_the_offer():
    g = mk("b1")
    _, _, u1 = say(g, 'I ask the innkeeper "Can I rent a room for the night?"')
    offered = int(re.search(r"(\d+) copper", u1[0]["text"]).group(1))
    say(g, "yes")
    h = g.state["entities"][g.pc]["home"]
    r, _, u = say(g, 'I ask the innkeeper "Where is my room?"')
    assert "room night" not in u[0]["text"].lower() and "4 copper" not in u[0]["text"]
    assert g.state["entities"][h["loc"]]["name"] in u[0]["text"], u[0]["text"]
    r, _, u = say(g, 'I ask the innkeeper "How much for a bed?"')
    assert re.search(rf"\b{offered}\b", u[0]["text"]) and offered == h["rent"], (u[0]["text"], offered)


def test_anyone_points_to_the_inn_for_a_bed():
    g = mk("b1")
    ents = g.state["entities"]
    market = next(e for e in ents.values() if e.get("kind") == "market")
    inn = next(e for e in ents.values() if e.get("kind") == "inn")
    g.play(f"I go to {market['name']}.")
    r, evs, us = say(g, 'I ask the stallholder "Where can I find a bed for the night?"')
    assert us and us[0]["act"] == "answer" and inn["name"].lower() in us[0]["text"].lower(), us
    assert "don't sell" not in us[0]["text"] and "wouldn't know the price" not in us[0]["text"]


# ---- 7 ----
def test_template_grammar_helpers():
    from runtime import voice as V
    assert V.polish("That's past what a innkeeper would know.") == "That's past what an innkeeper would know."
    assert V.polish("Within 1 days. 1 days, no more. 21 days. A unit, a hour.") == "Within 1 day. 1 day, no more. 21 days. A unit, an hour."
    assert V.first_person("says there is nothing in particular on their mind") == "There is nothing in particular on my mind"
    assert "as far as I know" in V.first_person("is the smith, usually at X, as far as they know")
    assert V._you("the PC follows only the gist") == "you follow only the gist"


def test_a_memory_of_the_pcs_deed_agrees_in_the_second_person():
    from runtime import speech as S
    out = S.spoken_memory("remembers: the PC gives 2 copper to the scribe", "NPC-000009")
    assert "you give 2 copper" in out.lower() and "gives" not in out, out
    assert "you give" in S._second_person("Ren gives 2 copper to the scribe", "Ren")


def test_far_tongue_introduction_never_drops_its_name():
    from runtime import voice as V
    plan = {"speaker": "NPC-000001", "act": "introduce", "say": "gives their name", "slots": {}, "idiolect": {}}
    assert not re.search(r"I'm ,|I am \.|I am ,", V.realise(plan))


def test_a_speaker_does_not_name_themself_by_role():
    from runtime import speech as S
    npc = {"name": "Wabran Namere", "short": "Wabran", "role": "fiddler"}
    out = S._own_refs("Wabran Namere's seal ring was stolen; promised to Wabran Namere", npc)
    assert out == "their own seal ring was stolen; promised to me"


def test_a_sentence_after_the_we_habit_or_an_opener_keeps_its_capital():
    from runtime import voice as V
    assert V._STARTERS >= {"that", "this", "there", "what"}      # "To be plain, that I recall", never "To be plain, That I recall"


# ---- 8 ----
def test_do_you_know_my_name_is_answered_on_topic():
    g = mk("b1")
    r, evs, us = say(g, 'I ask the innkeeper "Do you know my name?"')
    assert us[0]["act"] == "answer" and re.search(r"not been told|haven't been told|don't know|do not know", us[0]["text"], re.I), us[0]["text"]
    say(g, 'I tell the innkeeper "My name is Ren."')
    r, evs, us = say(g, 'I ask the innkeeper "Do you know my name?"')
    assert us[0]["act"] == "answer" and "Ren" in us[0]["text"], us[0]["text"]


def test_who_should_i_talk_to_names_a_real_person_or_admits_it():
    g = mk("b1")
    r, evs, us = say(g, 'I ask the innkeeper "Who should I talk to about work?"')
    others = [e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != npc(g, "innkeeper")["id"]]
    assert us[0]["act"] in ("answer", "dont_know"), us
    if us[0]["act"] == "answer":
        assert any(e["role"] in us[0]["text"] or e["name"].split()[0] in us[0]["text"] for e in others), us[0]["text"]


def test_is_x_a_good_man_is_never_answered_with_news():
    for seed in ("a1", "b1", "c1"):
        g = mk(seed)
        k = g.world().present()[0]
        other = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != k["id"])
        r, evs, us = say(g, f'I ask the {k["role"]} "Is the {other["role"]} a good man?"')
        assert us and us[0]["act"] not in ("share_news", "share_rumour"), (seed, us)


# ---- 7 (general): ordinary play never shows the template defects ----
BAD = {
    "a before a vowel": r"\b[Aa] (?:[aeiAEI]\w*|[oO](?!ne\b|nce\b)\w*)\b",
    "you with a third-person verb": r"\b[Yy]ou (?:gives|follows|has|does|is|was|says|asks|tells|takes|goes|wants|needs|knows|owes|keeps)\b",
    "1 days": r"\b1 days\b",
    "a speaker's own mind in third person": r"\bon their (?:own )?mind\b|as far as they know",
    "empty name": r"I'm , |I am \.|I am ,|name is \.",
    "lowercase after a full stop": r"[.!?] [a-z]",
    "opener then capital": r"\b(?:To be plain|I must say|Truly|Frankly|Mind you), (?:That|This|There|What|Nothing|We|They)\b",
}


def _ordinary_line(g, rng):
    E = g.state["entities"]
    here = E[E[g.pc]["loc"]]
    roles = [p["role"] for p in g.world().present()]
    town = here.get("parent") or here["id"]
    sites = [e for e in E.values() if e.get("type") == "loc" and e.get("parent") == town and e["id"] != here["id"]]
    opts = ["I look around.", "I wait a while.", "I wait until evening.", "I sleep."]
    if sites:
        opts += [f"I go to {rng.choice(sites)['name']}."] * 2
    for r in roles:
        opts += [f"I greet the {r}.", f'I ask the {r} "What is your name?"', f'I tell the {r} "My name is Ren."', f'I ask the {r} "Do you remember me?"',
                 f'I ask the {r} "Is there any work going?"', f'I ask the {r} "Where can I find a bed for the night?"',
                 f'I ask the {r} "Who should I talk to about work?"', f'I ask the {r} "What news is there in town?"',
                 f'I ask the {r} "Could you lend me 5 copper?"', f'I ask the {r} "Can you introduce me to someone?"',
                 f"I give 2 copper to the {r}.", f'I say to the {r} "I promise I will come back tomorrow."', f"I thank the {r}.",
                 f'I ask the {r} "How are you?"', f'I ask the {r} "Where is the market?"', f'I ask the {r} "Can you do me a favour?"',
                 f'I ask the {r} "Tell me about yourself."', f'I ask the {r} "Do you know my name?"', f'I ask the {r} "Who am I?"']
    if "innkeeper" in roles:
        opts += ["I buy an ale.", "I buy a meal.", 'I ask the innkeeper "How much for a bed?"']
    return rng.choice(opts)


@pytest.mark.parametrize("seed", ["b1", "a1", "c1"])
def test_ordinary_play_shows_none_of_the_audited_template_defects(seed):
    import random
    rng = random.Random(f"audit-people:{seed}")
    g = mk(seed)
    for i in range(60):
        line = _ordinary_line(g, rng)
        s0 = g.state["seq"]
        r = g.play(line)
        if r.kind == "confirm":
            r = g.play("yes")
        shown = [("shown", r.text)]
        for e in g.store.events(s0 + 1):
            if e["kind"] == "utterance" and e["payload"]["speaker"] != g.pc:
                sp = g.state["entities"][e["payload"]["speaker"]]
                t = e["payload"]["text"]
                shown.append(("npc", t))
                role = sp.get("role", "")
                if role:
                    assert not re.search(rf"\bthe {re.escape(role)}'s\b|\bto the {re.escape(role)}\b|other than the {re.escape(role)}\b", t, re.I), \
                        (seed, i, line, "names themself by role", t)
        for who, t in shown:
            for name, pat in BAD.items():
                if name == "lowercase after a full stop" and who == "shown":
                    continue
                assert not re.search(pat, t), (seed, i, line, name, t)


def test_the_time_and_the_day_are_told_from_the_calendar():
    from runtime import calendar as cal
    g = mk("b1")
    r, evs, us = say(g, 'I ask the innkeeper "What time is it?"')
    d = cal.date(g.state["clock"])
    assert us[0]["act"] == "answer" and d["part"] in us[0]["text"], (us, d)
    r, evs, us = say(g, 'I ask the innkeeper "What day is it?"')
    assert us[0]["act"] == "answer" and cal.date(g.state["clock"])["weekday"] in us[0]["text"], us
