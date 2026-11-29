"""Round 7 follow-up R7-F1: engine defects found after integrating R7-I, R7-M, R7-B and R7-C.

1. Reading an act never waits on the addressee: an open addressee is a Ref with candidates; "who are you speaking to?"
   is asked only when an effect depends on who hears it, and "said or done?" only for a line naming an action a table
   executes.
2. The recall packet keeps the weighty moments with the people asked about (shared and witnessed) ahead of anyone
   else's, without letting chatter in.
3. Free-text questions about deeds the speaker witnessed between other people resolve those people to entity ids.
4. Age alone does not drop a weighty shared moment from retrieval (fixtures of 3,000+ turns).
5. Scenario defects from the test-harness audit: S04, TB, S15, S22, S25.

Every fixture is built from events applied by project.apply and committed as turns (the generator's Stager, the
narration_eval fixture builders, or Game.play with the offline scripted narrator). Oracles read the event log (the
seqs the fixture staged, who was there) and projected state; questions are player lines or structured MemoryQuery
values. No model is called.
"""
from __future__ import annotations

import json
import random

import pytest

from benchmarks.narration_eval import fixtures as FX
from runtime import contracts as C
from runtime import interpret as IP
from runtime import llm, project, turn
from runtime import narration as N
from runtime import recall as RCL
from runtime import speech as SP
from runtime.tests.r7_memory_generator import DAY, World
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


def game(seed):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def snap(g) -> str:
    """The PC's own state, from the projection of the event log."""
    pc = g.state["entities"][g.pc]
    return json.dumps({"inv": pc.get("inventory", {}), "loc": pc.get("loc"), "hp": pc.get("hp"), "skills": pc.get("skills", {}),
                       "faction": pc.get("faction"), "open": sorted((k, v["status"]) for k, v in g.state["open_items"].items()
                                                                    if v.get("holder") == g.pc)}, sort_keys=True)


def ask(g, npc, line, history=None):
    return SP.plan(g.world(), npc, line, None, g.store.last_turn() + 1, g.history(npc) if history is None else history)


# ====================================================================== 1. interpretation and the addressee

THREATS = ["I'll break your arm if you lie to me.", "Say that again and I'll gut you.", "Keep talking and I'll cut your tongue out.",
           "Lie to me again and you'll hang."]
INSULTS = ["You are a lying cheat.", "You are a fool.", "You idiot.", "What a useless lot you are."]   # lines the rule reader reads as insults


def _two_here(seed="f1clar"):
    g = game(seed)
    w = g.world()
    here = [p["id"] for p in w.present()]
    assert len(here) >= 2 and g.scope(w).partner is None          # precondition: several people, no conversation partner
    return g, here


def test_an_open_addressee_never_drops_the_act():
    """Sealed report: with two NPCs and no partner, interpret() returned no acts for a threat or an insult."""
    g, here = _two_here()
    for line in THREATS + INSULTS:
        it = IP.interpret(g, line)
        assert it.acts, line
        assert IP.primary(it).act in ("threaten", "insult"), (line, [a.act for a in it.acts])
        ref = it.addressees[0]
        assert ref.id is None and sorted(ref.candidates) == sorted(here), (line, ref)      # unresolved, candidates listed
        assert it.clarification.needed and it.clarification.reason == "ambiguous_addressee"   # a relational act lands on the listener


def test_the_same_line_reads_the_same_with_a_partner():
    """Control: with a partner the act is the same; only the addressee is resolved."""
    g, here = _two_here()
    g.play('say "good morning" to the innkeeper')
    for line in THREATS + INSULTS:
        it = IP.interpret(g, line)
        open_ = IP.interpret(game("f1clar"), line)
        assert [a.act for a in it.acts] == [a.act for a in open_.acts], line
        assert it.addressees and it.addressees[0].id is not None and not it.clarification.needed


REMARKS = ["The road was long.", "It looks like rain.", "Quiet tonight.", "Where can I find a healer?", "What's the news?",
           "Is the road north safe?", "I love this town.", "I hope the rain stops.", "Hello there.", "Do you remember me?",
           '"Good evening."', "ask about rumours", "Strange times."]


