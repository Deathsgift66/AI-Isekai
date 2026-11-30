"""W7-R2 property-based world invariants (SPECW 10, task 4). Stdlib `random` with fixed seeds; the whole file is meant to
run in about a minute and a half.

Two generators feed the invariants:
  * random PLAY: seeded random sequences of authorised player actions (every text goes through Game.play, so the authority and
    confirmation gates apply) across 5 campaigns, with long waits so hundreds of simulated days pass;
  * random YEARS: the town's off-screen life over 20 simulated years, sampled yearly (trade, agendas, illness, deaths, succession).
The oracles read the event log and canon state. They never ask the code under test what it believes.

A test that fails today because of an open defect is xfail(strict=True) with the finding ID and the owning batch, so it
fails loudly (strict) the moment the defect is fixed and the mark must come off. Owners: A-category items W7-R1, B-category R7-W."""
import collections
import copy
import pathlib
import random
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "benchmarks"))
import longcamp_money as LM  # noqa: E402

from runtime import calendar as cal, conditions as CDN, factions as FAC, lifecourse as LIFE, llm, narration as N, offscreen as OFF  # noqa: E402
from runtime import project, turn  # noqa: E402
from runtime.tests.test_p01_narration import BRIEF, NOW  # noqa: E402
from runtime.tests.test_p40_offscreen import game as offgame, town as otown  # noqa: E402
from runtime.tests.test_w7_xs import acts_after_death, death_times, make_dying, raw1, stall, wait_days  # noqa: E402

RULES = LM.load_rules()
ACTIONS = ["look around", "talk to the {npc}", '"What news?"', "wait an hour", "wait until morning", "wait 3 days", "wait 3 days", "wait 3 days",
           "go to the market", "go to the inn", "go to the forge", "buy bread", "buy two bread", "buy 3 herbs", "buy a torch", "buy rope",
           "give 1 copper to the {npc}", "give 2 herbs to the {npc}", "give 1 bread to the {npc}", "ask the {npc} about the town",
           '"Could you lend me 5 copper?"', "yes", "yes", "no", '"Is there any work going?"', '"I would like to rent a room for the week."',
           "I put my keepsake away in my room", "I take my keepsake from my room", "I put two bread away in my room", "I take the bread from my room",
           "I eat bread", "I search the place carefully", "I try to steal bread from the {npc}", "I try to pick the {npc}'s purse",
           "I punch the {npc}|yes", "repay the {npc}", "check my inventory", "pay the fine",
           "go to the inn|/rest season|yes", "go to the inn|/rest season|yes"]        # a season's rest: many simulated days in one turn
PLAY_SEEDS = (11, 12, 13, 14, 15)
PLAY_TURNS = 130
YEAR_SEEDS = ("w7a", "w7b")
YEARS = 20


# ----------------------------------------------------------------------------- oracles on a state

def totals(state):
    t = collections.Counter()
    for e in state["entities"].values():
        for k, v in (e.get("inventory") or {}).items():
            if isinstance(v, int):
                t[k] += v
    return t


def ledger_totals(events):
    t = collections.Counter()
    for e in events:
        for key, per in LM._nets(e).items():
            t[key] += sum(per.values())
    return t


def unique_holders(state):
    held = collections.defaultdict(list)
    for eid, e in state["entities"].items():
        for k, v in (e.get("inventory") or {}).items():
            if k.startswith("ITM-") and v:
                held[k] += [eid] * v
    return {k: v for k, v in held.items() if len(v) > 1}


def location_problems(state):
    """A living NPC is in exactly one place: a single id that names a location (the world has no 'in two places' representation)."""
    bad = []
    for k, e in state["entities"].items():
        if e.get("type") == "npc" and e.get("status", "alive") == "alive":
            loc = e.get("loc")
            if not isinstance(loc, str) or state["entities"].get(loc, {}).get("type") != "loc":
                bad.append((k, loc))
    return bad


