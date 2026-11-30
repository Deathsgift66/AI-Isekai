"""D6 (owner decision, 2026-11-05): laws apply to NPCs and to the player. NPCs may break laws at a rate tied to traits,
needs and circumstances; every violation has plausible detection, enforcement, exemptions and consequences through the
existing watch. Curfew and banned goods bind NPCs (SIM-08). Faction membership: a PC can no longer be a member of a
faction that has barred them, and joining a rival is checked (QST-10, QST-11).

Oracles come from the event log, rules/watch.json and the timetable (place.scheduled), not from the law code's own
bookkeeping."""
import collections
import copy
import json
from pathlib import Path

import pytest

from runtime import calendar as cal, consistency as CON, factions as FAC, offscreen as OFF, place as PL, project, watch as WATCH
from runtime.tests.test_p40_offscreen import game, run, town

WT = json.loads((Path(__file__).parents[2] / "rules" / "watch.json").read_text())
NL = WT["npc_law"]
STREETS = ("city", "town", "village", "waypoint")


def raw(g, st, kind, payload, changes=(), parts=()):
    st, _ = g._raw(st, kind, payload, st["clock"], st["clock"], 99, parts=parts, changes=changes)
    return st


def with_laws(g, st, *kinds):
    """The laws of the given faction kinds in force in the PC's town from now, passed by the town's factions."""
    here = town(g)
    facs = sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")
    laws = [dict(FAC.FR["laws"][k], by=facs[i % len(facs)], from_t=st["clock"]) for i, k in enumerate(kinds)]
    return raw(g, st, "faction", {"faction": facs[0], "step": "law"}, [(here, "laws", "set", st["entities"][here].get("laws"), laws)])


def folk(g, st):
    return [k for k in OFF.townsfolk(st, g.region, town(g)) if st["entities"][k].get("role") != "child"]


def kind_at(st, loc):
    return st["entities"].get(loc, {}).get("kind")


def out_of_doors(st, e, loc, law):
    """Independent reading of 'abroad': the lanes or an open-air place, or a house not one's own and not exempt."""
    k = kind_at(st, loc)
    if k in STREETS:
        return True
    if k in law["exempt_kinds"]:
        return False
    own = loc in ((e.get("routine") or {}).get("night"), e.get("home_loc"))
    return not own or k in PL.PLC["open_air_kinds"]


def office_or_licence(e, law):
    ex = NL["exempt"][law["id"]]
    return e.get("role") in ex["offices"] + ex["licences"] or (ex["members"] and e.get("faction") == law.get("by"))


# ---------- who keeps the curfew ----------

def test_d6_the_curfew_sends_the_law_abiding_indoors():
    """SIM-08: with no law, townsfolk rest in the lanes and open-air places at night; under a curfew only the exempt
    and the few who defy it that night are out."""
    out_free, out_law, people = 0, 0, 0
    for seed in ("d6a", "d6b", "d6c", "d6d"):
        g = game(seed)
        st = with_laws(g, g.state, "watch")
        law = FAC.laws(st, town(g), st["clock"])[0]
        for night in range(1, 15):
            t = (cal.day(st["clock"]) + night) * cal.MIN_PER_DAY + 22 * 60
            for k in folk(g, st):
                e = st["entities"][k]
                if office_or_licence(e, law) or PL.bedbound(e):
                    continue
                people += 1
                free = PL.scheduled(e, t, g.region, g.state)          # no law in this state
                kept = PL.scheduled(e, t, g.region, st)
                out_free += out_of_doors(st, e, free, law)
                out_law += out_of_doors(st, e, kept, law)
                if out_of_doors(st, e, kept, law):
                    assert kept == free                                 # a defier stays where the day put them
    assert out_free >= 0.15 * people                                     # control: many are abroad with no curfew
    assert out_law <= 0.25 * out_free and out_law < out_free              # the curfew keeps most of them in


def test_d6_the_watch_and_the_licensed_keep_their_night_posts():
    g = game("d6e")
    st = with_laws(g, g.state, "watch")
    law = FAC.laws(st, town(g), st["clock"])[0]
    for k in folk(g, st):
        e = st["entities"][k]
        if e.get("role") in NL["exempt"]["curfew"]["offices"] + NL["exempt"]["curfew"]["licences"]:
            assert WATCH.exempt(e, law)
            t = (cal.day(st["clock"]) + 1) * cal.MIN_PER_DAY + 23 * 60
            assert PL.scheduled(e, t, g.region, st) == PL.scheduled(e, t, g.region, g.state)
    assert WATCH.exempt({"role": "midwife"}, law) and not WATCH.exempt({"role": "scribe"}, law)


