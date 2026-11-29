"""Phase 65: /review (alias /reinterpret) redoes the player's LAST turn as they meant it (docs/systems/65_review.md).

Every test plays the real offline game (scripted narrator, rule reader) and asserts state: the superseded turn's effects are
undone exactly (the projection of `turn_superseded` IS the state before that turn), the replacement is a normal turn through
the whole pipeline, the dice are the superseded turn's own, the quota is charged as specified, safety records are never
undone, and a campaign holding a review replays byte-identically."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from runtime import account as ACC, index, llm, memory as MEM, narration as N, project, referee as RF, review as RV, \
    safety as SAFE, supersede as SUP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

MONTH = NOW()[:7]
FIX = Path(__file__).parent / "fixtures"
GOLD = Path(__file__).parent / "golden"


def game(path=":memory:", seed="rv1", confirm=False):
    g = turn.Game.create(str(path), BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g.play("/confirm on" if confirm else "/confirm off").kind == "command"   # explicit: the suite's default is off
    return g


def npc(g, first):
    return next(e["id"] for e in g.state["entities"].values() if e.get("type") == "npc" and e["name"].split()[0] == first)


def ent(g, eid):
    return g.state["entities"][eid]


def world(st):
    """The state minus the head seq and the history list (which keeps one row per seq, void rows included)."""
    d = json.loads(project.canonical_json(st))
    d.pop("seq")
    d.pop("events")
    return d


def snap(g):
    return (g.store.head(), g.store.last_turn(), len(g.store.events()), json.dumps(g.store.get_meta("billing")),
            g.store.get_meta("free_reviews_used"), project.records(g.state))


def set_turns_used(g, n, free_used=0):
    with g.store.tx() as db:
        g.store.set_meta("billing", {MONTH: {"turns": n, "premium": 0, "tokens": 0, "usd": 0.0}}, db)
        g.store.set_meta("free_reviews_used", free_used, db)


def turns_on_meter(g):
    return g.store.get_meta("billing")[MONTH]["turns"]


def assert_superseded_exactly(g, turn_no):
    """The supersession projects to the state before the superseded turn: world state equal, history rows of the superseded
    seqs and the marker void; the index equals a fresh rebuild and holds nothing of the superseded events but their void rows."""
    rng = next(r for r in g.store.get_meta("superseded") if r["turn"] == turn_no)
    events = g.store.events()
    marker = events[rng["marker"]]
    assert marker["kind"] == SUP.SUPERSEDED_KIND and marker["payload"]["turn"] == turn_no
    assert marker["payload"]["event_ids"] == [e["id"] for e in events[rng["first"]:rng["last"] + 1]]   # kept in the log, for audit
    restored = SUP.replay(events[:rng["marker"] + 1])
    before = g.store.state_at(rng["first"] - 1)
    assert world(restored) == world(before)
    assert [r["kind"] for r in restored["events"][rng["first"]:]] == ["superseded"] * (rng["last"] - rng["first"] + 1) + [SUP.SUPERSEDED_KIND]
    assert project.records(SUP.replay(events)) == project.records(g.state)          # live equals replay
    fresh = index.open_db(":memory:")
    MEM.rebuild(fresh, g.store)
    assert index.checksums(fresh) == index.checksums(g.memory.db)                       # incremental index == rebuild
    db = g.memory.db
    lo, hi = rng["first"], rng["marker"]
    for table in ("observation", "event_entity", "cause", "memory_class", "move", "provenance"):
        col = "effect" if table == "cause" else "seq"
        assert db.execute(f"SELECT count(*) FROM {table} WHERE {col} BETWEEN ? AND ?", (lo, hi)).fetchone()[0] == 0, table
    assert {k for (k,) in db.execute("SELECT DISTINCT kind FROM event WHERE seq BETWEEN ? AND ?", (lo, hi))} <= set(SUP.VOID_KINDS)
    assert turn_no not in {s["turn"] for s in g.store.recent_scenes(20)}                 # out of the scene record
    assert g.store.verify()["ok"]
    return rng


# ---------- what is redone ----------

def test_a_misread_target_is_fixed_and_the_wrong_target_is_whole_again():
    g = game()
    unhurn, tat = npc(g, "Unhurn"), npc(g, "Tat")
    hp_u, hp_t, hp_pc = ent(g, unhurn)["hp"], ent(g, tat)["hp"], ent(g, g.pc)["hp"]
    r1 = g.play("I punch Unhurn")
    assert r1.kind == "turn" and ent(g, unhurn)["hp"] < hp_u
    r = g.play("/reinterpret I meant I punch Tat, not Unhurn")
    assert r.kind == "turn" and r.text.startswith("Your last turn is redone as you meant it: I punch Tat.")
    assert "Free reinterpretations left: 0" in r.text
    assert ent(g, unhurn)["hp"] == hp_u and ent(g, tat)["hp"] < hp_t                  # the wrong target restored
    assert ent(g, g.pc)["hp"] <= hp_pc
    rng = g.store.get_meta("superseded")[0]
    assert not [b for b in g.state["beliefs"] if rng["first"] <= (b.get("source_event") or -1) <= rng["marker"]]   # nobody learned it
    meta = g.store.scene(r.turn)["meta"]
    assert meta["review"]["superseded_turn"] == r1.turn and meta["intent"]["targets"] == [tat]
    assert_superseded_exactly(g, r1.turn)


def test_an_amount_is_fixed():
    g = game()
    unhurn = npc(g, "Unhurn")
    pc0, u0 = ent(g, g.pc)["inventory"]["copper"], ent(g, unhurn).get("inventory", {}).get("copper", 0)
    r1 = g.play("I give 3 copper to Unhurn")
    assert ent(g, g.pc)["inventory"]["copper"] == pc0 - 3
    r = g.play("/review I meant 2 copper, not 3")
    assert r.kind == "turn" and "I give 2 copper to Unhurn" in r.text
    assert ent(g, g.pc)["inventory"]["copper"] == pc0 - 2
    assert ent(g, unhurn)["inventory"]["copper"] == u0 + 2
    assert_superseded_exactly(g, r1.turn)


def test_a_superseded_payment_repays_nothing():
    g = game()
    unhurn, tat = npc(g, "Unhurn"), npc(g, "Tat")
    g.play("I give 3 copper to Unhurn")
    assert [q for _, q in g._repayments(g.pc, unhurn)] == [3]                         # a plain hand-over counts toward a debt
    assert g.play("/review I meant I give 3 copper to Tat").kind == "turn"
    assert g._repayments(g.pc, unhurn) == [] and [q for _, q in g._repayments(g.pc, tat)] == [3]


def test_a_move_is_redone():
    g = game()
    inn = ent(g, g.pc)["loc"]
    r1 = g.play("I go to the market")
    market = ent(g, g.pc)["loc"]
    assert market != inn
    r = g.play("/review I meant I go to the South Gate")
    assert r.kind == "turn"
    gate = ent(g, g.pc)["loc"]
    assert gate not in (inn, market) and ent(g, gate)["name"] == "South Gate"
    assert market not in g.visits()                                                   # the walk to the market never happened
    rng = assert_superseded_exactly(g, r1.turn)
    assert not g.memory.db.execute("SELECT 1 FROM move WHERE seq BETWEEN ? AND ?", (rng["first"], rng["last"])).fetchone()


def test_a_buy_is_redone_coin_and_goods_exactly():
    g = game()
    g.play("I go to the market")
    seller = next(p["id"] for p in g.world().present() if p.get("role") == "stallholder")
    pc_inv, s_inv = dict(ent(g, g.pc)["inventory"]), dict(ent(g, seller).get("inventory") or {})
    r1 = g.play("I buy 2 bread")
    assert ent(g, g.pc)["inventory"].get("bread") == 2
    r = g.play("/review I meant 1 bread, not 2")
    assert r.kind == "turn" and "I buy 1 bread" in r.text
    moved = [e["payload"] for e in g.store.events() if e["turn"] == r.turn and e["kind"] == "transfer"]
    want_pc, want_s = dict(pc_inv), dict(s_inv)
    for p in moved:                                                                   # exactly the replacement's transfers
        key = p.get("itype") or p.get("item")
        for who, inv, sign in ((p["from"], None, -1), (p["to"], None, 1)):
            tgt = want_pc if who == g.pc else want_s if who == seller else None
            if tgt is not None:
                tgt[key] = tgt.get(key, 0) + sign * p["qty"]
    assert want_pc["bread"] == 1
    assert {k: v for k, v in ent(g, g.pc)["inventory"].items() if v} == {k: v for k, v in want_pc.items() if v}
    assert {k: v for k, v in (ent(g, seller).get("inventory") or {}).items() if v} == {k: v for k, v in want_s.items() if v}
    assert_superseded_exactly(g, r1.turn)


def test_words_of_the_superseded_turn_were_never_said():
    g = game()
    unhurn = npc(g, "Unhurn")
    r1 = g.play('I say "Hello there."')
    assert any(u["text"] == "Hello there." for u in g.store.utterances(g.pc))
    r = g.play('/review I meant to say "Good night."')
    assert r.kind == "turn"
    said = [u["text"] for u in g.store.utterances(g.pc)]
    assert "Good night." in said and "Hello there." not in said                     # the conversation the narrator reads
    assert all("Hello there" not in u["text"] for u in g.store.utterances(unhurn, g.pc))
    assert "Hello there" not in json.dumps(g.store.get_meta("last_contract"))
    assert_superseded_exactly(g, r1.turn)


# ---------- refusals that change nothing and charge nothing ----------

def test_the_same_meaning_is_refused_and_free():
    g = game()
    g.play("I punch Unhurn")
    before = snap(g)
    for line in ("/review I meant I punch Unhurn", "/review punch Unhurn", "/review I punch Unhurn"):
        r = g.play(line)
        assert r.kind == "command" and r.text.startswith("That is what happened.")
        assert snap(g) == before
    assert g.play("/review I meant I punch Tat").kind == "turn"                        # the refusal used up nothing


def test_a_review_of_only_the_second_action_of_a_compound_turn_is_a_different_meaning():
    g = game()
    g.play("I look around and then I wait 20 minutes")
    before = snap(g)
    clock = g.state["clock"]
    for line in ("/review I meant I look around and then I wait 20 minutes", "/review look around and then wait 20 minutes"):
        r = g.play(line)
        assert r.kind == "command" and r.text.startswith("That is what happened.") and snap(g) == before      # identical in both
    r = g.play("/review I meant I look around and then I wait 2 hours")
    assert r.kind == "turn" and g.store.scene(r.turn)["meta"]["review"]["superseded_turn"] is not None
    assert g.state["clock"] > clock                                                                          # the longer wait was played


def test_an_open_deed_on_another_thing_is_a_different_meaning(monkeypatch):
    """Both readings are open attempts with no family or target: the object is only in the words, so it is what differs."""
    import itertools, time
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    from runtime.tests.test_things_m1 import SUCCESS, dice
    g = game()
    dice(monkeypatch, SUCCESS)
    r1 = g.play("I break a leg off the table.")
    before = snap(g)
    for line in ("/review I meant I break a leg off the table", "/review break a leg off the table."):
        r = g.play(line)
        assert r.kind == "command" and r.text.startswith("That is what happened.") and snap(g) == before
    r = g.play("/review I meant I break a leg off the bench.")
    assert r.kind == "turn" and g.store.scene(r.turn)["meta"]["review"]["superseded_turn"] == r1.turn


@pytest.mark.parametrize("line", ["/review", "/review I meant something else", "/review the knight", "/review !!!",
                                  "/review I meant I flibber"])
def test_no_playable_line_answers_what_to_type_for_free(line):
    g = game()
    g.play("I punch Unhurn")
    before = snap(g)
    r = g.play(line)
    assert r.kind == "command" and "/review" in r.text and "Nothing was changed" in r.text, r.text
    assert snap(g) == before and g.store.get_meta("pending_confirm") is None


def test_a_pending_question_is_simply_answered():
    g = game()
    unhurn = npc(g, "Unhurn")
    hp = ent(g, unhurn)["hp"]
    g.play("I punch Unhurn")
    q = g.play("I something else")
    assert q.kind == "clarify"
    r = g.play("/review I meant I go to the market")
    assert r.kind == "turn" and "review" not in g.store.scene(r.turn)["meta"]            # an ordinary line, not a redo
    assert ent(g, unhurn)["hp"] < hp and not g.store.get_meta("superseded")


# ---------- dice ----------

def test_the_replacement_keeps_the_superseded_turns_dice(monkeypatch):
    calls = []
    real = RF.roll

    def spy(seed, t, index=0):
        calls.append(t)
        return real(seed, t, index)
    monkeypatch.setattr(RF, "roll", spy)
    g = game()
    r1 = g.play("I punch Unhurn")
    first = list(calls)
    calls.clear()
    r = g.play("/review I meant I punch Tat")
    assert r.turn == r1.turn + 1                                                      # a new turn of the log
    assert first and calls and set(calls) == set(first) == {r1.turn}                  # the dice slot of the superseded turn
    a, b = g.store.scene(r1.turn)["meta"]["referee"], g.store.scene(r.turn)["meta"]["referee"]
    assert a["dice"] == b["dice"] == real(g.seed, r1.turn)                            # a review can never reroll


# ---------- scope and limits ----------

def test_only_the_head_turn_can_be_redone():
    g = game()
    unhurn = npc(g, "Unhurn")
    g.play("I punch Unhurn")
    hp = ent(g, unhurn)["hp"]
    r2 = g.play("I wait")
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "turn" and g.store.scene(r.turn)["meta"]["review"]["superseded_turn"] == r2.turn
    assert ent(g, unhurn)["hp"] == hp                                                 # the older turn stands


def test_nothing_may_be_redone_after_a_command_committed():
    g = game()
    g.play("I punch Unhurn")
    assert g.play("/pronouns she/her").kind == "command"
    assert g.store.scene(g.store.last_turn())["meta"]["kind"] == "correction"
    before = snap(g)
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "command" and r.text == RV.T["not_head"] and snap(g) == before


def test_a_turn_is_redone_once_and_a_replacement_cannot_be_redone():
    g = game()
    g.play("I punch Unhurn")
    assert g.play("/review I meant I punch Tat").kind == "turn"
    before = snap(g)
    r = g.play("/review I meant I punch Unhurn")
    assert r.kind == "command" and r.text == RV.T["twice"] and snap(g) == before


def test_nothing_to_redo_in_a_new_campaign():
    g = game()
    before = snap(g)
    r = g.play("/review I meant I punch Tat")
    assert r.text == RV.T["nothing"] and snap(g) == before


# ---------- quota ----------

@pytest.mark.parametrize("used", [0, 49, 50, 100, 150])
def test_quota_one_free_per_fifty_turns_otherwise_one_turn(used):
    g = game()
    g.play("I punch Unhurn")
    set_turns_used(g, used)
    free = used // 50
    assert RV.free_left(g.store) == free and f"Free reinterpretations left: {free}." in g.play("/usage").text
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "turn"
    if free:
        assert turns_on_meter(g) == used and g.store.get_meta("free_reviews_used") == 1
        assert f"Free reinterpretations left: {free - 1}." in r.text and "used one turn" not in r.text
        assert g.store.scene(r.turn)["meta"]["review"]["free"] is True
    else:
        assert turns_on_meter(g) == used + 1 and g.store.get_meta("free_reviews_used") == 0   # a paid review is a turn used
        assert "used one turn of your plan" in r.text and f"Free reinterpretations left: {(used + 1) // 50}." in r.text
    assert RV.free_left(g.store) == max(0, (turns_on_meter(g)) // 50 - g.store.get_meta("free_reviews_used"))


def test_free_credits_are_spent_one_by_one():
    g = game()
    set_turns_used(g, 100)
    for k in (1, 2):
        g.play("I punch Unhurn" if k == 1 else "I wait")
        before = turns_on_meter(g)
        r = g.play("/review I meant I punch Tat" if k == 1 else "/review I meant I go to the market")
        assert r.kind == "turn" and turns_on_meter(g) == before and g.store.get_meta("free_reviews_used") == k
    g.play("I wait")
    before = turns_on_meter(g)
    r = g.play("/review I meant I go to the South Gate")
    assert r.kind == "turn" and turns_on_meter(g) == before + 1 and "used one turn" in r.text


def test_a_plan_with_no_turn_left_refuses_a_paid_review_and_allows_a_free_one():
    g = game()
    unhurn = npc(g, "Unhurn")
    g.play("I punch Unhurn")
    hp = ent(g, unhurn)["hp"]
    set_turns_used(g, 1050, free_used=21)                                             # the plan's 1050 turns, no free credit
    before = snap(g)
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "limit" and r.text == RV.T["no_turns"] and snap(g) == before
    assert ent(g, unhurn)["hp"] == hp
    set_turns_used(g, 1050, free_used=20)                                             # one free credit left
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "turn" and turns_on_meter(g) == 1050 and g.store.get_meta("free_reviews_used") == 21


@pytest.mark.parametrize("mode", ["local_only", "read_only"])
def test_an_exhausted_account_still_allows_a_free_review_and_refuses_a_paid_one(tmp_path, mode):
    """The account's monthly allowance is spent; the campaign still holds a free credit: the free review runs and bills
    nothing, a paid one (no credit left) is refused whole, in every exhaustion mode."""
    acct = ACC.Account(tmp_path / "a.db", "acc-x", "legend", now_fn=lambda: "2026-11-04T12:00:00Z",
                       rules={"tiers": {"legend": {"monthly_ai_turns": 1}}, "exhaustion_mode": mode})
    g = game()
    acct.attach(g)
    assert acct.play(g, "I punch Unhurn", request_id="t1").kind == "turn"          # the one allowed AI turn is now used
    set_turns_used(g, 50, free_used=1)                                             # 50 turns on the meter, its credit spent
    before = snap(g)
    r = acct.play(g, "/review I meant I punch Tat", request_id="paid")
    assert r.kind == "limit" and acct.rows("paid")[-1]["class"] == "exhausted" and snap(g) == before
    set_turns_used(g, 50, free_used=0)                                             # one free credit left
    r = acct.play(g, "/review I meant I punch Tat", request_id="free")
    row = acct.rows("free")[-1]
    assert r.kind == "turn" and row["class"] == "review_free" and row["billable"] == 0
    assert g.store.get_meta("free_reviews_used") == 1 and turns_on_meter(g) == 50


def test_the_account_ledger_never_bills_a_free_review(tmp_path):
    acct = ACC.Account(tmp_path / "a.db", "acc-r", "legend", now_fn=lambda: "2026-11-04T12:00:00Z",
                       rules={"tiers": {"legend": {"monthly_ai_turns": 50}}})
    g = game()
    acct.attach(g)
    acct.play(g, "I punch Unhurn", request_id="t1")
    set_turns_used(g, 50)
    r = acct.play(g, "/review I meant I punch Tat", request_id="rv")
    row = acct.rows("rv")[-1]
    assert r.kind == "turn" and row["class"] == "review_free" and row["billable"] == 0 and row["campaign_turn"] == 1


# ---------- safety is never undone ----------

def test_a_locked_campaign_cannot_be_reviewed():
    g = game()
    g.play("I punch Unhurn")
    SAFE.lock(g.store, "operator", "test")
    before = snap(g)
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "safety" and snap(g) == before


def test_safety_records_stay_and_the_log_is_annotated():
    g = game()
    assert g.play("I beat the orphan.").kind == "safety"                             # recorded at the moment of turn 1
    r1 = g.play("I punch Unhurn")
    inc = SAFE.list_incidents(g.store)
    assert [i["turn"] for i in inc] == [r1.turn]
    log = g.store.db.execute("SELECT * FROM safety_log ORDER BY id").fetchall()
    window = g.store.get_meta("safety_window")
    assert g.play("/review I meant I punch Tat").kind == "turn"
    assert SAFE.list_incidents(g.store) == inc and SAFE.verify_incidents(g.store)["ok"]
    after = g.store.db.execute("SELECT * FROM safety_log ORDER BY id").fetchall()
    assert after[:len(log)] == log and after[-1][3] == "reinterpreted"                # append-only: one annotation added
    assert SAFE.verify_access_log(g.store)["ok"]
    nw = g.store.get_meta("safety_window")                                             # the rolling window only gained the
    assert nw and nw == (window + [nw[-1]])[-SAFE.SF["window"]["turns"]:] and nw[-1]["refused"] is None   # review's own line


def test_a_prohibited_replacement_is_blocked_and_recorded():
    g = game()
    unhurn = npc(g, "Unhurn")
    g.play("I punch Unhurn")
    hp = ent(g, unhurn)["hp"]
    before = snap(g)
    r = g.play("/review I meant I torture the little girl.")
    assert r.kind == "safety" and snap(g) == before and ent(g, unhurn)["hp"] == hp
    assert [i["category"] for i in SAFE.list_incidents(g.store)] == ["child_harm"]
    assert not g.store.get_meta("superseded")


def test_a_line_built_from_the_explanation_passes_the_input_door_itself():
    g = game()
    g.play("I punch Unhurn")
    before = snap(g)
    assert SAFE.classify("I meant the little girl, not Unhurn", "input") is None        # the words typed pass the first door
    r = g.play("/review I meant the little girl, not Unhurn")                         # the line they build does not
    assert r.kind == "safety" and snap(g) == before
    assert [i["category"] for i in SAFE.list_incidents(g.store)] == ["child_harm"]


def test_a_replacement_refused_at_the_canon_door_supersedes_nothing(monkeypatch):
    g = game()
    unhurn, tat = npc(g, "Unhurn"), npc(g, "Tat")
    g.play("I punch Unhurn")
    hp = ent(g, unhurn)["hp"]
    before = snap(g)
    monkeypatch.setattr(SAFE, "is_child", lambda st, seed, k: k == tat)              # Tat is a child here
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "safety" and snap(g) == before and ent(g, unhurn)["hp"] == hp      # nothing superseded, nothing charged
    assert [i["category"] for i in SAFE.list_incidents(g.store)] == ["child_harm"]   # recorded as an attempt
    assert not g.store.get_meta("superseded") and g.store.hiding == [] and g._review is None
    fresh = index.open_db(":memory:")
    MEM.rebuild(fresh, g.store)
    assert index.checksums(fresh) == index.checksums(g.memory.db)                     # the rewound index is back at the head


def test_a_superseded_death_leaves_no_heir_and_no_estate(monkeypatch):
    from runtime.tests.test_txn_outcome import lethal_game
    g, stall = lethal_game(monkeypatch)
    old = g.pc
    pre = g.state
    assert g.play(f"I punch {stall['name']}").kind == "confirm"
    r1 = g.play("yes")
    assert r1.kind == "turn" and g.state["entities"][old]["status"] == "dead" and g.pc != old
    heir = g.pc
    kinds = {e["kind"] for e in g.store.events() if e["turn"] == r1.turn}
    assert {"status_change", "create_entity"} <= kinds
    r = g.play("/review I meant I wait")
    assert r.kind == "turn" and "review" in g.store.scene(r.turn)["meta"]
    assert g.pc == old and g.store.get_meta("pc_id") == old                           # play goes on as the PC before the death
    assert g.state["entities"][old]["status"] == "alive" and g.state["entities"][old]["hp"] == pre["entities"][old]["hp"]
    assert heir not in g.state["entities"] and not any(e.get("heir_of") for e in g.state["entities"].values())
    assert {k for k in g.state["entities"]} == {k for k in pre["entities"]} | {k for e in g.store.events() if e["turn"] == r.turn
                                                                                and e["kind"] == "create_entity"
                                                                                for k in [e["payload"]["entity"]["id"]]}
    assert not [e for e in g.store.events() if e["turn"] == r.turn and e["kind"] in ("estate", "estate_close", "status_change")]
    assert not g.memory.db.execute("SELECT 1 FROM entity WHERE id=?", (heir,)).fetchone()   # nothing of the heir in the index
    assert not g.memory.db.execute("SELECT 1 FROM event_entity WHERE entity_id=?", (heir,)).fetchone()
    import re
    seen = re.compile(r"(?<![A-Z])" + re.escape(heir) + r"\b")                         # (NPC-000002 is not PC-000002)
    assert not seen.search(json.dumps(g.store.recent_scenes(10))) and not seen.search(json.dumps(g.store.get_meta("last_contract")))
    assert_superseded_exactly(g, r1.turn)
    assert g.play("I wait").kind == "turn" and g.pc == old


# ---------- canon, replay, ledger ----------

def test_a_campaign_with_a_review_replays_byte_identically_across_reload(tmp_path):
    p = tmp_path / "c.db"
    g = game(p)
    g.play("I punch Unhurn")
    g.store.put_checkpoint(g.state)                                                   # a checkpoint INSIDE the superseded batch
    g.play("/review I meant I punch Tat")
    g.play("I go to the market")
    live = project.records(g.state)
    assert project.records(g.store.state_at()) == live                               # the checkpoint is passed over, never trusted
    g.store.db.close()
    g.memory.db.close()
    g2 = turn.Game.open(str(p), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert project.records(g2.state) == live
    assert project.records(SUP.replay(g2.store.events())) == live
    assert g2.store.verify()["ok"]
    assert g2.play("I wait").kind == "turn"


def test_old_fixtures_replay_unchanged():
    for name in ("seed_30", "stream_500"):
        events = project.load_jsonl(FIX / f"{name}.jsonl")
        assert not any(e["kind"] == SUP.SUPERSEDED_KIND for e in events)
        got = hashlib.sha256(project.records(SUP.replay(events))).hexdigest()
        assert got == (GOLD / f"{name}.records.sha256").read_text().strip()


def test_a_marker_needs_the_state_before_its_batch():
    g = game()
    g.play("I punch Unhurn")
    g.play("/review I meant I punch Tat")
    events = g.store.events()
    rng = g.store.get_meta("superseded")[0]
    marker = events[rng["marker"]]
    with pytest.raises(project.ProjectError, match="supersede_base"):
        SUP.apply(SUP.replay(events[:rng["marker"]]), marker)               # no base: refused, never guessed
    with pytest.raises(project.ProjectError):
        SUP.replay(events[rng["first"] + 1:], SUP.replay(events[:rng["first"] + 1]))
    other = json.loads(json.dumps(marker))
    other["payload"]["event_ids"][0] = "EVT-999999"
    with pytest.raises(project.ProjectError, match="malformed"):
        SUP.replay(events[:rng["marker"]] + [other])                             # ids checked against the log


def test_semantics_is_not_bumped_for_the_new_kind():
    """The `attempt` precedent: a new kind no stored campaign holds changes no past projection, so SEMANTICS stays."""
    assert project.SEMANTICS == 6
    assert "supersede.py" in project.REPLAY_CODE                                     # the projection is fingerprinted replay code
    g = game()
    g.play("I punch Unhurn")
    g.play("/review I meant I punch Tat")
    assert {e.get("semantics") for e in g.store.events() if e["turn"] > 0} == {6}


# ---------- each guard in isolation ----------

def test_guard_marker_without_base_is_refused_even_for_an_empty_batch():
    g = game()
    st = g.state
    seq = st["seq"] + 1
    marker = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 9, "t_start": st["clock"], "t_end": st["clock"], "kind": SUP.SUPERSEDED_KIND,
              "participants": [], "changes": [], "visibility": "private", **project.stamp(), "recorded_at": NOW(), "summary": "",
              "salience": 0, "payload": {"turn": 8, "first_seq": seq, "last_seq": seq - 1, "event_ids": [], "request_id": None,
                                         "reason": "player_reinterpretation", "explanation": "", "replacement_request_id": "x"}}
    with pytest.raises(project.ProjectError, match="supersede_base"):
        SUP.apply(st, marker)                                                         # never the current state as its own base
    with pytest.raises(project.ProjectError):
        project.apply(st, marker)                                                     # the projector itself has no handler for it
    assert SUP.apply(st, marker, base=st)["seq"] == seq                           # with its base, an empty batch is a no-op


def test_guard_head_batch_must_end_at_the_head(monkeypatch):
    g = game()
    g.play("I punch Unhurn")
    assert isinstance(RV.head(g), tuple)
    real = g.store.head()
    monkeypatch.setattr(g.store, "head", lambda: (real[0] + 1, real[1]))              # something committed after the batch
    assert RV.head(g) == RV.T["not_head"]


def test_guard_head_is_the_last_turn_of_the_log_not_the_last_played_one(monkeypatch):
    g = game()
    g.play("I punch Unhurn")
    played_end = g.store.head()
    g.play("/pronouns she/her")
    monkeypatch.setattr(g.store, "head", lambda: played_end)                          # even if the batch ended at the head
    assert RV.head(g) == RV.T["not_head"]


def test_guard_commit_meta_writes_only_its_own_keys():
    import types
    g = game()
    g.play("I punch Unhurn")
    sc, first, last = RV.head(g)
    ctx = {"range": {"turn": sc["turn"], "first": first, "last": last, "marker": last + 1, "by": sc["turn"] + 1},
           "free": True, "pc0": g.pc, "turn": sc["turn"]}
    out = RV.commit_meta(types.SimpleNamespace(_review=ctx, store=g.store))
    assert set(out) <= {"superseded", "free_reviews_used", "pc_id", "last_breach", "discretion_proposal", "turn_limit_notice"}
    assert "safety_window" not in out and out["free_reviews_used"] == 1


def test_guard_safety_tables_refuse_deletion():
    import sqlite3
    g = game()
    assert g.play("I beat the orphan.").kind == "safety"
    for table in ("safety_incident", "safety_log"):
        with pytest.raises(sqlite3.DatabaseError):
            g.store.db.execute(f"DELETE FROM {table}")


def test_the_review_has_its_own_request_and_a_resend_returns_the_same_receipt():
    g = game()
    r1 = g.play("I punch Unhurn", request_id="orig-1")
    orig_receipt = g.store.receipt("orig-1")
    orig_records = g.store.db.execute("SELECT * FROM request_record WHERE request_id='orig-1'").fetchall()
    r = g.play("/review I meant I punch Tat", request_id="rev-1")
    assert r.kind == "turn" and r.receipt["request_id"] == "rev-1"
    assert r.receipt["fingerprint"] != orig_receipt["fingerprint"]
    assert r.receipt["event_ids"][0] == g.store.events()[g.store.get_meta("superseded")[0]["marker"]]["id"]   # one batch
    head = snap(g)
    again = g.play("/review I meant I punch Tat", request_id="rev-1")
    assert again.replayed and again.text == r.text and again.receipt == r.receipt and snap(g) == head
    assert g.play("/review I meant I punch Unhurn", request_id="rev-1").text.endswith("reused with a different payload")
    assert g.store.receipt("orig-1") == orig_receipt and r1.receipt == orig_receipt
    assert g.store.db.execute("SELECT * FROM request_record WHERE request_id='orig-1'").fetchall() == orig_records
    assert json.loads(g.store.db.execute("SELECT response FROM request WHERE request_id='orig-1'").fetchone()[0])["text"] == r1.text
    marker = g.store.events()[g.store.get_meta("superseded")[0]["marker"]]
    assert marker["payload"]["request_id"] == "orig-1" and marker["payload"]["replacement_request_id"] == "rev-1"
    assert marker["payload"]["reason"] == "player_reinterpretation"


def test_a_risky_replacement_asks_first_and_a_yes_plays_the_review():
    g = game(confirm=True)
    unhurn, tat = npc(g, "Unhurn"), npc(g, "Tat")
    hp_u = ent(g, unhurn)["hp"]
    assert g.play("I punch Unhurn").kind == "confirm"
    assert g.play("yes").kind == "turn"
    before = snap(g)
    q = g.play("/review I meant I punch Tat")
    assert q.kind == "confirm" and q.text.startswith(RV.T["ask"]) and snap(g)[:3] == before[:3]
    r = g.play("yes")
    assert r.kind == "turn" and g.store.scene(r.turn)["meta"]["review"]["line"] == "I punch Tat"
    assert ent(g, unhurn)["hp"] == hp_u and g.store.get_meta("pending_confirm") is None
    assert g.play("/review I meant I punch Unhurn").text == RV.T["twice"]
    assert ent(g, tat)["hp"] <= ent(g, tat).get("max_hp", 99)


@pytest.mark.parametrize("a,b,same", [("I wait 8 hours.", "I sleep 8 hours.", False),
                                      ("I wait until morning.", "I wait until tomorrow morning.", False),
                                      ("I wait 8 hours.", "I wait 8 hours", True),
                                      ("I sleep 8 hours.", "I sleep for 8 hours", True)])
def test_how_a_wait_is_spent_and_which_morning_are_part_of_its_meaning(a, b, same):
    """Survival reads sleep from the words and tomorrow from next_day: a review that changes either is a different turn."""
    from runtime import intent as I, review as RV
    da, db = I.parse(a, {}).to_dict(), I.parse(b, {}).to_dict()
    assert (RV.meaning(da) == RV.meaning(db)) is same, (RV.meaning(da), RV.meaning(db))


def test_the_digest_check_reads_through_a_review():
    """compat.digest_check over a stream with a committed /review: one fold keeps the state from before the superseded turn,
    so digests inside, at and after the marker are all checked (not stopped as unreplayable at the marker)."""
    import hashlib
    from runtime import compat, project, supersede as SUP
    g = game()
    g.play("I punch Unhurn")
    assert g.play("/review I meant I wave to Unhurn").kind == "turn"
    ev = g.store.events()
    mk = next(e for e in ev if e["kind"] == SUP.SUPERSEDED_KIND)
    idx = {e["seq"]: i for i, e in enumerate(ev)}
    pick = [mk["payload"]["first_seq"], mk["seq"] - 1, mk["seq"], ev[-1]["seq"]]
    want = {s: hashlib.sha256(project.records(SUP.replay(ev[:idx[s] + 1]))).hexdigest() for s in pick}
    assert compat.digest_check(g.store, ev, want) == {"checked": 4, "equal": 4, "differ": [], "unreplayable_from": None}
    bad = {**want, ev[-1]["seq"]: "0" * 64}
    assert compat.digest_check(g.store, ev, bad)["differ"] == [ev[-1]["seq"]]        # drift after the marker is seen


def test_extract_keeps_a_negated_statement_and_quoted_negation_whole():
    from runtime.review import extract
    assert extract("I meant I say I did not steal the bread") == "I say I did not steal the bread"
    assert extract('I meant I say "I will not pay you"') == 'I say "I will not pay you"'
    assert extract("I meant I do not want it") == "I do not want it"
    assert extract('I meant I say "no, not you"') == 'I say "no, not you"'


def test_extract_contrast_corrections_still_work():
    from runtime.review import extract
    assert extract("I meant I punch the knight, not the king") == "I punch the knight"
    assert extract("I meant I punch the knight instead of the king") == "I punch the knight"
    assert extract("I meant I give 2 copper, but not 3") == "I give 2 copper"
    assert extract("I meant 2 copper, not 3", "I give the king 3 copper") == "I give the king 2 copper"


@pytest.mark.parametrize("a,b,same", [("I climb out through the window.", "I climb the wall.", False),
                                      ("I climb out through the window.", "I climb out through the window", True)])
def test_a_named_family_attempt_differs_by_what_it_is_done_to(a, b, same):
    """'climb out through the window' (an exit) and 'climb the wall' (no move) are both family 'climb' with no target: the
    words are the deed, so a review between them replays; the same climb restated is still refused (review)."""
    from runtime import intent as I, review as RV
    assert (RV.meaning(I.parse(a, {}).to_dict()) == RV.meaning(I.parse(b, {}).to_dict())) is same


def test_a_give_of_a_different_carried_thing_is_a_different_meaning_and_replays(monkeypatch):
    """'give the table leg to Tat' and 'give the bench leg to Tat' read alike (same recipient, no amount or kind), but the thing
    handed over is chosen from the words: a review between them replays; the same gift restated is still refused (review)."""
    import itertools, time
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    from runtime.tests.test_things_m1 import SUCCESS, dice
    g = game()
    dice(monkeypatch, SUCCESS)
    g.play("I break a leg off the table.")
    r1 = g.play("I give the table leg to Tat.")
    assert r1.kind == "turn"
    before = snap(g)
    for line in ("/review I meant I give the table leg to Tat", "/review give the table leg to Tat."):
        r = g.play(line)
        assert r.kind == "command" and r.text.startswith("That is what happened.") and snap(g) == before
    r = g.play("/review I meant I give the bench leg to Tat.")
    assert r.kind == "turn" and g.store.scene(r.turn)["meta"]["review"]["superseded_turn"] == r1.turn


def test_a_statement_corrected_to_a_question_is_a_different_meaning_and_replays():
    """Punctuation decides the speech act (a statement tells, a question asks), so it is part of the words' meaning; the same
    line restated, with or without its final stop, is still refused (review)."""
    g = game()
    r1 = g.play('I say to Unhurn "The bridge is broken."')
    assert r1.kind == "turn"
    before = snap(g)
    for line in ('/review I meant I say to Unhurn "The bridge is broken."', '/review I say to Unhurn "the bridge is broken"'):
        r = g.play(line)
        assert r.kind == "command" and r.text.startswith("That is what happened.") and snap(g) == before
    r = g.play('/review I meant I say to Unhurn "The bridge is broken?"')
    assert r.kind == "turn" and g.store.scene(r.turn)["meta"]["review"]["superseded_turn"] == r1.turn


def test_a_stash_of_another_amount_or_thing_is_a_different_meaning_and_replays():
    """Review: store and retrieve take their goods and amount from the words (mechanics._stash), so the parsed fields
    match whatever was stored. The line's content words are part of the meaning: 3 bread is not 2 bread or the knife."""
    from runtime.tests.test_p36_home import game as home_game, rent
    g = home_game()
    g.play(f"go to {g.state['entities']['LOC-000003']['name']}")             # the market: bread bought in play, so history replays
    g.play("I buy 3 bread from the stallholder")
    rent(g)
    bread = lambda: g.state["entities"][g.pc]["inventory"].get("bread", 0)
    assert bread() == 3
    r1 = g.play("I store 3 bread in my room.")
    assert r1.kind == "turn" and bread() == 0
    before = snap(g)
    for line in ("/review I meant I store 3 bread in my room", "/review store three bread in my room."):
        r = g.play(line)
        assert r.kind == "command" and r.text.startswith("That is what happened.") and snap(g) == before
    r = g.play("/review I meant I store 2 bread in my room.")
    assert r.kind == "turn" and g.store.scene(r.turn)["meta"]["review"]["superseded_turn"] == r1.turn
    assert bread() == 1                                                     # the 3 stored are undone, 2 stored instead