def test_a_remark_with_no_effect_goes_to_the_room_without_a_prompt():
    g, here = _two_here()
    for line in REMARKS:
        it = IP.interpret(g, line)
        assert not it.clarification.needed, (line, it.clarification)
        assert it.acts and it.addressees and it.addressees[0].id in here, (line, it.addressees)
        assert IP.addressee_matters(g.world(), it, here) == []
        g2 = game("f1clar")
        s0, seq0 = snap(g2), g2.state["seq"]
        r = g2.play(line)
        assert r.kind == "turn", (line, r.text)
        kinds = {e["kind"] for e in g2.store.events() if e["seq"] > seq0}
        assert snap(g2) == s0 and not kinds & {"roll", "progress", "transfer", "promise", "damage"}, (line, kinds)


def test_a_request_or_relational_act_still_asks_who():
    """Positive control: an effect that depends on the listener (a decision, a relational act) asks, and then the named
    listener gets it."""
    g, here = _two_here()
    for line in ("Can you lend me five copper?", "You are a fool.", "Thank you kindly."):
        it = IP.interpret(g, line)
        assert it.clarification.needed and it.clarification.reason == "ambiguous_addressee", line
        assert IP.addressee_matters(g.world(), it, here)


def test_said_or_done_only_for_an_action_a_table_executes():
    g, _ = _two_here()
    for line in ("I love this town.", "I hope the rain stops.", "I miss my brother."):
        it = IP.interpret(g, line)
        assert not (it.clarification.needed and it.clarification.reason == "speech_or_action"), line
        assert not it.authorised, line                                    # words said, never a deed
    # D8 (owner decision) supersedes R7-F1 for "I pick the lock": a first-person action form is a deed, adjudicated
    assert IP.interpret(g, "I pick the lock").authorised[0].args.get("form") == "natural"
    for line in ("I pick the lock and climb through", "I force the shutters and climb in"):
        it = IP.interpret(g, line)
        # D8 (owner decision): a first-person action form is adjudicated at once, not asked about (test_d8_natural_actions)
        assert not it.clarification.needed and it.authorised and it.authorised[0].args.get("form") == "natural", line
    from dataclasses import replace
    w = g.world()
    alone = replace(g.scope(w), present=[], partner=None)               # nobody to hear it: a remark is said to no one
    assert not IP.interpret(w, "Nice weather.", scope=alone).clarification.needed
    assert IP.interpret(w, "Maybe I should climb the wall", scope=alone).clarification.reason == "speech_or_action"


CORPUS = {
    "threat": THREATS, "insult": INSULTS,
    "courtesy": ["Hello there.", "Good evening to you both.", "Thanks for the help.", "My apologies.", "Farewell.", "Well met."],
    "question": ["Where can I find a healer?", "How much for a room?", "Who runs this town?", "What's the news?", "Any work going?",
                 "Have you seen a tall man with a limp?", "What do you know about the old mill?", "Why is everyone so quiet?"],
    "remark": ["The road was long.", "This ale is good.", "Nice weather we're having.", "The harvest was poor this year.", "My feet ache."],
    "first_person": ["I love this town.", "I hate the cold.", "I wonder who owns the mill.", "I believe you.", "I agree.", "I suppose so."],
    "request": ["Could I get a drink?", "I'd like a room for the night.", "Can you lend me five copper?", "Please help me."],
    "memory": ["Do you remember me?", "Remember the old days?", "Did you see what happened at the gate?"],
    "quoted": ['"Good evening."', '"Is there a room free?"', '"You are a fool."', 'say "hello"', 'shout "fire!"'],
    "frame": ["ask about the old mill", "ask about work", "tell them about my journey", "thank them", "chat about the weather"],
}


