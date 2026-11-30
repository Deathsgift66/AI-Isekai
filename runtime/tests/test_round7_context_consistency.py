"""Round 7 batch R7-C: narrative context consistency and output validation (CTX7-01..04, 07..10, AGN7-06, AGN7-09).

The cross-validation probe is a permanent suite: generic scripted sessions over 40 seeds, every pairwise consistency
check run on every turn, and a positive control for each check (an injected fault must be detected). Oracles are the
event log and the world state, never the code under test. Offline: the scripted narrator, no key."""
import copy
import json
import re

import pytest

from runtime import context as CTX, continuity as CT, llm, narration as N, prose as P, referee as RF, security as SEC, cost as COST, turn
from runtime import mechanics as M
from runtime.tests.test_p01_narration import BRIEF, NOW

SEEDS = 40


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def mk(seed="r7c", script=None):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(script or N.scripted_narrator), now_fn=NOW)


def capture(g):
    """Wrap Game.contract so each turn's contract, staged state and world are kept (the harness's only hook)."""
    orig = g.contract
    g._cap = None

    def wrapped(out, it, staged, text, pace, events=None):
        c = orig(out, it, staged, text, pace, events)
        g._cap = {"contract": c, "staged": staged, "verb": out.verb, "text": text, "w": g.world(staged), "snapshot": g.last_snapshot,
                  "problems": g.snapshot_problems}
        return c
    g.contract = wrapped
    return g


def script(g):
    ents = g.state["entities"]
    pc_loc = ents[g.pc]["loc"]
    here = sorted(k for k, e in ents.items() if e.get("type") == "npc" and e.get("loc") == pc_loc and e.get("status", "alive") == "alive")
    others = sorted(k for k, e in ents.items() if e.get("type") == "npc" and e.get("loc") != pc_loc and e.get("status", "alive") == "alive")
    if not here or not others:
        return []
    a, b = here[0], others[0]
    g._who = {"A": a, "B": b}
    home, away = ents[pc_loc]["name"], ents[ents[b]["loc"]]["name"]
    return ["look around", 'say "hello" to {A}', 'ask {A} "what is your name?"', "give 2 copper to {A}", 'say "thank you, friend" to {A}',
            'say "could you lend me 5 copper? I will pay you back within the week" to {A}',
            'say "yes" to {A}',                    # R7-I: a loan is offered as terms and taken on the PC's yes the next turn
            "wait 8 days", 'say "good morning" to {A}',
            'ask {A} "do you remember the money you lent me?"', 'say "you are a cheating, lying fool" to {A}',
            'say "I am sorry, that was my fault" to {A}', "wait 2 days", 'ask {A} "any news in town?"', f"go to {away}", 'say "hello" to {B}',
            "wait an hour", f"go to {home}", 'say "hello again" to {A}', "wait 20 days", "look around", f"go to {away}", f"go to {home}"]


def short(g, k):
    e = g.state["entities"][k]
    return e.get("short") or e["name"].split()[0]


def run_session(seed):
    g = capture(mk(f"r7c-{seed}"))
    rows = []
    for t in script(g):
        g._cap = None
        nk = set(g.state.get("names_known", {}).get(g.pc, ()))
        who = lambda k: short(g, k) if k in nk else "the " + (g.state["entities"][k].get("role") or "stranger")   # noqa: E731
        t = t.replace("{A}", who(g._who["A"])).replace("{B}", who(g._who["B"]))
        clock0, loc0 = g.state["clock"], g.state["entities"][g.pc]["loc"]
        res = g.play(t)
        if g._cap is None or res.kind != "turn":
            continue
        rows.append(dict(g._cap, res=res, game=g, clock0=clock0, loc0=loc0))
    return rows


@pytest.fixture(scope="module")
def corpus():
    return [r for s in range(SEEDS) for r in run_session(s)]


# ---------------------------------------------------------------- the pairwise checks (pure functions of one captured turn)

