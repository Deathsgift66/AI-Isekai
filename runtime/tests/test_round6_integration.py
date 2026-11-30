"""Round 6 integration: where the six batches meet.

1. Patience and the loop breaker read one conversation (R6A's time-and-place window, not the 8-line slice R6B was
   calibrated on); the plan says why a talk ended (`leave_reason`: repeat / patience / hostility).
2. VAL-07: a tell the PC receives outside a spoken line (a custom explained) is staged only when the shown text says it.
3. Remembered lines say "you", never "the you".
4. "you are useless" is an insult to the listener (R6C's addressed-insult reading).
5. A weather noun as the subject of a clause ("Snow settles on the wall") is a weather claim (R6D's predicate approach).
6. A negated or hypothetical sum ("I'd not give two copper") is no price.
7. "runs a tight ship" and "all at sea" claim no water here (predicates, not a phrase list).
8. A creditor of the right temperament brings up an unpaid, past-due loan when the debtor greets them.

Oracles come from event history, rules and state wherever the code under test does not have to be called to know
the answer.
"""
from __future__ import annotations

import copy
import dataclasses
import re

import pytest

from runtime import continuity as CT, geography as GEO, language as LANG, llm, narration as N, personality as PER, project
from runtime import prose as P, recall as RCL, security as SEC, speech as SP, willing as WILL
from runtime.tests import test_p42_language as T42
from runtime.tests.test_round6_a_answers import _loan, plan as plan_a
from runtime.tests.test_round6_b_willingness import QUESTIONS, SURLY, feel, game, persona, plan, talk
from runtime.tests.test_round6_f_wiring import make, role


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


ENDS = ("leave", "refuse")
NOUNS = ["barley", "cabbages", "donkeys", "eagles", "fiddles", "goats", "hammers", "islands", "jugglers", "kettles", "ladders",
         "mittens", "needles", "onions", "parsnips", "quilts", "rafters", "saddles", "turnips", "umbrellas", "violins", "wagons",
         "zithers", "anvils", "beetles", "ditches", "feathers", "gravel", "hedges", "icicles"]
DISTINCT = [f"what do you think of {n}?" for n in NOUNS]


def first_end(plans):
    return next((i for i, p in enumerate(plans) if p.act in ENDS), None)


# ============================================================================ 1. patience and the loop breaker

def test_distinct_unknown_questions_never_end_in_a_repeat_leave():
    g = make("m20")
    npc = role(g, "innkeeper")
    hist, w, keys = [], g.world(), []
    qs = ["do dragons sleep under the mountain?", "why is the sky so blue today?", "can fish really drown?",
          "is a whale bigger than a ship?", "do you like singing songs?", "what colour are the tiles?"]
    for i, q in enumerate(qs):
        p = SP.plan(dataclasses.replace(w, turn=10 + i), npc["id"], q, q, 10 + i, hist)
        assert p.leave_reason != "repeat", (q, p.act, p.say)
        keys.append(p.topic_id)
        hist += [{"speaker": g.pc, "act": "question", "topic": p.topic_id, "text": q, "t": g.state["clock"]},
                 {"speaker": npc["id"], "act": p.act, "topic": p.topic_id, "text": "x", "t": g.state["clock"]}]
    assert len(set(keys)) == len(qs), keys


def test_a_repeated_question_ends_the_talk_as_a_repeat():
    g = make("m20b")
    npc = role(g, "innkeeper")
    hist, plans, w = [], [], g.world()
    for i in range(6):
        q = "do dragons sleep under the mountain?"
        p = SP.plan(dataclasses.replace(w, turn=20 + i), npc["id"], q, q, 20 + i, hist)
        plans.append(p)
        hist += [{"speaker": g.pc, "act": "question", "topic": p.topic_id, "text": q, "t": g.state["clock"]},
                 {"speaker": npc["id"], "act": p.act, "topic": p.topic_id, "text": "x", "t": g.state["clock"]}]
    assert plans[0].act not in ENDS and plans[0].leave_reason == ""
    k = first_end(plans)
    assert k is not None and plans[k].leave_reason == "repeat", [(p.act, p.leave_reason) for p in plans]


