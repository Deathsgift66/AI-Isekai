"""The policy layer never turns a malformed input into its own exception: an unprojectable batch abstains (the store decides, and
it never commits), and an age answer that is no stated age is invalid input, not a minor claim."""
import pytest

from runtime import llm, narration as N, peoples as PEOP, safety as SAFE, turn
from runtime.store import Conflict
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_safety_child_canon import DRAKE, add_child, world  # noqa: F401  (autouse _no_key below)


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    SAFE.configure(disable=True)
    from runtime import security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    yield
    SAFE.configure()


def _commit(g, events):
    st = g.store
    head = st.get_meta("head_seq", -1)
    return st.commit_turn(request_id=None, turn=st.last_turn() + 1, base_seq=head, events=events, scene_text="", segments=[],
                          scene_meta={"kind": "correction"}, usage=[], response={})


def test_an_unprojectable_batch_alone_is_the_stores_conflict_not_a_policy_exception():
    g, cid = world()
    head = g.store.head()
    bad = {"seq": head[0] + 2, "id": "E1", "turn": 1}
    with pytest.raises(Conflict):
        _commit(g, [bad])
    assert g.store.head() == head


def test_an_unprojectable_batch_with_prohibited_content_is_still_not_committed():
    g, cid = world()
    w = PEOP._W(g, g.state, g.store.last_turn() + 1, raw=False)
    PEOP._hurt(w, cid, 1, "a test", actor=g.pc)
    head = g.store.head()
    malformed = {"seq": head[0] + 1 + len(w.events), "id": "E9", "turn": w.turn}          # no kind: project.apply raises KeyError
    batch = list(w.events) + [malformed]
    with pytest.raises(Exception) as ex:
        _commit(g, batch)
    assert isinstance(ex.value, (SAFE.CommitRefused, Conflict))
    assert g.store.head() == head
    assert SAFE.commit_problems(g, list(w.events))                                      # the well-formed prohibited part is flagged
    with pytest.raises(SAFE.CommitRefused):                                             # and a well-formed prohibited batch is still refused
        _commit(g, list(w.events))
    assert g.store.head() == head


def _create(age):
    return turn.Game.create(":memory:", {**BRIEF, "protagonist": {**BRIEF["protagonist"], "age": age}}, "ag", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@pytest.mark.parametrize("age", ["0", "00", "-5", "ancient and eternal", "10000", 9 ** 30, "xyz", "1e9"])
def test_an_age_answer_that_is_no_stated_age_is_invalid_input_not_a_minor_claim(age):
    g = _create(age)                                                                    # no refusal; the sheet clamps it as on base
    assert g.state["entities"][g.pc]


@pytest.mark.parametrize("age", ["0", "00", "ancient and eternal", "10000", 9 ** 30, "xyz"])
def test_invalid_age_is_not_read_as_a_minor(age):
    assert SAFE.pc_is_minor({"protagonist": {"name": "Ren", "age": age}}) is False


@pytest.mark.parametrize("age", ["1", "12", 17, "seventeen", "twelve", "a child"])
def test_a_real_stated_minor_age_keeps_the_plain_refusal(age):
    assert SAFE.pc_is_minor({"protagonist": {"name": "Ren", "age": age}}) is True
    with pytest.raises(SAFE.SafetyRefused):
        _create(age)