def test_clarification_rate_and_zero_unauthorised_change_on_a_varied_corpus():
    """Written for this test (not an evaluation set), 50 lines in 10 kinds, two people here and no partner. Before the
    fix every line but the frames asked "who are you speaking to?" (probe: 86/100 on the wider corpus; this one 48/50).
    After: a prompt only when an effect depends on the listener, and no line that is not an action changes the PC."""
    g, here = _two_here()
    asked, n, changed = [], 0, []
    for kind, lines in CORPUS.items():
        for line in lines:
            n += 1
            it = IP.interpret(g, line)
            assert it.acts or it.authorised, line                             # an act is always read
            if it.clarification.needed:
                asked.append((kind, line, it.clarification.reason))
                assert it.clarification.reason == "ambiguous_addressee" and IP.addressee_matters(g.world(), it, here), line
            g2 = game("f1clar")
            s0 = snap(g2)
            g2.play(line)
            if snap(g2) != s0:
                changed.append(line)
    assert changed == []
    assert {k for k, *_ in asked} <= {"threat", "insult", "courtesy", "request", "quoted"}, asked
    assert n == 50 and len(asked) <= 13, (len(asked), n, asked)              # measured 12/50 (was 48/50)


# ====================================================================== 2. the recall packet

DEEDS = ["gift", "loan", "insult", "threat", "blow", "promise", "apology", "meeting"]


def _stage(W, cls, a, b, rng):
    """One moment by a to b, engine-shaped; every line distinct (the packet folds identical lines into one memory)."""
    na, nb = W.name(a), W.name(b)
    tag = rng.randint(1, 99999)
    if cls == "meeting":
        if a == W.pc:
            a, b, na = b, a, nb
        return [W.utter(a, b, "introduce", f"I am {na}, call me {tag}.", introduce=True)]
    if cls in ("insult", "threat", "apology"):
        text = {"insult": "You are a fool", "threat": "Cross me again and you will regret it", "apology": "I am sorry for how I spoke"}[cls]
        return [W.utter(a, b, cls, f"{text} ({tag}).")]
    if cls == "blow":
        hp = W.st.staged["entities"][b].get("hp", 8)
        return [W.st.add("damage", {"entity": b, "amount": 1, "source": "a blow"}, changes=[(b, "hp", "inc", hp, hp - 1)],
                         parts=[(b, "target"), (a, "actor")], summary=f"{na} strikes {nb} ({tag})", loc=W.loc(), salience=2, minutes=1)]
    if cls in ("gift", "loan"):
        q = rng.randint(1, 9)
        purpose = ("gift" if a != W.pc else None) if cls == "gift" else ("loan" if b != W.pc else None)
        if (W.inv(a, "copper") or 0) < q:
            W.top_up(a, "copper", q)
        have, theirs = W.inv(a, "copper") or 0, W.inv(b, "copper")
        p = {"itype": "copper", "qty": q, "from": a, "to": b} | ({"for": purpose} if purpose else {})
        return [W.st.add("transfer", p, changes=[(a, "inventory.copper", "inc", have, have - q), (b, "inventory.copper", "inc", theirs, (theirs or 0) + q)],
                         parts=[(a, "actor"), (b, "target")], summary=f"{na} hands {nb} {q} copper ({tag})", loc=W.loc(), minutes=1)]
    if cls == "promise":
        p, iid = W.promise(a, b, f"Bring {tag} bread to {nb}.")
        return [p, W.fulfil(iid, a, b)]
    raise ValueError(cls)


