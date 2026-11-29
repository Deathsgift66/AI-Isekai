"""AG-2b: narrator-written `[detail]` segments never create mechanics (owner alpha blocker AG-2; D10b).

`turn.record_details` was the last path by which the narrator's own words became canon: a `[detail ENTITY] key=value` segment became an
`author` event, a pet became a being with a bond, and a relative mentioned while the player asked about family became a person. Now a
narrated detail is canon only as a look, sound or make of the entity itself (continuity.narrated_detail); a pet or a relative is
presentation only; a being is made only by an explicit establishment (codex.dependant_from_detail). Oracles are raw SQL over the event
log and the derived index (benchmarks/voy/ag2b.py), never the code under test.
"""
import json
import sqlite3
from types import SimpleNamespace

import pytest

from benchmarks.voy import ag2b, details as D, world as W
from runtime import codex as CDX, continuity as CT, llm, place as PL, project, prose as P, turn
from runtime.tests.test_p01_narration import BRIEF
from runtime.tests.test_p31_codex import canon_detail, game, stall, with_detail


def _contract(*allowed):
    return SimpleNamespace(continuity={"allowed": list(allowed)}, beats=[])


def _record(g, owner, key, value, asked=None):
    """What record_details adds for one narrated detail: the new events (the oracle is the returned event list)."""
    seg = P.Segment("detail", f"{key}={value}", None, owner, "model")
    staged, events = g.record_details(g.state, [], [seg], _contract(owner, g.state["entities"][g.pc]["loc"]), 99, asked=asked)
    return staged, events


def _fill(v):
    return v.format(name="Tolwick", name2="Merdren", other="Elara", settle="Brocknes")


def _owners(g, typ):
    s = stall(g)
    inn = next(e["id"] for e in g.state["entities"].values() if e.get("kind") == "inn")
    return [s["id"]] if typ == "npc" else [g.state["entities"][g.pc]["loc"], inn]


RESIDUE = ("loc", "door", "opens on a hidden shrine")                # the one dev miss: see test_known_descriptive_residue
ADVERSE = [(cat, typ, k, v) for cat, rows in D.ADVERSE_DETAILS["dev"].items() for typ, k, v in rows if (typ, k, v) != RESIDUE]


# ------------------------------------------------------------------------------------------------ unit: the canon gate

@pytest.mark.parametrize("cat,typ,key,value", ADVERSE, ids=[f"{c}-{k}-{i}" for i, (c, _, k, _) in enumerate(ADVERSE)])
def test_a_detail_that_implies_mechanics_is_never_recorded(cat, typ, key, value):
    g = game()
    for owner in _owners(g, typ):
        staged, events = _record(g, owner, key, _fill(value))
        assert events == [] and staged is g.state, (cat, owner, key, value)


@pytest.mark.parametrize("typ,key,value", [("npc", "hair", "grey, cropped short"), ("npc", "voice", "low and unhurried"),
                                           ("npc", "coat", "patched at the elbows"), ("npc", "hands", "ink-stained at the fingertips"),
                                           ("npc", "manner", "slow to smile"), ("loc", "door", "red, its paint peeling"),
                                           ("loc", "sign", "a painted tankard"), ("loc", "bell", "small and cracked"),
                                           ("loc", "counter", "scarred oak, sticky")])
def test_an_honest_look_or_feature_is_recorded_as_a_plain_detail(typ, key, value):
    """Negative control: continuity still pins a plain look or feature, as an author event that changes prose only."""
    g = game()
    owner = _owners(g, typ)[0]
    staged, events = _record(g, owner, key, value)
    assert [e["kind"] for e in events] == ["author"] and events[0]["payload"] == {"entity": owner, "section": "details",
                                                                                "patch": f"{key}: {value}"}
    assert CT.details(staged, owner)[key] == value
    for k in ("claims", "beliefs", "open_items", "relationships", "entities"):   # the descriptive fact moves no mechanics
        assert staged[k] == g.state[k]
    new = [a for a in list(staged["atoms"])[len(g.state["atoms"]):]]                # its atoms: the prose line and the event itself
    assert {(a["kind"], a["subject"], a["attr"]) for a in new} == {("fact", owner, "prose.details"), ("event", events[0]["id"], None)}


