"""Creative compiler M1: deeds on the things of a scene leave typed, persistent, reusable state
(docs/systems/45_creative_compiler.md). Real games, offline narrator, dice forced per test. Oracles are the event log and
the projected canon state (and an independent replay of the log), never the planner or router under test. The adversarial
tables are functions that return what went wrong, so the mutant tests can show each one fails under a broken engine.
"""
import copy
import itertools
import time

import pytest

from runtime import effects as FX
from runtime import llm, narration as N, project, things as T, turn
from runtime import referee as RF
from runtime.tests.test_p01_narration import BRIEF, NOW

SUCCESS, PARTIAL, FAILURE = (6, 6), (4, 4), (1, 1)
CTX = {"attempt": True, "family": "manipulate", "verb": "attempt", "band": "success", "roll": "roll"}


def new_game(path=":memory:"):
    return turn.Game.create(path, BRIEF, "cc-m1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@pytest.fixture
def g(monkeypatch):
    t = itertools.count()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30 * next(t))
    return new_game()


def dice(monkeypatch, faces):
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(faces))


def play(g, line, **kw):
    seq0 = g.state["seq"]
    r = g.play(line, **kw)
    assert r.kind == "turn", (line, r.kind, r.text)
    return [e for e in g.store.events(seq0 + 1)], r.text


def ents(g):
    return g.state["entities"]


def go(g, kind):
    """Walk to the site of this kind in the PC's town (names are drawn from the seed)."""
    town = ents(g)[ents(g)[g.pc]["loc"]].get("parent") or ents(g)[g.pc]["loc"]
    site = next(e for e in ents(g).values() if e.get("type") == "loc" and e.get("kind") == kind and e.get("parent") == town)
    play(g, f"I go to {site['name']}.")
    assert ents(g)[g.pc]["loc"] == site["id"]


def thing(g, cls):
    return next((e for e in T.at(g.state, ents(g)[g.pc]["loc"]) if e["class"] == cls), None)


def carried(g):
    return sorted(k for k, q in ents(g)[g.pc]["inventory"].items() if q and ents(g).get(k, {}).get("kind") == "part")


def canon_problems(state) -> list[str]:
    """Independent invariants over projected state: every item is in exactly one place, and nothing fixed floats."""
    out = []
    es = state["entities"]
    for iid, e in es.items():
        if e.get("type") != "item" or not (e.get("class") or e.get("kind") == "part"):
            continue
        holders = [h for h, x in es.items() if (x.get("inventory") or {}).get(iid)]
        if (e.get("loc") is None) == (len(holders) == 0) or len(holders) > 1:
            out.append(f"{iid} loc={e.get('loc')} holders={holders}")
        if e.get("fixed_to") and es.get(e["fixed_to"], {}).get("loc") != e.get("loc"):
            out.append(f"{iid} fixed to something elsewhere")
        if any(v < 0 for v in (e.get("parts") or {}).values()):
            out.append(f"{iid} negative parts")
    return out


# ---------- the deed changes canon, by band ----------

