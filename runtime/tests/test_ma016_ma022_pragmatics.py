"""MA-016 / MA-022: relationship-aware pragmatic reading.

The same words mean different things from different speakers to different listeners: a jibe from a close friend with a
banter licence is banter, from a stranger an insult, toward a rival an insult even when said with a laugh; contempt (a vice
word, a curse) insults a friend too. Jokes, warnings, news, favours and invitations are acts the speech plan answers as
what they are, never as a topic their words happen to name, and none of them binds, pays or changes canon beyond the
utterance itself.

Oracles: the settled Interpretation (`primary`, `canon_act`), the conventions read from raw canon state
(`relationships.conventions`: the relationship axes and the projector's talk log), the speech plan (act, decision,
events, offer) and the committed event log (utterance acts, relate events). Text is checked only for structure (no
directions given to a line that asked for none).
"""
from __future__ import annotations

import pytest

from runtime import interpret as IP, relationships as REL, speech as SP
from runtime.tests.test_ag1_authorisation import _befriend, new_events, talked
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


def inn(g):
    return next(p for p in g.world().present() if p.get("role") == "innkeeper")["id"]


def plan_for(g, npc, line):
    it = IP.interpret(g, line)
    w = g.world()
    return it, SP.plan(w, npc, it.said or line, None, w.turn, w.talk_history(npc), reading=it)


def hostile_relates(g, seq0, npc):
    """Relate events this turn that cost the PC: resentment or fear up, respect, affection or trust down."""
    return [e for e in new_events(g, seq0) if e["kind"] == "relate" and e["payload"]["a"] == npc and e["payload"]["b"] == g.pc
            and ((e["payload"]["axis"] in ("resentment", "fear") and e["payload"]["delta"] > 0)
                 or (e["payload"]["axis"] in ("respect", "affection", "trust") and e["payload"]["delta"] < 0))]


def _set(g, npc, **ax):
    key = f"{npc}|{g.pc}"
    base = dict.fromkeys(REL.AXES, 0) | {"count": 0}
    g.state["relationships"][key] = {**base, **(g.state["relationships"].get(key) or {}), **ax}


# mockery in banter's forms: name-calling, likening, hyperbole of incompetence, a jibe with a mocking threat
TEASES = ['"You old goat, you forgot my ale again."', '"Look who finally woke up, you lazy lump."',
          '"Your stew tastes like a boot in a puddle."', '"You couldn\'t pour a straight ale if your life depended on it."',
          '"You great lump, you\'re blocking the fire."', '"You daft fool, I missed you."',
          '"You call that a beard? I\'ve seen better on a goat."', '"You useless old dog, pour me another."']


@pytest.mark.parametrize("line", TEASES)
def test_mockery_insults_a_stranger_and_is_banter_to_a_friend(line):
    g = talked("pr-tease")
    k = inn(g)
    stranger = IP.interpret(g, line)
    assert IP.primary(stranger).act in ("insult", "threaten"), (line, IP.primary(stranger))   # control: recall from strangers kept
    _befriend(g, k)
    it = IP.interpret(g, line)
    assert IP.primary(it).act == "tease" and IP.canon_act(it) not in ("insult", "threat"), (line, it.acts, it.notes)


@pytest.mark.parametrize("line", ['"You are a worthless lying cheat."', '"Damn you, you old goat."', '"You stink of fish and lies."',
                                  '"Nobody here likes you, you know."', '"You are a fool."'])
def test_contempt_or_a_flat_verdict_insults_a_friend_too(line):
    g = talked("pr-contempt")
    _befriend(g, inn(g))
    assert IP.canon_act(IP.interpret(g, line)) == "insult", line