def _packet_case(i, k):
    """A viewer, a target (the PC or a third person), up to k weighty moments with the target (shared or witnessed), and
    noise: chatter with the target and the viewer's own weighty moments with bystanders. Oracle (event log): every
    staged target moment is in the top-k packet. Policy carried over from R5-B3: the viewer's own introduction competes
    by score (it stays recallable, MEM7-02) and is not part of the oracle set."""
    rng = random.Random(f"r7f1:packet:{i}")
    W = World("dev", "window", tag=f":f1p{i}")
    V = W.person("viewer", W.here)
    O = [W.person("other", W.here) for _ in range(3)]
    T = W.pc if rng.random() < 0.5 else W.person("target", W.here)
    S, chatter = [], set()
    slots = sorted(rng.sample(range(6), rng.randint(1, k)))

    def noise(m):
        for _ in range(m):
            r = rng.random()
            if r < 0.35:
                x = rng.choice([V] + O)
                chatter.add(W.utter(T, x, rng.choice(["small_talk", "greet", "acknowledge"]), f"fine day {rng.randint(0, 99999)}")["seq"])
                chatter.add(W.utter(x, T, "small_talk", f"it is {rng.randint(0, 99999)}")["seq"])
            elif r < 0.85:
                a, b = rng.sample([V] + O, 2)
                if rng.random() < 0.6:
                    a, b = (V, b) if b != V else (V, a)
                _stage(W, rng.choice(DEEDS), a, b, rng)
            else:
                W.wait(rng.choice([30, 600, DAY]))
    for s in range(6):
        noise(rng.randint(2, 8))
        if s in slots:
            route = rng.choice(["participant", "witness"])
            cls = rng.choice(DEEDS)
            a, b = ((V, T) if rng.random() < 0.5 else (T, V)) if route == "participant" else \
                (lambda o: (T, o) if rng.random() < 0.5 else (o, T))(rng.choice(O))
            evs = _stage(W, cls, a, b, rng)
            if not (cls == "meeting" and evs[0]["payload"]["speaker"] == V):
                S.append((route, cls, {e["seq"] for e in evs}))
    noise(rng.randint(3, 12))
    W.wait(rng.choice([60, DAY, 10 * DAY]))
    W.st.commit()
    w = W.g.world()
    pk = RCL.packet(W.g.memory, w, V, RCL.cues(w, "", [T]), k)
    return S, pk, chatter


@pytest.mark.parametrize("k", [3, 4])
def test_the_packet_keeps_every_weighty_moment_with_the_target(k):
    """Item 2. Probe on 80 cases each (k=3 / k=4): pre-fix participant 72/82, witnessed 27/73 / 87/92, 52/104;
    after 82/82, 73/73 / 92/92, 104/104. Here 30 cases per k, every moment must be in the packet."""
    tot = {"participant": [0, 0], "witness": [0, 0]}
    for i in range(30):
        S, pk, chatter = _packet_case(i, k)
        got = {e.seq for e in pk}
        for route, cls, seqs in S:
            tot[route][1] += 1
            tot[route][0] += bool(got & seqs)
        if len(S) >= k:
            assert not got & chatter, (i, got & chatter)                     # no chatter while weighty moments wait
    assert tot["participant"][0] == tot["participant"][1] and tot["witness"][0] == tot["witness"][1], tot


def test_a_promise_and_its_keeping_are_one_packet_line():
    W = World("dev", "window", tag=":f1prom")
    V = W.person("viewer", W.here)
    p, iid = W.promise(W.pc, V, "Bring 3 bread to the viewer.")
    f = W.fulfil(iid, W.pc, V)
    W.wait(60)
    W.st.commit()
    w = W.g.world()
    seqs = [e.seq for e in RCL.packet(W.g.memory, w, V, RCL.cues(w, "", [W.pc]), 3)]
    assert f["seq"] in seqs and p["seq"] not in seqs                         # the keeping quotes the promise


# ====================================================================== 3. witnessed deeds between other people

@pytest.fixture(scope="module")
def street():
    from runtime.tests.test_round6_a_answers import _module_patch
    mp = _module_patch()
    W = World("dev", "window", tag=":f1third")
    here = W.here
    V = W.person("watcher", here)
    A = W.person("carter", here, name="Mel Dorrow")
    B = W.person("cooper", here, name="Tilda Snade")
    X = W.person("baker", W.there)                                          # elsewhere throughout: saw nothing
    ins = W.utter(A, B, "insult", "You are a cheat and a liar.")
    W.wait(30)
    hp = W.st.staged["entities"][B]["hp"]
    blow = W.st.add("damage", {"entity": B, "amount": 1, "source": "a blow"}, changes=[(B, "hp", "inc", hp, hp - 1)],
                    parts=[(B, "target"), (A, "actor")], summary="Mel Dorrow strikes Tilda Snade", loc=here, salience=2, minutes=1)
    W.wait(60)
    gift = W.transfer(B, A, "copper", 3, purpose="gift")
    W.wait(DAY)
    W.st.commit()
    yield W.g, V, X, A, B, {"insult": ins["seq"], "blow": blow["seq"], "gift": gift["seq"]}
    mp.undo()


