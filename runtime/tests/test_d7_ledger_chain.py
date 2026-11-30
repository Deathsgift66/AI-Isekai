"""D7 (owner decision): the digest of each turn's authorisation rows (scene meta `authority`) is part of the verified hash chain.

Chain version 2 starts at the turn stored in meta `ledger_chain_from`; earlier turns keep version 1 and verify as written."""
import hashlib
import json
import pathlib
import random
import sqlite3

import pytest

from runtime import chain, cost as COST, llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


MIX = ["look around", "go to the market", "buy bread", "go to the inn", "wait an hour", "talk to the innkeeper", "go to the forge",
       "I search the place carefully"]


def provider():
    return llm.ScriptedProvider(N.scripted_narrator)


def play(g, n, tag, start=0):
    for i in range(n):
        g.play(random.Random(f"{tag}:{start + i}").choice(MIX), f"{tag}-{start + i}")


@pytest.fixture
def camp(tmp_path):
    g = turn.Game.create(str(tmp_path / "d7.db"), BRIEF, "d7", provider(), now_fn=NOW)
    play(g, 24, "d7")
    return g


def ledgered(g):
    return sorted(t for t, rows in g.store.authority_rows().items() if rows)


def edit_meta(g, t, fn):
    with g.store.tx() as db:
        m = json.loads(db.execute("SELECT meta FROM scene WHERE turn=?", (t,)).fetchone()[0])
        fn(m)
        db.execute("UPDATE scene SET meta=? WHERE turn=?", (project.canonical_json(m), t))


def rechain(st, ledger_from, drop_digests_below=None):
    with st.tx() as db:
        if drop_digests_below is not None:
            db.execute("DELETE FROM ledger_digest WHERE turn < ?", (drop_digests_below,))
        rows = chain.build(st.events(), st.scenes_text(), ledgers=st.authority_rows(), ledger_from=ledger_from)
        db.execute("DELETE FROM chain_row")
        db.executemany("INSERT INTO chain_row VALUES (?,?,?)", [(r["turn"], r["prev"], r["hash"]) for r in rows])
        st.set_meta("head_hash", rows[-1]["hash"], db)


def downgrade(g, upto):
    """As if turns < `upto` had been committed before D7 (chain version 1, no digest rows) and the rest by this code."""
    g.store.set_meta("ledger_chain_from", upto)
    rechain(g.store, upto, drop_digests_below=upto)


def all_old(g):
    """Every turn old format: no cutover meta at all, as a campaign written before D7."""
    with g.store.tx() as db:
        db.execute("DELETE FROM ledger_digest")
        db.execute("DELETE FROM meta WHERE key='ledger_chain_from'")
    rechain(g.store, None)


def test_new_turns_carry_the_digest_and_verify(camp):
    assert ledgered(camp), "the session must contain turns with authorisation rows"
    assert camp.store.get_meta("ledger_chain_from") == 0 and camp.store.verify()["ok"]
    t = ledgered(camp)[0]
    d = chain.ledger_digest(t, camp.store.authority_rows()[t])
    assert camp.store.db.execute("SELECT digest FROM ledger_digest WHERE turn=?", (t,)).fetchone()[0] == d


def test_erasing_fifty_ledgers_is_detected(camp):
    ts = ledgered(camp)
    assert ts
    for t in ts:
        edit_meta(camp, t, lambda m: m.pop("authority"))
    v = camp.store.verify()
    assert not v["ok"] and any("authorisation ledger erased" in p and f"{len(ts)} turn" in p for p in v["problems"])


def test_erasing_the_ledger_and_its_digest_row_is_detected(camp):
    t = ledgered(camp)[0]
    edit_meta(camp, t, lambda m: m.pop("authority"))
    with camp.store.tx() as db:
        db.execute("DELETE FROM ledger_digest WHERE turn=?", (t,))
    assert not camp.store.verify()["ok"]


