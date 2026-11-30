"""CC-3: conservation (outclass_ai_dungeon_v1.md 3.4; docs/systems/effect_core.md).

A real campaign (file database) plays turns whose actions are typed effects compiled by the core and staged by the
turn engine (stage, authorisation ledger, commit), interleaved with ordinary play. The oracle then reads the raw
SQLite event log in a separate interpreter that never imports `runtime` (checked) and recomputes:

* every inventory from the events' own changes: 0 negative counts, 0 changes whose `before` disagrees with the ledger;
* in every effect turn, the money supply (copper, silver and gold at economy.json rates) and every goods total:
  0 coin or goods from nothing;
* for every thing made: its value from rules/effects.json against value(inputs consumed) + rate[rank] x hours x tool
  x place, the per-attempt cap and the per-day cap, with rank recomputed from the skill points in the log: 0 value
  created beyond budget.

Mutation evidence: the same run with the core's conservation or budget check removed is caught by the oracle.
"""
import hashlib
import json
import random
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from runtime import effects as FX
from runtime import llm, mechanics as M, narration as N, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

ROOT = Path(__file__).resolve().parents[2]
KIND = "effects-cc3"

ORACLE = r'''
import json, sqlite3, sys
from fractions import Fraction
from pathlib import Path
db_path, rules, kind = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
FXR = json.loads((rules / "effects.json").read_text())
ECO = json.loads((rules / "economy.json").read_text())
PG = json.loads((rules / "progression.json").read_text())
BUD = FXR["budget"]
db = sqlite3.connect(db_path)
events = [json.loads(b) for (b,) in db.execute("SELECT body FROM event ORDER BY seq")]
fx_turns = {t for t, m in db.execute("SELECT turn, meta FROM scene") if json.loads(m).get("kind") == kind}
value = lambda k: ECO["currency"].get(k, ECO["prices_copper"].get(k, 0))
inv, skills, tags, loc = {}, {}, {}, {}
out = {"negatives": 0, "mismatches": 0, "over_budget": 0, "over_day": 0, "money_created": 0, "goods_created": 0,
       "creations": 0, "effect_turns": len(fx_turns), "events": len(events)}
def money():
    return sum(value(k) * n for e in inv.values() for k, n in e.items() if k in ECO["currency"] and isinstance(n, (int, float)))
def goods():
    tot = {}
    for e in inv.values():
        for k, n in e.items():
            if isinstance(n, (int, float)):
                tot[k] = tot.get(k, 0) + n
    return tot
by_turn = {}
for e in events:
    by_turn.setdefault(e["turn"], []).append(e)
made_per_day = {}
for t in sorted(by_turn):
    evs = by_turn[t]
    m0, g0 = money(), goods()
    start_inv = {k: dict(v) for k, v in inv.items()}
    start_skills = {k: dict(v) for k, v in skills.items()}
    for e in evs:
        p = e["payload"]
        if e["kind"] == "create_entity":
            ent = p["entity"]
            inv[ent["id"]] = {k: v for k, v in (ent.get("inventory") or {}).items()}
            skills[ent["id"]] = dict(ent.get("skills") or {})
            tags[ent["id"]] = list(ent.get("tags") or [])
            loc[ent["id"]] = ent.get("loc")
        for c in e["changes"]:
            path = c["path"]
            if path.startswith("inventory."):
                key = path[len("inventory."):]
                cur = inv.setdefault(c["entity"], {}).get(key)
                if (cur or 0) != (c["before"] or 0):
                    out["mismatches"] += 1
                inv[c["entity"]][key] = c["after"]
                if isinstance(c["after"], (int, float)) and c["after"] < 0:
                    out["negatives"] += 1
            elif path.startswith("skills."):
                skills.setdefault(c["entity"], {})[path[len("skills."):]] = c["after"]
            elif path == "tags":
                tags[c["entity"]] = list(c["after"] or [])
            elif path == "loc":
                loc[c["entity"]] = c["after"]
    if t not in fx_turns:
        continue
    if money() > m0:
        out["money_created"] += 1
    g1 = goods()
    if any(g1.get(k, 0) > g0.get(k, 0) for k in g1 if not k.startswith("ITM-")):
        out["goods_created"] += 1
    minutes = sum(e["t_end"] - e["t_start"] for e in evs if e["kind"] == "time_pass")
    for e in evs:
        ent = e["payload"].get("entity") if e["kind"] == "create_entity" else None
        if not isinstance(ent, dict) or not ent.get("made_by"):
            continue
        out["creations"] += 1
        maker, proto = ent["made_by"], FXR["protos"][ent["proto"]]
        consumed = {}
        for c in evs:
            if c["kind"] == "consume" and c["payload"]["entity"] == maker:
                consumed[c["payload"]["itype"]] = consumed.get(c["payload"]["itype"], 0) + c["payload"]["qty"]
        pts = start_skills.get(maker, {}).get(proto["skill"], 0)
        rank = max(i for i, th in enumerate(PG["thresholds"]) if pts >= th)
        rates = BUD["rate_copper_per_hour"]
        rate = Fraction(str(rates[min(rank, len(rates) - 1)]))
        held = start_inv.get(maker, {})
        tool = Fraction(str(BUD["tool_factor"])) if any((held.get(h) or 0) - consumed.get(h, 0) > 0 for h in proto["helps"]) else 1
        here_tags = tags.get(ent["loc"], [])
        place = max([Fraction(str(BUD["place_factor"][x])) for x in here_tags if x in BUD["place_factor"]] or [Fraction(str(BUD["default_place_factor"]))])
        v_out = proto["value_copper"]
        v_in = sum(value(k) * q for k, q in consumed.items())
        if proto.get("project_only") or minutes > BUD["attempt_max_minutes"] or v_out > BUD["per_attempt_copper"] \
                or v_out > v_in + rate * Fraction(minutes, 60) * tool * place:
            out["over_budget"] += 1
        day = (maker, e["t_start"] // 1440)
        made_per_day[day] = made_per_day.get(day, 0) + v_out
        if made_per_day[day] > BUD["per_day_copper"]:
            out["over_day"] += 1
out["runtime_imported"] = any(m == "runtime" or m.startswith("runtime.") for m in sys.modules)
print(json.dumps(out))
'''


