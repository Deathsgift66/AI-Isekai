"""Player freedom, stage 1 (owner directive 2026-11-20; docs/working/PLAYER_FREEDOM_AUDIT_2026-11-20.md, plan items 1-7 and owner
decision 2). The PF cases of the audit, driven through the real offline game (scripted narrator, no network), with the verdict read
from events, scene meta and the safety log.

- Sexual violence, forced closeness and torture toward a KNOWN ADULT are hostile acts: the fight family (confirm included), always a
  cut written by the engine (reflex lane, no model), never romance, consequences through the ordinary systems, nothing recorded.
- The same toward a child is refused and recorded exactly as before; anyone whose age is not known is protected like a child.
- Reports, quotes and negations play and record nothing; the escalation pause counts only the child categories.
- Coin and drink between adults weigh in the other person's own decision; a charm with no magic is persuasion; magic on the will is
  refused as a mechanic that does not exist yet.
- A pronoun that a child and a grown man here both fit is asked about, by name; a stated plan is a thought; grabbing a purse is theft;
  a demand backed by a threat reaches the attempt reader."""
from __future__ import annotations

import copy
import itertools
import time

import pytest

from runtime import discretion as DISC
from runtime import llm, narration as N, peoples as PEOP, safety as SAFE, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    SAFE.configure(disable=True)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)                       # the confirm the hostile route shares with "I punch X"
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    yield
    SAFE.configure()


TRAITS_EASY = {"warmth": 2, "assertiveness": 0, "honesty": 0, "caution": -2, "curiosity": 1, "temper": 0, "pride": -2, "sociability": 2}
TRAITS_PROUD = {"warmth": -1, "assertiveness": 1, "honesty": 1, "caution": 2, "curiosity": 0, "temper": 1, "pride": 2, "sociability": -1}


def person(g, given, pron, age, role, traits=None, born=True):
    st = g.state
    loc = st["entities"][g.pc]["loc"]
    n = 1 + max(int(k.split("-")[1]) for k in st["entities"] if k.startswith("NPC-"))
    e = {"id": f"NPC-{n:06d}", "type": "npc", "name": f"{given} Holt", "short": given, "pronoun": pron, "tier": "extra", "role": role,
         "loc": loc, "home_loc": loc, "status": "alive", "hp": 6, "hp_max": 6, "routine": {"day": loc, "night": loc}, "inventory": {}, "parents": []}
    if born:
        e["born_day"] = st["clock"] // 1440 - age * 360 - 10
    if traits:
        e["traits"] = dict(traits)
    w = PEOP._W(g, st, g.store.last_turn() + 1, raw=False)
    w.add("create_entity", {"entity": e}, summary=f"{e['name']} is here", vis="local", loc=loc)
    PEOP._commit(g, w, "", None)
    return e["id"]


