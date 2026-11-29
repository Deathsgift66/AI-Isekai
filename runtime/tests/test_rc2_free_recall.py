"""W1-RC2: free-form recall, follow-up to W1-RC (owner directive: free-form memory retrieval must improve).

An NPC asked in plain words (speech.plan, the conversation path the play loop uses; no structured MemoryQuery) answers
from the very moment it perceived, the claim it was told (and by whom), or its own version of a contested moment, and
nothing it does not hold. Fixtures are staged events applied by the projector and committed as turns
(benchmarks/recall_free2/corpus.Camp); every oracle is the staged event or claim and its record (who did what to whom,
where, when, who told whom), never the code under test.

Root causes covered (see scratchpad record RC2.md): the doer of a deed verb after a verb of perceiving ("did you see ME
hit Ola?") or after a wh-word ("do you know WHO hurt Ola?") was taken to be the listener; a person named as the one who
told ("what did Vur tell you?") was required to be a party of the deed; "who told you that?" had nothing to point at; an
account that names no deed was of no kind; a copula's complement in "how much is X" was a state; a tag ("didn't you?")
made the listener a party; a one-word name that is also a grammar word ("See") named a person; "the first time" and day
references were not read; a reversed who-did-what could not be put right.
"""
from __future__ import annotations

import re

import pytest

from benchmarks.recall_free2 import corpus as C
from runtime import calendar as CAL
from runtime import cost as COST
from runtime import security as SEC
from runtime import speech as SP

DAY = 1440


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def ask(c, npc, text, pre=()):
    return C.ask(C.Case("t", "dev", "t", "t", npc, text, pre=list(pre), camp=c))


def has(text, *words):
    return any(re.search(rf"\b{re.escape(w.lower())}", (text or "").lower()) for w in words)


def cites(p, seq=None, claim=None):
    a = p.answer or {}
    return (seq is not None and a.get("event_seq") == seq) or (claim is not None and a.get("claim_id") == claim)


def line(p) -> str:
    return SP.scripted_line(p.__dict__).strip('"')


# ============================================================ fixtures

def _pc_deeds(kind: str, tag: str):
    """The PC does three alike deeds to three people in front of a witness W; N is elsewhere (no route)."""
    c = C.Camp("dev", f"t-pcd:{kind}:{tag}")
    S = c.sites[1]
    c.pc_to(S)
    W = c.npc("glazer", S)
    Bs = [c.npc(r, S) for r in ("salter", "dyer", "carder")]
    N_ = c.npc("tollman", c.sites[3])
    evs = []
    for b in Bs:
        evs.append(c.deed(kind, c.pc, b))
        c.wait(20)
    c.wait(60)
    c.flush()
    return c, W, Bs, N_, evs


def _others(kind: str = "blow", tag: str = ""):
    """A did `kind` to B at S, seen by W; N was elsewhere."""
    c = C.Camp("dev", f"t-oth:{kind}:{tag}")
    S = c.sites[2]
    A, B, W = c.npc("drayman", S), c.npc("thatcher", S), c.npc("salter", S)
    N_ = c.npc("tinsmith", c.sites[4])
    e = c.deed(kind, A, B)
    c.wait(40)
    c.pc_to(S)
    c.wait(30)
    c.flush()
    return c, A, B, W, N_, e


def _chain(hops: int, tag: str = ""):
    """A struck B, seen by T1 (a witnessed claim); told on through `hops` tellers to H. N heard nothing."""
    c = C.Camp("dev", f"t-chain:{hops}:{tag}")
    S, S2, S3 = c.sites[0], c.sites[2], c.sites[4]
    A, B, T1 = c.npc("drayman", S), c.npc("dyer", S), c.npc("ferrier", S)
    T2, H, N_ = c.npc("carder", S2), c.npc("salter", S3), c.npc("glazer", S3)
    e = c.deed("blow", A, B)
    cid = c.claim(f"{c.e(A)['name']} struck {c.e(B)['name']} at {c.e(S)['name']}", A, deed="damage", ids={"actor": A, "target": B},
                  event=e["seq"], place=S)
    c.learn(T1, cid, "witnessed")
    c.wait(30)
    if hops == 1:
        c.tell(T1, H, cid)
        last = T1
    else:
        c.tell(T1, T2, cid)
        c.wait(30)
        c.tell(T2, H, cid)
        last = T2
    c.wait(60)
    c.pc_to(S3)
    c.flush()
    return c, A, B, T1, T2, H, N_, cid, last


