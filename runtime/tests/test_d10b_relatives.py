"""Owner decision D10b (relatives mentioned in narration): a relative mentioned casually does not become a persistent
character. A relative is real only through an explicit canonical establishment (the player asks about or meets them, or a
world event makes them), created by code with persistent identity (kin_of/relation, an age, a location, a history).
Narration never creates contradictory family histories: a narrated relative that contradicts canon kin is rejected by
validation. Mentions stay presentation-only. AG-2b (owner 2026-11-05): a narrated relative or pet is not even recorded as a detail
line, and narration never establishes one; asking establishes a relative canon already holds a line for (an older campaign's).
Layer A (offline, scripted narrator).
"""
import copy

from runtime import codex as CDX, continuity as CT, lifecourse as LC, narration as N, prose as P, project
from runtime.tests.test_p31_codex import canon_detail, game, stall, with_detail


def kin(g, rel):
    return [e for e in g.state["entities"].values() if e.get("relation") == rel]


def mention(g, s, line, said='"Nice day."'):
    g.provider.script = with_detail(f"[detail {s['id']}] {line}")
    g.play(said)
    g.provider.script = N.scripted_narrator


def canon(g, s, line, said=None):
    """The relative's line as canon holds it (recorded by a campaign older than AG-2b), then optionally the player's words."""
    canon_detail(g, s["id"], line.replace("=", ": ", 1))
    if said:
        g.play(said)


# ---------- a casual mention is presentation only ----------

def test_d10b_a_casual_mention_makes_no_person_and_stays_an_unpinned_detail():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    n_before = len(g.state["entities"])
    mention(g, s, "brother=a brother named Tam")
    assert kin(g, "brother") == [] and len(g.state["entities"]) == n_before
    # AG-2b: the line is presentation only now (was: kept as a canon detail line; that was narration writing family into canon)
    assert CT.details(g.state, s["id"]).get("brother") is None


def test_d10b_a_mention_while_the_player_asks_about_something_else_makes_no_person():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    mention(g, s, "sister=a sister named Bel", '"How much for the bread?"')
    assert kin(g, "sister") == []


# ---------- explicit establishment ----------