def test_d6_banned_goods_spare_members_of_the_faction_whose_law_it_is():
    law = dict(FAC.FR["laws"]["trade"], by="FAC-000002", from_t=0)
    assert WATCH.exempt({"role": "stallholder", "faction": "FAC-000002"}, law)
    assert not WATCH.exempt({"role": "stallholder", "faction": "FAC-000001"}, law)
    assert not WATCH.exempt({"role": "stallholder"}, law)


def test_d6_defiance_follows_traits_needs_circumstances_and_record():
    base = {"id": "NPC-1", "role": "scribe"}
    calm = {"caution": 2, "honesty": 2, "assertiveness": -2, "temper": -2}
    wild = {"caution": -2, "honesty": -2, "assertiveness": 2, "temper": 2}
    c = WATCH.defy_chance
    assert c(base, wild, "curfew", 0, 50) > c(base, {}, "curfew", 0, 50) > c(base, calm, "curfew", 0, 50) >= 0   # traits
    assert c(dict(base, role="fence"), {}, "curfew", 0, 50) > c(base, {}, "curfew", 0, 50)                       # a night trade
    assert c(dict(base, agenda={"kind": "court"}), {}, "curfew", 0, 50) > c(base, {}, "curfew", 0, 50)          # a sweetheart
    assert c(base, {}, "banned_goods", 0, 0) > c(base, {}, "banned_goods", 0, 100)                               # poverty
    assert c(dict(base, role="fence"), {}, "curfew", 3, 50) < c(dict(base, role="fence"), {}, "curfew", 0, 50)   # deterrence
    assert c(dict(base, role="fence"), wild, "curfew", 0, 0) <= NL["defy_max"]
    rate = sum(WATCH.defies(dict(base, id=f"N{i}"), {}, "curfew", 7, 0, 50) for i in range(4000)) / 4000
    assert abs(rate - c(base, {}, "curfew", 0, 50)) < 0.015                                                       # the draw is fair


# ---------- breaches off-screen: detection, enforcement, consequences ----------

def lived(seed, kinds, days, step=1, patch=None):
    g = game(seed)
    st = with_laws(g, g.state, *kinds)
    d0 = cal.day(st["clock"])
    log = []
    for a in range(d0, d0 + days, step):
        before = st
        st, props, news = run(g, st, a, min(a + step, d0 + days))
        log.append((before, props, news))
    return g, st, log


@pytest.fixture(scope="module")
def curfew_towns():
    return [lived(s, ("watch",), 150) for s in ("s2", "d6f", "d6g")]


def rulings(log):
    for before, props, news in log:
        for i, p in enumerate(props):
            if p.get("kind") == "sentence":
                yield before, props, i, p, news


def test_d6_curfew_breakers_are_seen_and_dealt_with(curfew_towns):
    n = 0
    for g, st, log in curfew_towns:
        law = FAC.laws(st, town(g), st["clock"])[0]
        ladder = collections.defaultdict(list)
        for before, props, i, p, news in rulings(log):
            n += 1
            x, step = p["payload"]["entity"], p["payload"]["step"]
            case = next(q["payload"]["entity"] for q in reversed(props[:i]) if q.get("kind") == "create_entity")
            assert case["kind"] == "case" and case["suspect"] == x and case["law"] == "curfew" and case["town"] == town(g)
            e = before["entities"][x]
            night = p["at"] - cal.MIN_PER_DAY + NL["curfew_minute"] - (p["at"] % cal.MIN_PER_DAY)
            where = PL.scheduled(e, night, g.region, before)          # the timetable, under the law, puts them out of doors
            assert not office_or_licence(e, law) and out_of_doors(before, e, where, law)
            ladder[x].append((step, p))
        for x, steps in ladder.items():
            assert steps[0][0] == "warned"                               # a first breach is a warning
            for r, (step, p) in enumerate(steps):
                if r >= NL["jail_at_record"]:
                    assert step == "jailed"
    assert n >= 3                                                        # breaches happen and are caught