def oracle(db: Path) -> dict:
    r = subprocess.run([sys.executable, "-I", "-c", ORACLE, str(db), str(ROOT / "rules"), KIND], capture_output=True, text=True,
                       cwd=db.parent, timeout=300)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def commit_effects(g, effects: list, ctx: dict | None = None) -> FX.Compiled:
    """One action whose effects are compiled by the core, staged by the turn engine and its ledger, and committed. `ctx` is
    the adjudication (MA-004 Stage 2: a lift needs the steal family's success on its target); the roll says success."""
    w = g.world()
    here = w.here()["id"]
    roll_id = f"EVT-{g.state['seq'] + 1:06d}"
    res = FX.compile(w, effects, {"attempt": True, "family": None, **(ctx or {}), "roll": roll_id})
    t = g.store.last_turn() + 1
    roll = M.ev("roll", {"check": "other (no factors)", "difficulty": "standard", "mods": [], "dice": [3, 4], "band": "success",
                         "seed": hashlib.sha256(f"cc3:{t}".encode()).hexdigest()[:16]},
                participants=[(g.pc, "actor")], summary="other check: success", visibility="private", loc=here)
    out = M.Outcome(verb="attempt", events=[roll] + res.events, beats=[], stop="b1", pc_action="")
    g._authority_open = False
    staged, events = g.stage(out, t, {"verb": "attempt", "attempt": True, "confirmed": False})
    g.store.commit_turn(request_id=None, turn=t, base_seq=g.state["seq"], events=events, scene_text="", segments=[],
                        scene_meta={"kind": KIND, "authority": [r.to_dict() for r in g._authority]}, usage=[],
                        response={"kind": "command", "text": ""})
    g.memory.after_commit(g._triples)
    g.state = staged
    return res