def dead_holdings_change(evs, dt):
    """After their death a person's inventory may only be emptied (inheritance). The one allowance: a span's single trade summary
    (economy) is stamped at the span's end, so the summary of the span in which they died may still carry the days they lived;
    any later change means the dead went on trading."""
    out, summary_seq = [], {}
    for e in evs:
        for c in e.get("changes", []):
            ent = c["entity"]
            if ent not in dt or e["t_start"] <= dt[ent] or not c["path"].startswith("inventory.") or c["path"].startswith("inventory.ITM-"):
                continue
            if e["kind"] == "economy" and summary_seq.setdefault(ent, e["seq"]) == e["seq"]:
                continue                                              # the death span's own summary
            if (c["after"] or 0) != 0:
                out.append((e["seq"], e["kind"], ent, c["path"]))
    return out


def negative(state):
    return [(eid, k, v) for eid, e in state["entities"].items() for k, v in (e.get("inventory") or {}).items() if isinstance(v, int) and v < 0]


# ----------------------------------------------------------------------------- generators

def _play(seed, db):
    rng = random.Random(seed)
    g = turn.Game.create(db, BRIEF, f"w7prop{seed}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    roles = sorted({e.get("role") for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("role")})
    issues, queue = [], []
    for i in range(PLAY_TURNS):
        if not queue:
            queue = rng.choice(ACTIONS).replace("{npc}", rng.choice(roles)).split("|")
        t = queue.pop(0)
        r = g.play(t)
        if r.kind == "error":
            issues.append(("error", i, t, r.text[:100]))
        st = g.state
        for name, probe in (("unique_item", unique_holders), ("negative_holding", negative), ("location", location_problems)):
            p = probe(st)
            if p:
                issues.append((name, i, t, p))
        # the dead stay where they fell and the present list has no one twice
        here = [x["id"] for x in g.world().present()]
        if len(here) != len(set(here)):
            issues.append(("present_twice", i, t, here))
    return g, issues


@pytest.fixture(scope="module")
def play_runs(tmp_path_factory):
    from runtime import security
    out = []
    with pytest.MonkeyPatch.context() as mp:                                       # module fixtures run before the per-test autouse patch
        mp.setitem(security.SR, "turns_per_minute", 10 ** 9)                        # scripted play is faster than the human rate limit
        for s in PLAY_SEEDS:
            db = str(tmp_path_factory.mktemp(f"w7play{s}") / "c.db")
            g, issues = _play(s, db)
            out.append((s, db, g, issues))
    return out


def _years(seed, years, stress):
    g = offgame(seed)
    st, d = g.state, cal.day(g.state["clock"])
    base = list(g.store.events())
    evs, samples = [], []
    for yr in range(years):
        props, _news = OFF.advance(st, g.region, otown(g), d, d + 365, g.seed)
        g._triples = []
        st, e2 = g.apply_offscreen(st, [], props, 99)
        evs += e2
        d += 365
        samples.append((d, copy.deepcopy({k: {"born_day": e.get("born_day"), "role": e.get("role"), "status": e.get("status", "alive"),
                                              "heir_of": e.get("heir_of"), "loc": e.get("loc")}
                                          for k, e in st["entities"].items() if e.get("type") == "npc"}), unique_holders(st), negative(st)))
    return {"g": g, "state": st, "base": base, "events": evs, "samples": samples, "day": d, "stress": stress,
            "incidents": len(g.store.get_meta("incidents", []))}


@pytest.fixture(scope="module")
def year_runs():
    """Normal life for 20 years, and a stressed life (frequent illness, many births, so many deaths and successions in 10 years,
    as the phase-41 stress tests set it) which reaches the rarer paths: a person who is the only heir of two people, orphaned
    shops, widows."""
    out = [_years(seed, YEARS, False) for seed in YEAR_SEEDS]
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(LIFE.LC, "bands", [dict(b, onset_yearly=0.6) for b in LIFE.LC["bands"]])
        mp.setitem(LIFE.LC, "partner_births_yearly", 6.0)
        out += [_years(seed, 10, True) for seed in ("w7s1", "w7s2")]
    return out


# ----------------------------------------------------------------------------- invariants

def test_the_generators_actually_exercise_the_world(play_runs, year_runs):
    """Reach: the random runs must really trade, lend, rent, store, move, wait and die, or every invariant below is vacuous."""
    kinds = collections.Counter(e["kind"] for _, _, g, _ in play_runs for e in g.store.events())
    assert kinds["transfer"] >= 10 and kinds["move"] >= 10 and kinds["time_pass"] >= 10 and kinds["utterance"] >= 10, kinds
    days = [g.state["clock"] // cal.MIN_PER_DAY for _, _, g, _ in play_runs]
    assert max(days) >= 60, days                                                  # long simulated spans
    ykinds = collections.Counter(e["kind"] for y in year_runs for e in y["events"])
    assert ykinds["economy"] > 100 and ykinds["agenda"] > 20 and ykinds["status_change"] >= 3 and ykinds["succession"] >= 1, ykinds
    assert not [i for _, _, _, iss in play_runs for i in iss if i[0] == "error"], [i for _, _, _, iss in play_runs for i in iss][:3]
    assert [y["incidents"] for y in year_runs] == [0] * len(year_runs)           # no off-screen span was refused by the projector (SIM-18)
    assert [len(g.store.get_meta("incidents", [])) for _, _, g, _ in play_runs] == [0] * len(play_runs)
    stress = [y for y in year_runs if y["stress"]]
    assert stress and sum(1 for y in stress for e in y["events"] if e["kind"] == "succession") >= 4


def test_every_npc_has_exactly_one_location(play_runs, year_runs):
    for s, _, g, issues in play_runs:
        assert not [i for i in issues if i[0] in ("location", "present_twice")], (s, issues[:3])
        assert location_problems(g.state) == []
    for y in year_runs:
        assert location_problems(y["state"]) == []
        for e in y["events"]:                                                     # and the log never moves one from where they were not
            if e["kind"] == "move" and e["payload"]["entity"] != y["g"].pc:
                assert isinstance(e["payload"]["to"], str)


def test_the_dead_never_act_or_move(play_runs, year_runs):
    for s, _, g, _ in play_runs:
        evs = list(g.store.events())
        assert acts_after_death(evs) == [], s
        dt = death_times(evs)
        moved = [e["seq"] for e in evs if e["kind"] == "move" and e["payload"]["entity"] in dt and e["t_start"] > dt[e["payload"]["entity"]]]
        assert moved == []
    for y in year_runs:
        evs = y["base"] + y["events"]
        dt = death_times(evs)
        assert len(dt) >= 3, "the span should contain deaths, or this proves nothing"
        assert acts_after_death(evs) == []
        assert [e["seq"] for e in evs if e["kind"] == "move" and e["payload"]["entity"] in dt and e["t_start"] > dt[e["payload"]["entity"]]] == []
        assert dead_holdings_change(evs, dt) == [], "a dead person's goods only ever pass to an heir (to nothing), they do not trade"


def test_the_dead_never_heal(certain_death_bands):
    g = offgame("w7heal")
    s = stall(g)
    ent = g.state["entities"][s["id"]]
    hp = ent["hp"]

    def hurt(st, t, n):                                                           # exactly what a blow leaves: damage, then its condition
        st, d = g._raw(st, "damage", {"entity": s["id"], "amount": 2, "source": "a blow"}, t, t, n, parts=[(s["id"], "target")],
                       changes=[(s["id"], "hp", "inc", hp, hp - 2)])
        c = CDN.from_damage(st, d, g.seed)
        evs = [d]
        if c:
            st, ce = g._raw(st, "condition", {"entity": s["id"], "cid": c["cid"], "status": "active", "kind": c["condition"]["kind"],
                                             "site": c["condition"]["site"], "why": "damage"}, t, t, n,
                            changes=[(s["id"], f"conditions.{c['cid']}", "set", None, c["condition"])])
            evs.append(ce)
        return st, evs
    from runtime.tests.test_w7_xs import commit
    commit(g, hurt)
    assert [c for c in (g.state["entities"][s["id"]].get("conditions") or {}).values() if c["status"] == "active"], "the wound must be on record"
    make_dying(g, s["id"])
    wait_days(g, 12)
    evs = g.store.events()
    dt = death_times(evs)
    assert s["id"] in dt
    assert [e["seq"] for e in evs if e["kind"] in ("heal", "condition") and e["payload"].get("entity") == s["id"] and e["t_start"] > dt[s["id"]]] == []


@pytest.fixture
def certain_death_bands(monkeypatch):
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])