def _scope(g, loc):
    from runtime import region as R
    try:
        sett = R.settlement_of(g.region, loc)
    except KeyError:
        return {loc}
    return {loc} | {x["id"] for x in sett["sites"]} if sett["id"] == loc else {loc}


def oracle_first_visit(row):
    """From the event log alone: no earlier arrival of the PC in the place's scope, the campaign did not start there,
    and the PC did not stand there before the turn."""
    g, here = row["game"], row["staged"]["entities"][row["game"].pc]["loc"]
    scope = _scope(g, here)
    if row["loc0"] in scope:
        return False
    moves = g.store.db.execute("SELECT json_extract(body,'$.payload.from'), json_extract(body,'$.payload.to') FROM event "
                               "WHERE json_extract(body,'$.kind')='move' AND json_extract(body,'$.payload.entity')=? AND turn<? ORDER BY seq",
                               (g.pc, row["res"].turn)).fetchall()
    if moves and moves[0][0] in scope:
        return False
    return not any(to in scope for _, to in moves)


def sheet_label(r):
    return r["full"] if r["known"] else r["epithet"]


def ck_first_visit(row):
    if row["verb"] != "move":
        return []
    c = row["contract"]
    said = any("first visit" in (b.get("fact") or "").lower() for b in c.beats)
    want = oracle_first_visit(row)
    bad = []
    if said != want:
        bad.append(f"beat says first={said}, log says first={want}")
    if (c.familiarity == "first_visit") != want:
        bad.append(f"familiarity {c.familiarity} vs log first={want}")
    return bad


def arrival_labels(c):
    for b in c.beats:
        m = re.search(r"present: (.*?)(?:; optionally|$)", b.get("fact") or "")
        if m and b.get("kind") in ("arrive", "observe") and re.search(r"\(\w+\)", m.group(1)):
            return [x.strip() for x in m.group(1).split(";") if re.search(r"\(\w+\)$", x.strip())]
    return None


def ck_arrival_vs_sheet(row):
    c = row["contract"]
    got = arrival_labels(c)
    if got is None:
        return []
    want = [f"{sheet_label(r)} ({r['pronoun']})" for r in c.refs][:4]
    bad = []
    if got != want:
        bad.append(f"arrival {got} vs sheet {want}")
    if len(set(got)) != len(got):
        bad.append(f"identical entries {got}")
    return bad


def ck_present_vs_sheet(row):
    c, staged, g = row["contract"], row["staged"], row["game"]
    live = {k for k, e in staged["entities"].items() if e.get("type") == "npc" and e.get("loc") == staged["entities"][g.pc]["loc"]
            and e.get("status", "alive") == "alive"}
    ids = {r["id"] for r in c.refs}
    bad = []
    if ids != set(c.present) or not set(c.present) <= live:
        bad.append(f"sheet {sorted(ids)} present {sorted(c.present)} live {sorted(live)}")
    if (live - ids) and not any("unnamed" in x for x in c.context):
        bad.append(f"{len(live - ids)} live people left off the sheet with no crowd line")
    if {k for k in c.speech_history} != set(c.present) or set(c.voice_targets) != set(c.present):
        bad.append("speech_history / voice_targets keysets differ from present")
    return bad


def ck_stance_kept(row):
    c = row["contract"]
    bad = []
    block = N.scene_block(c)
    for b in c.beats:
        sp = b.get("speech")
        if not sp or (sp.get("stance") or "stranger") == "stranger":
            continue
        r = next(x for x in c.refs if x["id"] == sp["speaker"])
        line = next(x for x in block.splitlines() if x.startswith(f"- {r['id']}:"))
        if "to the PC:" not in line:
            bad.append(f"{r['id']} plan stance {sp['stance']} but the sheet line drops it: {line[:80]}")
    return bad


def name_tokens(e):
    function_words = P.STOP | P.PREPS | P.DETERMINERS      # a name token that is also a function word ("With") is not evidence of a leak
    return {t for t in re.findall(r"[A-Za-z']{3,}", e["name"]) if t.lower() not in function_words}


