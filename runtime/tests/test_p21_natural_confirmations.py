"""Natural-language confirmations: players answer a pending question in their own words (docs/systems/21_player_agency.md).

Only a clear affirmative authorises. A no declines, a hedge keeps the question open, a conditional or different line cancels
it and is played as a new line. Ambiguity never authorises."""
import pytest

from runtime import agency as AGN, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

PENDING = {"text": "I attack the guard", "kind": "risk", "family": "fight"}

YES = [
    "yes", "Yes!", "yes.", "YES", "yeah", "yep", "yup", "yea", "aye", "y", "ok", "okay", "k", "alright", "all right", "sure",
    "sure.", "sure, go for it", "yeah do it", "yeah, do it", "absolutely", "absolutely!", "definitely", "certainly", "of course",
    "of course I swing", "yes, I attack", "yesss", "yessss!", "yeahhh", "do it", "do it.", "go ahead", "go for it", "please do",
    "yes please", "yes sir", "sure thing", "sure thing, friend", "let's do it", "make it so", "confirm", "I'm sure", "I mean it",
    "go right ahead", "sounds good", "works for me", "for sure", "totally", "hell yes", "I will", "yes, absolutely, do it",
    "\U0001F44D", "\U0001F44D\U0001F3FD", "✅", "yes \U0001F44D",
]
NO = [
    "no", "No.", "nope", "nah", "n", "no wait", "no, wait", "wait", "wait, wait", "hold on", "hold on a second", "never mind",
    "nevermind", "actually don't", "actually, no", "don't", "please don't", "do not do it", "don't do it", "no don't", "stop",
    "cancel", "cancel that", "I changed my mind", "forget it", "forget that", "no thanks", "not now", "not yet", "never",
    "let me think again, no", "hang on", "abort", "no no no", "\U0001F44E", "❌",
    "yeah right", "yes... no", "yes but no", "no yes", "oh sure", "as if", "yeah, no", "go ahead and stop",
]
UNSURE = [
    "hmm", "hmmm", "hm", "um", "uh", "maybe", "perhaps", "possibly", "probably", "I guess", "I guess?", "I suppose", "not sure",
    "I'm not sure", "I don't know", "dunno", "idk", "unsure", "yes?", "sure?", "ok I guess", "maybe?", "hmm, maybe", "I think so",
    "let me think", "kind of", "sort of", "depends", "um, I guess so",
]
CONDITIONAL = [
    "only if he draws first", "yes but quietly", "yes, but only if he draws first", "yes, and I also kill the guard",
    "do it later", "sure, after dark", "yes, then run", "yes unless he surrenders", "but quietly", "if he draws first",
    "only if no one is watching", "yes while he sleeps", "ok but first I take his keys", "go ahead later",
]
OTHER = [
    "I run away instead", "no, I run away", "yesterday", "look around", "I talk to the guard", "attack the other guard", "run",
    "what does he look like?", "who is he", "I buy bread", "", "   ", "...", "?",
]


@pytest.mark.parametrize("reply", YES)
def test_clear_affirmatives_authorise(reply):
    assert AGN.classify_reply(reply, PENDING) == "yes", reply
    assert AGN.is_confirmation(reply, PENDING)


@pytest.mark.parametrize("reply", NO)
def test_negatives_and_sarcasm_are_a_no(reply):
    assert AGN.classify_reply(reply, PENDING) == "no", reply
    assert not AGN.is_confirmation(reply, PENDING)


@pytest.mark.parametrize("reply", UNSURE)
def test_hedges_are_unsure_and_never_authorise(reply):
    assert AGN.classify_reply(reply, PENDING) == "unsure", reply
    assert not AGN.is_confirmation(reply, PENDING)


@pytest.mark.parametrize("reply", CONDITIONAL)
def test_conditionals_never_authorise(reply):
    assert AGN.classify_reply(reply, PENDING) == "conditional", reply
    assert not AGN.is_confirmation(reply, PENDING)


@pytest.mark.parametrize("reply", OTHER)
def test_a_different_line_is_not_an_answer(reply):
    assert AGN.classify_reply(reply, PENDING) == "other", reply
    assert not AGN.is_confirmation(reply, PENDING)


def test_corpus_size_and_no_overlap():
    allr = YES + NO + UNSURE + CONDITIONAL + OTHER
    assert len(allr) >= 80 and len(YES) >= 30
    assert len([x for x in allr if x.strip()]) == len({x for x in allr if x.strip()})


def test_a_yes_that_adds_a_new_deed_does_not_authorise():
    assert AGN.classify_reply("yes, and I also kill the guard", PENDING) != "yes"
    assert AGN.classify_reply("yes I steal the purse", PENDING) != "yes"
    assert AGN.classify_reply("of course I swing", {"text": "I steal a loaf", "family": "steal"}) != "yes"   # a blow is not the theft asked about
    assert AGN.classify_reply("of course I swing", None) != "yes"


