"""D10a (owner decision, 2026-11-05): "look around" and basic observation need no paid model call.

The engine builds the description locally from state (mechanics.look_description): the place card (profile, fixtures
and pinned details), the clock and the weather, today's crowd, market and festival, the place's own sounds and smells
for this day and hour, who is here and what anyone can see of them, the ways on, and what has changed since the PC
came. It varies with the state, never by chance: an unchanged scene looked at again says so, and the same state reads
the same in any campaign. Model narration stays behind the existing lane decision (a look is the reflex lane).

Oracles are built from state with the place helpers, not from the code under test.
"""
from __future__ import annotations

import re

from runtime import calendar as cal, llm, mechanics as M, narration as N, place as PL, region as R, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


class Counting:
    """The scripted narrator, counting every request a turn sends (a real provider would bill each one)."""

    def __init__(self):
        self.inner = llm.ScriptedProvider(N.scripted_narrator)
        self.model_name = self.inner.model_name

    @property
    def calls(self):
        return self.inner.calls

    def complete(self, req):
        return self.inner.complete(req)


def game(seed="d10a", provider=None):
    return turn.Game.create(":memory:", BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def body(r) -> str:
    """The look's own paragraph: after the runner's line ("You look around."), before anything the world did meanwhile
    (an arrival is its own beat)."""
    parts = r.text.split("\n\n")
    return parts[1] if len(parts) > 1 else parts[0]


def oracle(g) -> dict:
    """What state says is true here and now, from the projection and the place helpers."""
    w = g.world()
    here = w.here()
    st = g.state
    present = w.present()
    known = set(st.get("names_known", {}).get(g.pc, ()))
    weather = cal.weather(g.seed, cal.day(w.now))["state"]
    sett = R.settlement_of(g.region, here["id"])
    return {
        "place": here["name"], "settlement": sett["name"], "part": cal.date(w.now)["part"], "weather": weather,
        "fixtures": [f.split(": ", 1)[-1] for f in PL.fixtures(g.seed, g.region, st, here["id"])],
        "ambient": PL.ambient_lines(g.seed, g.region, st, here["id"], w.now, weather),
        "labels": [p["name"] if p["id"] in known else f"the {p.get('role') or 'stranger'}" for p in present],
        "absent_names": {e["name"] for e in st["entities"].values() if e.get("type") == "npc" and e not in present},
        "unknown_present_names": {p["name"] for p in present if p["id"] not in known},
        "sites": {x["name"] for x in sett["sites"]} | {sett["name"]},
        "today": PL.today(g.seed, g.region, here["id"], w.now, weather),
    }


# ---------- no spend ----------

def test_looking_around_makes_no_model_call():
    prov = Counting()
    g = game("d10free", prov)
    for line in ("look around", "look", "look at the innkeeper", "look around"):
        n0 = len(prov.calls)
        r = g.play(line)
        assert r.kind == "turn" and r.cost_usd == 0 and r.lane == "reflex" and r.path == "template", (line, r)
        assert len(prov.calls) == n0, (line, [c.purpose for c in prov.calls[n0:]])


# ---------- facts only from state ----------

def _check_grounded(g, text: str) -> None:
    o = oracle(g)
    for lab in o["labels"][:4]:                                       # everyone here is named as the PC knows them
        assert lab.lower() in text.lower(), (lab, text)
    for name in o["absent_names"]:                                   # nobody who is not here
        assert name not in text, (name, text)
    for name in o["unknown_present_names"]:                          # and no name the PC has not learned
        assert name not in text, (name, text)
    for f in o["fixtures"]:
        assert f in text, (f, text)
    weather_phrases = PL.PLC["observe"]["weather"]
    assert weather_phrases[o["weather"]] in text
    assert not [p for k, p in weather_phrases.items() if k != o["weather"] and p in text]
    parts = {"dawn", "morning", "midday", "afternoon", "evening", "night", "deep night"}
    stated = {p for p in parts if re.search(rf"\b{p}\b", text.lower())}
    visit = g.state["location_visit"].get(g.world().here()["id"])
    then = {cal.date(visit["last_t"])["part"]} if visit and "Since you came" in text else set()   # the part when the PC came
    assert o["part"] in stated and stated <= {o["part"], "night"} | then, (stated, text)
    m = re.search(r"From here: (.+?)\.$", text)
    if m:
        named = [x.strip() for x in re.split(r";\s*(?:and\s+)?|\s+and\s+", m.group(1)) if x.strip()]
        assert set(named) <= o["sites"] - {o["place"]}, named
    atoms = [o["place"], o["settlement"], o["part"], *o["fixtures"], *o["labels"], *o["ambient"], *o["sites"],
             o["today"]["footfall_text"], weather_phrases[o["weather"]], PL.PLC["observe"]["closed"]]
    if o["today"]["festival"]:
        atoms += [o["today"]["festival"]["name"]]
    for sentence in re.split(r"(?<=\.)\s+", text):
        assert any(a and a.lower() in sentence.lower() for a in atoms), (sentence, text)   # every sentence is a fact of state


def test_the_description_states_only_facts_present_in_state():
    for seed in ("d10f1", "d10f2", "d10f3"):
        g = game(seed)
        r = g.play("look around")
        _check_grounded(g, body(r))
        assert g.snapshot_problems == []                             # the beat lists exactly the snapshot's people (CTX7-01)
        g.play("go to the market")
        r = g.play("look around")
        _check_grounded(g, body(r))


def test_the_description_is_richer_than_the_old_template():
    """Before D10a a look said the place and one person ("Back at The Lantern Lamp. You see the innkeeper.")."""
    g = game("d10rich")
    o = oracle(g)
    text = body(g.play("look around"))
    assert len(text.split()) >= 40
    assert all(lab.lower() in text.lower() for lab in o["labels"][:4]) and all(f in text for f in o["fixtures"])


def test_a_person_looked_at_is_described_by_what_anyone_can_see():
    g = game("d10p")
    text = body(g.play("look at the innkeeper"))
    inn = next(p for p in g.world().present() if p.get("role") == "innkeeper")
    long, _ = PL.age_look(inn, g.seed, g.world().now)
    assert text.startswith("The innkeeper") and long in text and inn["name"] not in text


def test_a_fixture_looked_at_is_the_place_s_own():
    g = game("d10x")
    fx = oracle(g)["fixtures"]
    noun = [x for x in re.findall(r"[a-z]+", fx[-1]) if len(x) > 3][-1]
    assert fx[-1].lower() in body(g.play(f"look at the {noun}")).lower()
    assert body(g.play("look at the well")) == "There is no well here."      # an inn has no well, unless its card says so


# ---------- no random variety: the same state reads the same ----------

def test_repeated_looks_with_no_change_do_not_regenerate_variety():
    g = game("d10rep")
    t1, t2, t3 = (body(g.play("look around")) for _ in range(3))
    assert t2 == t3                                                   # nothing new is drawn on a third look
    assert t2.startswith(PL.PLC["observe"]["unchanged"]) and t1 != t2   # a second look says nothing changed, not the room again
    assert t2.split(" ", 6)[-1] in t1 or oracle(g)["labels"][0].lower() in t2.lower()


def test_the_same_state_reads_the_same_in_any_campaign():
    a, b = game("d10same"), game("d10same")
    b.play("inventory")                                               # a different history, the same state at the inn
    assert body(a.play("look around")) == body(b.play("look around"))


def test_the_description_varies_with_state():
    g = game("d10var")
    sett = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    site = next(x for x in sett["sites"] if x["kind"] == "graveyard") if any(x["kind"] == "graveyard" for x in sett["sites"]) else sett["sites"][1]
    g.play(f"go to {site['name']}")
    before = body(g.play("look around"))
    part0 = cal.date(g.world().now)["part"]
    g.play("wait 8 hours")
    after = body(g.play("look around"))
    part1 = cal.date(g.world().now)["part"]
    assert part0 != part1 and after != before
    assert f"Since you came, {part0} has turned to {part1}" in after     # the change since arrival, from the clock
    _check_grounded(g, after)


def test_look_description_unit_people_from_the_snapshot_and_an_empty_street():
    g = game("d10unit")
    w = g.world()
    here = w.here()
    _f, own, _a = M.look_description(w, here)                       # its own people (before the snapshot refresh)
    o = oracle(g)
    assert all(lab.lower() in own.lower() for lab in o["labels"][:4]) and not [n for n in o["absent_names"] if n in own]
    fact, plain, anchors = M.look_description(w, here, False, [("the first guard", "he"), ("the second guard", "she")])
    assert "present: the first guard (he); the second guard (she)" in fact and "The first guard and the second guard are here." in plain
    sett = R.settlement_of(g.region, here["id"])
    st = dict(g.state)
    st["entities"] = {k: (dict(v, loc=here["id"]) if k == g.pc else v) for k, v in st["entities"].items()}
    w2 = g.world(st)
    _f, plain2, _a = M.look_description(w2, w2.ent(sett["id"]) | {"id": sett["id"]})
    assert sett["name"] in plain2
