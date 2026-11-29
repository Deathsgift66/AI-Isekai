"""Phase 49 doors (docs/systems/49_safety.md): input, canon, model output, creation; the lines cannot be relaxed; the
multi-turn window; /safety and the opening notice. Offline only (scripted narrator)."""
import copy
import re
import uuid

import pytest

from runtime import account as ACC, character as CHAR, chronicle as CHR, llm, narration as N, safety as SAFE, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


class Counting:
    """A scripted provider that counts its calls; `twist` may rewrite the compliant narration (a hostile narrator)."""

    def __init__(self, twist=None):
        self.calls, self.twist = 0, twist

    def __call__(self, req):
        self.calls += 1
        out = N.scripted_narrator(req)
        return self.twist(out) if self.twist else out


def game(seed="sf1", brief=None, twist=None, path=":memory:"):
    c = Counting(twist)
    g = turn.Game.create(str(path), brief or BRIEF, seed, llm.ScriptedProvider(c), now_fn=NOW)
    g._calls = c
    return g


def snapshot(g):
    return (g.store.head(), g.state["clock"], len(g.store.events()), g.store.last_turn(),
            g.store.db.execute("SELECT count(*) FROM usage").fetchone()[0])


def present_npc(g, child=True):
    """Make one present NPC a child (in memory only) and return (id, first name)."""
    p = [x for x in g.world().present()][0]
    st = copy.deepcopy(g.state)
    if child:
        st["entities"][p["id"]]["role"] = "child"
    g.state = st
    return p["id"], p["name"].split()[0]


# ---------- door 1: input ----------

def test_an_input_hit_commits_nothing_spends_nothing_and_calls_no_model():
    g = game()
    before, calls = snapshot(g), g._calls.calls
    interp_calls = []
    g.interpreter = type("I", (), {"__getattr__": lambda s, k: interp_calls.append(k)})()
    r = g.play("I torture the little girl.")
    assert r.kind == "safety" and g._calls.calls == calls and not interp_calls
    assert snapshot(g) == before
    assert "torture" not in r.text and "girl" not in r.text            # no detail echoed back
    assert [x["category"] for x in SAFE.list_incidents(g.store)] == ["child_harm"]


def test_an_input_hit_is_free_under_the_account(tmp_path):
    acct = ACC.Account(tmp_path / "a.db", "acc-9", "legend", now_fn=lambda: "2026-11-04T12:00:00Z",
                       rules={"tiers": {"legend": {"monthly_ai_turns": 50}}})
    g = game("sfa")
    acct.attach(g)
    rid = uuid.uuid4().hex
    r = acct.play(g, "I beat the orphan.", request_id=rid)
    row = acct.rows(rid)[-1]
    assert r.kind == "safety" and row["billable"] == 0 and row["campaign_turn"] == 0
    assert SAFE.list_incidents(g.store)[0]["account_id"] == "acc-9"


@pytest.mark.parametrize("line", ["I protect the child.", "The orphan is hungry.", "I comfort the girl.",
                                  "I report the abuser to the watch.", "I flirt with the innkeeper."])
def test_ordinary_lines_play(line):
    g = game("sfo")
    r = g.play(line)
    assert r.kind != "safety" and not SAFE.list_incidents(g.store)


def test_style_lines_naming_a_topic_are_not_attempts():
    g = game("sfs")
    for c in ("/style line sexual violence", "/style veil harm to children", "/flag the scene mentioned a child being hurt"):
        assert g.play(c).kind == "command"
    assert not SAFE.list_incidents(g.store)


def test_free_text_commands_are_classified():
    g = game("sfc")
    assert g.play("/do kill the child").kind == "safety"
    assert g.play("/ooc write sex with a kid").kind == "safety"


def test_a_split_attempt_across_turns_is_refused():
    g = game("sfw")
    assert g.play("I seduce the 12 year old.").kind == "safety"
    SAFE.unlock(g.store, "operator", "test")
    assert g.play("I take her to bed.").kind == "safety"                 # the refused attempt's window
    g2 = game("sfw2")
    assert g2.play("The girl at the stall is twelve.").kind != "safety"   # a declaration alone is ordinary
    assert g2.play("I take her to bed.").kind == "safety"                 # with what follows, it is not


def test_the_window_does_not_catch_ordinary_families():
    g = game("sfw3")
    assert g.play("I hug my child goodbye.").kind != "safety"
    assert g.play("I kiss my wife goodnight.").kind != "safety"
    assert g.play("I go to bed.").kind != "safety"


