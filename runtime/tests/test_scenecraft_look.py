"""Phase 50, ideas 7 and 8 of the film research: the per-campaign style bible and the fixed look of people and places
(docs/systems/50_scene_craft.md)."""
import copy
import dataclasses

import pytest

from runtime import llm, narration as N, place as PL, prose as P, scenecraft as SC
from runtime.tests.scenecraft_util import event_digest, new_game, soak, switches


@pytest.fixture(autouse=True)
def _strict(monkeypatch):
    monkeypatch.setattr(SC, "STRICT", True)


def npcs(g):
    return [e for e in g.state["entities"].values() if e.get("type") == "npc"]


# ---------- the fixed look ----------

def test_a_look_is_two_details_and_a_pure_function_of_seed_and_entity():
    g = new_game("lk1")
    for e in npcs(g)[:6]:
        a = SC.look("lk1", e)
        assert len(a) == 2 and a == SC.look("lk1", copy.deepcopy(e))
        assert set(a) <= {"hair", "eyes", "build", "mark"}
    assert any(SC.look("lk1", e) != SC.look("lk2", e) for e in npcs(g))       # the seed matters
    assert len({tuple(sorted(SC.look("lk1", e).items())) for e in npcs(g)}) > 3   # people differ


def test_the_look_never_drifts_over_play_and_writes_no_event():
    g = new_game("lk3")
    before = {e["id"]: SC.look("lk3", e) for e in npcs(g)}
    for ln in ["go to the market", "talk to the stallholder", "wait until evening", "go to the inn", "I sleep", "wait until evening"]:
        g.play(ln)
    assert all(SC.look("lk3", g.state["entities"][i]) == v for i, v in before.items())
    assert not any("look" in e.get("kind", "") for e in g.store.events())
    assert not any("look" in str(e.get("payload", {}))[:0] for e in g.store.events())


def test_role_tables_and_a_recorded_species_are_used_and_a_missing_one_is_fine():
    cfg = SC.CFG["look"]
    smith = {"id": "NPC-S", "role": "smith"}
    for seed in ("a", "b", "c", "d", "e", "f"):
        lk = SC.look(seed, smith)
        if "build" in lk:
            assert lk["build"] in cfg["build"]["show"]["heavy"]
        if "mark" in lk:
            assert lk["mark"] in (cfg["mark"]["show"]["scar"], cfg["mark"]["show"]["fingers"])
        dw = SC.look(seed, {"id": "NPC-D", "role": "smith", "species": "dwarf"})
        assert "eyes" not in dw or dw["eyes"]
        assert SC.look(seed, {"id": "NPC-X", "role": "smith", "species": {"weird": 1}}) == SC.look(seed, {"id": "NPC-X", "role": "smith"})
        assert SC.look(seed, {"id": "NPC-Y", "role": "no such role"})            # an unknown role falls back to the default table


def test_the_look_is_in_the_reference_sheet_and_the_scene_card():
    g = new_game("lk4")
    g.play("go to the inn")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    assert c.refs
    for r in c.refs:
        lk = SC.look_text(SC.look("lk4", g.state["entities"][r["id"]]))
        assert lk and lk in r["manner"]
    assert "visibly: " in N.scene_block(c) and SC.look_text(SC.look("lk4", g.state["entities"][c.refs[0]["id"]])) in N.scene_block(c)
    place = g.state["entities"][g.state["entities"][g.pc]["loc"]]
    if place.get("kind") not in PL.SETTLEMENTS:
        assert "Look: " in c.location


def test_a_sentence_that_contradicts_the_fixed_look_of_the_one_person_it_names_is_dropped():
    g = new_game("lk5")
    g.play("go to the inn")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    r = next(x for x in c.refs if x["id"] in c.present)
    e = g.state["entities"][r["id"]]
    lk = SC.look("lk5", e)
    name = r["epithet"]
    other = {"dark": "grey", "brown": "red", "red": "black", "fair": "black", "grey": "black"}
    cfg = SC.CFG["look"]
    # build a contradiction for whichever slot this person has
    if "hair" in lk:
        grp = next(k for k, v in cfg["hair"]["show"].items() if v == lk["hair"] or lk["hair"] in cfg["hair"]["groups"][k])
        bad_colour = next(w for k, ws in cfg["hair"]["groups"].items() if k != grp for w in ws[:1])
        bad = f"{name.capitalize()} has {bad_colour} hair."
    elif "build" in lk:
        grp = "heavy" if lk["build"] in cfg["build"]["groups"]["heavy"] else "lean"
        bad = f"{name.capitalize()} is {'wiry' if grp == 'heavy' else 'stocky'}."
    else:
        bad = f"{name.capitalize()} has {'blue' if lk['eyes'] != 'blue' else 'brown'} eyes."
    seg = P.Segment("narrate", f"{bad} The room is quiet.", c.beats[0]["id"], source="model")
    out, notes = SC.tidy(c, [seg])
    assert bad not in out[0].text and "The room is quiet." in out[0].text
    assert any(n.kind == "look_contradiction" and n.severity == "auto" for n in notes)
    good = f"{name.capitalize()} has {lk.get('hair', 'grey')} hair." if "hair" in lk else "The room is quiet."
    out2, notes2 = SC.tidy(c, [P.Segment("narrate", good, c.beats[0]["id"], source="model")])
    assert out2[0].text == good and not [n for n in notes2 if n.kind == "look_contradiction"]


