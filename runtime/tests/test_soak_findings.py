"""Defects the 10,000-turn soak run found (benchmarks/voy/soak.py, 2026-11-22), each kept as a regression test.

1. A full place name of another town ("go to Jiara Square") asked "Which place do you mean? (Shiuna Square / Jiara)": the
   parser saw only this town's sites and the town names, so the exact name fell back to a loose word match. Now a site of
   another town named in full is a journey: to the site itself when the PC has been there, else to its town, and a site never
   seen only when the line names its town too ("Jiara Square"; a bare "South Gate" that exists only elsewhere is not a
   journey to a place the PC has never heard of)."""
from runtime import llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def _game():
    """The first seeded world that has the shape: another town's always-open site sharing a last word with one of ours."""
    for k in range(40):
        g = turn.Game.create(":memory:", BRIEF, f"soak-place-{k}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        if _candidates(g):
            return g
    raise AssertionError("no seed gives a look-alike site elsewhere")


def _play(g, line):
    r = g.play(line)
    if r.kind == "confirm":
        r = g.play("yes")
    return r


def _candidates(g):
    w = g.world()
    mine = {x["name"].split()[-1] for x in w.places()}
    towns = {t["id"]: t["name"] for t in w.places()}
    return [s for s in w.sites_elsewhere() if s["name"].split()[-1] in mine and len(s["name"].split()) > 1
            and towns.get(s["settlement"], "\0") in s["name"]
            and s.get("hours", "always") == "always" and s.get("access", "public") == "public"]     # open to anyone, at any hour


def _look_alike(g):
    """A site of another town whose name shares a word with a site of this town (the shape that was asked about)."""
    return _candidates(g)[0]


def test_an_exact_name_of_a_site_never_visited_is_a_journey_to_its_town():
    g = _game()
    site = _look_alike(g)
    r = _play(g, f"go to {site['name']}")
    assert r.kind == "turn", (r.kind, r.text)
    assert g.state["entities"][g.pc]["loc"] == site["settlement"], (site, g.state["entities"][g.pc]["loc"], r.text)


def test_an_exact_name_of_a_site_once_visited_goes_to_the_site_itself():
    g = _game()
    site = _look_alike(g)
    from runtime import region as RG
    home_town = RG.settlement_of(g.world().region, g.state["entities"][g.pc]["loc"])["id"]
    home_name = g.state["entities"][home_town]["name"]            # home by the town's own name
    _play(g, f"go to {site['name']}")                            # to its town first
    r = _play(g, f"go to {site['name']}")                        # now a site of this town: the place itself
    assert _went(g, r, site), r.text
    _play(g, f"go to {home_name}")
    assert g.state["entities"][g.pc]["loc"] != site["id"]
    _play(g, "I wait until morning")
    r = _play(g, f"go to {site['name']}")
    assert r.kind == "turn" and _went(g, r, site), (r.kind, r.text)


def _went(g, r, site):
    """At the site, or turned back at its door by its hours (the journey was to the site itself; hours are their own rule)."""
    return g.state["entities"][g.pc]["loc"] == site["id"] or (f"cannot go in: {site['name']} is shut at this hour" in r.text)


def test_a_loose_word_still_asks_between_the_places_it_could_mean():
    g = _game()
    w = g.world()
    word = _look_alike(g)["name"].split()[-1].lower()
    local = [p for p in w.places() if p["name"].lower().endswith(word)]
    r = _play(g, f"go to the {word}")
    assert r.kind in ("turn", "clarify"), r.kind                   # this town's own one, or a question: never a journey elsewhere
    if r.kind == "turn":                                           # there, or a refusal that keeps the PC here (hours, access)
        assert g.state["entities"][g.pc]["loc"] in {p["id"] for p in local} | {w.ent(w.pc)["loc"]}


def test_a_generic_name_found_only_in_a_town_never_visited_is_no_journey():
    """r7f2 seed db: 'go to South Gate' with a South Gate only in another town, never visited, must not send the PC there."""
    for k in range(40):
        g = turn.Game.create(":memory:", BRIEF, f"soak-gen-{k}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        w = g.world()
        towns = {t["id"]: t["name"] for t in w.places()}
        local = {p["name"] for p in w.places()}
        names = [s["name"] for s in w.sites_elsewhere()]
        gen = [s for s in w.sites_elsewhere() if towns[s["settlement"]] not in s["name"] and s["name"] not in local
               and names.count(s["name"]) == 1]
        if gen:
            break
    else:
        raise AssertionError("no seed gives a generic site name elsewhere")
    home = g.state["entities"][g.pc]["loc"]
    _play(g, f"go to {gen[0]['name']}")
    try:
        town = __import__("runtime.region", fromlist=["x"]).settlement_of(g.world().region, g.state["entities"][g.pc]["loc"])["id"]
    except KeyError:
        town = None
    assert town != gen[0]["settlement"], (gen[0]["name"], g.state["entities"][g.pc]["loc"], home)


def test_a_change_of_weather_reads_as_english():
    """Soak run 2026-11-22: 'The weather has turned snow.' Every weather state reads after 'has turned'."""
    from runtime import calendar as CAL
    import re as _re
    states = {s for season in CAL.CAL["weather"]["seasons"].values() for s, _w in season["states"]}
    adjectives = {"clear", "hazy", "overcast"}
    for s in sorted(states):
        reads = CAL.CAL["weather_turned"].get(s, s)
        assert s in adjectives or reads != s, s                        # a noun state never reads bare
        assert _re.fullmatch(r"(?:to (?:a )?)?[a-z]+", reads), reads


def test_recent_scenes_keeps_every_scene_it_returns_when_the_memo_is_trimmed():
    """Soak run 2026-11-22, turn 7,667: /usage (the last 200 scenes) failed with KeyError once the scene memo passed 256
    entries, because the trim to the newest 128 removed scenes it was about to return."""
    import json as _json
    import time as _time
    g = _game()
    db = g.store.db
    base = (db.execute("SELECT max(turn) FROM scene").fetchone()[0] or 0) + 1
    with g.store.tx() as d:
        for t in range(base, base + 300):
            d.execute("INSERT INTO scene(turn, request_id, text, segments, meta, created_at) VALUES (?,?,?,?,?,?)",
                      (t, f"r{t}", f"scene {t}", _json.dumps([]), _json.dumps({}), _time.time()))
    got = g.store.recent_scenes(300)
    assert len(got) == 300 and [s["turn"] for s in got] == sorted(s["turn"] for s in got)
    assert len(g.store.recent_scenes(200)) == 200


def test_a_gift_pressed_on_the_pc_is_told(monkeypatch):
    """Soak finding (turns 7491-9821): someone fond of the PC pressed a herb or two arrows into their pack while the PC
    walked in, rested or asked a question, and the shown text never said so: the goods arrived unseen. The hand-over is
    the world's own deed in the PC's presence, so the turn that carries it tells it, naming the giver and the thing."""
    import itertools
    import time
    t = itertools.count()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30 * next(t))     # the 12-turns-a-minute limiter: a person's pace
    g = turn.Game.create(":memory:", BRIEF, "soak-gift", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    keeper = next(p["id"] for p in g.world().present() if p.get("role") == "innkeeper")
    for line in ("give 2 copper to the innkeeper", "wait until morning", "give 2 copper to the innkeeper"):
        assert _play(g, line).kind == "turn"
    ents = dict(g.state["entities"])                                     # something to give (gifts are never coin)
    ents[keeper] = dict(ents[keeper], inventory=dict(ents[keeper].get("inventory") or {}, bread=2))
    g.state = dict(g.state, entities=ents)
    found = None
    for _ in range(60):
        seq0 = g.state["seq"]
        r = _play(g, "wait an hour")
        gifts = [e for e in g.store.events(seq0 + 1) if e["kind"] == "transfer" and e["payload"].get("to") == g.pc
                 and e["payload"].get("method") == "gift"]
        if gifts:
            found = (gifts[0], r.text)
            break
    assert found, "no gift in sixty hours: the shape this test needs did not arise"
    e, text = found
    giver = g.state["entities"][e["payload"]["from"]]
    assert e["payload"]["from"] == keeper
    low = text.lower()
    assert any(w in low for w in ("innkeeper", giver["name"].lower(), giver["name"].split()[0].lower())), text
    assert e["payload"]["itype"] in low or e["payload"]["itype"].rstrip("s") in low, text


def test_coin_slid_across_to_someone_is_paid():
    """Soak finding (turn 8263): "I slide 3 copper across to the stallholder." rolled an open attempt that moved no coin
    ("nothing that lasts comes of it"): the hand-over pattern wanted a surface after "across" ("across the counter"). The
    bare "across to", "over to" and the surface form are all the same hand-over."""
    from runtime import intent as INT
    for line, who in (("I slide 3 copper across to the innkeeper.", "the innkeeper"), ("slide 2 copper over to Bram", "Bram"),
                      ("I push 4 copper across the counter to the scribe", "the scribe"),
                      ("I slide 5 copper across to the gate warden.", "the gate warden")):   # a two-word role (soak, turn 269)
        m = INT._MANNER_HANDOVER.match(line)
        assert m and (m.group("who2") or "").lower() == who.lower(), line
    g = turn.Game.create(":memory:", BRIEF, "soak-slide", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    before = g.state["entities"][g.pc]["inventory"]["copper"]
    seq0 = g.state["seq"]
    r = _play(g, "I slide 3 copper across to the innkeeper.")
    assert r.kind == "turn" and g.state["entities"][g.pc]["inventory"]["copper"] == before - 3, r.text
    assert any(e["kind"] == "transfer" for e in g.store.events(seq0 + 1))


def test_plain_deeds_are_never_an_empty_roll():
    """Soak finding: four lines of the mix were answered "The attempt comes to nothing" every time they were played,
    a roll that did nothing and said nothing of why. "I take in the place" is a look; water is drunk where there is
    water whatever the measure ("some", "a cup of"); a meal with no food to hand says so; making names what it lacks."""
    said = {
        "I take in the place": "You look around",
        "I drink some water": "plain water",
        "I drink a cup of water": "plain water",
        "I eat some bread": "nobody here is selling food",
        "I make a torch": "you have no cloth to work with",
        "make a torch": "you have no cloth to work with",
        "I make myself a torch": "you have no cloth to work with",
        "I bake bread": "you have no flour to work with",
        "bake a loaf of bread": "you have no flour to work with",
    }
    for line, want in said.items():
        g = turn.Game.create(":memory:", BRIEF, "soak-x", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        assert g.world().here().get("kind") == "inn"
        g.play("look around")
        r = _play(g, line)
        assert r.kind == "turn" and want in r.text and "The attempt" not in r.text, (line, r.kind, r.text)


def test_make_is_a_craft_only_when_its_object_is_a_thing_made():
    """"make" joins the craft family only before a product a recipe makes: "make my way", "make friends" and "make a fuss"
    stay what they were. "bake" is a craft too (owner ruling 2026-11-23)."""
    from runtime import referee as R
    for line in ("I make a torch", "make some tea", "I make a pair of gloves", "I make myself a torch", "make me a torch",
                 "I make myself some tea", "I make a torch for myself", "I make two torches", "I bake bread"):
        assert (R.family(line) or {}).get("name") == "craft", line
    for line in ("make my way to the market", "I make friends with the innkeeper", "I make a fuss", "I make a deal"):
        assert (R.family(line) or {}).get("name") != "craft", line


def test_a_made_drink_drunk_leaves_a_whole_count_in_the_pack(monkeypatch, tmp_path):
    """Soak 2026-11-22, turn 8,000: drinking a tea the PC brewed wrote `inventory.ITM-… = None`, where every other way a
    thing leaves a pack ends at a whole 0, so the inventory check over the log flagged the count as not whole."""
    from benchmarks.voy import oracle as O
    from runtime import referee as RF
    from runtime.tests import test_things_m1 as TM
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
    g = TM.new_game(str(tmp_path / "c.db"))
    g.state["entities"][g.pc]["inventory"]["herb"] = 1
    g.play("I brew some tea")
    g.play("I drink the tea")
    evs = O.events(str(tmp_path / "c.db"))
    drunk = [e for e in evs if e["kind"] == "consume" and e["payload"]["itype"].startswith("ITM-")]
    assert drunk and all(isinstance(c["after"], int) and c["after"] == 0 for e in drunk for c in e["changes"]), drunk
    assert not [b for b in O.replay_inventories(evs)[1] if "not whole" in b]


def test_every_gift_is_told_and_nobody_gives_twice_a_day(monkeypatch):
    """Soak 2026-11-22, final check: gifts pressed on the PC while they waited until evening, or on the next line, went into
    the pack unseen. The told sentence "presses a loaf of bread into your hands" was read as giving a *loaf* (the words after
    the object were looked for after the whole phrase), so the claim check dropped it for a neutral line. And the
    once-a-day check stopped at the first older row, which a turn's catch-up rows (a town's days, rumour) always are, so the
    same person gave again on the next line."""
    import itertools
    import time
    from runtime import calendar as cal
    t = itertools.count()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30 * next(t))
    g = turn.Game.create(":memory:", BRIEF, "soak-gift", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    keeper = next(p["id"] for p in g.world().present() if p.get("role") == "innkeeper")
    for line in ("give 2 copper to the innkeeper", "wait until morning", "give 2 copper to the innkeeper"):
        assert _play(g, line).kind == "turn"
    seen, given = [], set()
    for i in range(40):
        ents = dict(g.state["entities"])
        ents[keeper] = dict(ents[keeper], inventory=dict(ents[keeper].get("inventory") or {}, bread=2))
        g.state = dict(g.state, entities=ents)
        seq0 = g.state["seq"]
        r = _play(g, ("wait until evening", "buy bread")[i % 2])
        for e in g.store.events(seq0 + 1):
            if e["kind"] == "transfer" and e["payload"].get("to") == g.pc and e["payload"].get("method") == "gift":
                key = (e["payload"]["from"], e["t_start"] // cal.MIN_PER_DAY)
                assert key not in given, f"{key} gave twice in one day"
                given.add(key)
                seen.append(r.text)
                assert "into your hands" in r.text, r.text
    assert len(seen) >= 3, "too few gifts for the shape this test needs"


def test_a_gift_is_held_to_the_carrying_limit_of_the_game_s_own_difficulty(monkeypatch):
    """A halfling's small frame is a burden: it lowers the carrying limit only where weaknesses apply. On easy they carry
    the law's 20; a gift pressed on them was checked with no difficulty at all (the default, weaknesses on), so a kindness
    they could carry was refused. The world step now hands the game's own switches down to the hand-over."""
    import copy as _copy
    from runtime import autonomy as AUT, consistency as CON, difficulty as D, effects as FXC, peoples as PEOP
    b = _copy.deepcopy(BRIEF)
    b["protagonist"]["species"] = "halfling"
    g = turn.Game.create(":memory:", b, "soak-carry", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    D.set_level(g, "easy")
    flags = PEOP.flags_of(g)
    assert not flags.get("weaknesses") and PEOP.carry_limit(g.state, g.pc, flags) is None
    st = _copy.deepcopy(g.state)
    ropes = int(16 / CON.LAW["weights"]["rope"])                  # 16: past the halfling's 13.4, within the law's 20
    st["entities"][g.pc]["inventory"] = {"rope": ropes}
    npc = next(i for i, e in st["entities"].items() if e.get("type") == "npc")
    st["entities"][npc]["inventory"] = {"bread": 1}
    loc = st["entities"][g.pc]["loc"]
    assert FXC.kindness(st, npc, g.pc, [("bread", 1)], loc, flags=flags)           # easy: the law's limit
    assert not FXC.kindness(st, npc, g.pc, [("bread", 1)], loc, flags=PEOP.flags_of(None))   # weaknesses on: refused
    seen = []
    real = AUT.settle
    monkeypatch.setattr(AUT, "settle", lambda *a, **k: seen.append(k.get("flags")) or real(*a, **k))
    g.play("I wait an hour")
    assert seen and all(f is not None and not f.get("weaknesses") for f in seen), seen


def test_giving_what_the_pc_lacks_says_so_in_plain_words():
    """Soak observation: "give the bread to the innkeeper" with none said "Your purse holds only 0 bread". Goods are in the
    pack, not the purse, and none is "no": "You have no bread." A short purse is still told as before, with its count."""
    g = turn.Game.create(":memory:", BRIEF, "soak-give", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("look around")
    inv = g.state["entities"][g.pc]["inventory"]
    assert not inv.get("bread")
    seq0 = g.state["seq"]
    r = _play(g, "give the bread to the innkeeper")
    assert "You have no bread." in r.text and "purse" not in r.text and " 0 " not in r.text, r.text
    r = _play(g, f"give {inv.get('copper', 0) + 5} copper to the innkeeper")
    assert f"Your purse holds only {inv.get('copper', 0)} copper." in r.text, r.text
    assert not [e for e in g.store.events(seq0 + 1) if e["kind"] == "transfer"]


def test_a_sum_handed_over_to_someone_pays_and_over_more_still_asks():
    """Soak observation: "slide 3 copper over to the innkeeper" asked "How much, exactly?" though "across to" and "along to"
    paid. "over" can count more coin ("3 copper and a bit over"); followed by "to" it is the way the coin goes, not more."""
    for line in ("slide 3 copper over to the innkeeper", "I slide 3 copper over to the innkeeper now.",
                 "hand 3 copper over to the innkeeper", "I pass 3 copper over to the innkeeper."):
        g = turn.Game.create(":memory:", BRIEF, "soak-over", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        g.play("look around")
        before = g.state["entities"][g.pc]["inventory"]["copper"]
        r = _play(g, line)
        assert r.kind == "turn" and g.state["entities"][g.pc]["inventory"]["copper"] == before - 3, (line, r.kind, r.text)
    from runtime import interpret as IP
    for tail in ("give the innkeeper 3 copper and a bit over", "give 3 copper or over to the innkeeper"):
        assert IP._amount_remainder(tail, tail.index("copper") + 6, set()), tail      # "over" as more coin still asks


def test_a_place_that_shares_only_a_noun_with_another_is_not_it():
    """Soak observation: "go to The Crooked Bell" walked the PC to the Chapel of the Ninth Bell, which shares only "bell"
    and puts its own word before it. No such place is known here, so the PC goes nowhere; the chapel by any part of its
    own name ("the Ninth Bell", "the chapel", "the bell") is still the chapel."""
    def go(line):
        g = turn.Game.create(":memory:", BRIEF, "disc", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        here = g.state["entities"][g.pc]["loc"]
        r = g.play(line)
        return r, g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"], g.state["entities"][g.pc]["loc"] != here
    for line in ("go to The Crooked Bell", "I head to the crooked bell"):
        r, at, moved = go(line)
        assert not moved and "no such place" in r.text, (line, at, r.text)
    for line in ("go to the Ninth Bell", "go to the chapel", "go to the bell"):
        r, at, moved = go(line)
        assert moved and at == "Chapel of the Ninth Bell", (line, at, r.text)
    from runtime import intent as I
    gate = {"id": "LOC-1", "name": "South Gate", "kind": "gate"}
    assert I.resolve_place("north gate", [gate]) == [] and I.resolve_place("the gate", [gate]) == [gate]
    assert I.resolve_place("south gate", [gate]) == [gate]


def test_baking_is_a_craft_with_flour_and_an_oven():
    """Owner ruling 2026-11-23: baking is a legitimate craft with explicit prerequisites: flour (sold by stallholders and
    merchants), an oven (an inn's kitchen or a forge) and the recipe. With all three the engine adjudicates it (one roll,
    the flour used up, a loaf of bread made); without one it says what is missing and nothing is rolled."""
    import copy as _copy
    def game(seed, flour):
        g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        st = _copy.deepcopy(g.state)
        st["entities"][g.pc]["inventory"]["flour"] = flour
        g.state = st
        return g
    g = game("bake2", 1)
    assert g.world().here().get("kind") == "inn"
    seq0 = g.state["seq"]
    r = g.play("I bake bread.")
    kinds = [e["kind"] for e in g.store.events(seq0 + 1)]
    assert kinds.count("roll") == 1 and "make" in kinds and "consume" in kinds, (r.text, kinds)
    assert g.state["entities"][g.pc]["inventory"].get("flour") == 0
    made = [e for e in g.state["entities"].values() if e.get("type") == "item" and "loaf of bread" in e.get("name", "")]
    assert made and "a loaf of bread" in r.text, r.text
    r = g.play("I eat my bread")
    assert "loaf of bread" in r.text, r.text
    g = game("bake2", 0)
    seq0 = g.state["seq"]
    r = g.play("I bake bread.")
    assert "you have no flour to work with" in r.text and not [e for e in g.store.events(seq0 + 1) if e["kind"] == "roll"], r.text
    g = game("bake2", 1)
    g.play("go to " + next(e["name"] for e in g.state["entities"].values() if e.get("kind") == "market"))
    st = _copy.deepcopy(g.state)
    st["entities"][g.pc]["inventory"]["flour"] = 1
    g.state = st
    seq0 = g.state["seq"]
    r = g.play("bake a loaf")
    assert "that needs an oven to work in" in r.text and not [e for e in g.store.events(seq0 + 1) if e["kind"] == "roll"], r.text


def test_a_shared_little_word_is_no_match():
    """Varied soak, rotation 4: "Go to Chapel of the Hundred Names" asked "Shrine of Armaabad or Ford of Ziijirash?": the
    only word they share is "of". A connecting word ("of", "at", "in", "and") matches nothing on its own."""
    from runtime import intent as I
    shrine, ford = {"id": "LOC-1", "name": "Shrine of Armaabad", "kind": "waypoint"}, {"id": "LOC-2", "name": "Ford of Ziijirash", "kind": "waypoint"}
    assert I.resolve("Chapel of the Hundred Names", [shrine, ford]) == []
    assert I.resolve("the shrine", [shrine, ford]) == [shrine] and I.resolve("Ford of Ziijirash", [shrine, ford]) == [ford]
    assert I.resolve("Armaabad", [shrine, ford]) == [shrine]


def test_a_wrong_town_name_before_the_market_is_still_the_market():
    """Suite on 738c814: "go to Dackseaham Market" and "go to Arn's Forge" (places of another seed, used across the tests and the narration
    scenarios) found no place once a different word before a shared noun meant a different place. A word no known town
    has, put where this place has its town's name before its own kind, is a wrong town name: it is still the market. Another
    known town's name, a word before a noun that is no kind ("the Crooked Bell"), or a gate's own word stays another place."""
    from runtime import intent as I
    towns = [{"id": "LOC-1", "name": "Narford", "kind": "town"}, {"id": "LOC-2", "name": "Moldmere", "kind": "village"}]
    market = {"id": "LOC-3", "name": "Narford Market", "kind": "market"}
    gate = {"id": "LOC-4", "name": "South Gate", "kind": "gate"}
    chapel = {"id": "LOC-5", "name": "Chapel of the Ninth Bell", "kind": "temple"}
    forge = {"id": "LOC-6", "name": "Toth's Forge", "kind": "forge"}
    places = towns + [market, gate, chapel, forge]
    assert I.resolve_place("Dackseaham Market", places) == [market]
    assert I.resolve_place("Arn's Forge", places) == [forge]          # a wrong keeper's name: still the forge
    assert market not in I.resolve_place("Moldmere Market", places)   # the other known town's, not this market
    assert I.resolve_place("north gate", places) == [] and I.resolve_place("the Crooked Bell", places) == []