def test_d6_fines_are_paid_to_the_watch_and_the_cells_hold(curfew_towns):
    fined = jailed = 0
    for g, st, log in curfew_towns:
        for before, props, i, p, news in rulings(log):
            x, step = p["payload"]["entity"], p["payload"]["step"]
            rec = WATCH.record(before, x)
            if step == "fined":
                fined += 1
                pay = next(q for q in props[:i] if q.get("kind") == "transfer" and q["payload"]["from"] == x)
                assert pay["payload"]["qty"] == int(NL["fines"]["curfew"] * (1 + WT["record_multiplier"] * rec))
                assert before["entities"][pay["payload"]["to"]].get("role") in WT["watch_roles"]
            if step == "jailed":
                jailed += 1
                until = p["payload"]["until"]
                assert until == p["at"] + NL["jail_days"] * cal.MIN_PER_DAY
                assert any(c["path"] == "jailed_until" and c["after"] == until for c in p["changes"])
        for before, props, i, p, news in rulings(log):                   # nobody is caught again while in the cells
            if p["payload"]["step"] == "jailed":
                x, until = p["payload"]["entity"], p["payload"]["until"]
                caught = [q for _, pr, _, q, _ in rulings(log) if q["payload"]["entity"] == x and q["at"] > p["at"]
                          and q["at"] - cal.MIN_PER_DAY + NL["curfew_minute"] - q["at"] % cal.MIN_PER_DAY < until]
                assert not caught                                              # (its night fell before they were let out)
    assert fined + jailed >= 1


def test_d6_no_one_is_caught_abroad_on_a_night_spent_in_the_cells(monkeypatch):
    """Habitual breakers, all seen: the ladder reaches the cells, and a night in the cells is never a night abroad."""
    monkeypatch.setitem(WATCH.NL["defy_base"], "curfew", 1.0)
    monkeypatch.setitem(WATCH.NL, "defy_max", 1.0)
    monkeypatch.setitem(WATCH.NL["detect"], "watch_patrol", 1.0)
    monkeypatch.setitem(WATCH.NL["detect"], "witness_here", 1.0)
    monkeypatch.setitem(WATCH.WT, "report_base", 1.0)
    g, st, log = lived("s2", ("watch",), 24, step=24)
    cells = collections.defaultdict(list)
    jailed = 0
    for before, props, i, p, news in rulings(log):
        x = p["payload"]["entity"]
        night = p["at"] - cal.MIN_PER_DAY + NL["curfew_minute"] - p["at"] % cal.MIN_PER_DAY
        assert not any(a < night < b for a, b in cells[x])
        if p["payload"]["step"] == "jailed":
            jailed += 1
            cells[x].append((p["at"], p["payload"]["until"]))
    assert jailed >= 1


def test_d6_breaches_and_rulings_replay():
    g = game("s2")
    base = list(g.store.events())
    st, e = g._raw(g.state, "faction", {"faction": sorted(k for k, x in g.state["entities"].items() if x.get("type") == "faction")[0],
                                         "step": "law"}, g.state["clock"], g.state["clock"], 99,
                   changes=[(town(g), "laws", "set", None, [dict(FAC.FR["laws"]["watch"], by="FAC-000001", from_t=g.state["clock"])])])
    evs = [e]
    d0 = cal.day(st["clock"])
    for a in range(d0, d0 + 120, 30):
        props, _ = OFF.advance(st, g.region, town(g), a, a + 30, g.seed)
        g._triples = []
        n = len(evs)
        st, evs = g.apply_offscreen(st, evs, props, 99)
        assert len(evs) - n == len(props)                                  # the projector accepted every step
    assert any(x["kind"] == "sentence" for x in evs)
    assert project.records(project.replay(base + evs)) == project.records(st)


