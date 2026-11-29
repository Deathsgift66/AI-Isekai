"""U1 presentation (prose length, tone, point of view, tense, lines and veils): acceptance tests.

Spec: docs/proposals/outclass_ai_dungeon_v1.md section 7 row U1 and acceptance row CA-1. The oracle for "canon is
untouched" is the event log and the canonical segments, compared across settings with the same seed and inputs.
"""
import json
import re

import pytest

from runtime import llm, narration as N, presentation as PRES, prose as P, seed as S, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

SCRIPT = [
    "look around", "talk to the innkeeper", "Hello, I am new here. Is there work?", "ask about the town",
    "ask the innkeeper about the stranger rumours", "walk to the market", "look around", "talk to the stallholder",
    "ask what he sells", "buy bread", "ask about the news", "walk to the forge", "talk to the smith",
    "ask about work", "look at the anvil", "walk to the river gate", "talk to the gate warden",
    "ask about the road", "look around", "wait here a while", "walk to the inn", "rest for the night",
    "look around", "talk to the innkeeper", "ask about the smith", "I try to steal a loaf from the stall",
    "yes", "walk to the market", "talk to the stallholder", "say sorry", "ask about the guild",
    "walk to the well", "look around", "wait", "walk to the inn", "talk to the innkeeper",
    "ask for a room", "rest", "look around", "ask what people say about me",
]
assert len(SCRIPT) == 40

SETTINGS = {
    "A_default": [],
    "B_short_third_past": ["/style length short", "/style pov third", "/style tense past"],
    "C_long_lyrical_third": ["/style length long", "/style tone lyrical", "/style pov third"],
}


