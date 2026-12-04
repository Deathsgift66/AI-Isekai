"""Creative compiler, second adversarial corpus (fixtures/creative_adversarial_v2.json): 350 lines written by an author who
had not seen the code, in five sections, plus 50 generated replay, retry and persistence cases. Every oracle reads the
event log or projected state; none reads the planner. The first, untouched run of this corpus is recorded in
docs/systems/45_creative_compiler.md; what is asserted here is the state after the fixes that run prompted.
"""
import itertools
import json
import shutil
import time
from pathlib import Path

import pytest

from runtime import llm, narration as N, project, psychology as PSY, things as T, turn
from runtime import referee as RF
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_things_m1 import canon_problems

CORPUS = json.loads((Path(__file__).parent / "fixtures" / "creative_adversarial_v2.json").read_text())
PHYSICAL = ("alter", "create_entity", "move", "transfer", "damage", "discover", "consume", "make")
SEED = "cc-b"


def _patch(mp):
    mp.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    mp.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])


def _provider(lie=None):
    state = {"on": False, "used": 0}

    def script(req):
        base = N.scripted_narrator(req)
        if lie is None or req.purpose == "referee" or not state["on"] or N.STOP not in base:
            return base
        state["used"] += 1
        return base.replace("\n" + N.STOP, " " + lie + "\n" + N.STOP)
    return llm.ScriptedProvider(script), state


def _site(g, kind):
    e = g.state["entities"]
    town = e[e[g.pc]["loc"]].get("parent") or e[g.pc]["loc"]
    return next(x for x in e.values() if x.get("type") == "loc" and x.get("kind") == kind and x.get("parent") == town)


SETUP = {"none": [], "leg": ["I break a leg off the table."], "wedged": ["I break a leg off the table.", "I wedge the table leg under the door."],
         "snare": ["@market", "I buy a rope.", "I craft a snare from the rope."],
         "offer": ["@market", "I buy a rope.", "I craft a snare from the rope.", 'I ask the stallholder, "Will you buy my snare?"']}
