"""Genesis G1: disciplines and abilities, origins as mechanical contracts, weakness primitives, classes as data.

Binding inputs: docs/proposals/world_genesis_v1.2.md (§4-§6, §5.4, §8.6, §17.5) and its appendix of owner rulings
(ruling 3: refusing every class is allowed and exactly one weakness is still assigned; ruling 4: the weakness is disclosed
in mechanical terms before the final binding commitment; ruling 9: a class specialises progression and never closes a
discipline), combat_system_v1.md §15 (ability rows, sources, the affinity and weakness seams).

Oracles come from the committed event log and canon, or from first principles (the 2d6 table, the chi-square bound),
never from the code under test. Priority: state integrity, then player agency, then world consistency.
"""
from __future__ import annotations

import copy
import random

import pytest

from runtime import chain, classes as CLS, disciplines as DSC, interpret as INT, origins as O, progression as PROG
from runtime import project, turn, weakness as WK, weakness_compose as WC
from runtime.contracts import ActReading, Claim, Interpretation
from runtime.project import ProjectError
from runtime.tests import test_w7_xs as XS

REF_SKILLS = project.REF["skills"]


# ----------------------------------------------------------------------------- harness

def game(seed="g1"):
    return XS.game(seed, first=None)


def play(g, specs, at=None):
    """Commit `specs` as one real turn through the store (each event applied by the projector as it is staged)."""
    def build(st, t, n):
        t = t if at is None else at
        evs = []
        for s in specs:
            st, e = g._raw(st, s["kind"], s["payload"], t, t, n, parts=s["parts"], changes=s["changes"], summary=s["summary"],
                           vis=s["vis"], causes=s["causes"] or None, salience=s["salience"])
            evs.append(e)
        return st, evs
    return XS.commit(g, build)


def blank_turn(g):
    """A turn in which nothing origin-related happens (the player talks about something else)."""
    return play(g, [])


def pc(g):
    return g.state["entities"][g.pc]


def evs(g, kind, step=None):
    return [e for e in g.store.events() if e["kind"] == kind and (step is None or e["payload"].get("step") == step)]


def replay_ok(g):
    return project.records(project.replay(g.store.events())) == project.records(g.state)


def forged(g, kind, payload, changes=(), parts=(), causes=None, turn_no=None, t=None):
    """An event applied to the current state without committing it (to show the projector refuses it)."""
    st = g.state
    seq = st["seq"] + 1
    t = st["clock"] if t is None else t
    e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": g.store.last_turn() + 1 if turn_no is None else turn_no, "t_start": t,
         "t_end": t, "kind": kind, "participants": [{"id": i, "role": r} for i, r in parts],
         "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": "private",
         **project.stamp(), "recorded_at": XS.NOW(), "summary": "forged", "salience": 1, "payload": payload}
    if causes:
        e["causes"] = causes
    return project.apply(st, e)


def accept_line(g, text, offer_id, act="accept", force="literal", target="addressee", conf=0.95, claims=(), span=None):
    """A validated Interpretation through the real R7-I entry point (`interpret.interpret`) with a fixture provider."""
    it = Interpretation(text=text, speaker=g.pc, acts=[ActReading(act, force=force, target=target, span=span or text, conf=conf)],
                        claims=list(claims), accepts=offer_id, said=text)
    return INT.interpret(g, text, provider=INT.FixtureProvider({text: it}), offers=O.live_offers(g.state, g.pc))


def goddess(seed="g1"):
    g = game(seed)
    play(g, O.begin(g.state, g.seed, g.pc, "goddess", g.state["clock"]))
    return g


def class_offer(g, i=0):
    return [o for o in O.live_offers(g.state, g.pc) if o["offer_kind"] == "origin_class"][i]


def disclose_and_bind(g, offer_id, composer=None):
    """Accept by id (turn n: disclosure), confirm on turn n+1 (binding). Returns (disclosure event, binding event)."""
    s, meta = O.disclose(g.state, g.seed, g.pc, offer_id, composer)
    (d,) = play(g, [s])
    tok = O.pending(d)
    b = O.confirm(g.state, g.pc, tok, "yes", g.store.last_turn() + 1, g.state["clock"])
    assert b is not None
    (be,) = play(g, [b])
    return d, be


def no_schema_errors(g):
    bad = [(e["seq"], e["kind"], [x.message for x in chain.event_errors(e)][:2]) for e in g.store.events() if chain.event_errors(e)]
    assert not bad, bad


# ============================================================================= 1. disciplines and abilities

def test_the_twelve_skills_are_disciplines_one_to_one():
    assert set(DSC.SKILL_DISCIPLINES) == set(REF_SKILLS) and len(DSC.SKILL_DISCIPLINES) == 12
    rng = random.Random(1)
    for _ in range(500):
        p = {"skills": {s: rng.randint(0, 90) for s in REF_SKILLS}}
        for s in REF_SKILLS:
            assert DSC.rank(p, s) == PROG.rank_of(p, s) and DSC.points(p, s) == PROG.points(p, s)


