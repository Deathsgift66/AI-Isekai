"""P4, memory, review and long campaigns (docs/working/PROVENANCE_AUDIT_AND_PLAN_2026-11-20.md, P4; spec sections 8, 9 and
test groups D and E): "how did I get it?" is answered from the live provenance records (`provenance.acquisition`), or says
plainly that the available records do not establish how; nothing the narrator wrote becomes a fact in memory, recall, the
chronicle or the Codex; a /review leaves no trace of what it superseded in any of them, across a reopen and an index rebuild;
and the acquisition method is still found, quickly and identically, after 100, 1,000 and 10,000 turns.

Real offline games (scripted narrator, dice forced where an attempt is rolled). Oracles are the committed event log read by
SQL or `store.events()`, never the function under test where it matters.

Which tests are which:
- behaviour (fail without P4's change: `inspection.acquired_lines`, `provenance.account/say`, `speech._acquired_from` and
  `world.acquired`): `test_inspect_*`, `test_an_old_record_*`, `test_the_seller_*`, `test_review_*` (each reads /inspect
  or asks the seller) and `test_long_campaign_*` (reads /inspect after reopen and rebuild);
- guards (confirm existing correct behaviour, pass before and after): `test_guard_*`.

The 10,000-turn case takes about a minute (build ~50 s), so it runs only with ISEKAI_LONG=1."""
from __future__ import annotations

import itertools
import json
import os
import time

import pytest

from runtime import index, llm, memory as MEM, narration as N, project, referee as RF, turn
from runtime import chronicle as CHR, inspection as INS, provenance as PV, recall as RCL
from runtime.tests.test_p01_narration import BRIEF, NOW

LONG = os.environ.get("ISEKAI_LONG") == "1"        # the 10,000-turn case, when it is slow (see test_long_campaign_*)


@pytest.fixture(autouse=True)
def _pace(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])


def game(seed, path=":memory:", narrator=N.scripted_narrator):
    g = turn.Game.create(str(path), BRIEF, seed, llm.ScriptedProvider(narrator), now_fn=NOW)
    assert g.play("/confirm off").kind == "command"
    return g