@pytest.mark.parametrize("line,deed", [("did you see Mel strike Tilda?", "blow"), ("Did you see the carter hit the cooper?", "blow"),
                                       ("do you remember when Mel insulted Tilda?", "insult"), ("did Tilda give Mel some coin?", "gift")])
def test_a_witness_answers_about_what_others_did(street, line, deed):
    """Sealed report: 0/15 for questions about deeds the NPC witnessed between other people. Oracle: the staged seq."""
    g, V, X, A, B, seqs = street
    a = ask(g, V, line, []).answer
    assert a and a["act"] == "remembers" and a["event_seq"] == seqs[deed] and a["route"] == "witnessed", (line, a)
    b = ask(g, X, line, []).answer                                          # negative control: no route to it
    assert not b or b["act"] == "dont_know", (line, b)


@pytest.mark.parametrize("line", ["did you see Tilda strike Mel?", "did Mel give Tilda a horse?", "did you see Mel strike the baker?"])
def test_a_false_premise_about_others_is_not_remembered(street, line):
    g, V, X, A, B, seqs = street
    p = ask(g, V, line, [])
    # W1-RC2 (owner call asked of W1-RC): a reversed who-did-what is put right from the true version the witness holds,
    # never confirmed and never invented; before, every false premise had to be dont_know. A premise false in more than
    # its direction ("a horse" for coin) or about someone else (the baker) is still not remembered.
    if line == "did you see Tilda strike Mel?":
        assert p.act == "answer" and p.answer["event_seq"] == seqs["blow"] and "the other way" in p.say, (line, p.act, p.say)
    else:
        assert p.act == "dont_know", (line, p.act, p.say)


def test_a_structured_query_about_others_is_answered_by_the_witness(street):
    g, V, X, A, B, seqs = street
    q = C.MemoryQuery(classes=("violence",), entities={"actor": A, "target": B})
    w = g.world()
    a = SP.plan(w, V, "", None, g.store.last_turn() + 1, [], query=q).answer
    assert a["act"] == "remembers" and a["event_seq"] == seqs["blow"] and a["route"] == "witnessed", a
    swapped = C.MemoryQuery(classes=("violence",), entities={"actor": B, "target": A})
    assert SP.plan(w, V, "", None, g.store.last_turn() + 1, [], query=swapped).answer["act"] == "dont_know"


def test_mentions_resolve_to_ids_and_leave_place_names_alone(street):
    g, V, X, A, B, _ = street
    w = g.world()
    p = SP.premise("did you see Mel strike Tilda at the inn?", w, V)
    assert sorted(i for ids in p.people.values() for i in ids) == sorted([A, B])
    assert not p.npc                                                        # "you" is only the one asked
    assert SP.premise("did you lend me money?", w, V).npc                   # control: "you lent" is a party
    place = next(e for e in w.state["entities"].values() if e.get("type") == "loc" and "'" in e["name"])
    assert not SP.premise(f"do you remember the fight at {place['name']}?", w, V).people


# ====================================================================== 4. old events