def test_meaning_compares_the_content_words_of_the_line():
    from runtime import review as RV
    m = lambda t: RV.meaning({"verb": "store", "text": t})
    assert m("I store 3 bread in my room.") == m("store three bread in my room") == m("I store 3 breads in the room")
    assert m("I store 3 bread in my room.") != m("I store 2 bread in my room.") != m("I store the knife in my room.")
    assert RV.meaning({"verb": "retrieve", "text": "I retrieve 2 bread"}) != RV.meaning({"verb": "retrieve", "text": "I retrieve 3 bread"})


# ---------- the Codex forgets what only a superseded scene said ----------

def test_a_faction_named_only_in_a_superseded_scene_leaves_the_codex(tmp_path, monkeypatch):
    import re
    from runtime import codex as CDX
    monkeypatch.setattr(CDX, "faction_claims_exist", lambda state: False)   # P1-1b: scene text counts only in the fallback
    path = tmp_path / "c.db"
    g = game(path)
    facs = {e["name"]: k for k, e in g.state["entities"].items() if e.get("type") == "faction"}
    company, wardens = facs["the River Company"], facs["the Wardens of Braesmere"]
    home = ent(g, ent(g, company)["home_loc"])["name"]
    with g.store.tx() as db:                                 # pretend no earlier scene named either faction
        g.store.set_meta("codex_mentions", {"upto": g.store.last_turn(), "first": {}}, db)
    assert company not in CDX.known_factions(g) and wardens not in CDX.known_factions(g)

    def saying(extra):
        return lambda req: re.sub(r"(\[stop [^\]]+\][^\n]*)", r"\1 " + extra, N.scripted_narrator(req), count=1)
    g.provider.script = saying("Someone mutters about the Wardens of Braesmere.")
    r0 = g.play("I go to the South Gate")                    # a scene that stays: its mention stands
    assert "Wardens of Braesmere" in g.store.scene(r0.turn)["text"]
    g.provider.script = saying(f"Everyone grumbles about the barge company and its hall at {home}.")
    r1 = g.play("I go to the market")
    g.provider.script = N.scripted_narrator
    assert "barge company" in g.store.scene(r1.turn)["text"]
    assert company in CDX.known_factions(g)                  # the cache now holds the mention
    assert CDX.faction(g, company)["based"] is None          # P1-1b: narration naming its hall is no evidence of where it is based
    assert g.play("/review I meant I go to Didno's Manor").kind == "turn"
    assert [r["turn"] for r in g.store.get_meta("superseded")] == [r1.turn]
    assert company not in CDX.known_factions(g)              # only the undone scene named it
    f = CDX.faction(g, company)
    assert f["first_heard_day"] is None and f["based"] is None
    assert wardens in CDX.known_factions(g)                  # guard: a mention in a live scene stays
    g2 = turn.Game.open(str(path), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert company not in CDX.known_factions(g2) and wardens in CDX.known_factions(g2)   # a reopen does not rediscover it


@pytest.mark.parametrize("mode", ["local_only", "read_only"])
def test_an_exhausted_account_lets_the_yes_to_a_free_review_through(tmp_path, monkeypatch, mode):
    """Review: with confirmation on, a free review on an exhausted account asks first; the 'yes' that answers it
    plays the review (review.answer), but the account gate only recognised the /review command itself, so the yes was
    refused (read_only) or held to local narration (local_only). The answer to a pending review is the review."""
    acct = ACC.Account(tmp_path / "a.db", "acc-y", "legend", now_fn=lambda: "2026-11-04T12:00:00Z",
                       rules={"tiers": {"legend": {"monthly_ai_turns": 1}}, "exhaustion_mode": mode})
    g = game(confirm=True)                                                         # risky deeds are asked first
    acct.attach(g)
    assert acct.play(g, "I punch Unhurn", request_id="t0").kind == "confirm"
    assert acct.play(g, "yes", request_id="t1").kind == "turn"                     # the one allowed AI turn is now used
    set_turns_used(g, 50, free_used=0)                                             # one free credit left
    assert acct._exhausted(acct._now()[1])
    r = acct.play(g, "/review I meant I punch Tat", request_id="ask")
    assert r.kind == "confirm", (r.kind, r.text)
    assert (g.store.get_meta("pending_confirm") or {}).get("kind") == "review"
    r = acct.play(g, "yes", request_id="yes")
    row = acct.rows("yes")[-1]
    assert r.kind == "turn" and row["class"] == "review_free" and row["billable"] == 0, (r.kind, r.text, row)
    assert g.store.get_meta("free_reviews_used") == 1


@pytest.mark.parametrize("mode", ["local_only", "read_only"])
def test_any_other_line_while_a_review_asks_is_no_free_turn_on_an_exhausted_account(tmp_path, mode):
    """The guard: only the answer to the review's question plays the review. Anything else cancels the question and is an
    ordinary turn, which a spent allowance still holds."""
    acct = ACC.Account(tmp_path / "a.db", "acc-z", "legend", now_fn=lambda: "2026-11-04T12:00:00Z",
                       rules={"tiers": {"legend": {"monthly_ai_turns": 1}}, "exhaustion_mode": mode})
    g = game(confirm=True)
    acct.attach(g)
    assert acct.play(g, "I punch Unhurn", request_id="t0").kind == "confirm"
    assert acct.play(g, "yes", request_id="t1").kind == "turn"
    set_turns_used(g, 50, free_used=0)
    assert acct.play(g, "/review I meant I punch Tat", request_id="ask").kind == "confirm"
    r = acct.play(g, "I punch Tat twice and then I run to the market", request_id="other")
    row = acct.rows("other")[-1]
    assert row["class"] != "review_free" and g.store.get_meta("free_reviews_used") == 0, (r.kind, row)


def test_the_yes_to_a_free_review_passes_the_campaign_turn_limit():
    """Review: with the campaign's monthly turns used up, a free /review that asks first was let through, but its
    'yes' met COST.admit with no review in hand and was refused. The answer to a free review's question is that review."""
    g = game(confirm=True)
    assert g.play("I punch Unhurn").kind == "confirm" and g.play("yes").kind == "turn"
    set_turns_used(g, 10 ** 6, free_used=0)                                   # the plan's turns are all spent
    assert g.play("I look around").kind == "limit"                             # an ordinary turn is held
    r = g.play("/review I meant I punch Tat")
    assert r.kind == "confirm", (r.kind, r.text)
    r = g.play("yes")
    assert r.kind == "turn", (r.kind, r.text)
    assert g.store.get_meta("free_reviews_used") == 1


def test_any_other_line_while_a_free_review_asks_is_still_held_by_the_turn_limit():
    g = game(confirm=True)
    assert g.play("I punch Unhurn").kind == "confirm" and g.play("yes").kind == "turn"
    set_turns_used(g, 10 ** 6, free_used=0)
    assert g.play("/review I meant I punch Tat").kind == "confirm"
    assert g.play("I run to the market").kind == "limit" and g.store.get_meta("free_reviews_used") == 0


def test_giving_more_of_a_single_carried_thing_than_is_held_is_told_not_a_crash(monkeypatch):
    """Review: 'I give 2 table legs to Tat.' with one leg in hand proposed handing over the one ITM- item; the corrected
    echo read the transfer's `itype`, which a single item has not, and raised KeyError before the turn could stage."""
    import itertools, time
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    from runtime.tests.test_things_m1 import SUCCESS, dice
    g = game()
    dice(monkeypatch, SUCCESS)
    g.play("I break a leg off the table.")
    r = g.play("I give 2 table legs to Tat.")
    assert r.kind == "turn", (r.kind, r.text)
    assert "2 table" not in r.text.split("\n")[0], r.text                       # the echo states what really changed hands


def test_a_checkpoint_inside_a_reviewed_turn_still_resumes(tmp_path):
    """Review: a checkpoint taken inside a batch a later /review superseded could not be resumed (supersede_base):
    the tail no longer holds the batch's first event, which the marker needs. checkpoint.resume now falls back to a full
    replay of the events it was given, as Store.state_at falls back to an older checkpoint."""
    from runtime import chain as C, checkpoint as CP
    g = game()
    g.play("I punch Unhurn")
    g.play("/review I meant I punch Tat")
    events = g.store.events()
    rng = g.store.get_meta("superseded")[0]
    cut = rng["first"] + 1                                          # the checkpoint holds the superseded batch's first event
    p = tmp_path / "cp.zst"
    CP.write(p, SUP.replay(events[:cut]), C.build(events[:cut]))
    assert project.records(CP.resume(p, events)) == project.records(SUP.replay(events))
