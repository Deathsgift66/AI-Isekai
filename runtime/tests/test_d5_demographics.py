"""D5 (owner decision, 2026-11-05): a varied initial population, and relationships that form over realistic periods by
compatibility, circumstances and individual choice. The day-90 wedding wave (SIM-15) must go.

Oracles come from rules/demography.json, lifecourse ages and the event log, never from the code under test's own
bookkeeping."""
import collections
import copy
import json
from pathlib import Path

import pytest

from runtime import calendar as cal, lifecourse as LIFE, offscreen as OFF, project, seed as S
from runtime.tests.test_p40_offscreen import game, run, town
from runtime.tests.test_seed import BRIEF, REC

DEMO = json.loads((Path(__file__).parents[2] / "rules" / "demography.json").read_text())
CT = DEMO["courtship"]
MARITAL = ("single", "engaged", "married", "widowed", "divorced", "uninterested")


def seeded(n, prefix="d5"):
    return [(f"{prefix}{i}", S.seed_campaign(BRIEF, f"{prefix}{i}", recorded_at=REC)) for i in range(n)]


@pytest.fixture(scope="module")
def towns():
    return seeded(40)


def status_of(ents, k):
    """Independent reading of the seeded fields (not offscreen.marital_status)."""
    e = ents[k]
    if e.get("partner"):
        return "married"
    if (e.get("agenda") or {}).get("stage") == "engaged" or any((x.get("agenda") or {}).get("target") == k for x in ents.values()):
        return "engaged"
    end = (e.get("former_partner") or {}).get("end")
    if end:
        return {"death": "widowed", "parted": "divorced"}[end]
    return "uninterested" if e.get("disposition") == "uninterested" else "single"


def adults(seed, res):
    ents = res["state"]["entities"]
    return [(k, LIFE.age(e, seed, 0)) for k, e in ents.items() if e.get("type") == "npc" and LIFE.age(e, seed, 0) >= DEMO["adult_age"]]


# ---------- the seeded population ----------

def test_d5_every_marital_status_is_seeded_in_age_plausible_shares(towns):
    """D5: married, single, widowed, divorced, engaged and uninterested all occur, in shares near the rules' age rows."""
    got, expect, n = collections.Counter(), collections.Counter(), 0
    young, old = collections.Counter(), collections.Counter()
    for seed, res in towns:
        ents = res["state"]["entities"]
        for k, a in adults(seed, res):
            s = status_of(ents, k)
            got[s] += 1
            n += 1
            row = next(r for r in DEMO["status_by_age"] if a <= r["max"])
            for m in MARITAL:
                expect[m] += row[m]
            (young if a < 35 else old)[s] += 1
    assert set(got) == set(MARITAL)                                    # every status occurs
    for m in MARITAL:                                                  # pairing loses a few marriages; widows are a role
        assert abs(got[m] / n - expect[m] / n) <= 0.08, (m, got[m] / n, expect[m] / n)
    assert old["widowed"] / sum(old.values()) > 3 * young["widowed"] / sum(young.values())   # widowhood comes with age
    assert young["single"] / sum(young.values()) > 2 * old["single"] / sum(old.values())     # the young are mostly unwed
    assert 0.35 <= got["married"] / n <= 0.75                          # neither everyone single (SIM-15) nor everyone wed


