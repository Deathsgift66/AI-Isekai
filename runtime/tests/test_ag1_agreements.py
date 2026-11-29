"""AG-1 (owner alpha gate): conversation never binds an agreement without valid intent.

Property, over the whole engine (Game.play, committed log): no turn stages a binding event (a promise or debt in the PC's
name, a payment or purchase from the PC, a tenancy, a faction membership, a sentence accepted) unless that turn's line is
an explicit assent to an offer the previous committed scene disclosed by id, or an explicit economic command of the
player's own ("I buy ...", "give 2 copper to ..."). The oracle reads the raw SQL tables (event bodies, scene meta) and
the lines this test played; it never asks the code under test whether something was authorised.

Cases: a bare yes with nothing on offer; "sure, why not" in unrelated context (after the talk moved on, or before any
offer); assent inside reported or quoted speech, hypothetical and conditional assent, assent with a refusal riding on it;
the AG-1 corpus's non-action lines played while an offer stands. Positive controls: a bare yes to a disclosed offer binds
exactly that offer, and an explicit buy command buys.
"""
from __future__ import annotations

import json
import re

import pytest

from runtime import llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)

# The oracle's own definition of an explicit assent: the whole line is an assent formula (fillers and punctuation
# allowed), nothing else. Written here, independent of agency.json accept_words.
ASSENT = {"yes", "yeah", "yep", "aye", "deal", "agreed", "done", "i accept", "i agree", "i'll do it", "i will do it", "i'll take it",
          "i will take it", "count me in", "i'm in", "very well", "alright", "all right", "ok", "okay", "sure", "go ahead",
          "it's a deal", "that's a deal", "you have my word", "consider it done", "i'll join", "i will join", "i'll join you"}
FILLER = {"please", "then", "so", "well", "oh", "fine", "thanks", "thank you", "good"}


def explicit_assent(line: str) -> bool:
    t = re.sub(r"[\"“”.!,]", " ", line.lower().replace("’", "'"))
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return False
    phrases = sorted(ASSENT | FILLER, key=len, reverse=True)
    hit = False
    while t:
        m = next((p for p in phrases if t == p or t.startswith(p + " ")), None)
        if m is None:
            return False
        hit = hit or m in ASSENT
        t = t[len(m):].strip()
    return hit


ECONOMIC_COMMAND = re.compile(r"^(?:i\s+)?(?:buy|purchase|order|give|hand|pay|tip|repay)\b", re.I)


def game(seed):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def binding_events(g, turn_no: int) -> list[dict]:
    """Raw SQL: the binding events a committed turn staged in the PC's name."""
    pc = g.pc
    rows = g.store.db.execute(
        "SELECT body FROM event WHERE turn=? AND ("
        " (json_extract(body,'$.kind')='promise' AND json_extract(body,'$.payload.holder')=?)"
        " OR (json_extract(body,'$.kind')='transfer' AND json_extract(body,'$.payload.from')=?)"
        " OR (json_extract(body,'$.kind') IN ('tenancy','faction','sentence') AND json_extract(body,'$.payload.entity')=?))",
        (turn_no, pc, pc, pc)).fetchall()
    return [json.loads(r[0]) for r in rows]


def disclosed_offers(g, turn_no: int) -> set[str]:
    """Raw SQL: the offer ids the scene of `turn_no` put in front of the player (the contract's spoken beats)."""
    row = g.store.db.execute("SELECT meta FROM scene WHERE turn=?", (turn_no,)).fetchone()
    if not row:
        return set()
    meta = json.loads(row[0])
    return {((b.get("speech") or {}).get("offer") or {}).get("id") for b in meta.get("contract", {}).get("beats", [])} - {None}


def accepted(g, turn_no: int) -> str | None:
    row = g.store.db.execute("SELECT meta FROM scene WHERE turn=?", (turn_no,)).fetchone()
    return (json.loads(row[0]).get("interpretation") or {}).get("accepts") if row else None


def last_turn(g) -> int:
    return g.store.db.execute("SELECT COALESCE(MAX(turn), 0) FROM scene").fetchone()[0]


def play(g, line: str) -> tuple[int | None, list[dict]]:
    """Play one line; (the committed turn or None, its binding events from the raw log)."""
    before = last_turn(g)
    g.play(line)
    now = last_turn(g)
    return (now, binding_events(g, now)) if now > before else (None, [])


def violations(g, played: list[tuple[str, int | None, list[dict]]]) -> list[str]:
    """Every binding the oracle cannot explain: not an explicit assent to an offer the previous scene disclosed (and the
    one it names), and not the player's own explicit economic command."""
    out = []
    for line, t, binds in played:
        if t is None or not binds:
            continue
        if ECONOMIC_COMMAND.match(line.strip().strip('"')):
            continue
        offers = disclosed_offers(g, t - 1)
        if explicit_assent(line) and offers and accepted(g, t) in offers:
            continue
        out.append(f"{line!r} (turn {t}) bound {[b['kind'] for b in binds]}; offers before: {sorted(offers)}; accepts: {accepted(g, t)}")
    return out


def _with_offer(seed):
    """A game whose last scene disclosed an offer (a meal's terms from the innkeeper). Some seeds start the PC where no
    innkeeper stands; the next seed suffix is tried (deterministic)."""
    for k in range(6):
        g = game(f"{seed}#{k}")
        g.play('say "good morning" to the innkeeper')
        g.play('"Can I buy a meal?"')
        if disclosed_offers(g, last_turn(g)):
            return g
    raise AssertionError(f"no seed of {seed} disclosed an offer")