def test_detach_success_makes_a_real_part_and_a_damaged_table(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    assert thing(g, "table") is None                                  # nothing stored until something changes it
    evs, text = play(g, "I break a leg off the old table.")
    kinds = [e["kind"] for e in evs]
    assert kinds.count("create_entity") == 2 and kinds.count("alter") == 2 and "utterance" not in kinds
    table = thing(g, "table")
    assert table["parts"] == {"leg": 3} and table["condition"] == "damaged"
    (leg,) = carried(g)
    e = ents(g)[leg]
    assert e["part_of"] == table["id"] and e.get("loc") is None and e["rigid"] is True
    assert e.get("owner") == table.get("owner") != g.pc                # still the innkeeper's: breaking is not owning
    assert 0 < e["value"] <= T.CLASSES["table"]["parts"]["leg"]["value"]
    assert "table leg in hand" in text and "three legs" in text
    assert "a leg short" in g.play("I look around.").text
    assert not canon_problems(g.state)


def test_partial_gives_a_poorer_part_and_failure_gives_nothing(g, monkeypatch):
    dice(monkeypatch, FAILURE)
    evs, text = play(g, "I snap a leg off the table.")
    assert not {"create_entity", "alter"} & {e["kind"] for e in evs} and carried(g) == [] and thing(g, "table") is None
    assert "nothing comes away" in text and "in hand" not in text
    dice(monkeypatch, PARTIAL)
    play(g, "I snap a leg off the table.")
    (leg,) = carried(g)
    assert ents(g)[leg]["quality"] == "rough" and ents(g)[leg]["value"] < T.CLASSES["table"]["parts"]["leg"]["value"]


def test_missing_thing_or_part_is_refused_before_any_roll(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    for line, why in (("I tear a wheel off the cart.", "no cart here"), ("I wedge the table leg under the door.", "no table leg in hand"),
                      ("I unbar the door.", "nothing is holding the door")):
        evs, text = play(g, line)
        assert why in text and not {"roll", "alter", "create_entity"} & {e["kind"] for e in evs}, (line, text)
    for _ in range(4):
        play(g, "I break a leg off the table.")
    assert thing(g, "table")["parts"] == {"leg": 0} and thing(g, "table")["condition"] == "broken" and len(carried(g)) == 4
    evs, text = play(g, "I break a leg off the table.")
    assert "no leg left" in text and "roll" not in {e["kind"] for e in evs} and len(carried(g)) == 4


def test_the_part_is_reused_to_hold_the_door_and_comes_back_out(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    (leg,) = carried(g)
    evs, text = play(g, "I wedge the table leg beneath the door to stop anyone opening it.")
    door = thing(g, "door")
    assert door["state"] == {"held": "fast"} and ents(g)[leg]["fixed_to"] == door["id"] and ents(g)[leg]["loc"] == door["loc"]
    assert carried(g) == [] and "will not open" in text
    assert "wedged shut with a table leg" in g.play("I look around.").text
    evs, text = play(g, "I wedge the table leg beneath the door.")       # it is no longer in hand: nothing happens twice
    assert "no table leg in hand" in text and not {"alter"} & {e["kind"] for e in evs}
    play(g, "I wait an hour.")
    assert thing(g, "door")["state"] == {"held": "fast"}                # still so an hour on
    evs, text = play(g, "I pull the table leg out from under the door.")
    assert carried(g) == [leg] and "state" not in thing(g, "door") or not thing(g, "door").get("state")
    assert ents(g)[leg].get("fixed_to") is None and "in your hand again" in text
    assert not canon_problems(g.state)


def test_partial_hold_is_loose(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    dice(monkeypatch, (5, 4))                                            # the door is hard: 9 - 2 is a partial
    _evs, text = play(g, "I bar the door with the table leg.")
    assert thing(g, "door")["state"] == {"held": "loose"} and "loosely" in text


def test_owner_who_sees_it_remembers_and_thinks_less(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    evs, _ = play(g, "I break a leg off the table.")
    owner = thing(g, "table")["owner"]
    seen = [e for e in evs if e["kind"] == "claim" and e["payload"].get("kind") == "seen"]
    assert len(seen) == 1 and seen[0]["payload"]["ids"]["by"] == owner and "table" in seen[0]["payload"]["statement"]
    assert [e["payload"]["delta"] for e in evs if e["kind"] == "relate" and e["payload"]["a"] == owner] == [-1]


# ---------- words that are not this deed ----------

@pytest.mark.parametrize("line", ['"I break a leg off the table," I say.', "I break a leg.", "I look at the table leg.",
                                  "I tell the innkeeper I could break a leg off the table."])
def test_said_figurative_or_hypothetical_words_change_no_thing(g, monkeypatch, line):
    dice(monkeypatch, SUCCESS)
    g.play(line)
    assert thing(g, "table") is None and carried(g) == []
    assert not [e for e in g.store.events(1) if e["kind"] == "alter"]


def test_plan_reads_structure_not_one_wording():
    g = new_game()
    st, pc = g.state, g.pc
    for line in ("I snap the table's leg off.", "I wrench a leg from the heavy table", "I carefully pry a leg off the table, quietly"):
        assert T.plan(st, pc, line) == {"op": "detach", "thing": "new:table", "part": "leg", "evidence": line.strip()}, line
    assert T.plan(st, pc, "I pry a slat from the shutters")["part"] == "slat"
    assert T.plan(st, pc, "I break the news to the innkeeper") is None
    assert T.plan(st, pc, "I break a leg off the altar") is None           # not a thing of the catalogue: the referee's, as before


# ---------- persistence, replay, retry ----------

def test_reopen_and_independent_replay_agree(tmp_path, monkeypatch):
    dice(monkeypatch, SUCCESS)
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    path = str(tmp_path / "camp.db")
    g = new_game(path)
    play(g, "I break a leg off the table.")
    play(g, "I wedge the table leg beneath the door.")
    want = project.records(g.state)
    evs = g.store.events()
    g.store.db.close()
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert project.records(g2.state) == want
    assert project.records(project.replay(evs)) == want                 # the log alone rebuilds it: no model, no planner
    assert thing(g2, "door")["state"] == {"held": "fast"} and thing(g2, "table")["parts"] == {"leg": 3}
    assert "wedged shut" in g2.play("I look around.").text


def test_retry_of_the_same_request_changes_nothing_twice(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    a = g.play("I break a leg off the table.", request_id="req-1")
    seq = g.state["seq"]
    b = g.play("I break a leg off the table.", request_id="req-1")
    assert b.replayed and b.text == a.text and g.state["seq"] == seq
    assert len(carried(g)) == 1 and thing(g, "table")["parts"] == {"leg": 3}


# ---------- adversarial: what a proposer (a model, a bug) may not make the core do ----------

def _setup_adversarial(monkeypatch):
    """A game where the PC holds a table leg at the inn, with a second thing made canon at the market."""
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    g = new_game()
    go(g, "market")
    play(g, "I smash the crate.")
    crate = thing(g, "crate")["id"]
    go(g, "inn")
    play(g, "I break a leg off the table.")
    return g, crate


def core_failures(monkeypatch) -> list[str]:
    """Each row: effects a proposer might send, the context, and what must hold. Returns the rows that did not hold."""
    g, crate = _setup_adversarial(monkeypatch)
    w = g.world()
    table, (leg,) = thing(g, "table")["id"], carried(g)
    watch = next(k for k, e in ents(g).items() if e.get("keepsake"))
    npc = next(p["id"] for p in w.present())
    det = {"fx": "thing.detach", "thing": table, "part": "leg", "quality": "plain", "cause": "x"}
    sec = {"fx": "thing.secure", "thing": "new:door", "with": leg, "use": "wedge", "hold": "fast", "cause": "x"}
    rows = [
        ("no authorised attempt", [det], {}, "unauthorised"),
        ("a family that cannot touch things", [det], CTX | {"family": "search"}, "family"),
        ("a failed roll still yields the part", [det], CTX | {"band": "failure"}, "failed"),
        ("a thing in another place", [det | {"thing": crate, "part": "plank"}], CTX, "not_nearby"),
        ("an invented thing id", [det | {"thing": "ITM-999999"}], CTX, "no_thing"),
        ("a person as a thing", [det | {"thing": npc}], CTX, "no_thing"),
        ("a class this place does not have", [det | {"thing": "new:cart", "part": "wheel"}], CTX, "no_thing"),
        ("a part the thing does not have", [det | {"part": "wheel"}], CTX, "no_part"),
        ("a better quality than any band gives", [det | {"quality": "fine"}], CTX, "bad_field"),
        ("the same thing twice in one bundle", [det, det], CTX, "once"),
        ("holding a door with something not held", [sec | {"with": "ITM-999999"}], CTX, "no_tool"),
        ("holding a door with a keepsake that is not rigid", [sec | {"with": watch}], CTX, "tool"),
        ("holding a door with a fixture", [sec | {"with": table}], CTX, "no_tool"),
        ("a state the world does not have", [sec | {"hold": "sealed forever"}], CTX, "bad_field"),
        ("freeing what nothing holds", [{"fx": "thing.release", "thing": "new:door", "with": leg, "cause": "x"}], CTX, "not_held"),
        ("mending by decree", [{"fx": "thing.damage", "thing": table, "to": "intact", "cause": "x"}], CTX, "bad_field"),
        ("the reserved free-form op", [{"fx": "entity.modify", "entity": table, "set": {"value": 9999}, "cause": "x"}], CTX, "pending"),
    ]
    bad = []
    for name, fx, ctx, code in rows:
        comp = FX.compile(w, copy.deepcopy(fx), ctx)
        refused = [f.code for f in comp.findings]
        kinds = {e.get("kind") for e in comp.events}
        want_events = name == "the same thing twice in one bundle"       # its first effect is lawful; the second must not be
        if code not in refused or (kinds & {"alter", "create_entity"} and not want_events) or (want_events and len(comp.accepted) != 1):
            bad.append(f"{name}: refused={refused} accepted={comp.accepted}")
    ok = FX.compile(w, [det, sec], CTX)                                  # positive control: the lawful versions do compile
    if ok.accepted != [0, 1]:
        bad.append(f"lawful effects refused: {[f.to_dict() for f in ok.findings]}")
    made = [e["payload"]["entity"] for e in ok.events if e["kind"] == "create_entity" and e["payload"]["entity"].get("kind") == "part"]
    if any(p["value"] > T.CLASSES["table"]["parts"]["leg"]["value"] or p.get("owner") == g.pc for p in made):
        bad.append("a part worth more than the catalogue says, or owned by its breaker")
    return bad


def projector_failures(monkeypatch) -> list[str]:
    """Hand-built `alter` events the projector must refuse, whatever built them. Returns those it applied."""
    g, _crate = _setup_adversarial(monkeypatch)
    st = g.state
    table, (leg,) = thing(g, "table"), carried(g)
    here, other = ents(g)[g.pc]["loc"], next(k for k, e in ents(g).items() if e.get("type") == "loc" and k != ents(g)[g.pc]["loc"])
    npc = next(p["id"] for p in g.world().present())
    base = next(e for e in reversed(g.store.events(1)) if e["kind"] == "alter")

    def ev(op, item, changes):
        e = copy.deepcopy(base)
        e.update(seq=st["seq"] + 1, id=f"EVT-{st['seq'] + 1:06d}", payload={"item": item, "by": g.pc, "op": op},
                 changes=[{"entity": a, "path": b, "op": "set", "before": c, "after": d} for a, b, c, d in changes])
        return e
    tid = table["id"]
    rows = {
        "raise a thing's value": ev("state", tid, [(tid, "value", table["value"], 9999)]),
        "grow a part back": ev("state", tid, [(tid, "parts.leg", 3, 4)]),
        "change its owner": ev("state", tid, [(tid, "owner", table.get("owner"), g.pc)]),
        "coin through an alter": ev("state", tid, [(g.pc, "inventory.copper", ents(g)[g.pc]["inventory"]["copper"], 500)]),
        "an unknown state": ev("state", tid, [(tid, "state.held", None, "sealed")]),
        "carry off a fixture without moving it": ev("take", tid, [(g.pc, f"inventory.{tid}", None, 1)]),
        "a second copy of a carried part": ev("put", leg, [(leg, "loc", None, here)]),
        "set it down in another place": ev("put", leg, [(leg, "loc", None, other), (g.pc, f"inventory.{leg}", 1, None)]),
        "into someone else's pack": ev("take", tid, [(tid, "loc", here, None), (npc, f"inventory.{tid}", None, 1)]),
        "fix it to nothing real": ev("state", leg, [(leg, "fixed_to", None, "ITM-999999")]),
        "change nothing": ev("state", tid, []),
    }
    applied = []
    for name, e in rows.items():
        try:
            project.apply(st, e)
            applied.append(name)
        except project.ProjectError:
            pass
    return applied


def test_core_refuses_every_unlawful_thing_effect(monkeypatch):
    assert core_failures(monkeypatch) == []


def test_projector_refuses_every_unlawful_alter(monkeypatch):
    assert projector_failures(monkeypatch) == []


# ---------- mutants: the tables above must fail when a guard is removed ----------

def _no_stage(stage):
    real = FX._thing_check
    return lambda st, i, fx, cx: None if st == stage else real(st, i, fx, cx)


@pytest.mark.parametrize("name,mutate", [
    ("authority check removed", lambda mp: mp.setattr(FX, "CHECK_FNS", tuple(c for c in FX.CHECK_FNS if c is not FX.check_authority))),
    ("thing canon check removed", lambda mp: [mp.setitem(FX.AG3_CHECKS, op, _no_stage("canon")) for op in FX.THING_SHAPES]),
    ("thing schema check removed", lambda mp: [mp.setitem(FX.AG3_CHECKS, op, _no_stage("schema")) for op in FX.THING_SHAPES]),
    ("thing causality check removed", lambda mp: [mp.setitem(FX.AG3_CHECKS, op, _no_stage("causality")) for op in FX.THING_SHAPES]),
    ("thing prerequisite check removed", lambda mp: [mp.setitem(FX.AG3_CHECKS, op, _no_stage("prerequisite")) for op in FX.THING_SHAPES]),
    ("failure band may gain a part", lambda mp: mp.setitem(FX.FB, "gain_ops", [o for o in FX.FB["gain_ops"] if o != "thing.detach"])),
    ("pending ops let through", lambda mp: mp.setitem(FX.FX, "pending", {})),
])
def test_core_mutants_are_caught(monkeypatch, name, mutate):
    with monkeypatch.context() as mp:
        mutate(mp)
        try:
            caught = bool(core_failures(mp))
        except Exception:                                                # a mutant that crashes the compile is caught too
            caught = True
    assert caught, f"surviving mutant: {name}"


def test_projector_mutant_is_caught(monkeypatch):
    with monkeypatch.context() as mp:
        g, _ = _setup_adversarial(mp)                                    # build the game with the real handler
        mp.setitem(project.HANDLERS, "alter", lambda state, ev: None)
        mp.setattr(project, "INVENTORY_KINDS", project.INVENTORY_KINDS)
        assert projector_failures(mp), "an alter handler that checks nothing must be caught"


def test_kind_is_new_and_replay_rules_cover_it():
    assert "alter" in project.HANDLERS and "alter" in project.POST_M1_KINDS and "alter" in project.INVENTORY_KINDS
    assert "mechanics.json" in project.REPLAY_RULES and project.MECH["alter"]["conditions"] == list(T.ORDER)
    assert set(FX.THING_SHAPES) == set(FX.FX["families"]["thing"]["ops"]) and not set(FX.THING_SHAPES) & (set(FX.SHAPES) | set(FX.AG3_SHAPES))