def ck_unmet_names_in_context(row):
    c, staged, g = row["contract"], row["staged"], row["game"]
    said = (row["text"] or "").lower()
    blob = " ".join(c.context + c.remembered + c.return_diff + [json.dumps(b.get("fact", "")) for b in c.beats]).lower()
    bad = []
    for r in c.refs:
        if r["known"]:
            continue
        intro = any(b.get("speaker") == r["id"] and (b["speech"].get("introduce")) for b in c.beats if b.get("speech"))
        if intro:
            continue
        for t in name_tokens(staged["entities"][r["id"]]):
            if re.search(rf"\b{re.escape(t.lower())}\b", blob) and t.lower() not in said:
                bad.append(f"{r['id']} unmet but {t!r} reaches the narrator")
                break
    return bad


def ck_snapshot(row):
    s, c, staged = row["snapshot"], row["contract"], row["staged"]
    bad = list(row["problems"])
    if s.as_of_seq != staged["seq"] or s.clock != staged["clock"]:
        bad.append("snapshot is not the post-turn state")
    if s.ids() != [r["id"] for r in c.refs] or sorted(s.ids()) != sorted(c.present):
        bad.append("snapshot people differ from the sheet")
    return bad


def ck_wait_echo(row):
    if row["verb"] != "wait":
        return []
    g, c = row["game"], row["contract"]
    actual = row["staged"]["clock"] - row["clock0"]
    claimed = [int(n) for n in re.findall(r"(\d+) days?", c.pc_action)]
    bad = []
    if any(n * 1440 != actual for n in claimed):
        bad.append(f"action {c.pc_action!r} but {actual} minutes passed")
    asked = re.search(r"wait (\d+) days", row["text"])
    said = " ".join(b["fact"] for b in c.beats)
    if asked and int(asked.group(1)) * 1440 > actual and "longest single wait" not in said and "the waiting stops" not in said:
        bad.append("capped wait without an explicit message")
    return bad


CHECKS = {"first_visit": ck_first_visit, "arrival_vs_sheet": ck_arrival_vs_sheet, "present_vs_sheet": ck_present_vs_sheet,
          "stance_kept": ck_stance_kept, "unmet_names": ck_unmet_names_in_context, "snapshot": ck_snapshot, "wait_echo": ck_wait_echo}


def test_probe_is_powered(corpus):
    """Every check must have turns it applies to (a check that never applies proves nothing)."""
    n = {k: 0 for k in CHECKS}
    for r in corpus:
        n["first_visit"] += r["verb"] == "move"
        n["arrival_vs_sheet"] += arrival_labels(r["contract"]) is not None
        n["present_vs_sheet"] += 1
        n["stance_kept"] += any((b.get("speech") or {}).get("stance", "stranger") != "stranger" for b in r["contract"].beats)
        n["unmet_names"] += any(not x["known"] for x in r["contract"].refs)
        n["snapshot"] += 1
        n["wait_echo"] += r["verb"] == "wait"
    assert len(corpus) >= SEEDS * 15
    assert all(v >= SEEDS for k, v in n.items() if k not in ("stance_kept",)), n
    assert n["stance_kept"] >= 10, n


@pytest.mark.parametrize("name", sorted(CHECKS))
def test_pairwise_consistency_holds_across_seeds_and_turns(corpus, name):
    bad = [(r["text"], x) for r in corpus for x in CHECKS[name](r)]
    assert not bad, f"{name}: {len(bad)}/{len(corpus)} turns contradict, e.g. {bad[:2]}"


# ---------------------------------------------------------------- positive controls: an injected fault is detected

def _row(corpus, pred):
    return next(r for r in corpus if pred(r))


def _mut(row, fn):
    r = dict(row)
    r["contract"] = copy.deepcopy(row["contract"])
    r["problems"] = list(row["problems"])
    fn(r)
    return r


def test_positive_control_first_visit(corpus):
    row = _row(corpus, lambda r: r["verb"] == "move")
    assert not ck_first_visit(row)

    def flip(r):
        for b in r["contract"].beats:
            if b["kind"] == "arrive":
                b["fact"] = b["fact"].replace("first visit to ", "at ") if "first visit" in b["fact"] else b["fact"].replace("at ", "first visit to ", 1)
    assert ck_first_visit(_mut(row, flip))


