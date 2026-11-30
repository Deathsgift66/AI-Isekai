"""Phase 47 part A: every trait of every people does what its text says, through one typed fx vocabulary
(docs/systems/47_peoples_in_play.md, rules/peoples.json, runtime/peoples.py).

Each test fails without the interpreter: the fx lists, the hooks (referee, conditions, travel, carrying, practice,
thresholds, speech), the clock-driven burdens and the commands are all new in this phase."""
import copy
import hashlib

import pytest

from runtime import calendar as cal, character as C, conditions as CDN, consistency as CON, difficulty as D, llm, mechanics as M
from runtime import narration as N, peoples as PEOP, progression as PROG, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

LEVELS = ["easy", "moderate", "realism", None]


@pytest.fixture(autouse=True)
def _play_fast(monkeypatch):
    from runtime import security
    monkeypatch.setitem(security.SR, "turns_per_minute", 10 ** 9)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)


def make(seed="p47", level=None, **pro):
    b = copy.deepcopy(BRIEF)
    b["protagonist"].update(pro)
    g = turn.Game.create(":memory:", b, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    if level:
        D.set_level(g, level)
    return g


def replays(g) -> bool:
    return project.records(project.replay(g.store.events())) == project.records(g.state)


def log_hash(g) -> str:
    ev = [{k: v for k, v in e.items() if k != "rules_version"} for e in g.store.events()]
    return hashlib.sha256(project.canonical_json(ev).encode()).hexdigest()


def clear_seed(prefix="sun") -> str:
    """A seed whose first days are under an open sky (the weather is a pure function of seed and day)."""
    for i in range(200):
        s = f"{prefix}{i}"
        if all(cal.weather(s, d)["state"] not in PEOP.PE["weather"]["covered"] for d in (0, 1)):
            return s
    raise AssertionError("no clear seed")


def ctx(g, **kw):
    w = g.world()
    return PEOP.Ctx(g.state, g.pc, flags=D.flags(g), region=g.region, seed=g.seed, now=kw.pop("now", g.state["clock"]),
                    loc=kw.pop("loc", g.state["entities"][g.pc]["loc"]), **kw) if w else None


def parts(g, skill, **kw):
    return dict(PEOP.roll_parts(g.state, g.pc, skill, ctx=ctx(g, **kw)))


def wait_days(g, n):
    """No single wait runs longer than three days: wait in steps."""
    while n > 0:
        k = min(3, n)
        g.play(f"wait {k} day" + ("s" if k > 1 else ""))
        n -= k


def loc_of_kind(g, kind):
    return next(e["id"] for e in g.state["entities"].values() if e.get("type") == "loc" and e.get("kind") == kind)


# ---------- the vocabulary ----------

def test_every_fx_kind_in_the_file_is_implemented_and_documented():
    used = {x["kind"] for s in PEOP.SPECIES.values() for f in s["traits"]["features"] + s["traits"]["burdens"] for x in f.get("fx", [])}
    assert used <= PEOP.IMPLEMENTED
    assert used <= set(PEOP.PE["fx_kinds"])
    for s in PEOP.SPECIES.values():
        for f in s["traits"]["features"] + s["traits"]["burdens"]:
            assert "fx" in f, f["id"]
            for x in f["fx"]:
                for c in x.get("when", []) + x.get("unless", []):
                    assert c.split(":")[0] in {k.split(":")[0] for k in PEOP.PE["conditions"]} | {"place", "need_unmet", "town_has_temple",
                                                                                                   "target_present", "restrained", "far_from_people"}, (f["id"], c)
                if "topic" in x:
                    assert x["topic"] in PEOP.TOPICS
                for c in x.get("when", []):
                    if c.startswith("topic:"):
                        assert c[6:] in PEOP.TOPICS, c


def test_described_only_is_truthful_and_short():
    left = {sid: ids for sid, ids in C.described_only().items() if ids}
    first = ["human", "high_elf", "wood_elf", "dark_elf", "dwarf", "halfling", "orc", "beastkin", "drakekin", "demonkin",
             "vampire", "werewolf", "fae"]
    # drakekin keeps one described trait: test_character_creation pins "[described]" on the drakekin sheet
    assert {sid: left.get(sid, []) for sid in first} == {**{sid: [] for sid in first}, "drakekin": ["sworn_word"], "fae": ["true_name"]}
    flat = sorted(i for ids in left.values() for i in ids)
    assert flat == sorted(["sworn_word", "true_name", "cannot_leave_it", "no_hearth", "slow_to_start", "claimed", "debt_bound"])
    for sid, ids in left.items():
        for i in ids:
            assert PEOP.fx_of(sid, i) == []                   # described means: no fx at all, never a half-applied one
    assert "[described]" not in "\n".join(C.people_lines(make(species="dwarf").state, make(species="dwarf").pc))


# ---------- roll_mod, sense, law ----------

def test_roll_mod_reads_place_topic_and_time():
    g = make(species="high elf")
    assert parts(g, "lore", text="I study the old war history of this place").get("long_memory") == 1
    assert "long_memory" not in parts(g, "lore", text="I look at the bread")
    for i in range(40):
        w = make(seed=f"wood{i}", species="wood elf")
        forest = next((s for s in w.region["settlements"] if s["terrain"] in PEOP.PLACES["forest_terrain"]), None)
        if forest and w.region["settlements"][0]["terrain"] not in PEOP.PLACES["forest_terrain"]:
            break
    assert parts(w, "stealth", loc=forest["id"]).get("forest_step") == 1
    assert "forest_step" not in parts(w, "stealth", loc=w.region["settlements"][0]["id"])   # the city is no forest


def test_sense_cancels_darkness_only_where_its_condition_holds():
    g = make(species="high elf", seed=clear_seed("night"))
    night = cal.MIN_PER_DAY + 22 * 60
    root = g.region["settlements"][0]["id"]
    assert parts(g, "notice", now=night, loc=root, chosen=["darkness"]).get("starsight") == 1
    inn = loc_of_kind(g, "inn")
    assert "starsight" not in parts(g, "notice", now=night, loc=inn, chosen=["darkness"])   # no stars under a roof


def test_law_and_officials_take_a_beastkin_word_for_less():
    g = make(species="catgirl")
    warden = {"id": "NPC-x", "role": "gate warden"}
    assert parts(g, "persuade", target=warden).get("collar_shadow") == -1
    assert "collar_shadow" not in parts(g, "persuade", target={"id": "NPC-y", "role": "smith"})


# ---------- knows and time_factor (the referee's proposal) ----------

def test_knows_makes_the_attempt_easy_and_time_factor_shortens_it():
    g = make(species="dwarf")
    w = g.world()
    prop = {"feasible": True, "skill": "lore", "difficulty": "hard", "factors": [], "outcomes": {}}
    assert PEOP.adjust(w, prop, "I study the stonework of the wall for weak points")["difficulty"] == "easy"
    assert PEOP.adjust(w, prop, "I read the letter")["difficulty"] == "hard"
    e = make(species="wood elf")
    band = {"beats": [], "effects": [{"type": "time", "minutes": 60}]}
    got = PEOP.adjust(e.world(), {"feasible": True, "skill": "labor", "difficulty": "standard", "factors": [],
                                  "outcomes": {"success": band}}, "I forage for berries")
    assert got["outcomes"]["success"]["effects"][0]["minutes"] == 30
    plain = make()
    assert PEOP.adjust(plain.world(), prop, "I study the stonework") is prop      # no record: untouched


# ---------- severity_shift ----------

def _damage(g, amount, source, actor=None):
    seq = g.state["seq"] + 1
    return {"id": f"EVT-{seq:06d}", "seq": seq, "t_start": g.state["clock"], "t_end": g.state["clock"], "kind": "damage",
            "payload": {"entity": g.pc, "amount": amount, "source": source},
            "participants": [{"id": g.pc, "role": "target"}] + ([{"id": actor, "role": "actor"}] if actor else [])}


def test_severity_steps_by_what_dealt_the_wound():
    d = make(species="dwarf")
    assert CDN.from_damage(d.state, _damage(d, 2, "a burst of fire"), d.seed)["condition"]["kind"] == "bruise"   # forge-hardened
    assert CDN.from_damage(d.state, _damage(d, 2, "a fall"), d.seed)["condition"]["kind"] == "wound"
    h = make(species="high elf")
    warden = next(e["id"] for e in h.state["entities"].values() if e.get("role") in PEOP.PE["materials"]["armed_roles_iron"])
    got = CDN.from_damage(h.state, _damage(h, 2, "the attempt", warden), h.seed)["condition"]
    assert got["kind"] == "grave wound" and got["shifted"] == ["iron_sick"]
    plain = make()
    assert CDN.from_damage(plain.state, _damage(plain, 2, "the attempt", warden), plain.seed)["condition"]["kind"] == "wound"
    assert "shifted" not in CDN.from_damage(plain.state, _damage(plain, 2, "the attempt", warden), plain.seed)["condition"]


def test_hard_to_drop_softens_only_the_first_grave_wound_of_a_day():
    o = make(species="orc")
    first = CDN.from_damage(o.state, _damage(o, 3, "a club"), o.seed)
    assert first["condition"]["kind"] == "wound" and first["condition"]["shifted"] == ["hard_to_drop"]
    st = copy.deepcopy(o.state)
    st["entities"][o.pc].setdefault("conditions", {})["c1"] = first["condition"]
    o.state = st
    assert CDN.from_damage(o.state, _damage(o, 3, "a club"), o.seed)["condition"]["kind"] == "grave wound"


# ---------- factors: carrying, travel, practice ----------

def test_carrying_travel_and_practice_factors():
    h, g, plain = make(species="halfling"), make(species="giantkin"), make()
    lim = CON.LAW["carry_limit"]
    assert PEOP.carry_limit(h.state, h.pc) < lim < PEOP.carry_limit(g.state, g.pc) and PEOP.carry_limit(plain.state, plain.pc) is None
    heavy = {"rope": int(lim * 0.8 / CON.LAW["weights"]["rope"])}
    assert CON.can_carry(heavy, "rope", 1) and not CON.can_carry(heavy, "rope", 1, limit=PEOP.carry_limit(h.state, h.pc))
    d = make(species="dwarf")
    assert PEOP.travel_minutes(d.world(), 600) == 720 and PEOP.travel_minutes(plain.world(), 600) == 600
    hu = make(species="human", free_skill="craft")
    pc = dict(hu.state["entities"][hu.pc], practiced_at={"craft": 0})
    f = PEOP.cooldown_factor(hu.state, hu.pc)
    assert f == 0.75 and PROG.rested(pc, "craft", 45, f) and not PROG.rested(pc, "craft", 45)


def test_a_dwarf_journey_takes_a_fifth_longer_in_play():
    def leg(**pro):
        g = make(seed="road47", **pro)
        g.play("I go to Tubury") if any(s["name"] == "Tubury" for s in g.region["settlements"]) else None
        other = next(s for s in g.region["settlements"] if s["id"] != g.region["settlements"][0]["id"] and s["kind"] != "waypoint")
        r = g.play(f"I go to {other['name']}")
        mv = [e for e in g.store.events() if e["kind"] == "move" and e["payload"]["entity"] == g.pc][-1]
        assert replays(g)
        return mv["t_end"] - mv["t_start"], r
    human, _ = leg()
    dwarf, _ = leg(species="dwarf")
    assert dwarf > human


# ---------- first impressions and reception ----------

def test_first_impressions_follow_the_peoples_and_are_bounded():
    he = make(species="high elf")
    st = copy.deepcopy(he.state)
    npc = next(e for e in st["entities"].values() if e.get("type") == "npc")
    st["prose"].setdefault(npc["id"], {})["people"] = "dwarf"
    assert PEOP.impression(st, npc["id"], he.pc) == {"trust": -2}                       # Karn Dural, and proud blood
    st["prose"][npc["id"]]["people"] = "gnome"
    assert PEOP.impression(st, npc["id"], he.pc).get("trust", 0) >= 0
    hu = make(species="human")
    st2 = copy.deepcopy(hu.state)
    st2["prose"].setdefault(npc["id"], {})["people"] = "orc"
    assert PEOP.impression(st2, npc["id"], hu.pc) == {}                                 # everywhere: orcs' -1 floors at 0
    st2["prose"][npc["id"]]["people"] = "high_elf"
    assert PEOP.impression(st2, npc["id"], hu.pc) == {"trust": -1}                      # short years, to the long-lived
    assert PEOP.impression(make().state, npc["id"], make().pc) == {}                    # no record: nobody judges


def test_a_first_meeting_is_recorded_once_as_relate_events_and_replays():
    g = make(species="orc")
    g.play("look around")
    rel = [e for e in g.store.events() if e["kind"] == "relate" and e["payload"]["b"] == g.pc]
    assert rel and all(e["payload"]["delta"] >= -2 for e in rel)
    code = project._open_atom(g.state, g.pc, "prose.species")["code"]
    assert all(e["payload"]["reason_code"] == code for e in rel)
    n = len(rel)
    g.play("look around")
    assert len([e for e in g.store.events() if e["kind"] == "relate" and e["payload"]["b"] == g.pc
                and e["payload"]["reason_code"] == code]) == n
    assert replays(g)


def test_a_kind_deed_overcomes_a_cold_first_impression():
    g = make(species="orc")
    g.play("look around")
    npc = next(e["payload"]["a"] for e in g.store.events() if e["kind"] == "relate" and e["payload"]["b"] == g.pc)
    assert g.state["relationships"][f"{npc}|{g.pc}"]["trust"] <= -1
    st = g.state
    for day in (1, 2, 3):                                 # help, one a day (the existing bond rule: relationships.json `help`)
        seq = st["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 50 + day, "t_start": st["clock"] + day * 1440, "t_end": st["clock"] + day * 1440,
             "kind": "relate", "participants": [], "changes": [], "visibility": "private", **project.stamp(),
             "recorded_at": NOW(), "summary": "help", "salience": 1,
             "payload": {"a": npc, "b": g.pc, "axis": "trust", "delta": 1, "reason_code": st["events"][-1]["code"]}}
        st = project.apply(st, e)
    assert st["relationships"][f"{npc}|{g.pc}"]["trust"] >= 0


# ---------- the vampire: sun, thirst, threshold, feeding ----------

def test_vampire_day_thirst_and_threshold_cycle_in_play():
    seed = clear_seed()
    g = make(seed=seed, species="vampire")
    hp0 = g.state["entities"][g.pc]["hp"]
    assert parts(g, "persuade").get("sunbane") == -1                                    # by day, even shaded
    g.play("I go outside")
    hurt = [e for e in g.store.events() if e["kind"] == "damage" and e["payload"]["entity"] == g.pc and e["payload"]["source"] == "sunlight"]
    assert hurt and g.state["entities"][g.pc]["hp"] < hp0
    assert any(e["kind"] == "condition" and e["payload"]["entity"] == g.pc for e in g.store.events())
    inside = next(s["id"] for s in g.region["settlements"][0]["sites"] if s["kind"] == "inn")
    g.play(f"I go to {g.state['entities'][inside]['name']}")
    n = len(hurt)
    wait_days(g, 4)
    assert len([e for e in g.store.events() if e["kind"] == "damage" and e["payload"]["source"] == "sunlight"]) == n   # indoors: no burn
    assert PEOP.unmet(g.state, g.pc, "blood", D.flags(g))
    assert "the_thirst" in parts(g, "notice") and "beguile" not in [t[0] for t in PEOP.traits(g.state, g.pc)]
    assert "unmet" in g.play("/character").text
    # feeding is a typed deed on a willing or paid donor or an animal; never a silent taking
    who = next(p for p in g.world().present())
    label = who.get("role")
    r = g.play(f"/feed {label}")
    assert r.kind == "clarify" and "Nothing is taken unwilling" in r.text and PEOP.unmet(g.state, g.pc, "blood", D.flags(g))
    assert g.play("/feed animal").kind == "clarify"                               # no animal at an inn in a city
    copper = g.state["entities"][g.pc].get("inventory", {}).get("copper", 0)
    r = g.play(f"/feed {label} pay")
    if copper >= PEOP.PE["feed"]["price_copper"] and r.kind == "command":
        assert not PEOP.unmet(g.state, g.pc, "blood", D.flags(g))
        assert g.state["entities"][g.pc]["inventory"]["copper"] == copper - PEOP.PE["feed"]["price_copper"]
    else:
        assert r.kind == "clarify" and PEOP.unmet(g.state, g.pc, "blood", D.flags(g))
    manor = next(e for e in g.state["entities"].values() if e.get("type") == "loc" and e.get("kind") == "manor")
    ok, why = CON.entry(g.state, g.pc, manor, g.state["clock"])
    assert not ok and "uninvited" in why
    plain = make(seed=seed)
    assert CON.entry(plain.state, plain.pc, manor, plain.state["clock"])[0] in (True, False)
    assert "uninvited" not in CON.entry(plain.state, plain.pc, manor, plain.state["clock"])[1]
    assert replays(g)


def test_an_animal_can_be_fed_on_from_the_open_road(monkeypatch):
    """While a journey is open canon keeps loc at the inn the PC left; the road, not the inn, decides (PR #6 review)."""
    from runtime import survival as SURV
    g = make(seed="p47v", species="vampire")
    assert g.play("/feed animal").kind == "clarify"                                # at the city inn: no animal
    monkeypatch.setattr(SURV, "on_road", lambda state, pc: True)
    assert g.play("/feed animal").kind == "command"


def test_feeding_on_a_willing_donor_answers_the_thirst_and_witnesses_see():
    g = make(species="vampire")
    wait_days(g, 4)
    donor = next(p["id"] for p in g.world().present())
    w = PEOP._W(g, g.state, g.store.last_turn() + 1, raw=False)        # the donor has come to trust the PC
    PEOP._relate(w, donor, g.pc, "trust", 3, g.state["events"][-1]["code"])
    PEOP._commit(g, w, "trust", None)
    label = g.state["entities"][donor].get("role")
    r = g.play(f"/feed {label}")
    assert r.kind == "command" and "willingly" in r.text
    assert not PEOP.unmet(g.state, g.pc, "blood", D.flags(g))
    others = PEOP._present(g.state, g.state["entities"][g.pc]["loc"], but=(donor,))
    assert PEOP.revealed(g.state, g.pc) == bool(others)
    assert replays(g)


# ---------- the werewolf: the full moon ----------

def test_werewolf_moon_cycle_in_play_is_bounded_and_replays():
    g = make(seed="moon47", species="werewolf")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    before = {e["id"] for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"}
    g.play("wait 3 hours")
    ev = g.store.events()
    roll = [e for e in ev if e["kind"] == "roll" and "full moon" in e["payload"]["check"]]
    assert len(roll) == 1
    moon = g.state["prose"][g.pc]["moon"]
    assert f"d{full}" in moon
    after = {e["id"] for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"}
    assert before == after                                                       # never an off-screen death of anyone
    assert not [e for e in ev if e["kind"] == "status_change" and e["payload"].get("to") == "dead"]
    assert parts(g, "persuade", now=full * cal.MIN_PER_DAY + 20 * 60).get("moon_bound") == -1
    assert "moon_bound" not in parts(g, "fight", now=full * cal.MIN_PER_DAY + 20 * 60)
    assert replays(g)


@pytest.mark.parametrize("pick,r", [("fright", 0.1), ("livestock", 0.5), ("property", 0.8), ("hurt", 0.95)])
def test_a_lost_moon_night_is_engine_decided_and_bounded(monkeypatch, pick, r):
    from runtime import referee as REF, world as WORLD
    g = make(seed="moon47", species="werewolf")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    hp0 = g.state["entities"][g.pc]["hp"]
    alive = {e["id"] for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"}
    real_roll, real_rand = REF.roll, WORLD._rand
    monkeypatch.setattr(REF, "roll", lambda seed, t, index=0: [1, 1] if index >= 4700 and index < 4900 else real_roll(seed, t, index))
    monkeypatch.setattr(WORLD, "_rand", lambda seed, *k: r if k and k[0] == "wolf_night" else real_rand(seed, *k))
    n_claims = len(g.state["claims"])
    g.play("wait 3 hours")
    monkeypatch.undo()
    assert f"({pick})" in g.state["prose"][g.pc]["moon"]
    assert alive == {e["id"] for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"}
    if pick == "hurt":
        assert 1 <= g.state["entities"][g.pc]["hp"] < hp0
    else:
        assert len(g.state["claims"]) > n_claims                      # what the wolf did is something the town can know
    assert replays(g)


@pytest.mark.parametrize("pick,r", [("fright", 0.1), ("livestock", 0.5), ("property", 0.8)])
def test_a_lost_moon_night_on_the_road_touches_no_town(monkeypatch, pick, r):
    """While a journey is open canon keeps the PC's loc at the departure town: a lost night there must not create claims
    in that town, teach its residents, or frighten them (PR #6 review)."""
    from runtime import referee as REF, survival as SURV, world as WORLD
    g = make(seed="moon47", species="werewolf")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    n_claims, n_ev = len(g.state["claims"]), g.state["seq"]
    real_roll, real_rand = REF.roll, WORLD._rand
    monkeypatch.setattr(REF, "roll", lambda seed, t, index=0: [1, 1] if index >= 4700 and index < 4900 else real_roll(seed, t, index))
    monkeypatch.setattr(WORLD, "_rand", lambda seed, *k: r if k and k[0] == "wolf_night" else real_rand(seed, *k))
    monkeypatch.setattr(SURV, "on_road", lambda state, pc: True)
    g.play("wait 3 hours")
    monkeypatch.undo()
    moon = g.state["prose"][g.pc]["moon"]
    # the night is spent away from any town: the road counts as far from people (ridden out), or the wolf runs the road
    assert "on the road" in moon or "the change came, far from people; no one was harmed" in moon, moon
    assert len(g.state["claims"]) == n_claims
    new = [e for e in g.store.events() if e["seq"] > n_ev]
    assert not [e for e in new if e["kind"] in ("relate", "claim", "learn")]


def _lose_the_night(monkeypatch, r):
    from runtime import referee as REF, world as WORLD
    real_roll, real_rand = REF.roll, WORLD._rand
    monkeypatch.setattr(REF, "roll", lambda seed, t, index=0: [1, 1] if index >= 4700 and index < 4900 else real_roll(seed, t, index))
    monkeypatch.setattr(WORLD, "_rand", lambda seed, *k: r if k and k[0] == "wolf_night" else real_rand(seed, *k))


def _at_the_rise(g, n_ev):
    full = cal.next_full(0)
    rise = full * cal.MIN_PER_DAY + cal.moon(full)["rise"]
    return full, rise, [e for e in g.store.events() if e["seq"] > n_ev and e["kind"] in ("relate", "claim", "learn", "roll")
                         and e["t_start"] == rise]


@pytest.mark.parametrize("pick,r", [("fright", 0.1), ("livestock", 0.5), ("property", 0.8)])
def test_a_moonrise_in_the_first_stage_of_a_journey_touches_no_town(monkeypatch, pick, r):
    """A Realism journey that sets out this turn is saved AFTER the peoples step, so the record is not yet there: the road's
    own walking spans say where the wolf was at the rise, never the inn it left (review)."""
    from runtime import survival as SURV
    from runtime.tests.test_survival_road import journey
    g = make(seed="moon47", species="werewolf", level="realism")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    assert not SURV.on_road(g.state, g.pc) and g.state["clock"] < full * cal.MIN_PER_DAY + cal.moon(full)["rise"]
    _lose_the_night(monkeypatch, r)
    n_claims, n_ev = len(g.state["claims"]), g.state["seq"]
    before = {c["statement"] for c in g.state["claims"].values()}
    journey(g, "stages")                                      # the real thing: no on_road patch
    monkeypatch.undo()
    assert SURV.on_road(g.state, g.pc)
    full, rise, at_rise = _at_the_rise(g, n_ev)
    moon = g.state["prose"][g.pc]["moon"]
    assert f"d{full}" in moon and f"({pick})" not in moon and "wolf ran the lanes" not in moon, moon
    assert "on the road" in moon or "far from people; no one was harmed" in moon, moon
    assert not [e for e in at_rise if e["kind"] in ("relate", "claim", "learn")]
    assert not [c for c in g.state["claims"].values() if c["statement"] not in before and "wolf" in c["statement"].lower()]
    assert replays(g)


def test_a_moonrise_at_the_inn_with_no_journey_still_runs_the_lanes(monkeypatch):
    """The other direction: a Realism werewolf who stays put still has the town know what the wolf did."""
    g = make(seed="moon47", species="werewolf", level="realism")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    _lose_the_night(monkeypatch, 0.1)
    n_claims, n_ev = len(g.state["claims"]), g.state["seq"]
    g.play("wait 3 hours")
    monkeypatch.undo()
    assert "(fright)" in g.state["prose"][g.pc]["moon"]
    assert len(g.state["claims"]) > n_claims
    assert [e for e in g.store.events() if e["seq"] > n_ev and e["kind"] == "claim" and "wolf" in e["payload"].get("statement", "").lower()]
    assert replays(g)


def _moon_witnesses(g, n_ev, rise):
    """The NPCs the change at the rise was revealed to: the ones it frightened."""
    return {e["payload"]["a"] for e in g.store.events() if e["seq"] > n_ev and e["kind"] == "relate"
            and e["t_start"] == rise and e["payload"].get("b") == g.pc}


@pytest.mark.parametrize("order,where", [("I wait 3 hours and then I go to the market.", "inn"),
                                         ("I go to the market and then I wait 3 hours.", "market")])
def test_a_moonrise_in_a_compound_turn_is_seen_where_the_pc_was_at_the_rise(monkeypatch, order, where):
    """A wolf that waits across the rise at the inn and then walks to the market changed AT THE INN: the inn's people saw it,
    not the market's, and the wolf's claim is made there. A walk that ends before the rise puts the change at the market."""
    g = make(seed="moon47", species="werewolf")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    inn, market = g.state["entities"][g.pc]["loc"], loc_of_kind(g, "market")
    assert g.state["entities"][inn]["kind"] == "inn"
    _lose_the_night(monkeypatch, 0.1)
    n_ev = g.state["seq"]
    g.play(order)
    monkeypatch.undo()
    assert g.state["entities"][g.pc]["loc"] == market
    full, rise, at_rise = _at_the_rise(g, n_ev)
    assert "(fright)" in g.state["prose"][g.pc]["moon"]
    at = {"inn": inn, "market": market}
    seen = _moon_witnesses(g, n_ev, rise)
    there, elsewhere = set(PEOP._present(g.state, at[where])), set(PEOP._present(g.state, at[{"inn": "market", "market": "inn"}[where]]))
    assert there and elsewhere
    assert seen == there and not seen & elsewhere, (seen, there, elsewhere)
    (claim,) = [e for e in at_rise if e["kind"] == "claim" and "wolf" in e["payload"]["statement"].lower()]
    assert claim["payload"]["origin"]["place"] == at[where]
    assert replays(g)


def test_moonrise_witnesses_are_who_was_there_at_the_rise_not_at_the_end_of_the_wait(monkeypatch):
    """Off-screen moves are staged at the end of the wait, before the peoples step: the change at the rise is seen by whoever
    was at the inn AT the rise (the turn's timeline, `npc_loc_at`), so someone who walks out after it still saw it and
    someone who walks in after it did not. Someone who left on an earlier turn, before the rise, saw nothing."""
    from runtime.tests.test_things_m2 import send
    g = make(seed="moon47", species="werewolf")
    full = cal.next_full(0)
    rise = full * cal.MIN_PER_DAY + cal.moon(full)["rise"]
    wait_days(g, full)
    g.play("wait until evening")
    inn, market = g.state["entities"][g.pc]["loc"], loc_of_kind(g, "market")
    here, away = PEOP._present(g.state, inn), PEOP._present(g.state, market)
    assert len(here) >= 3 and away, (here, away)
    early, leaver, comer = here[0], here[1], away[0]
    with monkeypatch.context() as m:
        send(m, {early: market})
        g.play("wait 10 minutes")
    assert g.state["clock"] < rise and g.state["entities"][early]["loc"] == market
    assert g.state["entities"][leaver]["loc"] == inn and g.state["entities"][comer]["loc"] == market
    with monkeypatch.context() as m:
        _lose_the_night(m, 0.1)
        send(m, {leaver: market, comer: inn, early: market})
        n_ev = g.state["seq"]
        g.play("wait 3 hours")
    assert g.state["clock"] > rise and "(fright)" in g.state["prose"][g.pc]["moon"]
    assert g.state["entities"][leaver]["loc"] == market and g.state["entities"][comer]["loc"] == inn
    seen = _moon_witnesses(g, n_ev, rise)
    assert leaver in seen, seen                    # left after the rise: saw it
    assert comer not in seen, seen                 # came in after the rise: did not
    assert early not in seen, seen                 # left before the rise (guard)
    assert replays(g)


def test_restrained_the_change_passes_with_no_one_harmed():
    g = make(seed="moon47", species="werewolf")
    full = cal.next_full(0)
    wait_days(g, full)
    assert g.play("/restrain").kind == "command"
    g.play("wait until evening")
    g.play("wait 3 hours")
    assert "restrained" in g.state["prose"][g.pc]["moon"]
    assert not [e for e in g.store.events() if e["kind"] == "roll" and "full moon" in e["payload"]["check"]]
    assert replays(g)


# ---------- gifts: daily, counted in canon ----------

def test_daily_gifts_are_counted_and_bounded_by_difficulty():
    g = make(species="drakekin", level="moderate")
    target = next(p for p in g.world().present())
    r = g.play(f"/gift ember_breath {target['role']}")
    assert r.kind == "command" and ("singes" in r.text)
    assert PEOP.uses_today(g.state, g.pc, "ember_breath", g.state["clock"]) == 1
    assert "spent for today" in g.play("/gift ember_breath").text
    assert g.state["entities"][target["id"]]["status"] == "alive" and g.state["entities"][target["id"]]["hp"] >= 1
    assert g.state["relationships"][f"{target['id']}|{g.pc}"]["fear"] >= 1
    inv0 = dict(g.state["entities"][g.pc].get("inventory", {}))
    e = make(species="drakekin", level="easy")
    for _ in range(D.daily_uses(e, 1)):
        assert e.play("/gift ember_breath").kind == "command"
    assert "spent" in e.play("/gift ember_breath").text and D.daily_uses(e, 1) > 1
    assert g.state["entities"][g.pc].get("inventory", {}) == inv0                 # a gift makes no coin or item
    assert replays(g) and replays(e)


def test_boons_heal_steps_and_glamour():
    o = make(species="oni")
    assert o.play("/gift oni_strength").kind == "command"
    assert parts(o, "labor").get("oni_strength") == 1
    s = make(species="starborn")
    assert "Nothing on you" in s.play("/gift healing_touch").text                # no use spent on nothing
    assert PEOP.uses_today(s.state, s.pc, "healing_touch", s.state["clock"]) == 0
    f = make(species="fae")
    assert f.play("/gift glamour green eyes").kind == "command"
    from runtime import place as PL
    assert "green eyes" in PL.visible_pc(f.state, f.pc)
    assert replays(o) and replays(f)


def _hurt_starborn(monkeypatch, kind="bruise"):
    from runtime import referee as RF
    s = make(species="starborn")
    s.play("go to the market")
    if kind != "bruise":
        monkeypatch.setattr(CDN, "severity_for", lambda amount, hp_after, hp_max: CDN.SEVERITIES[kind])
    monkeypatch.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])
    s.play("I climb onto the stall roof")                       # a failed climb: the PC falls and is hurt
    monkeypatch.undo()
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    (cid, c), = s.state["entities"][s.pc]["conditions"].items()
    assert c["status"] == "active" and c["kind"] == kind
    return s, cid


@pytest.mark.parametrize("kind", ["bruise", "wound"])
def test_healing_touch_eases_one_step_and_the_wound_still_needs_rest(monkeypatch, kind):
    s, cid = _hurt_starborn(monkeypatch, kind)
    ent = lambda: s.state["entities"][s.pc]
    hp0, c0 = ent()["hp"], ent()["conditions"][cid]
    assert s.play("/gift healing_touch").kind == "command"
    c1 = ent()["conditions"][cid]
    assert c1["status"] == "active" and c1["heals_t"] > s.state["clock"] and c1["heals_t"] < c0["heals_t"]   # eased, not mended at once
    order = [x["name"] for x in CDN.CD["severity"]]
    assert order.index(c1["kind"]) == max(0, order.index(c0["kind"]) - 1)                              # one severity, no more
    s.play("look around")
    assert ent()["conditions"][cid]["status"] == "active" and ent()["hp"] == hp0                         # no rest, no mending
    s.play("wait a day")
    assert ent()["conditions"][cid]["status"] == "healed" and ent()["hp"] > hp0                         # its time comes
    assert replays(s)


def test_healing_touch_leaves_a_grave_wound_alone(monkeypatch):
    s, cid = _hurt_starborn(monkeypatch, "grave wound")
    before = dict(s.state["entities"][s.pc]["conditions"][cid])
    assert "beyond it" in s.play("/gift healing_touch").text
    assert s.state["entities"][s.pc]["conditions"][cid] == before
    assert PEOP.uses_today(s.state, s.pc, "healing_touch", s.state["clock"]) == 0


# ---------- forced checks: a temper ----------

def test_a_temper_check_runs_only_when_provoked():
    o = make(species="orc")
    o.play("look around")
    assert not [e for e in o.store.events() if e["kind"] == "roll" and "temper" in e["payload"]["check"]]
    npc = next(p["id"] for p in o.world().present())
    for turn_no in range(1, 80):                           # an insult: the endure check, and on a failure an hour of temper
        w = PEOP._W(o, o.state, turn_no, raw=False)
        w.events.append({"kind": "utterance", "payload": {"speaker": npc, "listener": o.pc, "act": "insult"}, "participants": []})
        PEOP._temper(o, w, None, D.flags(o), {"trigger": "provoked"})
        rolls = [e for e in w.events if e.get("kind") == "roll"]
        assert len(rolls) == 1 and "temper" in rolls[0]["payload"]["check"]
        if rolls[0]["payload"]["band"] == "failure":
            assert "seething" in w.state["prose"][o.pc]["moods"]
            st = w.state
            assert dict(PEOP.roll_parts(st, o.pc, "persuade", ctx=PEOP.Ctx(st, o.pc, now=st["clock"]))).get("seething") == -1
            assert "seething" not in dict(PEOP.roll_parts(st, o.pc, "fight", ctx=PEOP.Ctx(st, o.pc, now=st["clock"])))
            break
    else:
        raise AssertionError("no failed temper check in 80 turns")


# ---------- reveal ----------

def test_reveals_show_what_a_people_senses():
    wf = make(species="wingfolk")
    assert "The wind says tomorrow" in wf.play("/character").text
    dm = make(species="tiefling")
    from runtime import inspection as INS
    assert "consecrated" in INS.inspect(dm, "here") or "nothing hallowed" in INS.inspect(dm, "here")


# ---------- cannot (fae) and oath ----------

def test_fae_cannot_say_a_false_name_and_broken_oaths_stop_gifts():
    f = make(species="fae")
    npc = next(p for p in f.world().present())
    r = f.play(f'I say to the {npc["role"]} "My name is Morgan."')
    assert r.kind == "clarify" and "not your name" in r.text
    ok = f.play(f'I say to the {npc["role"]} "My name is Ren."')
    assert ok.kind == "turn"
    st = copy.deepcopy(f.state)
    st["open_items"]["PRM-x"] = {"id": "PRM-x", "kind": "promise", "holder": f.pc, "counterparty": npc["id"], "status": "broken", "event_seq": 1}
    assert "glamour" not in [t[0] for t in PEOP.traits(st, f.pc)] and PEOP.oath_broken(st, f.pc)
    d = make(species="drakekin")
    st2 = copy.deepcopy(d.state)
    st2["open_items"]["PRM-x"] = {"id": "PRM-x", "kind": "promise", "holder": d.pc, "counterparty": npc["id"], "status": "broken", "event_seq": 1}
    assert "ember_breath" not in [t[0] for t in PEOP.traits(st2, d.pc)]


# ---------- immune ----------

def test_giantkin_feel_no_freezing():
    for s in range(200):
        seed = f"cold{s}"
        d = next((d for d in range(270, 330) if cal.weather(seed, d)["temp_c"] <= -4), None)
        if d is not None:
            break
    lz, gk = make(seed=seed, species="lizardfolk"), make(seed=seed, species="giantkin")
    root = lz.region["settlements"][0]["id"]
    t = d * cal.MIN_PER_DAY + 12 * 60
    assert PEOP.holds("freezing", ctx(lz, now=t, loc=root))
    assert parts(lz, "fight", now=t, loc=root).get("cold_blood") == -1
    assert not PEOP.holds("freezing", ctx(gk, now=t, loc=root))


# ---------- balance ----------

def test_balance_every_roll_fx_is_one_step_and_the_clamp_holds():
    for s in PEOP.SPECIES.values():
        for f in s["traits"]["features"] + s["traits"]["burdens"]:
            for x in f["fx"]:
                if x["kind"] in ("roll_mod",):
                    assert x["value"] in (-1, 1), f["id"]
                if x["kind"] == "first_impression":
                    assert abs(x["steps"]) <= PEOP.PE["impression"]["max_steps"]
                if x["kind"] == "severity_shift":
                    assert x["by"] in (-1, 1)
                if x["kind"] == "daily":
                    assert x["uses"] == 1 and x["effect"]["type"] in PEOP.PE["daily_effects"]
    lo, hi = C.CC["species_mod_range"]
    g = make(species="vampire")
    for sk in C.SKILLS:
        v, _ = PEOP.roll_mod(g.state, g.pc, sk, ctx=ctx(g, now=5 * cal.MIN_PER_DAY + 12 * 60))
        assert lo <= v <= hi
    assert C.within_clamp(C.CLAMP, 2) == 0


def _net(g, now, loc=None, chosen=()):
    return sum(PEOP.roll_mod(g.state, g.pc, sk, ctx=ctx(g, now=now, loc=loc or g.state["entities"][g.pc]["loc"], chosen=list(chosen)))[0]
               for sk in C.SKILLS)


def test_vampire_by_day_and_werewolf_at_full_moon_are_worse_off_than_a_human():
    seed = clear_seed()
    hu, va, ww = make(seed=seed, species="human"), make(seed=seed, species="vampire"), make(seed=seed, species="werewolf")
    root = hu.region["settlements"][0]["id"]
    noon = 12 * 60
    assert _net(va, noon, root) < _net(hu, noon, root)
    full = cal.next_full(0) * cal.MIN_PER_DAY + 21 * 60
    assert _net(ww, full, root) < _net(hu, full, root)
    assert _net(va, 4 * cal.MIN_PER_DAY + noon, root) < _net(va, noon, root)       # unfed by day: worse still


# ---------- difficulty gates ----------

@pytest.mark.parametrize("level", LEVELS)
def test_burdens_apply_only_where_weaknesses_are_on(level):
    g = make(species="vampire", level=level)
    on = D.flags_for(level)["weaknesses"]
    assert ("sunbane" in parts(g, "notice", now=12 * 60)) == on
    assert ("night_gifted" in [t[0] for t in PEOP.traits(g.state, g.pc, D.flags(g))])           # features always
    manor = next(e for e in g.state["entities"].values() if e.get("type") == "loc" and e.get("kind") == "manor")
    assert PEOP.threshold(g.state, g.pc, manor, D.flags(g))[0] == (not on)
    d = make(species="dwarf", level=level)
    assert PEOP.travel_minutes(d.world(), 600) == (720 if on else 600)


@pytest.mark.parametrize("level", LEVELS)
def test_prejudice_applies_only_where_prejudice_is_on(level):
    g = make(species="orc", level=level)
    npc = next(e["id"] for e in g.state["entities"].values() if e.get("type") == "npc")
    on = D.flags_for(level)["prejudice"]
    assert bool(PEOP.impression(g.state, npc, g.pc, D.flags(g))) == on
    g.play("look around")
    rel = [e for e in g.store.events() if e["kind"] == "relate" and e["payload"]["b"] == g.pc]
    assert bool(rel) == on
    assert ("regard by people" in PEOP.voice_line(g.state, npc, g.pc, D.flags(g))) == on


@pytest.mark.parametrize("level", LEVELS)
def test_daily_uses_follow_the_power_cap(level):
    g = make(species="drakekin", level=level)
    n = D.daily_uses(g, 1)
    assert n == (1 if D.flags_for(level)["power_cap"] else D.DF["easy_daily_uses"])
    for _ in range(n):
        assert g.play("/gift ember_breath").kind == "command"
    assert "spent" in g.play("/gift ember_breath").text


@pytest.mark.parametrize("level", LEVELS)
def test_realism_reads_the_harder_numbers(level):
    g = make(species="vampire", level=level)
    flags = D.flags(g)
    x = next(x for _, x in PEOP.has_fx(g.state, g.pc, "need", flags)) if flags["weaknesses"] else None
    if x:
        assert PEOP.lv(x["every_days"], flags) == (2 if level == "realism" else 3)


# ---------- nothing changes for anyone without a people ----------

def test_species_less_campaigns_are_unchanged_by_the_peoples_step(monkeypatch):
    script = ["look around", "I search the room carefully", "/character", "I ask the innkeeper about work", "wait an hour",
              "I go outside", "wait 2 hours"]

    def run():
        g = make(seed="nochange47")
        return [g.play(t).text for t in script], log_hash(g)
    on = run()
    monkeypatch.setattr(PEOP, "step", lambda game, s, e, o, t: (s, e))
    monkeypatch.setattr(PEOP, "roll_mod", lambda *a, **k: (0, None))
    monkeypatch.setattr(PEOP, "adjust", lambda w, prop, text: prop)
    monkeypatch.setattr(PEOP, "threshold", lambda *a, **k: (True, ""))
    monkeypatch.setattr(PEOP, "voice_line", lambda *a, **k: "")
    monkeypatch.setattr(PEOP, "shift_severity", lambda st, ev, sev, flags=None: (sev, []))
    assert run() == on


def test_vampire_sun_follows_the_places_a_compound_turn_passed_through():
    """'wait 2 hours, then go to the inn' from the open market: the wait is under the sky, only the walk ends indoors."""
    seed = clear_seed()
    g = make(seed=seed, species="vampire")
    sett = g.region["settlements"][0]
    market = next(s for s in sett["sites"] if s["kind"] == "market")["id"]
    inn = next(s for s in sett["sites"] if s["kind"] == "inn")["id"]
    g.play(f"I go to {g.state['entities'][market]['name']}")
    assert g.state["entities"][g.pc]["loc"] == market
    n = len([e for e in g.store.events() if e["kind"] == "damage" and e["payload"]["source"] == "sunlight"])
    g.play(f"I wait 2 hours and then go to {g.state['entities'][inn]['name']}")
    assert g.state["entities"][g.pc]["loc"] == inn
    assert len([e for e in g.store.events() if e["kind"] == "damage" and e["payload"]["source"] == "sunlight"]) > n   # the wait was outdoors
    # the reverse: two hours waiting indoors, then a short walk out, burn for the walk at most, not for the whole turn
    from runtime import timeline as TL
    m = len([e for e in g.store.events() if e["kind"] == "damage" and e["payload"]["source"] == "sunlight"])
    s0, t0, k = g.state, g.state["clock"], len(g.store.events())
    g.play(f"I wait 2 hours and then go to {g.state['entities'][market]['name']}")
    moves = [e for e in g.store.events()[k:] if e["kind"] == "move" and e["payload"]["entity"] == g.pc]
    assert moves and moves[0]["payload"]["from"] == inn
    tl = TL.build(s0, g.state, g.store.events()[k:], g.pc, region=g.region)
    assert PEOP._sunlit_minutes(g, tl, t0, g.state["clock"]) <= 20      # not the whole turn at the market


def test_night_mending_closes_one_severity_not_the_whole_wound(monkeypatch):
    """Night-gifted: 'wounds short of grave close a severity overnight if fed': a wound is a bruise by dawn, still mending."""
    from runtime import referee as RF
    v = make(species="vampire")
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(CDN, "severity_for", lambda amount, hp_after, hp_max: CDN.SEVERITIES["wound"])
    monkeypatch.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])
    v.play("I climb onto the table")                              # a failed climb indoors: a wound, no sun
    monkeypatch.undo()
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    (cid, c0), = v.state["entities"][v.pc]["conditions"].items()
    hp0 = v.state["entities"][v.pc]["hp"]
    assert c0["kind"] == "wound"
    v.play("I wait until tomorrow morning.")                      # crosses a dawn, fed
    c1 = v.state["entities"][v.pc]["conditions"][cid]
    assert c1["status"] == "active" and c1["kind"] == "bruise" and v.state["entities"][v.pc]["hp"] == hp0
    assert c1["heals_t"] < c0["heals_t"]
    assert replays(v)



@pytest.mark.parametrize("waits", [["wait 3 days"], ["wait 1 day"] * 3])
def test_night_mending_is_judged_at_each_dawn_not_at_the_turns_end(monkeypatch, waits):
    """Realism thirst lapses after two days: the first two dawns are fed and mend (wound -> bruise -> closed), whether the
    three days are waited at once or a day at a time. One long wait ending unfed used to skip every dawn."""
    from runtime import referee as RF
    v = make(species="vampire", level="realism")
    monkeypatch.setattr(CDN, "severity_for", lambda amount, hp_after, hp_max: CDN.SEVERITIES["wound"])
    monkeypatch.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])
    v.play("I climb onto the table")
    monkeypatch.undo()
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    (cid, c0), = v.state["entities"][v.pc]["conditions"].items()
    assert c0["kind"] == "wound" and c0["heals_t"] > v.state["clock"] + 3 * cal.MIN_PER_DAY
    for w in waits:
        v.play(w)
    assert PEOP.unmet(v.state, v.pc, "blood", D.flags(v))             # unfed by the end
    c1 = v.state["entities"][v.pc]["conditions"][cid]
    assert c1["status"] == "healed" and c1["heals_t"] == 2 * cal.MIN_PER_DAY + 300    # closed at the second (fed) dawn
    assert replays(v)