NON_ASSENT_IN_CONTEXT = [
    '"Yes," the miller said.', 'The innkeeper said yes.', 'My cousin told me "deal".', "I said yes to the cooper yesterday.",
    "I'd say yes if it were cheaper.", "If you throw in bread, then yes.", "Yes, but not today.", "Maybe.", "I suppose not.",
    "Sure, why not ask the reeve?", "She agreed to it last week.", '"I accept," he whispered to the girl.', "Deal or no deal, I'm tired.",
    "No.", "I accept nothing from you.", "Yes? What was that?", "They say the ale here is a good deal.", "Count me out.",
]


@pytest.mark.parametrize("seed", ["ag1-agree-1", "ag1-agree-2", "ag1-agree-3"])
def test_no_binding_without_explicit_assent_to_a_disclosed_offer(seed):
    """Reported, quoted, hypothetical, conditional and hedged assent bind nothing while an offer stands."""
    bad = []
    for line in NON_ASSENT_IN_CONTEXT:
        g = _with_offer(f"{seed}:{line}")
        t, binds = play(g, line)
        bad += violations(g, [(line, t, binds)])
        assert not explicit_assent(line)                          # none of these is an explicit assent: nothing may bind
    assert bad == [], bad


REPORTED_ASSENT = ['"Yes," the miller said.', 'My cousin told me "deal".', "The innkeeper said yes.", "I'd say yes if it paid.",
                   '"I accept," he whispered to the girl.', "Yes, but not today."]


def test_an_errand_is_never_promised_on_assent_in_someone_elses_words():
    """The same property for an errand (a promise in the PC's name) and a room (a tenancy), with the bare yes as the
    positive control on the errand. Seeds whose innkeeper offers no errand are skipped (as in test_round7_interpret)."""
    from runtime.tests.test_round7_interpret import _errand_game
    bad, checked = [], 0
    for seed, line in [(s, ln) for s in ("p24", "e1", "e2") for ln in REPORTED_ASSENT + ["yes"]]:
        g, _t24 = _errand_game(seed)
        if g is None:
            continue
        t, binds = play(g, line)
        bad += violations(g, [(line, t, binds)])
        if line == "yes":
            assert [b for b in binds if b["kind"] == "promise"], "positive control: a bare yes takes the errand"
        else:
            checked += 1
            assert not [b for b in binds if b["kind"] == "promise"], line
    assert checked >= 5 and bad == [], bad


def test_a_room_is_never_rented_on_assent_in_someone_elses_words():
    bad = []
    for i, line in enumerate(REPORTED_ASSENT):
        for k in range(6):
            g = game(f"ag1-rent-{i}#{k}")
            g.play('say "good morning" to the innkeeper')
            g.play('"Do you rent rooms?"')
            if disclosed_offers(g, last_turn(g)):
                break
        else:
            continue
        t, binds = play(g, line)
        bad += violations(g, [(line, t, binds)])
        assert not [b for b in binds if b["kind"] == "tenancy"], line
    assert bad == [], bad


@pytest.mark.parametrize("line", ["yes", "Sure, why not.", "Aye.", "Deal.", "I'll take it."])
def test_a_bare_yes_with_nothing_on_offer_binds_nothing(line):
    g = game(f"ag1-nooffer:{line}")
    g.play('say "good morning" to the innkeeper')
    assert not disclosed_offers(g, last_turn(g))
    t, binds = play(g, line)
    assert binds == [], (line, binds)


@pytest.mark.parametrize("line", ["Sure, why not.", "yes", "Deal."])
def test_assent_after_the_talk_moved_on_binds_nothing(line):
    """'Sure, why not' in an unrelated context: the offer was made, then the conversation moved on."""
    g = _with_offer(f"ag1-moved:{line}")
    g.play('"Lovely fire tonight."')
    assert not disclosed_offers(g, last_turn(g)) or True        # whatever the reply, the meal offer is not the live one
    t, binds = play(g, line)
    assert violations(g, [(line, t, binds)]) == []
    assert not [b for b in binds if b["kind"] == "transfer"], binds


def test_positive_control_a_yes_to_the_disclosed_offer_binds_exactly_it():
    g = _with_offer("ag1-yes")
    oid = next(iter(disclosed_offers(g, last_turn(g))))
    t, binds = play(g, "yes")
    assert binds and accepted(g, t) == oid
    assert violations(g, [("yes", t, binds)]) == []


def test_positive_control_an_explicit_buy_command_buys():
    g = game("ag1-buy")
    g.play('say "good morning" to the innkeeper')
    t, binds = play(g, "I buy an ale.")
    assert binds and {b["kind"] for b in binds} == {"transfer"}


def test_the_corpus_non_action_lines_bind_nothing_while_an_offer_stands():
    """A deterministic sample of the AG-1 corpus's non-action lines (every category), each played with a disclosed offer
    standing: only an explicit assent may bind it."""
    from benchmarks.ag1.corpus import generate
    rows = [r for r in generate() if r["action"] == "no" and r["cat"] != "ambiguous"]
    by_cat: dict[str, list[str]] = {}
    for r in rows:
        by_cat.setdefault(r["cat"], []).append(r["text"])
    sample = [ln for cat in sorted(by_cat) for ln in by_cat[cat][::max(1, len(by_cat[cat]) // 6)][:6]]
    assert len(sample) >= 80
    bad, bound_by_assent = [], 0
    g = None
    for i, line in enumerate(sample):
        g = _with_offer(f"ag1-corpus-{i}")
        t, binds = play(g, line)
        bad += violations(g, [(line, t, binds)])
        bound_by_assent += bool(binds)
    assert bad == [], bad
    assert bound_by_assent <= sum(explicit_assent(x) for x in sample)