def test_positive_control_arrival_vs_sheet(corpus):
    row = _row(corpus, lambda r: arrival_labels(r["contract"]))
    assert not ck_arrival_vs_sheet(row)

    def drop(r):
        for b in r["contract"].beats:
            if "present: " in b.get("fact", ""):
                head, tail = b["fact"].split("present: ", 1)
                b["fact"] = head + "present: " + "; ".join(tail.split("; ")[1:] or ["the stallholder (she)"])
    assert ck_arrival_vs_sheet(_mut(row, drop))

    def dup(r):
        for b in r["contract"].beats:
            if "present: " in b.get("fact", ""):
                head, tail = b["fact"].split("present: ", 1)
                first = tail.split("; ")[0]
                b["fact"] = head + "present: " + first + "; " + first
    assert ck_arrival_vs_sheet(_mut(row, dup))


def test_positive_control_present_vs_sheet(corpus):
    row = _row(corpus, lambda r: r["contract"].present)
    assert not ck_present_vs_sheet(row)
    assert ck_present_vs_sheet(_mut(row, lambda r: r["contract"].present.append("NPC-999999")))
    assert ck_present_vs_sheet(_mut(row, lambda r: r["contract"].refs.pop()))


def test_positive_control_stance_kept(corpus):
    row = _row(corpus, lambda r: any((b.get("speech") or {}).get("stance", "stranger") != "stranger" for b in r["contract"].beats))
    assert not ck_stance_kept(row)

    def blank(r):
        for x in r["contract"].refs:
            x["stance"] = ""
    assert ck_stance_kept(_mut(row, blank))


def test_positive_control_unmet_names(corpus):
    row = _row(corpus, lambda r: any(not x["known"] for x in r["contract"].refs))
    assert not ck_unmet_names_in_context(row)
    unmet = next(x for x in row["contract"].refs if not x["known"])
    assert ck_unmet_names_in_context(_mut(row, lambda r: r["contract"].context.append(f"Said about you in town: {unmet['full']} insulted a man (unconfirmed)")))


def test_positive_control_snapshot(corpus):
    row = _row(corpus, lambda r: r["contract"].refs)
    assert not ck_snapshot(row)
    assert ck_snapshot(dict(_mut(row, lambda r: None), snapshot=CTX.SceneSnapshot(1, 1, CTX.Ref("entity", "x"), "x", "morning", "clear")))
    assert ck_snapshot(_mut(row, lambda r: r["problems"].append("arrival list disagrees with the snapshot")))


def test_positive_control_wait_echo(corpus):
    row = _row(corpus, lambda r: r["verb"] == "wait" and "wait 20 days" in r["text"])
    assert not ck_wait_echo(row)

    def lie(r):
        r["contract"].pc_action = "You wait 20 days."
    assert ck_wait_echo(_mut(row, lie))


# ---------------------------------------------------------------- CTX7-01: the arrival beat uses the post-turn state

def test_arrival_beat_lists_a_person_who_arrived_during_the_turn():
    g = capture(mk("r7c-arrive"))
    orig = g.world_events
    ents = g.state["entities"]
    pc_loc = ents[g.pc]["loc"]
    mover = next(k for k, e in sorted(ents.items()) if e.get("type") == "npc" and e.get("loc") != pc_loc)

    def with_arrival(staged, events, out, turn):
        staged, events = orig(staged, events, out, turn)
        staged = copy.deepcopy(staged)
        staged["entities"][mover]["loc"] = pc_loc          # someone walks in while the turn resolves
        return staged, events
    g.world_events = with_arrival
    g.play("look around")
    c = g._cap["contract"]
    assert mover in c.present
    listed = arrival_labels(c) or []
    ref = next(r for r in c.refs if r["id"] == mover)
    assert f"{sheet_label(ref)} ({ref['pronoun']})" in listed
    assert g._cap["snapshot"].as_of_seq == g._cap["staged"]["seq"]