def test_coin_and_goods_are_conserved_apart_from_the_enumerated_creators(play_runs, year_runs):
    """Per event (the ledger of benchmarks/longcamp_money.py) and over the whole life of the campaign: the totals of every key
    in the final state equal what the log says was put in and taken out, so nothing changes silently."""
    for s, _, g, _ in play_runs:
        res = LM.check(list(g.store.events()), RULES, g.state)
        assert res["bad"] == [], (s, res["bad"][:4])
        assert res["examined"] > 20
        assert {k: v for k, v in ledger_totals(g.store.events()).items() if v} == {k: v for k, v in totals(g.state).items() if v}
    for y in year_runs:
        evs = y["base"] + y["events"]
        res = LM.check(evs, RULES, y["state"])
        assert res["bad"] == [], res["bad"][:4]
        mism = {k: (v, totals(y["state"])[k]) for k, v in ledger_totals(evs).items() if v != totals(y["state"])[k]}
        assert not mism, mism


def test_no_item_is_ever_held_by_two_holders(play_runs, year_runs):
    for s, _, g, issues in play_runs:
        assert not [i for i in issues if i[0] == "unique_item"], (s, issues[:2])
        assert not [i for i in issues if i[0] == "negative_holding"]
    for y in year_runs:
        for d, _, uniq, neg in y["samples"]:
            assert uniq == {} and neg == []


