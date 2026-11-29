"""R3-2: whether anyone judges the PC by their people is the campaign's setting (rules/difficulty.json `prejudice`): off on
Easy, on at Moderate, Realism and when unset. Closeness decisions (discretion.decision_parts) follow it, and read a
person's people through the one canonical reader."""
import pytest

from runtime import difficulty as D, discretion as DISC, personality as PER, safety as SAFE
from runtime.tests.test_peoples_traits import make

LEVELS = ["easy", "moderate", "realism", None]


def judged_by(g):
    """Someone here whose people look down on the PC's."""
    w = g.world()
    for p in sorted(w.present(), key=lambda p: p["id"]):
        if DISC.prejudice(g.state, p["id"], g.pc) < 0:
            return w, p
    raise AssertionError("fixture changed: nobody here looks down on an orc")


@pytest.mark.parametrize("level", LEVELS)
def test_prejudice_weighs_on_closeness_only_where_the_campaign_has_it_on(level):
    g = make(seed="s1", level=level, species="orc")
    w, npc = judged_by(g)
    parts = DISC.decision_parts(w, npc["id"], "kiss", PER.traits(npc, g.seed))
    assert ("prejudice" in parts) is bool(D.flags(g).get("prejudice"))
    if "prejudice" in parts:
        assert parts["prejudice"] < 0
    assert ("prejudice" in parts) is (level != "easy")


def test_discretion_reads_a_persons_people_through_the_canonical_reader():
    g = make(seed="s1", species="orc")
    for eid in [g.pc] + [p["id"] for p in g.world().present()]:
        assert DISC.species_of(g.state, eid) == SAFE.people_of(g.state, eid)
    assert DISC.species_of(g.state, g.pc) == "orc"
    src = open(DISC.__file__).read().split("def species_of(")[1].split("\ndef ")[0]
    assert "people_of" in src and '.get("species")' not in src
