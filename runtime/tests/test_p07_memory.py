"""Phase 7 (Memory) acceptance tests: the live index matches a rebuild, observations follow perception, character
memory decays while the engine forgets nothing, very old events stay reachable, reopen catches up."""
from runtime import index, llm, memory as MEM, narration as N, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(path=":memory:"):
    return turn.Game.create(path, BRIEF, "p7", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def test_live_index_equals_rebuild():
    g = game()
    for t in ["go to the market", "give 2 copper to the stallholder", '"Hello."', "I punch the stallholder", "wait an hour",
              "go to the inn", "I search the room"]:
        g.play(t)
    db = index.open_db()
    index.rebuild(db, g.state, g.store.events())
    assert index.checksums(db) == index.checksums(g.memory.db)


def test_observations_follow_perception():
    g = game()
    g.play("go to the market")
    s = stall(g)
    seq_before = g.state["seq"]
    g.play("I pickpocket the stallholder")
    new = [e for e in g.store.events() if e["seq"] > seq_before and e["kind"] == "transfer"]
    assert all(g.memory.witnessed(s["id"], e["seq"]) is None for e in new if e["visibility"] == "private")   # (vacuous at HEAD: no transfer; see below)
    absent = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") != g.state["entities"][g.pc]["loc"])
    assert not g.memory.db.execute("SELECT 1 FROM observation WHERE entity_id=? AND seq>?", (absent["id"], seq_before)).fetchall()
    # R7-F2: the pickpocket above commits no transfer at HEAD (the attempt is adjudicated, not staged as a theft), so the "unnoticed theft"
    # assertion never ran. The path is reached here with a private transfer staged through real events, in a room where the stallholder
    # is present but is neither a participant nor able to see a private event.
    victim = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != s["id"] and e.get("inventory", {}).get("copper", 0) >= 1)
    st, t, n, here = g.state, g.state["clock"], g.store.last_turn() + 1, g.state["entities"][g.pc]["loc"]
    have, mine = victim["inventory"]["copper"], st["entities"][g.pc]["inventory"].get("copper", 0)
    g._triples = []
    st, ev = g._raw(st, "transfer", {"itype": "copper", "qty": 1, "from": victim["id"], "to": g.pc}, t, t + 1, n,
                    parts=[(g.pc, "actor"), (victim["id"], "target")],
                    changes=[(victim["id"], "inventory.copper", "inc", have, have - 1), (g.pc, "inventory.copper", "inc", mine, mine + 1)],
                    loc=here, vis="private", summary="the PC lifts a coin")
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[ev], scene_text="", segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st
    assert g.state["entities"][s["id"]]["loc"] == here and ev["visibility"] == "private"
    assert g.memory.witnessed(s["id"], ev["seq"]) is None                  # present, but a private event is not seen by a bystander
    assert g.memory.witnessed(victim["id"], ev["seq"]) == "target"        # negative control: a participant does remember it
    assert g.memory.witnessed(g.pc, ev["seq"]) == "actor"


def test_character_memory_fades_engine_memory_does_not():
    assert MEM.strength("present", 0, 5 * 1440, False) < MEM.MR["recall_threshold"]
    assert MEM.strength("actor", 4, 5 * 1440, False) > 0.9
    assert MEM.strength("present", 0, 400 * 1440, True) == MEM.MR["trace_floor"]
    g = game()
    g.play("go to the market")
    g.play("give 2 copper to the stallholder")
    s = stall(g)
    for _ in range(6):
        g.play("wait until morning")
    gift = [m for m in g.memory.history(s["id"]) if m["kind"] == "transfer"]
    assert gift                                                      # the engine still has it
    later = g.memory.memories(s["id"], g.state["clock"], about=g.pc)
    assert all(m.strength >= MEM.MR["recall_threshold"] for m in later)


def test_old_events_reachable_without_loading_the_campaign():
    g = game()
    g.play("go to the market")
    g.play("give 1 copper to the stallholder")
    first_gift = max(e["seq"] for e in g.store.events() if e["kind"] == "transfer")
    for i in range(300):
        g.play(["wait 20 minutes", "look around", "go to the inn", "go to the market"][i % 4], f"r{i}")
    hist = g.memory.history(stall(g)["id"], limit=500)
    assert any(h["seq"] == first_gift for h in hist)
    t = g.store.events()[first_gift]["t_start"]
    assert g.memory.fact_at(g.pc, "inventory.copper", t) is not None


def test_reopen_catches_up_and_rebuilds_when_stale(tmp_path):
    p = tmp_path / "c.db"
    g = game(p)
    for t in ["go to the market", "give 1 copper to the stallholder"]:
        g.play(t)
    h = turn.Game.open(p, llm.ScriptedProvider(N.scripted_narrator), NOW)
    assert h.memory.indexed_seq() == h.store.head()[0]
    h.memory.stale = True
    h.memory.catch_up()
    db = index.open_db()
    index.rebuild(db, h.state, h.store.events())
    assert index.checksums(db) == index.checksums(h.memory.db)


def test_violence_has_an_actor_for_memory_and_emotion():
    g = game()
    g.play("go to the market")
    seq = g.state["seq"]
    g.play("I punch the stallholder")
    dmg = [e for e in g.store.events() if e["seq"] > seq and e["kind"] == "damage"]
    assert dmg and all(any(p["role"] == "actor" for p in e["participants"]) for e in dmg)