def test_d6_a_neighbour_who_tells_thinks_less_of_the_breaker(monkeypatch):
    """With the watch looking elsewhere, a breach is known only through a neighbour who saw it and told."""
    monkeypatch.setitem(WATCH.NL["detect"], "watch_here", 0.0)
    monkeypatch.setitem(WATCH.NL["detect"], "watch_patrol", 0.0)
    monkeypatch.setitem(WATCH.NL["detect"], "witness_here", 1.0)
    monkeypatch.setitem(WATCH.WT, "report_base", 1.0)
    told = 0
    for seed in ("s2", "d6f", "d6g", "d6l"):
        g, st, log = lived(seed, ("watch",), 60, step=60)
        for before, props, i, p, news in rulings(log):
            if "_relate" not in props[i + 1]:
                continue                                               # their regard is already as low as it goes
            a, b, axis, d = props[i + 1]["_relate"]
            x = p["payload"]["entity"]
            assert b == x and axis == "respect" and d < 0
            night = p["at"] - cal.MIN_PER_DAY + NL["curfew_minute"] - (p["at"] % cal.MIN_PER_DAY)
            assert PL.scheduled(before["entities"][a], night, g.region, before) == PL.scheduled(before["entities"][x], night, g.region, before)
            told += 1
    assert told >= 1


def test_d6_a_spell_in_the_cells_is_town_talk(curfew_towns):
    for g, st, log in curfew_towns:
        for before, props, news in log:
            jails = {p["payload"]["entity"] for p in props if p.get("kind") == "sentence" and p["payload"]["step"] == "jailed"}
            for x in jails:
                assert any(n["deed"] == "law_jailed" and n["about"] == x for n in news)


def test_d6_banned_goods_are_held_back_by_the_law_abiding():
    g = game("d6h")
    st = with_laws(g, g.state, "trade", "guild")
    laws = FAC.laws(st, town(g), st["clock"])
    goods = {i: law for law in laws for i in law["goods"]}
    calls = []
    real = OFF.trade_day

    def spy(npc, inv, role, d, seed, banned=(), sold_log=None):
        out = real(npc, inv, role, d, seed, banned, sold_log)
        calls.append((npc, dict(inv), dict(out), set(banned)))             # copies: a squeeze later halves stock in place
        return out
    OFF.trade_day = spy
    try:
        d0 = cal.day(st["clock"])
        run(g, st, d0, d0 + 40)
    finally:
        OFF.trade_day = real
    held = 0
    for npc, inv, out, banned in calls:
        for item, law in goods.items():
            if item not in OFF._sells(npc.get("role")):
                continue
            if npc.get("faction") == law["by"]:
                assert item not in banned                                    # members may sell their faction's goods
            if item in banned:
                held += 1
                assert out.get(item, 0) == inv.get(item, 0)                  # no restock, no sale
    assert held >= 1


def test_d6_contraband_is_caught_fined_and_taken(monkeypatch):
    monkeypatch.setitem(WATCH.NL["defy_base"], "banned_goods", 1.0)
    monkeypatch.setitem(WATCH.NL, "defy_max", 1.0)
    monkeypatch.setitem(WATCH.NL["detect"], "trade_talk", 1.0)
    g = game("d6i")
    st = with_laws(g, g.state, "trade", "guild")
    d0 = cal.day(st["clock"])
    steps = collections.defaultdict(list)
    for d in range(d0, d0 + 8):                                          # a day at a time: each day's end is its own record
        st2, props, news = run(g, st, d, d + 1)
        for p in [p for p in props if p.get("kind") == "sentence"]:
            case = next(q["payload"]["entity"] for q in props if q.get("kind") == "create_entity" and q["payload"]["entity"]["id"] == p["payload"]["case"])
            x = case["suspect"]
            law = next(z for z in FAC.laws(st, town(g), st["clock"]) if z["id"] == "banned_goods" and set(z["goods"]) & set(OFF._sells(st["entities"][x]["role"])))
            assert case["law"] == "banned_goods" and st["entities"][x].get("faction") != law["by"]
            for item in set(law["goods"]) & set(OFF._sells(st["entities"][x]["role"])):
                assert st2["entities"][x]["inventory"].get(item, 0) == 0       # the contraband is taken
            steps[x].append(p["payload"]["step"])
        st = st2
    assert steps and all(s[0] == "warned" and set(s[1:]) <= {"fined", "jailed"} for s in steps.values())   # warned, then fined


def test_d6_a_law_ruling_never_settles_a_theft():
    st = {"entities": {"T1": {"type": "thread", "kind": "case", "suspect": "N", "town": "L", "closed_t": 500, "stage": "fined", "law": "curfew"},
                       "T2": {"type": "thread", "kind": "case", "suspect": "N", "town": "L", "closed_t": 300, "stage": "fined"}}}
    assert WATCH.settled_until(st, "N", "L") == 300
    st["entities"].pop("T2")
    assert WATCH.settled_until(st, "N", "L") is None
    assert WATCH.record(st, "N") == 1                                    # but it is on their record