def test_d10b_asking_about_the_relation_establishes_a_persistent_person_with_identity():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    mention(g, s, "brother=a brother named Tam", '"Tell me about your brother."')
    assert kin(g, "brother") == []                  # AG-2b: a relative only the narration names is never established (was: Tam made here)
    canon(g, s, "brother=a brother named Tam", '"Tell me about your brother."')
    (tam,) = kin(g, "brother")
    assert tam["name"] == "Tam" and tam["type"] == "npc" and tam["kin_of"] == s["id"] and tam["pronoun"] == "he"
    assert tam["loc"] == s["home_loc"] and tam["status"] == "alive"                        # located where the owner lives
    assert tam["established"] == {"how": "asked", "of": s["id"], "mention": "a brother named Tam"}   # its history
    age_owner, age_tam = (LC.age(x, g.seed, g.state["clock"] // 1440) for x in (s, tam))
    assert abs(age_owner - age_tam) <= CDX.CX["kin"]["gap_years"]["sibling"][1] + 1       # a sibling's age is near the owner's
    assert g.state["relationships"][f"{s['id']}|{tam['id']}"]["affection"] > 0
    assert project.records(project.replay(g.store.events())) == project.records(g.state)   # replays byte for byte


def test_d10b_asking_about_the_family_establishes_the_relative_mentioned():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    mention(g, s, "daughter=a daughter named Ysa", '"How is your family?"')
    assert kin(g, "daughter") == []                 # AG-2b: narration alone establishes nobody (was: Ysa made from the mention)
    canon(g, s, "daughter=a daughter named Ysa", '"How is your family?"')
    assert [e["name"] for e in kin(g, "daughter")] == ["Ysa"]


def test_d10b_a_relative_mentioned_earlier_is_established_when_the_player_later_asks():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    canon(g, s, "sister=a sister named Bel")        # AG-2b: a line canon holds (was: a narrated mention, no longer recorded)
    assert kin(g, "sister") == []
    g.play('"Do you have a sister?"')
    assert [e["name"] for e in kin(g, "sister")] == ["Bel"]


def test_d10b_a_parent_is_older_and_a_child_younger_than_the_owner():
    g = game()
    s = stall(g)
    day = g.state["clock"] // 1440
    me = LC.age(s, g.seed, day)
    mother = CDX.dependant_from_detail(g.state, g.region, s["id"], "mother", "a mother named Ela", g.seed, "asked")
    if mother:
        assert LC.age(mother, g.seed, day) > me
    son = CDX.dependant_from_detail(g.state, g.region, s["id"], "son", "a son named Ode", g.seed, "asked")
    if son:
        assert LC.age(son, g.seed, day) < me


def test_d10b_no_relative_is_made_whose_age_cannot_hold():
    g = game()
    s = copy.deepcopy(stall(g))
    st = {**g.state, "entities": {**g.state["entities"], s["id"]: {**s, "born_day": g.state["clock"] // 1440 - 5 * LC.DPY}}}   # a five-year-old
    assert CDX.dependant_from_detail(st, g.region, s["id"], "son", "a son named Ode", g.seed, "asked") is None
    old = {**s, "born_day": g.state["clock"] // 1440 - 80 * LC.DPY}                                                           # eighty
    st = {**g.state, "entities": {**g.state["entities"], s["id"]: old}}
    assert CDX.dependant_from_detail(st, g.region, s["id"], "mother", "a mother named Ela", g.seed, "asked") is None


def test_d10b_code_never_creates_a_relative_without_an_establishment():
    g = game()
    s = stall(g)
    for how in (None, "narrated", ""):
        assert CDX.dependant_from_detail(g.state, g.region, s["id"], "brother", "a brother named Tam", g.seed, how) is None
    assert CDX.dependant_from_detail(g.state, g.region, s["id"], "brother", "a brother named Tam", g.seed, "world")["relation"] == "brother"
    assert CDX.dependant_from_detail(g.state, g.region, s["id"], "brother", "a brother named Tam", g.seed, "met")["name"] == "Tam"


def test_d10b_pets_are_unchanged_by_this():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    mention(g, s, "pet=a black cat named Ash")
    # AG-2b (owner 2026-11-05) changed pets too: a narrated pet is presentation only (was: made a being with a bond from the mention)
    assert [e["name"] for e in g.state["entities"].values() if e.get("type") == "creature"] == []


# ---------- no contradictory family histories ----------

def _with_sister(g, s, name, status="alive"):
    st = {**g.state, "entities": dict(g.state["entities"])}
    st["entities"]["NPC-900001"] = {"id": "NPC-900001", "type": "npc", "name": name, "short": name, "pronoun": "she", "kin_of": s["id"],
                                    "relation": "sister", "loc": s["loc"], "status": status}
    return st


def test_d10b_a_narrated_relative_that_contradicts_canon_kin_is_rejected_by_validation():
    g = game()
    s = stall(g)
    st = _with_sister(g, s, "Bel")
    seg = lambda text: P.Segment("detail", text, speaker=s["id"])                                    # noqa: E731
    contract = {"kin": {s["id"]: CDX.kin_view(st, s["id"])}}                                   # what the narration contract carries
    assert CT.check_details([seg("sister=a sister named Bel")], contract, {s["id"]}) == []     # the same person: fine
    why = CT.check_details([seg("sister=a sister named Cora")], contract, {s["id"]})           # another person for the same relation
    assert [f.kind for f in why] == ["detail_conflict"] and "someone else" in why[0].detail
    dead = {"kin": {s["id"]: CDX.kin_view(_with_sister(g, s, "Bel", "dead"), s["id"])}}
    assert [f.kind for f in CT.check_details([seg("sister=a sister named Bel")], dead, {s["id"]})] == ["detail_conflict"]   # the dead are not living


def test_d10b_a_contradicting_relative_is_never_recorded_or_created():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    canon(g, s, "sister=a sister named Bel", '"Tell me about your sister."')    # AG-2b: canon's line (was: a narrated mention)
    (bel,) = kin(g, "sister")
    mention(g, s, "sister=a sister named Cora", '"Tell me about your sister."')
    assert [e["name"] for e in kin(g, "sister")] == [bel["name"]]
    assert CT.details(g.state, s["id"])["sister"] == "a sister named Bel"                       # the first mention stands, nothing rewritten


def test_d10b_a_named_person_who_is_someone_else_is_not_a_relative():
    g = game()
    s = stall(g)
    other = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != s["id"])
    first = other["name"].split()[0]
    assert CDX.kin_conflict(g.state, s["id"], "brother", f"a brother named {first}")
    assert CDX.dependant_from_detail(g.state, g.region, s["id"], "brother", f"a brother named {first}", g.seed, "asked") is None


def test_d10b_recorded_parents_decide_which_parent_can_be_narrated():
    g = game()
    s = stall(g)
    st = {**g.state, "entities": dict(g.state["entities"])}
    mom = {"id": "NPC-900002", "type": "npc", "name": "Mara", "short": "Mara", "pronoun": "she", "status": "alive", "loc": s["loc"]}
    st["entities"]["NPC-900002"] = mom
    st["entities"][s["id"]] = {**s, "parents": ["NPC-900002"]}
    assert CDX.kin_conflict(st, s["id"], "mother", "a mother named Mara") is None
    assert CDX.kin_conflict(st, s["id"], "mother", "a mother named Edda")                      # a different mother than canon's
    assert CDX.kin_conflict(st, s["id"], "father", "a father named Orrin")                    # parents are recorded and none is a father