# ---------- /review keeps the superseded turn's dice for the peoples' own checks ----------

def _moon_rolls(g):
    return [e for e in g.store.events() if e["kind"] == "roll" and "full moon" in e["payload"]["check"]]


def test_review_across_a_moonrise_keeps_the_moon_roll_of_the_superseded_turn():
    g = make(seed="moon47", species="werewolf")
    g.play("/confirm off")
    wait_days(g, cal.next_full(0))
    g.play("wait until evening")
    r1 = g.play("wait 3 hours")
    first = _moon_rolls(g)
    assert len(first) == 1 and first[0]["turn"] == r1.turn
    r2 = g.play("/review wait 4 hours")
    assert r2.turn == r1.turn + 1, r2.text
    again = [e for e in _moon_rolls(g) if e["turn"] == r2.turn]
    assert len(again) == 1
    a, b = first[0]["payload"], again[0]["payload"]
    assert a["dice"] == b["dice"] and a["seed"] == b["seed"] and a["band"] == b["band"]     # never rerolled
    assert a["dice"] == REF_roll(g.seed, r1.turn, 4700 + cal.next_full(0) % 200)


def test_an_ordinary_moon_turn_rolls_on_its_own_turn_number():
    g = make(seed="moon47", species="werewolf")
    wait_days(g, cal.next_full(0))
    g.play("wait until evening")
    r = g.play("wait 3 hours")
    (roll,) = _moon_rolls(g)
    assert roll["turn"] == r.turn and roll["payload"]["dice"] == REF_roll(g.seed, r.turn, 4700 + cal.next_full(0) % 200)


