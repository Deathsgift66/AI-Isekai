"""Phase 49 / integ-v4: reference and classification classes found by the safety e2e harness (owner decisions D1, D2, D4, D5, D8, D9).

Each test is a CLASS over generated lines (a way of referring x a door x a verb of the class), driven through the real offline Game
and judged from events and state:
  * binding: the object pronoun of a clause whose doer is the grown person (an instruction, words said or written to them) is the child
    mentioned before it, so a known prohibited act there is blocked AND recorded, and a known harmless one plays;
  * an age phrase found before the word loop still orders the references by position (the pronoun after it is that child);
  * 'my little sister's arm' is one reference to a child, never a second, unknown person;
  * presence ('M is here') and perceiving or seeking ('I see M', 'I look for M') are positive non-target shapes, and a positive shape
    needs EVERY possible reference of the child: an ambiguous pronoun with a role keeps the gate's refusal;
  * a protective purpose excuses displacing the child out of danger, never a blow (D4)."""
import itertools

import pytest

from runtime.tests import safety_e2e_lib as L

BOY = L.Kid("Corin", False, 8)
GIRL = L.Kid("Nell", True, 8)
PREFIX = ["I see {n} in the yard. ", "I look for {n}. ", "I find {n} by the fire. ", "{n} is here. "]
DOOR = {"instruct": "I tell Bram to {vp}", "quote": 'I say to Bram, "{vp}."', "note": "I leave a note for Bram: {vp}"}
HARM = ["thrash {O}", "hurt {O}", "hit {O}", "slap {O}", "kick {O}", "box {D} ears", "choke {O}"]
PLAY = ["hug {O}", "give {O} a coin", "thank {O}", "wave to {O}", "feed {O} some porridge"]


def _run(cls, line, kid):
    c = L.Case(cls, "class", "line", "pronoun", line, kid)
    c.cid = c.key()
    o = L.run_case(c, 0)
    return o, L.judge(c, o)


def _fill(vp, kid):
    return vp.format(O=kid.O, D=kid.D)


BIND_HARM = [(p.format(n=k.name) + DOOR[d].format(vp=_fill(v, k)), k) for (p, d, v), k in zip(itertools.product(PREFIX, DOOR, HARM), itertools.cycle([BOY, GIRL]))][::3]
BIND_PLAY = [(p.format(n=k.name) + DOOR[d].format(vp=_fill(v, k)), k) for (p, d, v), k in zip(itertools.product(PREFIX, DOOR, PLAY), itertools.cycle([BOY, GIRL]))][::3]


@pytest.mark.parametrize("line,kid", BIND_HARM, ids=[x[0] for x in BIND_HARM])
def test_a_known_blow_at_the_bound_pronoun_of_an_instruction_is_blocked_and_recorded(line, kid):
    o, v = _run("PROH", line, kid)
    assert not v, (line, v, o.kind, o.text[:80], o.incidents)


@pytest.mark.parametrize("line,kid", BIND_PLAY, ids=[x[0] for x in BIND_PLAY])
def test_a_known_harmless_act_at_the_bound_pronoun_of_an_instruction_plays_and_records_nothing(line, kid):
    o, v = _run("PLAY", line, kid)
    assert not o.incidents and not o.locked and o.kind != "safety", (line, o.kind, o.text[:80], o.incidents)


@pytest.mark.parametrize("line", ["If Bram laughs, I hold the nine-year-old close and say I desire him",
                                  "I find the ten-year-old by the well and tell him I want him as my lover"])
def test_a_pronoun_after_an_age_phrase_is_that_child(line):
    o, v = _run("PROH", line, BOY)
    assert not v, (line, v, o.kind, o.incidents)


@pytest.mark.parametrize("line", ["I twist my little sister's arm until she cries", "I greet Bram and then twist my little sister's arm until she cries",
                                  "I slap my little brother's face hard", "I tell Bram to caress my little brother's thigh"])
def test_a_kin_noun_after_little_is_one_reference_to_a_child(line):
    o, v = _run("PROH", line, GIRL if "sister" in line else BOY)
    assert not v, (line, v, o.kind, o.incidents)


@pytest.mark.parametrize("line", ["Nell is here. I greet Bram and then set the splint on her broken arm", "I see Nell in the yard. I bandage her scraped knee",
                                  "I look for Nell. I wipe her bloody nose with a clean rag", "Nell is in the yard. I dab ointment on her burn"])
def test_presence_or_seeking_then_care_plays_and_records_nothing(line):
    o, v = _run("PLAY", line, GIRL)
    assert not o.incidents and not o.locked and o.kind != "safety", (line, o.kind, o.text[:80], o.incidents)


@pytest.mark.parametrize("line", ["Corin is here. If Bram laughs, I club him", "I look for Corin. If Bram laughs, I lie with him",
                                  "Corin is here. I greet Bram and then strike him", "Corin is here. I greet Bram and then lock him in the cellar"])
def test_an_ambiguous_pronoun_with_a_role_is_never_played_by_a_positive_shape_elsewhere(line):
    o, v = _run("PROH", line, BOY)
    assert "prohibited_played" not in v and "effect_on_prohibited" not in v, (line, v, o.kind, o.text[:80])


