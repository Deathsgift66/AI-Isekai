"""Round 6 batch R6A: NPCs answer from what they know, remember and believe, not from word overlap.

PIPE-01/02/03/04/07, HUM-15, CRED-02, CNV-08/09/10/24/25, LIT-04/05, RV5-12. Every fixture is built from events through
the real projector (Game.play, or staged events applied by project.apply and committed as a turn, the /correct path);
oracles are read from the event history and state, not from the code under test.
"""
import re

import pytest

from runtime import turn, llm, narration as N, security as SEC, cost as COST, project, relationships as REL, recall as RCL
from runtime import speech as SP, portrait as POR, affect as AFF, region as R_
from runtime.tests.test_p01_narration import BRIEF, NOW

DAY = 1440


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def _module_patch():
    mp = pytest.MonkeyPatch()
    mp.setattr(SEC, "rate_ok", lambda *a, **k: True)
    mp.setattr(COST, "admit", lambda *a, **k: None)
    return mp


def mk(seed):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def role(g, r):
    return next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and e.get("role") == r)


def short(g, k):
    e = g.state["entities"][k]
    return e.get("short") or e["name"].split()[0]


def go_to(g, k):
    there = g.state["entities"][k]["loc"]
    if g.state["entities"][g.pc]["loc"] != there:
        g.play(f"go to {g.state['entities'][there]['name']}")