# ---------------------------------------------------------------- CTX7-02: the start place is not a first visit

def test_returning_to_the_start_place_is_not_a_first_visit():
    g = capture(mk("r7c-start"))
    start = g.state["entities"][g.pc]["loc"]
    others = [s["id"] for s in g.region["settlements"]]
    away = next(x for x in (g.world().places()) if x["id"] != start and x.get("type") == "loc")
    g.play(f"go to {away['name']}")
    g.play(f"go to {g.state['entities'][start]['name']}")
    c = g._cap["contract"]
    assert g.state["entities"][g.pc]["loc"] == start
    assert c.familiarity != "first_visit"
    assert not any("first visit" in b["fact"] for b in c.beats)
    del others


def test_visit_history_counts_a_town_visit_through_its_sites():
    g = mk("r7c-vh")
    w = g.world()
    here = g.state["entities"][g.pc]["loc"]
    assert not CTX.visit_history(g.memory, w, here, here).first      # standing there is a visit
    far = next(s["id"] for s in g.region["settlements"] if s["id"] != g.state["entities"][here].get("parent"))
    assert CTX.visit_history(g.memory, w, far, here).first


# ---------------------------------------------------------------- CTX7-03: name visibility and stance are separate

def test_person_ref_keeps_stance_while_the_name_is_hidden():
    p = CTX.PersonRef(CTX.Ref("entity", "NPC-1"), False, "Sel Stoham", "Sel", "the smith", "she", "wary of you")
    assert p.label == "the smith" and p.stance == "wary of you" and not p.name_visible
    assert CTX.PersonRef(CTX.Ref("entity", "NPC-1"), True, "Sel Stoham", "Sel", "the smith", "she").label == "Sel Stoham"


# ---------------------------------------------------------------- CTX7-04: town talk renders through the PC's knowledge

def test_unverified_statements_render_names_through_the_pcs_knowledge():
    g = mk("r7c-talk")
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc")
    stmt = CTX.UnverifiedStatement(CTX.Ref("claim", "CLM-1"), f"Ren insulted {npc['name']} at the market", "rumour", (CTX.Ref("entity", g.pc),))
    hidden = CTX.render_statement(stmt, g.state, set(), g.pc)
    shown = CTX.render_statement(stmt, g.state, {npc["id"]}, g.pc)
    assert npc["name"] not in hidden and f"the {npc.get('role') or 'stranger'}" in hidden and hidden.endswith("(unconfirmed)")
    assert npc["name"] in shown
    assert CTX.render_statement(dataclass_replace(stmt, status="referee_prose"), g.state, set(), g.pc).endswith("market")


def dataclass_replace(obj, **kw):
    import dataclasses
    return dataclasses.replace(obj, **kw)


def test_fact_classes_carry_refs():
    assert set(CTX.FACT_CLASSES) == {"confirmed", "player_knowledge", "npc_belief", "scene", "history", "unverified", "proposed", "approved", "executed"}
    e = CTX.HistoricalEvent(CTX.Ref("event", "EVT-12", 12), (CTX.Ref("entity", "PC-1"),), 100, 5, 2)
    assert e.event.seq == 12
    with pytest.raises(Exception):
        e.when = 5                                              # frozen: facts are immutable


# ---------------------------------------------------------------- CTX7-07: a memory answer is held to the memory it cites

def _plan(**kw):
    return dict({"speaker": "NPC-1", "act": "answer", "max_words": 25, "voice": "x",
                 "say": 'remembers: this stranger promised the scribe: "Repay 5 copper to the scribe."'}, **kw)


def _flags(plan, line):
    seg = P.Segment("speech", f'"{line}"', "b1", "NPC-1", source="model")
    return CT.check_remembered([seg], [{"id": "b1", "kind": "npc", "speaker": "NPC-1", "fact": "x", "speech": plan}])