def reopen(g, path):
    g.store.db.close()
    return turn.Game.open(str(path), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def play(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind in ("turn", "command"), (line, r.kind, r.text)
    return r, g.store.events(seq0 + 1)


def role(g, r):
    return next(p["id"] for p in g.world().present() if p.get("role") == r)


def here(g):
    """The name of the place the PC stands in (P0-3: an acquisition is told with where it happened)."""
    return g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]


def inspect(g, what):
    return g.play(f"/inspect {what}").text


def said(g, line):
    """What the NPCs said this turn (their utterances in the log, lower case), not the narration around it."""
    _, evs = play(g, line)
    return " ".join(e["payload"]["text"] for e in evs if e["kind"] == "utterance" and e["payload"]["speaker"] != g.pc).lower()


def fresh_index(g):
    db = index.open_db(":memory:")
    MEM.rebuild(db, g.store)
    assert index.checksums(db) == index.checksums(g.memory.db)
    return db


def chronicle(g):
    return "\n".join(e["text"] for e in CHR.entries(g))


def recall_text(g):
    """Everything the PC's recall can offer: shared history with each person present and the PC's own knowledge."""
    w = g.world()
    evs = RCL.knowledge(g.memory, w, g.pc, 200)
    for p in w.present():
        evs += RCL.shared(g.memory, w, p["id"], 200)
    return "\n".join(e.text for e in evs)


METHOD_WORDS = ("bought", "gave you", "lent", "stole", "found", "made it", "paid you", "left to you", "brought")


# ---------- 1. "how did I get it?" (spec 8.3) ----------

def test_inspect_says_how_a_bought_thing_was_got():
    g = game("pv-buy")
    play(g, "go to the market")
    _, evs = play(g, "buy two bread")
    goods = next(e for e in evs if e["kind"] == "transfer" and e["payload"].get("itype") == "bread")
    assert goods["payload"]["method"] == "purchase"                     # the oracle: the log
    text = inspect(g, "bread")
    assert f"Day 1: You bought 2 bread from the stallholder at {here(g)}." in text, text


def test_inspect_says_the_records_do_not_establish_how_and_never_guesses():
    g = game("pv-buy")
    have = g.state["entities"][g.pc]["inventory"]["copper"]
    assert have and not [e for e in g.store.events() if e["kind"] == "transfer" and e["payload"]["to"] == g.pc]
    text = inspect(g, "copper")                                         # seeded coin: no record says how
    assert "You have the copper, but the available records do not establish how you first acquired it." in text, text
    assert not any(w in text for w in METHOD_WORDS), text


def test_an_old_record_without_method_is_said_as_unknown():
    """A transfer recorded before P2 (no `method`): who it came from is on record, how is not, and the account says so."""
    g = game("pv-old")
    play(g, "go to the market")
    play(g, "buy 1 bread")
    old = []
    for e in g.store.events():
        e = json.loads(json.dumps(e))
        if e["kind"] == "transfer":
            e["payload"].pop("method")
        old.append(e)
    name = lambda i: g.state["entities"][i]["name"] if i.startswith("LOC-") else "the stallholder"   # noqa: E731
    lines = PV.account(old, g.pc, "bread", "bread", name, lambda t: 1, have=1)
    assert lines == [f"Day 1: 1 bread came to you from the stallholder at {here(g)}; the records do not say how.",
                     "You have the bread, but the available records do not establish how you first acquired it."]


def test_inspect_a_made_and_a_found_thing_and_a_keepsake():
    g = game("ag3-o")
    for _ in range(3):
        play(g, "I search behind the stacked sacks")
    _, evs = play(g, "I pry at the loose stones near the door")
    found = next(e for e in evs if e["kind"] == "discover")["payload"]
    place = g.state["entities"][found["at"]]["name"]
    assert f"You found {found['qty']} {found['itype']} at {place}." in inspect(g, found["itype"])
    _, evs = play(g, "I carve a spoon from a bit of driftwood")
    spoon = next(e for e in evs if e["kind"] == "create_entity")["payload"]["entity"]
    assert f": You made it at {here(g)}." in inspect(g, "spoon")
    text = inspect(g, "keepsake")                                       # its origin is told once, by the keepsake line
    assert "A keepsake from the life you left." in text and "You brought it" not in text
    assert spoon["made_by"] == g.pc


def test_the_seller_remembers_how_the_pc_got_it():
    """Asked "how did I get the bread?", the one who sold it answers from the record of the sale (it said "I don't know that
    you did any such thing" before P4); asked of the one who paid a wage, the wage."""
    g = game("pv-buy")
    play(g, "go to the market")
    play(g, "buy two bread")
    words = said(g, '"How did I get the bread?"')
    assert "you bought 2 bread from me" in words, words
    g = game("ag3-o")
    play(g, "I help the innkeeper with the day's work")
    play(g, "talk to the innkeeper")
    words = said(g, '"How did I get this copper?"')
    assert "i paid you 2 copper for your work" in words, words


def test_guard_someone_who_took_no_part_does_not_say_how():
    g = game("pv-buy")
    play(g, "go to the market")
    play(g, "buy two bread")
    play(g, "go to the inn")
    play(g, "talk to the innkeeper")
    words = said(g, '"How did I get the bread?"')
    assert "bought" not in words and "bread from" not in words, words


def test_guard_a_lift_is_never_told_by_its_mark():
    g = game("p22a")
    play(g, "go to the market")
    play(g, "I pickpocket the stallholder")
    assert PV.how_acquired(g.store, g.pc, "copper", db=g.memory.db) == "theft"
    words = said(g, '"How did I get this copper?"')
    assert "stole" not in words and "from me" not in words, words


# ---------- 2. memory integrity (spec 8.2, D6/D7): narrated text never becomes a fact ----------

INVENTED = "silver key"
SHIPPED = "A brass lantern with a cracked green pane hangs from a hook above the bench."   # pure description: it ships


def inventing(req):
    """The scripted narrator plus one sentence no event supports: a find, a gift in the PC's past and a named benefactor."""
    out = N.scripted_narrator(req)
    c = N.contract_from_request(req)
    if not c or not c.get("beats"):
        return out
    bid = c["beats"][0]["id"]
    extra = (f"[narrate {bid}] Under the bench you find a tarnished {INVENTED}, and you remember that old Harrow Vell gave you "
             f"that {INVENTED} as payment for mending his roof.\n[narrate {bid}] {SHIPPED}\n")
    head, sep, tail = out.partition(f"[stop {bid}]")
    return head + extra + sep + tail if sep else extra + out


def test_guard_an_invented_find_and_history_never_reach_memory_recall_chronicle_or_codex():
    """The claim gate drops the invented find and history; the description ships to the player. Neither is in canon, and so
    neither is in anything memory, recall, the chronicle or the Codex say."""
    g = game("pv-invent", narrator=inventing)
    shown = [play(g, line)[0].text for line in ("go to the market", "buy two bread", "I search under the bench", "talk to the stallholder")]
    assert any(SHIPPED in t for t in shown)                             # model text did reach the player
    words = (INVENTED, "harrow", "lantern")
    for e in g.store.events():                                          # canon: no event, summary or payload carries it
        body = json.dumps(e).lower()
        assert not any(w in body for w in words), e
    for text in (chronicle(g), recall_text(g), g.play("/codex").text, g.play("/codex Harrow").text, inspect(g, "key"),
                 inspect(g, "lantern"), inspect(g, "bread"), g.play("/standing").text):
        assert not any(w in text.lower() for w in words), text
    assert PV.acquisition(g.store, g.pc, "key") == [] and not any("key" in k for k in g.state["entities"][g.pc]["inventory"])
    assert [r.method for r in PV.acquisition(g.store, g.pc, "bread", db=g.memory.db)] == ["purchase"]


def test_guard_chronicle_and_recall_lines_are_event_summaries():
    """Every chronicle line cites a live event, and recall's evidence cites live events (or a belief's claim), never prose."""
    g = game("pv-invent", narrator=inventing)
    play(g, "go to the market")
    play(g, "buy two bread")
    live = {e["id"] for e in g.store.events() if g.store.live_seq(e["seq"])}
    ents = CHR.entries(g)
    assert ents and all(e["id"] in live for e in ents)
    w = g.world()
    for ev in RCL.knowledge(g.memory, w, g.pc, 200) + RCL.shared(g.memory, w, role(g, "stallholder"), 200):
        assert ev.seq is None or g.store.live_seq(ev.seq)


# ---------- 3. /review (test group E) ----------

def test_review_a_find_undone_leaves_no_find_anywhere():
    g = game("ag3-o")
    for _ in range(3):
        play(g, "I search behind the stacked sacks")
    _, evs = play(g, "I pry at the loose stones near the door")
    found = next(e for e in evs if e["kind"] == "discover")
    itype = found["payload"]["itype"]
    assert "You found" in inspect(g, itype) and PV.how_acquired(g.store, g.pc, itype) == "find"
    play(g, "/review I meant I wait a while")
    (rng,) = g.store.superseded()
    assert rng["first"] <= found["seq"] <= rng["last"] and not g.state["entities"][g.pc]["inventory"].get(itype)
    assert PV.acquisition(g.store, g.pc, itype) == [] == PV.acquisition(g.store, g.pc, itype, db=g.memory.db)
    assert PV.acquisition(g.store, g.pc, itype, db=fresh_index(g)) == []
    assert "You found" not in inspect(g, itype)
    assert found["id"] not in {e["id"] for e in CHR.entries(g)} and itype not in chronicle(g)


def test_review_a_gift_redone_as_a_purchase():
    g = game("rv1")
    play(g, "go to the market")
    seller = role(g, "stallholder")
    _, evs = play(g, "give 2 copper to the stallholder")
    gift = next(e for e in evs if e["kind"] == "transfer")
    assert gift["payload"]["method"] == "gift" and PV.how_acquired(g.store, seller, "copper") == "gift"
    play(g, "/review I meant I buy 2 bread")
    for db in (None, g.memory.db, fresh_index(g)):
        assert [r.method for r in PV.acquisition(g.store, seller, "copper", db=db)] == ["sale"]
        assert [r.method for r in PV.acquisition(g.store, g.pc, "bread", db=db)] == ["purchase"]
    assert gift["id"] not in {r.event_id for r in PV.acquisition(g.store, seller, "copper")}
    assert f"You bought 2 bread from the stallholder at {here(g)}." in inspect(g, "bread")
    words = said(g, '"How did I get the bread?"')
    assert "you bought 2 bread from me" in words and "gave" not in words, words


def test_review_a_purchase_redone_as_a_refusal():
    g = game("rv1")
    play(g, "go to the market")
    play(g, "buy 2 bread")
    assert "You bought 2 bread" in inspect(g, "bread")
    play(g, "/review I meant I buy 40 bread")
    assert not g.state["entities"][g.pc]["inventory"].get("bread")
    assert PV.acquisition(g.store, g.pc, "bread", db=g.memory.db) == []
    text = inspect(g, "bread")
    assert "bought" not in text and "records" not in text, text          # nothing held, nothing on record: nothing said
    assert "bread" not in chronicle(g).lower()
    words = said(g, '"How did I get the bread?"')
    assert "bought" not in words, words


def test_guard_review_an_npc_revelation_undone_is_not_known_or_remembered():
    g = game("val6")
    _, evs = play(g, 'ask the innkeeper "what is your name?"')
    tell = next(e for e in evs if e["kind"] == "tell" and e["payload"]["listener"] == g.pc)
    cid = tell["payload"]["claim_id"]
    statement = g.state["claims"][cid]["statement"]
    # the stolen thing the innkeeper speaks of (the town's mystery; drawn over its people, so it follows the world's seeding:
    # a brass compass before the wealthy and their guards were seeded, 2026-11-22)
    word = next(e["item"] for e in g.state["entities"].values() if e.get("kind") == "mystery")
    assert word in statement and word in chronicle(g)
    assert any(b["claim_id"] == cid and b["holder_id"] == g.pc and b["valid_to"] is None for b in g.state["beliefs"])
    play(g, "/review I meant I go to the market")
    (rng,) = g.store.superseded()
    assert rng["first"] <= tell["seq"] <= rng["last"]
    assert not any(b["claim_id"] == cid and b["holder_id"] == g.pc for b in g.state["beliefs"])
    assert word not in chronicle(g) and word not in recall_text(g).lower()
    assert word not in g.play("/codex").text.lower()
    fresh = fresh_index(g)
    assert not fresh.execute("SELECT 1 FROM observation WHERE seq BETWEEN ? AND ?", (rng["first"], rng["marker"])).fetchone()


def test_review_reopened_and_rebuilt_answers_the_same(tmp_path):
    path = tmp_path / "rv.db"
    g = game("rv1", path)
    play(g, "go to the market")
    seller, pc = role(g, "stallholder"), g.pc
    play(g, "give 2 copper to the stallholder")
    play(g, "/review I meant I buy 2 bread")
    want = (PV.acquisition(g.store, pc, "bread"), PV.acquisition(g.store, seller, "copper"), inspect(g, "bread"))
    g = reopen(g, path)
    for db in (None, g.memory.db, fresh_index(g)):
        assert (PV.acquisition(g.store, pc, "bread", db=db), PV.acquisition(g.store, seller, "copper", db=db)) == want[:2]
    assert inspect(g, "bread") == want[2] and "You bought 2 bread" in want[2]
    assert [r.method for r in want[1]] == ["sale"]
    g.store.db.close()


# ---------- 4. long campaigns (test group D1-D3, D8; Gate I) ----------

def filler(g, turns):
    """`turns` turns of ordinary life after the real play, each committed as its own turn: small talk between the PC and the
    stallholder, and a coin passing between two townsfolk as a gift (every fifth turn a wage the innkeeper pays the PC
    instead): noise of the kinds and keys the lookups read. Every event goes through the projector (project.replay) and
    the store's commit; the index then catches up from canon with a full rebuild."""
    st = g.state
    pc, seller = g.pc, role(g, "stallholder")
    keeper = next(i for i, e in st["entities"].items() if e.get("role") == "innkeeper")
    a, b = sorted(i for i, e in st["entities"].items() if e.get("type") == "npc" and i not in (seller, keeper)
                  and e.get("inventory", {}).get("copper"))[:2]
    here = st["entities"][pc]["loc"]
    coin = {i: st["entities"][i].get("inventory", {}).get("copper") for i in (pc, a, b, keeper)}
    seq, t, state = st["seq"], st["clock"], st
    for k in range(turns):
        tn, evs = g.store.last_turn() + 1, []

        def ev(kind, payload, parts, changes=(), summary="speaks"):
            nonlocal seq
            seq += 1
            evs.append({"id": f"EVT-{seq:06d}", "seq": seq, "turn": tn, "t_start": t, "t_end": t, "kind": kind,
                        "participants": [{"id": i, "role": r} for i, r in parts], "changes": list(changes), "visibility": "local",
                        **project.stamp(), "recorded_at": NOW(), "summary": summary, "salience": 1, "location_id": here,
                        "payload": payload})
        ev("utterance", {"speaker": pc, "listener": seller, "text": f"nice weather, number {k}", "act": "small_talk", "topic": "",
                         "claims": []}, [(pc, "actor"), (seller, "target")])
        frm, to, method = (keeper, pc, "wage") if k % 5 == 0 else (a, b, "gift") if k % 2 == 0 else (b, a, "gift")
        if coin[frm]:
            ch = [{"entity": frm, "path": "inventory.copper", "op": "inc", "before": coin[frm], "after": coin[frm] - 1},
                  {"entity": to, "path": "inventory.copper", "op": "inc", "before": coin[to], "after": (coin[to] or 0) + 1}]
            coin[frm], coin[to] = coin[frm] - 1, (coin[to] or 0) + 1
            ev("transfer", {"itype": "copper", "qty": 1, "from": frm, "to": to, "method": method},
               [(frm, "actor"), (to, "target")], ch, "a coin changes hands")
        base, state = state["seq"], project.replay(evs, state)
        g.store.commit_turn(request_id=None, turn=tn, base_seq=base, events=evs, scene_text="", segments=[],
                            scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
        g.state = state                                 # the commit guard reads the game's head state: keep it current
        t += 10
    assert MEM.rebuild(g.memory.db, g.store) == "full"                 # the whole log replays under the projector


def lookup_ms(g, db, reps=20):
    t0 = time.perf_counter()
    for _ in range(reps):
        PV.acquisition(g.store, g.pc, "bread", db=db)
    return (time.perf_counter() - t0) / reps * 1000


@pytest.mark.parametrize("turns", [100, 1000, pytest.param(10000, marks=pytest.mark.skipif(not LONG, reason="ISEKAI_LONG=1"))])
def test_long_campaign_the_acquisition_is_found_after_many_turns(tmp_path, turns):
    path = tmp_path / f"long{turns}.db"
    g = game("pv-buy", path)
    play(g, "go to the market")
    _, evs = play(g, "buy two bread")                                   # the one real acquisition, early
    bought = next(e for e in evs if e["kind"] == "transfer" and e["payload"].get("itype") == "bread")
    t0 = time.perf_counter()
    filler(g, turns)
    build = time.perf_counter() - t0
    assert g.store.last_turn() >= turns
    pc = g.pc
    want = [(bought["id"], "purchase")]
    got = lambda db: [(r.event_id, r.method) for r in PV.acquisition(g.store, pc, "bread", db=db)]   # noqa: E731
    assert got(g.memory.db) == want and PV.how_acquired(g.store, pc, "bread", db=g.memory.db) == "purchase"
    wages = [r for r in PV.acquisition(g.store, pc, "copper", db=g.memory.db) if r.method == "wage"]
    assert len(wages) == len([e for e in g.store.events() if e["kind"] == "transfer" and e["payload"]["to"] == pc
                              and e["payload"].get("method") == "wage"]) > 0     # the noise is read, and kept apart
    ms_index = lookup_ms(g, g.memory.db)
    t0 = time.perf_counter()
    assert got(None) == want                                            # the log path agrees (and is the slow one)
    ms_log = (time.perf_counter() - t0) * 1000
    text = inspect(g, "bread")
    assert f"Day 1: You bought 2 bread from the stallholder at {here(g)}." in text, text
    g = reopen(g, path)                                                 # D8: reopen
    assert got(g.memory.db) == want and inspect(g, "bread") == text
    t0 = time.perf_counter()
    fresh = fresh_index(g)                                              # cache rebuild: equal to the live index
    rebuild = time.perf_counter() - t0
    assert got(fresh) == want
    ms_fresh = lookup_ms(g, fresh)
    print(f"\n{turns} turns ({g.state['seq'] + 1} events): build {build:.1f} s, rebuild {rebuild:.1f} s; lookup "
          f"{ms_index:.2f} ms indexed, {ms_fresh:.2f} ms rebuilt index, {ms_log:.0f} ms from the log")
    assert ms_index < 50 and ms_fresh < 50, (ms_index, ms_fresh)       # Gate I: an indexed lookup stays cheap
    g.store.db.close()
    for f in tmp_path.iterdir():
        f.unlink()
