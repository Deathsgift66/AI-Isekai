"""P2, acquisition provenance (docs/working/PROVENANCE_AUDIT_AND_PLAN_2026-11-20.md): every transfer says how its receiver
came by the thing (`method`, a closed enum the projector never reads), and `provenance` answers "how did they get it" over
the live log, or the index for a long campaign, never guessing.

Real offline games (scripted narrator, dice forced where an attempt is rolled). Oracles: the committed event log and the
projected state, read independently of the module under test where it matters."""
from __future__ import annotations

import ast
import copy
import itertools
import time
from pathlib import Path

import pytest

from runtime import chain, effects as FX, home as HOME, index, llm, memory as MEM, narration as N, project
from runtime import provenance as PV, referee as RF, supersede as SUP, turn
from runtime.tests.fixtures import stream
from runtime.tests.test_p01_narration import BRIEF, NOW

RUNTIME = Path(__file__).resolve().parents[1]
SCHEMA_METHODS = set(chain.SCHEMA["$defs"]["p_transfer"]["properties"]["method"]["enum"])


@pytest.fixture(autouse=True)
def _pace(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])


def game(seed, path=":memory:"):
    return turn.Game.create(str(path), BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def play(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    if r.kind == "confirm":
        r = g.play("yes")
    assert r.kind in ("turn", "command"), (line, r.kind)
    return g.store.events(seq0 + 1)


def role(g, r):
    return next(p["id"] for p in g.world().present() if p.get("role") == r)


def both(g, holder, key):
    """The answer from the log and from the live index: always the same."""
    log, ix = PV.acquisition(g.store, holder, key), PV.acquisition(g.store, holder, key, db=g.memory.db)
    assert log == ix
    return log


def every_transfer_has_a_method(g):
    for e in g.store.events():
        if e["kind"] == "transfer":
            assert e["payload"].get("method") in SCHEMA_METHODS, e


def index_matches_rebuild(g):
    fresh = index.open_db(":memory:")
    MEM.rebuild(fresh, g.store)
    assert index.checksums(fresh) == index.checksums(g.memory.db)
    return fresh


# ---------- every emitter says how ----------

def _transfer_calls():
    """Every call in the runtime that builds a transfer event: ev / M.ev / raw / cx.raw / self._raw with "transfer"."""
    out = []
    for path in sorted(RUNTIME.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name not in ("ev", "raw", "_raw"):
                continue
            args = node.args
            i = next((k for k, a in enumerate(args) if isinstance(a, ast.Constant) and a.value == "transfer"), None)
            if i is None or i + 1 >= len(args):
                continue
            keys = {k.value for d in ast.walk(args[i + 1]) if isinstance(d, ast.Dict) for k in d.keys if isinstance(k, ast.Constant)}
            out.append((f"{path.name}:{node.lineno}", "method" in keys))
    return out


def test_every_transfer_built_in_the_runtime_names_its_method():
    calls = _transfer_calls()
    assert len(calls) >= 25                                       # the scan finds the emitters (it is not vacuous)
    assert [c for c, ok in calls if not ok] == []


def test_method_is_optional_closed_and_never_read_by_replay():
    p = chain.SCHEMA["$defs"]["p_transfer"]
    assert "method" not in p["required"] and {"purchase", "sale", "gift", "loan", "theft", "wage", "repayment", "unknown"} <= SCHEMA_METHODS
    for name in project.REPLAY_CODE:                              # the projector and every replay file ignore it
        assert '"method"' not in (RUNTIME / name).read_text(), name
    g = game("pv-schema")
    play(g, "go to the market")
    play(g, "buy 1 bread")
    ev = copy.deepcopy(next(e for e in g.store.events() if e["kind"] == "transfer"))
    assert chain.event_errors(ev) == []
    ev["payload"]["method"] = "borrowed"                          # closed: no word the enum lacks
    assert chain.event_errors(ev)
    ev["payload"].pop("method")                                   # an old event without it is valid
    assert chain.event_errors(ev) == []


# ---------- end to end through play ----------

def test_buy_is_a_purchase_and_its_payment_is_the_same_deal():
    g = game("pv-buy")
    play(g, "go to the market")
    seller = role(g, "stallholder")
    evs = play(g, "buy two bread")
    goods = next(e for e in evs if e["kind"] == "transfer" and e["payload"].get("itype") == "bread")
    pay = next(e for e in evs if e["kind"] == "transfer" and e["payload"].get("itype") == "copper")
    (got,) = both(g, g.pc, "bread")
    assert (got.method, got.frm, got.event_id, got.qty, got.deal) == ("purchase", seller, goods["id"], 2, pay["id"])
    (paid,) = both(g, seller, "copper")
    assert (paid.method, paid.frm, paid.deal) == ("sale", g.pc, goods["id"])
    assert PV.how_acquired(g.store, g.pc, "bread") == "purchase"
    every_transfer_has_a_method(g)
    index_matches_rebuild(g)


def test_selling_a_made_thing_links_the_goods_and_the_payment_through_causes():
    """The PC sells what they made (effects.sold): the goods leg comes first and the payment cites it, so the two are one
    sale even though neither is the root of the action."""
    g = game("pv-sell")
    play(g, "go to the market")
    buyer = role(g, "stallholder")
    play(g, "I buy a rope.")
    play(g, "I craft a snare from the rope.")
    snare = next(k for k, q in g.state["entities"][g.pc]["inventory"].items() if q and g.state["entities"].get(k, {}).get("made_by") == g.pc)
    evs = play(g, "I sell the snare to the stallholder.")   # 2026-12-02 (owner: traders buy): sold at the trader's bid, no yes needed
    give, pay = [e for e in evs if e["kind"] == "transfer"]
    assert give["payload"]["item"] == snare and pay["payload"]["itype"] == "copper"
    root = evs[0]
    assert give["id"] != root["id"] and g.state["events"][give["seq"]]["code"] in pay["causes"]      # the payment cites the goods
    (got,) = both(g, buyer, snare)
    assert (got.method, got.frm, got.deal) == ("purchase", g.pc, pay["id"])
    assert both(g, g.pc, "copper")[-1][:3] == (pay["id"], pay["seq"], "sale")
    chain_ = PV.custody(g.store, snare)
    assert [(r.method, r.holder) for r in chain_] == [("craft", g.pc), ("purchase", buyer)]
    assert PV.custody(g.store, snare, db=g.memory.db) == chain_
    every_transfer_has_a_method(g)


def test_steal_is_theft():
    g = game("p22a")
    play(g, "go to the market")
    mark = role(g, "stallholder")
    evs = play(g, "I pickpocket the stallholder")
    lift = next(e for e in evs if e["kind"] == "transfer")
    assert lift["payload"]["covert"] and lift["payload"]["method"] == "theft"
    (got,) = both(g, g.pc, "copper")
    assert (got.method, got.frm, got.event_id) == ("theft", mark, lift["id"])


def test_work_pays_a_wage_and_a_gift_given_is_a_gift_received():
    g = game("ag3-o")
    keeper = role(g, "innkeeper")
    evs = play(g, "I help the innkeeper with the day's work")
    wage = next(e for e in evs if e["kind"] == "transfer")
    assert wage["payload"]["for"] == "work" and wage["payload"]["method"] == "wage"
    assert both(g, g.pc, "copper")[-1].method == "wage"
    evs = play(g, "give 2 copper to the innkeeper")
    gift = next(e for e in evs if e["kind"] == "transfer")
    assert gift["payload"]["method"] == "gift"
    assert both(g, keeper, "copper")[-1][:3] == (gift["id"], gift["seq"], "gift")


def test_a_gift_from_someone_fond_of_the_pc_is_a_gift():
    """The world's own kindness (effects.kindness, as autonomy presses it on the PC): the builder says gift, and the
    provenance of that event reads gift (no turn makes it on demand, so it is staged here as the runner does)."""
    g = game("ag3-o")
    keeper = role(g, "innkeeper")
    st = g.state
    (e,) = FX.kindness(st, keeper, g.pc, [("copper", 1)], st["entities"][g.pc]["loc"])
    assert e["payload"]["method"] == "gift"
    st2, ev = g._raw(copy.deepcopy(st), e["kind"], e["payload"], st["clock"], st["clock"], 99,
                     parts=[(p["id"], p["role"]) for p in e["participants"]],
                     changes=[tuple(c[k] for k in ("entity", "path", "op", "before", "after")) for c in e["changes"]])
    (got,) = PV.acquisition(g.store.events() + [ev], g.pc, "copper")
    assert (got.method, got.frm) == ("gift", keeper)


def test_a_copper_loan_and_its_repayment():
    g = game("ag3-o")
    play(g, "go to the market")
    lender = role(g, "midwife")
    play(g, "talk to the midwife")
    play(g, '"Could you lend me 2 copper?"')
    evs = play(g, "yes")
    loan = next(e for e in evs if e["kind"] == "transfer")
    assert loan["payload"] == {"itype": "copper", "qty": 2, "from": lender, "to": g.pc, "method": "loan"}
    assert both(g, g.pc, "copper")[-1][:4] == (loan["id"], loan["seq"], "loan", lender)
    evs = play(g, "give 2 copper to the midwife")
    back = next(e for e in evs if e["kind"] == "transfer")
    assert back["payload"]["for"] == "debt" and back["payload"]["method"] == "repayment"
    assert any(e["kind"] == "fulfil" for e in evs)
    assert both(g, lender, "copper")[-1][:4] == (back["id"], back["seq"], "repayment", g.pc)
    every_transfer_has_a_method(g)


def test_find_and_craft_and_two_same_named_things_keep_their_own_histories():
    g = game("ag3-o")
    keeper = role(g, "innkeeper")
    for _ in range(3):
        play(g, "I search behind the stacked sacks")
    evs = play(g, "I pry at the loose stones near the door")
    found = next(e for e in evs if e["kind"] == "discover")
    (got,) = both(g, g.pc, found["payload"]["itype"])
    assert (got.method, got.event_id, got.frm) == ("find", found["id"], found["payload"]["at"])
    spoons = []
    for _ in range(2):
        evs = play(g, "I carve a spoon from a bit of driftwood")
        spoons.append(next(e for e in evs if e["kind"] == "create_entity")["payload"]["entity"]["id"])
    a, b = spoons
    assert a != b and g.state["entities"][a]["name"] == g.state["entities"][b]["name"]
    assert [r.method for r in both(g, g.pc, a)] == ["craft"] and [r.method for r in both(g, g.pc, b)] == ["craft"]
    evs = play(g, "give the spoon to the innkeeper")
    given = next(e for e in evs if e["kind"] == "transfer")["payload"]["item"]
    kept = b if given == a else a
    assert [(r.method, r.holder) for r in PV.custody(g.store, given)] == [("craft", g.pc), ("gift", keeper)]
    assert [(r.method, r.holder) for r in PV.custody(g.store, kept)] == [("craft", g.pc)]
    assert PV.how_acquired(g.store, keeper, given) == "gift" and PV.how_acquired(g.store, keeper, kept) == "unknown"
    assert PV.how_acquired(g.store, g.pc, kept, db=g.memory.db) == "craft"
    index_matches_rebuild(g)


def rent(g):
    inn = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    play(g, f"go to {g.state['entities'][inn['home_loc']]['name']}")
    play(g, "talk to the innkeeper")
    play(g, '"I would like to rent a room for the week."')
    play(g, "yes")
    return inn["id"]


def test_keepsake_rent_and_a_stash_and_back_is_not_an_acquisition():
    g = game("p36")
    (iid,) = HOME.keepsakes(g.state, g.pc)
    assert [r.method for r in both(g, g.pc, iid)] == ["origin"]
    landlord = rent(g)
    assert both(g, landlord, "copper")[-1].method == "rent"
    for _ in range(2):                                            # repeated moves keep the original acquisition
        play(g, "I put my keepsake away in my room")
        assert not g.state["entities"][g.pc]["inventory"].get(iid)
        play(g, "I take my keepsake out of my stash")
        assert g.state["entities"][g.pc]["inventory"][iid] == 1
    moves = [e for e in g.store.events() if e["kind"] == "transfer" and e["payload"].get("item") == iid]
    assert len(moves) == 4 and {e["payload"]["method"] for e in moves} == {"stash"}
    assert [r.method for r in both(g, g.pc, iid)] == ["origin"] and PV.how_acquired(g.store, g.pc, iid) == "origin"
    sid = HOME.stash_id(g.state, g.pc)
    assert [r.holder for r in PV.custody(g.store, iid)] == [g.pc, sid, g.pc, sid, g.pc]
    assert PV.acquisition(g.store, sid, iid) == []                 # put away is not came by


def test_an_old_transfer_without_method_reads_unknown():
    g = game("pv-old")
    play(g, "go to the market")
    play(g, "buy 1 bread")
    old = []
    for e in g.store.events():
        e = copy.deepcopy(e)
        if e["kind"] == "transfer":
            e["payload"].pop("method")                            # as recorded before P2
            assert chain.event_errors(e) == []
        old.append(e)
    assert project.records(project.replay(old)) == project.records(g.state)    # the projector never read it
    (got,) = PV.acquisition(old, g.pc, "bread")
    assert got.method == "unknown" and PV.how_acquired(old, g.pc, "bread") == "unknown"
    assert PV.how_acquired(old, g.pc, "wine") == "unknown"        # nothing at all: unknown, never a guess


def test_a_reviewed_purchase_replaced_by_a_refusal_leaves_no_acquisition():
    g = game("rv1")
    play(g, "/confirm off")
    play(g, "I go to the market")
    seller = role(g, "stallholder")
    play(g, "I buy 2 bread")
    assert [r.method for r in both(g, g.pc, "bread")] == ["purchase"]
    play(g, "/review I meant I buy 40 bread")
    (rng,) = g.store.superseded()
    assert not g.state["entities"][g.pc]["inventory"].get("bread")
    bought = [e for e in g.store.events() if e["kind"] == "transfer" and e["payload"].get("itype") == "bread"]
    assert bought and all(rng["first"] <= e["seq"] <= rng["last"] for e in bought)    # still in the log, for audit
    assert both(g, g.pc, "bread") == [] and PV.how_acquired(g.store, g.pc, "bread") == "unknown"
    assert both(g, seller, "copper") == []
    fresh = index_matches_rebuild(g)
    assert PV.acquisition(g.store, g.pc, "bread", db=fresh) == []
    assert not g.memory.db.execute("SELECT 1 FROM provenance WHERE seq BETWEEN ? AND ?", (rng["first"], rng["marker"])).fetchone()


def test_reopened_store_gives_the_same_answers(tmp_path):
    path = tmp_path / "camp.db"
    g = game("pv-reopen", path)
    play(g, "go to the market")
    play(g, "buy two bread")
    (iid,) = HOME.keepsakes(g.state, g.pc)
    want = (both(g, g.pc, "bread"), both(g, g.pc, iid), PV.custody(g.store, iid))
    pc = g.pc
    g.store.db.close()
    g2 = turn.Game.open(str(path), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert (both(g2, pc, "bread"), both(g2, pc, iid), PV.custody(g2.store, iid, db=g2.memory.db)) == want
    assert want[0][0].method == "purchase" and want[1][0].method == "origin"


# ---------- the index ----------

def test_index_rebuild_and_update_agree_on_provenance(stream500):
    res, events, final = stream500
    a, b = index.open_db(), index.open_db()
    index.rebuild(a, final, events, res["claims"])
    state = project.replay([])
    for ev in events:
        after = project.apply(state, ev)
        index.update(b, state, after, ev)
        state = after
    index.put_claims(b, res["claims"])
    assert "provenance" in index.TABLES
    assert index.checksums(a)["provenance"] == index.checksums(b)["provenance"]
    n = a.execute("SELECT count(*) FROM provenance").fetchone()[0]
    assert n == sum(1 for e in events if e["kind"] == "transfer") + sum(1 for e in events if e["kind"] == "discover") and n > 0
    assert {m for (m,) in a.execute("SELECT DISTINCT method FROM provenance WHERE kind='transfer'")} == {"unknown"}   # old-style events


def test_a_thousand_turn_stream_is_answered_fast_from_the_index():
    res = stream.campaign("pv1000")
    events, final = stream.extend(res, 2000, "pv1000")          # two events a turn: 1,000 turns
    assert events[-1]["turn"] >= 1000
    db = index.open_db()
    index.rebuild(db, final, events, res["claims"])
    pc = res["pc_id"]
    holders = sorted({e["payload"]["to"] for e in events if e["kind"] == "transfer"})
    t0 = time.perf_counter()
    answers = {h: PV.acquisition(events, h, "copper", db=db) for h in holders}
    per = (time.perf_counter() - t0) / len(holders)
    want = {h: [e["id"] for e in events if e["kind"] == "transfer" and e["payload"]["to"] == h] for h in holders}
    assert {h: [r.event_id for r in a] for h, a in answers.items()} == want
    assert all(r.method == "unknown" for a in answers.values() for r in a)
    assert per < 0.05, f"{per * 1000:.1f} ms per lookup"
    print(f"\n1,000 turns ({len(events)} events): {per * 1000:.2f} ms per indexed lookup over {len(holders)} holders; "
          f"PC copper records {len(answers.get(pc, []))}")