def test_a_patient_sociable_npc_answers_six_distinct_questions():
    g = game("r6p1")
    st, inn = persona(g, traits={"sociability": 2, "warmth": 2, "temper": -1})
    plans = talk(g, inn, DISTINCT[:6], st)
    assert first_end(plans) is None, [(p.act, p.leave_reason) for p in plans]


def test_patience_reads_the_whole_sitting_and_temperament_orders_it():
    """Patience counts every question of the sitting (R6A's window), so even an even-tempered NPC tires in a long one;
    the surly tire first and the sociable last. On the 8-line slice a neutral NPC never ran out at all."""
    g = game("r6p1")
    ends = {}
    for name, traits in (("surly", SURLY), ("neutral", {}), ("sociable", {"sociability": 2, "warmth": 2})):
        st, inn = persona(g, traits=traits)
        plans = talk(g, inn, DISTINCT, st)
        k = first_end(plans)
        assert k is not None and plans[k].leave_reason == "patience", (name, [(p.act, p.leave_reason) for p in plans])
        assert all(p.act in ENDS for p in plans[k:]), (name, [p.act for p in plans])     # once tired, tired this sitting
        ends[name] = k
    assert ends["surly"] < 3 <= 5 < ends["neutral"] < ends["sociable"], ends


def test_a_bad_mood_shortens_patience():
    g = game("r6p1")
    st, inn = persona(g)
    calm = first_end(talk(g, inn, DISTINCT, st))
    grieving = first_end(talk(g, inn, DISTINCT, feel(st, inn, ("grief", None, 70))))
    assert calm is not None and grieving is not None and grieving < calm, (calm, grieving)