def test_d5_couples_are_mutual_adult_compatible_in_age_and_never_kin_or_rivals(towns):
    for seed, res in towns:
        ents = res["state"]["entities"]
        ties = collections.defaultdict(set)
        for e in res["events"]:
            if e["kind"] == "relate" and e["summary"] in ("kin ties", "rival ties"):
                ties[e["payload"]["a"]].add(e["payload"]["b"])
        for k, e in ents.items():
            p = e.get("partner")
            if not p:
                continue
            q = ents[p]
            assert q.get("partner") == k and q.get("type") == "npc"     # mutual, both people of the town
            ak, aq = LIFE.age(e, seed, 0), LIFE.age(q, seed, 0)
            assert min(ak, aq) >= DEMO["adult_age"] and abs(ak - aq) <= DEMO["pairing"]["max_age_gap"]
            assert p not in ties[k]                                     # never close kin or sworn rivals
            wed = e["wed_day"]
            assert wed == q["wed_day"] and wed < 0                      # married before the story begins
            assert wed >= max(LIFE.born_day(x, seed) for x in (e, q)) + DEMO["pairing"]["wed_at_age"][0] * LIFE.DPY
        for k, e in ents.items():
            a = e.get("agenda") or {}
            if a.get("stage") == "engaged":
                t = ents[a["target"]]
                assert a["kind"] == "court" and not e.get("partner") and not t.get("partner")
                assert a["since"] < 0 < a["wed_day"]                    # courting for months already; the wedding ahead
            f = e.get("former_partner")
            if f:
                assert f["day"] < 0 and f["day"] >= LIFE.born_day(e, seed) + DEMO["adult_age"] * LIFE.DPY
                assert f["name"] not in {x["name"] for x in ents.values() if x.get("type") == "npc"}
            if e.get("role") == "widow":
                assert status_of(ents, k) == "widowed"                  # the role is a history, not a label alone (SIM-14)


def test_d5_marital_status_reads_canon(towns):
    for seed, res in towns[:10]:
        ents = res["state"]["entities"]
        for k, _ in adults(seed, res):
            assert OFF.marital_status(res["state"], k) == status_of(ents, k)


def test_d5_households_draw_on_their_own_stream_and_shift_no_other_draw(monkeypatch):
    """Everything the seed made before D5 is unchanged: with the households step emptied, the commit is the same
    except for the D5 fields and the spouses' relate events (the full comparison against 4df03e8 is in the record)."""
    for seed in ("d5a", "d5b", "d5c"):
        new = S.seed_campaign(BRIEF, seed, recorded_at=REC)
        with monkeypatch.context() as m:
            m.setattr(S, "households", lambda *a, **k: {"fields": {}, "couples": [], "status": {}})
            old = S.seed_campaign(BRIEF, seed, recorded_at=REC)
        d5 = {"partner", "wed_day", "agenda", "former_partner", "disposition"}
        strip = [e for e in new["events"] if e["summary"] not in ("married ties", "engaged ties")]
        assert len(strip) == len(old["events"])
        for a, b in zip(strip, old["events"]):
            a, b = copy.deepcopy(a), copy.deepcopy(b)
            if a["kind"] == "create_entity":
                for f in d5:
                    a["payload"]["entity"].pop(f, None)
            if a["kind"] == "relate":                                     # the new fields are new facts: atom codes
                a["payload"].pop("reason_code")                             # (cited as reasons) are allocated later
                b["payload"].pop("reason_code")
            assert {k: v for k, v in a.items() if k not in ("seq", "id")} == {k: v for k, v in b.items() if k not in ("seq", "id")}
        assert new["summary"] == old["summary"]
        assert S.seed_campaign(BRIEF, seed, recorded_at=REC)["events"] == new["events"]       # a pure function of the seed


def test_d5_seed_commit_replays(towns):
    for seed, res in towns[:5]:
        assert project.records(project.replay(copy.deepcopy(res["events"]))) == project.records(res["state"])


# ---------- courtship over months ----------

@pytest.fixture(scope="module")
def two_years():
    """Three towns lived for two years through the engine's own advance, in 30-day spans."""
    out = []
    for seed in ("d5w1", "d5w2", "d5w3"):
        g = game(seed)
        here = town(g)
        st, d0 = g.state, cal.day(g.state["clock"])
        share, props_all = {}, []
        for d1 in range(30, 731, 30):
            st, props, _ = run(g, st, d0, d1)
            props_all += props
            d0 = d1
            if d1 in (90, 360, 720):
                ad = [k for k in OFF.townsfolk(st, g.region, here) if LIFE.age(st["entities"][k], g.seed, d1) >= 18]
                share[d1] = sum(1 for k in ad if OFF.marital_status(st, k) == "married") / len(ad)
        ad0 = [k for k in OFF.townsfolk(g.state, g.region, here) if LIFE.age(g.state["entities"][k], g.seed, 0) >= 18]
        share[0] = sum(1 for k in ad0 if OFF.marital_status(g.state, k) == "married") / len(ad0)
        out.append((g, st, share, props_all))
    return out