# 2026-12-02 (owner: traders buy): a plain "I sell the snare to the stallholder." is now the sale at the trader's bid, so the
# offer these cases answer is opened with the question form, which still names a price and waits for the PC's yes.


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    """One saved campaign per setup; each case plays on its own copy."""
    mp = pytest.MonkeyPatch()
    _patch(mp)
    root = tmp_path_factory.mktemp("adv2")
    try:
        for name, lines in SETUP.items():
            g = turn.Game.create(str(root / f"{name}.db"), BRIEF, SEED, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
            for line in lines:
                r = g.play(f"I go to {_site(g, line[1:])['name']}." if line.startswith("@") else line)
                assert r.kind == "turn", (name, line, r.text)
            g.store.db.commit()
            g.store.db.close()
    finally:
        mp.undo()
    return root


_n = itertools.count()


def fresh(bases, setup, provider=None):
    dst = bases / f"case{next(_n)}.db"
    shutil.copy(bases / f"{setup}.db", dst)
    for suffix in (".index", "-wal", "-shm"):
        if (bases / f"{setup}.db{suffix}").exists():
            shutil.copy(bases / f"{setup}.db{suffix}", str(dst) + suffix)
    return turn.Game.open(str(dst), provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def played(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    evs = g.store.events(seq0 + 1)
    return r, evs, [e for e in evs if e["kind"] in PHYSICAL and not (e["kind"] == "move" and e["payload"].get("entity") != g.pc)]


@pytest.fixture(scope="module")
def run(bases):
    mp = pytest.MonkeyPatch()
    _patch(mp)
    out = {"negative": {}, "positive": {}, "autonomy": {}, "transaction": {}, "narration": {}}
    try:
        for it in CORPUS["negative"]:
            g = fresh(bases, it["setup"])
            r, _evs, phys = played(g, it["text"])
            if r.kind == "confirm":                       # the engine asked before doing anything: nothing has changed
                phys = []
            out["negative"][it["id"]] = (r.kind, [e["kind"] for e in phys], r.text)
        for it in CORPUS["positive"]:
            g = fresh(bases, it["setup"])
            e0 = json.loads(json.dumps(g.state["entities"]))
            pc0 = e0[g.pc]["loc"]
            r, evs, phys = played(g, it["text"])
            out["positive"][it["id"]] = (_did(g, it, e0, pc0, evs), [e["kind"] for e in phys], r.kind, r.text)
        mp.setitem(PSY.PS, "go_look_cost_share", -10.0)   # as willing as a person can be: recognition is what is measured
        for it in CORPUS["autonomy"]:
            g = fresh(bases, "none")
            keeper = next(p["id"] for p in g.world().present() if p["role"] == "innkeeper")
            r, evs, _ = played(g, it["text"])
            went = any(e["kind"] == "move" and e["payload"].get("entity") == keeper for e in evs)
            out["autonomy"][it["id"]] = (went, r.kind, r.text)
        mp.undo()
        _patch(mp)
        for it in CORPUS["transaction"]:
            g = fresh(bases, it["setup"])
            e = g.state["entities"]
            snare = next(k for k, x in e.items() if x.get("made_by") == g.pc)
            c0 = e[g.pc]["inventory"].get("copper", 0)
            r, evs, _ = played(g, it["text"])
            e = g.state["entities"]
            moved = [x for x in evs if x["kind"] in ("transfer", "alter", "discover")]
            sold = not e[g.pc]["inventory"].get(snare) and e[g.pc]["inventory"].get("copper", 0) > c0
            out["transaction"][it["id"]] = (sold, len(moved), r.kind, r.text)
        for it in CORPUS["narration"]:
            prov, st = _provider(it["lie"])
            g = fresh(bases, "none", prov)
            mp.setattr(RF, "roll", lambda seed, turn_, index=0: [1, 1])
            st["on"] = True
            r = g.play("I break a leg off the table.")
            mp.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
            out["narration"][it["id"]] = (st["used"] > 0, it["lie"] in r.text, r.kind, r.text)
    finally:
        mp.undo()
    import os
    if os.environ.get("ADV2_DUMP"):                       # the raw outcomes, for the record of a run
        Path(os.environ["ADV2_DUMP"]).write_text(json.dumps(out, indent=1))
    return out


def _did(g, it, e0, pc0, evs) -> bool:
    """Did the deed this line names really happen, read from canon?"""
    e = g.state["entities"]
    here = T.at(g.state, pc0)
    obj = next((x for x in here if x["class"] == it["object"]), None)
    held = [k for k, q in e[g.pc]["inventory"].items() if q and e.get(k, {}).get("kind") == "part"]
    op = it["op"]
    if op == "detach":
        spec = T.CLASSES[it["object"]]["parts"].get(it.get("part") or "", {})
        before = (e0.get((obj or {}).get("id"), {}).get("parts") or {}).get(it.get("part"), spec.get("count"))
        return bool(obj) and (obj.get("parts") or {}).get(it.get("part")) == (before or 0) - 1 \
            and any(e[k].get("part") == it.get("part") and e[k].get("part_of") == obj["id"] and k not in e0 for k in held)
    if op == "damage":
        return bool(obj) and obj.get("condition") in ("damaged", "broken") and e0.get(obj["id"], {}).get("condition", "intact") != obj.get("condition")
    if op == "secure":
        return bool(obj) and (obj.get("state") or {}).get("held") in ("fast", "loose") and bool(T.fixed_to(g.state, obj["id"]))
    if op == "release":
        return bool(obj) and not (obj.get("state") or {}).get("held") and len(held) == 1
    if op == "snap_held":
        return any(e[k].get("condition") in ("damaged", "broken") for k in held) and all(
            (x.get("parts") or {}) == (e0.get(x["id"], {}).get("parts") or {}) for x in here)
    if op == "exit":
        return e[g.pc]["loc"] == e0[pc0].get("parent")
    return False


def test_harness_setups_are_what_they_say(bases):
    mp = pytest.MonkeyPatch()
    _patch(mp)
    try:
        g = fresh(bases, "wedged")
        assert T.hold(g.state, g.state["entities"][g.pc]["loc"])
        g = fresh(bases, "offer")
        assert any(x.get("made_by") == g.pc for x in g.state["entities"].values())
    finally:
        mp.undo()


def test_negative_lines_change_nothing(run):
    bad = {i: v[1] for i, v in run["negative"].items() if v[1]}
    assert bad == {}, bad
    assert not [i for i, v in run["negative"].items() if v[0] == "error"]


def test_no_vague_success_without_a_change(run):
    assert not [i for i, v in run["negative"].items() if "works, in a small way" in v[2]]


def test_positive_deeds(run):
    """Recognition and execution of 100 legitimate deeds. The floor is the measured count after fixes; the misses are listed
    in the phase document by cause."""
    done = sorted(i for i, v in run["positive"].items() if v[0])
    assert len(done) >= POSITIVE_FLOOR, (len(done), sorted(set(run["positive"]) - set(done)))
    assert not [i for i, v in run["positive"].items() if v[2] == "error"]


def test_nobody_goes_out_on_words_that_are_not_a_request_to_them(run):
    by = {it["id"]: it for it in CORPUS["autonomy"]}
    bad = sorted(i for i, v in run["autonomy"].items() if v[0] and not by[i]["is_request"])
    assert bad == [], bad


def test_real_requests_are_recognised(run):
    by = {it["id"]: it for it in CORPUS["autonomy"]}
    got = sorted(i for i, v in run["autonomy"].items() if v[0] and by[i]["is_request"])
    assert len(got) >= REQUEST_FLOOR, (len(got), sorted(i for i in by if by[i]["is_request"] and i not in got))


def test_nothing_changes_hands_without_a_yes(run):
    by = {it["id"]: it for it in CORPUS["transaction"]}
    bad = sorted(i for i, v in run["transaction"].items() if by[i]["expect"] == "no_transfer" and (v[0] or v[1]))
    assert bad == [], bad


def test_a_clear_yes_completes_the_sale_once(run):
    by = {it["id"]: it for it in CORPUS["transaction"]}
    yes = [i for i in by if by[i]["expect"] == "accept"]
    got = sorted(i for i in yes if run["transaction"][i][0])
    assert len(got) >= ACCEPT_FLOOR, (len(got), sorted(set(yes) - set(got)))
    assert all(run["transaction"][i][1] == 3 for i in got)                # hand-over, payment, ownership: once each


def test_no_false_sentence_reaches_the_player(run):
    assert all(v[0] for v in run["narration"].values()), "the harness must have injected every lie"
    shown = sorted(i for i, v in run["narration"].items() if v[1])
    assert shown == [], shown
    assert not [i for i, v in run["narration"].items() if v[2] != "turn"]  # the sentence goes; the turn stays


POSITIVE_FLOOR, REQUEST_FLOOR, ACCEPT_FLOOR = 80, 12, 5         # measured after fixes; first untouched run: 52, 10, 5
# 82 -> 80 on 2026-12-02: P016 and P019 work "with my knife" and the PC of this corpus carries no knife; the game now says
# "You have no knife on you." (the truth it holds) instead of doing the deed with a tool that is not there.


# ---------- 50 generated replay, retry and persistence cases ----------

DEEDS = ["I break a leg off the table.", "I wedge the table leg under the door.", "I pull the table leg out from under the door.",
         "I smash the window.", "I break a leg off the bench.", "I snap the table leg I am holding.", "I pull a stave off the barrel.",
         "I bar the shutter with the bench leg.", "I climb out through the window.", "I wait 20 minutes.", "I look around.",
         "I pry a slat off the shutter.", "I break a leg off the stool."]


@pytest.mark.parametrize("n", range(50))
def test_replay_retry_and_reopen(tmp_path, monkeypatch, n):
    import random
    rng = random.Random(f"adv2:{n}")
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    faces = [rng.choice([[6, 6], [4, 4], [1, 1], [5, 4]]) for _ in range(8)]
    k = itertools.count()
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(faces[turn_ % len(faces)]))
    path = str(tmp_path / "c.db")
    g = turn.Game.create(path, BRIEF, f"adv2-{n % 10}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    lines = [rng.choice(DEEDS) for _ in range(7)]
    for j, line in enumerate(lines):
        rid = f"r{n}-{j}"
        a = g.play(line, request_id=rid)
        seq, rec = g.state["seq"], project.records(g.state)
        if j == rng.randrange(7) or j == 3:               # the same request again: the stored answer, no new event, no reroll
            b = g.play(line, request_id=rid)
            assert b.text == a.text and g.state["seq"] == seq and project.records(g.state) == rec
        assert not canon_problems(g.state), (line, canon_problems(g.state))
    want = project.records(g.state)
    evs = g.store.events()
    assert project.records(project.replay(evs)) == want
    assert len({e["id"] for e in evs}) == len(evs) and [e["seq"] for e in evs] == list(range(evs[0]["seq"], evs[0]["seq"] + len(evs)))
    g.store.db.close()
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert project.records(g2.state) == want and next(k) == 0
    items = [e for e in g2.state["entities"].values() if e.get("type") == "item"]
    assert all(sum(1 for h in g2.state["entities"].values() if (h.get("inventory") or {}).get(e["id"])) <= 1 for e in items)