def test_d6_one_long_span_equals_many_short_ones_under_the_law():
    g = game("s2")
    st = with_laws(g, g.state, "watch", "trade")
    d0 = cal.day(st["clock"])
    whole, props, _ = run(g, st, d0, d0 + 60)
    part = st
    for a, b in ((d0, d0 + 7), (d0 + 7, d0 + 31), (d0 + 31, d0 + 60)):
        part, _, _ = run(g, part, a, b)
    for k in folk(g, st):
        for f in ("jailed_until", "loc", "inventory"):
            assert whole["entities"][k].get(f) == part["entities"][k].get(f), (k, f)
    cases = lambda s: sorted((e["suspect"], e["stage"], e["closed_t"]) for e in s["entities"].values() if e.get("law"))  # noqa: E731
    assert cases(whole) == cases(part)


def test_d6_off_screen_cost_is_one_look_per_person_per_night(monkeypatch):
    """No per-NPC per-minute simulation: a curfew adds at most one timetable look per person per night to the advance,
    and no law adds nothing (other systems' own looks are the baseline)."""
    n = [0]
    real = PL.scheduled

    def count(*a, **k):
        n[0] += 1
        return real(*a, **k)
    monkeypatch.setattr(PL, "scheduled", count)
    g = game("d6j")
    d0 = cal.day(g.state["clock"])
    OFF.advance(g.state, g.region, town(g), d0, d0 + 30, g.seed)
    base, n[0] = n[0], 0
    st = with_laws(g, g.state, "watch")
    OFF.advance(st, g.region, town(g), d0, d0 + 30, g.seed)
    assert 0 < n[0] - base <= 30 * len(folk(g, st))
    n[0] = 0
    calls = []
    monkeypatch.setattr(WATCH, "curfew_law", lambda *a, **k: calls.append(1))     # no law in force: never even looked up
    OFF.advance(g.state, g.region, town(g), d0, d0 + 30, g.seed)
    assert not calls and n[0] <= base


def test_d6_the_pc_is_bound_too():
    """Parity: the player cannot walk into a non-exempt place in the curfew hours, as townsfolk are sent indoors."""
    g = game("d6k")
    st = with_laws(g, g.state, "watch")
    here = town(g)
    t = (cal.day(st["clock"]) + 1) * cal.MIN_PER_DAY + 22 * 60
    site = next(s for s in st["entities"].values() if s.get("type") == "loc" and s.get("parent") == here
                and s.get("kind") not in ("inn", "gate") and s.get("hours", "always") == "always" and s.get("access", "public") == "public")
    assert not CON.entry(st, g.pc, site, t)[0] and CON.entry(g.state, g.pc, site, t)[0]


# ---------- faction membership (QST-10, QST-11) ----------

def member(g, st, fid, rank=1, standing=20):
    pc = g.pc
    return raw(g, st, "faction", {"faction": fid, "step": "join"}, parts=[(pc, "actor")],
               changes=[(fid, "pc_standing", "set", st["entities"][fid].get("pc_standing"), standing),
                        (pc, "faction", "set", st["entities"][pc].get("faction"), fid), (pc, "faction_rank", "set", st["entities"][pc].get("faction_rank"), rank)])


def test_d6_a_faction_that_bars_its_member_puts_them_out():
    """QST-10: a faction turned hostile shuns and bars the PC from its hall; at the bar it expels them."""
    g = game("qst3")
    st = g.state
    a = sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")[0]
    st = member(g, st, a, rank=2)
    st = raw(g, st, "faction", {"faction": a, "step": "amends"}, [(a, "pc_standing", "set", 20, -60)])
    d0 = cal.day(st["clock"])
    props, _ = OFF.advance(st, g.region, town(g), d0, d0 + 60, g.seed, pc=g.pc)
    g._triples = []
    st2, _ = g.apply_offscreen(st, [], props, 99)
    steps = [p["payload"]["step"] for p in props if p.get("kind") == "faction" and p["payload"]["faction"] == a]
    assert "bar" in steps and "expel" in steps and steps.index("expel") > steps.index("bar")
    assert st2["entities"][g.pc].get("faction") is None and st2["entities"][g.pc].get("faction_rank") is None
    assert st2["entities"][g.pc]["barred"]                                # still barred from the hall