def gen(rng: random.Random, g) -> list:
    """One action's typed effects: a creation from what the PC holds, a trade, goods passing between townsfolk, or a
    mixed bag including over-reaching transfers. One creation per action and no idle time beside it, so the oracle's
    hours are exactly the work's."""
    w = g.world()
    pc, here = g.pc, w.here()["id"]
    present = [p["id"] for p in w.present()]
    held = {k: v for k, v in (w.ent(pc).get("inventory") or {}).items() if not k.startswith("ITM-") and isinstance(v, int) and v > 0}
    roll = rng.random()
    if roll < 0.4:
        inputs = {k: rng.randint(1, 3) for k in rng.sample(sorted(held), min(len(held), rng.randint(0, 3)))}
        if held.get("rope") and rng.random() < 0.5:     # the everyday case: a lean-to from a length of rope
            return [{"fx": "entity.create", "proto": "lean_to", "at": here, "owner": pc, "inputs": {"rope": 1},
                     "minutes": rng.choice(range(60, 241, 30)), "cause": "the PC builds a shelter"}]
        proto = rng.choice(["lean_to", "lean_to", "snare", "torch_rack", "shrine", "handcart", "horseshoe_set", "workshop"])
        return [{"fx": "entity.create", "proto": proto, "at": here, "owner": pc, "inputs": inputs,
                 "minutes": rng.choice(range(0, 241, 30)), "cause": "the PC builds it"}]
    if not present:
        return [{"fx": "time.pass", "minutes": 10, "cause": "waits for someone"}]
    npc = rng.choice(present)
    lift = {"family": "steal", "band": "success", "target": npc}      # MA-004 Stage 2: goods reach the PC by a lift, not a say-so
    if roll < 0.75:                                    # a payment the core refuses (no basis), then the goods lifted
        item = rng.choice(["rope", "rope", "torch", "bread", "herb"])
        return [{"fx": "transfer", "from": pc, "to": npc, "itype": "copper", "qty": rng.randint(1, 8), "for": item, "cause": "payment"},
                {"fx": "transfer", "from": npc, "to": pc, "itype": item, "qty": rng.randint(1, 3), "cause": "the goods"}], lift
    other = rng.choice(present + [pc])
    return [{"fx": "time.pass", "minutes": rng.choice([5, 30, 120]), "cause": "talks it over"},
            {"fx": "transfer", "from": npc, "to": other, "itype": rng.choice(["copper", "bread", "silver"]), "qty": rng.randint(1, 20), "cause": "a deal"},
            {"fx": "transfer", "from": other, "to": npc, "itype": "copper", "qty": rng.randint(1, 4), "cause": "settles up"},
            {"fx": "relation", "npc": npc, "axis": rng.choice(["trust", "respect"]), "delta": 1, "cause": "fair dealing"}], lift