def game(path=":memory:", seed="u1"):
    return turn.Game.create(path, BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def session(pre=(), script=SCRIPT, seed="u1", path=":memory:"):
    g = game(path, seed)
    for c in pre:
        r = g.play(c)
        assert r.kind == "command", r.text
    outs = [(t, g.play(t)) for t in script]
    return g, outs


def canon(g):
    """Everything canon: the event log (recorded_at is a constant here), and the canonical segments of every scene."""
    events = json.dumps(g.store.events(), sort_keys=True)
    segs = json.dumps([g.store.scene(t)["segments"] for t in range(1, g.store.last_turn() + 1) if g.store.scene(t)], sort_keys=True)
    return events, segs


def unquoted(text):
    return P.QUOTED_RE.sub(" ", text)


def words(text):
    return len(P.words(text))


@pytest.fixture(scope="module", autouse=True)
def _play_fast():
    """The shared 40-turn sessions are built once per module, before the per-test autouse patches apply."""
    from runtime import security
    mp = pytest.MonkeyPatch()
    mp.setitem(security.SR, "turns_per_minute", 10 ** 9)
    mp.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    yield
    mp.undo()


@pytest.fixture(scope="module")
def runs():
    return {k: session(v) for k, v in SETTINGS.items()}


# ---------- CA-1: presentation never touches canon ----------

def test_canon_events_rolls_and_npc_behaviour_identical_across_settings(runs):
    base_events, base_segs = canon(runs["A_default"][0])
    for name, (g, _) in runs.items():
        events, segs = canon(g)
        assert events == base_events, f"{name}: event log differs"           # events, rolls and every NPC utterance are events
        assert segs == base_segs, f"{name}: canonical segments differ"
    assert any(e["kind"] == "roll" for e in json.loads(base_events)) or any(e["kind"] == "utterance" for e in json.loads(base_events))


def test_world_state_and_history_verify_under_every_setting(runs):
    heads = set()
    for name, (g, _) in runs.items():
        assert g.store.verify()["ok"], name
        heads.add(json.dumps(g.state["clock"]) + json.dumps(g.state["seq"]))
    assert len(heads) == 1


def test_presentation_visibly_differs_and_what_is_kept_is_what_was_read(runs):
    shown = {k: [r.text for _, r in outs] for k, (g, outs) in runs.items()}
    assert shown["A_default"] != shown["B_short_third_past"] != shown["C_long_lyrical_third"]
    g, outs = runs["B_short_third_past"]
    turns = [(t, g.store.scene(t)) for t in range(1, g.store.last_turn() + 1) if g.store.scene(t)]
    read = [r.text for _, r in outs if r.kind == "turn"]
    assert [PRES.scene_text(g.store, sc) for t, sc in turns][-len(read):] == read       # /recap and resume show exactly what was read
    assert PRES.scene_text(g.store, g.store.recent_scenes(1)[0]) == read[-1]


def test_the_stored_scene_text_is_canonical_so_the_engine_never_reads_styled_prose(runs):
    """Variety, continuity and the model's previous-scene tail read stored scenes: those must not depend on the setting."""
    texts = {k: [g.store.scene(t)["text"] for t in range(1, g.store.last_turn() + 1) if g.store.scene(t)] for k, (g, _) in runs.items()}
    assert texts["A_default"] == texts["B_short_third_past"] == texts["C_long_lyrical_third"]
    assert "/recap" and PRES.scene_text(runs["A_default"][0].store, runs["A_default"][0].store.recent_scenes(1)[0]) == texts["A_default"][-1]


def test_default_settings_change_nothing_at_all():
    """A campaign that never touches /style renders exactly as before this feature: no display pass runs."""
    g = game()
    r = g.play("look around")
    assert "You look around." in r.text
    c = g.store.get_meta("last_contract")["contract"]
    assert PRES.is_default(c["style"]) and c["style"]["pov"] == "second"
    base = N.narrate(N.NarrationContract(**c), g.provider)
    assert base.shown == base.text                                  # (the brief's own lines run the pass; it must change nothing here)
    assert N.narrate(N.NarrationContract(**{**c, "lines": [], "veils": []}), g.provider).display is None


# ---------- length, point of view, tense ----------

def test_length_orders_the_scenes(runs):
    mean = {k: sum(words(r.text) for _, r in outs) / len(outs) for k, (g, outs) in runs.items()}
    assert mean["B_short_third_past"] < mean["A_default"] < mean["C_long_lyrical_third"], mean


def test_third_person_has_no_you_outside_quotes_and_names_the_pc(runs):
    g, outs = runs["B_short_third_past"]
    for t, r in outs:
        body = unquoted(r.text)
        assert not re.search(r"\byou(?:r|rself)?\b", body, re.I), (t, r.text)
    acted = [r.text for t, r in outs if t == "look around"]
    assert all(x.startswith("Ren ") for x in acted)


def test_past_tense_leaves_no_present_copula_in_the_narration(runs):
    g, outs = runs["B_short_third_past"]
    present = re.compile(r"\b(is|are|am|has|does|can|cannot)\b", re.I)
    for t, r in outs:
        assert not present.search(unquoted(r.text)), (t, r.text)


def test_second_person_present_is_untouched_in_a_style_that_only_changes_length():
    g, outs = session(["/style length short"], script=["walk to the market", "look around"])
    assert outs[0][1].text.startswith("You walk to the market.")
    assert "You look around." in outs[1][1].text


def test_spoken_lines_are_never_revoiced(runs):
    """What people say is canon: the quoted words are identical whatever the point of view and tense."""
    quotes = {k: [P.QUOTED_RE.findall(r.text) for _, r in outs] for k, (g, outs) in runs.items()}
    base = [q for q in quotes["A_default"]]
    for name in ("B_short_third_past", "C_long_lyrical_third"):
        assert quotes[name] == base, name


def test_pc_name_is_used_with_the_declared_pronouns_in_third_person():
    g, outs = session(["/pronouns she/her", "/style pov third"], script=["walk to the well", "look around"])
    body = unquoted(" ".join(r.text for _, r in outs))
    assert re.search(r"\bRen\b", body)
    assert not re.search(r"\b(they|them|their)\b", body, re.I)


# ---------- lines and veils ----------

def test_a_line_never_appears_in_any_output():
    """Negative control first: without the line, the word is in the output; with it, in none of it, including the player's own words."""
    script = ["look around", "ask about the stew", "I describe the stew in detail", "walk to the market", "look around"]
    _, plain = session(script=script)
    assert any("stew" in r.text.lower() for _, r in plain)
    g, outs = session(["/style line stew"], script=script)
    for t, r in outs:
        assert "stew" not in r.text.lower(), (t, r.text)
    for t in range(1, g.store.last_turn() + 1):                      # what /recap and a resume show is the display, line-free
        sc = g.store.scene(t)
        assert not sc or "stew" not in PRES.scene_text(g.store, sc).lower()


def test_a_line_is_dropped_not_faded():
    g, outs = session(["/style line stair"], script=["look around"])
    text = outs[0][1].text
    assert "stair" not in text.lower()
    assert not any(f in text for f in PRES.PR["fades"]["present"]), text


def test_a_veiled_topic_is_narrated_as_a_fade():
    _, plain = session(script=["look around"])
    assert "stair" in plain[0][1].text
    g, outs = session(["/style veil stair"], script=["look around"])
    text = outs[0][1].text
    assert "stair" not in text.lower()
    assert sum(text.count(f) for f in PRES.PR["fades"]["present"]) == 1, text           # one fade, however long the passage
    assert "The innkeeper and the apprentice are here." in text                         # the rest of the scene stays


def test_veil_alias_expands_to_the_words_that_stand_for_it():
    """`graphic injury` is a lexicon topic: the stems that stand for it are faded, and a near word that is not one is not."""
    segs = [P.Segment("action", "You look at the man.", None, None, "runner"),
            P.Segment("narrate", "A gash runs down his arm and the wound is bleeding badly. The inn is quiet.", "b1"),
            P.Segment("stop", "The innkeeper waits.", "b1")]
    styling = {"style": PRES.default_style() | {"pov": "second"}, "lines": [], "veils": ["graphic injury"], "ambient": [], "tail": "",
               "key": "k", "anchors": {}}
    text = PRES.display(segs, styling)
    assert not re.search(r"gash|wound|bleed", text, re.I) and any(f in text for f in PRES.PR["fades"]["present"])
    assert "The inn is quiet." in text and "The innkeeper waits." in text
    styling["veils"] = ["a topic nobody wrote"]
    assert "gash" in PRES.display(segs, styling)                                   # negative control: unlisted topics match only their own words
    styling["veils"] = ["graphic injury"]
    assert "woundless" not in PRES.display([P.Segment("stop", "A woundless calm.", "b1")], styling)    # (the stem allows a few letters only)


def test_line_and_veil_hold_in_past_third_person_too():
    g, outs = session(["/style pov third", "/style tense past", "/style line stew", "/style veil stair"], script=["look around"])
    text = outs[0][1].text
    assert "stew" not in text.lower() and "stair" not in text.lower()
    assert any(f in text for f in PRES.PR["fades"]["past"]), text


def test_model_prompt_carries_veils_lines_style_and_pronouns():
    g = game()
    for c in ("/style line torture", "/style veil gore", "/style length long", "/style tone wry", "/pronouns she/her"):
        g.play(c)
    g.play("look around")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    block = N.campaign_block(c)
    assert "torture" in block and "gore" in block and "Length preference: long" in block
    assert PRES.PR["tones"]["wry"]["directive"] in block and "she/her" in block
    assert N.target_for(c) == round(c.word_target * 1.6)
    assert c.word_target * 1.6 == pytest.approx(N.target_for(c), abs=1)


def test_length_scales_the_narrator_target_but_never_pacing():
    g = game()
    g.play("/style length long")
    g.play("walk to the market")
    meta = g.store.recent_scenes(1)[0]["meta"]
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    assert meta["word_target"] == c.word_target and N.target_for(c) > c.word_target     # pacing reads the unscaled target
    big = type("R", (), {"text": "word " * 160, "responses": [object()], "path": "model"})()
    assert PRES.baseline_words(big, c) == 100                                          # a long model scene is measured at baseline


# ---------- the /style command ----------

def test_style_command_validates_and_records():
    g = game()
    assert "Options" in g.play("/style length gigantic").text
    assert g.config.get("style") is None
    assert "set to short" in g.play("/style length short").text
    assert "set to third" in g.play("/style pov third").text
    assert "'betrayal' is now a veil" in g.play("/style veil betrayal").text
    assert "already" in g.play("/style veil betrayal").text
    assert "betrayal" in g.play("/style").text
    log = g.store.get_meta("style_log")
    assert log[-1]["style"]["pov"] == "third" and log[-1]["veils"].count("betrayal") == 1
    assert "no longer" in g.play("/style unveil betrayal").text and "not one of" in g.play("/style unveil betrayal").text
    assert "reset" in g.play("/style reset").text and PRES.is_default(PRES.settings(g.config))


def test_a_line_outranks_a_veil_and_removal_works():
    g = game()
    g.play("/style veil spiders")
    g.play("/style line spiders")
    assert "spiders" in g.config["lines"] and "spiders" not in g.config["veils"]
    g.play("/style unline spiders")
    assert "spiders" not in g.config["lines"]


def test_settings_persist_across_reopen_and_are_recorded_per_scene(tmp_path):
    db = str(tmp_path / "c.db")
    g = game(db)
    g.play("look around")
    g.play("/style pov third")
    g.play("walk to the well")
    g.store.db.commit()
    g2 = turn.Game.open(db, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert PRES.settings(g2.config)["pov"] == "third"
    log = g2.store.get_meta("style_log")
    assert PRES.in_force(log, 1) is None and PRES.in_force(log, 3)["style"]["pov"] == "third"
    assert g2.play("look around").text.startswith("Ren looks around.")


def test_renarrate_reproduces_the_scene_under_the_recorded_settings():
    g = game()
    g.play("/style pov third")
    g.play("/style tense past")
    first = g.play("walk to the market").text
    g.play("/style reset")                                          # the player changes their mind afterwards
    again = g.play("/renarrate")
    assert again.text.startswith("Ren walked to the market.") and again.text == first


def test_never_a_setup_question_at_campaign_start():
    g = game()
    opening = g.store.recent_scenes(1)[0]["text"].lower()
    assert "/style" not in opening and "pronoun" not in opening and "which would you" not in opening
    r = g.play("look around")
    assert r.kind == "turn"                                         # play starts at once, with defaults
    assert g.store.get_meta("pending_confirm") is None and g.config.get("style") is None


def test_read_only_campaign_refuses_style_like_any_write():
    assert "style" in turn.WRITE_COMMANDS and "character" in turn.WRITE_COMMANDS


# ---------- the experience: 40 turns under three settings ----------

def test_experience_three_settings_differ_as_intended_and_stay_coherent(runs):
    """Measured on the 40-turn session: length, person, tense and colour each move the way their setting says, and each
    stays internally consistent (no mixed person, no mixed tense, no fade or colour line repeated back to back)."""
    stats = {}
    for name, (g, outs) in runs.items():
        texts = [r.text for _, r in outs]
        body = [unquoted(t) for t in texts]
        stats[name] = {
            "mean_words": sum(map(words, texts)) / len(texts),
            "you_turns": sum(bool(re.search(r"\byou\b", b, re.I)) for b in body),
            "present_copula": sum(bool(re.search(r"\b(is|are)\b", b)) for b in body),
            "named_turns": sum("Ren" in b for b in body),
        }
        paras = [p for t in texts for p in t.split("\n\n")]
        assert all(a != b or len(a) < 40 for a, b in zip(paras, paras[1:])), name        # no paragraph repeated back to back
    a, b, c = (stats[k] for k in SETTINGS)
    assert b["mean_words"] < a["mean_words"] < c["mean_words"]
    assert a["you_turns"] >= 25 and b["you_turns"] == 0 and c["you_turns"] == 0           # person
    assert a["present_copula"] > 5 and b["present_copula"] == 0 and c["present_copula"] > 5   # tense
    assert b["named_turns"] > 20 and c["named_turns"] > 20


def test_experience_colour_lines_do_not_repeat_back_to_back_in_long_mode(runs):
    g, outs = runs["C_long_lyrical_third"]
    tails = []
    for _, r in outs:
        sents = P.sentences(unquoted(r.text).replace("\n", " "))
        tails.append(sents[-1] if sents else "")
    repeats = sum(1 for a, b in zip(tails, tails[1:]) if a and a == b and len(a) > 25)
    assert repeats <= 2, repeats


# ---------- mutation evidence: each protection, removed, fails a test ----------

def _third_person_clean(g_outs):
    return all(not re.search(r"\byou\b", unquoted(r.text), re.I) for _, r in g_outs)


def test_mutation_without_the_display_pass_the_style_is_not_applied(monkeypatch):
    monkeypatch.setattr(N, "with_style", lambda result, styling: result)
    g, outs = session(SETTINGS["B_short_third_past"], script=["look around", "walk to the market"])
    assert not _third_person_clean(outs)                            # the person test above would fail


def test_mutation_without_line_enforcement_a_line_gets_through(monkeypatch):
    monkeypatch.setattr(PRES, "crosses", lambda text, topics: False)
    monkeypatch.setattr(N.P, "check_forbidden", lambda segs, lines: [])
    g, outs = session(["/style line stew"], script=["look around"])
    assert "stew" in outs[0][1].text.lower()


def test_mutation_display_on_canonical_segments_would_change_canon(monkeypatch):
    """If the display pass wrote into the canonical segments, speech and facts would change with the setting."""
    real = PRES.display

    def leaky(segs, styling):
        text = real(segs, styling)
        for s in segs:
            if s.kind in ("narrate", "stop"):
                s.text = PRES._convert(s.text, styling["style"], PRES._Scene(styling["style"]))
        return text
    monkeypatch.setattr(PRES, "display", leaky)
    g, _ = session(SETTINGS["B_short_third_past"], script=SCRIPT[:12])
    ref, _ = session(script=SCRIPT[:12])
    assert canon(g) != canon(ref)


def test_a_veil_does_not_fade_ordinary_scenery():
    """A veil on graphic injury fades injuries, not the market's bruised fruit (found when D10a's grounded look met the
    example brief's veils: the look lost a true sentence of state)."""
    assert PRES.crosses("A gash opens along his arm and blood runs.", ["graphic injury"])
    assert not PRES.crosses("Bread, trampled straw and bruised fruit.", ["graphic injury"])
