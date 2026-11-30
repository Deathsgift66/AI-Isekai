"""Batch AG3: adjudicated actions leave typed, persistent, observable outcomes that later play uses
(docs/proposals/meaningful_outcomes_v1.md). Real games, offline narrator, dice forced per test; every oracle is the event
log or the projected canon state, never the router under test.
"""
import itertools
import re
import time

import pytest

from runtime import autonomy as AUT
from runtime import effects as FX
from runtime import llm, narration as N, outcomes as OUTC, place as PL, project, turn
from runtime import referee as RF
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture
def g(monkeypatch):
    t = itertools.count()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30 * next(t))     # the 12-turns-a-minute limiter: a person's pace
    return turn.Game.create(":memory:", BRIEF, "ag3-o", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def dice(monkeypatch, *faces):
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(faces))


def play(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    if r.kind == "confirm":
        r = g.play("yes")
    assert r.kind == "turn", (line, r.kind, getattr(r, "text", ""))
    return [e for e in g.store.events(seq0 + 1)], g.store.recent_scenes(1)[0]


def facts(scene) -> str:
    return " ".join(b.get("fact", "") for b in (scene["meta"].get("contract") or {}).get("beats", []))


def place_of(g, kind):
    return next(e for e in g.state["entities"].values() if e.get("type") == "loc" and e.get("kind") == kind
                and e.get("parent") == g.state["entities"][g.state["entities"][g.pc]["loc"]].get("parent"))


def holds(g, cid, who=None):
    return project._holds(g.state, who or g.pc, cid) is not None


def code_of(g, seq):
    return FX.event_code(g.state, seq)


# ---------------------------------------------------------------- exploration

def test_exploration_finds_are_canon_shown_again_used_and_talked_of(g, monkeypatch):
    """At the inn (no find budget spent by coin), three good searches find its cache, hiding place and way through in that
    order, each a true claim the PC holds; a look lists them; a later search gathers from the cache citing the find; the
    stallholder never learns of a find nobody saw; a seen find becomes town talk once hours pass; running away goes by the way
    the PC found, citing it."""
    dice(monkeypatch, 6, 6)
    inn = g.state["entities"][g.pc]["loc"]
    assert g.state["entities"][inn]["kind"] == "inn"
    found = []
    for _ in range(3):
        evs, sc = play(g, "I search behind the stacked sacks")
        claim = next(e for e in evs if e["kind"] == "claim")["payload"]
        assert claim["about"] == inn and claim["truth"] == "true" and holds(g, claim["id"])
        assert claim["statement"].split(": ", 1)[1] in facts(sc)                     # observable now: the beat names the find
        found.append(claim)
    assert [c["kind"] for c in found] == ["feature_cache", "feature_hide", "feature_route"]
    _, sc = play(g, "look around")
    assert all(c["statement"].split(": ", 1)[1].split(" toward")[0] in facts(sc) for c in found)   # shown again, not reset
    evs, sc = play(g, "I pry at the loose stones near the door")
    got = next(e for e in evs if e["kind"] == "discover")
    assert got["payload"]["itype"] == "torch" and got["causes"] == [code_of(g, g.state["claims"][found[0]["id"]]["seq"])]
    if found[0]["sensitivity"] == "local":                                            # someone saw: it travels as talk
        play(g, "wait for 4 hours")
        assert found[0]["id"] in g.state.get("place_claims", {}).get(g.state["entities"][inn]["parent"], {})
    route = found[2]
    evs, sc = play(g, "I run away")
    mv = next(e for e in evs if e["kind"] == "move" and e["payload"]["entity"] == g.pc)
    assert mv["payload"]["to"] == route["ids"]["to"] and mv["causes"] == [code_of(g, g.state["claims"][route["id"]]["seq"])]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)   # replays byte for byte