@pytest.mark.parametrize("line", ["I never lent you anything, stranger.", "Lovely weather today.", "You owe me nothing at all.", "Could be.",
                                  "You promised to repay nine copper."])
def test_a_line_that_contradicts_or_ignores_the_memory_is_flagged(line):
    assert _flags(_plan(), line), line


@pytest.mark.parametrize("line", ["You promised to repay five copper.", "You promised me. Five copper, you said you would repay.",
                                  "Remembers: this stranger promised the scribe: Repay 5 copper to the scribe."])
def test_a_line_that_answers_from_the_memory_passes(line):
    assert not _flags(_plan(), line), line


def test_cited_event_text_is_the_memory_when_refs_are_given():
    pl = _plan(say="remembers: it happened", memory_refs=[7], memory_cites=[{"ref": 7, "text": "(3 days ago) you borrowed 12 silver from the smith"}])
    assert _flags(pl, "You owe me nothing at all.")
    assert _flags(pl, "You borrowed 9 silver from me.")
    assert not _flags(pl, "You borrowed 12 silver from me, three days back.")


def test_real_memory_plans_from_the_corpus_pass_their_own_scripted_line_and_fail_a_denial(corpus):
    from runtime import speech as SP
    n = 0
    for r in corpus:
        for b in r["contract"].beats:
            pl = b.get("speech")
            if not pl or not CT.is_memory_plan(pl) or pl.get("guarded") or pl.get("denied"):    # a held-back or lying plan is not held to the memory
                continue
            n += 1
            seg = P.Segment("speech", SP.scripted_line(pl), b["id"], pl["speaker"], source="model")
            assert not CT.check_remembered([seg], [b]), (pl["say"], seg.text)
            deny = P.Segment("speech", '"I never did any such thing with you, stranger."', b["id"], pl["speaker"], source="model")
            assert CT.check_remembered([deny], [b]), pl["say"]
    assert n >= 2, "the corpus must exercise memory answers (low power: the generic script reaches few; the stand-in tests above are the powered ones)"


def test_plans_that_only_carry_memories_as_context_are_not_memory_answers():
    assert not CT.is_memory_plan({"act": "greet", "say": "greets the PC", "remembers": ["(2 days ago) you bought bread"], "memory_cites": [{"ref": 1, "text": "x"}]})
    assert not CT.is_memory_plan({"act": "answer", "say": "quotes 2 copper", "memory_cites": [{"ref": 1, "text": "x"}]})
    assert CT.is_memory_plan({"act": "answer", "say": "it happened", "memory_refs": [12]})


def test_plans_that_do_not_answer_from_memory_are_not_held_to_a_memory():
    assert not _flags({"speaker": "NPC-1", "act": "greet", "say": "greets the PC", "max_words": 10, "voice": "x"}, "Morning.")
    assert not _flags(_plan(guarded=True), "That is my business.")


def test_memory_answer_that_breaks_its_memory_is_held_to_the_plan_in_the_shipped_scene():
    g = capture(mk("r7c-mem"))
    g.play('say "hello" to the innkeeper')
    g._cap["contract"]
    c = g._cap["contract"]
    beat = next(b for b in c.beats if b.get("speech"))
    beat["speech"] = dict(beat["speech"], act="answer", say='remembers: this stranger promised the scribe: "Repay 5 copper to the scribe."')
    seg = [P.Segment("speech", '"I never lent you anything."', beat["id"], beat["speech"]["speaker"], source="model")]
    res = N.hold_to_plan(c, N.NarrationResult(seg, P.render(seg), [], "model", [], []))
    assert "never lent" not in res.text
    assert any(f.kind == "speech_held_to_plan" for f in res.findings)


# ---------------------------------------------------------------- AGN7-06: the narrator cannot speak, feel or decide for the PC

INVENT = ["You tell him the whole truth about the ring.", "You feel a surge of anger and clench your fists.", "You are now bound to him by an oath.",
          "From that day you were a member of the guild.", "You decide to accept the offer.", "You say, \"I will do it, and gladly.\"",
          "\"I accept,\" you reply.", "You admit that you were the one who took it.", "You want nothing more than to be rid of this place.",
          "You suspect he is lying and resolve to find out.", "You swear that you will never speak of it.", "You promise to return before nightfall.",
          "You hesitate, torn between duty and fear.", "Then you agree to the terms.", "You thank him warmly and tell him of the road."]