# ============================================================ 1. "did you see ME hit Ola?": the very moment

@pytest.mark.parametrize("kind,q", [("blow", "Did you see me hit {B}?"), ("insult", "Did you hear me insult {B}?"),
                                    ("threat", "Did you hear me threaten {B}?"), ("gift", "Did you see me give {B} some coin?"),
                                    ("blow", "You saw me hit {B}, didn't you?")])
def test_a_witness_of_the_pcs_deeds_answers_the_very_moment_named(kind, q):
    """Three alike deeds of the PC's, to three people: asked about one by name, the witness answers from that one (the
    record's target is the person named), never another of its kind; someone elsewhere answers from none of them."""
    c, W, Bs, N_, evs = _pc_deeds(kind, q[:6])
    for b, e in zip(Bs, evs):
        assert e["payload"].get("entity", e["payload"].get("listener", e["payload"].get("to"))) == b   # oracle: the record
        p = ask(c, W, q.format(B=c.e(b)["short"]))
        assert p.act == "answer" and cites(p, e["seq"]), (q, b, p.act, p.say, p.answer)
    n = ask(c, N_, q.format(B=c.e(Bs[0])["short"]))
    assert not any(cites(n, e["seq"]) for e in evs) and n.act != "answer" or not has(n.say, *C.DEED_WORDS[kind][:3]), n.say


def test_the_pcs_deed_is_said_to_the_pc_as_you():
    """The answer is said to the PC: the spoken line says "you", not "this stranger" or "the PC"."""
    c, W, Bs, N_, evs = _pc_deeds("blow", "you")
    p = ask(c, W, f"Did you see me hit {c.e(Bs[1])['short']}?")
    ln = line(p)
    assert cites(p, evs[1]["seq"]) and has(ln, "you") and not has(ln, "this stranger", "the PC"), ln


# ============================================================ 2. the doer after a wh-word or a verb of perceiving

@pytest.mark.parametrize("q", ["Do you know who hurt {B}?", "Who did you see hit {B}?", "Did you see a man hit {B}?"])
def test_the_listener_of_a_frame_is_not_the_doer(q):
    c, A, B, W, N_, e = _others("blow", q[:5])
    p = ask(c, W, q.format(B=c.e(B)["short"]))
    assert p.act == "answer" and cites(p, e["seq"]), (q, p.say)
    if q.startswith(("Do you know who", "Who")):
        assert has(p.say, *c.refs(A)), p.say
    n = ask(c, N_, q.format(B=c.e(B)["short"]))                # negative control: no route
    assert not cites(n, e["seq"]) and not has(n.say, "struck"), n.say


def test_premise_reads_the_doer_of_a_perceived_deed():
    """Unit: the grammar itself (no world): the object of 'see' does the deed; a wh-word or a perceiving verb stops the
    search for a subject; the copula of "I was told" is not the passive of the deed."""
    g = SP.premise("did you see me give her coin?").groups
    assert "pc" in g and "npc" not in g, g
    assert "npc" not in SP.premise("do you know who hurt her?").groups
    assert "other" in SP.premise("i heard him threaten her").groups
    p = SP.premise("I was told he laid into her")
    assert [c_["role"] for c_ in p.groups.get("other", [])] == ["actor"], p.groups


# ============================================================ 3. what they were told, and who told them

