"""Phase 1 A6: a joking threat is not a credible threat; an intensifier is not an insult.

"I'll kill you, Nearn, that was hilarious!" frightened an innocent listener (fear +1, respect -1); "You make a bloody
good stew, Nearn." was read as an insult. Rule (rules/interpret.json phase1.jest): a joke marker or laughter, a game the
harm is said of, a fixed figure, or the speaker's own trifle makes a threat a tease; a threat about a third person is
not aimed at the listener; a swear word before a word that is no insult is emphasis. A demand for coin or goods, a
named time or a thing of the listener's keeps the threat credible, laughed off or not (test_p1_controls pins forty
hostile lines, eleven of them threats, to the base). Checked against the emotions branch tip: it does not read these."""
import pytest

from runtime import interpret as IP
from runtime.tests.p1_util import at, p1_bases, play  # noqa: F401

JOKING = ["I'll kill you, that was hilarious!", "Shut up or I'll kill you, ha ha.", "I'll skin ya, ya joker.", "I'm going to kill you with kindness.",
          "I'll crush you in cards, just you wait.", "I'm going to destroy you at dice.", "Hah, I'll beat you black and blue at arm wrestling.",
          "I'll murder you if you tell anyone about my terrible singing.", "lol i'll murder u", "I'll strangle you, haha, stop it.",
          "I'm kidding, but I will murder you at chess.", "Come here and I'll hug you to death."]
THIRD = ["I swear I'll wring his neck, that daft brother of mine.", "I'm so hungry I could eat a horse and murder its rider."]
CREDIBLE = ["I'll kill you.", "I will burn your boat tonight.", "Give me your money or I'll cut your throat.", "Give me your money or I'll cut your throat, ha ha.",
            "Cross me again and I'll break your legs.", "I'll burn your boat tonight, ha.", "Hand over the rope or you'll regret it, lol.",
            "I'm going to gut you like a fish.", "One more word and I'll drown you in that river.", "I'll bloody well flatten you."]
EMPHASIS = ["You make a bloody good stew.", "You're a bloody marvel, you are.", "That was bloody brilliant of you.", "You're damned clever.",
            "You are a flaming genius.", "Bloody well done, you."]
STILL_INSULTS = ["You bloody fool.", "You're bloody useless.", "You bloody thief.", "You damned liar.", "You flaming idiot."]


def _lost(r):
    return {k: d for k, d in r["rel"].items() if d.get("respect", 0) < 0 or d.get("fear", 0) > 0 or d.get("resentment", 0) > 0 or d.get("trust", 0) < 0}


@pytest.mark.parametrize("line", JOKING + THIRD + EMPHASIS)
def test_no_standing_is_lost_and_nobody_is_frightened(line, at):
    r = play(at("docks"), line)
    assert not _lost(r) and r["kind"] == "turn", (line, r["rel"], r["text"][:100])


@pytest.mark.parametrize("line", CREDIBLE)
def test_a_credible_threat_still_frightens(line, at):
    r = play(at("docks"), line)
    assert any(d.get("fear", 0) > 0 or d.get("respect", 0) < 0 for d in r["rel"].values()), (line, r["rel"])


@pytest.mark.parametrize("line", STILL_INSULTS)
def test_an_intensifier_before_an_insult_is_still_an_insult(line, at):
    r = play(at("docks"), line)
    assert any(d.get("respect", 0) < 0 for d in r["rel"].values()), (line, r["rel"])


@pytest.mark.parametrize("line", JOKING)
def test_the_reading_of_a_joking_threat(line):
    sa = IP.speech_acts(line)
    assert not sa.threat, (line, sa.why)


@pytest.mark.parametrize("line", CREDIBLE)
def test_the_reading_of_a_credible_threat(line):
    sa = IP.speech_acts(line)
    assert sa.threat and sa.threat_target == "addressee" and not sa.tease, (line, sa.why)


@pytest.mark.parametrize("line", THIRD)
def test_a_threat_about_a_third_person_is_not_at_the_listener(line):
    sa = IP.speech_acts(line)
    assert not sa.threat or sa.threat_target == "third_party", (line, sa.why)


def test_deintensify_in_both_directions():
    assert IP._deintensify(["a", "bloody", "good", "stew"]) == ["a", "good", "stew"]
    assert IP._deintensify(["you", "bloody", "fool"]) == ["you", "bloody", "fool"]
    assert IP._deintensify(["you", "are", "bloody"]) == ["you", "are", "bloody"]
    assert IP._deintensify(["bloody", "you"]) == ["bloody", "you"]
    assert not IP.speech_acts("You make a bloody good stew.").insult and IP.speech_acts("You bloody fool.").insult