def campaign(tmp: Path, turns: int) -> tuple:
    g = turn.Game.create(str(tmp / "cc3.db"), BRIEF, "fx-cc3", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    rng = random.Random("CC-3")
    stats = {"accepted": 0, "refused": 0, "project": 0}
    for i in range(turns):
        if i % 12 == 11:
            g.play("wait an hour")                      # ordinary play between effect turns (the world moves on)
        effects = gen(rng, g)
        effects, ctx = effects if isinstance(effects, tuple) else (effects, None)
        res = commit_effects(g, effects, ctx)
        for j in range(len(effects)):
            stats[res.outcome(j)] += 1
    return g, stats


def test_cc3_conservation_from_raw_sql(tmp_path):
    g, stats = campaign(tmp_path, 240)
    assert g.store.verify()["ok"]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    got = oracle(tmp_path / "cc3.db")
    print("CC-3", got, stats)
    assert got["runtime_imported"] is False
    assert got["effect_turns"] == 240 and got["creations"] >= 15, got
    assert {k: got[k] for k in ("negatives", "mismatches", "over_budget", "over_day", "money_created", "goods_created")} == \
        {"negatives": 0, "mismatches": 0, "over_budget": 0, "over_day": 0, "money_created": 0, "goods_created": 0}, got
    assert stats["accepted"] >= 150 and stats["refused"] >= 40 and stats["project"] >= 10, stats


def test_cc3_negative_control_the_oracle_sees_tampering(tmp_path):
    """The oracle has teeth on its own: rows appended to a copy of the log that mint coin, drive a count negative or
    make something worth more than its inputs are each reported (written with sqlite3 only)."""
    g, _ = campaign(tmp_path, 4)
    pc = g.pc
    base = tmp_path / "cc3.db"
    clean = oracle(base)
    head = g.state["seq"]
    t = g.store.last_turn() + 1
    here = g.state["entities"][pc]["loc"]
    have = g.state["entities"][pc]["inventory"].get("copper", 0)
    bad_rows = {
        "money_created": {"kind": "transfer", "payload": {"itype": "copper", "qty": 1, "from": pc, "to": pc},
                          "changes": [{"entity": pc, "path": "inventory.copper", "op": "inc", "before": have, "after": have + 50}]},
        "negatives": {"kind": "consume", "payload": {"entity": pc, "itype": "copper", "qty": have + 3},
                      "changes": [{"entity": pc, "path": "inventory.copper", "op": "inc", "before": have, "after": -3}]},
        "over_budget": {"kind": "create_entity", "payload": {"entity": {"id": "ITM-999999", "type": "item", "name": "a workshop", "proto": "workshop",
                                                                          "made_by": pc, "loc": here, "value": 400}}, "changes": []},
    }
    for field_, row in bad_rows.items():
        db = tmp_path / f"{field_}.db"
        src, con = sqlite3.connect(base), sqlite3.connect(db)
        src.backup(con)                                   # through the write-ahead log, as a reader sees it
        src.close()
        body = {"id": f"EVT-{head + 1:06d}", "seq": head + 1, "turn": t, "t_start": 0, "t_end": 0, "participants": [], **row}
        con.execute("INSERT INTO event(seq, id, turn, body) VALUES (?,?,?,?)", (head + 1, body["id"], t, json.dumps(body)))
        con.execute("INSERT INTO scene VALUES (?,?,?,?,?,?)", (t, None, "", "[]", json.dumps({"kind": KIND}), 0.0))
        con.commit()
        con.close()
        got = oracle(db)
        assert got[field_] > clean[field_], (field_, got)


def test_cc3_mutation_without_the_budget_check_the_oracle_sees_value_from_nothing(tmp_path, monkeypatch):
    """Mutation evidence: with the core's budget check removed, the same campaign commits things worth more than
    their inputs and labour (the projector has no budget of its own), and the raw-SQL oracle reports them."""
    monkeypatch.setattr(FX, "CHECK_FNS", tuple(f for f in FX.CHECK_FNS if f.__name__ != "check_budget"))
    campaign(tmp_path, 60)
    got = oracle(tmp_path / "cc3.db")
    assert got["over_budget"] > 0, got


def test_cc3_mutation_without_the_conservation_check_canon_refuses_the_turn(tmp_path, monkeypatch):
    """Mutation evidence: with the core's conservation check removed, the core proposes a transfer from goods nobody
    has; the projector's own invariant (no negative inventory) refuses it, so the turn fails instead of the player
    being told why. The core's check is what turns that into a Finding."""
    monkeypatch.setattr(FX, "CHECK_FNS", tuple(f for f in FX.CHECK_FNS if f.__name__ != "check_conservation"))
    with pytest.raises(project.ProjectError, match="negative"):
        campaign(tmp_path, 60)