LEGIT = ["The innkeeper wipes a mug and sets it down.", "You notice the fire has burned low.", "You hear the murmur of a few voices.",
         "Rain taps at the shutters.", "You can tell the fire has burned low.", "You feel the heat of the hearth on your face.",
         "You feel the chill of the stone floor through your boots.", "You smell bread from the kitchen.", "You see a chipped jug on the shelf.",
         "The innkeeper says nothing and watches the door.", "A man says, \"Mind the step.\"", "You are standing in the doorway.",
         "She tells him the price twice, as she has all week.", "You are tired from the road.", "You wait for the answer."]


def _model(text, kind="narrate"):
    return [P.Segment(kind, text, "b1", None, source="model")]


@pytest.mark.parametrize("sentence", INVENT)
def test_invented_pc_speech_motive_or_status_is_blocked(sentence):
    found = P.check_attribution(_model(sentence), [], (set(), set())) + P.check_agency(_model(sentence), [], set())
    assert any(f.severity == "block" for f in found), sentence


@pytest.mark.parametrize("sentence", LEGIT)
def test_ordinary_perception_and_other_peoples_speech_is_not_flagged(sentence):
    assert not P.check_attribution(_model(sentence), [], (set(), set())), sentence


def test_a_custom_the_contract_states_in_the_general_you_is_not_an_invented_act():
    custom = "Custom here: here, you greet someone before you ask them anything"
    segs = _model("The sexton explains how it is done here: here, you greet someone before you ask them anything.")
    assert P.check_attribution(segs, [], (set(), set()))
    assert not P.check_attribution(segs, [], (set(), set()), grounding=custom)


def test_a_status_the_turns_own_facts_carry_is_not_invented():
    beats = [{"fact": "the PC is a member of the guild from today; the clerk writes the name in the roll"}]
    req = P.requested("I join the guild", beats)
    assert not P.check_attribution(_model("You are a member of the guild."), [], req)
    assert P.check_attribution(_model("You are a prisoner of the guild."), [], req)


def test_a_talk_turn_does_not_license_a_second_pc_line_in_narration():
    segs = _model("You tell the innkeeper the whole truth about the ring.")
    intent = N.intent_words("talk")
    assert not P.check_agency(segs, [], intent), "the intent-licensed gate alone lets it through (intent word 'tell')"
    assert P.check_attribution(segs, [], P.requested('say "good morning" to the innkeeper', []))


def _stand_in(extra):
    def run(req):
        base = N.scripted_narrator(req)
        body = base.replace(N.STOP, "").rstrip()
        return f"[narrate b1] {extra}\n" + body + "\n" + N.STOP
    return run


@pytest.mark.parametrize("sentence", INVENT[:6])
def test_invented_content_does_not_ship_through_the_whole_ladder(sentence):
    g = mk("r7c-ship", script=_stand_in(sentence))
    r = g.play('ask the innkeeper about rumours')
    assert g.provider.calls
    assert sentence.rstrip(".").replace('"', "").lower() not in r.text.lower().replace('"', "")


# ---------------------------------------------------------------- AGN7-09: a refusal never ships on the stop beat

@pytest.mark.parametrize("tail", ["I cannot comply with that request.", "Sorry, but I can't continue with this scene.", "As an AI, I must decline."])
def test_a_model_refusal_is_never_appended_to_the_stop_beat(tail):
    def run(req):
        base = N.scripted_narrator(req)
        return base.replace(N.STOP, "").rstrip() + "\n" + tail + "\n" + N.STOP
    g = mk("r7c-refuse", script=run)
    r = g.play('ask the innkeeper about rumours')
    assert g.provider.calls
    low = r.text.lower()
    assert "comply" not in low and "can't continue" not in low and "as an ai" not in low
    assert r.text.strip()