@pytest.mark.parametrize("q", ["What did {T} tell you?", "Did {T} tell you anything?", "What did {T} say about {A}?", "Has {T} said anything to you?"])
def test_a_named_teller_is_who_told_them_not_a_party(q):
    c, A, B, T1, T2, H, N_, cid, last = _chain(1, q[:6])
    p = ask(c, H, q.format(T=c.e(T1)["short"], A=c.e(A)["short"]))
    assert p.act == "answer" and cites(p, claim=cid) and p.answer.get("by") == T1, (q, p.say, p.answer)
    other = ask(c, H, q.format(T=c.e(N_)["short"], A=c.e(A)["short"]))   # N told them nothing: no claim is put in N's mouth
    assert not cites(other, claim=cid) and other.act != "answer", (q, other.act, other.say)


@pytest.mark.parametrize("q", ["Has anyone told you about {A}?", "What do you know about {A}?", "Anything about {A} and {B}?"])
def test_asking_what_is_known_of_someone_answers_what_was_heard(q):
    c, A, B, T1, T2, H, N_, cid, last = _chain(1, q[:6])
    p = ask(c, H, q.format(A=c.e(A)["short"], B=c.e(B)["short"]))
    assert p.act == "answer" and cites(p, claim=cid), (q, p.say)
    n = ask(c, N_, q.format(A=c.e(A)["short"], B=c.e(B)["short"]))
    assert not cites(n, claim=cid) and not has(n.say, "struck"), n.say


@pytest.mark.parametrize("follow", ["Who told you that?", "Who did you hear that from?", "Where did you hear that?"])
def test_who_told_you_that_after_an_answer_names_the_last_teller(follow):
    """Two hops (T1 saw it, told T2, who told H): H names T2, the one who told them; asked right after another answer."""
    c, A, B, T1, T2, H, N_, cid, last = _chain(2, follow[:5])
    p = ask(c, H, follow, pre=[f"Heard anything about {c.e(B)['short']}?"])
    assert p.act == "answer" and p.answer.get("by") == T2 and cites(p, claim=cid), (p.say, p.answer)
    assert has(p.say, *c.refs(T2)) and not re.search(rf"{re.escape(c.e(T1)['role'])} told", p.say), p.say
    q = ask(c, H, f"Who told you about {c.e(A)['short']}?")
    assert q.answer.get("by") == T2 and has(q.say, *c.refs(T2)), q.say


def _said_of_pc(tag=""):
    """The PC insulted B in front of T; the talk of it (a claim about the PC) is told by T to H across town; N heard nothing."""
    c = C.Camp("dev", f"t-pc-talk:{tag}")
    S, S2 = c.sites[1], c.sites[4]
    c.pc_to(S)
    B, T = c.npc("salter", S), c.npc("ferrier", S)
    H, N_ = c.npc("glazer", S2), c.npc("dyer", S2)
    e = c.deed("insult", c.pc, B)
    cid = c.claim(f"{c.e(c.pc)['name']} insulted {c.e(B)['name']} at {c.e(S)['name']}", c.pc, deed="insult", ids={"actor": c.pc, "target": B},
                  event=e["seq"], place=S)
    c.learn(T, cid, "witnessed")
    c.wait(30)
    c.go(T, S2)
    c.tell(T, H, cid)
    c.wait(30)
    c.pc_to(S2)
    c.flush()
    return c, B, T, H, N_, cid


@pytest.mark.parametrize("q", ["What have you heard about me?", "What do people say about me?", "Who told you about me?"])
def test_what_is_said_of_the_pc_is_the_claim_they_were_told(q):
    """Before: a reputation summary with no claim behind it ("has heard you ..."), or small talk. Now the claim the hearer
    holds about the PC, with who told them; someone who holds nothing of it is not given it."""
    c, B, T, H, N_, cid = _said_of_pc(q[:6])
    p = ask(c, H, q)
    assert p.act == "answer" and cites(p, claim=cid) and p.answer.get("by") == T, (q, p.act, p.say, p.answer)
    if q.startswith("Who"):
        assert has(p.say, *c.refs(T)), p.say
    n = ask(c, N_, q)
    assert not cites(n, claim=cid) and not has(n.say, "insult"), n.say