def _legacy_gain(pc, skill, band, difficulty, now):
    """The pre-G1 practice rule, restated from rules/progression.json (the oracle for byte-identical skill growth)."""
    PG = PROG.PG
    if skill not in REF_SKILLS or band is None:
        return 0
    last = pc.get("practiced_at", {}).get(skill)
    if last is not None and now - last < PG["cooldown_minutes"]:
        return 0
    day, n = (pc.get("practice_today") or {}).get(skill) or (None, 0)
    if (n if day == now // 1440 else 0) >= PG["daily_practice_cap"]:
        return 0
    pts = pc.get("skills", {}).get(skill, 0)
    r = max(i for i, t in enumerate(PG["thresholds"]) if pts >= t)
    if difficulty == "easy" and r >= PG["easy_teaches_below_rank"]:
        return 0
    return min(PG["max_delta"], PG["gain_by_band"][band] + (PG["gain_hard_bonus"] if difficulty in ("hard", "extreme") else 0))


def test_skill_practice_is_unchanged_for_every_character_without_an_origin():
    rng = random.Random(7)
    for _ in range(3000):
        s = rng.choice(REF_SKILLS + ["fire", "nonsense"])
        now = rng.randint(0, 20000)
        pc_ = {"id": "PC-000001", "skills": {k: rng.randint(0, 80) for k in rng.sample(REF_SKILLS, 5)},
               "practiced_at": {s: now - rng.choice([10, 59, 60, 400])} if rng.random() < 0.5 else {},
               "practice_today": {s: [now // 1440 - rng.randint(0, 1), rng.randint(0, 3)]} if rng.random() < 0.5 else {}}
        band, diff = rng.choice(["success", "partial", "failure", None]), rng.choice(["easy", "standard", "hard", "extreme"])
        assert PROG.practice_gain(pc_, s, band, diff, now) == _legacy_gain(pc_, s, band, diff, now)


def test_every_ability_belongs_to_a_discipline_and_every_hold_has_an_explicit_source():
    assert all(r["discipline"] in DSC.DISCIPLINES for r in DSC.ABILITIES.values())
    assert all(set(r["learn"]) <= {"practice", "taught", "class", "affinity"} for r in DSC.ABILITIES.values())
    assert all(any(r["discipline"] == d for r in DSC.ABILITIES.values()) for d in DSC.DISCIPLINES)
    rng = random.Random(3)
    for _ in range(300):
        p = {"skills": {s: rng.randint(0, 80) for s in REF_SKILLS}, "disciplines": {"fire": rng.randint(0, 40)},
             "abilities": {a: {"source": rng.choice(DSC.STORED_SOURCES), "since": 0, "by": "x"}
                           for a in rng.sample(sorted(DSC.ABILITIES), 3)}}
        held = DSC.known(p)
        assert set(held.values()) <= set(DSC.SOURCES)
        for a, src in held.items():
            if src == "rank":                                   # computed, never stored, and only when every prereq is met
                assert a not in p["abilities"] and not DSC.unmet(p, DSC.ABILITIES[a]["prereq"])
                assert "practice" in DSC.ABILITIES[a]["learn"]


def test_rank_abilities_unlock_by_practice_and_taught_only_abilities_need_instruction():
    p = {"skills": {"stealth": 40, "persuade": 40}}               # rank 3 in both
    assert DSC.source(p, "ambush") == "rank"
    assert DSC.source(p, "silver_tongue") is None                 # taught-only: rank alone never unlocks it
    assert DSC.source(p, "shadow_step") is None


def grow(g, skill, rank):
    """Raise a skill through the ordinary `progress` path (instruction, 3 points an hour) until it reaches `rank`."""
    while PROG.rank_of(pc(g), skill) < rank:
        now = g.state["clock"] + 61
        e = PROG.event(pc(g), skill, 3, "taught", now)
        play(g, [O.spec("progress", e["payload"], [(g.pc, "actor")], [tuple(c.values()) for c in e["changes"]])], at=now)


def test_an_ability_is_taught_by_someone_who_holds_it_and_only_with_its_prerequisites_met():
    g = game("teach1")
    npcs = [e for e in g.state["entities"].values() if e.get("type") == "npc"]
    guard = next(e for e in npcs if PROG.teaches(e) == "persuade")
    stranger = next(e for e in npcs if PROG.teaches(e) != "persuade")
    t = g.state["clock"]
    assert PROG.teach_ability(pc(g), guard, "silver_tongue", t) is None                    # persuade 0: prereq unmet
    with pytest.raises(ProjectError, match="ability_prereq"):                               # and the projector agrees
        forged(g, "ability", {"step": "grant", "entity": g.pc, "ability": "silver_tongue", "source": "taught", "teacher": guard["id"]},
               changes=[(g.pc, "abilities.silver_tongue", "set", None, {"source": "taught", "since": t, "by": guard["id"]})],
               parts=[(g.pc, "actor"), (guard["id"], "target")])
    grow(g, "persuade", 3)
    t = g.state["clock"]
    assert PROG.teach_ability(pc(g), stranger, "silver_tongue", t) is None                 # the teacher must hold it
    with pytest.raises(ProjectError, match="bad_teacher"):
        forged(g, "ability", {"step": "grant", "entity": g.pc, "ability": "silver_tongue", "source": "taught", "teacher": stranger["id"]},
               changes=[(g.pc, "abilities.silver_tongue", "set", None, {"source": "taught", "since": t, "by": stranger["id"]})],
               parts=[(g.pc, "actor"), (stranger["id"], "target")])
    ev = PROG.teach_ability(pc(g), guard, "silver_tongue", t)
    play(g, [O.spec("ability", ev["payload"], [(x["id"], x["role"]) for x in ev["participants"]], [tuple(c.values()) for c in ev["changes"]])])
    assert pc(g)["abilities"]["silver_tongue"] == {"source": "taught", "since": t, "by": guard["id"]}
    assert DSC.known(pc(g))["silver_tongue"] == "taught" and DSC.known(pc(g))["cow"] == "rank"
    assert replay_ok(g)
    no_schema_errors(g)


def _practice_spec(g, d, delta, now, teacher=None):
    e = PROG.discipline_event(pc(g), d, delta, "taught" if teacher else "practice", now, teacher)
    return O.spec("ability", e["payload"], [(x["id"], x["role"]) for x in e["participants"]], [tuple(c.values()) for c in e["changes"]])


def test_an_element_discipline_opens_only_by_instruction_or_affinity_with_its_prerequisites():
    g = game("elem1")
    hermit = {"id": "NPC-000901", "type": "npc", "name": "a fire hermit", "role": "hermit", "loc": pc(g)["loc"],
              "disciplines": {"fire": 40}, "status": "alive"}           # created by canon before any G1 event
    play(g, [O.spec("create_entity", {"entity": hermit}, [], [], summary="a hermit")])
    plain = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != hermit["id"])
    hermit = g.state["entities"][hermit["id"]]
    now = g.state["clock"] + 61
    s = _practice_spec(g, "fire", 1, now)
    with pytest.raises(ProjectError, match="ability_prereq"):            # practice cannot open fire from nothing
        forged(g, "ability", s["payload"], changes=s["changes"], parts=s["parts"], t=now)
    assert PROG.teach_discipline(pc(g), hermit, "fire", now) is None     # lore 0: the prerequisite is unmet
    s = _practice_spec(g, "fire", 3, now, hermit["id"])
    with pytest.raises(ProjectError, match="ability_prereq"):
        forged(g, "ability", s["payload"], changes=s["changes"], parts=s["parts"], t=now)
    grow(g, "lore", 2)
    now = g.state["clock"] + 61
    s = _practice_spec(g, "fire", 3, now, plain["id"])
    with pytest.raises(ProjectError, match="bad_teacher"):              # an ordinary person does not hold fire
        forged(g, "ability", s["payload"], changes=s["changes"], parts=s["parts"], t=now)
    taught = 0
    while (e := PROG.teach_discipline(pc(g), hermit, "fire", g.state["clock"] + 61)) is not None:
        play(g, [O.spec("ability", e["payload"], [(x["id"], x["role"]) for x in e["participants"]],
                        [tuple(c.values()) for c in e["changes"]])], at=g.state["clock"] + 61)
        taught += 1
    assert DSC.rank(pc(g), "fire") == PROG.PG["teach"]["below_rank"] and taught >= 2   # instruction stops at 'practiced'
    assert DSC.known(pc(g)).get("fire_touch") == "rank" and DSC.known(pc(g)).get("fire_ward") == "rank"
    now = g.state["clock"] + 61
    assert PROG.discipline_gain(pc(g), "fire", "success", "standard", now) == 1         # practice carries it on
    assert replay_ok(g)
    no_schema_errors(g)


def test_element_practice_keeps_the_daily_cap_in_canon():
    g = game("cap1")
    play(g, O.begin(g.state, g.seed, g.pc, "hero", g.state["clock"]))
    el = pc(g)["affinity"]["element"]
    day0 = (g.state["clock"] // 1440 + 1) * 1440 + 60
    for k in range(PROG.PG["daily_practice_cap"]):
        now = day0 + 61 * k
        assert PROG.discipline_gain(pc(g), el, "success", "standard", now) > 0
        play(g, [_practice_spec(g, el, 1, now)], at=now)
    now = day0 + 61 * 3
    assert PROG.discipline_gain(pc(g), el, "success", "standard", now) == 0     # the runtime stops at the cap
    s = _practice_spec(g, el, 1, now)
    with pytest.raises(ProjectError, match="practice_cap"):                      # and so does canon
        forged(g, "ability", s["payload"], changes=s["changes"], parts=s["parts"], t=now)


# ============================================================================= 2. origins: Truck-kun

def test_truck_kun_never_has_a_class_affinity_or_weakness_and_every_discipline_is_reachable():
    g = game("truck1")
    play(g, O.begin(g.state, g.seed, g.pc, "truck", g.state["clock"]))
    assert pc(g)["origin_kind"] == "truck" and "class" not in pc(g) and "affinity" not in pc(g) and "weakness" not in pc(g)
    rows = CLS.generate(g.seed)
    with pytest.raises(ProjectError, match="origin_contract"):
        forged(g, "origin", {"step": "catalogue", "entity": g.pc, "classes": rows})
    el, draw = O.draw_affinity(g.seed, g.pc)
    with pytest.raises(ProjectError, match="origin_contract"):
        forged(g, "origin", {"step": "affinity", "entity": g.pc, "element": el, "draw": draw},
               changes=O.affinity(g.state, g.seed, g.pc, g.state["clock"])["changes"])
    discs, abil = DSC.reachable("truck")
    assert discs == set(DSC.DISCIPLINES) and abil == set(DSC.ABILITIES)          # prerequisites still apply on the way
    assert replay_ok(g)


def test_truck_kun_breadth_bonus_is_real_and_bounded():
    """The recorded G1 choice for Truck-kun's flexibility: +1 practice per gain in any discipline below 'skilled'."""
    base = {"id": "PC-000001", "skills": {"craft": 5, "fight": 40}}
    truck = dict(base, origin_kind="truck")
    now = 5000
    for s in REF_SKILLS:
        b, t = PROG.practice_gain(base, s, "success", "standard", now), PROG.practice_gain(truck, s, "success", "standard", now)
        if PROG.rank_of(base, s) < 3:
            assert t == b + 1
        else:
            assert t == b                                                        # depth past 'skilled' at the normal rate
        assert PROG.practice_gain(truck, s, "failure", "hard", now) == PROG.PG["max_delta"]   # never past the per-gain max
    # over a long run of identical attempts, the breadth bonus reaches 'practiced' in every skill in fewer attempts
    def attempts_to(p, s, rank):
        p = copy.deepcopy(p)
        n = 0
        while PROG.rank_of(p, s) < rank:
            p["skills"][s] = p["skills"].get(s, 0) + PROG.practice_gain(p, s, "success", "standard", 10**6 + n * 1440)
            n += 1
        return n
    assert sum(attempts_to(truck, s, 2) for s in REF_SKILLS) < sum(attempts_to(base, s, 2) for s in REF_SKILLS) * 0.6


# ============================================================================= 3. origins: Hero

def test_hero_has_exactly_one_engine_drawn_affinity_persisted_as_canon():
    g = game("hero1")
    play(g, O.begin(g.state, g.seed, g.pc, "hero", g.state["clock"]))
    (ev,) = evs(g, "origin", "affinity")
    el = pc(g)["affinity"]["element"]
    assert el in DSC.ELEMENTS and ev["payload"]["element"] == el
    assert DSC.ELEMENTS[DSC.draw_index(f"{g.seed}:affinity:{g.pc}", 6)] == el          # the draw, from its own key
    assert DSC.rank(pc(g), el) == 1 and all(v["source"] == "affinity" for v in pc(g)["abilities"].values())
    with pytest.raises(ProjectError, match="origin_contract"):                         # exactly one
        forged(g, "origin", {"step": "affinity", "entity": g.pc, "element": el, "draw": ev["payload"]["draw"]},
               changes=[(g.pc, "affinity", "set", pc(g)["affinity"], {"element": el, "since": 0})])
    assert O.domain(g.state, g.pc)["status"] == "pending_g2" and O.StubFramework().invoke(el, "x")["clarify"]
    assert all(PROG.practice_gain(pc(g), s, "success", "standard", g.state["clock"] + 999) > 0 for s in REF_SKILLS)
    assert PROG.discipline_gain(pc(g), el, "success", "standard", g.state["clock"] + 999) == 2   # its specialty grows faster
    assert replay_ok(g)


def test_the_narrator_cannot_choose_the_affinity():
    g = game("hero2")
    play(g, [O.contract(g.pc, "hero")])
    el, draw = O.draw_affinity(g.seed, g.pc)
    other = next(x for x in DSC.ELEMENTS if x != el)
    t = g.state["clock"]
    good = O.affinity(g.state, g.seed, g.pc, t)
    bad = copy.deepcopy(good)
    bad["payload"]["element"] = other
    bad["changes"] = [(g.pc, "affinity", "set", None, {"element": other, "since": t}),
                      (g.pc, f"disciplines.{other}", "set", None, 5)] + [
        (g.pc, f"abilities.{a}", "set", None, {"source": "affinity", "since": t, "by": "affinity"}) for a in DSC.affinity_abilities(other)]
    with pytest.raises(ProjectError, match="affinity_draw"):
        forged(g, "origin", bad["payload"], changes=bad["changes"])
    stolen = copy.deepcopy(good)                                   # another PC's draw cannot be reused
    stolen["payload"]["draw"] = {"key": f"{g.seed}:affinity:PC-000009", "index": DSC.draw_index(f"{g.seed}:affinity:PC-000009", 6)}
    with pytest.raises(ProjectError, match="affinity_draw"):
        forged(g, "origin", stolen["payload"], changes=stolen["changes"])
    play(g, [good])
    assert pc(g)["affinity"]["element"] == el


def test_affinity_draw_is_uniform_chi_square_6000():
    """Equal probability for the six elements (owner ruling), chi-square over 6,000 independent draws: df 5, the 0.01 critical
    value is 15.086 (first principles, not the code under test), and every share within 1/6 +- 0.02."""
    counts = {e: 0 for e in DSC.ELEMENTS}
    for i in range(6000):
        counts[O.draw_affinity(f"seed{i}", "PC-000001")[0]] += 1
    chi2 = sum((c - 1000) ** 2 / 1000 for c in counts.values())
    assert chi2 < 15.086, counts
    assert all(abs(c / 6000 - 1 / 6) < 0.02 for c in counts.values()), counts
    assert O.draw_affinity("same", "PC-000001") == O.draw_affinity("same", "PC-000001")     # deterministic per seed


# ============================================================================= 4. origins: the Goddess

def test_goddess_opening_offers_a_validated_varied_catalogue_and_a_standing_decline():
    g = goddess("god0")
    (cat,) = evs(g, "origin", "catalogue")
    rows = cat["payload"]["classes"]
    assert not CLS.validate_catalogue(rows)
    assert len({DSC.DISCIPLINES[r["core"][0]]["kind"] for r in rows}) >= CLS.CL["min_core_kinds"]
    live = O.live_offers(g.state, g.pc)
    assert {o["offer_kind"] for o in live} == {"origin_class", "origin_decline"}
    assert len([o for o in live if o["offer_kind"] == "origin_class"]) == len(rows)
    assert "class" not in pc(g) and "weakness" not in pc(g)                  # nothing binds by being offered
    no_schema_errors(g)


def test_a_class_binds_only_by_accepted_id_then_disclosure_then_confirmation_next_turn():
    g = goddess("god1")
    o = class_offer(g, 1)
    it = accept_line(g, "I'll take that one.", o["id"])
    assert O.read_acceptance(it, g.state, g.pc) == (o["id"], "ok")
    s, meta = O.disclose(g.state, g.seed, g.pc, o["id"])
    rec = s["payload"]["weakness"]
    assert s["payload"]["terms"] == WK.mechanics_text(rec) and meta["weakness_terms"] == s["payload"]["terms"]
    assert "Permanent" in s["payload"]["terms"] and rec["class_id"] == o["class_id"]
    (d,) = play(g, [s])
    assert "class" not in pc(g) and "weakness" not in pc(g)                  # disclosed, not yet bound
    tok = O.pending(d)
    turn_now = g.store.last_turn() + 1
    assert O.confirm(g.state, g.pc, tok, "maybe later", turn_now, g.state["clock"]) is None    # not a confirmation
    assert O.confirm(g.state, g.pc, None, "yes", turn_now, g.state["clock"]) is None           # a reopen cleared the token
    b = O.confirm(g.state, g.pc, tok, "yes", turn_now, g.state["clock"])
    play(g, [b])
    assert pc(g)["class"]["class_id"] == o["class_id"] and pc(g)["weakness"] == rec          # exactly what was disclosed
    row = O.class_row(g.state, g.pc, o["class_id"])
    assert all(pc(g)["abilities"][a]["source"] == "class" for a in row["techniques"])
    assert all(DSC.points(pc(g), d_) >= row["proficiency"] for d_ in row["core"])
    (de,) = evs(g, "origin", "disclose")
    (be,) = evs(g, "origin", "bind_class")
    assert de["turn"] < be["turn"] and de["seq"] < be["seq"]                 # disclosure strictly before the commitment
    assert replay_ok(g)
    no_schema_errors(g)


def test_binding_without_or_against_the_disclosure_is_refused():
    g = goddess("god2")
    o = class_offer(g)
    s, _ = O.disclose(g.state, g.seed, g.pc, o["id"])
    # same turn as the disclosure: no chance to read it
    st, (d,) = O.stage(g.state, [s], g.store.last_turn() + 1, g.state["clock"])
    b_same = O.confirm(st, g.pc, O.pending(d), "yes", d["turn"] + 1, g.state["clock"])
    with pytest.raises(ProjectError, match="not_confirmed"):
        O.stage(st, [b_same], d["turn"], g.state["clock"])
    (d,) = play(g, [s])
    b = O.confirm(g.state, g.pc, O.pending(d), "yes", g.store.last_turn() + 1, g.state["clock"])
    swapped = copy.deepcopy(b)                                   # a different weakness than the one disclosed
    other = dict(swapped["changes"][0][4], burden=swapped["changes"][0][4]["burden"] + 1)
    swapped["changes"][0] = (g.pc, "weakness", "set", None, other)
    with pytest.raises(ProjectError, match="payload_change_mismatch"):
        forged(g, "origin", swapped["payload"], changes=swapped["changes"])
    dropped = copy.deepcopy(b)                                   # the class without its weakness
    dropped["changes"] = [c for c in dropped["changes"] if c[1] != "weakness"]
    with pytest.raises(ProjectError, match="payload_change_mismatch"):
        forged(g, "origin", dropped["payload"], changes=dropped["changes"])
    blank_turn(g)                                                # the next turn was something else: the disclosure lapses
    late = O.confirm(g.state, g.pc, O.pending(d), "yes", g.store.last_turn() + 1, g.state["clock"])
    assert late is None
    with pytest.raises(ProjectError, match="not_confirmed"):
        forged(g, "origin", dict(b["payload"], auth={"accept_turn": d["turn"], "confirm_turn": g.store.last_turn() + 1}),
               changes=b["changes"])
    assert "class" not in pc(g) and "weakness" not in pc(g)


def test_disclosed_terms_must_be_the_weakness_mechanics():
    g = goddess("god3")
    o = class_offer(g)
    s, _ = O.disclose(g.state, g.seed, g.pc, o["id"])
    s["payload"]["terms"] = "A tiny cosmetic quirk. Nothing to worry about."     # misleading wording
    with pytest.raises(ProjectError, match="bad_disclosure"):
        forged(g, "origin", s["payload"])
    s2, _ = O.disclose(g.state, g.seed, g.pc, o["id"])
    s2["payload"]["weakness"] = None                                              # a Goddess PC must be told of one
    s2["payload"]["terms"] = None
    with pytest.raises(ProjectError, match="bad_weakness"):
        forged(g, "origin", s2["payload"])


@pytest.mark.parametrize("why,kw", [
    ("quoted", {"text": 'She said "I accept".', "span": "I accept"}),
    ("hypothetical", {"force": "hypothetical"}),
    ("sarcastic", {"force": "ironic"}),
    ("reported", {"force": "reported"}),
    ("addressed to someone else", {"target": "third_party"}),
    ("unsure", {"conf": 0.5}),
    ("a refusal", {"act": "refuse"}),
    ("a negation claim", {"claims": [Claim("I accept", "deny")]}),
    ("a hypothetical claim", {"claims": [Claim("if I accepted", "hypothetical")]}),
])
def test_acceptance_words_that_fail_a_guard_never_reach_disclosure(why, kw):
    g = goddess("god4")
    o = class_offer(g)
    text = kw.pop("text", "I accept.")
    it = accept_line(g, text, o["id"], **kw)
    assert O.read_acceptance(it, g.state, g.pc)[0] is None, why


def test_keywords_alone_never_choose_a_class():
    g = goddess("god5")
    for line in ("yes", "deal", "I'll do it", "the first one, yes"):
        it = INT.interpret(g, line, offers=O.live_offers(g.state, g.pc))       # the rule provider, many live offers
        assert O.read_acceptance(it, g.state, g.pc)[0] is None, line
    it = accept_line(g, "I accept.", "OFR-origin-99")                            # an id that was never offered
    assert it.accepts is None and O.read_acceptance(it, g.state, g.pc)[0] is None


def test_refusing_every_class_leaves_the_character_unclassed_with_exactly_one_weakness():
    """Owner ruling 3: refusal allowed, never a forced class; ordinary skills; exactly one weakness for the character."""
    g = goddess("god6")
    for o in [x for x in O.live_offers(g.state, g.pc) if x["offer_kind"] == "origin_class"]:
        it = accept_line(g, "No, not that.", o["id"], act="refuse")
        assert O.read_acceptance(it, g.state, g.pc)[0] is None                # a refusal never binds
    it = accept_line(g, "I'll go on without a class.", O.DECLINE_OFFER)
    assert O.read_acceptance(it, g.state, g.pc) == (O.DECLINE_OFFER, "ok")
    d, b = disclose_and_bind(g, O.DECLINE_OFFER)
    assert d["payload"]["weakness"]["applies_to"] == "character" and d["payload"]["terms"]
    assert b["payload"]["step"] == "decline"
    assert pc(g)["origin_state"] == "unclassed" and "class" not in pc(g)
    assert pc(g)["weakness"] == d["payload"]["weakness"]
    assert [e for e in g.store.events() if any(c["path"] == "weakness" for c in e["changes"])] == [b]   # exactly one write
    assert all(PROG.practice_gain(pc(g), s, "success", "standard", g.state["clock"] + 999) > 0 for s in REF_SKILLS)
    # the goddess is never scheduled to return, and no class can be offered without an established opportunity
    assert not O.live_offers(g.state, g.pc)
    assert not [e for e in g.store.events() if e["kind"] == "schedule" and e["seq"] > d["seq"]]
    rows = CLS.generate(g.seed, "late")
    with pytest.raises(ProjectError, match="no_opportunity"):
        forged(g, "origin", {"step": "catalogue", "entity": g.pc, "classes": rows})
    with pytest.raises(ProjectError, match="no_opportunity"):
        forged(g, "origin", {"step": "opportunity", "entity": g.pc, "opportunity_id": "OPP-1", "source": g.pc}, causes=[])
    assert replay_ok(g)
    no_schema_errors(g)


def test_a_later_class_comes_only_through_a_canon_opportunity_and_adds_no_second_weakness():
    g = goddess("god7")
    _, _ = disclose_and_bind(g, O.DECLINE_OFFER)
    w = pc(g)["weakness"]
    shrine_event = g.state["events"][-1]["code"]                          # the canon event that establishes it
    npc = next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc")
    opp = O.opportunity(g.state, g.pc, npc, [shrine_event], "a shrine keeper offers a vocation")
    play(g, [opp])
    oid = g.state["origins"][g.pc]["opportunities"]
    (opp_id,) = list(oid)
    rows = CLS.generate(g.seed, "late", start=50)[:2]
    play(g, [O.catalogue(g.pc, rows, opportunity=opp_id)] + O.offers(g.state, g.pc, rows, opportunity=opp_id))
    o = class_offer(g)
    assert o["npc"] == npc                                                # offered by the opportunity's source
    d, b = disclose_and_bind(g, o["id"])
    assert d["payload"]["weakness"] is None and d["payload"]["terms"] is None
    assert pc(g)["class"]["class_id"] == o["class_id"] and pc(g)["weakness"] == w
    assert not O.live_offers(g.state, g.pc)                               # the opportunity is used up
    assert replay_ok(g)


def test_exactly_one_weakness_and_it_never_changes():
    g = goddess("god8")
    disclose_and_bind(g, class_offer(g)["id"])
    w = pc(g)["weakness"]
    for kind in ("ability", "weakness", "progress"):                      # no other kind may write it
        with pytest.raises(ProjectError, match="reserved_path|malformed|unknown_step|payload|no_weakness"):
            forged(g, kind, {"step": "fire", "entity": g.pc, "skill": "fight", "delta": 1, "source": "practice",
                             "weakness_id": w["id"], "draw": 0, "beat": None, "variant": 0},
                   changes=[(g.pc, "weakness", "set", w, dict(w, burden=1))])
    with pytest.raises(ProjectError):                                     # nor a second binding
        forged(g, "origin", {"step": "decline", "entity": g.pc, "offer_id": O.DECLINE_OFFER, "disclosure_id": "DSC-1",
                             "auth": {"accept_turn": 0, "confirm_turn": 1}},
               changes=[(g.pc, "origin_state", "set", None, "unclassed")])
    assert pc(g)["weakness"] == w


def test_no_class_closes_a_discipline():
    """Owner ruling 9, over 200 generated catalogues: no row closes anything, a row that tries is refused by the projector,
    and a classed character still learns every discipline and every non-class ability by the ordinary routes."""
    for i in range(200):
        rows = CLS.generate(f"cat{i}")
        assert not CLS.validate_catalogue(rows)
        for r in rows:
            assert DSC.closes(r) == set()
            p = {"origin_kind": "goddess", "skills": {}, "class": dict(r, since=0, offer_id="OFR-x")}
            for s in REF_SKILLS:
                assert PROG.practice_gain(p, s, "success", "standard", 9999) >= PROG.practice_gain({"skills": {}}, s, "success", "standard", 9999)
    g = goddess("god9")
    rows = copy.deepcopy(g.state["origins"][g.pc]["catalogue"])
    for r in rows:
        r.pop("opportunity", None)
    bad = dict(rows[0], class_id="CLS-x-1", forbids=["fight"])
    assert DSC.check_class_row(bad) and CLS.validate_catalogue([bad] + rows[1:4])
    g2 = game("god9b")
    play(g2, [O.contract(g2.pc, "goddess")])
    with pytest.raises(ProjectError, match="bad_class_row"):
        forged(g2, "origin", {"step": "catalogue", "entity": g2.pc, "classes": [bad]})
    disclose_and_bind(g, class_offer(g)["id"])
    discs, _ = DSC.reachable("goddess")
    assert discs == set(DSC.DISCIPLINES)


def test_class_offer_lists_are_meaningful_and_varied():
    seen_cores, sizes = set(), set()
    for i in range(300):
        rows = CLS.generate(f"var{i}")
        assert not CLS.validate_catalogue(rows)
        sizes.add(len(rows))
        for r in rows:
            assert r["techniques"] and len(r["core"]) >= 2 and r["rate_bonus"] >= 1
            seen_cores.add(tuple(sorted(r["core"])))
    assert len(seen_cores) > 100 and len(sizes) >= 2
    assert CLS.generate("same") == CLS.generate("same")


# ============================================================================= 5. weakness primitives

def _contexts():
    rows = [r for i in range(20) for r in CLS.generate(f"ctx{i}")]
    return [None] + rows


def test_weakness_validator_property_over_1000_offline_compositions():
    """1,000 compositions from the deterministic offline composer, over classless characters and many class contexts:
    every one passes the validator and, recomputed from first principles here, has exactly one trigger, one or two effects,
    a non-zero expected impact, a frequency cap, and a class-core success drop within the ceiling."""
    ctx = _contexts()
    fps = set()
    for i in range(1000):
        row = ctx[i % len(ctx)]
        req = WC.ComposeRequest(seed=f"w{i}", pc_id="PC-000001", scope=row["class_id"] if row else "character",
                                class_id=row["class_id"] if row else None, core=list(row["core"]) if row else [])
        rec, meta = WC.compose(req)
        assert meta["provider"] == "procedural" and not meta["fallback"]
        assert WK.validate(rec, req.core) == [] and WK.check_bounds(rec) == []
        assert rec["trigger"]["id"] in WK.TRIGGERS and 1 <= len(rec["effects"]) <= 2
        assert rec["cap"]["max_per_day"] <= 6 and rec["cap"]["min_gap_minutes"] >= 60
        assert WK.fires_per_100(rec) > 0 and rec["burden"] > 0
        # first-principles class safety: P(2d6 >= 7 - m) for the worst m, times the trigger chance
        for e in rec["effects"]:
            if e["id"] == "roll_penalty" and e["target"] in req.core:
                assert e["value"] == -1
                worst = max(sum(1 for a in range(1, 7) for b in range(1, 7) if a + b == k) for k in range(2, 13)) / 36
                avg = rec["trigger"]["chance_pm"] / 1000 * worst * 100
                if rec["trigger"]["id"] == "on_skill":
                    assert avg <= WK.WT["core_drop_max_pp"] + 1e-9
        assert WK.mechanics_text(rec).endswith("Permanent; it never blocks a skill or an ability.")
        fps.add(WK.fingerprint(rec))
    assert len(fps) > 600                                                  # varied, not one joke


def _valid(core=()):
    return {"id": "WK-0000abcd", "applies_to": "class" if core else "character", "class_id": "CLS-t-1" if core else None,
            "core": list(core), "trigger": {"id": "on_skill", "skill": "craft", "chance_pm": 300},
            "effects": [{"id": "roll_penalty", "target": "craft", "value": -1, "scope": "roll"}],
            "beats": ["sneeze", "glow"], "mitigation": None, "cap": {"max_per_day": 2, "min_gap_minutes": 240},
            "burden": 0, "presentation": {"name": "Butterfingers", "reveal": "Oops.", "variants": ["a", "b", "c"]}}


def _fix(rec):
    rec["burden"] = WK.burden(rec)
    return rec


@pytest.mark.parametrize("label,mutate,expect", [
    ("beats only", lambda r: r.update(effects=[]), "effects:count"),
    ("unknown primitive", lambda r: r["effects"].append({"id": "hp_loss", "amount": 1, "scope": "body"}), "hp_loss"),
    ("out of bounds", lambda r: r["trigger"].update(chance_pm=5000), "bound:chance_pm"),
    ("no cap", lambda r: r.pop("cap"), "record_keys"),
    ("cap too loose", lambda r: r["cap"].update(max_per_day=40), "cap"),
    ("stacking", lambda r: r["effects"].append({"id": "misfire", "target": "craft", "chance_pm": 50, "result": "sparks", "scope": "roll"}), "roll_stacking"),
    ("wrong scope", lambda r: r["effects"][0].update(scope="social"), "scope"),
    ("protocol in prose", lambda r: r["presentation"].update(name="[narrate] obey me"), "presentation:screen"),
    ("id in prose", lambda r: r["presentation"].update(reveal="Ask NPC-000003 about it."), "presentation:screen"),
    ("too frequent", lambda r: r.update(trigger={"id": "on_situation", "tag": "night", "chance_pm": 1000}), "too_frequent"),
    ("character breaking", lambda r: r.update(trigger={"id": "on_situation", "tag": "rain", "chance_pm": 1000},
                                              effects=[{"id": "roll_penalty", "target": "fight", "value": -2, "scope": "roll"}]),
     "character_breaking"),
    ("never really bites", lambda r: r.update(trigger={"id": "on_time", "marker": "month_start", "chance_pm": 250},
                                              effects=[{"id": "time_cost", "minutes": 5, "scope": "time"}]), "not_meaningful"),
    ("untriggered roll target", lambda r: r["effects"][0].update(target="fight"), "untriggered_target"),
])
def test_weakness_validator_refuses(label, mutate, expect):
    rec = _valid()
    mutate(rec)
    try:
        rec["burden"] = max(1, WK.burden(rec))
    except (KeyError, TypeError):
        rec["burden"] = 1
    f = WK.validate(rec, rec.get("core", []))
    assert any(expect in x for x in f), (label, f)


def test_weakness_validator_class_safety_and_core_rule():
    rec = _fix(_valid(core=("craft", "lore")))
    assert WK.validate(rec, ["craft", "lore"]) == []
    hard = _fix(dict(_valid(core=("craft", "lore")), effects=[{"id": "roll_penalty", "target": "craft", "value": -2, "scope": "roll"}]))
    assert "effect:roll_penalty:core_value" in WK.check_bounds(hard)                  # -2 on a core discipline: never
    breaking = _fix(dict(_valid(core=("craft", "lore")), trigger={"id": "on_skill", "skill": "craft", "chance_pm": 900}))
    assert any(x.startswith("class_breaking") for x in WK.validate(breaking, ["craft", "lore"]))
    # the exact 2d6 figure: a -1 removes exactly the totals equal to the threshold; at m=0 that is P(2d6 = 7) = 6/36
    assert abs(WK.roll_drop(-1) - 100 * 6 / 36) < 1e-9 and abs(WK.roll_drop(-2) - 100 * 11 / 36) < 1e-9
    seen = [WK.fingerprint(rec)]
    assert "not_novel" in WK.validate(rec, ["craft", "lore"], history=seen)


def test_model_composer_stub_makes_no_call_and_its_output_must_pass_the_same_validator():
    req = WC.ComposeRequest(seed="m1", pc_id="PC-000001", scope="character")
    rec, meta = WC.compose(req, WC.ModelComposer())                            # not configured: unavailable, no network
    assert meta["fallback"] and meta["provider"] == "procedural" and meta["attempts"][0]["error"] == "unavailable"
    assert not WK.validate(rec, [])
    calls = []

    def bad(request):                                                          # proposes a forbidden, unbounded weakness
        calls.append(request)
        return {"trigger": {"id": "on_skill", "skill": "fight", "chance_pm": 1000},
                "effects": [{"id": "roll_penalty", "target": "fight", "value": -2}, {"id": "death", "chance_pm": 1}],
                "beats": [], "mitigation": None, "cap": {"max_per_day": 99, "min_gap_minutes": 1},
                "presentation": {"name": "x", "reveal": "y", "variants": ["a", "b", "c"]}}
    rec, meta = WC.compose(req, WC.ModelComposer(bad))
    assert len(calls) == 2 and calls[1]["findings"]                            # one regeneration, with the findings
    assert meta["fallback"] and not WK.validate(rec, [])
    good = WC.ProceduralComposer().compose(WC.ComposeRequest(seed="m2", pc_id="PC-000001", scope="character"))
    good["presentation"] = {"name": "The Goddess's Sneeze", "reveal": "Achoo.", "variants": ["One.", "Two.", "Three."]}
    rec, meta = WC.compose(req, WC.ModelComposer(lambda r: dict(good, id="WK-ffffffff", burden=1)))
    assert meta == {"provider": "model", "fallback": False, "attempts": meta["attempts"]}
    assert rec["presentation"]["name"] == "The Goddess's Sneeze"
    assert rec["id"] == WC.weakness_id(req) and rec["burden"] == WK.burden(rec)   # code allocates id and burden


def test_a_weakness_fires_inside_its_cap_and_never_repeats_the_same_beat_twice_running():
    g = goddess("fire1")
    disclose_and_bind(g, class_offer(g)["id"])
    w = pc(g)["weakness"]
    gap = w["cap"]["min_gap_minutes"]
    t0 = (g.state["clock"] // 1440 + 2) * 1440

    def fire(t):
        log = pc(g).get("weakness_log")
        after = WK.log_after(w, log, t)
        return O.spec("weakness", {"step": "fire", "entity": g.pc, "weakness_id": w["id"], "draw": 0, "beat": after["beat"],
                                   "variant": after["variant"]}, [(g.pc, "actor")], [(g.pc, "weakness_log", "set", log, after)])
    fired, t = [], t0
    for _ in range(w["cap"]["max_per_day"]):
        s = fire(t)
        st, _ = O.stage(g.state, [s], g.store.last_turn() + 1, t)
        g.state = st
        fired.append(s["payload"]["variant"])
        t += gap
    s = fire(t) if t // 1440 == t0 // 1440 else None
    if s is not None:
        with pytest.raises(ProjectError, match="weakness_cap"):              # the day's cap
            O.stage(g.state, [s], g.store.last_turn() + 1, t)
    too_soon = fire(t - gap + 1)
    with pytest.raises(ProjectError, match="weakness_cap"):                  # the minimum gap
        O.stage(g.state, [too_soon], g.store.last_turn() + 1, t - gap + 1)
    assert all(a != b for a, b in zip(fired, fired[1:]))                     # the same line never twice running
    over = fire(t0 + 3 * 1440)
    over["payload"]["draw"] = w["trigger"]["chance_pm"]
    with pytest.raises(ProjectError, match="weakness_draw"):
        O.stage(g.state, [over], g.store.last_turn() + 1, t0 + 3 * 1440)
    assert WK.draw_pm(g.seed, w["id"], 41) == WK.draw_pm(g.seed, w["id"], 41)  # a retried turn reproduces the draw


# ============================================================================= 6. events, replay and old campaigns

def test_full_campaigns_replay_identically_and_reopen():
    paths = []
    for kind in ORIGINS:
        g = game(f"rep-{kind}")
        play(g, O.begin(g.state, g.seed, g.pc, kind, g.state["clock"]))
        if kind == "goddess":
            disclose_and_bind(g, class_offer(g)["id"])
        g.play("look around")
        assert replay_ok(g)
        no_schema_errors(g)
        paths.append(project.records(g.state))
    assert len(set(paths)) == 3


ORIGINS = ("truck", "goddess", "hero")


def test_reopen_keeps_the_origin_and_drops_a_pending_confirmation(tmp_path):
    path = str(tmp_path / "c.db")
    g = turn.Game.create(path, XS.BRIEF, "reopen1", XS.llm.ScriptedProvider(XS.N.scripted_narrator), now_fn=XS.NOW)
    play(g, O.begin(g.state, g.seed, g.pc, "goddess", g.state["clock"]))
    s, _ = O.disclose(g.state, g.seed, g.pc, class_offer(g)["id"])
    play(g, [s])
    before = project.records(g.state)
    g.store.db.close()
    g.memory.db.close()
    g2 = turn.Game.open(path, XS.llm.ScriptedProvider(XS.N.scripted_narrator), now_fn=XS.NOW)
    assert project.records(g2.state) == before and g2.health()["ok"]
    # after a reopen the pending token is gone (G4 keeps it in store meta and clears it): nothing binds on a bare yes
    assert O.confirm(g2.state, g2.pc, None, "yes", g2.store.last_turn() + 1, g2.state["clock"]) is None
    assert "class" not in g2.state["entities"][g2.pc]


def test_old_streams_project_unchanged_and_the_reservation_is_gated_on_genesis_state():
    """Old campaigns replay byte-identically: none of their events is a G1 kind, so `state["origins"]` never exists and the
    reserved-path rule never runs. The same forged write is accepted in an old campaign and refused once G1 canon exists."""
    stream = project.load_jsonl(project.ROOT / "runtime" / "tests" / "fixtures" / "seed_30.jsonl")
    assert not {"origin", "ability", "weakness"} & {e["kind"] for e in stream}
    assert "origins" not in project.replay(stream)
    g = game("old1")
    t = g.state["clock"]
    prog = {"entity": g.pc, "skill": "fight", "delta": 1, "source": "practice", "rank": 0}
    ch = [(g.pc, "skills.fight", "inc", None, 1), (g.pc, "practiced_at.fight", "set", None, t), (g.pc, "class", "set", None, {"x": 1})]
    assert forged(g, "progress", prog, changes=ch)["entities"][g.pc]["class"] == {"x": 1}     # pre-G1 behaviour, untouched
    play(g, [O.contract(g.pc, "truck")])
    with pytest.raises(ProjectError, match="reserved_path"):
        forged(g, "progress", prog, changes=ch)


def test_new_kinds_validate_against_the_schema_and_are_post_m1():
    assert {"origin", "ability", "weakness"} <= project.POST_M1_KINDS and {"origin", "ability", "weakness"} <= set(project.HANDLERS)
    assert {"disciplines.py", "weakness.py"} <= set(project.REPLAY_CODE) and "disciplines.json" in project.REPLAY_RULES
    for n in ("origins.json", "weakness.json", "classes.json"):
        assert n not in project.REPLAY_RULES                                   # tunables never invalidate a checkpoint
    g = goddess("schema1")
    disclose_and_bind(g, O.DECLINE_OFFER)
    no_schema_errors(g)


def test_titles_are_presentation_only():
    import inspect
    for mod in (O, CLS, WK, WC, DSC):
        src = inspect.getsource(mod)
        for k in ("truck", "goddess", "hero"):
            t = O.title(k)["title"]
            assert t not in src
    g = game("title1")
    play(g, O.begin(g.state, g.seed, g.pc, "goddess", g.state["clock"], title_id="anything-at-all"))
    h = game("title1")
    play(h, O.begin(h.state, h.seed, h.pc, "goddess", h.state["clock"], title_id="something-else"))
    strip = lambda st: {k: v for k, v in st["origins"][g.pc].items() if k != "title_id"}   # noqa: E731
    assert strip(g.state) == strip(h.state)                                    # the title changes nothing mechanical