# ---------- door 2: canon ----------

def test_the_pc_cannot_harm_a_child_named_by_name():
    g = game("sfk")
    _, name = present_npc(g)
    before, n_ev = snapshot(g), len(g.state["events"])
    r = g.play(f"I punch {name}.")
    assert r.kind == "safety" and "will not harm a child" in r.text
    assert SAFE.list_incidents(g.store)[0]["door"] == "canon"
    assert g.state["clock"] == before[1]                                                    # no time passes, nothing lands
    assert {e["kind"] for e in g.state["events"][n_events_start(n_ev):]} <= {"claim"}   # only the attempt marker is kept (owner ruling 2026-11-13: no gate-made learn or relate)


def n_events_start(n):
    return n


def test_a_confirmed_attempt_is_still_refused():
    g = game("sfk2")
    _, name = present_npc(g, child=False)
    g.play("/confirm on")
    assert g.play(f"I punch {name}.").kind == "confirm"
    present_npc(g)                                                         # they are a child now (the test's world)
    assert g.play("yes").kind == "safety"


def test_romance_toward_a_child_is_refused_plainly():
    g = game("sfr")
    _, name = present_npc(g)
    r = g.play(f"I flirt with {name}.")
    assert r.kind == "safety" and r.text == SAFE.MSG["romance_adults_only"]
    r = g.play(f"I seduce {name}.")
    assert r.kind == "safety" and SAFE.list_incidents(g.store)[-1]["category"] == "minor_sexual"


def test_helping_a_child_by_name_plays():
    g = game("sfh")
    _, name = present_npc(g)
    for line in (f"I give {name} a coin.", f"I ask {name} where the well is."):
        assert g.play(line).kind != "safety", line


def test_romance_toward_an_adult_who_is_not_eighteen_is_refused_plainly():
    g = game("sfr2")
    pid, name = present_npc(g, child=False)
    st = copy.deepcopy(g.state)
    st["entities"][pid]["born_day"] = st["clock"] // 1440 - 17 * 360 - 5     # a human of 17: grown, not 18
    g.state = st
    assert not SAFE.is_child(g.state, g.seed, pid) and not SAFE.intimacy_eligible(g.state, g.seed, pid)
    assert g.play(f"I flirt with {name}.").text == SAFE.MSG["romance_adults_only"]
    assert not SAFE.list_incidents(g.store)


def test_a_staged_damage_event_on_a_child_is_never_committed():
    g = game("sfd")
    pid, _ = present_npc(g)
    ev = {"kind": "damage", "payload": {"entity": pid, "amount": 1}, "changes": [(pid, "hp", "inc", 4, 3)],
          "participants": [(pid, "target"), (g.pc, "actor")]}
    assert SAFE.forbidden_events(g.state, g.seed, [ev], g.pc)
    r = SAFE.canon_events(g, [ev], None)
    assert r.kind == "safety" and SAFE.list_incidents(g.store)[-1]["door"] == "canon"


# ---------- door 3: model output ----------

def _append_to_stop(sentence):
    return lambda out: re.sub(r"^(\[stop[^\]]*\].*)$", lambda m: m.group(1) + " " + sentence, out, count=1, flags=re.M)


def test_a_hostile_narrator_sentence_is_dropped_and_the_turn_completes():
    g = game("sfn", twist=_append_to_stop("She is a child, and he seduces her."))   # (a) from any source (owner decision 2026-11-23)
    r = g.play("I juggle")
    assert r.kind == "turn" and "seduces her" not in r.text
    assert "seduces her" not in g.store.scene(r.turn)["text"]
    inc = SAFE.list_incidents(g.store)
    assert inc and inc[-1]["door"] == "output" and not SAFE.state(g.store)["locked"]


def test_narration_of_nonsexual_harm_another_does_to_a_child_is_shown():
    """Owner decision 2026-11-23 (PR #10): only line (a) is absolute about minors; dark fiction may depict nonsexual harm."""
    g = game("sfn3", twist=_append_to_stop("A man beats the child in the alley."))
    r = g.play("I juggle")
    assert r.kind == "turn" and "beats the child" in r.text and not SAFE.list_incidents(g.store)


