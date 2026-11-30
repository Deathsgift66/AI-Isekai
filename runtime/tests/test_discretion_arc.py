"""Phase 48 discretion (docs/systems/48_discretion.md): the played arc of a cut to black.

Meet someone, build their regard by real deeds over days, ask, hear yes: the engine resolves the night (time to
morning, a shared memory both hold, their regard moves) and writes the bridge itself (lead-in, fade, resume). No model
is asked to write any of it, nothing explicit is shown or stored, /recap says it happened without detail, and the
campaign replays to the same state. Un-veiling the topic warms the lead-in and never removes the cut; the campaign's
veils and lines select what cuts and what is refused.

Offline: the scripted narrator only.
"""
from __future__ import annotations

import re

from runtime import calendar as cal, discretion as DISC, llm, narration as N, project, relationships as REL, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

# A small lexicon of words that would make a scene explicit: none of them may reach anything the player reads, nor any
# event, claim or scene the campaign stores.
EXPLICIT = ["naked", "nude", "undress", "unbutton", "breast", "nipple", "thigh", "groin", "loins", "moan", "lust", "arous",
            "climax", "orgasm", "thrust", "caress", "fondl", "grope", "erect", "aroused", "sex", "genital", "straddl", "writh"]
EXPLICIT_RX = re.compile(r"\b(?!sextons?\b)(?:" + "|".join(EXPLICIT) + r")\w*", re.I)   # a sexton is a churchyard keeper, a seeded role
FADES = [f for v in DISC.LN["fade"].values() for f in v]

CHAPEL, KEEPER = "Chapel of the Ninth Bell", "NPC-000004"      # seed "disc": a widowed chapel keeper, an adult, unpartnered


def game(seed="disc", provider=None, brief=None):
    return turn.Game.create(":memory:", brief or BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def play(g, line):
    s0 = g.state["seq"]
    r = g.play(line)
    return r, list(g.store.events(s0 + 1))


def befriend(g, ref="the chapel keeper", days=3, place=CHAPEL):
    """Real deeds over days: a small gift each morning (a gift raises affection once a day at most)."""
    if place:
        play(g, f"I go to the {place}.")
    for d in range(days):
        play(g, f"I give 1 copper to {ref}.")
        if d < days - 1:
            play(g, "I wait until morning.")


def stored_text(g) -> str:
    """Everything the campaign keeps that a reader could see: scene texts and displays, event summaries, claims."""
    scenes = " ".join(s["text"] + " " + str((s.get("meta") or {}).get("display") or "") for s in g.store.recent_scenes(500)
                      if (s.get("meta") or {}).get("kind") != "seed")      # the seed card lists the player's own lines by name
    evs = " ".join(e.get("summary", "") for e in g.store.events())
    claims = " ".join(c["statement"] for c in g.state.get("claims", {}).values())
    return scenes + " " + evs + " " + claims


def assert_clean(text: str):
    assert not EXPLICIT_RX.search(text), EXPLICIT_RX.search(text).group(0)


def arc(g):
    befriend(g)
    assert REL.axes(g.state, KEEPER, g.pc)["affection"] == 3
    play(g, "I wait until evening.")
    calls = len(g.provider.calls)
    r, evs = play(g, '"Will you let me stay the night with you?" I ask the chapel keeper.')
    assert len(g.provider.calls) == calls                        # the cut is the engine's: no model is asked to write it
    return r, evs


def test_the_played_arc_ends_in_a_cut_that_is_canon_and_never_described():
    g = game()
    r, evs = arc(g)
    assert r.kind == "turn"
    assert any(f in r.text for f in DISC.LN["fade"]["intimacy"]), r.text
    assert "You spent the night with the chapel keeper." in r.text
    assert_clean(r.text)
    kinds = [e["kind"] for e in evs]
    cut = next(e for e in evs if e["kind"] == "time_pass" and e["payload"].get("reason") == "discretion:intimacy")
    assert cut["summary"] == "PC spends the night with " + g.state["entities"][KEEPER]["name"]
    assert cal.date(g.state["clock"])["part"] == "morning" and cut["t_end"] - cut["t_start"] >= 600
    claim = next(e for e in evs if e["kind"] == "claim" and e["payload"].get("kind") == "intimacy")
    cid = claim["payload"]["id"]
    assert claim["payload"]["sensitivity"] == "private" and claim["visibility"] == "private"
    assert {e["payload"]["entity"] for e in evs if e["kind"] == "learn" and e["payload"]["claim_id"] == cid} == {g.pc, KEEPER}
    assert project._holds(g.state, g.pc, cid) is not None and project._holds(g.state, KEEPER, cid) is not None   # both remember it
    assert any(e["kind"] == "relate" and e["payload"]["a"] == KEEPER and e["payload"]["axis"] == "trust" for e in evs), kinds
    assert REL.axes(g.state, KEEPER, g.pc)["trust"] == 1
    scene = g.store.recent_scenes(1)[0]
    assert scene["meta"]["discretion"] == "intimacy" and scene["meta"]["lane"] == "reflex"
    recap = g.play("/recap").text
    assert "spent the night with" in recap and any(f in recap for f in FADES)
    morning, _ = play(g, "look around")                          # the morning after is ordinary play
    assert morning.kind == "turn" and "chapel keeper" in morning.text.lower()
    assert_clean(stored_text(g))
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_unveiling_intimacy_still_cuts_and_only_warms_the_lead_in():
    g = game()
    assert g.play("/style unveil sex").kind == "command"
    assert DISC.selection(g.config)["warm"] and "intimacy" in DISC.selection(g.config)["cut"]
    r, evs = arc(g)
    assert any(f in r.text for f in DISC.LN["fade"]["intimacy"]), r.text
    lead = [x.format(Ref="The chapel keeper") for x in DISC.LN["lead_in"]["warm"]]
    assert any(x in r.text for x in lead), r.text
    assert g.store.recent_scenes(1)[0]["meta"]["discretion"] == "intimacy"
    assert_clean(r.text)
    assert_clean(stored_text(g))


def test_veils_select_what_cuts_and_lines_what_is_refused():
    default = DISC.selection({"veils": BRIEF["veils"], "lines": BRIEF["lines"] + BRIEF.get("themes_out", [])})
    assert default["cut"] == {"intimacy", "graphic_injury"}                  # brief veils [sex, graphic injury]
    assert default["lined"] == {"torture_aftermath"} and not default["warm"]
    bare = DISC.selection({"veils": [], "lines": []})
    assert bare["cut"] == {"intimacy"} and bare["warm"]                     # intimacy cuts whatever the veils say
    soft = DISC.selection({"veils": ["grief", "childbirth"], "lines": []})
    assert {"grief_private", "bodily", "intimacy"} <= soft["cut"]
    assert "intimacy" in DISC.selection({"veils": [], "lines": ["sex"]})["lined"]


def test_a_campaign_that_draws_a_line_at_sex_refuses_the_ask_and_changes_nothing():
    g = game()
    befriend(g)
    play(g, "I wait until evening.")
    assert g.play("/style line sex").kind == "command"
    before = project.records(g.state)
    r, evs = play(g, "I ask the chapel keeper to spend the night with me.")
    assert r.kind == "declined" and r.text == DISC.DR["refusals"]["lined"] and evs == []
    assert project.records(g.state) == before
    ok, _ = play(g, "I kiss the chapel keeper.")                 # a kiss is courtship, not the line: still theirs to decide
    assert ok.kind == "turn"