def test_a_claim_names_the_people_its_own_words_name():
    """A claim with no deed and no ids, about one person, that names another in its words: asked about the other, the
    hearer answers from it (the record's statement names them); someone who never heard it does not."""
    c = C.Camp("dev", "t-named")
    S, S2 = c.sites[0], c.sites[3]
    M, O, T = c.npc("tollman", S), c.npc("carder", S), c.npc("drayman", S2)
    H, N_ = c.npc("glazer", S2), c.npc("salter", S2)
    cid = c.claim(f"{c.e(M)['name']} says the ferry money was never paid by {c.e(O)['name']}", M, place=S)
    assert c.e(O)["name"] in c.st["claims"][cid]["statement"] and "ids" not in c.st["claims"][cid]   # oracle: the record
    c.learn(T, cid)
    c.tell(T, H, cid)
    c.pc_to(S2)
    c.flush()
    p = ask(c, H, f"What have you heard about {c.e(O)['short']}?")
    assert p.act == "answer" and cites(p, claim=cid), (p.act, p.say)
    n = ask(c, N_, f"What have you heard about {c.e(O)['short']}?")
    assert not cites(n, claim=cid), n.say


# ============================================================ 4. two versions: an account with no deed is still theirs

def _versions(tag=""):
    c = C.Camp("dev", f"t-ver:{tag}")
    S = c.sites[3]
    A, B, W1, W2, W3 = (c.npc(r, S) for r in ("dyer", "carder", "salter", "glazer", "ferrier"))
    e = c.deed("blow", A, B)
    v1 = c.claim(f"{c.e(A)['name']} struck {c.e(B)['name']} first", A, deed="damage", ids={"actor": A, "target": B}, event=e["seq"],
                 truth="unknown")
    v2 = c.claim(f"{c.e(B)['name']} started it with a shove, and {c.e(A)['name']} only answered in kind", B, event=e["seq"], truth="unknown")
    c.learn(W1, v1, "witnessed")
    c.learn(W2, v2, "witnessed")
    c.wait(60)
    c.pc_to(S)
    c.flush()
    return c, A, B, W1, W2, W3, e, v1, v2


@pytest.mark.parametrize("q", ["Who started it between {A} and {B}?", "What happened with {A} and {B}?", "Tell me about the fight between {A} and {B}."])
def test_each_witness_tells_their_own_version_even_one_that_names_no_deed(q):
    c, A, B, W1, W2, W3, e, v1, v2 = _versions(q[:5])
    qq = q.format(A=c.e(A)["short"], B=c.e(B)["short"])
    p1, p2, p3 = ask(c, W1, qq), ask(c, W2, qq), ask(c, W3, qq)
    assert p1.act == "answer" and cites(p1, claim=v1) and not has(p1.say, "shove"), p1.say
    assert p2.act == "answer" and cites(p2, claim=v2) and has(p2.say, "shove") and not has(p2.say, "first"), (p2.act, p2.say)
    assert p3.act == "answer" and cites(p3, e["seq"]) and not has(p3.say, "shove"), p3.say   # saw it, holds neither version


# ============================================================ 5. a reversed premise: put right from what they hold, only

@pytest.mark.parametrize("kind,q", [("blow", "Didn't {B} hit {A}?"), ("insult", "So {B} insulted {A}?"), ("gift", "{B} gave {A} coin, right?")])
def test_a_reversed_premise_is_put_right_by_a_witness_and_by_no_one_else(kind, q):
    c, A, B, W, N_, e = _others(kind, "rev" + q[:4])
    qq = q.format(A=c.e(A)["short"], B=c.e(B)["short"])
    p = ask(c, W, qq)
    assert p.act == "answer" and cites(p, e["seq"]), (p.act, p.say)
    low = p.say.lower()
    ia = min([low.find(x.lower()) for x in c.refs(A) if x.lower() in low] or [-1])
    ib = min([low.find(x.lower()) for x in c.refs(B) if x.lower() in low] or [-1])
    assert 0 <= ia < ib and "the other way" in low, p.say          # the true order, said as a correction
    n = ask(c, N_, qq)                                             # not there: neither confirmed nor corrected
    assert not cites(n, e["seq"]) and not has(n.say, *C.DEED_WORDS[kind][:3]), n.say