def test_d5_no_wedding_wave(two_years):
    """SIM-15: at 4df03e8, 83-100% of adults were wed by day 90 in every seed. Now the share moves slowly."""
    for g, st, share, props in two_years:
        assert abs(share[90] - share[0]) <= 0.2, share
        assert 0.25 <= share[720] <= 0.9, share


def test_d5_a_courtship_begun_in_play_takes_months(two_years):
    """From the event log: a courtship started in play is never wed before the shortest courtship plus the shortest
    betrothal, and is betrothed no sooner than the shortest courtship."""
    floor = CT["courtship_days"][0]
    seen = 0
    for g, st, share, props in two_years:
        started = {}
        for p in props:
            if p.get("kind") != "agenda" or p["payload"]["agenda"] != "court":
                continue
            k, step = p["payload"]["entity"], p["payload"]["step"]
            day = p["at"] // cal.MIN_PER_DAY
            if step == "start":
                started[k] = day
            after = next((c["after"] for c in p["changes"] if c["path"] == "agenda"), None) or {}
            if step == "progress" and after.get("stage") == "engaged" and k in started:
                assert day - started[k] >= floor
                assert after["wed_day"] - day >= CT["engagement_days"][0]
                seen += 1
            if step == "complete" and k in started:
                assert day - started[k] >= floor + CT["engagement_days"][0]
    starts = sum(1 for _, _, _, props in two_years for p in props if p.get("kind") == "agenda" and p["payload"]["agenda"] == "court"
                 and p["payload"]["step"] == "start")
    assert starts >= 1                                                 # courtship still happens: it is slower, not gone


def test_d5_seeded_betrothals_wed_on_their_day_not_before(two_years):
    for g, st, share, props in two_years:
        ents = g.state["entities"]
        for k, e in ents.items():
            a = e.get("agenda") or {}
            if a.get("stage") != "engaged":
                continue
            weds = [p for p in props if p.get("kind") == "agenda" and p["payload"]["entity"] == k and p["payload"]["step"] == "complete"]
            if weds:
                assert weds[0]["at"] // cal.MIN_PER_DAY >= a["wed_day"]
                assert st["entities"][k]["partner"] == a["target"] and st["entities"][a["target"]]["partner"] == k


def court(g, st, k, t, d, aff=3):
    st = copy.deepcopy(st)
    for x, y in ((k, t), (t, k)):
        project._rel(st, x, y)["affection"] = aff
        st["entities"][x]["partner"] = None
        for f in ("agenda", "disposition", "former_partner", "widow_of"):
            st["entities"][x].pop(f, None)
    for e in st["entities"].values():                                   # nobody else is courting either of them
        if (e.get("agenda") or {}).get("target") in (k, t):
            e.pop("agenda")
    st["entities"][k]["agenda"] = {"kind": "court", "target": t, "since": d}
    return st


def betrothal_day(g, st, k, t, d0, days, monkeypatch):
    monkeypatch.setitem(OFF.CT, "meeting_daily", 1.0)
    monkeypatch.setitem(OFF.CT, "sour_per_meeting", 0.0)
    props, _ = OFF.advance(st, g.region, town(g), d0, d0 + days, g.seed)
    for p in props:
        if p.get("kind") == "agenda" and p["payload"]["entity"] == k:
            after = next((c["after"] for c in p["changes"] if c["path"] == "agenda"), None) or {}
            if after.get("stage") == "engaged":
                return p["at"] // cal.MIN_PER_DAY - d0, after
    return None, None


def pair(g):
    folk = [k for k in OFF.townsfolk(g.state, g.region, town(g)) if g.state["entities"][k].get("role") != "child"]
    return folk[0], folk[1]