def test_ages_only_move_forward(year_runs, play_runs):
    """An NPC's age (a function of a stored or seed-derived birth day, which depends on role until pinned) never decreases as
    the years pass, through role changes, successions and apprenticeships, and rises about one a year."""
    checked = 0
    for y in year_runs:
        seed = y["g"].seed
        last, role_changes = {}, 0
        for d, snap, _, _ in y["samples"]:
            for k, s in snap.items():
                age = LIFE.age({"id": k, "born_day": s["born_day"], "role": s["role"]}, seed, d)
                if k in last:
                    assert last[k][0] <= age <= last[k][0] + 2, (k, last[k], age, s["role"])
                    role_changes += s["role"] != last[k][1]
                    checked += 1
                last[k] = (age, s["role"])
        assert role_changes >= 1, "the span should include a role change, or the pinning is not exercised"
    assert checked > 200
    for s, _, g, _ in play_runs:                                                 # and as the PC's clock runs, everyone is at least as old
        d = cal.day(g.state["clock"])
        for k, e in g.state["entities"].items():
            if e.get("type") == "npc":
                assert LIFE.age(e, g.seed, d) >= LIFE.age(e, g.seed, max(0, d - 400))


def test_a_deaths_heir_is_unique_and_the_pcs_heir_is_exactly_one(monkeypatch, year_runs):
    """Every dead person has at most one heir and every heir inherits from exactly one person; the PC, when they die, has exactly one."""
    for y in year_runs:
        heirs = collections.defaultdict(list)
        for k, e in y["state"]["entities"].items():
            if e.get("heir_of"):
                heirs[e["heir_of"]].append(k)
        assert all(len(v) == 1 for v in heirs.values()), {k: v for k, v in heirs.items() if len(v) > 1}
        successions = [e["payload"] for e in y["events"] if e["kind"] == "succession"]
        assert len(successions) == len({p["dead"] for p in successions}) and len(successions) == len({p["heir"] for p in successions})
        assert successions and all(y["state"]["entities"][p["dead"]]["status"] == "dead" for p in successions)
    from runtime.tests.test_w7_xs import game as xgame, kill_pc
    g = xgame()
    old = kill_pc(g, monkeypatch, "the stallholder")
    mine = [k for k, e in g.state["entities"].items() if e.get("heir_of") == old]
    assert mine == [g.pc] and g.state["entities"][old]["status"] == "dead"


def test_faction_offices_are_held_by_the_living(year_runs):
    for y in [y for y in year_runs if not y["stress"]]:
        st = y["state"]
        held = {off: fid for t in st["entities"].values() if t.get("offices") for off, fid in t["offices"].items()}
        assert held, "an office should have been won in 20 years"
        for off, fid in held.items():
            assert st["entities"][fid].get("status", "active") == "active" and FAC.members(st, fid), (off, fid)