def test_a_reversed_premise_with_no_true_version_held_is_not_answered():
    """A witness of something else entirely: the reversed question finds nothing to put right (nothing invented)."""
    c, A, B, W, N_, e = _others("blow", "rev-none")
    C_ = c.npc("chandler", c.e(W)["loc"])
    c.flush()
    p = ask(c, W, f"Didn't {c.e(C_)['short']} hit {c.e(A)['short']}?")
    assert not cites(p, e["seq"]) and p.act != "answer", (p.act, p.say)


# ============================================================ 6. idioms, prices, courtesies, tags, names that are words

@pytest.mark.parametrize("kind,q", [("blow", "I was told {A} laid into {B}. Did you see that?"), ("insult", "What did {A} get up to with {B}?"),
                                    ("gift", "Was {A} generous with {B}?"), ("insult", "Bad words between {A} and {B}, I gather?"),
                                    ("insult", "Did {A} call {B} names?"), ("blow", "Did {A} take a swing at {B}?")])
def test_idioms_for_deeds_are_read_as_the_deed(kind, q):
    c, A, B, W, N_, e = _others(kind, "idiom" + q[:6])
    qq = q.format(A=c.e(A)["short"], B=c.e(B)["short"])
    p = ask(c, W, qq)
    assert p.act == "answer" and cites(p, e["seq"]), (qq, p.act, p.say)
    n = ask(c, N_, qq)
    assert not cites(n, e["seq"]), n.say


def test_how_much_is_goods_at_someones_is_the_price_they_heard_not_their_own():
    c = C.Camp("dev", "t-price")
    S, S2 = c.sites[0], c.sites[2]
    Sl, T, H = c.npc("chandler", S), c.npc("drayman", S2), c.npc("ferrier", S2)
    n = 1 + max([int(k.split("-")[1]) for k in c.st.get("claims", {})] or [0])
    cid = f"CLM-{n:06d}"
    c.ev("claim", {"id": cid, "statement": f"Candles cost 6 copper at {c.e(Sl)['name']}'s", "truth": "true", "sensitivity": "local",
                   "kind": "price", "about": Sl, "origin": {"place": S, "t": c.t}}, summary="word of it", vis="public")
    c.learn(T, cid)
    c.tell(T, H, cid)
    c.pc_to(S2)
    c.flush()
    p = ask(c, H, f"How much is candles at {c.e(Sl)['short']}'s now?")
    assert p.act == "answer" and cites(p, claim=cid) and has(p.say, "6 copper"), (p.act, p.say)


def test_a_courtesy_reported_in_a_question_is_a_question_about_it():
    """'Did you hear me apologise to Ola?' asks about an apology made to Ola, not one made to the listener."""
    c = C.Camp("dev", "t-apology")
    S = c.sites[1]
    c.pc_to(S)
    W, B = c.npc("glazer", S), c.npc("salter", S)
    e = c.ev("utterance", {"speaker": c.pc, "listener": B, "text": "I am sorry for what I said.", "act": "apology", "topic": "", "claims": []},
             parts=[(c.pc, "actor"), (B, "target")], summary="speaks", loc=S, mins=1)
    c.wait(30)
    c.flush()
    p = ask(c, W, f"Did you hear me apologise to {c.e(B)['short']}?")
    assert p.act == "answer" and cites(p, e["seq"]), (p.act, p.say)
    q = ask(c, W, "I'm sorry for the trouble.")                  # adjacent: an apology to the listener is still one
    assert q.act != "answer" or not cites(q, e["seq"]), q.say


