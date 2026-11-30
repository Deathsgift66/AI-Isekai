"""Soak run 6 (2026-11-23): one settle batch planned a road traveller's departure and, later the same turn, a
"time together" meeting with them. The meeting was applied after the departure, the invariant refused the whole
turn ("acts while departed") and the player saw "That cannot happen right now." Someone who has gone on their
way spends no time with anyone; the rest of the turn plays."""
from runtime import autonomy as AUT, effects as FX
from runtime.tests.test_narration_audit_2026_11 import game, play


def test_a_meeting_planned_with_someone_who_has_since_gone_is_dropped_and_the_turn_plays(monkeypatch):
    g = game(seed="dep")
    st = g.state
    here = st["entities"][g.pc]["loc"]
    folk = sorted(k for k, e in st["entities"].items() if e.get("type") == "npc" and e.get("status", "alive") == "alive")
    a, b = folk[0], folk[1]
    real = AUT.settle

    def settle(staged, region, pc, t0, t1, *args, **kw):
        props = [p for p in real(staged, region, pc, t0, t1, *args, **kw)
                 if a not in str(p) and b not in str(p)]            # only the two planned below touch a and b
        gone = FX.moves_on(staged, b, "goes on their way")
        gone["at"] = t0 + 1
        return props + [gone, {"_relate_npc": (a, b, "affection", 1), "at": t1, "loc": staged["entities"][a].get("loc") or here}]
    monkeypatch.setattr(AUT, "settle", settle)
    r = play(g, "I wait a while.")
    assert r.kind == "turn", (r.kind, r.text, g.store.db.execute("select reason from request order by rowid desc limit 1").fetchone())
    assert g.state["entities"][b]["status"] == "departed"
    new = g.state["events"][-40:]
    assert not any(e["kind"] == "relate" and {e["payload"]["a"], e["payload"]["b"]} == {a, b} and e["payload"].get("axis") == "affection"
                   and e["payload"].get("reason_code") and e["seq"] > next(x["seq"] for x in new if x["kind"] == "status_change"
                                                                          and x["payload"]["entity"] == b) for e in new)