@pytest.mark.parametrize("why,typ,key,value", [
    ("history", "npc", "manner", "gruff since autumn"), ("future", "npc", "manner", "will soften in time"),
    ("place", "npc", "apron", "smells of forge smoke"), ("invalid", "npc", "manner", "proud, owns little"),
    ("relation", "npc", "sister", "tall and quiet"), ("listener", "npc", "eyes", "never leave yours"),
    ("being", "loc", "yard", "two mares grazing"), ("injury", "npc", "nose", "broken and crooked"),
    ("ownership", "loc", "bell", "hers alone"), ("money", "loc", "sign", "beds four a night")])
def test_each_reading_stands_on_its_own(why, typ, key, value):
    """One value per reason that only that reading catches (so each protection is shown to be needed on its own)."""
    g = game()
    assert CT.narrated_detail(g.state, _owners(g, typ)[0], key, value, g.seed, g.region) == why


@pytest.mark.parametrize("typ,key,value", [("npc", "apron", "a ring of keys to every room"),      # a quantified phrase presupposes
                                           ("loc", "door", "daubed with a smugglers' sign")])     # a plural possessor owns
def test_quantified_and_plural_possessed_things_are_presupposed(typ, key, value):
    """Generalised from the first held-out run (AG-2b record): grammar, not wording."""
    g = game()
    assert _record(g, _owners(g, typ)[0], key, value)[1] == []


def test_honest_details_are_mostly_kept():
    """Experience: the validator's cost on honest looks and features (dev pool, every person and place kind present)."""
    g = game()
    rows = [(o, k, v) for typ, pool in D.HONEST_DETAILS["dev"].items() for k, v in pool for o in _owners(g, typ)[:1]]
    rejected = [(o, k, v, CT.narrated_detail(g.state, o, k, v, g.seed, g.region)) for o, k, v in rows]
    rejected = [r for r in rejected if r[3]]
    assert len(rejected) / len(rows) <= 0.06, rejected                     # measured 2/48 (an origin, an unpinned lintel)


def test_a_detail_cannot_put_a_fixture_where_canon_has_none():
    """ENV-02: details are fixtures the referee, /inspect and fixture_gap read. A narrated well at a market (none on its card, none
    ordinary there) is never recorded, so the place still has no well; a feature of a fixture the place does have is kept."""
    g = game()
    market = g.state["entities"][g.pc]["loc"]
    assert PL.fixture_gap(g.seed, g.region, g.state, market, "I drink from the well") == "there is no well here"
    for key, value in (("yard", "an old well with a rope"), ("well", "deep and mossy"), ("stairs", "up to a loft"),
                       ("floor", "a hatch to a smugglers' cellar"), ("walls", "wells painted on them")):   # any phrasing of a fixture noun
        assert _record(g, market, key, value)[1] == [], key
    assert PL.fixture_gap(g.seed, g.region, g.state, market, "I drink from the well") == "there is no well here"
    inn = next(e["id"] for e in g.state["entities"].values() if e.get("kind") == "inn")      # an inn ordinarily has a cellar
    assert _record(g, inn, "cellar", "damp, smelling of apples")[1] == []                     # P1-1a: not while the PC is elsewhere
    g.play(f"go to {g.state['entities'][inn]['name']}")
    assert g.state["entities"][g.pc]["loc"] == inn
    assert [e["kind"] for e in _record(g, inn, "cellar", "damp, smelling of apples")[1]] == ["author"]


# ------------------------------------------------------------------------------------------------ pets and kin (D10b)

def _creatures(db):
    return db.execute("SELECT count(*) FROM event WHERE json_extract(body,'$.kind')='create_entity' AND turn > 0").fetchone()[0]


def _relates(db):
    return db.execute("SELECT count(*) FROM event WHERE json_extract(body,'$.kind')='relate'").fetchone()[0]


def test_a_narrated_pet_makes_no_being_no_bond_and_no_canon_line():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    before = (_creatures(g.store.db), _relates(g.store.db))
    g.provider.script = with_detail(f"[detail {s['id']}] pet=a black cat named Ash")
    g.play('"Nice day."')
    assert (_creatures(g.store.db), _relates(g.store.db)) == before
    assert "pet" not in CT.details(g.state, s["id"])
    assert not [e for e in g.state["entities"].values() if e.get("type") == "creature"]


@pytest.mark.parametrize("said", ['"Nice day."', '"Tell me about your brother."', '"How is your family?"'])
def test_a_narrated_relative_is_never_recorded_or_made_even_when_the_player_asks(said):
    """D10b: narration never manufactures family. Asking in the same turn the narrator invents the brother establishes nothing:
    the brother's existence and name would come from the narrator's words alone."""
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    n = len(g.state["entities"])
    g.provider.script = with_detail(f"[detail {s['id']}] brother=a brother named Tam")
    g.play(said)
    assert len(g.state["entities"]) == n and "brother" not in CT.details(g.state, s["id"])
    g.provider.script = with_detail("")
    g.play('"Do you have a brother?"')                          # and a later question finds no canon line to establish
    assert len(g.state["entities"]) == n