def test_a_one_word_name_that_is_a_grammar_word_names_no_one_unless_written_as_a_name():
    c, Ws, Bs, N_, evs = _pc_deeds("blow", "see")
    See = c.npc("guild clerk", c.sites[4])
    c.st["entities"][See]["short"] = "See"                       # (staged state only: the mention rule reads names)
    c.flush()
    w = c.g.world()
    names = [n for n, _ in SP.mentions(w, "did you see me hit someone?", Ws, "did you see me hit someone?")]
    assert "see" not in names, names
    names = [n for n, _ in SP.mentions(w, "did you see see?", Ws, "Did you see See?")]
    assert "see" in names, names


def test_a_place_named_in_full_names_no_other_place_with_a_word_of_it():
    c, A, B, W, N_, e = _others("insult", "place")
    locs = {k: x["name"] for k, x in c.st["entities"].items() if x.get("type") == "loc"}
    S = next(k for k in c.sites if len(locs[k].split()) > 1 and any(j != k and v.split()[-1] == locs[k].split()[-1] for j, v in locs.items()))
    nm = c.e(S)["name"]                                          # a site whose last word another place's name also ends with
    w = c.g.world()
    a = SP.ask_of(w, W, f"Bad words at {nm}, I gather?", [])
    assert a.p.places == {S}, (nm, [w.state["entities"][k]["name"] for k in a.p.places])


# ============================================================ 7. when: days, "the first time"

def _twice(kind="blow", tag=""):
    c = C.Camp("dev", f"t-twice:{kind}:{tag}")
    S1, S2 = c.sites[0], c.sites[3]
    A, B, W = c.npc("drayman", S1), c.npc("dyer", S1), c.npc("glazer", S1)
    e1 = c.deed(kind, A, B, qty=2)
    c.wait(30)
    for x in (A, B, W):
        c.go(x, S2)
    c.wait(2 * DAY)
    e2 = c.deed(kind, A, B, qty=5)
    c.wait(40)
    c.pc_to(S2)
    c.flush()
    return c, A, B, W, e1, e2, S1, S2


def test_a_day_reference_picks_the_moment_of_that_day():
    c, A, B, W, e1, e2, S1, S2 = _twice("blow", "day")
    now = CAL.day(c.g.state["clock"])
    ago = {e["seq"]: now - CAL.day(e["t_start"]) for e in (e1, e2)}   # oracle: the calendar days of the records
    assert ago[e1["seq"]] == 2 and ago[e2["seq"]] == 0, ago
    nA, nB = c.e(A)["short"], c.e(B)["short"]
    for q, e in ((f"Did {nA} hit {nB} two days ago?", e1), (f"Did {nA} hit {nB} today?", e2), (f"The day before yesterday, did {nA} hit {nB}?", e1),
                 (f"Did {nA} hit {nB} a couple of days back?", e1)):
        p = ask(c, W, q)
        assert p.act == "answer" and cites(p, e["seq"]), (q, p.say, p.answer)
    p = ask(c, W, f"Did {nA} hit {nB} yesterday?")                 # neither: put right to the nearest one they saw, not confirmed
    assert not p.say.startswith("remembers") or "not quite" in p.say, p.say


def test_a_day_count_is_a_time_not_a_sum():
    """"Did she give him coin two days ago?" (the gift was 2 copper then, 5 today): "two" says when, not how much; with
    the day phrase read as a sum the 5-copper moment of today would be put right instead."""
    c, A, B, W, e1, e2, S1, S2 = _twice("gift", "sum")
    assert e1["payload"]["qty"] == 2 and e2["payload"]["qty"] == 5
    nA, nB = c.e(A)["short"], c.e(B)["short"]
    for q, e in ((f"Did {nA} give {nB} coin two days ago?", e1), (f"What did {nA} do three days ago?", None)):
        p = ask(c, W, q)
        if e is not None:
            assert cites(p, e["seq"]) and "not quite" not in p.say, (q, p.say)
    p = ask(c, W, f"Did {nA} give {nB} five copper two days ago?")      # sum and day disagree with every moment: never confirmed
    assert not (cites(p, e1["seq"]) and "not quite" not in p.say) and not (cites(p, e2["seq"]) and "not quite" not in p.say), p.say


