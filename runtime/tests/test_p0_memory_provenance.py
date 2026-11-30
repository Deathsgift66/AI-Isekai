"""P0-3: memory preserves causal history. Every acquisition and every hand of an item's chain of custody keeps who did it
(actor), where (location at the time, not now), when (time), whose it was first (original owner), how (method) and which
events it rests on (event links), read from the live log or from the index built from it, identically, across a reopen, an
index rebuild and a /review. Oracles are the committed event log, read directly, never the function under test."""
from __future__ import annotations

import itertools
import time

import pytest

from runtime import index, llm, memory as MEM, narration as N, provenance as PV, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _pace(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])


def game(seed, path=":memory:"):
    g = turn.Game.create(str(path), BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g.play("/confirm off").kind == "command"
    return g


def play(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind in ("turn", "command"), (line, r.kind, r.text)
    return g.store.events(seq0 + 1)


def fresh_index(g):
    db = index.open_db(":memory:")
    MEM.rebuild(db, g.store)
    assert index.checksums(db) == index.checksums(g.memory.db)
    return db


def sources(g):
    """The log, the live index and a rebuilt index: every read below must agree across all three."""
    return (None, g.memory.db, fresh_index(g))


def actor_of(ev):
    return next((p["id"] for p in ev.get("participants") or () if p.get("role") == "actor"), None)


def test_a_purchase_keeps_actor_place_time_method_and_its_payment_after_the_pc_walks_away():
    g = game("p03-buy")
    play(g, "go to the market")
    market = g.state["entities"][g.pc]["loc"]
    evs = play(g, "buy two bread")
    goods = next(e for e in evs if e["kind"] == "transfer" and e["payload"].get("itype") == "bread")
    pay = next(e for e in evs if e["kind"] == "transfer" and e["payload"].get("itype") == "copper")
    play(g, "go back")
    assert g.state["entities"][g.pc]["loc"] != market                      # where it happened is not where the PC is now
    for db in sources(g):
        (r,) = PV.acquisition(g.store, g.pc, "bread", db)
        assert (r.event_id, r.method, r.frm, r.t) == (goods["id"], "purchase", goods["payload"]["from"], goods["t_start"])
        assert r.loc == market and r.actor == actor_of(goods)
        assert pay["id"] in r.causes and r.deal == pay["id"]                # the links: the payment it rests on
        (p,) = PV.acquisition(g.store, goods["payload"]["from"], "copper", db)[-1:]
        assert (p.event_id, p.method, p.loc, p.actor) == (pay["id"], "sale", market, actor_of(pay))


def test_an_items_chain_keeps_every_hand_and_its_original_owner():
    g = game("probe")                                                  # the widow is at the inn in this world
    phone = next(k for k, e in g.state["entities"].items() if e.get("type") == "item" and e.get("keepsake"))
    inn = g.state["entities"][g.pc]["loc"]
    widow = next(p["id"] for p in g.world().present() if p.get("role") == "widow")
    evs = play(g, "give the widow my phone")
    gift = next(e for e in evs if e["kind"] == "transfer" and e["payload"].get("item") == phone)
    play(g, "go to the market")
    for db in sources(g):
        chain = PV.custody(g.store, phone, db)
        assert [(r.holder, r.method) for r in chain] == [(g.pc, "origin"), (widow, "gift")]
        assert chain[1].event_id == gift["id"] and chain[1].frm == g.pc and chain[1].actor == actor_of(gift)
        assert chain[1].loc == inn and chain[1].t == gift["t_start"]
        assert PV.origin(g.store, phone, db, g.state) == (g.pc, chain[0])   # it was the PC's first, though the widow holds it now
    assert g.state["entities"][phone].get("owner") in (None, g.pc)


def test_a_made_thing_was_first_its_makers_where_it_was_made():
    g = game("p03-make")
    here = g.state["entities"][g.pc]["loc"]
    evs = play(g, "I carve a spoon from a bit of driftwood")
    made = next(e for e in evs if e["kind"] == "create_entity" and (e["payload"]["entity"]).get("made_by"))
    spoon = made["payload"]["entity"]["id"]
    for db in sources(g):
        who, rec = PV.origin(g.store, spoon, db, g.state)
        assert who == g.pc and rec.method == "craft" and rec.event_id == made["id"] and rec.loc == here and rec.t == made["t_start"]


def test_nothing_is_guessed_when_the_records_are_silent():
    g = game("p03-none")
    events = g.store.events()
    assert PV.custody(events, "ITM-999999") == []                          # an item no record mentions
    assert PV.origin(events, "ITM-999999", None, {"entities": {"ITM-999999": {"owner": "NPC-000001"}}}) == ("NPC-000001", None)
    assert PV.origin(events, "ITM-999999", None, {"entities": {"ITM-999999": {"made_by": "NPC-000002"}}}) == ("NPC-000002", None)
    assert PV.origin(events, "ITM-999999", None, {}) == (None, None)       # no record and no owner on the thing: unknown


def test_a_reviewed_acquisition_leaves_no_history_and_its_replacement_has_its_own(tmp_path):
    g = game("p03-rev", tmp_path / "c.db")
    play(g, "go to the market")
    seller = next(p["id"] for p in g.world().present() if p.get("role") == "stallholder")
    gift = next(e for e in play(g, "give 2 copper to the stallholder") if e["kind"] == "transfer")
    play(g, "/review I meant I buy 2 bread")
    g.store.db.close()
    g = turn.Game.open(str(tmp_path / "c.db"), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    for db in sources(g):
        recs = PV.acquisition(g.store, seller, "copper", db)
        assert gift["id"] not in {r.event_id for r in recs} and all(gift["id"] not in r.causes for r in recs)
        (b,) = PV.acquisition(g.store, g.pc, "bread", db)
        assert b.method == "purchase" and b.loc == g.state["entities"][g.pc]["loc"] and b.causes


def test_log_and_index_agree_on_every_record_of_a_long_stream(stream500, indexed):
    """Every provenance record of the 500-event synthetic stream, every field, read from the log and from the index."""
    _res, events, _final = stream500
    pairs = {(h, k) for (h, k) in indexed.execute("SELECT holder, key FROM provenance")}
    assert pairs
    for h, k in sorted(pairs):
        assert PV.acquisition(events, h, k) == PV.acquisition(events, h, k, indexed), (h, k)
    for (k,) in indexed.execute("SELECT DISTINCT key FROM provenance WHERE key LIKE 'ITM-%'"):
        assert PV.custody(events, k) == PV.custody(events, k, indexed), k


def test_an_index_from_before_p03_is_rebuilt_with_the_place_and_the_actor(tmp_path):
    import sqlite3
    g = game("p03-old", tmp_path / "c.db")
    play(g, "go to the market")
    market = g.state["entities"][g.pc]["loc"]
    play(g, "buy two bread")
    g.store.db.close()
    g.memory.db.close()
    ix = sqlite3.connect(str(tmp_path / "c.db.index"))                    # the index as P2 left it: no place, no actor
    ix.execute("DROP TABLE provenance")
    ix.execute("CREATE TABLE provenance(seq INTEGER, event_id TEXT, key TEXT, holder TEXT, frm TEXT, method TEXT, kind TEXT, qty INTEGER, "
               "t INTEGER, cites INTEGER, PRIMARY KEY(seq, key, holder)) WITHOUT ROWID")
    ix.execute("INSERT OR REPLACE INTO meta VALUES ('ix_version', '3')")
    ix.commit()
    ix.close()
    g = turn.Game.open(str(tmp_path / "c.db"), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert "loc" in {r[1] for r in g.memory.db.execute("PRAGMA table_info(provenance)")}
    (r,) = PV.acquisition(g.store, g.pc, "bread", g.memory.db)
    assert r.loc == market and r.method == "purchase" and r.actor
    assert index.checksums(g.memory.db) == index.checksums(fresh_index(g))


def test_a_rebuilt_index_places_each_record_where_it_happened_not_where_people_are_now(stream500, indexed):
    """The index rebuilt from the log keeps the place and the actor as they were at each event. Oracle: the log replayed
    one event at a time with `project.apply`; a record's place is the event's own place, else where its actor (else its
    receiver) stood just after it. Not vacuous: people have moved since many of these records, and the final state would
    give another place for them."""
    from runtime import project
    _res, events, final = stream500
    state, at = project.replay([]), {}
    for ev in events:
        state = project.apply(state, ev)
        actor = actor_of(ev)
        own = ev.get("loc") if str(ev.get("loc") or "").startswith("LOC-") else None
        for r in PV._rows(state, ev):
            holder = r[3]
            def where(s, who):
                loc = (s["entities"].get(who or "") or {}).get("loc")
                return loc if str(loc or "").startswith("LOC-") else None
            at[(r[0], r[2], holder)] = (own or where(state, actor) or where(state, holder),
                                        own or where(final, actor) or where(final, holder), actor)
    rows = indexed.execute("SELECT seq, key, holder, loc, actor FROM provenance").fetchall()
    assert rows and len(rows) == len(at)
    moved = 0
    for seq, key, holder, loc, actor in rows:
        then, now, who = at[(seq, key, holder)]
        assert (loc, actor) == (then, who), (seq, key, holder, loc, then)
        moved += then != now
    assert moved >= 5, f"only {moved} records whose people have moved since: the check would not tell then from now"