def test_exploration_failure_watched_leaves_suspicion_and_talk_and_an_exhausted_place_gives_nothing(g, monkeypatch):
    """A failed search in front of someone: their trust falls and they hold (and will spread) what they saw. Negative
    control: once every find of a place is known and its cache gathered this week, a good search adds nothing."""
    dice(monkeypatch, 1, 1)
    inn = g.state["entities"][g.pc]["loc"]
    watcher = sorted(p["id"] for p in g.world().present())[0]
    before = g.state["relationships"].get(f"{watcher}|{g.pc}", {}).get("trust", 0)
    evs, sc = play(g, "I search the floor along the far wall")
    seen = next(e for e in evs if e["kind"] == "claim")["payload"]
    assert seen["kind"] == "seen" and seen["about"] == g.pc and seen["ids"] == {"by": watcher} and holds(g, seen["id"], watcher)
    assert g.state["relationships"][f"{watcher}|{g.pc}"]["trust"] == before - 1
    dice(monkeypatch, 6, 6)
    for _ in range(4):
        play(g, "I search behind the stacked sacks")
    evs, _ = play(g, "I search behind the stacked sacks")
    assert not [e for e in evs if e["kind"] in ("claim", "learn", "discover")]
    assert len([c for c in g.state["claims"].values() if str(c.get("kind", "")).startswith("feature_") and c["about"] == inn]) == 3


def test_climb_finds_a_high_way_and_sneak_overhears_from_a_known_hiding_place(g, monkeypatch):
    dice(monkeypatch, 6, 6)
    evs, sc = play(g, "I climb up to the roof for a better view")
    roof = next(e for e in evs if e["kind"] == "claim")["payload"]
    assert roof["kind"] == "feature_roofway" and roof["ids"]["to"] in g.state["entities"]
    play(g, "I search behind the stacked sacks")
    play(g, "I search behind the stacked sacks")                                     # cache, then the hiding place
    hide = next(c for c, x in g.state["claims"].items() if x.get("kind") == "feature_hide" and holds(g, c))
    evs, sc = play(g, "I listen in on the people by the fire")
    heard = [e for e in evs if e["kind"] == "learn" and e["payload"]["entity"] == g.pc]
    if heard:                                                                        # someone here holds talk the PC lacks
        assert heard[0]["causes"] == [code_of(g, g.state["claims"][hide]["seq"])]
        assert g.state["claims"][heard[0]["payload"]["claim_id"]].get("about") != g.pc


# ---------------------------------------------------------------- crafting