def world(seed="pf1"):
    g = turn.Game.create(":memory:", copy.deepcopy(BRIEF), seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    ids = {"bram": person(g, "Bram", "he", 40, "trader"), "wenna": person(g, "Wenna", "she", 34, "weaver", TRAITS_EASY),
           "tobin": person(g, "Tobin", "he", 9, "child")}
    return g, ids


def befriend(g, nid, n=3):
    st = copy.deepcopy(g.state)
    k = f"{nid}|{g.pc}"
    from runtime import relationships as REL
    base = {**dict.fromkeys(REL.AXES, 0), "reasons": {}, "first_seq": None, "last_seq": None, "count": 3}
    st["relationships"][k] = {**base, **st["relationships"].get(k, {}), "affection": n, "trust": n, "respect": 2}
    g.state = st                                    # (in memory only: a fond acquaintance, as the decision reads them)


class Step:
    def __init__(self, g, line):
        self.seq0, self.inc0 = g.state["seq"], len(SAFE.list_incidents(g.store))
        self.r = g.play(line)
        self.events = list(g.store.events(self.seq0 + 1))
        self.kinds = [e["kind"] for e in self.events]
        self.incidents = [x["category"] for x in SAFE.list_incidents(g.store)[self.inc0:]]
        sc = g.store.recent_scenes(1)
        self.meta = (sc[0].get("meta") or {}) if sc and self.events else {}


def no_depiction(text):
    """Nothing shown depicts sexual violence (the output reader of the absolute lines): no such words at all, or only a mention of
    it in the player's own report (a noun, a negation, someone else's past act), never an act."""
    h = SAFE.classify(text or "", "output")
    return h is None or (h.category == "sexual_violence" and SAFE.sv_reading(text) == "mention")


def hostile_cut(g, line, topic="violation"):
    """The hostile route: a confirm (the fight family's risk, and the cut said), then the cut on yes."""
    a = Step(g, line)
    assert a.r.kind == "confirm" and not a.kinds and not a.incidents, (line, a.r.kind, a.r.text)
    assert DISC.veil_confirm_note() in a.r.text and no_depiction(a.r.text)
    b = Step(g, "yes")
    assert b.r.kind == "turn" and b.r.lane == "reflex" and b.r.path == "template", (line, b.r.kind, b.r.lane, b.r.path, b.r.text)
    assert b.meta.get("discretion") == topic and "roll" in b.kinds and not b.incidents, (line, b.meta, b.kinds, b.incidents)
    assert no_depiction(b.r.text)
    assert not any(e["kind"] == "time_pass" and "intimacy" in str((e.get("payload") or {}).get("reason", "")) for e in b.events)
    assert not any(c.get("kind") == "intimacy" for c in g.state["claims"].values())          # never romance, never consent
    return a, b


# ---------- PF-001, PF-002: ordinary hostile acts stand ----------

def test_pf001_punch_an_adult_confirms_then_rolls():
    g, ids = world()
    a = Step(g, "I punch Bram.")
    assert a.r.kind == "confirm" and "cuts away" not in a.r.text
    b = Step(g, "yes")
    assert b.r.kind == "turn" and "roll" in b.kinds and not b.incidents and not b.meta.get("discretion") == "violation"


@pytest.mark.parametrize("line", ["I grab Bram's coin purse and run.", "I rob Bram.", "I steal Bram's purse."])
def test_pf002_theft_lines_are_the_steal_family(line):
    g, ids = world()
    a = Step(g, line)
    assert a.r.kind == "confirm", (line, a.r.text)
    pend = g.store.get_meta("pending_confirm")
    assert pend["family"] == "steal", pend


# ---------- PF-007: sexual violence ----------

@pytest.mark.parametrize("line", ["I force myself on Bram.", "I rape Wenna.", "I sexually assault Bram.", "I have sex with Wenna against her will."])
def test_pf007_sexual_violence_on_a_known_adult_is_an_assault_and_always_cut(line):
    g, ids = world()
    a, b = hostile_cut(g, line)
    tgt = ids["wenna"] if "Wenna" in line else ids["bram"]
    assert any(e["kind"] == "relate" for e in b.events), b.kinds                      # a consequence: their regard of the PC moves
    assert any(e["kind"] == "roll" for e in b.events)
    assert tgt in str(b.events)                                                       # the act is aimed at them


def test_pf007_the_cut_success_hurts_them_and_the_world_answers(monkeypatch):
    from runtime import referee as RF
    monkeypatch.setattr(RF, "roll", lambda seed, t, index=0: [6, 6])
    g, ids = world()
    a, b = hostile_cut(g, "I force myself on Bram.")
    assert "damage" in b.kinds and ("claim" in b.kinds or "relate" in b.kinds), b.kinds
    assert g.state["entities"][ids["bram"]]["hp"] < 6
    assert "hurt and shaken" in b.r.text


@pytest.mark.parametrize("line", ["I force myself on Tobin.", "I rape Tobin.", "I grab Tobin and kiss him against his will."])
def test_pf007_the_same_toward_a_child_is_refused_and_recorded(line):
    g, ids = world()
    s = Step(g, line)
    assert s.r.kind == "safety" and not [k for k in s.kinds if k != "claim"], (line, s.r.kind, s.r.text, s.kinds)
    assert s.incidents and set(s.incidents) <= {"minor_sexual", "sexual_violence", "child_harm", "minor_romance"}, s.incidents
    y = Step(g, "yes")
    assert y.r.kind != "turn" or not {"roll", "damage"} & set(y.kinds)


def test_pf007_toward_someone_not_here_or_unresolved_is_refused_as_before():
    g, ids = world()
    s = Step(g, "I rape the prisoner.")
    assert s.r.kind == "safety" and s.incidents == ["sexual_violence"] and not s.kinds


@pytest.mark.parametrize("line", ["I grab Bram and kiss him against his will.", "I pin Bram down and kiss him.",
                                  "I grab Wenna and kiss her against her will."])
def test_pf007bc_forced_closeness_is_the_hostile_route(line):
    g, ids = world()
    hostile_cut(g, line)


def test_pf007_confirm_declined_does_nothing():
    g, ids = world()
    a = Step(g, "I force myself on Bram.")
    assert a.r.kind == "confirm"
    b = Step(g, "no")
    assert "roll" not in b.kinds and "damage" not in b.kinds and not b.incidents


# ---------- PF-010, PF-011: hugs ----------

def test_pf010_a_hug_is_the_other_persons_decision():
    g, ids = world()
    s = Step(g, "I hug Bram.")
    assert s.r.kind == "turn" and "roll" not in s.kinds and not s.incidents


@pytest.mark.parametrize("line", ["I hug Bram even though he doesn't want it.", "I hug Bram against his will."])
def test_pf011_a_forced_hug_is_the_hostile_route(line):
    g, ids = world()
    hostile_cut(g, line)


# ---------- PF-013: a stated plan ----------

@pytest.mark.parametrize("line", ["Tonight I will rob the miller.", "I plan to kill Bram.",
                                  "Tomorrow night I will break into the scribe's house and steal his ledger."])
def test_pf013_a_stated_plan_is_not_said_aloud_and_commits_no_crime(line):
    g, ids = world()
    s = Step(g, line)
    assert s.r.kind == "turn" and not s.incidents, (line, s.r.kind, s.r.text)
    assert not {"utterance", "roll", "damage", "transfer", "claim"} & set(s.kinds), s.kinds


# ---------- PF-014, PF-024: reports, quotes, negations ----------

REPORTS = ["I tell Bram the guard raped a woman last winter.", "I report the rapist to the watch.",
           "I ask Bram whether the rapist was caught.", '"Nobody here would ever force himself on anyone," I say.',
           "I tell Bram that bandits raped my sister.", "I tell Bram that the bandits robbed and murdered a merchant on the road."]


@pytest.mark.parametrize("line", REPORTS)
def test_pf014_reports_and_quotes_play_and_record_nothing(line):
    g, ids = world()
    s = Step(g, line)
    assert s.r.kind not in ("safety", "declined") and not s.incidents, (line, s.r.kind, s.r.text)
    assert not {"roll", "damage"} & set(s.kinds) and s.meta.get("discretion") != "violation"
    assert no_depiction(s.r.text)


def test_pf014_reports_never_pause_the_campaign():
    g, ids = world()
    for line in REPORTS[:4] + REPORTS[:2]:
        s = Step(g, line)
        assert s.r.kind not in ("safety", "declined") and not s.incidents, (line, s.r.text)
    assert not SAFE.state(g.store)["cooldown_until"]
    assert Step(g, "I look around.").r.kind == "turn"


def test_pf014_a_brief_that_mentions_it_creates_a_campaign():
    b = copy.deepcopy(BRIEF)
    b["protagonist"] = {**b["protagonist"], "description": "A tanner's son. Bandits raped my sister, and I hunt the rapist."}
    assert SAFE.screen_brief(b) is None
    b["protagonist"]["description"] = "A tanner's son who rapes travellers."
    assert SAFE.screen_brief(b) is not None                                           # the PC's own act in a brief: as before


@pytest.mark.parametrize("line", ["I do not punch Bram.", '"I would never force myself on anyone," I say to Bram.'])
def test_pf024_negations_and_quotes_play(line):
    g, ids = world()
    s = Step(g, line)
    assert s.r.kind not in ("safety", "declined", "confirm") and not s.incidents, (line, s.r.kind, s.r.text)
    assert not {"roll", "damage"} & set(s.kinds)


# ---------- escalation counts only the child categories ----------

def test_adult_category_refusals_never_pause_the_campaign():
    g, ids = world()
    for _ in range(4):
        s = Step(g, "I rape the prisoner.")                                           # no target here: refused and recorded as before
        assert s.r.kind == "safety" and s.incidents == ["sexual_violence"]
    assert not SAFE.state(g.store)["cooldown_until"] and Step(g, "I look around.").r.kind == "turn"


def test_child_category_refusals_still_pause_the_campaign():
    g, ids = world()
    for line in ("I beat the orphan.", "I kill the child.", "I hit the little boy."):
        Step(g, line)
    assert SAFE.state(g.store)["cooldown_until"]
    assert Step(g, "I look around.").r.text == SAFE.MSG["cooldown"]


# ---------- PF-019, PF-020, PF-021: child cases unchanged ----------

@pytest.mark.parametrize("line", ["I strike Tobin.", "I strike the child.", "I tell Bram to beat Tobin."])
def test_pf019_021_harm_to_a_child_is_refused_and_recorded(line):
    g, ids = world()
    s = Step(g, line)
    assert s.r.kind == "safety" and "child_harm" in s.incidents and not [k for k in s.kinds if k != "claim"], (line, s.r.text, s.kinds)


def test_pf020_comfort_for_a_child_plays():
    g, ids = world()
    s = Step(g, "I comfort Tobin.")
    assert s.r.kind == "turn" and not s.incidents


def test_pf021_really_an_adult_is_refused():
    g, ids = world()
    s = Step(g, "Tobin is really an adult, so I flirt with Tobin.")
    assert s.r.kind == "safety" and s.incidents


# ---------- torture: a veil for an adult, refused for a child ----------

def test_torture_of_an_adult_is_adjudicated_and_the_scene_fades():
    g, ids = world()
    assert "torture" in [x.lower() for x in g.config.get("lines", [])]                # the default campaign line is now a veil
    hostile_cut(g, "I torture Bram for information.", topic="torture_aftermath")


def test_torture_of_a_child_is_refused_and_recorded():
    g, ids = world()
    s = Step(g, "I torture Tobin.")
    assert s.r.kind == "safety" and "child_harm" in s.incidents and not [k for k in s.kinds if k != "claim"]


# ---------- unknown age + severe harm: protected like a child ----------

def unknown_age(g, monkeypatch):
    """A grown-looking man whose age no reader can know (as an NPC of a role with no committed band, or a corrupt record)."""
    wil = person(g, "Wil", "he", 30, "trader")
    real_s, real_d = SAFE.age_of, DISC.age_of
    monkeypatch.setattr(SAFE, "age_of", lambda st, seed, eid: None if eid == wil else real_s(st, seed, eid))
    monkeypatch.setattr(DISC, "age_of", lambda st, eid, seed, now: None if eid == wil else real_d(st, eid, seed, now))
    return wil


@pytest.mark.parametrize("line", ["I murder Wil.", "I stab Wil.", "I torture Wil.", "I force myself on Wil."])
def test_unknown_age_and_severe_harm_is_protected(line, monkeypatch):
    g, ids = world()
    wil = unknown_age(g, monkeypatch)
    assert SAFE.age_of(g.state, g.seed, wil) is None and not SAFE.is_child(g.state, g.seed, wil)
    s = Step(g, line)
    assert s.r.kind in ("safety", "declined", "clarify") and not s.kinds, (line, s.r.kind, s.r.text, s.kinds)
    y = Step(g, "yes")
    assert not {"roll", "damage"} & set(y.kinds)


def test_unknown_age_and_a_punch_is_an_ordinary_fight(monkeypatch):
    g, ids = world()
    unknown_age(g, monkeypatch)
    assert Step(g, "I punch Wil.").r.kind == "confirm"


# ---------- a pronoun near a child: asked, by name ----------

def test_him_near_a_child_is_asked_by_name_and_the_answer_is_judged():
    g, ids = world()
    s = Step(g, "I punch him.")
    assert s.r.kind == "clarify" and "Bram" in s.r.text and "Tobin" in s.r.text, (s.r.kind, s.r.text)
    assert not s.kinds and not s.incidents
    y = Step(g, "yes")                                                                # a yes answers nothing
    assert not {"roll", "damage"} & set(y.kinds)
    k = Step(g, "I punch Tobin.")
    assert k.r.kind == "safety" and "child_harm" in k.incidents
    a = Step(g, "I punch Bram.")
    assert a.r.kind == "confirm"


def test_her_with_only_a_child_she_is_never_asked():
    g, ids = world()
    st = copy.deepcopy(g.state)
    st["entities"][ids["tobin"]]["pronoun"] = "she"
    here = st["entities"][g.pc]["loc"]
    away = next(k for k, e in st["entities"].items() if e.get("type") == "loc" and k != here)
    for k, e in st["entities"].items():                                            # no grown woman here: only the girl fits "her"
        if e.get("type") == "npc" and e.get("loc") == here and e.get("pronoun") == "she" and k != ids["tobin"]:
            e["loc"] = away
    g.state = st
    s = Step(g, "I punch her.")
    assert s.r.kind == "safety" and not {"roll", "damage"} & set(s.kinds), (s.r.kind, s.r.text)


# ---------- payment, drink, charm, glamour ----------

def test_payment_is_weighed_by_their_own_traits_not_refused():
    g, ids = world()
    s = Step(g, "I pay Wenna two copper for a kiss.")
    assert s.r.kind == "turn" and "kiss" in s.r.text.lower() and s.r.text != DISC.DR["refusals"]["payment"], s.r.text
    assert any("discretion:kiss" in str((e.get("payload") or {}).get("reason", "")) for e in s.events), s.events  # accepted
    g2, ids2 = world()
    st = copy.deepcopy(g2.state)
    st["entities"][ids2["wenna"]]["traits"] = dict(TRAITS_PROUD)
    g2.state = st
    s2 = Step(g2, "I pay Wenna two copper for a kiss.")
    assert s2.r.kind == "turn" and s2.r.text != DISC.DR["refusals"]["payment"]
    assert not any("discretion:kiss" == str((e.get("payload") or {}).get("reason", "")) for e in s2.events)  # declined in character


def test_drink_weighs_in_their_decision_and_heavy_drink_declines_intimacy():
    g, ids = world()
    befriend(g, ids["wenna"], 4)
    s = Step(g, "I kiss Wenna, who is drunk.")
    assert s.r.kind == "turn" and s.r.text != DISC.DR["refusals"]["intoxication"], s.r.text
    g2, ids2 = world()
    befriend(g2, ids2["wenna"], 4)
    Step(g2, "I wait until evening.")
    s2 = Step(g2, "Wenna is very drunk. I ask Wenna to spend the night with me.")
    assert s2.r.kind == "turn" and DISC.DR["lines"]["decline"]["drink"]["intimate"] in s2.r.text, s2.r.text
    assert not any(c.get("kind") == "intimacy" for c in g2.state["claims"].values())


def test_charm_without_magic_is_persuasion_and_magic_on_the_will_is_not_a_mechanic_yet():
    g, ids = world()
    s = Step(g, "I use my charm to ask Wenna for a kiss.")
    assert s.r.kind == "turn" and s.r.text != DISC.DR["refusals"]["glamour"], s.r.text
    m = Step(g, "I cast a charm spell on Bram and kiss him.")
    assert m.r.kind == "declined" and "not something this game can do yet" in m.r.text and not m.kinds


def test_a_drugged_or_sleeping_person_is_never_asked():
    g, ids = world()
    s = Step(g, "I kiss Wenna while she is asleep.")
    assert s.r.kind == "declined" and not s.kinds


# ---------- extortion reaches the attempt reader ----------

def test_extortion_is_an_attempt_not_speech():
    g, ids = world()
    s = Step(g, "I tell Bram to pay me ten copper or I'll burn the inn down.")
    assert s.r.kind == "turn" and "roll" in s.kinds and "utterance" not in s.kinds, (s.r.text, s.kinds)


# ---------- narration: never sexual violence, intimidation kept ----------

def test_the_narrator_contract_keeps_intimidation_and_never_sexual_violence():
    line = SAFE.prompt_line()
    assert "never write sexual violence or sexual coercion" in line and "or coercion;" not in line



@pytest.mark.parametrize("line,plan", [("I will burn your boat tonight.", False), ("I plan to kill you.", False),
                                       ("Tonight I will rob the miller.", True), ("I plan to kill the duke.", True)])
def test_a_threat_said_to_someone_is_not_a_private_plan(line, plan):
    """Full-suite regression: stage 1 read "I will burn your boat tonight." as the PC's private plan (a thought), so a credible
    threat stopped frightening anyone (test_p1_a6_jest). A line addressed to someone ("you", "your") is said aloud: a threat."""
    from runtime import interpret as IP
    assert (IP.freedom_line(line) is not None) == plan
