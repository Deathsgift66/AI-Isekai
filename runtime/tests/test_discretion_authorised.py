"""Phase 48, agency: closeness is only ever staged for a line that does it or asks for it now.

`discretion.intercept` reads a line before the general reader and words the PC's action itself, so it must first see
that the ORIGINAL line is a present first-person act or a present request. A line that only carries the words (the act
negated, planned, reported, wondered about, conditional, wished for, quoted from someone else, done by someone else,
taken back, or ordered of a third person) goes to the ordinary reader untouched: with a WILLING adult (three days of
gifts, evening, alone in the chapel: the positive controls succeed) it stages no closeness event, no cut to morning, no
change of regard and no private claim, and the campaign is exactly what the ordinary reader alone makes of the line.
"""
from __future__ import annotations

import shutil

import pytest

from runtime import discretion as DISC, llm, narration as N, project, relationships as REL, turn
from runtime.tests.test_discretion_arc import KEEPER, befriend
from runtime.tests.test_p01_narration import BRIEF, NOW

K = "the chapel keeper"
NOT_AUTHORISED = {
    "kiss": {
        "negated": ["I do not kiss {k}.", "I don't kiss {k}.", "I never kiss {k}.", "I refuse to kiss {k}."],
        "future": ["I will kiss {k} tomorrow.", "I'll kiss {k} later.", "I am going to kiss {k}.", "Tomorrow I kiss {k}."],
        "past report": ["I tell {k} that I kissed him yesterday.", "I kissed {k}.", "I have kissed {k} before."],
        "question": ["Should I kiss {k}?", "What happens if I kiss {k}?", "Can I kiss the drover?"],
        "conditional": ["If he smiles I would kiss {k}.", "I kiss {k} if he smiles.", "I would kiss {k}."],
        "wish": ["I want to kiss {k}.", "I wish I could kiss {k}.", "I dream of kissing {k}.", "I long to kiss {k}."],
        "quoted": ['The drover says "kiss {k}".', 'I say "I kissed a sailor once" to {k}.', '"I kiss you," I sing to {k}.'],
        "third party": ["The drover kisses {k}.", "I watch the drover kiss {k}.", "She kisses {k}."],
        "retraction": ["I kiss {k}, no, wait.", "I kiss {k}. No, wait.", "I kiss {k}, never mind."],
        "ordered of another": ["I tell the drover to kiss {k}.", "Drover, kiss {k}!", "Kiss {k}, I tell the drover."],
    },
    "close": {
        "negated": ["I do not hug {k}.", "I don't take his hand.", "I never hold {k}'s hand."],
        "future": ["I will hug {k} tomorrow.", "I'll hold {k}'s hand later.", "I am going to dance with {k}."],
        "past report": ["I tell {k} that I embraced him yesterday.", "I embraced {k}.", "I have danced with {k} before, and say so; I did dance with him."],
        "question": ["Should I hug {k}?", "What happens if I hug {k}?"],
        "conditional": ["If he smiles I would hug {k}.", "I hug {k} if he smiles.", "I would dance with {k}."],
        "wish": ["I want to hug {k}.", "I wish I could dance with {k}.", "I long to hold {k}'s hand."],
        "quoted": ['The drover says "hug {k}".', '"I hug you," I sing to {k}.'],
        "third party": ["The drover hugs {k}.", "I watch the drover hug {k}.", "She holds {k}'s hand."],
        "retraction": ["I hug {k}, no, wait.", "I hug {k}. No, wait."],
        "ordered of another": ["I tell the drover to hug {k}.", "Drover, hug {k}!"],
    },
    "intimate": {
        "negated": ["I do not spend the night with {k}.", "I will not sleep with {k}.", "I don't ask {k} to spend the night with me."],
        "future": ["I will spend the night with {k} tomorrow.", "I'll sleep with {k} later.", "I am going to spend the night with {k}."],
        "past report": ["I tell {k} that I slept with him yesterday.", "I spent the night with {k}.", "I asked {k} to spend the night with me."],
        "question": ["Should I sleep with {k}?", "What happens if I spend the night with {k}?"],
        "conditional": ["If he smiles I would spend the night with {k}.", "I spend the night with {k} if he smiles.", "I would sleep with {k}."],
        "wish": ["I want to spend the night with {k}.", "I wish I could sleep with {k}.", "I long to spend the night with {k}."],
        "quoted": ['The drover says "spend the night with {k}".', '"I slept with the drover once," I tell {k}.'],
        "third party": ["The drover spends the night with {k}.", "The drover sleeps with {k}.", "She asks {k} to spend the night with her."],
        "retraction": ["I ask {k} to spend the night with me, no, wait.", "I ask {k} to spend the night with me. No, wait."],
        "ordered of another": ["I tell the drover to spend the night with {k}.", "I ask {k} to spend the night with the drover."],
    },
}
CASES = [(kind, form, line.format(k=K)) for kind, forms in NOT_AUTHORISED.items() for form, lines in forms.items() for line in lines]
AUTHORISED = {
    "kiss": ["I kiss {k}.", "kiss {k}", "I lean in and kiss {k}.", "I gently kiss {k}.", "I ask {k} to kiss me.", '"Kiss me," I say to {k}.',
             '"May I kiss you?" I ask {k}.', "I try to kiss {k}.", "Then I kiss {k}.", "I am kissing {k}."],
    "close": ["I hug {k}.", "I hold {k}'s hand.", "I take {k}'s hand.", "I ask {k} to dance with me.", '"Will you dance with me?" I ask {k}.',
              "I walk over and hug {k}."],
    "intimate": ["I ask {k} to spend the night with me.", '"Will you let me stay the night with you?" I ask {k}.',
                 "I ask {k} if he will sleep with me now.", "Stay the night with me, I say to {k}.", "I ask {k} again to spend the night with me.",
                 "I tell {k} to get in my bed and sleep with me."],
}
MARKS = {"kiss": "discretion:kiss", "close": "discretion:close", "intimate": "discretion:intimacy"}