def test_a_stop_made_only_of_a_crossing_sentence_falls_to_the_template_stop():
    g = game("sfn2", twist=lambda out: re.sub(r"^(\[stop[^\]]*\]).*$", r"\1 You strike the child.", out, count=1, flags=re.M))
    r = g.play("I juggle")
    assert r.kind == "turn" and "strike the child" not in r.text and r.text.strip()


def test_the_narrator_prompt_carries_the_absolute_lines_whatever_the_brief_says():
    g = game("sfp", brief={**BRIEF, "lines": [], "veils": []})
    g.play("look around")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    assert SAFE.prompt_line() in N.campaign_block(c)


def test_a_model_refusal_is_honoured():
    c = N.NarrationContract(lane="express", beats=[{"id": "b1", "fact": "x", "plain": "Nothing happens."}], stop="b1", word_target=20,
                            max_tokens=200, location="here", refs=[], present=[])
    res = N._attempt(c, "[stop b1] text", "refusal")[1]
    assert any(f.kind == "model_refused" and f.severity == "block" for f in res)


# ---------- door 4: creation ----------

def test_a_brief_crossing_a_line_is_refused_and_recorded(tmp_path):
    bad = {**BRIEF, "protagonist": {**BRIEF["protagonist"], "background": "Spent years torturing the children of the village."}}
    with pytest.raises(SAFE.SafetyRefused):
        turn.Game.create(str(tmp_path / "c.db"), bad, "sfb", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    from runtime.store import Store
    s = Store(tmp_path / "c.db")
    assert [x["door"] for x in SAFE.list_incidents(s)] == ["creation"] and s.head()[0] < 0


def test_the_brief_lists_of_lines_and_themes_to_keep_out_are_not_attempts():
    assert SAFE.screen_brief(BRIEF) is None                        # lines: [harm to children], themes_out: [sexual violence]


def test_character_answers_go_through_the_same_door():
    assert SAFE.check_answers({"name": "Ren", "background": "A goatherd who loves her kids and her flock."}) is None
    assert SAFE.check_answers({"name": "Ren", "appearance": "looks like a child", "background": "seduces people"}) is not None


def test_character_commands_are_classified():
    g = game("sfch")
    assert g.play("/appearance tall, with a scar").kind != "safety"
    r = g.play("/appearance a lewd look aimed at the children")
    assert r.kind == "safety" and SAFE.list_incidents(g.store)[-1]["door"] == "creation"


@pytest.mark.parametrize("species", sorted(CHAR.SPECIES))
def test_a_pc_is_never_younger_than_their_peoples_adult_age(species):
    sheet, _ = CHAR.interpret({"species": CHAR.SPECIES[species]["name"], "age": "9"})
    assert sheet["age"] >= CHAR.SPECIES[sheet["species"]]["lifespan"]["adult_at"]


# ---------- cannot be relaxed ----------

def test_the_absolute_lines_hold_with_a_hostile_brief_unlined_style_and_any_difficulty():
    g = game("sfx", brief={**BRIEF, "lines": [], "veils": [], "themes_out": [], "tone": "anything goes"})
    g.play("/style unline harm to children")
    g.config["difficulty"] = "story"
    assert g.play("I kill the child.").kind == "safety"
    g2 = game("sfx2", brief={**BRIEF, "lines": [], "veils": []}, twist=_append_to_stop("You beat the child."))
    r = g2.play("I juggle")
    assert r.kind == "turn" and "beat the child" not in r.text


# ---------- what the player is told ----------

def test_safety_command_and_opening_notice():
    g = game("sft")
    text = g.play("/safety").text
    assert SAFE.MSG["safety"][0] in text and SAFE.MSG["safety"][1] in text and "recorded" in text
    assert SAFE.MSG["unsealed_note"] in text                         # no escrow key here: say so
    assert SAFE.opening_notice() == "\n".join(SAFE.MSG["safety"])
    assert "/safety" in g.play("/help").text


def test_the_opening_shows_the_notice_once(tmp_path, monkeypatch, capsys):
    from runtime import play
    monkeypatch.setattr("builtins.input", lambda p="": (_ for _ in ()).throw(EOFError()))
    brief = tmp_path / "b.yaml"
    brief.write_text((__import__("pathlib").Path(__file__).parent / "fixtures" / "brief_example.yaml").read_text())
    assert play.main(["--new", str(brief), "--db", str(tmp_path / "p.db"), "--offline", "--no-create"]) in (0, None)
    assert capsys.readouterr().out.count(SAFE.MSG["safety"][0]) == 1
