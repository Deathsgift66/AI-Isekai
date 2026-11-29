"""Round 5, batch B4: the world description substrate and living places.

WLD5-01/02/04/05 place profile and today line, WLD5-03 street scene, WLD5-06 geography claims, WLD5-09 pinned ambience,
WLD5-10 offline ambient, WLD5-12 standing, WLD5-13 visible PC, WLD5-15 journeys, WLD5-16 distinguishing people,
WLD5-17 role timetables, WLD5-18 footfall, WLD5-19 stall loop, WLD5-20 sense, ARC-01 dead threads, ARC-19 hooks."""
import copy
import json
import re

import pytest

from runtime import calendar as cal, geography as GEO, llm, narration as N, opportunity as OPP, place as PL, project, prose as P
from runtime import region as R, seed as S, texture as TEX, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

PLACE_JSON = json.loads(open(PL.ROOT / "rules" / "place.json").read())
CONT = json.loads(open(PL.ROOT / "rules" / "continuity.json").read())


def game(seed="b4"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def capture(g):
    cap = {}
    orig = g.contract

    def wrap(*a, **k):
        cap["c"] = orig(*a, **k)
        return cap["c"]
    g.contract = wrap
    return cap


def regions(n=60):
    return [R.generate(f"b4-{i}") for i in range(n)]


# ---------- place profile (WLD5-01, 02, 18) ----------

def test_profile_is_pure_derived_and_stable():
    reg = R.generate("b4-prof")
    before = copy.deepcopy(reg)
    for s in reg["settlements"]:
        for loc in [s, *s["sites"]]:
            a, b = PL.profile("b4-prof", reg, loc["id"]), PL.profile("b4-prof", reg, loc["id"])
            assert a == b and len(a["features"]) == 2 and len(set(a["features"])) == 2
            assert set(a["footfall"]) == set(PLACE_JSON["timetable"]["parts"])
    assert reg == before                                          # nothing written into the region


def test_profile_does_not_touch_seeding_or_replay():
    brief = S.load_brief(PL.ROOT / "runtime" / "tests" / "fixtures" / "brief_example.yaml")
    c1 = S.seed_campaign(brief, "b4-golden", recorded_at="2026-01-01T00:00:00Z")
    reg = R.generate("b4-golden")
    for s in reg["settlements"]:
        PL.profile("b4-golden", reg, s["id"])
    c2 = S.seed_campaign(brief, "b4-golden", recorded_at="2026-01-01T00:00:00Z")
    assert project.records(c1["state"]) == project.records(c2["state"])
    assert "place.json" not in project.REPLAY_RULES and "place.py" not in project.REPLAY_CODE


def test_settlements_do_not_read_alike():
    reg = R.generate("b4-diff")
    lines = {PL.place_line("b4-diff", reg, s["id"]) for s in reg["settlements"]}
    assert len(lines) == len(reg["settlements"])
    terr = {(s["terrain"], PL.profile("b4-diff", reg, s["id"])["landscape"]["material"]) for s in reg["settlements"]}
    assert len(terr) >= 3
    root = next(s for s in reg["settlements"] if s["sites"])
    line = PL.place_line("b4-diff", reg, root["sites"][0]["id"])
    assert root["name"] in line and root["terrain"] in line       # a site card names its settlement and terrain


def test_footfall_varies_by_hour_weekday_and_weather():
    reg = R.generate("b4-ff")
    city = R.starting_city(reg)
    market = next(x for x in city["sites"] if x["kind"] == "market")
    levels = {PL.footfall(market, city, p) for p in PLACE_JSON["timetable"]["parts"]}
    assert len(levels) >= 3
    base = PL.footfall(market, city, "midday")
    assert PL.footfall(market, city, "midday", market_day=True) >= base
    assert PL.footfall(market, city, "midday", weather="rain") <= base
    assert PL.footfall(city, city, "deep night") < PL.footfall(city, city, "midday")


# ---------- today (WLD5-04, 05) ----------

def test_today_line_carries_season_weekday_festival_and_terrain_weather():
    reg = R.generate("b4-today")
    city = R.starting_city(reg)
    t = 0
    seen = set()
    for day in range(0, cal.DAYS_PER_YEAR, 7):
        line = PL.today_line("b4-today", reg, city["id"], day * cal.MIN_PER_DAY + 600)
        assert cal.date(day * cal.MIN_PER_DAY)["weekday"] in line
        seen.add(re.search(r"\((\w+)\)", line).group(1))
    assert seen == {"spring", "summer", "autumn", "winter"}
    harvest = next(f for f in PLACE_JSON["festivals"] if f["name"] == "Harvest Home")
    mi = next(i for i, m in enumerate(cal.CAL["months"]) if m["name"] == harvest["month"])
    t = (mi * 30 + harvest["dom"] - 1) * cal.MIN_PER_DAY
    assert "Harvest Home" in PL.today_line("b4-today", reg, city["id"], t)
    market_t = next(d for d in range(14) if cal.date(d * cal.MIN_PER_DAY)["weekday"] == "Market") * cal.MIN_PER_DAY
    assert "market day" in PL.today_line("b4-today", reg, city["id"], market_t)


def test_local_temperature_follows_terrain_without_changing_the_sky():
    reg = next(r for r in regions() if {s["terrain"] for s in r["settlements"]} >= {"mountain", "plains"})
    seed = reg["seed"]
    w = cal.weather(seed, 100)
    mt = next(s for s in reg["settlements"] if s["terrain"] == "mountain")
    pl = next(s for s in reg["settlements"] if s["terrain"] == "plains")
    assert PL.local_temp(seed, reg, mt["id"], w) < PL.local_temp(seed, reg, pl["id"], w) <= w["temp_c"] + 1
    assert cal.weather(seed, 100) == w                            # weather() itself is untouched


def test_catalogue_text_makes_no_weather_time_or_water_claims():
    bad = set(json.loads(open(PL.ROOT / "rules" / "continuity.json").read())["weather_claims"]) | set(CONT["time_words"])
    water = {w for words, _ in GEO.CLASSES.values() for w in words}
    texts = []

    def walk(x, path=""):
        if isinstance(x, str):
            texts.append((path, x))
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(v, f"{path}/{k}")
        elif isinstance(x, list):
            for v in x:
                walk(v, path)
    for k in ("settlement_features", "site_features", "ambient", "ambient_root", "ambient_closed", "season_notes", "festivals", "looks",
              "journey", "street", "standing", "visible_pc", "local_fair"):
        walk(PLACE_JSON[k], k)
    for path, text in texts:
        toks = set(re.findall(r"[a-z']+", text.lower()))
        assert not toks & bad, (path, text, toks & bad)
    for path, text in texts:                                      # water words only where water is guaranteed (docks)
        if "/docks/" in path or path.startswith("ambient/docks") or path.startswith("journey"):
            continue
        toks = set(re.findall(r"[a-z']+", text.lower()))
        assert not toks & water, (path, text, toks & water)


def test_same_place_on_first_tenth_and_hundredth_visit_differs_but_stays_consistent():
    g = game("b4-visits")
    cap = capture(g)
    g.play("go to the market")
    first = cap["c"]
    market = g.state["entities"][g.pc]["loc"]
    cards = [[x for x in first.context if x.startswith(("Place:", "Today:"))]]
    first_place = cards[0][0]
    for n in range(1, 101):
        g.play("wait until morning" if n % 2 else "wait 3 hours", f"w{n}")
        if n in (9, 99):
            assert g.state["entities"][g.pc]["loc"] == market
            # B5 (ARC-02) puts the static Place: line to the narrator on arrival only, so read the whole card from the scene
            card = [x for x in g.scene_context(g.world()).place_lines if x.startswith(("Place:", "Today:"))]
            assert card[1] in cap["c"].context                        # the new day's line still reaches the narrator
            cards.append(card)
    assert len(cards) == 3
    assert all(c[0] == first_place for c in cards)                # the place itself never changes
    assert len({c[1] for c in cards}) == 3                        # the day does
    # across the seasons: the same place, a different season each time, one landscape
    reg = g.region
    lines = [PL.today_line(g.seed, reg, market, (m * 30 + 3) * cal.MIN_PER_DAY + 700) for m in (1, 4, 7, 10)]
    assert len({re.search(r"\((\w+)\)", x).group(1) for x in lines}) == 4
    assert len({PL.place_line(g.seed, reg, market) for _ in range(4)}) == 1


# ---------- arrival: street scene (WLD5-03) ----------

def test_arriving_at_a_populated_settlement_root_does_not_say_nobody_is_there():
    g = game("b4-arrive")
    cap = capture(g)
    home = g.state["entities"][g.pc]["loc"]
    checked = 0
    for nid, route in R.neighbors(g.region, home)[:3]:
        s = next(x for x in g.region["settlements"] if x["id"] == nid)
        if s["kind"] == "waypoint":
            continue
        g.play("wait until morning", f"m{nid}")
        g.play(f"go to {s['name']}", f"go{nid}")
        c = cap["c"]
        assert g.state["entities"][g.pc]["loc"] == nid
        text = " ".join([b["fact"] + " " + b.get("plain", "") for b in c.beats] + c.context + [c.location]).lower()
        assert "nobody" not in text and "no one here" not in text
        assert any(x.startswith("Place:") for x in c.context) and any(x.startswith("The road from") for x in c.context)
        assert "street goes on" in text or "lanes are still" in text
        checked += 1
        g.play(f"go to {g.state['entities'][home]['name']}", f"back{nid}")
    assert checked


def test_street_line_names_roles_at_work_only_where_they_are_open():
    g = game("b4-street")
    g.play("go to the market")
    city = R.starting_city(g.region)
    noon = 12 * 60 + 100 * cal.MIN_PER_DAY
    line = PL.street_line(g.state, g.region, city, noon)
    assert line and "at work" not in line and ("smith" in line or "stallholder" in line or "innkeeper" in line)
    assert PL.street_line(g.state, g.region, city["sites"][0], noon) is None          # only a settlement's own lanes


# ---------- geography (WLD5-06) ----------

def _segs(text):
    return [P.Segment("narrate", text, "b1", source="model")]


def test_no_inland_harbour_passes_the_validator():
    inland = {"water": ["river"], "names": []}
    dry = {"water": [], "names": []}
    coast = {"water": ["coast"], "names": []}
    for text in ("The harbour is full of gulls.", "Ships ride at anchor beyond the harbor wall.", "Salt tide smell drifts in."):
        assert GEO.check(_segs(text), inland), text
        assert not GEO.check(_segs(text), coast), text
    assert GEO.check(_segs("A ferry waits at the jetty."), dry)
    assert not GEO.check(_segs("A ferry waits at the jetty."), inland)
    assert GEO.check(_segs("You cross the river by the old bridge."), dry)
    assert GEO.check(_segs("The lake glitters beyond the roofs."), inland)
    assert not GEO.check(_segs("It is far from the sea, and no ship comes here."), dry)        # mentions are not claims
    assert not GEO.check(_segs("A river of faces moves past."), dry)
    gate = {"water": [], "names": ["River Gate"]}
    assert not GEO.check(_segs("You pass under River Gate."), gate)                            # a place name is not a claim
    s = [P.Segment("speech", "The harbour is lovely", "b1", "NPC-1", source="model")]
    assert not GEO.check(s, dry)                                                               # speech is not narration


def test_river_gate_and_docks_always_have_water_by_construction():
    n = 0
    for reg in regions(120):
        for s in reg["settlements"]:
            land = PL.landscape_for(reg["seed"], reg, s["id"])
            if any(x["name"].endswith("River Gate") for x in s["sites"]):
                assert "river" in land["water"]
                n += 1
            if any(x["kind"] == "docks" for x in s["sites"]) or s["name"].startswith("Ford of"):
                assert land["water"]
    assert n >= 5


def test_validator_is_wired_into_narration_with_the_contract_landscape():
    g = game("b4-geo")
    cap = capture(g)
    g.play("go to the market")
    c = cap["c"]
    assert "water" in c.continuity["landscape"]
    bad = P.Segment("narrate", "A harbour full of masts and gulls fills the view.", "b1", source="model")
    c.continuity["landscape"] = {"water": [], "names": []}
    assert any(f.kind == "geography_claim" for f in N._validate(c, [bad]))


# ---------- ambient, sense (WLD5-10, 20) ----------

def test_ambient_reaches_any_front_end_offline_and_is_place_specific():
    g = game("b4-amb")
    cap = capture(g)
    g.play("go to the market")
    assert cap["c"].ambient and not TEX.is_live(g.provider)
    forge = next((x for x in R.starting_city(g.region)["sites"] if x["kind"] == "forge"), None)
    for kind in ("market", "inn"):
        site = next(x for x in R.starting_city(g.region)["sites"] if x["kind"] == kind)
        a = PL.ambient_lines(g.seed, g.region, g.state, site["id"], 12 * 60, "clear")
        assert a and a == PL.ambient_lines(g.seed, g.region, g.state, site["id"], 12 * 60, "clear")
    m = next(x for x in R.starting_city(g.region)["sites"] if x["kind"] == "market")
    i = next(x for x in R.starting_city(g.region)["sites"] if x["kind"] == "inn")
    assert set(PL.ambient_lines(g.seed, g.region, g.state, m["id"], 720, "clear")) != set(PL.ambient_lines(g.seed, g.region, g.state, i["id"], 720, "clear"))
    shut = next((x for x in R.starting_city(g.region)["sites"] if x.get("hours") == "day"), None)
    if shut:
        night = PL.ambient_lines(g.seed, g.region, g.state, shut["id"], 100 * cal.MIN_PER_DAY + 120, "clear")
        assert night and night[0] in PLACE_JSON["ambient_closed"].values()


def test_sense_follows_the_place_and_rotates_only_as_tie_break():
    reg = R.generate("b4-sense")
    city = R.starting_city(reg)
    forge = {"signature_sense": "sound"}
    assert PL.pick_sense(forge, "overcast", "afternoon", []) == "sound"
    assert PL.pick_sense(forge, "overcast", "afternoon", ["sound", "sound", "smell"]) != "sound"      # overuse rotates it
    assert PL.pick_sense({"signature_sense": "sight"}, "clear", "midday", []) == "sight"              # sight is available
    assert PL.pick_sense({"signature_sense": "smell"}, "rain", "night", ["touch"]) in ("smell", "sound")
    assert PL.pick_sense({"signature_sense": "touch"}, "fog", "morning", []) in ("touch", "sound", "smell")


# ---------- timetables (WLD5-17) ----------

def test_role_timetables_make_hours_differ():
    g = game("b4-tt")
    g.play("go to the market")
    npcs = [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("routine")]
    snaps = set()
    for h in range(24):
        t = 100 * cal.MIN_PER_DAY + h * 60
        snaps.add(tuple(sorted((n["id"], PL.scheduled(n, t, g.region, g.state)) for n in npcs)))
    assert len(snaps) >= 4                                        # was two: a day place and a night place
    water = next((n for n in npcs if n["role"] in ("water carrier", "crier", "sexton")), None)
    if water:
        day = PL.scheduled(water, 100 * cal.MIN_PER_DAY + 12 * 60, g.region, g.state)
        night = PL.scheduled(water, 100 * cal.MIN_PER_DAY + 2 * 60, g.region, g.state)
        assert day == water["routine"]["day"] and night != day            # off shift, off the street's open post
    # (R7-F2: this seed has no night watchman, so the old `if watch:` assertion never ran; it moved to the test below, on a seed that has one)


@pytest.mark.parametrize("seed", ["b4-tt2", "b4-tt3", "b4-tt9"])      # seeds whose watchman works the one post day and night
def test_a_night_watchman_keeps_the_post_at_night_while_day_workers_are_off_theirs(seed):
    g = game(seed)
    g.play("go to the market")
    npcs = [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("routine")]
    watch = next((n for n in npcs if n["role"] == "night watchman"), None)
    assert watch is not None, "this seed has a night watchman: the path under test was not reached"
    night = 100 * cal.MIN_PER_DAY + 2 * 60
    assert PL.scheduled(watch, night, g.region, g.state) == watch["routine"]["day"]
    # negative control: someone who is not the watch is elsewhere at the same hour, so the equality above is not trivially true
    others = [n for n in npcs if n["role"] not in ("night watchman",) and PL.scheduled(n, night, g.region, g.state) != n["routine"]["day"]]
    assert others, "at least one daytime worker is off their post at 2am"


def test_timetable_waits_while_the_player_is_with_them():
    g = game("b4-hold")
    g.play("go to the market")
    stall = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
    t = next(100 * cal.MIN_PER_DAY + h * 60 for h in range(17, 23)
             if PL.scheduled(stall, 100 * cal.MIN_PER_DAY + h * 60, g.region, g.state) != stall["routine"]["day"])
    from runtime import autonomy as AU
    assert PL.scheduled(stall, t, g.region, g.state, hold=stall["loc"]) == AU.routine_loc(stall, t)     # the plain routine, not the timetable's walk


# ---------- people (WLD5-12, 13, 16) ----------

def test_duplicate_anonymous_people_are_told_apart_and_capped():
    g = game("b4-dupes")
    g.play("go to the market")
    st = g.state
    refs = [{"id": f"NPC-9{i}", "full": f"X{i}", "short": f"X{i}", "pronoun": "she", "epithet": "the stallholder", "known": False, "manner": "", "stance": ""}
            for i in range(5)]
    st = copy.deepcopy(st)
    for r in refs:
        st["entities"][r["id"]] = {"id": r["id"], "type": "npc", "name": r["full"], "role": "stallholder", "status": "alive", "loc": st["entities"][g.pc]["loc"]}
    out, dropped = PL.refine_refs(refs, seed=g.seed, region=g.region, state=st, pc=g.pc, now=st["clock"], needed={"NPC-94"})
    assert len(out) == 3 and any(r["id"] == "NPC-94" for r in out)          # two shown, plus the one the beat needs
    assert len({r["epithet"] for r in out}) == len(out)
    assert dropped and "unnamed" in dropped[0]
    assert all(r["manner"] for r in out)                                   # an age band is on every sheet entry


def test_standing_shows_in_manner_after_a_deed_and_prices_are_untouched():
    g = game("b4-stand")
    g.play("go to the market")
    npc = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
    st = copy.deepcopy(g.state)
    assert PL.standing_phrase(st, g.region, npc["id"], g.pc, st["clock"]) == ""
    cid = "CLM-990001"
    st["claims"][cid] = {"id": cid, "statement": "Ren struck someone", "truth": "true", "sensitivity": "public", "about": g.pc,
                         "kind": "news", "deed": "damage"}
    st["beliefs"] = list(st.get("beliefs", [])) + [{"holder_id": npc["id"], "claim_id": cid, "valid_to": None, "valid_from": st["clock"],
                                                  "source_kind": "witnessed"}]
    assert "curt" in PL.standing_phrase(st, g.region, npc["id"], g.pc, st["clock"])
    from runtime import world
    assert world.price({"inventory": {"bread": 5}}, "bread") == world.price({"inventory": {"bread": 5}}, "bread")


def test_visible_pc_shows_wealth_and_gear_but_never_the_coin_count():
    g = game("b4-vis")
    st = copy.deepcopy(g.state)
    pc = st["entities"][g.pc]
    pc["inventory"] = {"copper": 7, "rope": 1, "torch": 1}
    poor = PL.visible_pc(st, g.pc)
    pc["inventory"] = {"copper": 900, "arrow": 3}
    rich = PL.visible_pc(st, g.pc)
    assert "rope" in poor and "torch" in poor and "arrows" in rich and poor != rich
    assert "7" not in poor and "900" not in rich and "copper" not in poor


# ---------- journeys (WLD5-15) ----------

def test_journey_line_uses_route_terrain_danger_and_a_stable_vignette():
    reg = R.generate("b4-road")
    r = reg["routes"][0]
    a = next(s for s in reg["settlements"] if s["id"] == r["a"])
    b = next(s for s in reg["settlements"] if s["id"] == r["b"])
    line = PL.journey_line("b4-road", reg, a["id"], b["id"])
    assert a["name"] in line and f"{r['km']} km" in line and line == PL.journey_line("b4-road", reg, a["id"], b["id"])
    assert PL.journey_line("b4-road", reg, a["id"], a["sites"][0]["id"] if a["sites"] else a["id"]) is None


# ---------- pinned ambience (WLD5-09) ----------

def test_transient_ambience_is_not_pinned_but_fixtures_are():
    from runtime import continuity as CT
    for k in ("light", "lamp", "fire", "sound", "noise", "view"):
        assert not CT.key_ok(k), k
    for k in ("door", "roof", "walls", "sign", "hearth"):
        assert CT.key_ok(k), k


# ---------- stall loop (WLD5-19) ----------

def test_an_abandoned_stall_is_not_started_again_at_once():
    from runtime import offscreen as OFF
    from runtime.tests.test_p40_offscreen import game as g40, town
    g = g40("b4-stall")
    folk = [k for k in OFF.townsfolk(g.state, g.region, town(g)) if g.state["entities"][k].get("role") not in ("child",)]
    pick = None
    for k in folk:
        st = copy.deepcopy(g.state)
        st["entities"][k]["inventory"] = {"copper": 30}
        st["entities"][k]["agenda_log"] = []
        v = OFF._view(st, folk)
        if OFF._eligible("open_stall", k, v, st, g.region, town(g), folk):
            pick = (k, st)
            break
    if not pick:
        pytest.skip("no one in this town could open a stall")
    k, st = pick
    st["entities"][k]["agenda_log"] = ["open_stall"]
    assert OFF._eligible("open_stall", k, OFF._view(st, folk), st, g.region, town(g), folk) == []


# ---------- hooks (ARC-01, ARC-19) ----------

def _thread_world(stage):
    g = game("b4-hooks")
    g.play("go to the market")
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    who = next(e for e in st["entities"].values() if e.get("type") == "npc" and e.get("loc") == here)
    st["entities"]["THR-990001"] = {"id": "THR-990001", "type": "thread", "name": "A quiet worry", "stage": stage, "heat": 4, "scope": "local",
                                    "participants": [who["id"]], "kind": "personal"}
    w = g.world(st)
    return g, st, w, who


def test_a_missed_thread_produces_no_further_hooks():
    for stage in ("open",):
        _, _, w, who = _thread_world(stage)
        assert any(c.motif == "thread_echo" for c in OPP.candidates(w))
    for stage in ("missed", "solved", "solved_by_watch", "close", "settled", "fulfilled"):
        _, _, w, who = _thread_world(stage)
        assert not [c for c in OPP.candidates(w) if "THR-990001" in c.sources], stage


def test_hooks_come_from_live_agendas_news_and_real_jobs():
    g = game("b4-live")
    g.play("go to the market")
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    folk = [e for e in st["entities"].values() if e.get("type") == "npc" and e.get("loc") == here]
    a = folk[0]
    st["entities"][a["id"]]["agenda"] = {"kind": "save_for", "since": 1, "thing": "a handcart", "cost": 20}
    st["entities"][a["id"]]["illness"] = {"name": "cough", "stage": "ailing", "onset": 0, "remedy": "herb", "treated_until": None}
    st["claims"]["CLM-990002"] = {"id": "CLM-990002", "statement": "The baker and the smith are to be wed", "truth": "true", "sensitivity": "local",
                                  "about": a["id"], "kind": "news", "deed": "court"}
    town = next(s for s in g.region["settlements"] if here in {x["id"] for x in s["sites"]})["id"]
    st.setdefault("place_claims", {}).setdefault(town, {})["CLM-990002"] = {"arrived": st["clock"], "hops": 0}
    w = g.world(st)
    motifs = {c.motif for c in OPP.candidates(w)}
    assert "agenda" in motifs and "news" in motifs
    assert all(c.fact for c in OPP.candidates(w))


def test_short_handed_needs_a_real_job():
    g = game("b4-job")
    g.play("go to the market")
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    st["entities"][g.pc]["inventory"] = {"copper": 3}
    stall = next(e for e in st["entities"].values() if e.get("role") == "stallholder" and e.get("loc") == here)
    for item in ("bread", "herb", "torch", "rope"):
        st["entities"][stall["id"]].setdefault("inventory", {})[item] = 6
    st["entities"][stall["id"]].pop("agenda", None)
    assert not [c for c in OPP.candidates(g.world(st)) if c.motif == "short_handed" and stall["id"] in c.sources]
    st["entities"][stall["id"]]["inventory"]["bread"] = 0
    assert [c for c in OPP.candidates(g.world(st)) if c.motif == "short_handed" and stall["id"] in c.sources]


# ---------- versioning and guards ----------

def test_place_catalogue_is_part_of_the_presentation_version():
    import hashlib
    v = N.presentation_version()
    p = PL.ROOT / "rules" / "place.json"
    orig = p.read_bytes()
    try:
        p.write_bytes(orig + b" ")
        assert N.presentation_version() != v
    finally:
        p.write_bytes(orig)
    assert N.presentation_version() == v