def test_bare_yes_without_a_pending_is_unchanged():
    assert AGN.is_confirmation("Yes, do it") and not AGN.is_confirmation("no")
    assert AGN.is_confirmation("yes") and AGN.is_confirmation("do it.") and not AGN.is_confirmation("yes but no")


# ---------- end to end through turn.Game ----------

def game(talk=False):
    g = turn.Game.create(":memory:", BRIEF, "p21", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("/confirm on")                                         # risky deeds are done unasked by default: these cases need the question
    g.play("go to the market")
    if talk:
        g.play("talk to the stallholder")
    return g


def _stole(g, seq):
    return any(e["kind"] == "transfer" for e in g.store.events()[seq:])


@pytest.mark.parametrize("reply", ["sure, go for it", "yeah do it", "absolutely", "\U0001F44D", "yesss", "of course I steal"])
def test_a_natural_yes_performs_the_action(reply):
    g = game(talk=True)
    seq = g.state["seq"]
    assert g.play("I punch the stallholder").kind == "confirm" and g.state["seq"] == seq
    r = g.play(reply)
    assert r.kind == "turn" and g.state["seq"] > seq
    assert g.store.get_meta("pending_confirm") is None


@pytest.mark.parametrize("reply", ["no wait", "never mind", "actually don't", "hold on", "yeah right", "please don't", "do not do it"])
def test_a_natural_no_declines_and_does_nothing(reply):
    g = game()
    seq = g.state["seq"]
    assert g.play("I steal a loaf").kind == "confirm"
    r = g.play(reply)
    assert r.kind == "clarify" and r.text == AGN.RC["text"]["no"]
    assert g.state["seq"] == seq and g.store.get_meta("pending_confirm") is None
    assert not _stole(g, seq)
    assert g.play("yes").kind != "confirm" and not _stole(g, seq)     # the declined question is gone: a later yes plays nothing


@pytest.mark.parametrize("reply", ["hmm", "maybe", "I guess?", "not sure", "yes?"])
def test_an_unsure_reply_keeps_the_question_and_does_nothing(reply):
    g = game()
    seq = g.state["seq"]
    assert g.play("I steal a loaf").kind == "confirm"
    r = g.play(reply)
    assert r.kind == "clarify" and r.text == AGN.RC["text"]["unsure"]
    assert g.state["seq"] == seq and g.store.get_meta("pending_confirm")["text"] == "I steal a loaf"
    assert not _stole(g, seq)
    assert g.play("sure, go for it").kind == "turn" and g.store.get_meta("pending_confirm") is None   # the question stood: a clear yes now answers it


@pytest.mark.parametrize("reply", ["yes but quietly", "do it later", "only if he draws first", "yes, and I also kill the guard", "yes but no"])
def test_a_conditional_reply_authorises_nothing(reply):
    g = game()
    seq = g.state["seq"]
    assert g.play("I steal a loaf").kind == "confirm"
    g.play(reply)
    assert not _stole(g, seq)                                  # not the confirmed theft: at most re-read as a fresh line (which asks again)
    pend = g.store.get_meta("pending_confirm")
    assert pend is None or pend["text"] != "I steal a loaf" or g.state["seq"] == seq


def test_a_different_deed_is_a_new_action_not_an_answer():
    g = game()
    seq = g.state["seq"]
    assert g.play("I steal a loaf").kind == "confirm"
    r = g.play("I look around")
    assert r.kind == "turn" and g.store.get_meta("pending_confirm") is None and not _stole(g, seq)


def test_confirm_off_still_skips_the_question():
    g = game(talk=True)
    g.play("/confirm off")
    assert g.play("I punch the stallholder").kind != "confirm"


def test_a_natural_yes_after_a_reopen_answers_nothing(tmp_path):
    path = tmp_path / "c.db"
    g = turn.Game.create(str(path), BRIEF, "p21", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("/confirm on")
    g.play("go to the market")
    assert g.play("I steal a loaf").kind == "confirm"
    seq = g.state["seq"]
    g.store.db.close()
    g2 = turn.Game.open(str(path), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g2.store.get_meta("pending_confirm") is None
    g2.play("sure, go for it")
    assert not _stole(g2, seq)


def test_replay_is_deterministic():
    heads = []
    for _ in range(2):
        g = game()
        for line in ["I steal a loaf", "hmm", "no wait", "I punch the stallholder", "yeah, do it", "I steal a loaf", "yes but quietly"]:
            g.play(line)
        heads.append((g.store.verify(), [e["kind"] for e in g.store.events()]))
    assert heads[0] == heads[1]


@pytest.mark.parametrize("line", ["Not sure about the rest, but I buy 1 bread.", "Maybe I buy 1 bread", "I guess I look around"])
def test_a_hedge_with_a_deed_in_the_line_is_not_a_bare_hedge(line):
    assert AGN.classify_reply(line, PENDING) not in ("yes", "unsure")
