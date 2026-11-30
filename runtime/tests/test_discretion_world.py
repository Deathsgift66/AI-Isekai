"""Phase 48 discretion: what a cut does to the world, and someone courting the PC.

* A married person whose own traits will not betray the tie says so, and nothing happens; one whose traits allow it may
  say yes, and the broken faith is recorded (a private claim they hold).
* Seen going off together: the people there hold a local claim the rumour machinery carries round the town.
* Someone fond of the PC courts them over days, one visible beat at a time; the player may say no, and that costs
  nothing but the moment (no relationship change) and they stop courting for a while.
"""
from __future__ import annotations

from runtime import calendar as cal, discretion as DISC, offscreen as OFF, personality as PER, project, relationships as REL
from runtime.tests.test_discretion_arc import CHAPEL, KEEPER, assert_clean, befriend, game, play


def test_a_married_person_whose_traits_hold_says_no_and_nothing_happens():
    g = game()                                                      # seed "disc": the innkeeper, married, honesty 1
    bra = "NPC-000001"
    assert OFF.marital_status(g.state, bra) == "married" and not DISC.affair_ok(PER.traits(g.state["entities"][bra], g.seed))
    befriend(g, "the innkeeper", place=None)
    play(g, "I wait until evening.")
    r, evs = play(g, "I ask the innkeeper to spend the night with me.")
    assert r.kind == "turn" and '"I\'m spoken for. You know that."' in r.text, r.text
    assert not any(e["kind"] == "claim" for e in evs) and [e["kind"] for e in evs] == ["time_pass"]


def test_an_affair_where_their_traits_allow_it_is_recorded_and_seen():
    g = game("d22")                                                 # The Hollow Wheel: a married fiddler, honesty -2, caution -2
    tes = "NPC-000007"
    assert OFF.marital_status(g.state, tes) == "married" and DISC.affair_ok(PER.traits(g.state["entities"][tes], g.seed))
    partner = DISC.partner_of(g.state, tes)
    befriend(g, "the fiddler", place=None)
    play(g, "I wait until evening.")
    witnesses = sorted(p["id"] for p in g.world().present() if p["id"] != tes)
    assert witnesses
    r, evs = play(g, "I ask the fiddler to spend the night with me.")
    assert any(f in r.text for f in DISC.LN["fade"]["intimacy"]), r.text
    guilt = next(e for e in evs if e["kind"] == "claim" and e["payload"].get("kind") == "broke_faith")
    assert guilt["payload"]["about"] == tes and g.state["entities"][partner]["name"] in guilt["payload"]["statement"]
    assert project._holds(g.state, tes, guilt["payload"]["id"]) is not None
    seen = next(e for e in evs if e["kind"] == "claim" and e["payload"].get("kind") == "seen_together")
    assert seen["payload"]["sensitivity"] == "local" and seen["payload"]["origin"]["place"] == "LOC-000002"
    for x in witnesses:
        assert project._holds(g.state, x, seen["payload"]["id"]) is not None
    assert_clean(seen["payload"]["statement"] + " " + guilt["payload"]["statement"])
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_seen_leaving_together_becomes_talk_that_travels():
    g = game("d22")                                                 # the innkeeper, widowed; the inn is busy of an evening
    keeper = "NPC-000001"
    befriend(g, "the innkeeper", place=None)
    play(g, "I wait until evening.")
    r, evs = play(g, "I ask the innkeeper to spend the night with me.")
    assert g.store.recent_scenes(1)[0]["meta"]["discretion"] == "intimacy"
    seen = next(e for e in evs if e["kind"] == "claim" and e["payload"].get("kind") == "seen_together")
    cid = seen["payload"]["id"]
    assert not any(e["kind"] == "claim" and e["payload"].get("kind") == "broke_faith" for e in evs)     # she is free to choose
    for _ in range(4):
        play(g, "I wait until morning.")
    told = [e for e in g.store.events() if e["kind"] == "rumor" and e["payload"]["claim_id"] == cid]
    assert told, "the talk never left the inn"


def test_someone_fond_of_the_pc_courts_them_over_days_and_a_no_costs_nothing_but_the_moment():
    g = game()
    befriend(g)                                                     # the chapel keeper: widowed, warm, fond of the PC now
    name = g.state["entities"][KEEPER]["name"]
    proposal = None
    for _ in range(14):
        play(g, "I wait until evening.")
        p = g.store.get_meta("discretion_proposal")
        if p and p.get("turn") == g.store.last_turn():
            proposal = p
            break
        play(g, "I wait until morning.")
    beats = [e for e in g.store.events() if e["kind"] == "time_pass" and e["summary"].startswith(f"{name} courts the PC")]
    steps = [e["payload"]["reason"].split(":")[-1] for e in beats]
    assert proposal and steps[:2] == ["walk", "word"] and steps[-1] == "ask", steps
    assert len({e["t_start"] // cal.MIN_PER_DAY for e in beats}) == len(beats)          # one beat a day at most
    asked = g.store.recent_scenes(1)[0]["text"]
    assert "whether you would stay with him tonight" in asked
    rel = REL.axes(g.state, KEEPER, g.pc)
    r, evs = play(g, "No, thank you.")
    assert r.kind == "turn" and ("rueful" in r.text or "lets the matter rest" in r.text), r.text
    assert REL.axes(g.state, KEEPER, g.pc) == rel                   # no penalty beyond their feelings
    assert not any(e["kind"] in ("relate", "claim") for e in evs)
    t0 = g.state["clock"]
    for _ in range(3):
        play(g, "I wait until morning.")
        play(g, "I wait until evening.")
    assert not [e for e in g.store.events() if e["kind"] == "time_pass" and e["t_start"] > t0
                and e["summary"].startswith(f"{name} courts the PC")]          # they let it rest for a while


def test_a_yes_to_their_question_is_the_pcs_consent_and_the_cut_follows():
    g = game()
    befriend(g)
    for _ in range(14):
        play(g, "I wait until evening.")
        p = g.store.get_meta("discretion_proposal")
        if p and p.get("turn") == g.store.last_turn():
            break
        play(g, "I wait until morning.")
    r, evs = play(g, "Yes.")
    assert any(f in r.text for f in DISC.LN["fade"]["intimacy"]) and "spent the night with" in r.text, r.text
    assert any(e["kind"] == "claim" and e["payload"].get("kind") == "intimacy" for e in evs)


def test_nobody_courts_out_of_nowhere():
    g = game()
    play(g, f"I go to the {CHAPEL}.")
    for _ in range(4):                                              # a stranger: days of waiting near them bring no courtship
        play(g, "I wait until evening.")
        play(g, "I wait until morning.")
    assert not [e for e in g.store.events() if e["kind"] == "time_pass" and "courts the PC" in e["summary"]]