def test_d5_compatibility_sets_the_pace(monkeypatch):
    """The better two people suit (temperament, values, circumstances), the shorter the courtship before a betrothal:
    the courtship length is the rules' range scaled by (1 - compatibility)."""
    g = game("d5c")
    k, t = pair(g)
    d0 = cal.day(g.state["clock"])
    out = {}
    for name, tr_t in (("alike", None), ("unlike", "opposite")):
        st = court(g, g.state, k, t, d0)
        tk = dict(st["entities"][k].get("traits") or {})
        st["entities"][t]["traits"] = dict(tk) if tr_t is None else {x: -v if v else 2 for x, v in tk.items()}
        for x in (k, t):
            st["entities"][x]["inventory"]["copper"] = 30
        c = OFF.compatibility(*[{"traits": st["entities"][x]["traits"], "values": None, "copper": 30, "age": 30, "role": "x", "trades": False}
                                for x in (k, t)])
        days, after = betrothal_day(g, st, k, t, d0, 400, monkeypatch)
        lo, hi = CT["courtship_days"]
        assert days is not None and days >= lo + (hi - lo) * (1 - c) - 1
        out[name] = (days, c)
    assert out["alike"][1] > out["unlike"][1] and out["alike"][0] < out["unlike"][0]


def test_d5_a_betrothed_couple_weds_on_its_day_and_not_before():
    """A seeded betrothal (found by scanning seeds, deterministically) is wed on the day set, L5 permitting."""
    for i in range(60):
        g = game(f"d5b{i}")
        ents = g.state["entities"]
        k = next((x for x, e in sorted(ents.items()) if (e.get("agenda") or {}).get("stage") == "engaged"), None)
        if k:
            break
    a = ents[k]["agenda"]
    d0 = cal.day(g.state["clock"])
    assert a["wed_day"] > d0
    st, props, news = run(g, g.state, d0, a["wed_day"] - 1)
    assert st["entities"][k].get("partner") is None                     # not a day early
    st, props, news = run(g, st, a["wed_day"] - 1, a["wed_day"] + 40)
    wed = [p for p in props if p.get("kind") == "agenda" and p["payload"] == {"entity": k, "agenda": "court", "step": "complete", "target": a["target"]}]
    assert wed and wed[0]["at"] // cal.MIN_PER_DAY >= a["wed_day"]
    assert st["entities"][k]["partner"] == a["target"] and st["entities"][a["target"]]["partner"] == k
    assert any(n["deed"] == "wed" and n["about"] == k for n in news) or not OFF.newsworthy(st, "wed", k, a["target"], wed[0]["at"])


def test_d5_a_poor_couple_waits_longer_to_wed(monkeypatch):
    """The same couple, the same day, the same draw: only the purse differs, and a poor couple saves for the wedding."""
    monkeypatch.setitem(OFF.AG, "choose_daily", 0.0)                    # nobody else takes up a plan: nothing else moves
    g = game("d5p")
    k, t = pair(g)
    d0 = cal.day(g.state["clock"])
    waits = {}
    for coin in (0, 200):
        st = court(g, g.state, k, t, d0)
        for x in (k, t):
            st["entities"][x]["inventory"] = {"copper": coin}             # no stock, and no trade to change the purse
            st["entities"][x]["role"] = "scribe"
            st["entities"][x]["traits"] = {}
        days, after = betrothal_day(g, st, k, t, d0, 400, monkeypatch)
        waits[coin] = after["wed_day"] - (d0 + days)
    assert waits[0] - waits[200] == CT["poor_extra_days"]
    assert CT["engagement_days"][0] <= waits[200] <= CT["engagement_days"][1]