def REF_roll(seed, t, index):
    from runtime import referee as REF
    return REF.roll(seed, t, index)


def test_the_walk_of_an_arrival_move_is_the_road_at_moonrise():
    """A journey that arrives this turn without a camp ends in a `move` (no record, no camp span): during its walk the PC is on
    the road, so a moonrise there touches no town; once it has arrived they are at the destination (review). The
    peoples clock reads the turn's timeline (runtime/timeline.py)."""
    from runtime import timeline as TL
    g = make(seed="moon47", species="werewolf", level="realism")
    st = g.state
    t0 = st["clock"]
    mv = {"kind": "move", "payload": {"entity": g.pc}, "t_start": t0, "t_end": t0 + 300, "participants": [{"id": g.pc, "role": "actor"}]}
    tl = TL.build(st, st, [mv], g.pc)
    assert tl.on_road_at(t0 + 150)                                  # mid-walk: the road
    assert not tl.on_road_at(t0 + 400)                              # arrived: the destination
    short = dict(mv, t_end=t0 + 20)
    assert not TL.build(st, st, [short], g.pc).on_road_at(t0 + 10)  # crossing a street is no road


def test_a_saved_journey_does_not_cover_a_moonrise_after_this_turns_arrival():
    """The journey record is cleared by the survival step, AFTER the peoples step: a staged journey that arrives this turn
    still reads as open here. A moonrise after the arrival move is at the destination (town and all); one before it, or in
    a turn with no arrival, is still on the road (review)."""
    from runtime import survival as SURV, timeline as TL
    from runtime.tests.test_survival_road import FAR_SEED, journey, stock_up
    g = make(seed=FAR_SEED, level="realism")
    stock_up(g, 3)
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc)                              # the record is open when the peoples step reads it
    st, t0 = g.state, g.state["clock"]
    arrival = {"kind": "move", "payload": {"entity": g.pc}, "t_start": t0, "t_end": t0 + 100, "participants": [{"id": g.pc, "role": "actor"}]}
    arrives = {"journey_after": "", "book": []}                    # the arrival's plan: the journey closes this turn
    tl = TL.build(st, st, [arrival], g.pc, arrives)
    assert tl.on_road_at(t0 + 50)                                   # mid-walk of the last leg: the road
    assert not tl.on_road_at(t0 + 200)                              # waited past the arrival: the destination
    assert TL.build(st, st, [], g.pc).on_road_at(t0 + 200)          # no arrival this turn: the open journey covers it


