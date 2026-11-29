"""Monthly-allowance pause (world_genesis_v1.2.md section 26.4; a row of the section 20.8 table).

1. Play a campaign to the allowance block. 2. Record the state digest, chain head, campaign turns and an invariant
snapshot. 3. Advance the account month, optionally across a synthetic release. 4. Reopen and play one billable turn.
Pass: digests and snapshot equal before the turn; the turn is admitted; campaign turns continue from the stored count;
no turn was billed while blocked. Oracles: raw SQL rows and the projected records, read before and after.
"""
import hashlib, json, sqlite3
import pytest
from runtime import cost as COST, llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF

CAP = 6
MIX = ["look around", "go to the market", '"What news?"', "wait an hour", "buy bread", "go to the inn", "talk to the stallholder"]


class Clock:
    def __init__(self, iso):
        self.iso = iso

    def __call__(self):
        return self.iso


def snapshot(g):
    st = g.state
    pc = st["entities"][g.pc]
    h = lambda v: hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()   # noqa: E731
    return {"records": hashlib.sha256(project.records(st)).hexdigest(), "head": g.store.head(),
            "turns": g.store.db.execute("SELECT count(*) FROM scene WHERE request_id IS NOT NULL").fetchone()[0],
            "last_turn": g.store.last_turn(),
            "pc": {k: h(pc.get(k)) for k in ("skills", "abilities", "class", "affinity", "weakness", "inventory", "hp", "loc")},
            "bonds": h(st.get("relationships")), "claims": h(st.get("claims")), "beliefs": h(st.get("beliefs"))}


def raw(path, q):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return db.execute(q).fetchall()
    finally:
        db.close()


@pytest.mark.parametrize("across_release", [False, True])
def test_a_paused_campaign_resumes_unchanged_next_month(tmp_path, monkeypatch, across_release):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    tier = COST.PR["default_tier"]
    monkeypatch.setitem(COST.PR["tiers"][tier], "turns", CAP)
    clock = Clock("2026-11-20T10:00:00Z")
    path = str(tmp_path / "p.db")
    g = turn.Game.create(path, BRIEF, "pause", llm.ScriptedProvider(N.scripted_narrator), now_fn=clock)
    kinds = [g.play(MIX[i % len(MIX)], f"p{i}").kind for i in range(CAP + 4)]
    assert kinds.count("turn") == CAP and kinds[-1] == "limit"           # 1. blocked at the allowance
    before = snapshot(g)
    usage_before = raw(path, "SELECT * FROM usage ORDER BY id")
    billing = g.store.get_meta("billing")
    assert billing["2026-11"]["turns"] == CAP
    blocked = [g.play(MIX[i % len(MIX)], f"blocked{i}") for i in range(3)]   # still blocked: refused, nothing written
    assert {r.kind for r in blocked} == {"limit"}
    assert g.play("/codex", "codex-while-blocked").kind == "command"     # read-only commands keep working
    assert snapshot(g) == before and raw(path, "SELECT * FROM usage ORDER BY id") == usage_before
    assert g.store.get_meta("billing")["2026-11"] == billing["2026-11"]   # no turn billed while blocked
    g.store.db.close(); g.memory.db.close()

    clock.iso = "2026-12-02T09:00:00Z"                                   # 3. the account month renews
    with monkeypatch.context() as m:
        if across_release:                                               # a release shipped during the pause
            m.setattr(project, "_RV", ["release-during-pause"])
        g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=clock)
        assert snapshot(g2) == before                                    # 2/4. equal before the turn
        assert g2.health()["ok"]
        r = g2.play("look around", "blocked0")                           # the refused request may now run
        assert r.kind == "turn" and r.turn == before["last_turn"] + 1
        after = snapshot(g2)
        assert after["turns"] == before["turns"] + 1
        bill = g2.store.get_meta("billing")
        assert bill["2026-12"]["turns"] == 1 and bill["2026-11"] == billing["2026-11"]
        assert g2.store.verify()["ok"]