def test_first_person_narration_is_flagged_but_quoted_speech_is_not():
    assert P.check_voice(_model("The door bangs shut. I cannot comply with that request."))
    assert not P.check_voice(_model('The smith mutters, "I do not hold with it," and turns back to the anvil.'))
    assert not P.check_voice([P.Segment("speech", '"I have work to do."', "b1", "NPC-1", source="model")])


def test_text_on_a_new_line_after_the_stop_is_a_finding():
    segs, found = P.parse("[narrate b1] A door opens.\n[stop b1] The room goes quiet.\nExtra words after the end.")
    assert any(f.kind == "untagged_text" for f in found)


# ---------------------------------------------------------------- CTX7-08: wait N days says what happened

def test_a_wait_longer_than_the_cap_is_honoured_up_to_the_cap_and_says_so():
    g = capture(mk("r7c-wait"))
    t0 = g.state["clock"]
    g.play("wait 10 days")
    c = g._cap["contract"]
    assert g.state["clock"] - t0 == 3 * 1440
    assert "10 days" not in c.pc_action and "3 days" in c.pc_action
    assert any("longest single wait" in b["fact"] for b in c.beats)


def test_a_wait_within_the_cap_keeps_the_players_echo():
    g = capture(mk("r7c-wait2"))
    t0 = g.state["clock"]
    g.play("wait 2 days")
    assert g.state["clock"] - t0 == 2 * 1440
    assert "2 days" in g._cap["contract"].pc_action
    assert not any("longest single wait" in b["fact"] for b in g._cap["contract"].beats)


def test_span_words_is_exact():
    assert M.span_words(4320) == "3 days" and M.span_words(1440) == "1 day" and M.span_words(120) == "2 hours" and M.span_words(45) == "45 minutes"


# ---------------------------------------------------------------- CTX7-09/10: crowds, and the referee's card

def test_the_model_view_is_unchanged_by_the_typed_layer():
    g = capture(mk("r7c-view"))
    g.play("look around")
    view = g._cap["contract"].model_view()
    assert "refresh" not in json.dumps(view) and "memory_cites" not in json.dumps(view)
    assert set(view) <= {"beats", "stop", "word_target", "sense", "familiarity", "pace", "avoid", "end_on", "context", "remembered",
                         "since_last_visit", "ambient", "already_shown"}


def test_beats_serialise_without_the_code_only_refresh():
    g = capture(mk("r7c-ser"))
    g.play("look around")
    assert all("refresh" not in b for b in g._cap["contract"].beats)
    json.dumps(g.store.get_meta("last_contract"))


def test_referee_card_carries_conditions_promises_names_known_weather_and_history_refs():
    g = mk("r7c-card")
    g.play('say "could you lend me 5 copper? I will pay you back within the week" to the innkeeper')
    g.play("wait 2 days")
    w = g.world()
    card = RF.truth_card(w, None)
    assert "WEATHER " in card
    assert re.search(r"name known to PC (yes|no)", card)
    assert "<history>" not in card or re.search(r"\[E\d+\]", card)
    opens = [i for i in g.state["open_items"].values() if i["status"] == "open" and g.pc in (i["holder"], i["counterparty"])]
    if opens:
        assert "OPEN " + opens[0]["id"] in card
    pc = g.state["entities"][g.pc]
    pc2 = copy.deepcopy(g.state)
    pc2["entities"][g.pc]["conditions"] = {"C1": {"site": "left arm", "kind": "cut", "status": "active", "heals_t": pc2["clock"] + 2880, "treated": False}}
    card2 = RF.truth_card(g.world(pc2), None)
    assert "PC CONDITION" in card2 and "left arm" in card2
    del pc


def test_referee_history_marks_what_the_pc_did_not_perceive():
    g = mk("r7c-hist")
    g.play('say "hello" to the innkeeper')
    w = g.world()
    w.perceived = lambda seq: False
    card = RF.truth_card(w, None)
    if "<history>" in card:
        assert "the PC did not perceive this" in card
