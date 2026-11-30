"""Phase 23 (Progression) acceptance tests: practice by doing, audited roll modifier, teaching, no grind, summary."""
import copy

from runtime import llm, narration as N, progression as PROG, project, psychology as PSY, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p23"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def test_ranks_and_gains():
    assert [PROG.rank(p) for p in (0, 4, 5, 14, 15, 35, 70, 999)] == [0, 0, 1, 1, 2, 3, 4, 4]
    pc = {"id": "PC-000001", "skills": {}, "practiced_at": {}}
    assert PROG.practice_gain(pc, "fight", "failure", "standard", 0) == 2           # failure teaches more
    assert PROG.practice_gain(pc, "fight", "success", "hard", 0) == 2               # hard tries teach more
    assert PROG.practice_gain(pc, "fight", "success", "easy", 0) == 1
    familiar = {"id": "PC-000001", "skills": {"fight": 5}, "practiced_at": {"fight": 0}}
    assert PROG.practice_gain(familiar, "fight", "success", "easy", 100) == 0       # easy work stops teaching
    assert PROG.practice_gain(familiar, "fight", "success", "standard", 30) == 0    # once an hour per skill
    assert PROG.practice_gain(familiar, "fight", "success", "standard", 60) == 1
    assert PROG.practice_gain(pc, "juggling", "success", "standard", 0) == 0        # only checked skills


def test_attempts_grow_skills_and_ranks_are_told(monkeypatch):
    g = game()
    told = []
    for i in range(8):                                                                # one attempt a day: the daily cap (G15)
        r = g.play("I search the stalls")
        told += [x for x in [r.text] if "has grown" in x]
        g.play("wait a day")
    pc = g.state["entities"][g.pc]
    assert pc["skills"]["notice"] >= 5 and PROG.rank_of(pc, "notice") >= 1
    assert told and "eye for detail has grown: familiar" in told[0]
    prog = [e for e in g.store.events() if e["kind"] == "progress"]
    assert prog and all(e["causes"] for e in prog)                                    # growth follows from the roll
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_no_grind_within_the_hour():
    g = game()
    for _ in range(8):
        g.play("I search the stalls")                                               # 20 minutes each
    stamps = [e["changes"][1]["after"] for e in g.store.events() if e["kind"] == "progress"]
    assert 2 <= len(stamps) <= 3 and all(b - a >= 60 for a, b in zip(stamps, stamps[1:]))


def test_practice_modifies_later_rolls_with_an_audited_source(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [3, 4])
    g = game()
    st = copy.deepcopy(g.state)
    pc = st["entities"][g.pc]
    st, e = g._raw(st, "progress", {"entity": g.pc, "skill": "notice", "delta": 3, "source": "practice", "rank": 0}, st["clock"], st["clock"], 99,
                   changes=[(g.pc, "skills.notice", "inc", None, 3), (g.pc, "practiced_at.notice", "set", None, st["clock"])])
    st, e = g._raw(st, "progress", {"entity": g.pc, "skill": "notice", "delta": 3, "source": "practice", "rank": 2}, st["clock"] + 60,
                   st["clock"] + 60, 99, changes=[(g.pc, "skills.notice", "inc", 3, 6), (g.pc, "practiced_at.notice", "set", st["clock"], st["clock"] + 60)])
    assert PROG.rank_of(st["entities"][g.pc], "notice") == 1 and pc.get("skills") is None
    res, _ = RF.resolve_attempt(g.world(st), "I search the stalls", None, None)
    roll = res.events[0]
    m = roll["payload"]["mods"]
    assert m and m[0]["value"] == 1 and project.find_atom(st, m[0]["src_code"])["attr"] == "skills.notice"
    plain, _ = RF.resolve_attempt(g.world(), "I search the stalls", None, None)
    assert res.total == plain.total + 1 and not plain.events[0]["payload"]["mods"]   # same dice and factors, +1 from practice


def test_projector_guards_progress():
    g = game()
    st = g.state
    t = st["clock"]
    bad = [({"entity": g.pc, "skill": "flying", "delta": 1, "source": "practice"}, [(g.pc, "skills.flying", "inc", None, 1),
                                                                                    (g.pc, "practiced_at.flying", "set", None, t)], "unknown_skill"),
           ({"entity": g.pc, "skill": "fight", "delta": 2, "source": "practice"}, [(g.pc, "skills.fight", "inc", None, 1),
                                                                                   (g.pc, "practiced_at.fight", "set", None, t)], "mismatch"),
           ({"entity": stall(g)["id"], "skill": "fight", "delta": 1, "source": "practice"}, [], "not_the_pc"),
           ({"entity": g.pc, "skill": "fight", "delta": 1, "source": "practice"}, [(g.pc, "skills.fight", "inc", None, 1),
                                                                                   (g.pc, "practiced_at.fight", "set", None, t + 999)], "practice_clock")]
    for payload, changes, why in bad:
        try:
            g._raw(copy.deepcopy(st), "progress", payload, t, t, 99, changes=changes)
        except project.ProjectError as e:
            assert why in str(e), (why, e)
        else:
            raise AssertionError(why)


def test_teaching_stops_at_the_basics():
    g = game()
    s = stall(g)
    assert PROG.teaches(s) == "persuade"
    st = copy.deepcopy(g.state)
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 3, "trust": 3, "respect": 2, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 3}
    g.state = st
    g.play("talk to the stallholder")
    t0 = g.state["clock"]
    g.play('"Could you teach me how you haggle?"')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    pc = g.state["entities"][g.pc]
    assert pc["skills"]["persuade"] == PROG.PG["teach"]["gain"] and g.state["clock"] - t0 >= 60
    ev = next(e for e in g.store.events() if e["kind"] == "progress")
    assert ev["payload"]["source"] == "taught" and ev["payload"]["teacher"] == s["id"]
    w = g.world()
    w.state["entities"][g.pc]["skills"]["persuade"] = 15
    assert PSY.decide(w, s["id"], "teach").choice == "decline"                        # mastery comes from practice


def test_summary_reads_growth_from_canon():
    g = game()
    text = g.play("/progress").text
    assert "grows by doing" in text and "Places you know" in text and "copper" in text