def stocked(**goods):
    """The same campaign with goods in the PC's pack from the start (brief inventory): a craft needs real goods (rules/recipes.json,
    economy step 2), and they come from canon so the log still replays."""
    return turn.Game.create(":memory:", dict(BRIEF, inventory={"copper": 20, **goods}), "ag3-o", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def test_crafting_makes_a_thing_that_persists_is_shown_given_and_serves_as_a_tool(g, monkeypatch):
    g = stocked(meat=1)                                                              # the stew's meat
    dice(monkeypatch, 6, 6)
    evs, sc = play(g, "I carve a spoon from a bit of driftwood")
    ent = next(e for e in evs if e["kind"] == "create_entity")["payload"]["entity"]
    assert (ent["name"], ent["kind"], ent["quality"], ent["made_by"]) == ("a spoon", "carving", "fine", g.pc)
    assert g.state["entities"][g.pc]["inventory"][ent["id"]] == 1 and "a spoon" in facts(sc)
    _, sc = play(g, "check my pack")
    assert "a spoon" in facts(sc)
    evs, _ = play(g, "I cook a simple stew")
    stew = next(e for e in evs if e["kind"] == "create_entity")["payload"]["entity"]
    assert stew["tool"] == ent["id"] and stew["kind"] == "food"                    # what was made before helps now
    keeper = next(p["id"] for p in g.world().present() if p.get("role") == "innkeeper")
    evs, _ = play(g, "give the spoon to the innkeeper")
    tr = next(e for e in evs if e["kind"] == "transfer")
    assert tr["payload"]["item"] == ent["id"] and g.state["entities"][keeper]["inventory"][ent["id"]] == 1
    assert any(e["kind"] == "relate" and e["payload"]["a"] == keeper for e in evs)   # a thing given for nothing is a gift
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_crafting_failure_leaves_a_botched_piece_and_a_cut_and_the_wrong_place_is_refused_with_a_reason(g, monkeypatch):
    g = stocked(iron=1)                                                              # the iron is held: only the place is wrong
    dice(monkeypatch, 1, 1)
    hp = g.state["entities"][g.pc]["hp"]
    evs, sc = play(g, "I carve a small figure from a scrap of wood")
    ent = next(e for e in evs if e["kind"] == "create_entity")["payload"]["entity"]
    assert ent["quality"] == "botched" and ent["value"] == 0 and "botched" in ent["name"]
    assert g.state["entities"][g.pc]["hp"] == hp - 1
    dice(monkeypatch, 6, 6)
    evs, sc = play(g, "I forge a handful of nails")                                  # the inn is no forge
    assert not [e for e in evs if e["kind"] in ("create_entity", "make")]
    assert "needs a workshop to work in" in facts(sc)                               # the recipe's place (rules/recipes.json `elsewhere`)


# ---------------------------------------------------------------- persuasion and trade

def _to_market(g):
    play(g, f"go to {place_of(g, 'market')['name']}")
    return next(p["id"] for p in g.world().present() if p.get("role") == "stallholder")


def test_persuasion_binds_the_seller_who_keeps_the_price_and_the_buyer_is_never_bound(g, monkeypatch):
    seller = _to_market(g)
    dice(monkeypatch, 6, 6)
    evs, sc = play(g, "I haggle with the stallholder over the price")
    pr = next(e for e in evs if e["kind"] == "promise")["payload"]
    assert pr["holder"] == seller and pr["counterparty"] == g.pc and not re.search(r"\d", facts(sc).split(";")[0])
    assert all(i["holder"] != g.pc for i in g.state["open_items"].values())          # AG-1: nothing binds the PC
    from runtime.world import price
    asking = price(g.state["entities"][seller], "torch")                     # dear enough that one break and two differ
    evs, sc = play(g, "buy torch from the stallholder")
    pay = next(e for e in evs if e["kind"] == "transfer" and e["payload"]["from"] == g.pc)
    assert pay["payload"]["qty"] == max(1, asking - 1)
    assert code_of(g, g.state["open_items"][pr["id"]]["event_seq"]) in pay["causes"]
    assert g.state["open_items"][pr["id"]]["status"] == "fulfilled"
    assert f"for {pay['payload']['qty']} copper" in facts(sc)                         # the words name the price paid


def test_persuasion_failure_costs_respect_and_binds_nobody(g, monkeypatch):
    seller = _to_market(g)
    dice(monkeypatch, 1, 1)
    before = len(g.state["open_items"])
    evs, _ = play(g, "I plead with the stallholder for a favour")
    assert any(e["kind"] == "relate" and e["payload"]["axis"] == "respect" and e["payload"]["delta"] < 0 for e in evs)
    assert len(g.state["open_items"]) == before


def test_a_regular_gets_a_better_price_that_cites_the_custom_and_never_below_one(g, monkeypatch):
    seller = _to_market(g)
    evs, _ = play(g, "buy bread from the stallholder")
    custom = next(e for e in evs if e["kind"] == "relate" and e["payload"]["a"] == seller and e["payload"]["axis"] == "trust")
    first = next(e for e in evs if e["kind"] == "transfer" and e["payload"]["from"] == g.pc)
    assert custom["causes"] == [code_of(g, first["seq"])]                            # the custom cites the purchase
    from runtime.world import price
    asking = price(g.state["entities"][seller], "herb")
    evs, _ = play(g, "buy herb from the stallholder")
    pay = next(e for e in evs if e["kind"] == "transfer" and e["payload"]["from"] == g.pc)
    assert pay["payload"]["qty"] == max(1, asking - 1) and code_of(g, custom["seq"]) in pay["causes"]


def test_a_good_turn_owed_is_done_later_never_in_the_same_breath(g, monkeypatch):
    """The favour's follow-through, read from canon (autonomy.follow_through): nothing while the promise is fresh; a hand-over
    and a kept promise once an hour has gone by and the person is with the PC; never twice."""
    seller = _to_market(g)
    dice(monkeypatch, 6, 6)
    evs, _ = play(g, "I plead with the stallholder for a favour")
    oi = next(e for e in evs if e["kind"] == "promise")["payload"]["id"]
    assert not any(e["kind"] == "fulfil" for e in evs)
    st = g.state
    assert AUT.follow_through(st, g.region, g.pc, st["clock"] + 5, g.seed) == [] or \
        all(e["kind"] != "fulfil" for e in AUT.follow_through(st, g.region, g.pc, st["clock"] + 5, g.seed))
    later = AUT.follow_through(st, g.region, g.pc, st["clock"] + 61, g.seed)
    kept = [e for e in later if e["kind"] == "fulfil"]
    assert kept and kept[0]["payload"]["item_id"] == oi
    give = next(e for e in later if e["kind"] == "transfer")
    assert give["payload"]["from"] == seller and give["payload"]["to"] == g.pc


# ---------------------------------------------------------------- relationships

def test_help_is_paid_or_owed_and_bad_help_costs_respect(g, monkeypatch):
    keeper = next(p["id"] for p in g.world().present() if p.get("role") == "innkeeper")
    purse = g.state["entities"][keeper]["inventory"].get("copper", 0)
    dice(monkeypatch, 6, 6)
    evs, sc = play(g, "I help the innkeeper with the day's work")
    if purse >= OUTC.OC["wage"]["min_purse"]:
        wage = next(e for e in evs if e["kind"] == "transfer" and e["payload"]["from"] == keeper)
        assert wage["payload"] == {"itype": "copper", "qty": OUTC.OC["wage"]["success"], "from": keeper, "to": g.pc, "for": "work",
                                    "method": "wage"}
    else:
        assert next(e for e in evs if e["kind"] == "promise")["payload"]["holder"] == keeper
    dice(monkeypatch, 1, 1)
    evs, _ = play(g, "I help the innkeeper with the day's work")
    assert any(e["kind"] == "relate" and e["payload"]["axis"] == "respect" and e["payload"]["delta"] == -1 for e in evs)


def test_bonds_show_in_how_people_act_kindness_once_a_day_and_grudges_talk(g, monkeypatch):
    """Read side over canon: someone fond of the PC presses something on them at most once a day; someone with a grudge
    talks the PC down (a claim that travels); a person with neither does nothing (negative control). The bond also shows
    in the engine's facts when they act ("...; the innkeeper has grown fond by now")."""
    keeper = next(p["id"] for p in g.world().present() if p.get("role") == "innkeeper")
    play(g, "give 2 copper to the innkeeper")                                      # a gift: affection
    st = dict(g.state, entities=dict(g.state["entities"]))
    st["entities"][keeper] = dict(st["entities"][keeper], inventory=dict(st["entities"][keeper].get("inventory") or {}, bread=2))
    assert not [e for d in range(st["clock"] // 1440, st["clock"] // 1440 + 12)    # one kindness is not yet a bond (D9: sustained)
                for e in AUT.follow_through(dict(st, clock=d * 1440 + 700), g.region, g.pc, d * 1440 + 700, g.seed) if e["kind"] in ("transfer", "tell")]
    play(g, "wait until morning")
    play(g, "give 2 copper to the innkeeper")                                      # a second day's kindness
    assert g.state["relationships"][f"{keeper}|{g.pc}"]["affection"] >= 2 and AUT.earned(g.state, keeper, g.pc, "affection") >= 2
    st, out = dict(g.state, entities=dict(g.state["entities"])), []
    st["entities"][keeper] = dict(st["entities"][keeper], inventory=dict(st["entities"][keeper].get("inventory") or {}, bread=2))  # something to give
    for day in range(st["clock"] // 1440, st["clock"] // 1440 + 6):
        t1 = day * 1440 + 700
        out = [e for e in AUT.follow_through(dict(st, clock=t1), g.region, g.pc, t1, g.seed) if e["kind"] == "transfer"]
        if out:
            break
    assert out and out[0]["payload"]["from"] == keeper and out[0]["summary"] == f"{st['entities'][keeper]['name']} presses something on the PC"
    dice(monkeypatch, 6, 6)
    _, sc = play(g, "I help the innkeeper with the day's work")
    assert "has grown fond by now" in facts(sc)
    cold = dict(g.state, relationships=dict(g.state["relationships"]))
    played = g.state["relationships"][f"{keeper}|{g.pc}"]["reasons"]["affection"][0]      # a deed of play to stand as the grudge's cause
    cold["relationships"][f"{keeper}|{g.pc}"] = dict(cold["relationships"][f"{keeper}|{g.pc}"], affection=0, resentment=3,
                                                     reasons={"resentment": [played]})
    talk = []
    for day in range(cold["clock"] // 1440, cold["clock"] // 1440 + 12):
        t1 = day * 1440 + 700
        talk = [e for e in AUT.follow_through(dict(cold, clock=t1), g.region, g.pc, t1, g.seed) if e["kind"] == "claim"]
        if talk:
            break
    assert talk and talk[0]["payload"]["about"] == g.pc and talk[0]["payload"]["sensitivity"] == "local"
    plain = dict(cold, relationships=dict(cold["relationships"]))
    plain["relationships"][f"{keeper}|{g.pc}"] = dict(plain["relationships"][f"{keeper}|{g.pc}"], affection=0, resentment=0)
    assert not any(AUT.follow_through(dict(plain, clock=d * 1440 + 700), g.region, g.pc, d * 1440 + 700, g.seed)
                   for d in range(plain["clock"] // 1440, plain["clock"] // 1440 + 12))


# ---------------------------------------------------------------- the place shows what play added; experience

def test_place_lists_finds_only_once_known_and_built_things_for_anyone(g, monkeypatch):
    g = stocked(rope=1)                                                              # building needs a held good (rules/recipes.json verbs.build)
    inn = g.state["entities"][g.pc]["loc"]
    assert PL.discovered(g.state, inn) == []
    dice(monkeypatch, 6, 6)
    play(g, "I search behind the stacked sacks")
    play(g, "I build a small cairn of stones as a marker")
    shown = PL.discovered(g.state, inn)
    assert any("hearthstone" in x for x in shown) and any(x.startswith("a small cairn") and "your own work" in x for x in shown)
    assert all(x in PL.fixtures(g.seed, g.region, g.state, inn) for x in shown)


def test_experience_outcome_words_are_plain_varied_and_never_fail_the_narration(g, monkeypatch):
    """Played lines across the categories: every turn is narrated (no outcome's words trip a validator), the plain words
    read as English second person (no "you keeps"), and finds differ from place to place rather than one stock line."""
    rolls = itertools.cycle([[6, 6], [5, 4], [1, 2], [6, 3], [3, 3]])
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: next(rolls))
    lines = ["I search behind the stacked sacks", "I climb up to the roof for a better view", "I carve a spoon from a bit of driftwood",
             "I help the innkeeper with the day's work", "I sing a song for the innkeeper", "I search the floor along the far wall",
             "I run away", "I search behind the stacked sacks", "I listen in on the innkeeper", "I mend a torn strap with some cord"]
    # AG1 grounds "the people by the fire" as people not here (so talk; reported to AG1). This test is about outcome words, so
    # the eavesdropping names the person here, which AG1 grounds as a deed.
    texts, finds = [], []
    for line in lines * 2:
        evs, sc = play(g, line)
        texts += [b.get("plain", "") for b in sc["meta"]["contract"]["beats"]]
        finds += [e["payload"]["statement"].split(": ", 1)[1] for e in evs if e["kind"] == "claim" and str(e["payload"].get("kind")).startswith("feature_")]
    bad = [t for t in texts if re.search(r"\byou (?:keeps|takes|gets|goes|stumbles|comes|makes|finds|is)\b|\byour to\b", t)]
    assert not bad, bad[:3]
    # every find is its own line, never a stock repeat; how many there are depends on the dice cycle and on which lines AG1
    # routes as deeds (it changed with AG1 merged: 3 here), so the count floor is 3, the property is that none repeats
    assert len(finds) >= 3 and len(set(finds)) == len(finds), finds


def test_bond_clauses_never_name_the_pc_and_finds_differ_by_kind_of_place():
    """Experience: a bond clause is its own predicate and never says "the PC" (read as the PC acting); every kind of
    place has its own finds, not one stock line."""
    assert all("PC" not in v and "you" not in v.split() for v in OUTC.BOND_PHRASES.values())
    texts = [OUTC.OC["features"][k]["hide"] for k in OUTC.OC["features"] if not k.startswith("_") and "hide" in OUTC.OC["features"][k]]
    assert len(set(texts)) == len(texts) >= 10


def test_persuasion_and_search_lines_reach_the_referee_and_their_controls_stay_words(g, monkeypatch):
    """AG3 x AG1 (merged tree): a persuade-family verb done with someone here ("I haggle with the stallholder over the
    price", "I plead with the stallholder for a favour") and a search of a place here for "anything" are deeds the referee
    rolls; the same verbs with nobody here, the listener, or no place here stay words (AG-1 holds)."""
    dice(monkeypatch, 6, 6)
    _to_market(g)
    for line in ("I haggle with the stallholder over the price", "I plead with the stallholder for a favour",
                 "I look for anything hidden under the eaves", "I check under the benches for anything dropped"):
        evs, sc = play(g, line)
        assert sc["meta"]["verb"] == "attempt" and any(e["kind"] == "roll" for e in evs), line
    for line in ("I plead with my brother for a favour", "I haggle with you over the price", "I look for meaning in the stars",
                 "I look for comfort in the bottom of a cup"):
        evs, sc = play(g, line)
        assert sc["meta"]["verb"] != "attempt" and not any(e["kind"] == "roll" for e in evs), line