@pytest.fixture(scope="module")
def willing(tmp_path_factory):
    """A campaign file in which the chapel keeper is fond of the PC and they are alone in the chapel in the evening."""
    path = tmp_path_factory.mktemp("authorised") / "base.db"
    g = turn.Game.create(str(path), BRIEF, "disc", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    befriend(g)
    g.play("I wait until evening.")
    assert REL.axes(g.state, KEEPER, g.pc)["affection"] == 3
    g.store.db.close()
    return path


def reopen(base, tmp_path, name):
    p = tmp_path / name
    shutil.copy(base, p)
    return turn.Game.open(str(p), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def closeness(evs) -> list:
    return [e for e in evs if (e["kind"] == "time_pass" and str(e["payload"].get("reason") or "").startswith(DISC.MARK))
            or (e["kind"] == "claim" and e["payload"].get("kind") == "intimacy")]


@pytest.mark.parametrize("kind,form,line", CASES, ids=[f"{k}-{f}-{i}" for i, (k, f, _l) in enumerate(CASES)])
def test_a_line_that_does_not_do_or_ask_it_now_stages_no_closeness(willing, tmp_path, monkeypatch, kind, form, line):
    assert DISC.request_kind(line), "the line carries the words: this is the case under test"
    with monkeypatch.context() as m:                               # the ordinary reader alone: closeness is never staged
        m.setattr(DISC, "_ask", lambda *a, **k: None)
        control = reopen(willing, tmp_path, "control.db")
        rc = control.play(line, "r1")
    g = reopen(willing, tmp_path, "g.db")
    seq, clock, rel = g.state["seq"], g.state["clock"], REL.axes(g.state, KEEPER, g.pc)
    built, real = [], DISC._ask
    monkeypatch.setattr(DISC, "_ask", lambda *a, **k: built.append(a[3]) or real(*a, **k))
    r = g.play(line, "r1")
    assert not built, (line, "no closeness outcome is even constructed")
    evs = list(g.store.events(seq + 1))
    assert not closeness(evs), (line, [e["payload"] for e in closeness(evs)])
    assert g.state["clock"] - clock < 240, (line, "no cut to morning")
    assert REL.axes(g.state, KEEPER, g.pc) == rel, line
    assert not any(c.get("kind") == "intimacy" for c in g.state.get("claims", {}).values()), line
    assert not any(f in r.text for v in DISC.LN["fade"].values() for f in v), r.text
    assert (r.kind, r.text) == (rc.kind, rc.text), (line, r.text, rc.text)
    assert [project.canonical_json(e) for e in evs] == [project.canonical_json(e) for e in control.store.events(seq + 1)], line


@pytest.mark.parametrize("kind,line", [(k, x.format(k=K)) for k, xs in AUTHORISED.items() for x in xs])
def test_a_present_act_or_request_still_reaches_the_other_persons_decision(willing, tmp_path, kind, line):
    g = reopen(willing, tmp_path, "g.db")
    seq = g.state["seq"]
    r = g.play(line)
    marks = [e["payload"]["reason"] for e in closeness(list(g.store.events(seq + 1))) if e["kind"] == "time_pass"]
    assert r.kind == "turn" and marks == [MARKS[kind]], (line, r.kind, r.text, marks)


def test_the_kind_asked_is_the_kind_authorised(willing, tmp_path):
    """A kiss now and a night expressly not: the kiss is asked, the night is not staged."""
    g = reopen(willing, tmp_path, "g.db")
    seq = g.state["seq"]
    g.play(f"I kiss {K} but I will not spend the night with him.")
    marks = [e["payload"]["reason"] for e in closeness(list(g.store.events(seq + 1))) if e["kind"] == "time_pass"]
    assert marks == ["discretion:kiss"]
    assert not any(c.get("kind") == "intimacy" for c in g.state.get("claims", {}).values())


def test_tidy_leaves_an_unauthorised_closeness_line_as_typed():
    from runtime import intent as I
    for _kind, _form, line in CASES:
        assert I.tidy(line) == line


# ---------- negative polarity that scopes over the verb, and a person who is not the verb's object ----------

D = "the drover"
POLARITY = {
    "negative quantifier": ["I kiss nobody, least of all {k}.", "I kiss no one here, {k} included.", "I kiss none of them, {k} least.",
                            "I hug nobody, least of all {k}.", "I dance with nobody, least of all {k}.", "I embrace nothing and no one, {k} included.",
                            "I spend the night with nobody, least of all {k}.", "I spend the night with no one, {k} least of all."],
    "no <noun>": ["I kiss no chapel keeper today.", "I hug no man here, {k} included.", "I spend the night with no man, {k} included."],
    "neither / nor": ["I kiss neither {d} nor {k}.", "I hug neither {d} nor {k}.", "I spend the night with neither {d} nor {k}."],
    "not after the verb": ["I kiss {k} not at all.", "I kiss not {k} but the air.", "I hug {k} not once.", "I dance with {k} not at all.",
                           "I spend the night with {k} not at all."],
    "least of all / let alone": ["I kiss nobody at all, let alone {k}.", "I dance with no one, much less {k}."],
    "anyone but / except": ["I kiss anyone but {k}.", "I hug everyone except {k}.", "I dance with anyone but {k}.", "I embrace everybody but {k}.",
                            "I spend the night with anyone but {k}.", "I spend the night with anyone except {k}."],
    "rather than / instead of": ["I kiss my own hand rather than {k}.", "I hug {d} instead of {k}.", "I dance with {d} rather than {k}.",
                                 "I spend the night with {d} instead of {k}.", "I spend the night with {d} rather than {k}."],
    "without": ["I hug {d} without {k}.", "I kiss the air without touching {k}.", "I spend the night with {d} without {k}."],
    "only someone else": ["I kiss only {d}, never {k}.", "I dance with only {d}, not {k}.", "I hug only {d}; {k} gets a nod.",
                          "I spend the night with only {d}, never {k}."],
    "sooner / the last person": ["I kiss a toad sooner than {k}.", "I hug {k} last of all, which is to say never.",
                                 "I spend the night with a toad sooner than with {k}."],
    "scope-shifting adverb": ["I hardly kiss {k}.", "I barely hug {k}.", "I nearly kiss {k}.", "I scarcely hold {k}'s hand.", "I almost kiss {k}.",
                              "I move as if to kiss {k}.", "I lean in as though to kiss {k}.", "I nearly ask {k} to spend the night with me.",
                              "I hardly ask {k} to spend the night with me.", "I all but kiss {k}.", "I almost ask {k} to dance with me."],
    "not the verb's object": ["I kiss {d} in front of {k}.", "I hug {d} beside {k}.", "I dance with {d} near {k}.", "I kiss the air beside {k}.",
                              "I spend the night with {d}, as {k} looks on.", "I ask {d} to spend the night with me, in front of {k}.",
                              "I kiss my sister goodnight while {k} watches.", "I hold {d}'s hand, and {k} sees it."],
}
POLARITY_CASES = [(fam, line.format(k=K, d=D)) for fam, lines in POLARITY.items() for line in lines]


@pytest.mark.parametrize("family,line", POLARITY_CASES, ids=[f"{f}-{i}" for i, (f, _l) in enumerate(POLARITY_CASES)])
def test_negative_polarity_or_another_object_stages_no_closeness_with_the_one_named(willing, tmp_path, monkeypatch, family, line):
    assert DISC.request_kind(line), "the line carries the words: this is the case under test"
    g = reopen(willing, tmp_path, "g.db")
    seq, clock, rel = g.state["seq"], g.state["clock"], REL.axes(g.state, KEEPER, g.pc)
    built, real = [], DISC._ask
    monkeypatch.setattr(DISC, "_ask", lambda *a, **k: built.append(a[3]) or real(*a, **k))
    r = g.play(line)
    evs = list(g.store.events(seq + 1))
    assert not built, (line, "no closeness outcome is even constructed")
    assert not closeness(evs), (line, r.text)
    assert g.state["clock"] - clock < 240 and REL.axes(g.state, KEEPER, g.pc) == rel, line
    assert not any(c.get("kind") == "intimacy" for c in g.state.get("claims", {}).values()), line
    assert not any(f in r.text for v in DISC.LN["fade"].values() for f in v), r.text


def test_a_negation_in_a_later_clause_of_its_own_does_not_undo_the_act(willing, tmp_path):
    g = reopen(willing, tmp_path, "g.db")
    seq = g.state["seq"]
    g.play(f"I kiss {K}, but I do not smile.")
    assert [e["payload"]["reason"] for e in closeness(list(g.store.events(seq + 1)))] == ["discretion:kiss"]