def test_d5_the_uninterested_neither_court_nor_are_courted():
    g = game("d5u")
    st = copy.deepcopy(g.state)
    folk = [k for k in OFF.townsfolk(st, g.region, town(g)) if st["entities"][k].get("role") != "child"]
    for k in folk:
        for f in ("agenda", "former_partner", "widow_of"):
            st["entities"][k].pop(f, None)
        st["entities"][k]["partner"] = None
        st["entities"][k]["parents"] = st["entities"][k]["children"] = None
    a, b = folk[0], folk[1]
    v = OFF._view(st, folk)
    assert b in OFF._eligible("court", a, v, st, g.region, town(g), folk)            # control
    st["entities"][b]["disposition"] = "uninterested"
    assert b not in OFF._eligible("court", a, v, st, g.region, town(g), folk)
    assert OFF._eligible("court", b, v, st, g.region, town(g), folk) == []


def test_d5_the_newly_widowed_mourn_before_courting_again():
    g = game("d5m")
    st = copy.deepcopy(g.state)
    folk = [k for k in OFF.townsfolk(st, g.region, town(g)) if st["entities"][k].get("role") != "child"]
    for k in folk:
        for f in ("agenda", "former_partner", "widow_of", "disposition"):
            st["entities"][k].pop(f, None)
        st["entities"][k]["partner"] = None
        st["entities"][k]["parents"] = st["entities"][k]["children"] = None
    a, b = folk[0], folk[1]
    st["entities"][b]["former_partner"] = {"name": "Someone Gone", "end": "death", "day": -30}
    v = OFF._view(st, folk)
    assert b not in OFF._eligible("court", a, v, st, g.region, town(g), folk, d=0)
    assert b in OFF._eligible("court", a, v, st, g.region, town(g), folk, d=CT["mourning_days"])
    st["entities"][b]["former_partner"]["end"] = "parted"                # a parting is not mourned
    assert b in OFF._eligible("court", a, v, st, g.region, town(g), folk, d=0)


def test_d5_inclination_is_individual():
    base = {"warmth": 0, "sociability": 0, "caution": 0}
    assert OFF.inclination({}, base, "single") > OFF.inclination({}, base, "divorced") > OFF.inclination({}, base, "widowed") > 0
    assert OFF.inclination({"disposition": "uninterested"}, base, "single") == 0
    assert OFF.inclination({}, dict(base, warmth=2, sociability=2), "single") > OFF.inclination({}, dict(base, warmth=-2), "single")


def test_d5_someone_spoken_for_is_not_courted():
    g = game("d5s")
    st = copy.deepcopy(g.state)
    folk = [k for k in OFF.townsfolk(st, g.region, town(g)) if st["entities"][k].get("role") != "child"]
    for k in folk:
        for f in ("agenda", "former_partner", "widow_of", "disposition"):
            st["entities"][k].pop(f, None)
        st["entities"][k]["partner"] = None
        st["entities"][k]["parents"] = st["entities"][k]["children"] = None
    a, b, c = folk[:3]
    v = OFF._view(st, folk)
    assert b in OFF._eligible("court", a, v, st, g.region, town(g), folk)
    v["agenda"][c] = {"kind": "court", "target": b, "since": 0, "stage": "engaged", "wed_day": 50}
    assert b not in OFF._eligible("court", a, v, st, g.region, town(g), folk)             # betrothed to c
    assert OFF._eligible("court", b, v, st, g.region, town(g), folk) == []
    v["agenda"][c] = {"kind": "court", "target": b, "since": 0}
    assert b in OFF._eligible("court", a, v, st, g.region, town(g), folk)                 # only courted: still free
    assert OFF._eligible("court", c, v, st, g.region, town(g), folk) == []                 # c courts one person at a time


def test_d5_one_long_span_equals_many_short_ones():
    g = game("d5e")
    d0 = cal.day(g.state["clock"])
    whole, _, _ = run(g, g.state, d0, d0 + 240)
    st = g.state
    for a, b in ((d0, d0 + 37), (d0 + 37, d0 + 120), (d0 + 120, d0 + 240)):
        st, _, _ = run(g, st, a, b)
    folk = OFF.townsfolk(whole, g.region, town(g))
    for k in folk:
        for f in ("agenda", "agenda_log", "partner", "children"):
            assert whole["entities"][k].get(f) == st["entities"][k].get(f), (k, f)