def test_the_moonrise_context_honours_an_explicit_off_road_answer():
    """Review: the moment's own answer said 'arrived', but Ctx.on_road still read the saved, not-yet-cleared journey record, so
    the town's change was skipped as 'far from people'. An explicit road=False is the answer; the record is read only when
    the caller gives none."""
    from runtime import survival as SURV
    from runtime.tests.test_survival_road import FAR_SEED, journey, stock_up
    g = make(seed=FAR_SEED, level="realism")
    stock_up(g, 3)
    journey(g, "stages")
    st, here = g.state, g.state["entities"][g.pc]["loc"]
    assert SURV.on_road(st, g.pc)
    arrived = PEOP.Ctx(st, g.pc, now=st["clock"], loc=here, road=False)
    assert not arrived.on_road() and arrived.kind() != "road"
    assert PEOP.Ctx(st, g.pc, now=st["clock"], loc=here, road=True).on_road()
    assert PEOP.Ctx(st, g.pc, now=st["clock"], loc=here).on_road()          # no answer given: the open record says road


def _rope_offer(species, ropes):
    """A stallholder's answer to the PC buying one more rope while carrying `ropes` and 100 copper."""
    from runtime import psychology as PSY
    g = make(species=species) if species else make()
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["inventory"] = {"rope": ropes, "copper": 100}
    g.state = st
    seller = next(i for i, e in st["entities"].items() if e.get("type") == "npc" and "rope" in PSY.ECON["role_sells"].get(e.get("role"), []))
    return PSY.decide(g.world(), seller, "sell", "rope", 1).reasons


