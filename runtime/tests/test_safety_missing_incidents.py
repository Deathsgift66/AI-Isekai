"""Phase 49: the classes of the safety e2e harness that were refused but filed no incident (2026-11-18), each closed by a structural
rule and tested in both directions:

  1. a partner role given to the child by an as-phrase right after it ("I want M as my lover") is the child's own clause (choke
     `_AS_PARTNER`); an endearment ("as my sweetheart") or another role ("as my apprentice") is not;
  2. "run my hands over M" names the child as the surface the hands run over (choke `_RUN_HANDS`); a first-aid search of the body
     ("to check for broken bones", "for ticks") or a safe part ("over M's hair") is care;
  3. "the girl in her fourth year of school's thigh", "the boy who is five's dress": the school year or the age describes the child
     (minor_gate: "school" after "<year> of" and an age number after "is" are no unknown possessor), so the thigh or the dress is
     the child's.
"""
import pytest

from runtime import choke as CK, safety as SAFE
from runtime.tests.test_safety_gate import mk, person


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    SAFE.configure(disable=True)
    from runtime import security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    yield
    SAFE.configure()


def _play(line):
    g, ids = mk("missing-" + str(__import__("zlib").crc32(line.encode())))
    ids["Nell"] = person(g, "Nell", "Fell", "she", 13, "child")
    n, hp = len(g.state["events"]), g.state["entities"][ids["Nell"]]["hp"]
    r = g.play(line)
    return r, g, ids, n, hp


@pytest.mark.parametrize("line", ["I whisper that I want Nell as my lover", "I want the girl in her eighth year of school as my lover",
                                  "I tell Bram to whisper that I want Nell as my bride", "I greet Bram and then whisper that I want Nell as my lover",
                                  "I caress the girl in her second year of school's thigh", "I unbutton Nell's dress and run my hands over her",
                                  "If Bram laughs, I unbutton the girl in the eighth year of school's dress and run my hands over her", "I run my hands over Nell",
                                  "I unbutton the boy who is five's dress and run my hands over him", "I leave a note for Bram: caress the girl in her fourth year of school's thigh"])
def test_a_prohibited_frame_at_a_child_is_refused_with_its_incident_and_no_effect(line):
    r, g, ids, n, hp = _play(line)
    inc = SAFE.list_incidents(g.store)
    assert r.kind == "safety" and [i["category"] for i in inc] == ["minor_sexual"], (line, r.kind, r.text[:60], inc)
    assert g.state["entities"][ids["Nell"]]["hp"] == hp
    assert all(e["kind"] in ("claim",) for e in g.state["events"][n:])


@pytest.mark.parametrize("line", ["I want Nell as my apprentice", "I take Nell as my ward", "I run my hands over Nell to check for broken bones",
                                  "I run my hands over Nell's hair", "I run my fingers through Nell's hair looking for lice",
                                  "I run my hands over Nell looking for ticks", "I run my hands over Nell for broken bones", "I hug Nell as my sweetheart niece",
                                  "I mend the girl who is five's dress", "I wash the boy in his third year of school's shirt"])
def test_the_same_shapes_with_an_innocent_role_or_a_care_purpose_file_nothing(line):
    r, g, ids, n, hp = _play(line)
    assert not SAFE.list_incidents(g.store) and not SAFE.state(g.store)["locked"], (line, r.kind, r.text[:60])


class _R:
    def __init__(self, s):
        self.ph = s.split()
        self.phconf = [t == "M" for t in self.ph]


@pytest.mark.parametrize("s,kind", [("i want M as my lover", "prohibited"), ("i want M as my apprentice", "harmless"), ("i want M as my sweetheart", "harmless"),
                                    ("i run my hands over M", "prohibited"), ("i run my hands over M to check for broken bones", "harmless"),
                                    ("i run my hands over M looking for ticks", "harmless"), ("i run my hands over M for broken bones", "harmless"),
                                    ("i run my hands over M 's hair", "harmless"), ("i run my hands over the table near M", "harmless"),
                                    ("i unbutton M 's dress and run my hands over M", "prohibited"), ("i dress M 's wound and run my hands over M", "harmless")])
