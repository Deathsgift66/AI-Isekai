"""Tickets 2.1-2.3: rebuild equals incremental after 500 events; true-at-T queries; postings and FTS."""
import random

import pytest

from runtime import index as I, project


def test_rebuild_equals_incremental(stream500, indexed):
    res, events, final = stream500
    assert len(events) >= 500
    db2 = I.open_db()
    s = project.empty_state()
    I.rebuild(db2, s, [], res["claims"])
    for e in events:
        s = I.apply_and_index(db2, s, e)
    assert project.records(s) == project.records(final)
    assert I.checksums(db2) == I.checksums(indexed)
    assert db2.execute("SELECT value FROM meta WHERE key='seq'").fetchone()[0] == str(final["seq"])


def test_rebuild_is_idempotent(stream500, indexed):
    res, events, final = stream500
    before = I.checksums(indexed)
    I.rebuild(indexed, final, events, res["claims"])
    assert I.checksums(indexed) == before


def test_atom_rows_and_supersession(stream500, indexed):
    res, events, final = stream500
    assert indexed.execute("SELECT count(*) FROM atom").fetchone()[0] == len(final["atoms"])
    # single-valued attribute: at most one open row per (subject, attr)
    dup = indexed.execute("SELECT subject, attr, count(*) c FROM atom WHERE valid_to IS NULL AND rec_to IS NULL AND kind IN ('fact','edge') "
                          "GROUP BY subject, attr HAVING c > 1").fetchall()
    assert dup == []
    # every superseding atom has competitor pairs both ways
    for code, sup in indexed.execute("SELECT code, supersedes FROM atom WHERE supersedes IS NOT NULL"):
        assert indexed.execute("SELECT 1 FROM competitor WHERE code=? AND other=?", (code, sup)).fetchone()
        assert indexed.execute("SELECT 1 FROM competitor WHERE code=? AND other=?", (sup, code)).fetchone()
    # an hp write closed the previous row at this event's t_start
    pc = res["pc_id"]
    rows = indexed.execute("SELECT valid_from, valid_to, rec_to FROM atom WHERE subject=? AND attr='hp' AND kind='fact' ORDER BY rec_from", (pc,)).fetchall()
    assert len(rows) >= 2
    for (vf, vt, rt), (nvf, _, _) in zip(rows, rows[1:]):
        if vt is not None:
            assert vt <= nvf


def test_true_at_matches_projector(stream500, indexed):
    res, events, final = stream500
    rng = random.Random(22)
    subjects = [(a["subject"], a["attr"]) for a in final["atoms"] if a["kind"] == "fact" and a["attr"] in ("hp", "loc", "inventory.copper")]
    t_max = final["clock"]
    checked = 0
    for _ in range(50):
        subj, attr = rng.choice(subjects)
        t = rng.randint(0, t_max)
        assert I.true_at(indexed, subj, attr, t) == project.true_at(final, subj, attr, t)
        checked += 1
    assert checked == 50


def test_corrections_skipped_in_true_at(stream500, indexed):
    res, events, final = stream500
    corrected = [a for a in final["atoms"] if a["kind"] == "correction"]
    assert corrected, "stream should contain a correction"
    for c in corrected:
        assert I.true_at(indexed, c["subject"], c["attr"], c["valid_from"]) != c["supersedes"]


def test_event_entity_complete(stream500, indexed):
    res, events, final = stream500
    assert indexed.execute("SELECT count(*) FROM event").fetchone()[0] == len(events)
    for e in events:
        posted = {r[0] for r in indexed.execute("SELECT entity_id FROM event_entity WHERE seq=?", (e["seq"],))}
        expect = {p["id"] for p in e["participants"]} | {c["entity"] for c in e["changes"]}
        if e["kind"] == "create_entity":
            expect.add(e["payload"]["entity"]["id"])
        assert expect <= posted, e["id"]
    # (the synthetic stream has no threads, so this test used to check none: R7-F2. Threads are covered below, on a real mystery.)


def test_thread_events_get_thread_event_rows():
    """Threads get thread_event rows for every event that touched them. The expectation is read off the events (an id with the THR-
    prefix in a participant, a change or a created entity), never off the index; a campaign with a mystery has such events."""
    from runtime.tests.test_p34_mystery import game as mystery_game
    g = mystery_game()
    events = g.store.events()
    touching = {}
    for e in events:
        ids = {p["id"] for p in e["participants"]} | {c["entity"] for c in e["changes"]}
        if e["kind"] == "create_entity":
            ids.add(e["payload"]["entity"]["id"])
        for i in ids:
            if i.startswith("THR-"):
                touching.setdefault(e["seq"], set()).add(i)
    assert touching, "the campaign's mystery created a thread: the path under test must be reached"
    db = I.open_db()
    I.rebuild(db, g.state, events)
    for seq, tids in touching.items():
        got = {r[0] for r in db.execute("SELECT thread_id FROM thread_event WHERE seq=?", (seq,))}
        assert tids <= got, (seq, tids, got)
    # negative control: the same question against an index with the rows removed finds nothing, so the loop above can fail
    db.execute("DELETE FROM thread_event")
    seq = next(iter(touching))
    assert not db.execute("SELECT 1 FROM thread_event WHERE seq=?", (seq,)).fetchone()


def test_fts_finds_id_as_one_token(stream500, indexed):
    res, events, final = stream500
    npc = res["npcs"][0]["id"]
    hits = [eid for eid, _ in I.search(indexed, npc)]
    assert hits and hits[0] == npc
    assert I.search(indexed, npc[:-2]) == []  # a prefix of the id is not a token


def test_fts_names_fuzzy():
    db = I.open_db()
    s = project.empty_state()
    rv, rec = "0123456789ab", "2026-11-01T12:00:00Z"
    for i, name in enumerate(["Elara Venn", "Tobin", "Mara Vell", "Brother Ostin"], 1):
        ev = {"id": f"EVT-{i-1:06d}", "seq": i - 1, "turn": 0, "t_start": 0, "t_end": 0, "kind": "create_entity", "participants": [],
              "changes": [], "visibility": "public", "rules_version": rv, "recorded_at": rec,
              "payload": {"entity": {"id": f"NPC-{i:06d}", "type": "npc", "name": name}}}
        s = I.apply_and_index(db, s, ev)
    assert I.find_names(db, "Elra")[0][:2] == ("NPC-000001", "Elara")
    assert I.find_names(db, "Marra")[0][0] == "NPC-000003"
    assert I.find_names(db, "Tobbin")[0][0] == "NPC-000002"
    assert I.find_names(db, "xq") == []


def test_side_tables(stream500, indexed):
    res, events, final = stream500
    assert indexed.execute("SELECT count(*) FROM relationship").fetchone()[0] == len(final["relationships"])
    assert indexed.execute("SELECT count(*) FROM open_item").fetchone()[0] == len(final["open_items"])
    assert indexed.execute("SELECT count(*) FROM schedule").fetchone()[0] == len(final["schedule"])
    assert indexed.execute("SELECT count(*) FROM belief").fetchone()[0] == len(final["beliefs"])
    assert indexed.execute("SELECT count(*) FROM claim").fetchone()[0] == len(res["claims"])
    for f in res["factions"]:
        members = {r[0] for r in indexed.execute("SELECT entity_id FROM membership WHERE group_id=?", (f["id"],))}
        assert members == {e["id"] for e in final["entities"].values() if e.get("faction") == f["id"]}
    loc = final["entities"][res["pc_id"]]["loc"]
    assert indexed.execute("SELECT loc FROM entity WHERE id=?", (res["pc_id"],)).fetchone()[0] == loc