def test_d6_a_barred_pc_cannot_join_again():
    g = game("qst3")
    st = g.state
    a = sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")[0]
    home = st["entities"][a]["home_loc"]
    st = raw(g, st, "faction", {"faction": a, "step": "invite"}, [(a, "invited_pc", "set", st["entities"][a].get("invited_pc"), True)])
    st = raw(g, st, "faction", {"faction": a, "step": "bar"}, [(g.pc, f"barred.{home}", "set", None, st["clock"] + 10 * 1440)])
    g.state = st
    m = FAC.members(st, a)[0]
    r = FAC.join(g.world(st), m, "I accept")
    assert r[0] == "refuse" and r[2] == []


def test_d6_joining_a_rival_is_refused():
    """QST-11: the two factions of one town contend for its seat and trade; a member of one is not taken by the other,
    nor invited."""
    g = game("qst3")
    st = free = g.state
    a, b = sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")
    assert FAC.rivals(st, g.region, a, b)
    st = member(g, st, a, rank=3)
    st = raw(g, st, "faction", {"faction": b, "step": "invite"}, [(b, "invited_pc", "set", st["entities"][b].get("invited_pc"), True)])
    g.state = st
    r = FAC.join(g.world(st), FAC.members(st, b)[0], "I accept")
    assert r[0] == "refuse" and r[2] == []
    d0 = cal.day(st["clock"])

    def invites(s):
        s = raw(g, s, "faction", {"faction": b, "step": "standing"}, [(b, "pc_standing", "set", s["entities"][b].get("pc_standing"), 60),
                                                                      (b, "invited_pc", "set", s["entities"][b].get("invited_pc"), False)])
        props, _ = OFF.advance(s, g.region, town(g), d0, d0 + 120, g.seed, pc=g.pc)
        return [p for p in props if p.get("kind") == "faction" and p["payload"] == {"faction": b, "step": "invite"}]
    assert invites(free)                                                 # control: a free PC in good standing is invited
    assert not invites(st)                                               # a member of the rival is not


def test_d6_leaving_for_a_faction_elsewhere_costs_standing():
    g = game("qst3")
    st = copy.deepcopy(g.state)
    a, b = sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")
    far = next(s for s in g.region["settlements"] if s["id"] != town(g))
    st["entities"][b]["home_loc"] = far["sites"][0]["id"]                # b is homed in another town: no rival
    assert not FAC.rivals(st, g.region, a, b)
    st = member(g, st, a, rank=3, standing=10)
    st = raw(g, st, "faction", {"faction": b, "step": "invite"}, [(b, "invited_pc", "set", st["entities"][b].get("invited_pc"), True)])
    g.state = st
    r = FAC.join(g.world(st), FAC.members(st, b)[0], "I accept")
    assert r[0] == "welcome"
    evs = [e for e in r[2] if "kind" in e]
    assert [e["payload"]["step"] for e in evs] == ["leave", "join"]
    for e in evs:
        st = raw(g, st, e["kind"], e["payload"], [(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in e["changes"]],
                 [(p["id"], p["role"]) for p in e["participants"]])
    assert st["entities"][g.pc]["faction"] == b and st["entities"][g.pc]["faction_rank"] == 1
    assert st["entities"][a]["pc_standing"] == 10 + FAC.FR["standing"]["deserted"]


def test_d6_the_projector_lets_a_member_out_only_of_the_faction_named():
    g = game("qst3")
    st = g.state
    a, b = sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")
    st = member(g, st, a)
    with pytest.raises(project.ProjectError):
        raw(g, st, "faction", {"faction": b, "step": "expel"}, [(g.pc, "faction", "set", a, None)])
    with pytest.raises(project.ProjectError):
        raw(g, st, "faction", {"faction": a, "step": "leave"}, [(g.pc, "faction", "set", a, b)])
    with pytest.raises(project.ProjectError):
        raw(g, st, "faction", {"faction": a, "step": "expel"}, [(g.pc, "faction_rank", "set", 1, None)])
    ok = raw(g, st, "faction", {"faction": a, "step": "expel"}, [(g.pc, "faction", "set", a, None), (g.pc, "faction_rank", "set", 1, None)])
    assert ok["entities"][g.pc].get("faction") is None