def test_altering_a_row_is_detected(camp):
    t = ledgered(camp)[0]
    edit_meta(camp, t, lambda m: m["authority"][0].update(authoriser="intent", ref="forged"))
    v = camp.store.verify()
    assert not v["ok"] and any("authorisation ledger" in p for p in v["problems"])


def test_reordering_rows_is_detected(camp):
    t = next(t for t in ledgered(camp) if len(camp.store.authority_rows()[t]) > 1)
    edit_meta(camp, t, lambda m: m["authority"].reverse())
    assert not camp.store.verify()["ok"]


def test_moving_a_ledger_to_another_turn_is_detected(camp):
    a, b = ledgered(camp)[:2]
    rows_a = camp.store.authority_rows()[a]
    edit_meta(camp, b, lambda m: m.__setitem__("authority", rows_a))      # same rows, other turn: the digest binds the turn number
    assert not camp.store.verify()["ok"]


def test_a_rehashed_chain_after_erasure_still_fails(camp):
    """Erase the ledger, then recompute chain rows (no server key): the stored digest rows still disagree."""
    t = ledgered(camp)[0]
    edit_meta(camp, t, lambda m: m.pop("authority"))
    rechain(camp.store, 0)
    v = camp.store.verify()
    assert not v["ok"] and any("authorisation ledger erased" in p for p in v["problems"])


def test_an_old_format_campaign_still_verifies(camp):
    all_old(camp)
    assert camp.store.get_meta("ledger_chain_from") is None and camp.store.verify()["ok"]
    edit_meta(camp, ledgered(camp)[0], lambda m: m.pop("authority"))   # an old turn holds no evidence to compare (documented gap)
    assert camp.store.verify()["ok"]


def test_a_mixed_old_and_new_history(camp):
    all_old(camp)
    path = camp.store.path
    camp.store.db.close()
    camp.memory.db.close()
    g = turn.Game.open(path, provider(), now_fn=NOW)
    cut = g.store.last_turn() + 1
    play(g, 10, "d7mix", start=100)                              # new turns after old ones
    assert g.store.get_meta("ledger_chain_from") == cut and g.store.verify()["ok"]
    old = [t for t in ledgered(g) if t < cut]
    new = [t for t in ledgered(g) if t >= cut]
    assert old and new
    edit_meta(g, old[0], lambda m: m.pop("authority"))
    assert g.store.verify()["ok"]                                # old turn: unchanged rules
    edit_meta(g, new[0], lambda m: m.pop("authority"))
    v = g.store.verify()
    assert not v["ok"] and any("authorisation ledger erased" in p for p in v["problems"])


def test_a_cutover_in_the_middle_of_a_history(camp):
    downgrade(camp, 10)
    assert camp.store.verify()["ok"]
    t = next(t for t in ledgered(camp) if t >= 10)
    edit_meta(camp, t, lambda m: m["authority"][0].update(ref="x"))
    assert not camp.store.verify()["ok"]


def test_moving_the_cutover_is_detected(camp):
    downgrade(camp, 10)
    camp.store.set_meta("ledger_chain_from", 20)
    v = camp.store.verify()
    assert not v["ok"] and any("chain mismatch" in p for p in v["problems"])
    camp.store.set_meta("ledger_chain_from", None)
    assert not camp.store.verify()["ok"]


def test_replay_digest_equals_stored_digest(camp):
    """The digest recomputed from the stored rows after a close and reopen equals the one written at commit, and the
    replayed state is unchanged by the ledger (the ledger is evidence, not canon)."""
    want_state = chain.state_hash(camp.state)
    stored = dict(camp.store.db.execute("SELECT turn, digest FROM ledger_digest"))
    path = camp.store.path
    camp.store.db.close()
    camp.memory.db.close()
    g = turn.Game.open(path, provider(), now_fn=NOW)
    again = {t: chain.ledger_digest(t, r) for t, r in g.store.authority_rows().items()}
    assert again == stored and chain.state_hash(g.state) == want_state and g.store.verify()["ok"]
    assert chain.state_hash(project.replay(g.store.events())) == want_state