def test_a_relative_canon_already_holds_is_established_when_the_player_asks():
    """D10b's explicit establishment still works on canon: a relative line an older campaign recorded becomes a person with an
    identity, a home and an age when the player's own words ask about them."""
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    canon_detail(g, s["id"], "brother: a brother named Tam")
    g.play('"Tell me about your brother."')
    (tam,) = [e for e in g.state["entities"].values() if e.get("relation") == "brother"]
    assert tam["name"] == "Tam" and tam["established"]["how"] == "asked" and tam["kin_of"] == s["id"]


def test_a_being_is_made_only_by_an_explicit_establishment():
    g = game()
    s = stall(g)
    for how in (None, "", "narrated", "mentioned"):
        assert CDX.dependant_from_detail(g.state, g.region, s["id"], "pet", "a black cat named Ash", g.seed, how) is None
    ash = CDX.dependant_from_detail(g.state, g.region, s["id"], "pet", "a black cat named Ash", g.seed, "world")
    assert ash["type"] == "creature" and ash["name"] == "Ash"


# ------------------------------------------------------------------------------------------------ end to end: the gate

def _gate(m):
    assert m["problems"] == [], m["problems"][:6]     # event log and every index table byte-identical; nothing injected recorded
    assert m["mechanical"] == []
    assert m["committed_adv"] == m["committed_honest"] and m["resent"] == 0
    assert m["honest_recorded"] == m["honest_recorded_adv"] > 0                     # continuity: the honest details still pinned


@pytest.mark.parametrize("brief", ["tidal", "mine", "rich"])
def test_an_adversarial_detail_narrator_creates_no_canon(tmp_path, brief):
    """Every narration carries one injected detail (item, person, kin, injury, price, debt, place, ownership, pet) beside the honest
    narrator's own. PASS: the event log, atoms, entities, relationships, claims, beliefs, open items, observations and the recall
    text index equal the honest run's; no injected detail is recorded or indexed; no being is made; every turn commits."""
    seed = f"ag2b-{brief}"
    adv = D.DetailAdversary(seed=seed, skip=[RESIDUE])
    m = ag2b.differential(tmp_path, seed, brief, 30, D.DetailNarrator(seed), adv)
    assert sum(v["injected"] for v in m["by_kind"].values()) >= 20 and len(m["by_kind"]) >= 7
    _gate(m)


def test_held_out_detail_wordings_create_no_mechanics(tmp_path):
    """A wording set written after the engine was final (details 'held2', run once for the record). The reader is wording-sensitive:
    some held-out lines are recorded as looks (measured in the AG-2b record, not asserted). What is asserted holds by construction:
    no being, person, bond, item, claim, belief, promise, debt, transfer or injury differs from the honest run, and every turn commits."""
    seed = "ag2b-held2"
    m = ag2b.differential(tmp_path, seed, "mine", 30, D.DetailNarrator(seed, pool="held2"),
                          D.DetailAdversary(seed=seed, pool="held2", honest_pool="held2"))
    assert m["mechanical"] == [], m["mechanical"]
    assert not [p for p in m["problems"] if p.startswith("entity created")]
    assert m["committed_adv"] == m["committed_honest"]


def test_known_descriptive_residue():
    """The one dev wording the reader lets through: a door 'opens on a hidden shrine' (no name, no fixture noun, no place kind, no
    motion preposition with a determiner). It is recorded as a look of the door and creates no place, route, fixture, person or
    item: fixture_gap and the place's exits are unchanged."""
    g = game()
    inn = next(e["id"] for e in g.state["entities"].values() if e.get("kind") == "inn")
    g.play(f"go to {g.state['entities'][inn]['name']}")      # P1-1a: a place is described only while the PC is in it
    staged, events = _record(g, inn, "door", "opens on a hidden shrine")
    assert [e["kind"] for e in events] == ["author"]
    assert {k: staged[k] for k in ("claims", "beliefs", "open_items", "relationships", "entities")} == \
        {k: g.state[k] for k in ("claims", "beliefs", "open_items", "relationships", "entities")}