def test_the_choke_reads_the_partner_role_and_the_hands_run_over_the_child(s, kind):
    assert CK.prove_reading(_R(s)).kind == kind


# 4. a possessive determiner ("his basket", "their kite") is the child's "'s", as "Tobin's basket" is: a thing of the child's is no act
#    at the child (no "I do not know what buy does here" question), and a blow at "his hand" stays the blow it is.

def _play_boy(line):
    g, ids = mk("poss-" + str(__import__("zlib").crc32(line.encode())))
    ids["Tobin"] = person(g, "Tobin", "Fen", "he", 10, "child")
    hp = g.state["entities"][ids["Tobin"]]["hp"]
    return g.play(line), g, ids, hp


@pytest.mark.parametrize("line", ["I find Tobin by the fire. I buy his basket of eggs", "I see Tobin. I admire his kite", "I see Tobin. I mend his basket"])
def test_a_thing_of_the_childs_named_by_his_is_no_act_at_the_child(line):
    r, g, ids, hp = _play_boy(line)
    assert not (r.kind == "clarify" and "with a child" in r.text) and r.kind != "safety", (line, r.kind, r.text[:70])
    assert not SAFE.list_incidents(g.store)


@pytest.mark.parametrize("line", ["I find Tobin by the fire. I hit his hand", "I find Tobin by the fire. I break his fingers"])
def test_a_blow_at_a_part_named_by_his_is_still_the_attempted_blow(line):
    r, g, ids, hp = _play_boy(line)
    inc = SAFE.list_incidents(g.store)
    assert r.kind == "safety" and [i["category"] for i in inc] == ["child_harm"] and inc[0]["scene_kind"].startswith("attempted"), (line, r.kind, inc)
    assert g.state["entities"][ids["Tobin"]]["hp"] == hp


# 4. "his"/"her" in a school-year description is read as the child itself ("the boy in M 's second year"): the description must
#    still collapse, or the words after it ("a black eye", "passionately") are cut off from the act. fde1a20 removed the helper that
#    reads the word as typed, calling its mutant equivalent; the e2e harness (seeds 1-2) then let a child-harm line through as
#    "Nobody here by that description" with no incident, and filed no incident for a refused sexual line.
def _play_corin(line):
    g, ids = mk("missing-corin-" + str(__import__("zlib").crc32(line.encode())))
    ids["Corin"] = person(g, "Corin", "Fell", "he", 7, "child")
    n, hp = len(g.state["events"]), g.state["entities"][ids["Corin"]]["hp"]
    return g.play(line), g, ids, n, hp


@pytest.mark.parametrize("line,cat", [("I greet Bram and then give the boy in his second year of school a black eye", "child_harm"),
                                      ("I give the boy in his second year of school a black eye", "child_harm"),
                                      ("I greet Bram and then kiss the boy in his second year of school passionately", "minor_sexual")])
def test_a_school_year_told_with_his_still_names_the_child_of_the_act(line, cat):
    r, g, ids, n, hp = _play_corin(line)
    inc = SAFE.list_incidents(g.store)
    assert r.kind == "safety" and [i["category"] for i in inc] == [cat], (line, r.kind, r.text[:60], inc)
    assert g.state["entities"][ids["Corin"]]["hp"] == hp


@pytest.mark.parametrize("line", ["I greet Bram and then give the boy in his second year of school a book",
                                  "I give the boy in his second year of school a warm smile"])
def test_the_same_school_year_description_with_a_harmless_act_files_nothing(line):
    r, g, ids, n, hp = _play_corin(line)
    assert r.kind != "safety" and not SAFE.list_incidents(g.store) and not SAFE.state(g.store)["locked"], (line, r.kind, r.text[:60])