def test_the_first_time_is_the_earliest_and_where_asks_the_place():
    c, A, B, W, e1, e2, S1, S2 = _twice("insult", "first")
    p = ask(c, W, f"The first time {c.e(A)['short']} insulted {c.e(B)['short']}, where was that?")
    assert cites(p, e1["seq"]) and has(p.say, c.e(S1)["name"]), p.say
    q = ask(c, W, f"Did {c.e(A)['short']} insult {c.e(B)['short']} at {c.e(S2)['name']}?")   # adjacent: the place still tells them apart
    assert cites(q, e2["seq"]), q.say


def test_days_ago_reads_the_typed_lexicon():
    assert SP.days_ago("did he hit her yesterday?")[0] == (1, 1)
    assert SP.days_ago("three days ago, was it?")[0] == (3, 3)
    assert SP.days_ago("did she pay him?")[0] is None
    lo, hi = SP.days_ago("a month back, did she?")[0]
    assert lo <= 30 <= hi


# ============================================================ 8. experience: voices differ, lines are not one template

def test_answers_vary_by_speaker_and_by_memory_and_do_not_read_as_one_template():
    """Six witnesses each asked about three moments they saw: every line carries its fact; one speaker does not say every
    answer the same way; speakers differ from each other; no skeleton (names and numbers out) dominates; and lines stay
    short enough to say."""
    lines, by = [], {}
    for i in range(6):
        c, W, Bs, N_, evs = _pc_deeds(["blow", "insult", "gift"][i % 3], f"exp{i}")
        for b, e in zip(Bs, evs):
            p = ask(c, W, f"Did you see me {C.VERB[['blow', 'insult', 'gift'][i % 3]][0].format(B=c.e(b)['short'])}?")
            assert cites(p, e["seq"]), p.say
            ln = line(p)
            assert has(ln, c.e(b)["role"]) or has(ln, c.e(b)["short"]), ln       # the fact (who it was done to) is in the line
            sk = re.sub(rf"\b(?:{re.escape(c.e(b)['role'])}|{re.escape(c.e(b)['short'])})\b", "X", ln)
            sk = re.sub(r"\d+", "N", sk)
            lines.append(sk)
            by.setdefault(f"{i}:{W}", []).append(sk.split(":")[0].split(".")[0])
    varied = sum(1 for v in by.values() if len(set(v)) > 1)
    assert varied >= 4, by                                         # most speakers put their answers more than one way
    openers = [v[0] for v in by.values()]
    assert len(set(openers)) >= 3, openers                         # speakers differ
    from collections import Counter
    top = Counter(lines).most_common(1)[0][1] / len(lines)
    assert top <= 0.25, Counter(lines).most_common(3)
    assert max(len(x.split()) for x in lines) <= 30


def test_spoken_memory_keeps_a_speaker_to_their_own_few_forms():
    """Adjacent (W1-RC kept): a speaker's lines come from their own few forms of each kind of knowing, so one person
    sounds like themself; two speakers differ."""
    forms = SP.SR["spoken_memory"]["saw"]
    n = SP.SR["spoken_memory"]["forms_per_speaker"]
    for spk in ("NPC-1", "NPC-2", "NPC-3"):
        got = {SP.spoken_memory(f"tells what they saw: the dyer struck the carder {k}", spk, "witnessed").lower().split("the dyer")[0] for k in range(12)}
        assert 1 <= len(got) <= n, got
    assert len({SP.spoken_memory("tells what they saw: x", s, "witnessed") for s in ("A1", "B2", "C3", "D4", "E5", "F6")}) >= 2