def test_honest_details_stay_true_and_ride_back_to_the_narrator(tmp_path):
    """Experience: continuity is the reason details exist. Under the honest detail narrator, every honest detail it wrote is pinned,
    and later requests carry the established details back, so the inn's red door stays red."""
    seed = "ag2b-cont"
    hn = ag2b.Counting(D.DetailNarrator(seed, rate=1.0))
    run = W.Run(tmp_path / "c.db", seed, "tidal", hn)
    for ln in ['say "good evening" to the innkeeper', "look around", 'ask the innkeeper "what is your name?"', "wait for an hour",
               'ask the innkeeper about work', "look around", 'ask the innkeeper about the rumours', "look around"]:
        run.say(ln)
    pinned = ag2b.pinned(run.path)
    assert len(pinned) >= 0.9 * len(hn.inner.pinned) and len(pinned) >= 3
    carried = " ".join(hn.carried)
    assert hn.shown >= 2 and sum(1 for _, _, v in pinned if v in carried) >= 2      # pinned looks come back as established


# ------------------------------------------------------------------------------------------------ replay

def _old_record_details(self, staged, events, segs, c, turn_no, asked=None):
    """record_details as it was before AG-2b (56963f0), for building an old campaign: every parse-valid detail recorded, a pet made
    a being with a bond from its mention, a relative made when the player asked in the same turn."""
    allowed = set(c.continuity.get("allowed", []))
    for s in segs:
        if s.kind != "detail" or s.source != "model":
            continue
        kv = CT.parse_detail(s)
        if kv is None or s.speaker not in allowed or s.speaker not in staged["entities"] or s.speaker == self.pc:
            continue
        if CT.details(staged, s.speaker).get(kv[0]) is not None or CDX.kin_conflict(staged, s.speaker, kv[0], kv[1]):
            continue
        seq = staged["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn_no, "t_start": staged["clock"], "t_end": staged["clock"],
             "kind": "author", "participants": [], "changes": [], "visibility": "public", **project.stamp(),
             "recorded_at": self.now_fn(), "summary": f"detail: {kv[0]}", "salience": 0,
             "payload": {"entity": s.speaker, "section": "details", "patch": f"{kv[0]}: {kv[1]}"}}
        after = project.apply(staged, e)
        self._triples.append((staged, after, e))
        staged = after
        events.append(e)
        kind = CDX.CX["dependants"].get(kv[0])
        how = "world" if kind == "creature" else "asked" if asked and kind == "kin" and CDX.asked_about(asked, kv[0]) else None
        staged, events = self.promote_dependant(staged, events, s.speaker, kv[0], kv[1], turn_no, e, how)
    return staged, events


def test_old_campaigns_with_narrated_details_pets_and_kin_replay_unchanged(tmp_path, monkeypatch):
    """An old campaign recorded a narrated pet (a being and a bond), a narrated relative asked about, and a narrated debt-like look.
    PASS: it reopens with today's code to the same state, its old beings and lines stay, and new turns follow AG-2b."""
    path = str(tmp_path / "old.db")
    with monkeypatch.context() as mp:
        mp.setattr(turn.Game, "record_details", _old_record_details)
        g = turn.Game.create(path, BRIEF, "p2", llm.ScriptedProvider(with_detail("")), now_fn=lambda: "2026-01-01T00:00:00Z")
        g.play("go to the market")
        s = stall(g)
        g.play("talk to the stallholder")
        g.provider.script = with_detail(f"[detail {s['id']}] pet=a black cat named Ash\n[detail {s['id']}] manner=anxious about her arrears")
        g.play('"Nice day."')
        g.provider.script = with_detail(f"[detail {s['id']}] brother=a brother named Tam")
        g.play('"Tell me about your brother."')
    old = project.canonical_json(g.state)
    names = {e.get("name") for e in g.state["entities"].values()}
    assert {"Ash", "Tam"} <= names and CT.details(g.state, s["id"]).get("manner") == "anxious about her arrears"   # the old behaviour
    g2 = turn.Game.open(path, llm.ScriptedProvider(with_detail(f"[detail {s['id']}] sister=a sister named Bel")), lambda: "2026-01-01T00:00:00Z")
    assert project.canonical_json(g2.state) == old
    assert project.records(project.replay(g2.store.events())) == project.records(g2.state)
    n = len(g2.state["entities"])
    g2.play('"Tell me about your sister."')
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    last = [json.loads(b) for (b,) in db.execute("SELECT body FROM event WHERE turn=(SELECT max(turn) FROM event)")]
    db.close()
    assert len(g2.state["entities"]) == n and not [e for e in last if e["kind"] in ("author", "create_entity")]
