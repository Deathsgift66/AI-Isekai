"""U2 character (name, pronouns, appearance, sheet; identity grows through play): acceptance tests.

Spec: docs/proposals/outclass_ai_dungeon_v1.md section 7 row U2. Owner rulings: no onboarding questions (defaults apply,
preferences change later by command), D10b (a relative needs a persistent identity; a declaration is never canon).
"""
import json
import re

import pytest

from runtime import character as CH, codex as CDX, continuity as CT, llm, narration as N, portrait as POR, presentation as PRES, project
from runtime import prose as P, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _play_fast(monkeypatch):
    from runtime import security
    monkeypatch.setitem(security.SR, "turns_per_minute", 10 ** 9)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)


def game(path=":memory:", seed="u2"):
    return turn.Game.create(path, BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def authors(g, section=None):
    return [e for e in g.store.events() if e["kind"] == "author" and e["payload"]["entity"] == g.pc
            and (section is None or e["payload"]["section"] == section)]


def unquoted(t):
    return P.QUOTED_RE.sub(" ", t)


def styling(pronouns="they", tense="present", npc=(), pov="third"):
    return {"style": {"length": "medium", "tone": "", "pov": pov, "tense": tense, "pc_first": "Ren",
                      "pronouns": CH.PRONOUNS.get(pronouns) or CH.parse_pronouns(pronouns), "npc_pronouns": list(npc)},
            "lines": [], "veils": [], "ambient": [], "tail": "", "key": "k", "anchors": {}}


def third(text, **kw):
    segs = [P.Segment("action", text, None, None, "runner")]
    return PRES.display(segs, styling(**kw))


# ---------- pronouns ----------

def test_pronouns_are_recorded_as_a_ledgered_author_event():
    g = game()
    assert CH.pronoun_forms(g.state, g.pc)["subj"] == "they"                    # the brief's own pronoun is the default
    r = g.play("/pronouns she/her")
    assert "she/her" in r.text
    ev = authors(g, "pronouns")
    assert len(ev) == 1 and ev[0]["payload"]["text"] == "she/her" and ev[0]["payload"].get("retcon")
    assert CH.pronoun_forms(g.state, g.pc)["obj"] == "her"
    g.play("/pronouns he/him")                                                  # a later change is a ledgered retcon, not a silent rewrite
    assert len(authors(g, "pronouns")) == 2 and CH.pronoun_forms(g.state, g.pc)["subj"] == "he"
    assert g.store.verify()["ok"]


@pytest.mark.parametrize("given,expect", [("she/her", "she"), ("he/him", "he"), ("they/them", "they"), ("it/its", "it"),
                                          ("xe/xem/xyr/xyrs/xemself", "xe")])
def test_pronoun_sets_parse(given, expect):
    assert CH.parse_pronouns(given)["subj"] == expect


@pytest.mark.parametrize("bad", ["", "she/her/him", "x" * 40, "he; drop table", "<b>/<i>", "a/b/c/d"])
def test_bad_pronouns_are_refused_and_nothing_is_recorded(bad):
    g = game()
    r = g.play(f"/pronouns {bad}")
    assert "Your pronouns are" in r.text and not authors(g, "pronouns")


def test_narration_uses_the_declared_pronouns_consistently():
    assert third("You look around. You see a stair. You open your pack.", pronouns="she", npc=()) == \
        "Ren looks around. She sees a stair. She opens her pack."
    assert third("You look around. You see a stair. You open your pack.", pronouns="he", tense="past") == \
        "Ren looked around. He saw a stair. He opened his pack."
    assert third("You look around and see yourself in the glass.", pronouns="she") == "Ren looks around and sees herself in the glass."
    xe = third("You look around. You open your pack.", pronouns="xe/xem/xyr/xyrs/xemself")
    assert xe == "Ren looks around. Xe opens xyr pack."


def test_a_shared_pronoun_never_makes_the_pc_ambiguous():
    """If someone else in the scene is also `she`, or the PC is `they`, narration says the name instead of a pronoun."""
    assert third("You look around. You see a stair.", pronouns="she", npc=["she"]) == "Ren looks around. Ren sees a stair."
    assert third("You look around. You see a stair.", pronouns="they") == "Ren looks around. Ren sees a stair."
    assert third("You look around. You see a stair.", pronouns="he", npc=["she", "they"]) == "Ren looks around. He sees a stair."


def test_a_played_scene_follows_the_declared_pronouns():
    g = game()
    g.play("/pronouns she/her")
    g.play("/style pov third")
    shared = any(e.get("pronoun") == "she" for e in g.world().present())   # another "she" here: the narrator names Ren instead
    body = unquoted(" ".join(g.play(t).text for t in ["look around", "walk to the well", "look around", "wait"]))
    # 2026-12-02: role pronouns are fixed at creation, so the inn's midwife is "she"; "She can see" would be ambiguous there
    assert re.search(r"\bRen\b", body) and (shared or re.search(r"\b(she|her)\b", body, re.I))
    assert not re.search(r"\b(they|them|their|he|him|his)\b", body, re.I)


def _contract_with(g, pronouns):
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    c.style = {**c.style, "pronouns": PRES.PRONOUNS[pronouns], "pc_first": "Ren", "pc_full": "Ren"}
    c.refs = []
    return c


def test_npc_speech_and_narration_are_held_to_the_pcs_pronouns():
    g = game()
    g.play("look around")
    c = _contract_with(g, "she")
    wrong = [P.Segment("speech", '"I heard Ren lost his pack."', "b1", "NPC-000002"), P.Segment("narrate", "Ren sets his pack down.", "b1")]
    found = PRES.check_pc_pronouns(wrong, c.style, c.refs)
    assert [f.kind for f in found] == ["pc_pronoun", "pc_pronoun"]
    right = [P.Segment("speech", '"I heard Ren lost her pack."', "b1", "NPC-000002"), P.Segment("narrate", "Ren sets her pack down.", "b1")]
    assert PRES.check_pc_pronouns(right, c.style, c.refs) == []
    # another person in the sentence: the pronoun is theirs, not a mistake about the PC (negative control)
    other = [P.Segment("narrate", "Ren asks the smith, and he laughs.", "b1")]
    assert PRES.check_pc_pronouns(other, c.style, [{"full": "Hesin Helmere", "short": "Hesin", "epithet": "the smith"}]) == []
    assert N._validate(c, wrong) and any(f.kind == "pc_pronoun" for f in N._validate(c, wrong))


def test_the_model_is_told_the_pcs_pronouns_and_not_to_invent_family():
    g = game()
    g.play("/pronouns he/him")
    g.play("look around")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    block = N.campaign_block(c)
    assert "he/him" in block and "Do not invent relatives" in block


# ---------- appearance, sheet, notes ----------

def test_appearance_is_a_binding_detail_the_narrator_is_shown():
    g = game()
    assert "Recorded" in g.play("/appearance tall, with a scar over the left eyebrow").text
    assert CT.details(g.state, g.pc)["appearance"] == "tall, with a scar over the left eyebrow"
    assert "Recorded" in g.play("/appearance hair is black").text
    assert CT.details(g.state, g.pc)["hair"] == "black" and "appearance" in CT.details(g.state, g.pc)
    g.play("look around")
    ctx = " ".join(g.store.get_meta("last_contract")["contract"]["context"])
    assert "scar over the left eyebrow" in ctx and "hair black" in ctx
    assert all(e["payload"].get("retcon") for e in authors(g, "details"))     # a rewrite is a retcon, never a silent overwrite
    assert g.store.verify()["ok"]


@pytest.mark.parametrize("bad", ["my sister's eyes", "looks like {npc}", "carrying 40 gold", "<script>x</script>", "", "x" * 400])
def test_appearance_cannot_smuggle_relatives_names_money_or_markup(bad):
    g = game()
    npc = next(e["short"] for e in g.state["entities"].values() if e.get("type") == "npc")
    r = g.play(f"/appearance {bad.format(npc=npc)}")
    assert "Recorded" not in r.text and not authors(g, "details")


def test_character_sheet_and_notes_are_the_players_and_never_sent_as_fact():
    g = game()
    assert "saved" in g.play("/character sheet Ren: a ferryman's child, quick with knots, slow to trust.").text
    g.play("/character note I have started to like this town")
    shown = g.play("/character").text
    assert "ferryman" in shown and "like this town" in shown and "Ren" in shown
    g.play("look around")
    sent = json.dumps(g.store.get_meta("last_contract")["contract"]) + N.campaign_block(N.NarrationContract(**g.store.get_meta("last_contract")["contract"]))
    assert "ferryman" not in sent and "like this town" not in sent
    for i in range(CH.CH["notes_cap"] + 3):
        g.play(f"/character note note number {i}")
    assert len(CH._lines(g, "identity")) == CH.CH["notes_cap"]


def test_identity_grows_through_play():
    g = game()
    before = g.play("/character").text
    for t in ["walk to the market", "walk to the forge", "walk to the well", "talk to the smith"]:
        g.play(t)
    after = g.play("/character").text
    n = lambda s: int(re.search(r"Places you know: (\d+)", s).group(1)) if "Places you know" in s else 0  # noqa: E731
    assert n(after) > n(before) and "What play has made of you" in after


def test_character_sheet_reopens_identically_and_replays(tmp_path):
    db = str(tmp_path / "c.db")
    g = game(db)
    for c in ("/pronouns she/her", "/appearance tall and thin", "/character sheet a ferryman's child", "/character note slow to trust"):
        g.play(c)
    g.play("walk to the well")
    g.store.db.commit()
    g2 = turn.Game.open(db, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g2.state["prose"][g2.pc] == g.state["prose"][g.pc]
    assert project.replay(g2.store.events())["prose"][g2.pc] == g.state["prose"][g.pc]
    assert g2.store.verify()["ok"] and g2.play("/character").text == g.play("/character").text


# ---------- D10b: a declared relative is not canon ----------

def _world_shape(g):
    ents = g.state["entities"]
    return (len(ents), sorted(ents), sum(1 for e in ents.values() if e.get("kin_of")), json.dumps(g.state.get("relations", {}), sort_keys=True, default=str))


def test_a_declared_relative_is_an_unverified_claim_not_a_person():
    g = game()
    g.play("walk to the market")
    smith_like = next(e for e in g.state["entities"].values() if e.get("type") == "npc")
    shape = _world_shape(g)
    seq = g.state["seq"]
    r = g.play(f"/character relative my brother is {smith_like['name']}")
    assert "claim" in r.text and "not a person in this world" in r.text
    assert _world_shape(g) == shape                                            # no entity, no kin link, no relation
    new = g.store.events(seq + 1)
    assert [e["kind"] for e in new] == ["author"] and new[0]["payload"]["section"] == "claims"
    assert new[0]["payload"]["patch"].startswith("unverified: ")
    assert POR.stage(g.state, smith_like["id"], g.pc) != "family"            # the named NPC is not family to the PC
    assert not CDX.kin_view(g.state, smith_like["id"])                         # and has no kin recorded because of the claim
    assert "not yet real" in g.play("/character").text


def test_a_declared_relative_never_reaches_the_narrator_as_established_family():
    g = game()
    g.play("/character relative my sister Aya lives in the south")
    g.play("look around")
    c = g.store.get_meta("last_contract")["contract"]
    sent = json.dumps(c) + N.campaign_block(N.NarrationContract(**c))
    assert "Aya" not in sent                                                   # not in the context, the details or the campaign block
    assert "Do not invent relatives" in N.campaign_block(N.NarrationContract(**{**c, "style": {**c["style"]}}))


def test_relative_claims_need_a_relation_and_are_capped():
    g = game()
    assert "Name the relation" in g.play("/character relative somebody").text and not authors(g, "claims")
    for i in range(CH.CH["claims_cap"] + 2):
        g.play(f"/character relative my cousin number {i}")
    assert len(CH._lines(g, "claims")) == CH.CH["claims_cap"]


def test_mutation_promoting_the_claim_to_an_entity_would_break_d10b(monkeypatch):
    """If the command made the relative real, the world-shape oracle above would see a new entity."""
    g = game()
    shape = _world_shape(g)
    real = CH._relative

    def promote(game_, val, request_id):
        r = real(game_, val, request_id)
        ent = {"id": "NPC-999999", "type": "npc", "name": "Aya", "short": "Aya", "pronoun": "she", "kin_of": game_.pc, "relation": "sister",
               "role": "local", "tier": "minor", "status": "alive", "loc": game_.state["entities"][game_.pc]["loc"]}
        seq = game_.state["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": game_.store.last_turn() + 1, "t_start": game_.state["clock"], "t_end": game_.state["clock"],
             "kind": "create_entity", "participants": [], "changes": [], "visibility": "private", **project.stamp(), "recorded_at": NOW(),
             "summary": "x", "salience": 0, "payload": {"entity": ent}}
        game_.state = project.apply(game_.state, e)
        return r
    monkeypatch.setattr(CH, "_relative", promote)
    g.play("/character relative my sister Aya")
    assert _world_shape(g) != shape


# ---------- no setup questions, read-only ----------

def test_no_question_is_asked_at_start_and_commands_are_optional():
    g = game()
    assert "?" not in g.store.recent_scenes(1)[0]["text"].split("Rules:")[0].split("People you may meet")[0][-200:]
    assert g.play("look around").kind == "turn" and not authors(g)           # nothing recorded unless the player chooses to
    assert "Unknown" not in g.play("/help").text and "/character" in g.play("/help").text


def test_mutation_without_the_pronoun_check_a_wrong_pronoun_passes(monkeypatch):
    g = game()
    g.play("look around")
    c = _contract_with(g, "she")
    segs = [P.Segment("narrate", "Ren sets his pack down.", "b1")]
    assert any(f.kind == "pc_pronoun" for f in N._validate(c, segs))
    monkeypatch.setattr(PRES, "check_pc_pronouns", lambda *a, **k: [])
    assert not any(f.kind == "pc_pronoun" for f in N._validate(c, segs))