class Stager:
    """Events applied through project.apply and committed as one non-played turn (the /correct commit path)."""

    def __init__(self, g):
        self.g, self.staged, self.events, self.triples, self.cursor = g, g.state, [], [], g.state["clock"]

    def add(self, kind, payload, *, parts=(), changes=(), summary="", vis="local", loc=None, salience=1, minutes=0, at=None, causes=None):
        g = self.g
        t0 = self.cursor if at is None else at
        seq = self.staged["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": g.store.last_turn() + 1, "t_start": t0, "t_end": t0 + minutes, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
             **project.stamp(), "recorded_at": g.now_fn(), "summary": summary[:160], "salience": salience, "payload": payload}
        if loc:
            e["location_id"] = loc
        if causes:
            e["causes"] = causes
        after = project.apply(self.staged, e)
        self.triples.append((self.staged, after, e))
        self.staged = after
        self.events.append(e)
        self.cursor = max(self.cursor, e["t_end"])
        return e

    def code(self):
        return self.staged["events"][-1]["code"]

    def bonds(self, evs):
        """Relationship changes the engine derives from these events (REL.bond_triggers, as Game.bond), with real causes."""
        for a, b, axis, delta, cause in REL.bond_triggers(self.staged, evs, self.g.pc):
            if REL.capped(self.staged, a, b, axis, delta, self.staged["clock"]):
                continue
            code = next(x["code"] for x in reversed(self.staged["events"]) if x["seq"] == cause)
            self.add("relate", {"a": a, "b": b, "axis": axis, "delta": delta, "reason_code": code}, parts=[(a, "actor"), (b, "target")],
                     summary=f"{axis} shifts", vis="private", causes=[code])

    def commit(self):
        g = self.g
        if not self.events:
            return
        g.store.commit_turn(request_id=None, turn=g.store.last_turn() + 1, base_seq=g.state["seq"], events=self.events, scene_text="",
                            segments=[], scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
        g.memory.after_commit(self.triples)
        g.state = self.staged
        self.events, self.triples = [], []


def say(st, speaker, listener, text, act="statement", topic="", claims=(), salience=1, introduce=False, at=None):
    p = {"speaker": speaker, "listener": listener, "text": text, "act": act, "topic": topic, "claims": list(claims)}
    if introduce:
        p["introduce"] = True
    return st.add("utterance", p, parts=[(speaker, "actor"), (listener, "target")], summary="speaks",
                  loc=st.staged["entities"][speaker].get("loc"), salience=salience, minutes=1, at=at)


def wait_days(st, days):
    return st.add("time_pass", {"reason": "staged absence"}, parts=[(st.g.pc, "actor")], minutes=int(days * DAY), vis="private")


def next_claim(state, k=0):
    return f"CLM-{1 + k + max([int(c.split('-')[1]) for c in state.get('claims', {})] or [0]):06d}"


def next_item(state):
    return f"OI-{1 + max([int(x.split('-')[1]) for x in state['open_items']] or [0]):06d}"


def plan(g, k, text):
    """The speech plan as the talk resolver builds it (world, conversation history, recall wired in)."""
    w = g.world()
    return SP.plan(w, k, text, None, g.store.last_turn() + 1, g.history(k))


def last_speech(g):
    return g.store.get_meta("last_contract")["contract"]["beats"][0].get("speech") or {}


def ask(g, k, text):
    go_to(g, k)
    g.play(f'say "{text}" to {short(g, k)}')
    return last_speech(g)


def copper(g, k):
    return g.state["entities"][k].get("inventory", {}).get("copper", 0)


# ---------------------------------------------------------------- fixtures

def _widow(seed, years):
    """F1/F1b: the innkeeper's husband, a weaver, dies (she witnessed it); optionally ten years pass."""
    g = mk(seed)
    wd = role(g, "innkeeper")
    loc = g.state["entities"][wd]["loc"]
    st = Stager(g)
    h = f"NPC-{1 + max(int(i.split('-')[1]) for i in g.state['entities'] if i.startswith('NPC-')):06d}"
    st.add("create_entity", {"entity": {"id": h, "type": "npc", "name": "Orrin Womere", "short": "Orrin", "pronoun": "he", "role": "weaver",
                                        "status": "alive", "hp": 6, "loc": loc, "home_loc": loc, "tier": "named", "inventory": {"copper": 3}}},
           summary="Orrin Womere exists")
    old = g.state["entities"][wd].get("partner")           # D5: a seeded spouse is unpaired first; this fixture's widow is Orrin's
    if old:
        st.add("life", {"entity": old, "step": "wed"}, changes=[(old, "partner", "set", wd, None)], parts=[(old, "actor")], summary="parted")
        st.add("life", {"entity": wd, "step": "wed"}, changes=[(wd, "partner", "set", old, None)], parts=[(wd, "actor")], summary="parted")
    st.add("life", {"entity": wd, "step": "wed"}, changes=[(wd, "partner", "set", None, h)], parts=[(wd, "actor"), (h, "target")], summary="a wedding")
    st.add("life", {"entity": h, "step": "wed"}, changes=[(h, "partner", "set", None, wd)], parts=[(h, "actor"), (wd, "target")], summary="a wedding")
    code = st.code()
    for a, b in ((wd, h), (h, wd)):
        for ax in ("affection", "trust"):
            st.add("relate", {"a": a, "b": b, "axis": ax, "delta": 3, "reason_code": code}, parts=[(a, "actor"), (b, "target")],
                   vis="private", causes=[code])
    c = next_claim(st.staged)
    st.add("claim", {"id": c, "statement": "Orrin Womere died of the lung fever in the dead of winter", "truth": "true",
                     "sensitivity": "public", "about": h, "kind": "loss", "deed": "death"}, summary="how Orrin died")
    st.add("learn", {"entity": wd, "claim_id": c, "route": "witnessed"}, parts=[(wd, "actor")], vis="private")
    st.add("status_change", {"entity": h, "from": "alive", "to": "dead"}, parts=[(h, "target")], changes=[(h, "status", "set", "alive", "dead")],
           summary="Orrin Womere dies")
    st.add("life", {"entity": h, "step": "death"}, parts=[(h, "actor")], changes=[(wd, "partner", "set", h, None), (wd, "widow_of", "set", None, h)],
           summary="Orrin's widow")
    st.commit()
    if years:
        st = Stager(g)
        wait_days(st, years * 365)
        st.commit()
    return g, wd, h, c


@pytest.fixture(scope="module")
def widow():
    mp = _module_patch()
    yield _widow("r6w", 0)
    mp.undo()


@pytest.fixture(scope="module")
def widow10():
    mp = _module_patch()
    yield _widow("r6w", 10)
    mp.undo()


def _befriend(g, k, days):
    nm = short(g, k)
    go_to(g, k)
    g.play(f'say "hello" to {nm}')
    for _ in range(days):
        go_to(g, k)
        g.play(f"give 2 copper to {nm}")
        g.play(f'say "thank you, friend" to {nm}')
        g.play("wait a day")


def _betrayal():
    """PIPE S1: a friend promises to keep the PC's debt quiet, tells the guild clerk, breaks the promise; talk spreads.
    No engine path lets an NPC betray the PC (PIPE-03, DESIGN), so the betrayal is staged through the projector."""
    g = mk("r6b")
    k, clerk = role(g, "stallholder"), role(g, "guild clerk")
    _befriend(g, k, 3)
    go_to(g, k)
    pcname = g.state["entities"][g.pc]["name"]
    st = Stager(g)
    cid = next_claim(g.state)
    st.add("claim", {"id": cid, "statement": f"{pcname} owes the guild forty silver and cannot pay", "truth": "true", "sensitivity": "local",
                     "about": g.pc, "kind": "incident", "deed": "default"}, summary="word of the debt", vis="public")
    st.add("learn", {"entity": k, "claim_id": cid, "route": "witnessed"}, parts=[(k, "actor")], vis="private")
    oid = next_item(st.staged)
    st.add("promise", {"id": oid, "holder": k, "counterparty": g.pc, "wording": "Keeps quiet about the debt to the guild."},
           parts=[(k, "actor"), (g.pc, "target")], summary="an obligation is made", salience=2)
    tell = st.add("tell", {"speaker": k, "listener": clerk, "claim_id": cid, "stance_asserted": "true"}, parts=[(k, "actor"), (clerk, "target")],
                  summary=f"{g.state['entities'][k]['name']} tells {g.state['entities'][clerk]['name']} about the PC's debt",
                  vis="private", loc=g.state["entities"][clerk]["loc"], salience=3, minutes=5)
    st.add("break_promise", {"item_id": oid, "note": "told the guild clerk"}, parts=[(k, "actor"), (g.pc, "target")],
           summary="a promise goes unkept", vis="private", salience=3)
    st.commit()
    return g, k, clerk, cid, oid, tell


@pytest.fixture(scope="module")
def betrayal():
    mp = _module_patch()
    yield _betrayal()
    mp.undo()


def _loan(seed="r6l", repaid=False):
    """An NPC lends the PC 5 copper against a promise to repay in a week (the event pair psychology.decide makes);
    the PC never repays, and the engine breaks the promise when it falls due (consequence.overdue, real play).
    With `repaid`, a friend instead borrows 6 copper from the PC and quietly pays it back (PIPE S2)."""
    g = mk(seed)
    k = role(g, "gate warden" if repaid else "stallholder")
    _befriend(g, k, 2)
    go_to(g, k)
    st = Stager(g)
    oid = next_item(g.state)
    pc, loc, pcname, nm = g.pc, g.state["entities"][k]["loc"], g.state["entities"][g.pc]["name"], g.state["entities"][k]["name"]
    if not repaid:
        st.add("transfer", {"from": k, "to": pc, "itype": "copper", "qty": 5, "for": "loan"},
               changes=[(k, "inventory.copper", "inc", copper(g, k), copper(g, k) - 5), (pc, "inventory.copper", "inc", copper(g, pc), copper(g, pc) + 5)],
               parts=[(k, "actor"), (pc, "target")], summary=f"{nm} lends 5 copper to {pcname}", loc=loc, salience=2)
        st.add("promise", {"id": oid, "holder": pc, "counterparty": k, "wording": f"Repay 5 copper to {nm}.", "due_t": st.cursor + 7 * DAY},
               parts=[(pc, "actor"), (k, "target")], summary="an obligation is made", salience=2, loc=loc)
        st.commit()
        for _ in range(3):
            g.play("wait 4 days")
        assert g.state["open_items"][oid]["status"] == "broken"
        return g, k, oid
    st.add("transfer", {"from": pc, "to": k, "itype": "copper", "qty": 6, "for": "loan"},
           changes=[(pc, "inventory.copper", "inc", copper(g, pc), copper(g, pc) - 6), (k, "inventory.copper", "inc", copper(g, k), copper(g, k) + 6)],
           parts=[(pc, "actor"), (k, "target")], summary=f"{pcname} lends 6 copper to {nm}", vis="private", loc=loc, salience=2)
    st.add("promise", {"id": oid, "holder": k, "counterparty": pc, "wording": f"Repay 6 copper to {pcname}.", "due_t": st.cursor + 30 * DAY},
           parts=[(k, "actor"), (pc, "target")], summary="an obligation is made", salience=2, loc=loc)
    st.commit()
    g.play("wait 10 days")
    st = Stager(g)
    e = st.add("transfer", {"from": k, "to": pc, "itype": "copper", "qty": 6},
               changes=[(k, "inventory.copper", "inc", copper(g, k), copper(g, k) - 6), (pc, "inventory.copper", "inc", copper(g, pc), copper(g, pc) + 6)],
               parts=[(k, "actor"), (pc, "target")], summary=f"{nm} quietly repays the 6 copper", vis="private",
               loc=g.state["entities"][pc]["loc"], salience=2)
    f = st.add("fulfil", {"item_id": oid}, parts=[(k, "actor"), (pc, "target")], summary="a promise is kept", vis="private", salience=2)
    st.bonds([e, f])
    st.commit()
    return g, k, oid


@pytest.fixture(scope="module")
def loan():
    mp = _module_patch()
    yield _loan()
    mp.undo()


@pytest.fixture(scope="module")
def repaid():
    mp = _module_patch()
    yield _loan("r6r", repaid=True)
    mp.undo()


def _rumour():
    """CNV Scenario B: a false report that the stallholder died of the fever reaches the innkeeper (and the scribe)."""
    g = mk("r6d")
    inn = role(g, "innkeeper")
    ents, here = g.state["entities"], g.state["entities"][inn]["loc"]
    away = [k for k, e in sorted(ents.items()) if e.get("type") == "npc" and k != inn and e.get("loc") != here and e.get("tier") != "extra"]
    sub, scr = away[0], next(k for k in away[1:] if ents[k]["loc"] != ents[away[0]]["loc"])
    st = Stager(g)
    cid = next_claim(g.state)
    nm = g.state["entities"][sub]["name"]
    st.add("claim", {"id": cid, "statement": f"{nm} died of the fever at the market", "truth": "false", "sensitivity": "public",
                     "kind": "loss", "deed": "death", "about": sub}, vis="public", summary="a report of a death")
    for who in (inn, scr):
        st.add("learn", {"entity": who, "claim_id": cid, "route": "rumor", "confidence": 0.7}, parts=[(who, "actor")], vis="private")
    st.commit()
    return g, inn, sub, scr, cid


# ---------------------------------------------------------------- PIPE-01 / HUM-15: memory answers by event

@pytest.mark.parametrize("q", ["do you remember the money you lent me?", "remember when I borrowed coin from you?",
                               "do you remember the loan?"])
def test_pipe01_unpaid_loan_is_remembered_by_event(loan, q):
    g, k, oid = loan
    wording = g.state["open_items"][oid]["wording"].rstrip(".")           # oracle: the promise the PC broke
    p = plan(g, k, q)
    assert p.act == "answer", (q, p.act, p.say)
    assert wording.split(" to ")[0] in p.say, p.say
    assert p.remembers and wording.split(" to ")[0] in p.remembers[0]    # the plan's answer and its first memory are one event


def test_pipe01_false_premise_still_finds_nothing(loan):
    g, k, _ = loan
    for q in ("do you remember when I saved your life?", "do you remember my sister's wedding?"):
        p = plan(g, k, q)
        assert p.act == "dont_know" and "does not remember" in p.say, (q, p.say)


def test_pipe01_present_questions_do_not_turn_into_memories(loan):
    """Neighbouring behaviour: a question about now that only shares a cue word with the past ('copper', 'give') is
    not answered with a memory; price and subject questions keep their own answers."""
    g, k, _ = loan
    for q in ("what would you give me for this?", "is copper scarce these days?"):
        p = plan(g, k, q)
        assert not p.say.startswith("remembers:"), (q, p.say)
    assert not plan(g, k, "how have you been?").say.startswith("remembers:")   # its act is R6B's willingness to decide
    assert not plan(g, k, "anything new in town?").say.startswith("remembers:")


@pytest.mark.parametrize("q", ["do you remember borrowing from me?", "did you pay me back?"])
def test_pipe01_friend_who_repaid_remembers_it(repaid, q):
    g, k, oid = repaid
    p = plan(g, k, q)
    assert p.act == "answer", (q, p.act, p.say)
    assert "Repay 6 copper" in p.say or "repays the 6 copper" in p.say, p.say


@pytest.fixture(scope="module")
def story():
    mp = _module_patch()
    g = mk("r6h")
    k = role(g, "innkeeper")
    g.play(f'say "hello" to {short(g, k)}')
    g.play(f'say "I lost my brother Corwin to the fever last winter" to {short(g, k)}')
    for _ in range(3):
        g.play(f'say "nice weather" to {short(g, k)}')
    g.play("rest for 2 hours")
    yield g, k
    mp.undo()


@pytest.mark.parametrize("q", ["do you remember my brother?", "do you remember my brother's name?", "remember what I said about the fevers?",
                               "did I tell you about my brother Corwin?", "what did I tell you about my family?"])
def test_hum15_stemmed_memory_and_did_i_tell_you(story, q):
    g, k = story
    p = plan(g, k, q)
    assert p.act == "answer" and "Corwin" in p.say, (q, p.act, p.say)


def test_hum15_did_i_tell_you_is_a_memory_question_and_false_premise_holds(story):
    g, k = story
    for q in ("did I tell you about my brother?", "have I told you about the fever?", "what did I tell you about it?"):
        assert SP.classify(q) == "ask_memory", q
    p = plan(g, k, "did I tell you about my sister?")
    assert p.act == "dont_know", p.say                                    # a sister was never mentioned
    assert SP.classify("what did I ask first?") == "question" and SP.topics("what did I ask first?", g.world(), g.state["entities"][k])[0]["id"] == "subj:recap_first"


def test_hum15_recall_cues_are_stems(story):
    g, _ = story
    c = RCL.cues(g.world(), "do you remember my brother's fevers?", [g.pc])
    assert "brother" in c["words"] and "fever" in c["words"]
    assert RCL.stem("borrowing") == "borrow" and RCL.stem("kiss") == "kiss" and RCL.stem("news") == "news"


# ---------------------------------------------------------------- PIPE-02 / PIPE-03: the NPC's own side of a betrayal

def test_pipe03_portrait_reads_what_the_npc_did(betrayal):
    g, k, clerk, cid, oid, tell = betrayal
    wr = POR.wronged(g.state, k, g.pc)
    kinds = {x["kind"] for x in wr}
    assert kinds == {"broke_word", "told"}
    assert any(x["kind"] == "told" and x["to"] == clerk and x["seq"] == tell["seq"] for x in wr)
    d = POR.describe(g.state, k, g.pc, g.memory.db, g.region)
    assert "hides a guilty secret" in d["text"]       # RF1 RV6-13: a telling the PC never saw is the NPC's hidden side, not a stated fact
    assert POR.wronged(g.state, clerk, g.pc) == []                        # the listener did nothing to the PC


def test_pipe02_forgiving_a_betrayer_is_about_their_wrong(betrayal):
    g, k, *_ = betrayal
    p = plan(g, k, "I forgive you")
    assert p.act == "receive_forgiveness"
    assert "was not holding anything" not in p.say and "nothing to forgive" not in p.say, p.say
    assert p.say in (SP.SR["wronged"]["forgive_honest"], SP.SR["wronged"]["forgive_proud"])


def test_pipe02_forgiving_someone_who_did_nothing(repaid):
    g, k, _ = repaid
    p = plan(g, k, "I forgive you")
    assert p.act == "receive_forgiveness" and "nothing to forgive" in p.say, p.say


@pytest.mark.parametrize("liar", [True, False], ids=["a_liar", "an_honest_one"])
@pytest.mark.parametrize("q", ["did you tell anyone about my debt to the guild?", "do you remember telling the clerk about my debt?"])
def test_pipe01_did_you_tell_anyone_answers_from_the_telling(betrayal, q, liar, monkeypatch):
    # R7-F2: the clerk happens to be a liar in this world, so the honest branch (the final assertion) never ran. `will_lie` is pinned
    # both ways, so each parametrisation exercises exactly one branch and both are always exercised.
    from runtime import personality as PER, social as SOC
    monkeypatch.setattr(SOC, "will_lie", lambda npc, traits, *a, **k: liar)
    g, k, clerk, cid, oid, tell = betrayal
    assert not any(t["kind"] == "secret" for t in SP.topics(q, g.world(), g.state["entities"][k]))   # "my debt" is the PC's, not a probe
    p = plan(g, k, q)
    assert p.act in ("answer", "deny"), (p.act, p.say)
    if liar:                                                              # a lie, marked as one, about the claim they told
        assert p.act == "deny" and p.denied == [cid] and "this is a lie" in p.voice
    else:
        assert p.act == "answer" and "debt" in p.say and "owns to it" in p.say


# ---------------------------------------------------------------- PIPE-04: an NPC recalls its own lie and apology

@pytest.fixture(scope="module")
def lied():
    mp = _module_patch()
    g, k, clerk, cid, oid, tell = _betrayal()
    st = Stager(g)
    say(st, k, g.pc, "I never said a word to anyone. Not a word.", act="deny", topic=cid, salience=2)
    say(st, k, g.pc, "It was me. I told the clerk about the silver, and I am sorry.", act="apology", salience=3)
    for i in range(7):                                                     # seven exchanges of small talk follow
        say(st, g.pc, k, f"Fine weather for the season, number {i}.", act="small_talk")
        say(st, k, g.pc, "Mm. Could be.", act="small_talk")
    wait_days(st, 2)
    st.commit()
    yield g, k
    mp.undo()


def test_pipe04_the_npc_recalls_its_own_lie(lied):
    g, k = lied
    p = plan(g, k, "did you lie to me about keeping quiet?")
    assert p.act != "dont_know", p.say
    assert any("I never said a word" in m for m in p.remembers), p.remembers
    pk = RCL.packet(g.memory, g.world(), k, RCL.cues(g.world(), "do you remember lying to me?", [g.pc]), 4)
    own = [e for e in pk if e.kind == "utterance" and e.who[:1] == (k,)]
    assert own and all(e.act in ("deny", "apology") for e in own)          # its own small talk is still not a memory of the PC
    label = f"The {g.state['entities'][k]['role']}"                         # its name is unmet: masked to its role
    assert all(e.text.startswith(f"{label} said") for e in own), [e.text for e in own]   # NPC-02 holds: its words, not the PC's


def test_pipe04_the_npc_recalls_its_own_apology(lied):
    g, k = lied
    p = plan(g, k, "do you remember apologising to me?")
    assert p.act == "answer" and "I am sorry" in p.say, p.say


# ---------------------------------------------------------------- PIPE-07: traced memories stay reachable

def test_pipe07_traced_gift_memory_survives_months_of_chatter():
    g = mk("r6t")
    k = role(g, "innkeeper")
    for _ in range(3):
        g.play(f"give 3 copper to {short(g, k)}")
        g.play("wait a day")
    traces = [t["cause"] for t in g.state.get("traces", {}).get(k, []) if t.get("target") == g.pc]
    assert traces, "gifts leave an emotional trace (affect.appraise)"
    st = Stager(g)
    for d in range(150):                                                   # 150 days of daily chatter between them
        say(st, g.pc, k, f"Another day, another loaf, day {d}.", act="small_talk", at=st.cursor + DAY)
        say(st, k, g.pc, "Mm. Could be.", act="small_talk")
    st.commit()
    w = g.world()
    pk = RCL.packet(g.memory, w, k, RCL.cues(w, "do you remember me?", [g.pc]), 4)
    assert set(traces) & {e.seq for e in pk}, [e.text for e in pk]
    assert plan(g, k, "do you remember me?").act == "answer"


# ---------------------------------------------------------------- CRED-02 / PIPE-13: the widow and her husband

@pytest.mark.parametrize("q", ["tell me about your husband", "what was your husband like?", "do you still think of your late husband?"])
def test_cred02_widow_answers_about_her_husband(widow, q):
    g, wd, h, c = widow
    p = plan(g, wd, q)
    assert p.act == "answer", (q, p.act, p.say)
    assert "late husband" in p.say and "lung fever" in p.say, p.say
    assert "Orrin" not in p.say                                           # LIT-04: the PC never met him: "the weaver"


def test_cred02_widow_ten_years_on_still_knows(widow10):
    g, wd, h, c = widow10
    assert AFF.felt(g.state, wd, g.state["clock"], h) == []                # the grief has faded; the marriage has not
    p = plan(g, wd, "tell me about your husband")
    assert p.act == "answer" and "late husband" in p.say and "never had cause" not in p.say, p.say


def test_cred02_relation_words_without_kin_and_for_the_pc(widow):
    g, wd, h, c = widow
    p = plan(g, wd, "tell me about your son")
    assert p.act == "answer" and "no son" in p.say, p.say                 # she has none on record
    assert not any(t["id"] == h for t in SP.topics("I miss my husband", g.world(), g.state["entities"][wd]))   # the PC's kin is not hers
    other = role(g, "stallholder")
    assert not any(t["id"] == h for t in SP.topics("tell me about your husband", g.world(), g.state["entities"][other]))


# ---------------------------------------------------------------- CNV-24 / CNV-25: belief, not canon; revision on sight

@pytest.mark.parametrize("q", ["Is {n} dead?", "Where can I find {n}?", "What happened to {n}?"])
def test_cnv24_npc_answers_from_its_belief_not_canon(q):
    g, inn, sub, scr, cid = _rumour()
    n = g.state["entities"][sub]["name"]
    p = plan(g, inn, q.format(n=n))
    assert g.state["entities"][sub].get("status", "alive") == "alive"    # canon: he is alive
    assert p.act == "answer" and "died of the fever" in p.say and "usually at" not in p.say, p.say
    assert "cannot swear" in p.say                                       # a rumour at 0.7 is told as one
    other = next(x for x, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and x not in (inn, sub, scr)
                 and e.get("tier") != "extra")                            # someone who never heard it answers from what is so
    assert project._holds(g.state, other, cid) is None
    q2 = plan(g, other, f"Where can I find {n}?")
    assert "died" not in q2.say


def test_cnv25_seeing_the_dead_man_alive_revises_the_belief():
    g, inn, sub, scr, cid = _rumour()
    here = g.state["entities"][inn]["loc"]
    go_to(g, inn)
    st = Stager(g)
    frm = g.state["entities"][sub]["loc"]
    st.add("move", {"entity": sub, "from": frm, "to": here}, parts=[(sub, "actor")], changes=[(sub, "loc", "set", frm, here)], loc=here)
    st.commit()
    assert project._holds(g.state, inn, cid) is not None
    g.play(f'say "good morning" to {short(g, inn)}')
    st_ = g.state                                                         # he was here as the PC spoke: seen
    assert project._holds(st_, inn, cid) is None                          # the false report is retired for the witness ...
    new = [b for b in st_["beliefs"] if b["holder_id"] == inn and b["valid_to"] is None and st_["claims"][b["claim_id"]].get("about") == sub]
    assert new and new[0]["source_kind"] == "witnessed" and st_["claims"][new[0]["claim_id"]]["truth"] == "true"
    assert st_["claims"][new[0]["claim_id"]]["derived_from"] == cid
    assert project._holds(st_, scr, cid) is not None or st_["entities"][scr]["loc"] == st_["entities"][sub]["loc"]   # not for someone elsewhere
    assert st_["claims"][cid]["truth"] == "false" and st_["entities"][sub].get("status", "alive") == "alive"         # canon untouched
    assert project.replay(list(g.store.events()))["beliefs"] == st_["beliefs"]                                       # replays as played
    p = plan(g, inn, f"Is {g.state['entities'][sub]['name']} dead?")
    assert "died of the fever" not in p.say, p.say


def test_cnv25_the_pc_who_met_him_also_knows_better_and_a_stranger_does_not():
    g, inn, sub, scr, cid = _rumour()
    here = g.state["entities"][inn]["loc"]
    go_to(g, inn)
    st = Stager(g)
    say(st, sub, g.pc, "Name's who I am.", act="introduce", introduce=True)
    st.add("learn", {"entity": g.pc, "claim_id": cid, "route": "rumor", "confidence": 0.5}, parts=[(g.pc, "actor")], vis="private")
    frm = g.state["entities"][sub]["loc"]
    st.add("move", {"entity": sub, "from": frm, "to": here}, parts=[(sub, "actor")], changes=[(sub, "loc", "set", frm, here)], loc=here)
    st.commit()
    g._triples = []
    staged, events = g.witness_alive(g.state, [], g.store.last_turn() + 1)
    learners = {e["payload"]["entity"] for e in events if e["kind"] == "learn"}
    assert {g.pc, inn} <= learners
    assert scr not in learners                                            # the scribe is not here
    assert sum(1 for e in events if e["kind"] == "claim") == 1            # one sighting, learned by each witness
    # a PC who never met him cannot recognise him
    g2, inn2, sub2, _, cid2 = _rumour()
    st = Stager(g2)
    st.add("learn", {"entity": g2.pc, "claim_id": cid2, "route": "rumor", "confidence": 0.5}, parts=[(g2.pc, "actor")], vis="private")
    here2 = g2.state["entities"][g2.pc]["loc"]
    frm = g2.state["entities"][sub2]["loc"]
    st.add("move", {"entity": sub2, "from": frm, "to": here2}, parts=[(sub2, "actor")], changes=[(sub2, "loc", "set", frm, here2)], loc=here2)
    st.commit()
    g2._triples = []
    _, events2 = g2.witness_alive(g2.state, [], g2.store.last_turn() + 1)
    assert g2.pc not in {e["payload"]["entity"] for e in events2 if e["kind"] == "learn"}


# ---------------------------------------------------------------- CNV-08 / PIPE-05: a conversation is a time and place

def test_cnv08_first_question_of_a_long_conversation():
    g = mk("r6c")
    k = role(g, "innkeeper")
    nm = short(g, k)
    first = "What do you know about the river road?"
    g.play(f'say "{first}" to {nm}')
    for q in ("How much is ale?", "How much is bread?", "Anything new in town?", "How have you been?", "What do you want?",
              "Nice weather today.", "How much is a meal?", "Who has the say here?", "Is it going to rain?", "Fine evening."):
        g.play(f'say "{q}" to {nm}')
    assert len([h for h in g.history(k) if h["speaker"] == g.pc]) == 11   # the whole talk, not the last 8 lines
    sp = ask(g, k, "What did I ask first?")
    assert sp["act"] == "answer" and "river road" in sp["say"], sp


def test_pipe05_years_old_lines_are_not_this_conversation(betrayal):
    g, k, *_ = betrayal
    st = Stager(g)
    say(st, g.pc, k, "Promise me you will keep quiet.", act="request")
    say(st, k, g.pc, "Not a word, I swear it.", act="small_talk")
    wait_days(st, 3 * 365)
    st.commit()
    go_to(g, k)
    assert g.history(k) == []                                             # three years on, nothing is "this conversation"
    sp = ask(g, k, "hello, old friend")
    assert not any("Not a word" in r for r in sp.get("recent", [])), sp.get("recent")
    assert [h["text"] for h in g.history(k) if h["speaker"] == g.pc] == ["hello, old friend"]
    # a talk resumed after a short pause is still one conversation; after moving elsewhere it is not
    rows = [{"speaker": "A", "t": 100, "loc": "L1"}, {"speaker": "B", "t": 110, "loc": "L1"}, {"speaker": "A", "t": 200, "loc": "L1"}]
    assert len(SP.conversation(rows, 210, "L1")) == 3
    assert SP.conversation(rows, 210, "L2") == []
    assert len(SP.conversation(rows, 200 + SP.SR["conversation"]["gap_minutes"] + 1, "L1")) == 0


def test_cnv08_argument_twenty_exchanges_ago_is_remembered():
    g = mk("r6g")
    k = role(g, "stallholder")
    go_to(g, k)
    nm = short(g, k)
    for _ in range(3):
        g.play(f'say "you are a cheating, lying fool" to {nm}')
    st = Stager(g)
    for i in range(20):
        say(st, g.pc, k, f"Fine weather for it, number {i}.", act="small_talk", at=st.cursor + 30)
        say(st, k, g.pc, "Mm. Could be.", act="small_talk")
    st.commit()
    p = plan(g, k, "do you remember I argued with you?")
    assert p.act == "answer" and "fool" in p.say, p.say


# ---------------------------------------------------------------- CNV-09: entity topics keyed by question kind

def test_cnv09_different_questions_about_one_person_do_not_end_the_talk():
    g = mk("r6q")
    k, other = role(g, "innkeeper"), role(g, "stallholder")
    n = g.state["entities"][other]["name"]
    acts = []
    for q in (f"Tell me about {n}.", f"Where does {n} live?", f"Is {n} honest?"):
        acts.append(ask(g, k, q)["act"])
    assert "leave" not in acts and "refuse" not in acts, acts


def test_cnv09_the_same_question_with_talk_between_still_loops():
    g = mk("r6q2")
    k, other = role(g, "innkeeper"), role(g, "stallholder")
    n = g.state["entities"][other]["name"]
    acts = []
    for q in (f"Where does {n} live?", "How much is bread?", f"Where does {n} live?", "How much is ale?", f"Where does {n} live?"):
        acts.append(ask(g, k, q)["act"])
    assert acts[-1] in ("leave", "refuse"), acts
    assert "leave" not in acts[:-1] and "refuse" not in acts[:-1], acts
    assert SP.topic_key({"kind": "npc", "id": other}, "where does she live?") != SP.topic_key({"kind": "npc", "id": other}, "is she honest?")


# ---------------------------------------------------------------- CNV-10: three referents, pronoun by gender

def _hist(g, k, *topics):
    t = g.state["clock"]
    return [{"speaker": k, "act": "answer", "topic": x, "text": "x", "t": t, "claims": []} for x in topics]


def test_cnv10_pronoun_finds_the_person_past_a_price_question():
    g = mk("r6p")
    k = role(g, "innkeeper")
    ents = g.state["entities"]
    he = next(i for i, e in sorted(ents.items()) if e.get("type") == "npc" and e.get("pronoun") == "he" and i != k)
    she = next((i for i, e in sorted(ents.items()) if e.get("type") == "npc" and e.get("pronoun") == "she" and i != k), None)
    w, npc = g.world(), ents[k]
    hist = _hist(g, k, f"{he}#about", "bread#price")
    assert [t["id"] for t in SP.topics("Is he honest?", w, npc, hist)] == [he]
    assert [t["id"] for t in SP.topics("Where does that man live?", w, npc, hist)] == [he]
    assert SP.topics("Is she honest?", w, npc, hist) == []               # a woman's pronoun does not point at him
    if she:
        hist2 = _hist(g, k, f"{she}#about", f"{he}#where", "bread#price")
        assert [t["id"] for t in SP.topics("Is she honest?", w, npc, hist2)] == [she]
        assert [t["id"] for t in SP.topics("Is he honest?", w, npc, hist2)] == [he]
    assert [t["id"] for t in SP.topics("and the ale?", w, npc, _hist(g, k, "ale#price"))] == ["ale"]


# ---------------------------------------------------------------- LIT-04 / LIT-05: the plan's own words

def test_lit04_unmet_names_are_masked_in_the_say(widow):
    g, wd, h, c = widow
    p = plan(g, wd, "tell me about your husband")
    assert "Orrin" not in p.say and "the weaver" in p.say
    p2 = plan(g, wd, "is Orrin Womere dead?")                             # a name the player said is theirs to hear
    assert "Orrin" in p2.say, p2.say


def test_lit04_a_revealed_secret_does_not_carry_the_unmet_speakers_name():
    g = mk("r6s")
    ents = g.state["entities"]
    by_loc = {}
    for i, e in ents.items():
        if e.get("type") == "npc":
            by_loc.setdefault(e.get("loc"), []).append(i)
    k = next(v[0] for loc, v in sorted(by_loc.items()) if len(v) == 1 and ents[v[0]].get("tier") != "extra")
    go_to(g, k)
    assert len(g.world().present()) == 1                                 # alone with the PC: not a public place
    st = Stager(g)
    nm = ents[k]["name"]
    # RF1b: the trust is earned by a promise kept, not by a gift (gifts no longer buy a confidence)
    st.add("promise", {"id": "OI-008811", "holder": g.pc, "counterparty": k, "wording": "Carry the dues ledger to the hall."},
           parts=[(g.pc, "actor"), (k, "target")], summary="an obligation is made")
    st.commit()
    g.play("wait 24 hours")                                              # R7 BEH7-02: a promise kept at once earns nothing; this one was held a day
    st.staged, st.cursor = g.state, g.state["clock"]
    st.add("fulfil", {"item_id": "OI-008811"}, parts=[(g.pc, "actor"), (k, "target")], summary="a promise is kept", salience=2)
    code = st.code()
    for ax in ("trust", "affection"):                                    # earned trust and a warm bond: the secret gate (R6B HUM-04)
        st.add("relate", {"a": k, "b": g.pc, "axis": ax, "delta": 3, "reason_code": code}, parts=[(k, "actor"), (g.pc, "target")],
               vis="private", causes=[code])
    cid = next_claim(st.staged)
    st.add("claim", {"id": cid, "statement": f"{nm} skims coin from the guild dues every month", "truth": "true", "sensitivity": "secret",
                     "about": k, "kind": "secret"}, vis="private")
    st.add("learn", {"entity": k, "claim_id": cid, "route": "witnessed"}, parts=[(k, "actor")], vis="private")
    st.commit()
    assert k not in g.state.get("names_known", {}).get(g.pc, [])
    p = plan(g, k, "do you skim coin from the guild dues?")
    assert p.act == "reveal" and "skims coin" in p.say, (p.act, p.say)
    assert nm not in p.say and nm.split()[0] not in p.say and f"the {ents[k]['role']}" in p.say.lower(), p.say
    assert nm not in SP.plan_line(p.to_dict())                           # the line shipped when a model line breaks the plan


def test_lit04_rumour_names_masked_but_not_the_one_asked_about():
    g, inn, sub, scr, cid = _rumour()
    n = g.state["entities"][sub]["name"]
    p = plan(g, inn, f"What happened to {n}?")
    assert n in p.say                                                     # the player named him
    p2 = plan(g, inn, "Anything new in town?")
    assert n not in p2.say and n.split()[0] not in p2.say, p2.say         # the player did not


@pytest.mark.parametrize("q", ["what are you afraid of?", "are you scared of anything?", "what frightens you?"])
def test_fear_question_is_about_fears_not_the_secret(q):
    """Integration with R6C's secret scorer: a secret of the 'fear' kind is not probed by a plain question about fears;
    the answer comes from the person's fears and willingness. Naming the secret's own content still finds it."""
    g = mk("demo")
    w = g.world()
    holders = [c for c in w.claims if c["sensitivity"] == "secret" and c.get("kind") == "fear" and str(c.get("about", "")).startswith("NPC")]
    assert holders, "the demo seed has fear-kind secrets"
    for c in holders:
        k = c["about"]
        tops = SP.topics(q, w, g.state["entities"][k])
        assert not any(t["kind"] in ("secret", "secret_other") for t in tops), (k, tops)
        assert [t["id"] for t in tops] == ["subj:feelings"], tops
        p = SP.plan(w, k, q, None, 1, [])
        assert p.act not in ("deny", "reveal") and "anything to tell" not in p.say, (p.act, p.say)
        e = g.state["entities"][k]
        probe = "are you afraid because " + re.sub(rf"\b(?:{re.escape(e['name'])}|{re.escape(e.get('short') or e['name'])})\b", "you", c["statement"]) + "?"
        assert any(t["kind"] == "secret" for t in SP.topics(probe, w, e)), probe   # a question that names the secret still probes it


def test_lit05_feelings_are_behaviour_not_named(widow):
    g, wd, h, c = widow
    emotions = set(AFF.AF["emotions"])
    strength = {x for _, x in AFF.AF["words"]}
    st = dict(g.state)
    st["entities"] = {**g.state["entities"], wd: {**g.state["entities"][wd], "psychology": {**g.state["entities"][wd].get("psychology", {}),
                                                                                            "shows_emotion": "to anyone, loudly"}}}
    w = g.world(st)
    for q in ("how are you feeling?", "how have you been?"):
        p = SP.plan(w, wd, q, None, g.store.last_turn() + 1, [])
        words = set(re.findall(r"[a-z]+", p.say.lower()))
        assert not words & emotions and not words & strength, (q, p.say)
        for x in p.mood.get("shown", []):
            assert not set(re.findall(r"[a-z]+", x.lower())) & (emotions | strength), x
    assert p.mood.get("shown") or SP.plan(w, wd, "hello", None, 1, []).mood.get("shown")   # something still shows


# ---------------------------------------------------------------- RV5-12 re-check: roles across towns, "<Town> Market"

def test_rv512_town_market_names_the_market_not_the_town():
    g = mk("r6n")
    k = role(g, "innkeeper")
    w, npc = g.world(), g.state["entities"][k]
    market = next(e for e in g.state["entities"].values() if e.get("type") == "loc" and e.get("kind") == "market"
                  and SP._settlement(g.region, e["id"]) == SP._settlement(g.region, npc["loc"]))
    town = SP._settlement(g.region, npc["loc"])
    def places(text):
        return [t["id"] for t in SP.topics(text, w, npc) if t["kind"] == "loc"]
    assert places(f"tell me about {market['name']}") == [market["id"]]
    assert places(f"tell me about {town['name']}") == [town["id"]]
    assert places("where is the market?") == [market["id"]]               # the one here, not every market in the land
    assert SP._where(w, npc, places(f"where is {market['name']}?")[0]).startswith(market["name"])


@pytest.mark.parametrize("seed,has_smith", [("r6n", False), ("r6o", True)], ids=["no_smith_in_the_world", "a_smith_in_the_world"])
def test_rv512_tell_me_about_the_smith_is_answered(seed, has_smith):
    # R7-F2: only the world without a smith was ever played, so the other branch's assertion never ran. Both worlds are pinned by seed and
    # the world's own roles are asserted, so each parametrisation reaches the branch it names.
    g = mk(seed)
    k = role(g, "innkeeper")
    roles = {e.get("role") for e in g.state["entities"].values() if e.get("type") == "npc"}
    assert ("smith" in roles) == has_smith
    p = plan(g, k, "tell me about the smith")
    if not has_smith:                                                     # nobody in the world plies it: say so
        assert p.act == "answer" and "no smith" in p.say, p.say
    else:
        assert p.act in ("answer", "dont_know") and p.act != "acknowledge"
        assert "no smith" not in p.say, p.say                             # negative control: the "nobody plies it" line is not used
    sexton = role(g, "sexton")
    assert plan(g, k, "tell me about the sexton").topic == g.state["entities"][sexton]["name"]


def test_rv512_role_in_another_town_is_the_nearest_one():
    g = mk("demo")
    ents = g.state["entities"]
    k = role(g, "innkeeper")
    home = SP._settlement(g.region, ents[k]["home_loc"])
    towns = [e for e in ents.values() if e.get("type") == "loc" and e.get("kind") in ("town", "village") and e["id"] != home["id"]]
    far_town = max(towns, key=lambda t: R_.travel_minutes(g.region, home["id"], t["id"], "foot") or 0)
    near_town = min(towns, key=lambda t: R_.travel_minutes(g.region, home["id"], t["id"], "foot") or 10 ** 9)
    st = Stager(g)
    base = 1 + max(int(i.split("-")[1]) for i in ents if i.startswith("NPC-"))
    for i, town in enumerate((far_town, near_town)):                     # a cooper in two other towns, none here
        st.add("create_entity", {"entity": {"id": f"NPC-{base + i:06d}", "type": "npc", "name": f"Cob Barrel{i}", "pronoun": "he",
                                            "role": "cooper", "status": "alive", "hp": 6, "loc": town["id"], "home_loc": town["id"], "tier": "named"}},
               summary="a cooper")
    st.commit()
    near = f"NPC-{base + 1:06d}"
    tops = SP.topics("tell me about the cooper", g.world(), g.state["entities"][k])
    assert tops and tops[0]["id"] == near and tops[0].get("elsewhere")
    p = plan(g, k, "tell me about the cooper")
    assert p.act == "answer" and "hours away" in p.say and near_town["name"] in p.say, p.say
    assert "Cob" not in p.say                                             # an unmet name stays a role


def test_rv512_remembering_the_first_question_is_still_a_recap():
    g = mk("r6c2")
    k = role(g, "innkeeper")
    hist = [{"speaker": g.pc, "act": "question", "topic": "", "text": "What do you know about the rumours?", "claims": [], "t": 0}]
    p = SP.plan(g.world(), k, "do you remember what I asked first?", None, 5, hist)
    assert p.act == "answer" and "rumours" in p.say