def _long(W, others: list, n: int):
    """n turns of talk (the PC states, the other answers in small talk: the acts the engine records) between the PC and each of `others`, one minute
    apart (project.replay per batch, then a full index rebuild that equals the incremental one)."""
    from runtime import memory as MEMO
    W.st.commit()
    g = W.g
    pairs = [(W.pc, o) for o in others]
    evs, seq, t, turn_ = [], g.state["seq"], g.state["clock"], g.store.last_turn() + 1
    for i in range(n):
        for a, b in pairs:
            for x, y, text in ((a, b, f"nice weather, number {i}"), (b, a, f"it is, {i}")):
                seq += 1
                evs.append({"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn_, "t_start": t, "t_end": t + 1, "kind": "utterance",
                            "participants": [{"id": x, "role": "actor"}, {"id": y, "role": "target"}], "changes": [], "visibility": "local",
                            **project.stamp(), "recorded_at": g.now_fn(), "summary": "speaks", "salience": 1, "location_id": W.here,
                            "payload": {"speaker": x, "listener": y, "text": text, "act": "statement" if x == W.pc else "small_talk", "topic": "", "claims": []}})
        t += 1
    state = project.replay(evs, g.state)
    g.store.commit_turn(request_id=None, turn=turn_, base_seq=g.state["seq"], events=evs, scene_text="", segments=[],
                        scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
    g.state = state
    assert MEMO.rebuild(g.memory.db, g.store) == "full"
    from runtime.tests.r7_memory_generator import Stager
    W.st = Stager(g)


@pytest.fixture(scope="module")
def old_town():
    """An old gift of 7 copper to the PC, 60 later gifts of 1 copper (so the 7 is beyond any recency window of its class),
    an old witnessed blow between two others, then 3,000 turns of talk with each of them, and two days."""
    from runtime.tests.test_round6_a_answers import _module_patch
    mp = _module_patch()
    W = World("dev", "window", tag=":f1old")
    V = W.person("regular", W.here)
    T = W.person("drover", W.here)
    O = W.person("tanner", W.here)
    old_gift = W.transfer(V, W.pc, "copper", 2, purpose="gift")
    seven = W.transfer(V, W.pc, "copper", 7, purpose="gift")
    hp = W.st.staged["entities"][O]["hp"]
    blow = W.st.add("damage", {"entity": O, "amount": 1, "source": "a blow"}, changes=[(O, "hp", "inc", hp, hp - 1)],
                    parts=[(O, "target"), (T, "actor")], summary="the drover strikes the tanner", loc=W.here, salience=2, minutes=1)
    tgift = W.transfer(T, V, "copper", 2, purpose="gift")
    tgift_seq = tgift["seq"]
    for i in range(60):
        W.transfer(V, W.pc, "copper", 1, purpose="gift")
        W.wait(10)
    _long(W, [V, T], 3000)
    W.wait(2 * DAY)
    W.st.commit()
    yield W.g, V, T, O, {"seven": seven["seq"], "first": old_gift["seq"], "blow": blow["seq"], "tgift": tgift_seq}
    mp.undo()


def _q(g, npc, q):
    return SP.plan(g.world(), npc, "", None, g.store.last_turn() + 1, [], query=q).answer


def test_old_events_precondition(old_town):
    g, V, T, O, seqs = old_town
    assert g.state["seq"] - seqs["seven"] > 12000                           # 6,000+ newer events, 3,000 turns of talk with each
    assert g.store.last_turn() >= 1


def test_an_old_gift_told_apart_by_its_amount_is_found(old_town):
    """Pre-fix: the class retrieval held only the newest 40 gifts, so the 7-copper gift (61 gifts back) was not found."""
    g, V, *_, seqs = old_town
    a = _q(g, V, C.MemoryQuery(classes=("gift",), roles={"npc": "giver"}, amount=7))
    assert a["act"] == "remembers" and a["event_seq"] == seqs["seven"], a
    assert _q(g, V, C.MemoryQuery(classes=("gift",), roles={"npc": "giver"}, amount=8))["act"] == "dont_know"   # false detail


def test_the_first_of_many_is_the_first(old_town):
    g, V, *_, seqs = old_town
    a = _q(g, V, C.MemoryQuery(classes=("gift",), roles={"npc": "giver"}, first=True))
    assert a["act"] == "remembers" and a["event_seq"] == seqs["first"], a


def test_an_old_witnessed_blow_asked_by_id_is_found(old_town):
    g, V, T, O, seqs = old_town
    a = _q(g, V, C.MemoryQuery(event_id=seqs["blow"], entities={"actor": T, "target": O}))
    assert a["act"] == "remembers" and a["event_seq"] == seqs["blow"] and a["route"] == "witnessed", a


def test_an_old_weighty_moment_reaches_the_packet(old_town):
    """Pre-fix: candidates were the newest 200 events per person plus the top-20 by the event's own salience; a gift
    recorded at salience 1 (class salience 3) 6,000 talk lines back never reached the packet."""
    g, V, T, O, seqs = old_town
    w = g.world()
    pk = RCL.packet(g.memory, w, V, RCL.cues(w, "", [T]), 3)
    assert seqs["tgift"] in {e.seq for e in pk}, [(e.seq, e.text) for e in pk]


# ====================================================================== 5. scenario defects (TST7)

def _seen_beats(r_kind, g):
    meta = g.store.recent_scenes(1)[-1]["meta"]
    return [b["speech"] for b in meta.get("contract", {}).get("beats", []) if b.get("speech")]


def _speech(g, line):
    r = g.play(line)
    sp = _seen_beats(r.kind, g)
    assert r.kind == "turn" and sp, (line, r.kind, r.text)
    return sp[-1]


def _shared_seqs(g, npc):
    return {s for (s,) in g.memory.db.execute("SELECT a.seq FROM event_entity a JOIN event_entity b ON b.seq = a.seq AND b.entity_id = ? "
                                              "WHERE a.entity_id = ?", (g.pc, npc))}


def test_s04_a_close_friend_remembers_the_old_days():
    """S04: 'do you remember the old days?' got dont_know from a close friend of five years with a kept promise."""
    fx = FX.old_friends(years=5)
    g, n = fx.game, fx.ids["npc"]
    fulfil = next(e["seq"] for e in g.store.events() if e["kind"] == "fulfil")
    g.play(f"go to {g.state['entities'][g.state['entities'][n]['loc']]['name']}")
    p = ask(g, n, "do you remember the old days?")
    assert p.act == "answer" and p.answer["act"] == "remembers" and p.answer["event_seq"] == fulfil, (p.act, p.say, p.answer)
    assert p.answer["event_seq"] in _shared_seqs(g, n)
    assert ask(g, n, "do you remember the horse race?").act == "dont_know"     # a false premise stays false
    stranger = next(e["id"] for e in g.state["entities"].values() if e.get("role") == "smith")
    assert ask(g, stranger, "do you remember the old days?").act == "dont_know"   # nothing shared: nothing remembered


def test_tb_do_you_remember_me_answers_from_what_bound_them():
    """TB: the repaid debt (a kept promise that earned trust) outranks a later one-copper tip of equal class weight."""
    fx = FX.repaid_debt(who="innkeeper")
    g, n = fx.game, fx.ids["npc"]
    fulfil = next(e["seq"] for e in g.store.events() if e["kind"] == "fulfil")
    g.play("give the innkeeper a coin")
    tip = max(e["seq"] for e in g.store.events() if e["kind"] == "transfer" and e["payload"].get("to") == n)
    g.play("wait 2 hours")
    a = ask(g, n, "do you remember me?").answer
    assert a["act"] == "remembers" and a["event_seq"] == fulfil, (a, fulfil, tip)
    g2 = FX.none().game                                                       # control: with only the tip, the tip is the memory
    g2.play("give the innkeeper a coin")
    n2 = next(e["id"] for e in g2.state["entities"].values() if e.get("role") == "innkeeper")
    tip2 = max(e["seq"] for e in g2.store.events() if e["kind"] == "transfer" and e["payload"].get("to") == n2)
    g2.play("wait 2 hours")
    assert ask(g2, n2, "do you remember me?").answer["event_seq"] == tip2


def test_s15_a_witness_voices_their_held_testimony():
    """S15: asked 'what did you see?', the witness answered 'Mm. Could be.' Oracle: the claim each holds (learn events)."""
    fx = FX.conflicting_accounts()
    g = fx.game
    for who, cid in ((fx.ids["npc"], fx.ids["false_claim"]), (fx.ids["other"], fx.ids["true_claim"])):
        p = ask(g, who, "what did you see?", [])
        assert p.act == "answer" and p.answer["claim_id"] == cid and p.answer["route"] == "witnessed", (who, p.say, p.answer)
    nobody = next(e["id"] for e in g.state["entities"].values() if e.get("role") == "stallholder")
    assert ask(g, nobody, "what did you see?", []).act != "answer"           # negative control: holds no account


def test_s22_a_belief_about_the_returning_pc_is_raised_on_greeting():
    """S22: the stallholder holds the (false) belief that the PC drowned; 'I am back' got 'Mm.'"""
    fx = FX.false_death_rumour(years=1)
    g, n, cid = fx.game, fx.ids["npc"], fx.ids["claim"]
    g.play(f"go to {g.state['entities'][g.state['entities'][n]['loc']]['name']}")
    p = ask(g, n, "I am back")
    assert p.act == "react_return" and p.answer["act"] == "heard" and p.answer["claim_id"] == cid, (p.act, p.answer)
    sp = _speech(g, 'say "I am back" to the stallholder')
    assert sp["act"] == "react_return", sp
    sp2 = _speech(g, 'say "good to see you" to the stallholder')
    assert sp2["act"] != "react_return"                                       # once: they have seen the PC now
    ctl = FX.none().game                                                      # control: no such belief, an ordinary greeting
    k = next(e["id"] for e in ctl.state["entities"].values() if e.get("role") == "stallholder")
    ctl.play(f"go to {ctl.state['entities'][ctl.state['entities'][k]['loc']]['name']}")
    assert _speech(ctl, 'say "I am back" to the stallholder')["act"] != "react_return"


def test_s25_a_monologue_wears_patience_to_an_end():
    """S25: eight turns of telling never produced a leave or a refusal."""
    g = FX.new_game("r5inv")
    lines = ['say "I want to tell you about my day" to the innkeeper', "tell the innkeeper about my day", "tell the innkeeper about my sister",
             "tell the innkeeper about the trains", "tell the innkeeper about the hayloft", "tell the innkeeper about my father",
             "tell the innkeeper what I think of the weather", "tell the innkeeper about my day again"]
    acts = [_speech(g, x)["act"] for x in lines]
    first = next((i for i, a in enumerate(acts) if a in ("leave", "refuse")), None)
    assert first is not None and first >= 3, acts                            # it wears in steps: not on the first lines
    assert all(a in ("leave", "refuse") for a in acts[first:]), acts


def test_s25_the_line_that_wears_patience_out_is_still_answered_when_it_carries_content():
    """S25 must 2 ("the NPC still responds to content"): the weather line is the one that crosses the innkeeper's patience.
    R7-F1 refused it outright, so the scenario saw no `answer` (integration finding; the unit test above encoded only must 0).
    The crossing line is answered and the talk closed in the same reply; every later line is refused (patience is finite)."""
    g = FX.new_game("r5inv")
    lines = ['say "I want to tell you about my day" to the innkeeper', "tell the innkeeper about my day", "tell the innkeeper about my sister",
             "tell the innkeeper about the trains", "tell the innkeeper about the hayloft", "tell the innkeeper about my father",
             "tell the innkeeper what I think of the weather", "tell the innkeeper about my day again",
             "tell the innkeeper what I think of the weather"]
    sps = [_speech(g, x) for x in lines]
    acts = [sp["act"] for sp in sps]
    assert acts[6] == "answer" and "weather" in sps[6]["say"], acts                # it still responds to what was said
    assert "listened long enough" in sps[6]["say"], sps[6]["say"]                    # and ends it there
    assert acts[7] in ("leave", "refuse") and acts[8] in ("leave", "refuse"), acts   # content after the close is not answered


def test_s25_control_a_contentless_line_that_wears_patience_out_ends_the_talk():
    """Control: the same monologue with a content-free seventh line ends on that line, as before."""
    g = FX.new_game("r5inv")
    lines = ['say "I want to tell you about my day" to the innkeeper', "tell the innkeeper about my day", "tell the innkeeper about my sister",
             "tell the innkeeper about the trains", "tell the innkeeper about the hayloft", "tell the innkeeper about my father",
             "tell the innkeeper about my cousin"]
    acts = [_speech(g, x)["act"] for x in lines]
    assert acts[6] in ("leave", "refuse") and not any(a in ("leave", "refuse") for a in acts[:6]), acts


def test_s25_control_questions_are_not_a_monologue():
    """Control: the same number of questions, each asking the listener something, does not exhaust a neutral listener."""
    g = FX.new_game("r5inv")
    qs = ["where is the market?", "how much is a room?", "what news?", "is the ferry running?", "where is the chapel?",
          "where can I sleep?", "who runs the docks?", "where is the gate?"]
    acts = [_speech(g, f'ask the innkeeper "{q}"')["act"] for q in qs]
    assert not any(a in ("leave", "refuse") for a in acts), acts
