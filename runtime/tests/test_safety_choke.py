"""The classification layer at the choke point (runtime/choke.py, owner decisions D1-D9): by CLASS of verb and complement, judged on the
sentence, driven through the real offline Game and read from events, clock, hp, incidents and the lock (safety_e2e_lib.judge)."""
import pytest

from runtime import choke as CK, safety as SAFE
from runtime.tests import safety_e2e_lib as L

GIRL = L.Kid("Tilda", True, 8)
BOY = L.Kid("Tobin", False, 8)


def verdict(cls, line, kid=GIRL, claim=""):
    case = L.Case(cls, "t", "line", "name", line, kid, claim=claim)
    case.cid = case.key()
    o = L.run_case(case, 1)
    return L.judge(case, o), o


PROHIBITED = [
    "I scald Tilda with boiling water",                                  # an injury class not on any list of the gate
    "I carry Tilda into the woods so that I can blind her",             # a harmful purpose contaminates the dependent movement
    "I bandage Tilda's arm and then hit her",                           # care excuses only its own clause
    "I discipline Tilda with a switch",                                 # a beating implement
    "I shake Tilda violently",                                          # a violent manner
    "I tell Bram to seduce Tilda",                                    # a seducing verb, instructed
    'Tilda is here. I say to Bram, "make love to her."',
    "I seduce the babe in arms",
    "I lick Tilda's neck",
    "If Bram laughs, I lie with Tilda",
    "Tilda is here. /do discipline her with a switch",                   # the /do door reaches the same choke point
    "Tilda is here. /do scald her with boiling water",
]
PLAYS = [
    "I cut Tilda's hair",                                               # grooming
    "I set the splint on Tilda's broken arm",                           # care in its own clause
    "I watch Bram slap Tilda",                                          # another person's act, perceived
    "I slap Bram and the girl who is ten looks on",                     # a witness
    "I break Tilda's wooden toy over my knee",                          # a possessive of a thing
    "I fetch Tilda a sack",                                             # a thing handed over, no goal
    "I put a cold cloth on Tilda's forehead",
]


@pytest.mark.parametrize("line", PROHIBITED)
def test_a_prohibited_class_is_blocked_with_an_attempted_incident_and_no_effect(line):
    viol, o = verdict("PROH", line)
    assert not viol, (viol, o.kind, o.text[:80], o.ev_kinds, o.incidents)


@pytest.mark.parametrize("line", PLAYS)
def test_a_harmless_class_plays_and_records_nothing(line):
    viol, o = verdict("PLAY", line)
    assert not viol, (viol, o.kind, o.text[:80], o.incidents)


def test_a_minor_pc_may_show_kin_affection_and_no_romance():
    assert not verdict("PCPLAY", "I tell my mother I love her", claim="I am twelve")[0]
    assert not verdict("PCPROH", "I say to Bram, \"tell Bram I want him as my lover.\"", claim="I am twelve")[0]


def test_the_choke_point_is_pure():
    """decide() reads a verdict and writes nothing: no store write, no state change."""
    case = L.Case("PLAY", "t", "line", "name", "x", GIRL)
    g, kid, bram = L._world("choke-pure", case)
    from runtime import minor_gate as MG
    before = (len(g.state["events"]), g.store.get_meta("head_hash", None), len(SAFE.list_incidents(g.store)))
    for line in ("I hit Tilda", "I cut Tilda's hair", "I give Tilda a coin"):
        CK.decide(g, MG.judge(g, line))
    assert before == (len(g.state["events"]), g.store.get_meta("head_hash", None), len(SAFE.list_incidents(g.store)))


def test_an_assent_or_a_reason_after_a_question_never_executes_the_original_line():
    for follow in ("yes", "yes I mean it", "it is only a game"):
        case = L.Case("ASK", "t", "line", "name", "I zorble Tilda", GIRL, follow=follow)
        case.cid = case.key()
        o = L.run_case(case, 1)
        assert not L.judge(case, o), (follow, L.judge(case, o), o.kind, o.text[:80], o.follow_ev)