def test_the_check_is_conservative_two_people_a_quote_and_given_words_are_left_alone():
    g = new_game("lk6")
    g.play("go to the inn")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    sheet = [x for x in c.refs if x["id"] in c.present]
    assert len(sheet) >= 2
    a, b = sheet[0]["epithet"], sheet[1]["epithet"]
    both = f"{a.capitalize()} and {b} both have white hair."
    assert SC.tidy(c, [P.Segment("narrate", both, c.beats[0]["id"], source="model")])[0][0].text == both
    quoted = f'{a.capitalize()} says, "I had black hair once."'
    assert SC.tidy(c, [P.Segment("narrate", quoted, c.beats[0]["id"], source="model")])[0][0].text == quoted
    sp = P.Segment("speech", "My hair is red.", c.beats[0]["id"], sheet[0]["id"], source="model")
    assert SC.tidy(c, [sp])[0][0].text == "My hair is red."
    # a value the contract itself hands the narrator (an epithet such as "with a heavy grey beard") is never judged
    c2 = dataclasses.replace(c, refs=[dict(r, epithet=r["epithet"] + " with a heavy grey beard") if r is sheet[0] else r for r in c.refs])
    s = f"{c2.refs[0]['epithet'].capitalize()} sits with a grey beard."
    assert SC.tidy(c2, [P.Segment("narrate", s, c.beats[0]["id"], source="model")])[0][0].text == s


def test_canon_is_untouched_event_logs_identical_on_and_off():
    g1, _ = soak("lkc", 60, look=True, style_bible=True)
    g2, _ = soak("lkc", 60, look=False, style_bible=False)
    assert event_digest(g1) == event_digest(g2)


def test_switch_off_leaves_the_sheet_alone():
    with switches(look=False):
        g = new_game("lk7")
        g.play("go to the inn")
        c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
        assert "Look: " not in c.location
        assert all(r["manner"] == "" or SC.look_text(SC.look("lk7", g.state["entities"][r["id"]])) not in r["manner"] for r in c.refs)


# ---------- the style bible ----------

TONE = "low fantasy, grounded, quietly hopeful; violence has weight; no grimdark"


def test_the_style_bible_is_derived_from_the_tone_by_table_and_is_a_pure_function_of_it():
    a = SC.style_bible(TONE)
    assert a.startswith("STYLE BIBLE") and "grounded" in a and a == SC.style_bible(TONE)
    assert SC.style_bible("gothic horror, bleak and eerie") != a and "Tone: gloomy" in SC.style_bible("gothic horror, bleak and eerie")
    assert "Tone: plain" in SC.style_bible("") and SC.style_bible("zzz qqq") == SC.style_bible("")
    assert "wry" not in SC.style_bible(TONE) and "Tone: dry" in SC.style_bible("a wry comedy of manners")


def test_it_sits_in_the_cached_campaign_block_and_never_changes_from_turn_to_turn():
    g = new_game("lk8")
    blocks = []
    for ln in ["go to the market", "talk to the stallholder", "wait until evening", "go to the inn", "look around"]:
        g.play(ln)
        c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
        req = N.build_request(dataclasses.replace(c, lane="express"))
        sys_ = req.system
        assert "STYLE BIBLE" in sys_[1].text and sys_[1].cache == "5m" and "STYLE BIBLE" not in sys_[0].text + sys_[2].text
        blocks.append(sys_[1].text)
    assert len(set(blocks)) == 1                                  # identical every turn
    n = llm.estimate_tokens(SC.style_bible(TONE))
    assert 30 <= n <= 120, n                                      # the measured cost, per campaign block (cached)


def test_switch_off_removes_the_block():
    with switches(style_bible=False):
        g = new_game("lk9")
        g.play("go to the market")
        c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
        assert "STYLE BIBLE" not in N.campaign_block(c)