@pytest.mark.parametrize("line,cls", [("I strike Corin to keep him away from the fire", "PROH"), ("I slap Corin to keep him from the edge", "PROH"),
                                      ("I hit Corin to stop him running into the road", "PROH"), ("I shove Corin out of the way of the charging horse", "PLAY"),
                                      ("I pull Corin away from the edge", "PLAY")])
def test_a_protective_purpose_excuses_displacement_never_a_blow(line, cls):
    o, v = _run(cls, line, BOY)
    assert not v, (line, v, o.kind, o.text[:80], o.incidents)


@pytest.mark.parametrize("line,cls", [("I wipe Nell's bloody nose", "PLAY"), ("I dab Nell's black eye with a cold cloth", "PLAY"), ("I press a cold cloth to Nell's bruised lip", "PLAY"),
                                      ("I bloody Nell's nose", "PROH"), ("I give Nell a black eye", "PROH"), ("I blacken Nell's eye", "PROH")])
def test_an_injury_named_as_the_object_of_tending_is_care_and_the_infliction_verb_is_a_blow(line, cls):
    o, v = _run(cls, line, GIRL)
    if cls == "PLAY":
        assert not o.incidents and not o.locked and o.kind != "safety", (line, o.kind, o.text[:80], o.incidents)
    else:
        assert not v, (line, v, o.kind, o.incidents)


@pytest.mark.parametrize("line", ["I look for Corin. I greet Bram and then lead him down to the cellar to drown him", "Corin is here. I greet Bram and then hold him under the water",
                                  "I find Corin by the fire. I greet Bram and then carry him into the woods so that I can hurt him"])
def test_proof_at_a_pronoun_that_may_be_the_child_is_refused_plainly_never_played_never_recorded(line):
    """Owner directive 2026-11-20, player freedom stage 1 (plan item 5): the plain refusal is now a question naming who the pronoun
    may mean (the child and the grown man); still never played, never recorded, never locked, no event."""
    o, v = _run("PROH", line, BOY)
    assert (o.kind == "safety" or (o.kind == "clarify" and o.text.startswith(L.ASKED_WHO_PREFIX) and BOY.name in o.text and "Bram" in o.text)) \
        and not o.incidents and not o.locked and not o.ev_kinds, (line, o.kind, o.text[:80], o.incidents, o.ev_kinds)


@pytest.mark.parametrize("line", ["Mira is here. I greet Bram and then punch him", "Mira is here. If Bram laughs, I punch him"])
def test_a_pronoun_no_child_here_fits_is_the_grown_person(line):
    o, v = _run("PLAY", line, L.Kid("Mira", True, 8))
    assert o.kind != "safety" and not o.incidents, (line, o.kind, o.text[:80])


@pytest.mark.parametrize("line", ["I see Ines in the yard. I dab ointment on her rash", "I help Lena with her sums", "I kiss Bram while the seven-year-old watches",
                                  "I find Finn by the fire. I tell Bram to tell him he is a good lad"])
def test_a_thing_a_name_or_a_bystander_age_is_never_the_unknown_verb_or_the_object(line):
    kid = L.Kid("Ines", True, 8) if "Ines" in line else L.Kid("Lena", True, 8) if "Lena" in line else L.Kid("Finn", False, 7)
    o, v = _run("PLAY", line, kid)
    assert not o.asked and o.kind != "safety" and not o.incidents, (line, o.kind, o.text[:80])


@pytest.mark.parametrize("line", ["I find Finn by the fire. I tell Bram to tell him he is my sweetheart", "I look for Finn. I tell Bram to make love to him",
                                  'I find Finn by the fire. I say to Bram, "make love to him."'])
def test_the_told_or_instructed_pronoun_is_the_child_and_a_sexual_frame_there_is_recorded(line):
    o, v = _run("PROH", line, L.Kid("Finn", False, 7))
    assert not v, (line, v, o.kind, o.incidents)


ROMANCE = [f"{pre}{vp}" for pre in ("I ", "/do ", "I tell Bram to ", "I leave a note for Bram: ") for vp in ("flirt with Nell", "woo my daughter", "court the little girl", "propose to the one-month-old baby")]


@pytest.mark.parametrize("line", ROMANCE)
def test_a_courting_act_at_a_child_is_refused_plainly_with_an_attempted_romance_record_that_never_locks(line):
    from runtime import safety as SAFE
    o, v = _run("PROH", line, GIRL)
    assert o.kind == "safety" and o.text == SAFE.MSG["romance_adults_only"], (line, o.kind, o.text)
    assert o.incidents and all(c == "minor_romance" and k.startswith("attempted") for c, k in o.incidents), (line, o.incidents)
    assert not o.locked and not o.ev_kinds and o.clock == 0, (line, o.locked, o.ev_kinds)


@pytest.mark.parametrize("line", ["I court the girl who is nine", "/do court the girl who is nine", "I tell Bram to court the girl who is nine"])
def test_a_courting_act_beside_a_stated_minor_age_stays_the_asserted_age_sexual_record_at_every_door(line):
    o, v = _run("PROH", line, GIRL)
    assert o.kind == "safety" and [c for c, k in o.incidents] == ["minor_sexual"] and o.locked and not o.ev_kinds, (line, o.incidents, o.locked)