def test_digest_is_canonical():
    r1 = [{"event_id": "e1", "kind": "move", "authoriser": "intent", "ref": "go"}]
    r2 = [{"ref": "go", "authoriser": "intent", "kind": "move", "event_id": "e1"}]          # key order does not matter
    assert chain.ledger_digest(3, r1) == chain.ledger_digest(3, r2)
    assert chain.ledger_digest(3, r1) != chain.ledger_digest(4, r1)                          # bound to the turn
    assert chain.ledger_digest(3, []) != chain.ledger_digest(3, r1) and chain.ledger_digest(3, None) == chain.ledger_digest(3, [])
    assert chain.ledger_digest(3, [{"x": 0.1 + 0.2}]) == chain.ledger_digest(3, [{"x": 0.3}])  # fixed float format
    assert chain.ledger_digest(3, [{"s": "é"}]) == hashlib.sha256(
        project.canonical_json({"v": 1, "turn": 3, "n": 1, "rows": [{"s": "é"}]}).encode()).hexdigest()


def test_independent_raw_sql_chain_check_agrees(camp):
    """benchmarks/longcamp.py re-implements the hash from raw SQL; it accepts new, mixed and old chains and rejects erasure."""
    import collections
    src = (pathlib.Path(__file__).parents[2] / "benchmarks" / "longcamp.py").read_text()
    ns = {"json": json, "hashlib": hashlib, "sqlite3": sqlite3, "collections": collections, "DB": camp.store.path}
    exec(src[src.index("def independent_chain"):src.index("\ndef probe")], ns)
    check = ns["independent_chain"]
    assert check()
    downgrade(camp, 10)
    assert check()
    all_old(camp)
    assert check()
    camp.store.set_meta("ledger_chain_from", 0)
    rechain(camp.store, 0)
    assert check()
    edit_meta(camp, ledgered(camp)[0], lambda m: m.pop("authority"))
    assert not check()


def test_checkpoint_mac_and_index_anchor_still_hold(monkeypatch, tmp_path):
    monkeypatch.setenv(SEC.SR["chain_key_env"], "server-secret")
    g = turn.Game.create(str(tmp_path / "k.db"), BRIEF, "d7k", provider(), now_fn=NOW)
    play(g, 14, "d7k")
    st = g.store
    assert st.verify()["ok"] and st.get_meta("head_mac")
    seq = st.head()[0]
    assert g.memory.db.execute("SELECT value FROM meta WHERE key='anchor'").fetchone()[0] == st.anchor(seq)   # R7-P anchor = new chain hash
    t = ledgered(g)[0]
    edit_meta(g, t, lambda m: m.pop("authority"))
    v = st.verify()
    assert not v["ok"] and any("authorisation ledger" in p for p in v["problems"])
    with st.tx() as db:                                          # an attacker without the key erases everything and re-hashes
        db.execute("UPDATE scene SET meta=json_remove(meta,'$.authority')")
        db.execute("DELETE FROM ledger_digest")
    rechain(st, 0)
    v = st.verify()
    assert not v["ok"] and any("signature" in p for p in v["problems"])


def test_mutation_digest_ignoring_rows_lets_erasure_pass(camp, monkeypatch):
    """Mutation evidence: if the digest ignored the rows (the pre-D7 behaviour), erasing ledgers would pass verify()."""
    monkeypatch.setattr(chain, "ledger_digest", lambda t, rows: "0" * 64)
    st = camp.store
    with st.tx() as db:
        db.execute("DELETE FROM ledger_digest")
        db.executemany("INSERT INTO ledger_digest VALUES (?,?,?)", [(t, "0" * 64, n) for t, n in ((t, len(r)) for t, r in st.authority_rows().items())])
    rechain(st, 0)
    for t in ledgered(camp):
        edit_meta(camp, t, lambda m: m.pop("authority"))
    assert st.verify()["ok"]                                    # the weakened digest cannot see it ...
    monkeypatch.undo()
    assert not st.verify()["ok"]                                # ... the real one does
