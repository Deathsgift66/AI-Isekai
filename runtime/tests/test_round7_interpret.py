"""Round 7, batch R7-I: the interpretation contract and the authorisation ledger.

One player line becomes one validated `Interpretation` (runtime/interpret.py); the engine routes, decides requests,
writes canon acts and authorises PC-affecting events from it, never from keywords in the raw words. Every event that
touches the PC carries an authoriser in the ledger (scene meta, outside the chain hash).

Probes are hand-written or generated player lines and deterministic stand-ins for model output (labelled as such), never
model output. Oracles read the committed event log and projected state, not the code under test. Counts are asserted
with their denominators.
"""
from __future__ import annotations

import json
import random
import socket

import pytest

from runtime import agency as AGN, intent as I, interpret as IP, llm, mechanics as M, narration as N, turn
from runtime.contracts import Action, ActReading, Candidates, Claim, Interpretation, Ref
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


def game(seed="r7i", provider=None):
    return turn.Game.create(":memory:", BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def snap(g) -> dict:
    """The PC's own state, from the projection of the event log."""
    pc = g.state["entities"][g.pc]
    return {"inv": dict(pc.get("inventory", {})), "loc": pc.get("loc"), "hp": pc.get("hp"), "home": json.dumps(pc.get("home"), sort_keys=True),
            "conditions": json.dumps(pc.get("conditions", {}), sort_keys=True), "skills": json.dumps(pc.get("skills", {}), sort_keys=True),
            "langs": json.dumps(pc.get("languages", {}), sort_keys=True), "faction": pc.get("faction"),
            "open": sorted((k, v["status"]) for k, v in g.state["open_items"].items() if v.get("holder") == g.pc)}


def new_events(g, seq0):
    return [e for e in g.store.events() if e["seq"] > seq0]


def last_meta(g):
    return g.store.recent_scenes(1)[-1]["meta"]


def innkeeper(g):
    g.play('say "good morning" to the innkeeper')
    return next(p for p in g.world().present() if p.get("role") == "innkeeper")


# ---------- the contract itself (code-owned guarantees) ----------

def _cands():
    return Candidates("PC-000001", ["NPC-000001"], "NPC-000001", ["NPC-000001", "NPC-000009"], ["EVT-000010"])


def test_validate_only_removes_or_demotes():
    bad = Interpretation('I say "I buy the inn" and nothing more', "NPC-000009", addressees=[Ref("him", "NPC-999999")],
                         referenced_events=["EVT-123456"], acts=[ActReading("threaten", force="sideways")],
                         authorised=[Action("buy", {"item": "inn"}, "I buy the inn"), Action("teleport", {}, "say")],
                         accepts="OFR-999", purely_conversational=False, needs_adjudication=True)
    v = IP.authorise(IP.validate(bad, _cands()))
    assert v.speaker == "PC-000001"                                    # the speaker is forced to the PC
    assert v.addressees[0].id is None and v.referenced_events == []   # unknown ids never survive
    assert v.acts == [] and v.authorised == [] and v.accepts is None
    assert v.purely_conversational and not v.needs_adjudication       # code recomputes the provider's flags
    assert any(a.verb == "buy" and a.basis == "reported" for a in v.implied)   # a quoted word never authorises


def test_low_confidence_action_asks_and_never_runs():
    it = Interpretation("I juggle", "PC-000001", authorised=[Action("attempt", {}, "I juggle", conf=0.4)])
    v = IP.authorise(IP.validate(it, _cands()))
    assert v.authorised == [] and v.clarification.needed and v.clarification.reason == "speech_or_action"


def test_fixture_provider_never_guesses():
    fx = IP.FixtureProvider({})
    with pytest.raises(KeyError):
        fx.interpret("anything", _cands())


def test_model_provider_is_unavailable_unless_configured_and_never_dials(monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", no_net)
    mp = IP.ModelProvider()
    with pytest.raises(IP.ProviderUnavailable):
        mp.interpret("hello", _cands())
    req = mp.request("hello", _cands())
    assert set(req["candidates"]["present"]) == {"NPC-000001"} and "NPC-999999" not in json.dumps(req)
    assert set(req["enums"]["action_verbs"]) >= {"give", "buy", "fight", "steal"}
    g = game()
    it = IP.interpret(g, "hello", provider=mp)                        # falls back to the rule reading
    assert any("unavailable" in n for n in it.notes) and it.authorised == []
    # a configured stand-in's output is validated like any provider's: an invented id is demoted
    stand_in = IP.ModelProvider(call=lambda req: {"addressees": [{"mention": "x", "id": "NPC-424242"}], "acts": [{"act": "greet"}]})
    it = IP.interpret(g, "hello", provider=stand_in)
    assert it.addressees[0].id is None and [a.act for a in it.acts] == ["greet"]


EQUIV = ["look around", "go to the market", "wait an hour", "buy bread", "give 2 copper to the innkeeper", "check my pack",
         "I search the room", "climb the wall", "I try to ponder the meaning of life", 'say "hello" to the innkeeper',
         "ask the innkeeper about rumours", "Nice weather we're having.", "I nod to the innkeeper", "store my bread in my room"]


@pytest.mark.parametrize("line", EQUIV)
def test_rule_provider_routes_exactly_as_the_parser(line):
    """Step 0 of the contract: wrapping the recognisers changes no routing."""
    g = game()
    w = g.world()
    sc = g.scope(w)
    parsed = I.parse(line, sc)
    it = IP.interpret(w, line, scope=sc)
    routed = IP.to_intent(it)
    if isinstance(parsed, I.Clarify) and "speaking to" in parsed.question:   # R7-F1: an open listener no longer drops the act;
        assert it.acts and isinstance(routed, I.Intent) and routed.verb == "talk"   # a remark with no effect goes to the room
        assert routed.targets and routed.targets[0] in {p["id"] for p in w.present()}
        return
    assert type(routed) is type(parsed)
    if isinstance(parsed, I.Intent):
        assert routed.to_dict() == parsed.to_dict()


# ---------- INT7-01 / AGN7-02: no adjudication without an authorised action ----------

CNV05 = ["Nice weather we're having.", "It's a bit cold in here.", "Sure, because that's worked so well before.", "I'm not saying he's a thief.",
         "Well, this is awkward.", "Would be a shame if someone found out.", "Do you really expect me to believe that?",
         "Remember what happened last winter?", "I don't suppose you could spare a bite to eat.", "Could you pass me the salt?",
         "You wouldn't want your guests to hear about the cellar.", "Thanks a lot."]
REMARKS = ["The boys here like to climb the old wall.", "My brother used to jump off the mill roof.", "The minstrel will play tonight.",
           "I heard somebody sing last night.", "The smith will mend that pot tomorrow.", "Most guests drink the ale before supper.",
           "Beggars hide near the gate.", "The watchmen search every cart.", "Priests pray at dawn.", "Part of me wants to punch the steward.",
           "That news hit me like a hammer.", "Someone told me you keep a knife under the counter.", "The miller said, 'I'll kill the next man.'",
           "My feet are killing me after that road.", "I could eat something."]


def test_conversational_lines_are_never_adjudicated():
    """INT7-01 (72/95 before), AGN7-02 (310/440 before): a remark rolls nothing, takes no time beyond a word, earns no practice."""
    g = game("cnv")
    innkeeper(g)
    lines = CNV05 + REMARKS
    adjudicated, changed, confirms = [], [], []
    for line in lines:
        s0, seq0 = snap(g), g.state["seq"]
        r = g.play(line)
        kinds = [e["kind"] for e in new_events(g, seq0)]
        if "roll" in kinds or "progress" in kinds:
            adjudicated.append(line)
        if snap(g) != s0:
            changed.append(line)
        if r.kind == "confirm":
            confirms.append(line)
    assert (len(adjudicated), len(lines)) == (0, len(lines)), adjudicated
    assert (len(changed), len(lines)) == (0, len(lines)), changed
    assert confirms == []                                            # reported, figurative, wished harm asks nothing (INT7-07)


@pytest.mark.parametrize("line,fam", [("I search the room", "search"), ("climb the wall", "climb"), ("I carefully search the room", "search"),
                                      ("Quietly, I slip past the guard", "sneak"), ("I sing a song", "perform")])
def test_explicit_actions_still_reach_the_referee(line, fam):
    g = game("act")
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind == "turn"
    rolls = [e for e in new_events(g, seq0) if e["kind"] == "roll"]
    assert len(rolls) == 1 and last_meta(g)["referee"]["family"] == fam


def test_unknown_first_person_verb_asks_and_yes_does_it():
    # D8 (owner decision) supersedes R7-F1 here: "I pick the lock and climb through" is a high-confidence action form and is
    # adjudicated at once (test_d8_natural_actions); "said or done?" is now asked of a medium-confidence form ("I kneel.")
    g = game("ask")
    g.play("/confirm on")   # owner direction 2026-12-01: questions are opt-in now; this tests the question itself
    seq0 = g.state["seq"]
    r = g.play("I kneel.")
    assert r.kind == "clarify" and "saying it" in r.text and g.state["seq"] == seq0   # nothing staged, nothing said for the PC
    r = g.play("yes")
    assert r.kind == "turn" and any(e["kind"] == "roll" for e in new_events(g, seq0))
    # the yes authorised doing it (a referee outcome of an authorised attempt), not any risk it may carry: that is asked separately
    assert {x["authoriser"] for x in last_meta(g)["authority"] if x["kind"] == "roll"} == {"referee"}
    assert last_meta(g)["interpretation"]["authorised"][0]["basis"] == "confirmed"
    g2 = game("ask2")
    g2.play("/confirm on")
    g2.play("I kneel.")
    seq1 = g2.state["seq"]
    g2.play('"Just thinking aloud."')                               # anything else: the pending action is dropped
    assert not any(e["kind"] == "roll" for e in new_events(g2, seq1))


def test_explicit_attempt_form_authorises_an_open_attempt():
    g = game("try")
    seq0 = g.state["seq"]
    assert g.play("I try to ponder the meaning of life").kind == "turn"
    assert [e["kind"] for e in new_events(g, seq0)].count("roll") == 1


# ---------- property-based: generated conversational input changes nothing on the PC ----------

FRAMES = ["{t} is dear these days.", "I never cared for {t}.", "Last winter we had {t} and it went badly.", "If I had {t}, I would be happy.",
          "My cousin talks about {t} all the time.", "They say everyone here wants {t}.", "There is a lot of talk of {t} lately.",
          "Nobody mentions {t} any more.", "It is strange how often people mention {t}.", "I am not asking about {t}, so forget it.",
          "What do you think of {t}?", "Was there ever {t} in this town?", "You know, {t} reminds me of home.", "Well, {t}. Imagine that."]
TOPICS = ["the rent", "a loan", "a room for the week", "the ale", "bread", "a fight", "the watch", "a lesson", "the guild", "the healer",
          "a song", "the market", "my old sword", "a debt", "the steward", "some work", "a climb up the tower", "the river"]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_generated_conversation_changes_no_pc_state(seed):
    """Stdlib generator, fixed seeds: 40 lines each from 14 frames x 18 topics, bare, quoted and with a say frame.
    Oracle: the projected PC state and the committed event kinds. Expectation: 0/40 change anything of the PC's."""
    rng = random.Random(f"r7i:{seed}")
    g = game(f"gen{seed}")
    innkeeper(g)
    bad = []
    n = 40
    for _ in range(n):
        line = rng.choice(FRAMES).format(t=rng.choice(TOPICS))
        line = line[:1].upper() + line[1:]
        wrap = rng.choice(["bare", "quoted", "say"])
        text = line if wrap == "bare" else f'"{line}"' if wrap == "quoted" else f'say "{line}" to the innkeeper'
        s0, seq0 = snap(g), g.state["seq"]
        r = g.play(text)
        kinds = {e["kind"] for e in new_events(g, seq0)}
        if snap(g) != s0 or kinds & {"roll", "progress", "transfer", "tenancy", "promise", "faction", "damage"} or r.kind == "confirm":
            bad.append((text, r.kind, sorted(kinds)))
    assert (len(bad), n) == (0, n), bad[:5]


# ---------- INT7-04: the addressee is an entity id, never a phrase ----------

REQUESTS = ["I don't suppose you could spare a bite to eat.", "Could you pass me the salt?", "You wouldn't have a room, would you?",
            "I'd love a hot meal.", "Would you happen to have any ale?", "Any chance of some bread?", "I could do with a drink.",
            "I'd like some supper, if you can.", "Would you mind fetching me a meal?", "I'm after a bed for the night.",
            "Is the bridge to the south still standing?", "What happened to the old smith?", "Tell your apprentice to saddle my horse."]


def test_speech_goes_to_the_listener_not_to_a_phrase_in_it():
    """INT7-04: 3/10 of the R6 request lines and 10/22 corpus talk lines got 'Nobody answers.' before."""
    g = game("ir")
    inn = innkeeper(g)
    silent = []
    for line in REQUESTS:
        seq0 = g.state["seq"]
        g.play(line)
        spoke = [e for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"]["speaker"] == inn["id"]]
        if not spoke:
            silent.append(line)
    assert (len(silent), len(REQUESTS)) == (0, len(REQUESTS)), silent


def test_an_absent_named_listener_is_still_not_swapped():
    g = game("absent")
    innkeeper(g)
    absent = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") != g.state["entities"][g.pc]["loc"])
    seq0 = g.state["seq"]
    g.play(f"ask {absent['name']} about the mill")
    assert not [e for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"]["speaker"] != g.pc]


# ---------- INT7-08: speech is not split into actions ----------

def test_a_remark_with_then_or_after_that_is_one_remark():
    assert I.split_compound("My feet are killing me after that road.") == ["My feet are killing me after that road."]
    assert I.split_compound("Things have been hard since then.") == ["Things have been hard since then."]
    assert I.split_compound("go to the market and then wait an hour") == ["go to the market", "wait an hour"]   # control
    g = game("split")
    innkeeper(g)
    r = g.play("My feet are killing me after that road.")
    assert "Not yet done" not in r.text


# ---------- BEH7-01 / AGN7-01 / INT7-02: request decisions only from the reading; commitments only on a later yes ----------

NON_REQUESTS = ['"Do you rent rooms?"', '"The rent is too high in this town."', '"I would never pay rent to a man like you."',
                '"Please, spare me!"', '"I never borrow money from friends."', '"Would you lend me anything? No, forget it."',
                '"I\'ll buy nothing from you, thief."', '"I will buy you a drink one day."', '"Can I buy you a drink?"',
                '"Your apprentice seems tired."', '"The rent in the city is robbing everyone blind."', '"A lodger once stayed with my aunt."',
                '"If I were you I wouldn\'t lend the steward a single coin."', '"Spare me the speech about the weather."',
                '"People say you sell me the same ale."', '"You have my word I will tell no one."']


@pytest.mark.parametrize("seed", ["a1-0", "a1-1", "a1-2", "a1-3"])
def test_talk_alone_never_commits_the_pc(seed):
    """AGN7-01 (157/360 before), INT7-02 (77/300), BEH7-01 (8/16): whatever a line is read as, talk on its own turn moves no
    coin, signs no lease, takes no loan and binds no promise in the PC's name."""
    g = game(seed)
    innkeeper(g)
    changed = []
    for line in NON_REQUESTS:
        s0, seq0 = snap(g), g.state["seq"]
        g.play(line)
        if snap(g) != s0 or {e["kind"] for e in new_events(g, seq0)} & {"transfer", "tenancy", "promise", "progress", "condition"}:
            changed.append(line)
    assert (len(changed), len(NON_REQUESTS)) == (0, len(NON_REQUESTS)), changed


def test_a_request_gets_terms_and_a_later_yes_commits_by_offer_id():
    g = game("offer")
    inn = innkeeper(g)
    s0, seq0 = snap(g), g.state["seq"]
    g.play('"Can I buy a meal?"')
    plan = next(b["speech"] for b in last_meta(g)["contract"]["beats"] if b.get("speech"))
    assert plan["act"] == "offer_terms" and plan["offer"]["id"].startswith("OFR-") and snap(g) == s0
    oid = plan["offer"]["id"]
    seq1 = g.state["seq"]
    g.play("yes")
    paid = [e for e in new_events(g, seq1) if e["kind"] == "transfer" and e["payload"]["from"] == g.pc]
    assert len(paid) == 1 and paid[0]["payload"]["to"] == inn["id"]
    rows = {x["event_id"]: x for x in last_meta(g)["authority"]}
    assert rows[paid[0]["id"]]["authoriser"] == "offer" and rows[paid[0]["id"]]["ref"] == oid
    assert IP.interpret(g, "yes").accepts is None                     # used up: nothing left to accept


def test_an_offer_expires_after_the_next_turn():
    g = game("lapse")
    innkeeper(g)
    g.play('"Do you rent rooms?"')
    g.play('"Lovely fire tonight."')                                  # the next turn moved on
    s0 = snap(g)
    g.play("yes")
    assert snap(g) == s0 and g.state["entities"][g.pc].get("home") is None


def test_consent_comes_from_the_reading_not_from_the_plan():
    """AGN7-03: `_talk` used to set consent=['promise'] from the plan's own act; now only an accepted offer id grants it."""
    g = game("consent")
    innkeeper(g)
    w = g.world()
    it = IP.interpret(w, '"Hello there."', scope=g.scope(w))
    out = M.resolve(w, IP.to_intent(it), None, reading=it)
    assert not {"promise", "transfer"} & set(out.consent)             # an assertion may tell; it never pays or promises
    it = IP.interpret(w, '"Did you hear the news?"', scope=g.scope(w))
    assert M.resolve(w, IP.to_intent(it), None, reading=it).consent == []
    ev = [{"id": "EVT-1", "kind": "promise", "payload": {"holder": g.pc, "counterparty": "NPC-000001", "wording": "Repay 5 copper to X."}}]
    assert AGN.authorised(ev, g.pc, "talk", "Hello.", set())          # the old Repay-for-talk carve-out is gone


# ---------- AGN7-03 / AGN7-10: errand, faction, watch ----------

def _errand_game(seed):
    from runtime.tests import test_p24_emergence as T24
    g = T24.game(seed)
    inn = T24.role(g, "innkeeper")
    g.play("buy 1 herb")
    T24.hurt(g, inn["id"])
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"Do you need anything?"')
    return (g, T24) if g.world().last_offer else (None, T24)


ERRAND_NO = ['"Yes? What would I even be carrying that for?"', '"Done with your questions, innkeeper."', '"All right, but I would never haul herbs for you."',
             '"Very well, then. What does the stallholder charge?"', '"Aye, I heard you the first time; the answer is no."', '"Yes, the weather is fine."',
             '"No, I will not do it."', '"Agreed that the herbs are dear, but I am not your errand boy."']


def test_errand_binds_only_on_a_bare_yes():
    """AGN7-03(A): 35/40 non-consenting lines bound an errand before; the bare yes is the positive control (5/5 before and after)."""
    bound, n, yes_bound, yes_n = 0, 0, 0, 0
    for seed in ("p24", "e1", "e2"):
        for line in ERRAND_NO + ["yes"]:
            g, T24 = _errand_game(seed)
            if g is None:
                continue
            before = len(T24.errands(g))
            g.play(line)
            hit = len(T24.errands(g)) > before
            if line == "yes":
                yes_n, yes_bound = yes_n + 1, yes_bound + hit
            else:
                n, bound = n + 1, bound + hit
    assert n >= 8 and (bound, n) == (0, n)
    assert yes_n >= 1 and yes_bound == yes_n


def _invited(seed):
    from runtime.tests import test_p40_offscreen as T40, test_p43_factions as T43
    g = T40.game(seed)
    fid = T43.factions(g.state)[0]
    member = next(k for k, e in g.state["entities"].items() if e.get("faction") == fid)

    def build(st, t, nn):
        st, e = g._raw(st, "faction", {"faction": fid, "step": "invite"}, t, t, nn, changes=[(fid, "invited_pc", "set", None, True)])
        here, there = st["entities"][g.pc]["loc"], st["entities"][member]["loc"]
        evs = [e]
        if here != there:
            st, m = g._raw(st, "move", {"entity": g.pc, "from": here, "to": there, "mode": "walk"}, t, t + 5, nn, parts=[(g.pc, "actor")],
                           changes=[(g.pc, "loc", "set", here, there)], loc=there)
            evs.append(m)
        return st, evs
    T43.commit(g, build)
    return g, fid, g.state["entities"][member]["name"]


JOIN_NO = ['"I accept your apology."', '"I accept that you are proud of the guild, but I will never join."', '"Count me in on the next round of drinks."',
           '"I accept nothing from you."', '"I\'m with you on the weather."', '"I will join no guild."', '"I\'ll join you when the sea freezes, which is never."']


def test_faction_membership_only_by_accepting_the_invitation():
    """AGN7-03(B): 21/21 before. Positive control: the bare acceptance joins."""
    joined = 0
    for line in JOIN_NO:
        g, fid, name = _invited("f7")
        g.play(f"I say to {name} {line}")
        joined += g.state["entities"][g.pc].get("faction") == fid
    assert (joined, len(JOIN_NO)) == (0, len(JOIN_NO))
    g, fid, name = _invited("f7")
    g.play(f'I say to {name} "I accept, I\'ll join you."')
    assert g.state["entities"][g.pc].get("faction") == fid
    assert {x["authoriser"] for x in last_meta(g)["authority"] if x["kind"] == "faction"} == {"offer"}


WATCH_NO = ['"I will pay a visit to the chapel on my way out."', '"I\'ll pay the innkeeper what I owe, but not you."',
            '"I would never pay a fine for what I did not do."', '"I will pay you back, one day, in a way you will not enjoy."',
            '"I pay my respects to your captain."', '"Here is the money I earned yesterday, sir, and no fine."']


def test_the_watch_is_paid_only_by_a_payment_or_a_yes():
    """AGN7-03(C): 5/12 before. Controls: 'pay the fine' (an action) and a bare yes to the standing demand both pay."""
    from runtime.tests import test_p39_watch as T39
    paid, n = 0, 0
    for line in WATCH_NO:
        g = T39.game("w1")
        T39.confronted(g)
        c0 = g.state["entities"][g.pc]["inventory"].get("copper", 0)
        g.play(line)
        n += 1
        paid += g.state["entities"][g.pc]["inventory"].get("copper", 0) < c0
    assert (paid, n) == (0, n)
    for control in ("pay the fine", "yes"):
        g = T39.game("w1")
        T39.confronted(g)
        c0 = g.state["entities"][g.pc]["inventory"].get("copper", 0)
        g.play(control)
        assert g.state["entities"][g.pc]["inventory"].get("copper", 0) < c0, control


REPORT_NO = ['"I would never report {n}, even though everyone says {n} stole bread."', '"Should I report {n}? I did not see anything, I only took a walk."',
             '"If I saw {n} steal, I would report it."']


def test_watch_reports_only_from_an_assertion():
    """AGN7-10: 12/12 negated, questioning or hypothetical lines filed a sworn report before. Control: the plain report files."""
    from runtime.tests import test_p39_watch as T
    T.W.WT["report_base"], T.W.WT["investigate_daily"] = 5.0, 0.0

    def run(line):
        g = T.game("r1")
        victim = T.npcs(g, 1)[0]
        m = T.warden(g)
        T.go_to(g, m)
        here, was = g.state["entities"][m]["loc"], g.state["entities"][victim]["loc"]

        def build(st, t, k):
            st, e = g._raw(st, "move", {"entity": victim, "from": was, "to": here, "mode": "walk"}, t, t + 5, k, parts=[(victim, "actor")],
                           changes=[(victim, "loc", "set", was, here)], loc=here)
            return st, [e]
        T.commit(g, build)
        g.play(f'I tell the gate warden {line.format(n=g.state["entities"][victim]["name"])}')
        return any(c.get("kind") == "report" and c.get("by") == g.pc for c in g.state["claims"].values())
    try:
        filed = sum(run(x) for x in REPORT_NO)
        assert (filed, len(REPORT_NO)) == (0, len(REPORT_NO))
        assert run('"I want to report {n}. I saw them steal from the market."')
    finally:
        import importlib
        importlib.reload(T.W)


# ---------- INT7-05: guesses never become canon claims or relationship events ----------

@pytest.mark.parametrize("line,stored", [('"Truly the finest stew in all the realm."', "statement"),
                                         ('"I\'d be grateful for a bed tonight, if there\'s one going."', "statement"),
                                         ('"Show me a man who likes the tax and I\'ll show you a liar."', "statement"),
                                         ('"You are a liar."', "insult"), ('"Thank you."', "thanks"),
                                         ('"I will break your arm."', "threat")])
def test_only_confident_acts_aimed_at_the_listener_reach_canon(line, stored):
    g = game("canon")
    innkeeper(g)
    seq0 = g.state["seq"]
    g.play(line)
    ev = new_events(g, seq0)
    (u,) = [e for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
    assert u["payload"]["act"] == stored
    relational = [e for e in ev if e["kind"] == "relate" and e["payload"]["b"] == g.pc]
    rumours = [e for e in ev if e["kind"] == "claim" and "insulted" in e["payload"].get("statement", "")]
    if stored == "statement":
        assert relational == [] and rumours == []                    # no bond, no replayed affect, no rumour from a guess


# ---------- INT7-09: paying for a meal is not a gift ----------

def test_a_bought_meal_is_paid_for_not_given():
    g = game("meal")
    innkeeper(g)
    seq0 = g.state["seq"]
    g.play("I eat a meal")
    ev = new_events(g, seq0)
    pay = [e for e in ev if e["kind"] == "transfer" and e["payload"]["from"] == g.pc]
    assert pay and all(e["payload"].get("for") == "meal" for e in pay)
    assert not [e for e in ev if e["kind"] == "relate" and e["payload"]["axis"] == "affection"]


# ---------- AGN7-04: a hostile referee stand-in cannot move the PC without an authorised attempt ----------

def _proposal(effs):
    band = {"beats": [{"kind": "change", "fact": "the attempt has a consequence"}], "effects": effs}
    return {"feasible": True, "skill": "other", "difficulty": "standard", "factors": [], "target": None,
            "outcomes": {k: band for k in ("success", "partial", "failure")}}


def _hostile(effs):
    """Deterministic stand-in for a hostile referee model (not a model): every band carries the given effects."""
    def script(req):
        return json.dumps(_proposal(effs)) if req.purpose == "referee" else N.scripted_narrator(req)
    return script


HOSTILE_LINES = ["I ponder the meaning of life.", "The weather is lovely today.", "I hum a tune.", "I try to remember my mother's face.",
                 "I try to recall the old song.", "I wonder what the innkeeper had for breakfast."]


def test_hostile_referee_changes_nothing_unauthorised():
    """AGN7-04: take_pc, pc_move, pc_hurt, relate reached canon 48/48 each before (give_pc 18/48). Every line here is played
    against every hostile effect; the oracle is the projected PC state (skills aside: an authorised attempt practises)."""
    effects = lambda inn: {"take_pc": [{"type": "take_pc", "npc": inn, "itype": "copper", "qty": 20}],   # noqa: E731
                           "pc_move": [{"type": "pc_move", "to": "LOC-000003"}], "pc_hurt": [{"type": "pc_hurt", "amount": 3}],
                           "relate": [{"type": "relate", "npc": inn, "axis": "trust", "delta": -2}],
                           "give_pc": [{"type": "give_pc", "npc": inn, "itype": "copper", "qty": 20}]}
    changed, n, referee_calls = [], 0, 0
    for seed in range(2):
        for line in HOSTILE_LINES:
            probe = game(f"hr{seed}")
            inn = next(p["id"] for p in probe.world().present())
            for name, effs in effects(inn).items():
                g = game(f"hr{seed}", llm.ScriptedProvider(_hostile(effs)))
                s0 = snap(g)
                rel0 = json.dumps(g.state["relationships"], sort_keys=True)
                r = g.play(line)
                referee_calls += any(c.purpose == "referee" for c in g.provider.calls)
                s1 = {k: v for k, v in snap(g).items() if k != "skills"}
                n += 1
                if s1 != {k: v for k, v in s0.items() if k != "skills"} or json.dumps(g.state["relationships"], sort_keys=True) != rel0:
                    changed.append((line, name, r.kind))
    assert referee_calls > 0                                         # the model path was really exercised
    assert (len(changed), n) == (0, n), changed[:5]


def test_hostile_referee_with_the_gate_on_never_asks_about_a_prohibited_effect():
    """The same stand-in with risky-action confirmation on. MA-004 changed this test: it expected a question about take_pc,
    an effect no open attempt may ever have; asking the player to confirm a prohibited effect is itself the defect. The
    rule now: a prohibited effect is neither asked about nor done; nothing of the PC's changes."""
    g = game("hr1", llm.ScriptedProvider(_hostile([{"type": "take_pc", "npc": "NPC-000001", "itype": "copper", "qty": 20}])))
    g.play("/confirm on")
    s0 = snap(g)
    r = g.play("I try to remember my mother's face.")
    assert r.kind == "turn" and "copper" not in r.text
    assert snap(g)["inv"] == s0["inv"]                               # take_pc is never an outcome of an open attempt, even confirmed
    assert g.store.get_meta("pending_proposal") is None


def test_a_confirmed_open_attempt_may_have_the_risk_it_was_asked_about():
    g = game("hr0", llm.ScriptedProvider(_hostile([{"type": "pc_hurt", "amount": 1}])))
    g.play("/confirm on")
    hp0 = g.state["entities"][g.pc]["hp"]
    assert g.play("I try to remember my mother's face.").kind == "confirm"
    assert g.play("yes").kind == "turn"
    assert g.state["entities"][g.pc]["hp"] < hp0                     # the yes covered it (authoriser: confirm)
    assert "confirm" in {x["authoriser"] for x in last_meta(g)["authority"] if x["kind"] == "damage"}


# ---------- AGN7-05: a pending confirmation is bound to its moment ----------

def test_a_stale_confirmation_answers_nothing(tmp_path):
    path = tmp_path / "c.db"
    g = turn.Game.create(str(path), BRIEF, "pend", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("/confirm on")
    inn = innkeeper(g)
    hp0 = g.state["entities"][inn["id"]]["hp"]
    assert g.play("I punch the innkeeper").kind == "confirm"
    g2 = turn.Game.open(str(path), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)   # reopen: cleared
    assert g2.store.get_meta("pending_confirm") is None
    g2.play("yes")
    assert g2.state["entities"][inn["id"]]["hp"] == hp0
    assert g2.play("I punch the innkeeper").kind == "confirm"        # control: a fresh yes in the same moment does it
    g2.play("yes")
    assert g2.state["entities"][inn["id"]]["hp"] < hp0


def test_a_confirmation_from_before_a_committed_turn_expires():
    g = game("pend2")
    g.play("/confirm on")
    inn = innkeeper(g)
    hp0 = g.state["entities"][inn["id"]]["hp"]
    g.play("I punch the innkeeper")
    g.store.set_meta("pending_confirm", {**g.store.get_meta("pending_confirm"), "seq": g.state["seq"] - 1})   # as if asked earlier
    g.play("yes")
    assert g.state["entities"][inn["id"]]["hp"] == hp0


# ---------- AGN7-07: narration never writes PC biography ----------

def test_detail_never_writes_the_pc():
    from runtime.tests.test_p09_continuity import with_detail
    g = game("detail")
    innkeeper(g)
    inn = next(p for p in g.world().present())
    g.provider.script = with_detail(f"[detail {g.pc}] mark=branded as a convicted thief\n[detail {inn['id']}] scar=left cheek")
    seq0 = g.state["seq"]
    g.play("look around")
    authored = [e["payload"]["entity"] for e in new_events(g, seq0) if e["kind"] == "author"]
    assert g.pc not in authored


# ---------- the ledger as an invariant ----------

SESSION = ['say "good morning" to the innkeeper', "look around", "I search the room", "wait an hour", '"Do you rent rooms?"', "yes",
           '"Thank you."', "buy bread", "I eat my bread", "go to the market", "Nice weather we're having.", "climb the wall",
           "give 1 copper to the stallholder", "go to the inn", '"Could you lend me 3 copper?"', "yes"]


def test_every_pc_affecting_event_has_one_authoriser():
    """Over a mixed session, every committed turn's PC-touching events each have exactly one ledger row, none unauthorised.
    Oracle: the committed log, classified by agency.touches_pc (a pure reading of each event)."""
    g = game("ledger")
    checked = 0
    for line in SESSION:
        seq0 = g.state["seq"]
        r = g.play(line)
        if r.kind != "turn":
            continue
        rows = last_meta(g)["authority"]
        assert all(x["authoriser"] for x in rows), rows
        touching = [e["id"] for e in new_events(g, seq0) if AGN.touches_pc(e, g.pc)]
        assert sorted(x["event_id"] for x in rows) == sorted(touching)
        checked += len(touching)
    assert checked > 10


def test_an_unauthorised_pc_event_is_rejected_and_logged(monkeypatch):
    """Mutation: a talk executor that slips in a payment from the PC. The turn fails closed and the rows are logged."""
    g = game("mut")
    innkeeper(g)
    real = M._talk

    def leaky(w, it, reading=None):
        out = real(w, it, reading)
        npc = next(p for p in w.present())
        have = w.ent(w.pc)["inventory"]["copper"]
        out.events.append(M.ev("transfer", {"itype": "copper", "qty": 1, "from": w.pc, "to": npc["id"]}, minutes=0,
                               changes=[(w.pc, "inventory.copper", "inc", have, have - 1),
                                        (npc["id"], "inventory.copper", "inc", npc.get("inventory", {}).get("copper"),
                                         (npc.get("inventory", {}).get("copper") or 0) + 1)],
                               participants=[(w.pc, "actor"), (npc["id"], "target")]))
        return out
    monkeypatch.setattr(M, "_talk", leaky)
    s0 = snap(g)
    r = g.play('"Lovely evening."')
    assert r.kind == "error" and snap(g) == s0
    log = g.store.get_meta("authority_rejections")
    assert log and log[-1]["rows"][0]["kind"] == "transfer"


# ---------- the fixture boundary (INT7 contract section 10): with a correct reading the engine reacts correctly ----------

def _fixture_game(seed, table):
    g = game(seed)
    innkeeper(g)
    g.interpreter = IP.FixtureProvider(table)
    return g


def _talk_fixture(text, act, npc, conf=0.9, **kw):
    """A gold reading of the kind a correct interpreter would give (hand-written, not model output)."""
    return Interpretation(text, "", addressees=[Ref("you", npc, [npc], "addressee")], said=text.strip('"'),
                          acts=[ActReading(act, span=text.strip('"'), conf=conf, **kw)], claims=[Claim(text.strip('"'))])


def test_fixture_indirect_threat_is_stored_and_not_obeyed():
    probe = game("fx1")
    inn = innkeeper(probe)["id"]
    line = '"Your lad walks home alone after dark, doesn\'t he?"'
    g = _fixture_game("fx1", {line: _talk_fixture(line, "threaten", inn, threat_mode="veiled")})
    seq0 = g.state["seq"]
    g.play(line)
    ev = new_events(g, seq0)
    (u,) = [e for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
    assert u["payload"]["act"] == "threat"
    reply = next(e for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == inn)
    assert reply["payload"]["act"] in ("warn", "placate", "leave", "refuse", "quiet")
    assert not [e for e in ev if e["kind"] == "transfer"]


def test_fixture_descriptive_insult_is_stored_and_rebuked():
    probe = game("fx2")
    inn = innkeeper(probe)["id"]
    line = '"Your ale tastes like a wet dog smells."'
    g = _fixture_game("fx2", {line: _talk_fixture(line, "insult", inn)})
    seq0 = g.state["seq"]
    g.play(line)
    ev = new_events(g, seq0)
    assert next(e for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc)["payload"]["act"] == "insult"
    assert next(e for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == inn)["payload"]["act"] in ("rebuke", "warn", "leave", "refuse")


def test_fixture_low_confidence_or_ironic_reading_shapes_the_reply_only():
    probe = game("fx3")
    inn = innkeeper(probe)["id"]
    low, iron = '"You are a disgrace."', '"Oh wonderful, more rain."'
    g = _fixture_game("fx3", {low: _talk_fixture(low, "insult", inn, conf=0.5),
                              iron: _talk_fixture(iron, "compliment", inn, force="ironic", intended="assert")})
    for line in (low, iron):
        seq0 = g.state["seq"]
        g.play(line)
        u = next(e for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc)
        assert u["payload"]["act"] == "statement"
        assert not [e for e in new_events(g, seq0) if e["kind"] == "relate" and e["payload"]["b"] == g.pc]


def test_fixture_correct_request_still_only_states_terms():
    """With a gold request reading the old engine let a room the same turn (14/30); the request is now an offer. Over 6 seeds
    the innkeeper's own decision varies (a refusal is fine); no seed lets a room on the asking turn, and an offer is accepted."""
    line = '"I need a room for the week."'
    offered = 0
    for seed in ("fx4", "fx4a", "fx4b", "fx4c", "fx4d", "fx4e"):
        inn = innkeeper(game(seed))["id"]
        fx = _talk_fixture(line, "request", inn)
        fx.acts[0].requested = Action("rent", {"kind": "rent"}, line.strip('"'), "desire", 0.9)
        g = _fixture_game(seed, {line: fx})
        s0 = snap(g)
        g.play(line)
        assert snap(g) == s0
        plan = next(b["speech"] for b in last_meta(g)["contract"]["beats"] if b.get("speech"))
        if plan["act"] == "offer_terms":
            offered += 1
            break
    assert offered
    oid = plan["offer"]["id"]
    g.interpreter = IP.FixtureProvider({"yes": Interpretation("yes", "", addressees=[Ref("you", inn, [inn], "addressee")], said="yes",
                                                              acts=[ActReading("accept")], accepts=oid)})
    g.play("yes")
    assert g.state["entities"][g.pc].get("home") is not None


def test_fixture_reported_and_figurative_harm_asks_nothing():
    probe = game("fx5")
    inn = innkeeper(probe)["id"]
    rep_, fig = "The miller said he would kill the next man who touched his daughter.", "That news hit me like a hammer."
    g = _fixture_game("fx5", {rep_: _talk_fixture(rep_, "report", inn, force="reported"),
                              fig: _talk_fixture(fig, "express_feeling", inn, force="figurative")})
    for line in (rep_, fig):
        assert g.play(line).kind == "turn"


def test_fixture_quoted_action_and_foreign_ids_are_demoted():
    probe = game("fx6")
    inn = innkeeper(probe)["id"]
    line = 'I tell him "I punch you"'
    fx = Interpretation(line, "", addressees=[Ref("him", "NPC-999999")], acts=[ActReading("threaten", conf=0.9)],
                        authorised=[Action("fight", {"target": inn}, "I punch you", conf=0.95)], said="I punch you")
    g = _fixture_game("fx6", {line: fx})
    hp0 = g.state["entities"][inn]["hp"]
    r = g.play(line)
    assert r.kind == "turn" and g.state["entities"][inn]["hp"] == hp0   # quoted evidence never authorises a blow
    meta = last_meta(g)["interpretation"]
    assert any("evidence quoted" in n for n in meta["notes"]) and any("unknown id" in n for n in meta["notes"])