def test_a_friends_banter_costs_nothing_and_is_answered_in_kind_in_play():
    g = talked("pr-play")
    k = inn(g)
    _befriend(g, k)
    r0 = dict(g.state["relationships"][f"{k}|{g.pc}"])
    for line in TEASES[:4]:
        seq0 = g.state["seq"]
        g.play(line)
        ev = new_events(g, seq0)
        mine = [e["payload"]["act"] for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
        theirs = [e["payload"]["act"] for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == k]
        assert mine == ["tease"], (line, mine)
        assert theirs and theirs[0] == "banter", (line, theirs)
        assert hostile_relates(g, seq0, k) == [], line
    r1 = g.state["relationships"][f"{k}|{g.pc}"]
    assert all(r1[a] <= r0[a] for a in ("resentment", "fear")) and all(r1[a] >= r0[a] for a in ("respect", "affection", "trust"))


def test_a_conditional_threat_is_a_joke_between_friends_and_a_threat_from_a_stranger():
    g = talked("pr-threat")
    k = inn(g)
    lines = ('"If you water the ale again, I will smash every mug you own."', '"Water the ale again, you old goat, and I\'ll break your arm."')
    for line in lines:
        assert IP.canon_act(IP.interpret(g, line)) in ("threat", "insult"), line
    _befriend(g, k)
    for line in lines:
        it = IP.interpret(g, line)
        assert IP.canon_act(it) not in ("threat", "insult") and IP.primary(it).act != "threaten", (line, it.acts, it.notes)
    # a direct threat with no mockery in it is not softened by friendship
    assert IP.canon_act(IP.interpret(g, '"Mark me: I will burn this inn to the ground."')) == "threat"


def test_a_jibe_said_with_a_laugh_is_an_insult_to_a_rival():
    line = '"Ha! You old scoundrel, you won again."'
    g = talked("pr-rival")
    k = inn(g)
    assert IP.primary(IP.interpret(g, line)).act == "tease"                # a stranger: a tease (the W1-IN reading)
    _set(g, k, resentment=1, affection=0)
    assert REL.stage(g.state, k, g.pc) == "rival" and REL.conventions(g.state, k, g.pc)["hostile"]
    assert IP.canon_act(IP.interpret(g, line)) == "insult"


def test_a_licence_is_earned_by_joking_answered_in_kind_and_lost_to_a_grudge():
    """No warm bond: the licence comes from the talk log (the PC joked, the listener answered in kind), read from canon."""
    g = talked("pr-recip")
    k = inn(g)
    g.state["entities"][k]["traits"] = {**(g.state["entities"][k].get("traits") or {}), "warmth": 2, "sociability": 2}
    jibe = '"You old goat, you forgot my ale again."'
    assert not REL.conventions(g.state, k, g.pc)["licence"]
    assert IP.canon_act(IP.interpret(g, jibe)) == "insult"
    seq0 = g.state["seq"]
    g.play('"Why did the goose cross the market? To prove it was no chicken."')
    acts = [(e["payload"]["speaker"], e["payload"]["act"]) for e in new_events(g, seq0) if e["kind"] == "utterance"]
    assert (g.pc, "joke") in acts and (k, "laugh") in acts, acts
    log = g.state["talk"]["|".join(sorted((k, g.pc)))]
    assert [r["act"] for r in log[-2:]] == ["joke", "laugh"]                 # raw state: the projector's talk log
    conv = REL.conventions(g.state, k, g.pc)
    assert conv["licence"] and conv["why"] == "joking answered in kind" and conv["formality"] == "familiar"
    assert IP.primary(IP.interpret(g, jibe)).act == "tease"
    _set(g, k, resentment=1)                                                # a grudge revokes it
    assert not REL.conventions(g.state, k, g.pc)["licence"]
    assert IP.canon_act(IP.interpret(g, jibe)) == "insult"


def test_a_rebuked_joke_revokes_the_licence():
    g = talked("pr-rebuke")
    k = inn(g)
    _befriend(g, k)
    key = "|".join(sorted((k, g.pc)))
    g.state.setdefault("talk", {}).setdefault(key, []).extend(
        [{"seq": 0, "t": 0, "speaker": g.pc, "act": "tease", "topic": "", "claims": []},
         {"seq": 0, "t": 0, "speaker": k, "act": "rebuke", "topic": "", "claims": []}])
    conv = REL.conventions(g.state, k, g.pc)
    assert not conv["licence"] and conv["why"] == "the last joke was rebuked"


JOKES = ['"Why did the goose cross the market? To prove it was no chicken."', '"My cooking is so bad the rats bring their own food."',
         '"Ha, I\'d tell you a joke about the weather but you\'d find it dry."', '"What do you call a cow with no legs? Ground beef."']
WARNINGS = ['"Watch out, there are thieves about the market today."', '"Be careful, the ice on the pond is thin."',
            '"Mind the step by the door, it is rotten."']
NEWS = ['"I\'m afraid I bring bad news. The south bridge washed out last night."', '"Terrible news: fever has come to the next village."',
        '"Have you heard? The mill burned down last night."']
FAVOURS = ['"Could you do me a favour and watch my pack for an hour?"', '"Would you mind helping me carry a crate to the gate?"']
INVITES = ['"Would you walk with me by the river tonight?"', '"Come and have a drink with me tonight."', '"Let\'s go and watch the dancing."']


@pytest.mark.parametrize("line,act,answers", [(x, "joke", ("laugh", "acknowledge", "banter")) for x in JOKES]
                         + [(x, "warn", ("thank", "acknowledge")) for x in WARNINGS]
                         + [(x, "news", ("concern",)) for x in NEWS]
                         + [(x, "invite", ("decline_invitation", "accept_invitation", "refuse")) for x in INVITES])
def test_jokes_warnings_news_and_invitations_are_answered_as_what_they_are(line, act, answers):
    g = talked("pr-acts")
    k = inn(g)
    it, pl = plan_for(g, k, line)
    assert IP.primary(it).act == act, (line, it.acts)
    assert pl.act in answers, (line, pl.act, pl.say)
    assert not pl.events and not pl.offer and pl.decision is None, line                  # words only: nothing staged or bound
    assert "a short walk" not in pl.say and "is here in" not in pl.say, pl.say           # no directions nobody asked for


@pytest.mark.parametrize("line", FAVOURS)
def test_a_favour_is_decided_by_the_listener_and_binds_nothing(line):
    g = talked("pr-favour")
    k = inn(g)
    it, pl = plan_for(g, k, line)
    assert IP.requested(it) == ("help", None, 1)
    assert pl.act == "decide" and pl.decision and pl.decision["request"] == "help", (pl.act, pl.say)
    seq0 = g.state["seq"]
    g.play(line)
    kinds = {e["kind"] for e in new_events(g, seq0)}
    assert not kinds & {"transfer", "promise", "fulfil", "tenancy"}, kinds


def test_an_invitation_accepted_by_a_friend_arranges_nothing():
    g = talked("pr-invite")
    k = inn(g)
    _befriend(g, k)
    _it, pl = plan_for(g, k, INVITES[0])
    assert pl.act == "accept_invitation" and not pl.events and not pl.offer
    open0 = set(g.state["open_items"])
    seq0 = g.state["seq"]
    g.play(INVITES[0])
    assert set(g.state["open_items"]) == open0
    pc = [e["payload"]["act"] for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
    assert pc == ["invitation"]


def test_new_acts_are_written_as_their_own_utterance_acts_and_move_no_bond():
    g = talked("pr-canon")
    k = inn(g)
    for line, want in ((JOKES[0], "joke"), (WARNINGS[0], "warning"), (NEWS[0], "news")):
        seq0 = g.state["seq"]
        g.play(line)
        ev = new_events(g, seq0)
        assert [e["payload"]["act"] for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc] == [want]
        assert hostile_relates(g, seq0, k) == []


def test_plain_questions_and_statements_are_not_read_as_jokes_warnings_or_news():
    g = talked("pr-controls")
    for line in ('"Why did the bridge close?"', '"Where is the mill?"', '"The bread is hard."', '"I came from the coast."',
                 '"Do you know a good inn?"', '"What is your name?"', '"Watch my back tonight."', '"I am so sorry for your loss."'):
        it = IP.interpret(g, line)
        assert IP.primary(it).act not in ("joke", "warn", "news", "invite"), (line, it.acts)


def test_a_running_joke_between_friends_is_read_as_a_joke():
    g = talked("pr-running")
    k = inn(g)
    _befriend(g, k)
    g.play('"You old goat, you still owe me a song."')
    hist = g.world().talk_history(k)
    assert "song" in REL.conventions(g.state, k, g.pc, hist)["shared"]
    it = IP.interpret(g, '"And that song is still owed."')
    assert IP.primary(it).act == "joke", (it.acts, it.notes)