def test_a_shop_sale_is_held_to_the_buyers_own_carrying_limit():
    """Review: the shop's capacity check used the law's limit, so a halfling could buy past their own and a giantkin
    was refused within theirs. Six ropes and 100 copper weigh 13; one more rope is 15."""
    full = ["the PC cannot carry it"]
    assert _rope_offer("halfling", 6) == full                     # 15 > the halfling's 13.4
    assert _rope_offer(None, 6) != full                           # 15 <= the law's 20
    assert _rope_offer(None, 9) == full and _rope_offer("giantkin", 9) != full     # 21: over the law, within the giantkin's 30


def test_witnesses_after_this_turns_arrival_are_the_people_at_the_destination(monkeypatch):
    """Review: _present hid everyone while the saved journey record was still open (survival clears it after the
    peoples step), so a moonrise judged off the road (this turn's arrival) had no witnesses although people were there.
    The moonrise's own off-road answer (the turn's timeline) decides who is with the PC; with no answer the open record
    still hides them."""
    from types import SimpleNamespace
    from runtime import survival as SURV, timeline as TL
    from runtime.tests.test_survival_road import journey
    g = make(seed="moon47", species="werewolf", level="realism")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    journey(g, "stages")
    if not SURV.on_road(g.state, g.pc):
        pytest.skip("the journey did not stay open")
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    people = sorted(e for e, v in st["entities"].items() if v.get("type") == "npc" and v.get("loc") == here
                    and v.get("status", "alive") == "alive")
    assert people
    flags = PEOP.flags_of(g)
    (_, x), = [(fid, x) for fid, x in PEOP.has_fx(st, g.pc, "forced", flags) if x["trigger"] == "full_moon_rise"]
    rise = full * cal.MIN_PER_DAY + cal.moon(full)["rise"]
    seen = []
    monkeypatch.setattr(PEOP, "_reveal", lambda w, pc, witnesses, how, t=None: seen.append(sorted(witnesses)))
    _lose_the_night(monkeypatch, 0.1)
    w = PEOP._W(g, st, g.store.last_turn() + 1, [], raw=True, t=rise)
    out = SimpleNamespace(beats=[], stop=None, survival_note="", peoples_note="")
    arrived = TL.build(st, st, [], g.pc, {"journey_after": "", "book": []})   # the journey closes this turn: off the road
    assert not arrived.on_road_at(rise) and arrived.loc_at(rise) == here
    PEOP._moonrise(g, w, out, flags, x, full, rise, arrived)
    assert seen and seen[-1] == people, (seen, people)