def test_a_faction_with_no_living_member_takes_no_action():
    g = offgame("xs1")
    st = g.state
    here = otown(g)
    for fid in FAC.homed(st, g.region, here):
        for m in FAC.members(st, fid):
            raw1(g, "status_change", {"entity": m, "from": "alive", "to": "dead"}, parts=[(m, "target")],
                 changes=[(m, "status", "set", g.state["entities"][m].get("status", "alive"), "dead")])
    st = g.state
    assert not [m for fid in FAC.homed(st, g.region, here) for m in FAC.members(st, fid)]
    d0 = cal.day(st["clock"])
    props, _news = OFF.advance(st, g.region, here, d0, d0 + 120, g.seed, pc=g.pc)
    # A faction wakes when someone of it lives again (W7-R1 `factions.dormant`: a newcomer of the faction, G7). The first
    # version of this oracle demanded silence for all 120 days, which a newcomer on day 90 legitimately ends; the defect
    # is a faction acting while nobody of it is alive, so that is what is asserted (integration, W7-R1 + W7-R2).
    woke = {}
    for p in props:
        f = (p.get("payload", {}).get("entity") or {}).get("faction") if p.get("kind") == "create_entity" else None
        if f and f not in woke:
            woke[f] = p["at"]
    acts = [(p["payload"]["faction"], p["payload"]["step"], p["at"]) for p in props if p.get("kind") == "faction"]
    early = [a for a in acts if a[2] < woke.get(a[0], float("inf"))]
    assert early == [], early[:5]
    quiet = min(woke.values(), default=st["clock"] + 120 * 1440) - st["clock"]
    assert quiet >= 30 * 1440                                   # not vacuous: the dead factions stayed dormant for a month or more


# ----------------------------------------------------------------------------- time-chunking and persistence

def _advance(g, st, d0, d1):
    props, _news = OFF.advance(st, g.region, otown(g), d0, d1, g.seed, pc=g.pc)
    g._triples = []
    st, _ = g.apply_offscreen(st, [], props, 99)
    return st


def _surface(st):
    axes = ("affection", "trust", "respect", "fear", "resentment")
    return (st["entities"],
            {k: {a: r[a] for a in axes} for k, r in st["relationships"].items()},
            sorted((c["statement"], c.get("about"), c.get("deed")) for c in st["claims"].values()))


@pytest.mark.parametrize("seed", ["w7a", "w7b", "w7c"])
def test_world_state_does_not_depend_on_how_time_is_chunked(seed):
    """QST-18 oracle at 400 days: one advance of 400 days equals eight of 50 (entities, feelings, news)."""
    g = offgame(seed)
    s0 = g.state
    d0 = cal.day(s0["clock"])
    one = _advance(g, copy.deepcopy(s0), d0, d0 + 400)
    ch = copy.deepcopy(s0)
    for a in range(d0, d0 + 400, 50):
        ch = _advance(g, ch, a, a + 50)
    assert _surface(one) == _surface(ch)


def test_world_state_does_not_depend_on_chunking_over_thousands_of_days():
    g = offgame("prop7")
    s0 = g.state
    d0 = cal.day(s0["clock"])
    one = _advance(g, copy.deepcopy(s0), d0, d0 + 2500)
    ch = copy.deepcopy(s0)
    for a in range(d0, d0 + 2500, 50):
        ch = _advance(g, ch, a, a + 50)
    assert _surface(one) == _surface(ch)


def test_saved_and_reopened_equals_live(play_runs):
    for s, db, g, _ in play_runs:
        g2 = turn.Game.open(db, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        assert project.records(g2.state) == project.records(g.state), s
        assert g2.pc == g.pc and g2.state["seq"] == g.state["seq"] and g2.state["clock"] == g.state["clock"]
        assert project.records(project.replay(g.store.events())) == project.records(g.state)
        # and play continues identically from either
        a, b = g.play("look around"), g2.play("look around")
        assert a.kind == b.kind and project.records(g2.state) == project.records(g.state)