def test_the_hour_still_shortens_patience_on_the_full_window():
    g = game("r6p2")
    st, inn = persona(g, role="stallholder")      # RF1 RV6-14: an innkeeper works the night (timetable); a stallholder rests
    night = dict(st, clock=(st["clock"] // 1440) * 1440 + 1440 + 60)          # 01:00
    day_end, night_end = first_end(talk(g, inn, DISTINCT, st)), first_end(talk(g, inn, DISTINCT, night))
    assert night_end is not None and (day_end is None or night_end < day_end), (day_end, night_end)


def test_an_argument_counts_across_the_whole_sitting():
    """Heat is read over the conversation, not its newest 8 lines: an insult five exchanges back still counts."""
    g = game("r6p1")
    st, inn = persona(g, traits={"sociability": 2, "warmth": 2})
    lines = ["you are a fool"] + DISTINCT[:4] + ["you idiot", "you liar"]
    plans = talk(g, inn, lines, st)
    assert plans[-1].act == "leave" and plans[-1].leave_reason == "hostility", [(p.act, p.leave_reason) for p in plans]
    assert plans[-2].act != "leave"


def test_leave_reason_is_empty_when_nothing_ended():
    g = game("r6p1")
    st, inn = persona(g)
    p = plan(g, st, inn, "what is the road like?")
    assert p.act not in ENDS and p.leave_reason == "" and "leave_reason" not in p.to_dict()


def test_the_leave_reason_never_reaches_the_narrator():
    """Code-only: the plan's `say` already carries the stated reason."""
    assert "leave_reason" in N.VIEW_DROP_SPEECH


def test_the_eight_line_workaround_is_gone():
    assert "willing_lines" not in SP.SR["conversation"]


# ============================================================================ 2. VAL-07: staged tells follow the shown text

def _abroad(monkeypatch, seed="p42f"):
    monkeypatch.setitem(LANG.LG, "witness_daily", 0.0)
    g, local, _ = T42.abroad(seed)
    return g, local, g.state["entities"][local]["role"]


def _custom_tells(g, n0):
    return [e for e in list(g.store.events())[n0:] if e["kind"] == "tell" and e["payload"]["listener"] == g.pc
            and g.state["claims"][e["payload"]["claim_id"]].get("kind") == "custom"]


def _statement(g, n0):
    cid = next(e["payload"]["id"] for e in list(g.store.events())[n0:] if e["kind"] == "claim" and e["payload"].get("kind") == "custom")
    return g.state["claims"][cid]["statement"]


def test_val07_a_custom_explained_off_the_page_is_not_known(monkeypatch):
    """The model narrates the custom beat without saying what the custom is: no tell is staged for it."""
    g, local, r = _abroad(monkeypatch)

    def vague(req):
        c = N.contract_from_request(req)
        bid = next((b["id"] for b in c.get("beats", []) if "explains" in b.get("fact", "")), None)
        out = N.scripted_narrator(req)
        if bid:
            out = re.sub(rf"\[(narrate|stop) {bid}\][^\n]*", rf"[\1 {bid}] The {r} waves a hand and lets it go.", out)
        return out
    g.provider = llm.ScriptedProvider(vague)
    n0 = len(list(g.store.events()))
    res = g.play(f'I say to the {r} "Where is the well?"')
    st = _statement(g, n0)
    assert st.lower() not in res.text.lower()
    assert not _custom_tells(g, n0), res.text
    assert not LANG.knows_custom(g.state, g.pc, "greeting_first", "far")
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_val07_a_custom_the_player_read_is_known_and_the_template_says_it(monkeypatch):
    """The template fallback renders the plain sentence: it now carries the custom itself, and the tell is staged."""
    g, local, r = _abroad(monkeypatch)
    n0 = len(list(g.store.events()))
    res = g.play(f'I say to the {r} "Where is the well?"')
    st = _statement(g, n0)
    assert st.lower() in res.text.lower(), res.text
    assert len(_custom_tells(g, n0)) == 1
    assert LANG.knows_custom(g.state, g.pc, "greeting_first", "far")


def test_val07_the_watch_report_is_world_life_not_speech():
    """The bystander `tell` VAL-07 saw (to the night watchman) is the victim reporting a theft to the watch, a world
    step: it is staged on a turn with no talk at all, so it is not speech to reconcile with the page."""
    for first in ("wait", 'ask the innkeeper "what is your name?"'):
        g = make("val6")
        n0 = len(list(g.store.events()))
        g.play(first)
        # causal S1, D6: a report is made in person, after the walk to the watch house, so a one-minute exchange may end
        # before it is made; a wait then lets it happen. Every bystander tell on either turn is that world step.
        if not [e for e in list(g.store.events())[n0:] if e["kind"] == "tell" and e["payload"]["listener"] != g.pc]:
            g.play("wait")
        reports = [e for e in list(g.store.events())[n0:] if e["kind"] == "tell" and e["payload"]["listener"] != g.pc]
        assert reports and all(e["summary"] == "someone reports to the watch" for e in reports), (first, reports)


# ============================================================================ 3. "the you"

def test_a_remembered_loan_reads_you_not_the_you():
    g = make("r6you")
    w = g.world()
    k = role(g, "stallholder")["id"]
    nm = g.state["entities"][k]["name"]
    for summary in (f"{nm} lends the PC 2 copper", f"The PC pays {nm} 2 copper", f"{nm} takes the PC's coin"):
        mine = RCL.render_text(w, "transfer", summary, {}, g.pc)
        assert "the you" not in mine.lower() and re.search(r"\byou(r)?\b", mine, re.I), mine
        theirs = RCL.render_text(w, "transfer", summary, {}, k)
        assert "the this" not in theirs.lower() and "the " + g.state["entities"][g.pc]["name"].lower() not in theirs.lower(), theirs
    assert RCL.render_text(w, "transfer", f"{nm} takes the PC's coin", {}, g.pc).endswith("takes your coin")


def test_a_real_loan_is_remembered_as_lent_to_you():
    from runtime.tests.test_p14_psychology import game as game14, stall
    g = game14()
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["inventory"]["copper"] = 40
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    g.state = st
    g.play("talk to the stallholder")
    g.play('"Could you lend me 5 copper?"')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    lent = [e for e in g.store.events() if e["kind"] == "transfer" and e["payload"]["from"] == s["id"]]
    assert lent, "oracle: the loan is in the log"
    g.play("look at the stallholder")
    rem = g.store.get_meta("last_contract")["contract"]["remembered"]
    hits = [x for x in rem if "lends" in x]
    assert hits and all("the you" not in x.lower() for x in rem) and "lends you 5 copper" in hits[0], rem


# ============================================================================ 4. "you are useless"

@pytest.mark.parametrize("line", ["you are useless", "You're useless.", "You are useless, you know that?", "you useless lump"])
def test_useless_said_to_the_listener_is_an_insult(line):
    assert SP.classify(line) == "insult", line


@pytest.mark.parametrize("line", ["this rope is useless", "I am useless at cards", "you are not useless", "the old road is useless now",
                                  "it's useless to argue", "he is useless"])
def test_useless_about_a_thing_a_third_party_or_negated_is_not_an_insult(line):
    assert SP.classify(line) != "insult", line


def test_useless_as_a_question_is_a_low_reading_stored_as_a_question():
    assert SP.classify_conf("are you useless?") == ("insult", "low")
    assert SP.stored_act("are you useless?") == "question"


def test_useless_draws_a_rebuke():
    g = game("r6ins")
    st, inn = persona(g)
    assert plan(g, st, inn, "you are useless").act == "rebuke"


# ============================================================================ 5. weather nouns are weather claims

def seg(text):
    return [P.Segment("narrate", text, "b1", source="model")]


def wrong_weather(text, weather):
    return [f for f in CT.check_prose(seg(text), names={}, present=set(), remembered="", part="morning", weather=weather, inventory={})
            if f.kind == "wrong_weather"]


@pytest.mark.parametrize("text", ["Snow settles on the wall.", "Fresh snow covers the square.", "Rain drums on the shutters.",
                                  "The sleet stings your face.", "Fog clings to the eaves."])
def test_a_weather_noun_as_subject_claims_the_weather(text):
    assert wrong_weather(text, "clear"), text


def test_the_same_sentence_in_its_own_weather_is_no_claim():
    assert not wrong_weather("Snow settles on the wall.", "snow")
    assert not wrong_weather("Rain drums on the shutters.", "rain")
    assert not wrong_weather("Fog clings to the eaves.", "fog")


@pytest.mark.parametrize("text", ["The smell of rain hangs over the yard.", "Snow-white linen hangs on the line.",
                                  "Rain clouds gather far to the west.", "If snow settles on the wall, the roof will leak.",
                                  "She remembers when snow lay deep on these roofs.", "Talk of snow fills the room.",
                                  "Nobody expects rain today."])
def test_weather_words_that_assert_no_weather_now_are_not_claims(text):
    assert not wrong_weather(text, "clear"), text


# ============================================================================ 6. negated or hypothetical sums are no price

@pytest.mark.parametrize("line", ["I'd not give two copper for his advice.", "I wouldn't pay a copper for that rope.",
                                  "If it cost five copper, I'd buy it myself.", "It's not worth two copper."])
def test_a_negated_or_hypothetical_sum_is_not_an_offer(line):
    assert SP._off_plan({"act": "small_talk", "say": "has a low opinion of the smith's advice"}, line) == "", line


@pytest.mark.parametrize("line", ["Two copper, and it's yours.", "That'll be five copper.", "I won't take less than five copper.",
                                  "I can do it for three copper."])
def test_a_sum_offered_is_still_off_plan(line):
    assert SP._off_plan({"act": "answer", "say": "bread costs 7 copper"}, line) != "", line


def test_the_plans_own_price_still_passes():
    assert SP._off_plan({"act": "answer", "say": "bread costs 2 copper"}, "Two copper a loaf.") == ""


# ============================================================================ 7. geography idioms

DRY = {"water": [], "names": []}
WET = {"water": ["coast"], "names": []}


@pytest.mark.parametrize("text", ["She runs a tight ship.", "The innkeeper keeps a tidy ship behind that bar.", "He's all at sea with the accounts.",
                                  "You look all at sea.", "The new clerk is quite at sea."])
def test_figurative_ships_and_seas_claim_no_water(text):
    assert not GEO.claims(text, DRY), text


@pytest.mark.parametrize("text", ["A ship rides at anchor below the wall.", "The sea glitters beyond the roofs.", "Out at sea, a sail turns.",
                                  "Gulls wheel over the harbour."])
def test_real_ships_and_seas_are_still_claims(text):
    assert GEO.claims(text, DRY), text
    assert not GEO.claims(text, WET), text


# ============================================================================ 8. a creditor brings up the unpaid loan

@pytest.fixture(scope="module")
def loan():
    mp = pytest.MonkeyPatch()
    mp.setattr(SEC, "rate_ok", lambda *a, **k: True)
    from runtime import cost as COST
    mp.setattr(COST, "admit", lambda *a, **k: None)
    yield _loan("r6l")
    mp.undo()


def _owed(g, oid):
    return int(re.search(r"Repay (\d+)", g.state["open_items"][oid]["wording"]).group(1))     # oracle: the promise's own words


def test_a_creditor_brings_up_the_past_due_loan_on_greeting(loan):
    g, k, oid = loan
    assert g.state["open_items"][oid]["status"] == "broken"
    assert PER.traits(g.state["entities"][k], g.seed)["assertiveness"] >= 1
    p = plan_a(g, k, "hello")
    assert f"{_owed(g, oid)} copper" in p.say and "owe" in p.say, p.say
    assert f"{_owed(g, oid)} copper" in p.plain, p.plain
    assert SP._off_plan(p.to_dict(), f"You still owe me {_owed(g, oid)} copper.") == ""


def test_a_timid_creditor_keeps_it_to_their_manner(loan):
    g, k, oid = loan
    st = copy.deepcopy(g.state)
    st["entities"][k]["traits"] = {**PER.traits(st["entities"][k], g.seed), "assertiveness": -2, "temper": -1}
    p = SP.plan(g.world(st), k, "hello", "hello", 99, [])
    assert "copper" not in p.say and "debt" in p.subtext, (p.say, p.subtext)


def test_no_debt_talk_before_it_falls_due_or_once_it_is_repaid(loan):
    g, k, oid = loan
    st = copy.deepcopy(g.state)
    st["open_items"][oid] = dict(st["open_items"][oid], status="open", due_t=st["clock"] + 1440)
    assert "owe" not in SP.plan(g.world(st), k, "hello", "hello", 99, []).say
    w = g.world()
    # the PC paid the sum back after the default. R7-W: the creditor's reckoning reads the one debt ledger
    # (w.repayments -> mechanics.debt_ledger) instead of a per-debt sum, so the payment is injected there.
    w.repayments = lambda frm, to: [(10 ** 9, _owed(g, oid))]
    assert "owe" not in SP.plan(w, k, "hello", "hello", 99, []).say


def test_the_creditor_raises_it_once_a_sitting(loan):
    g, k, oid = loan
    first = plan_a(g, k, "hello")
    hist = [{"speaker": g.pc, "act": "greet", "topic": "", "text": "hello", "t": g.state["clock"]},
            {"speaker": k, "act": first.act, "topic": first.topic_id, "text": "You owe me.", "t": g.state["clock"]}]
    again = SP.plan(g.world(), k, "good day", "good day", 99, hist)
    assert "owe" not in again.say, again.say