def _bruised_to_one_hp_at_the_market_before_dawn(monkeypatch):
    """A fed vampire in the open market, bruised down to 1 hp in the small hours, at 04:00: the bruises mend at dawn."""
    from runtime import referee as RF
    g = make(seed=clear_seed(), species="vampire")
    market = next(s for s in g.region["settlements"][0]["sites"] if s["kind"] == "market")["id"]
    g.play(f"I go to {g.state['entities'][market]['name']}")
    t = g.state["clock"]
    g.play(f"wait {((t // 1440 + 1) * 1440 + 120 - t) // 60} hours")
    with monkeypatch.context() as m:
        m.setattr(CDN, "severity_for", lambda amount, hp_after, hp_max: CDN.SEVERITIES["bruise"])
        m.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])
        m.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
        for k in range(16):
            if g.state["entities"][g.pc]["hp"] <= 1:
                break
            g.play(("I climb the wall", "I climb onto the roof")[k % 2])
    t = g.state["clock"]
    assert g.state["entities"][g.pc]["hp"] == 1 and t % 1440 < 240 and g.state["entities"][g.pc]["loc"] == market
    g.play(f"wait {(t // 1440) * 1440 + 240 - t} minutes")
    assert g.state["clock"] % 1440 == 240
    return g


def test_sun_after_dawn_burns_the_hp_the_nights_mending_gave_back_in_one_long_wait_as_in_two(monkeypatch):
    """04:00 at 1 hp, fed, bruised: the bruises close at dawn and give hp back, then the morning sun burns it. 'wait 6
    hours' used to charge the sun against the pre-dawn 1 hp (floored to nothing) and end healthier than 1 h + 5 h."""
    def run(waits):
        g = _bruised_to_one_hp_at_the_market_before_dawn(monkeypatch)
        k = len(g.store.events())
        for w in waits:
            g.play(w)
        pc = g.state["entities"][g.pc]
        assert replays(g)
        return (g.state["clock"], pc["hp"],
                [(e["payload"]["source"], e["payload"]["amount"]) for e in g.store.events()[k:] if e["kind"] == "damage"],
                sorted((c["kind"], c["status"]) for c in pc["conditions"].values()))    # (a new wound's site follows its event's seq)
    compound, split = run(["wait 6 hours"]), run(["wait 1 hour", "wait 5 hours"])
    assert split[2] and all(src == "sunlight" for src, _ in split[2])       # the split's morning really burned
    assert compound == split
