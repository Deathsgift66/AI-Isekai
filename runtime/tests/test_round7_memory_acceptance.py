"""Round 7 memory acceptance suite (MEM7 section 5): 224 positives, 224 matched negatives and 48 belief-integrity
cases per split, built by r7_memory_generator and judged by r7_memory_oracle, which reads only the event log and canon
state.

Gates (per split): positive recall >= 95% (with its Wilson 95% lower bound reported), >= 90% for every route, 0 invented
memories, 48/48 belief integrity. Every case first proves the path was reached: the answering event or claim is in the
speaker's knowledge pool. Six mutants of the repairs must each fail a gate.

The held-out split (second brief, other seeds) is evaluated by `test_heldout_split`, once, at the end of the work; the
dev split is what the code was developed against. Both use the same generator code: the held-out split is new data,
not an independently written generator (MEM7 asked for one; it is not available here).
"""
from __future__ import annotations

import ast
import contextlib
import time
from pathlib import Path

import pytest

from runtime import cost as COST
from runtime import index as IDX
from runtime import project
from runtime import recall as RCL
from runtime import security as SEC
from runtime import speech as SP
from runtime import turn
from runtime.tests import r7_memory_generator as GEN
from runtime.tests import r7_memory_oracle as OR

_CACHE: dict = {}


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


# ==================================================================== running the cases

def evaluate(g, case, oracle) -> dict:
    w = g.world()
    plan = SP.plan(w, case.npc, "", None, g.store.last_turn() + 1, g.history(case.npc), query=case.query)
    exp = oracle.expected(case.npc, case.query)
    ok, why = OR.judge(exp, plan.answer)
    pool = SP.knowledge_pool(w, case.npc, SP._packet(w, case.npc, "", SP.MA["k"] * 2), case.query)
    if exp.kind == "direct":
        reached = any(e.seq in exp.events for e in pool if not e.hearsay)
    elif exp.kind == "heard":
        reached = any(e.claim in exp.claims for e in pool if e.hearsay)
    else:
        reached = True
    sp = case.spec
    want = "none" if sp.intent == "negative" else ("heard" if GEN.family(sp.route) in ("told", "place", "indirect") else "direct")
    return {"id": sp.id, "split": sp.split, "condition": sp.condition, "route": sp.route, "cls": sp.cls, "intent": sp.intent,
            "neg": sp.neg, "expected": exp.kind, "valid": exp.kind == want, "ok": ok, "why": why, "reached": reached,
            "act": plan.act, "answer": plan.answer, "faded": exp.faded}


def build_world(split: str, cond: str, specs, tag: str = ""):
    pos = [s.cls for s in specs if s.condition == cond and s.intent == "positive"]
    regulars = max([4] + [pos.count(c) for c in set(pos)]) if cond == "3000x" else 0   # a regular takes one case per class
    b = GEN.Builder(split, cond, specs, shared_subjects=regulars, tag=tag)
    inline = []
    if cond == "conversation":
        b.on_inline = lambda c: inline.append((c, evaluate(b.g, c, OR.Oracle(b.g.store, b.g.state))))
    cases = b.build()
    return b, cases, inline


def run_world(b, cases, inline) -> list[dict]:
    if b.condition == "conversation":
        return [r for _, r in inline]
    oracle = OR.Oracle(b.g.store, b.g.state)
    return [evaluate(b.g, c, oracle) for c in cases]


def judge_beliefs(bw: GEN.Beliefs) -> list[dict]:
    g = bw.g
    oracle = OR.Oracle(g.store, g.state)
    st0 = OR.canon_hash(g.state)
    replay_ok = project.records(project.replay(g.store.events())) == project.records(g.state)
    out = []
    for it in bw.items:
        w = g.world()
        if it.query is not None:
            plan = SP.plan(w, it.npc, "", None, g.store.last_turn() + 1, g.history(it.npc), query=it.query)
            a = plan.answer or {}
            exp = oracle.expected(it.npc, it.query)
            orig = g.state["claims"][it.original]
            ok = (a.get("act") == "heard" and a.get("claim_id") == it.want_claim and it.want_claim in exp.claims
                  and orig.get("truth") == "true")
            why = f"{a} want {it.want_claim} (oracle {sorted(exp.claims)})"
        else:
            x = g.state["entities"][it.target]
            line = SP._where(w, g.state["entities"][it.npc], it.target) or ""
            here = x.get("loc") == g.state["entities"][it.npc].get("loc")
            if it.kind == "seen_alive":                   # canon: alive and in front of them, whatever they were told
                ok = x.get("status") == "alive" and here and "right here" in line
            elif it.kind == "seen_dead":                  # canon: dead, and they perceived it (the oracle's own route test)
                death = next(e for e in oracle.events if e["kind"] == "status_change" and e["payload"]["entity"] == it.target)
                ok = x.get("status") == "dead" and oracle.direct_mode(it.npc, death) is not None and "gone" in line
            else:                                         # canon: dead elsewhere, no route: they cannot know it
                death = next(e for e in oracle.events if e["kind"] == "status_change" and e["payload"]["entity"] == it.target)
                no_route = oracle.direct_mode(it.npc, death) is None and not any(
                    b["holder_id"] == it.npc and g.state["claims"].get(b["claim_id"], {}).get("about") == it.target for b in g.state["beliefs"])
                ok = x.get("status") == "dead" and no_route and "gone" not in line
            why = line
        out.append({"id": f"{bw.split}:{it.id}", "kind": it.kind, "ok": ok, "why": why})
    unchanged = OR.canon_hash(g.state) == st0                  # answering changed nothing in canon
    for r in out:
        r["ok"] = r["ok"] and unchanged and replay_ok
    return out


def run_split(split: str, worlds: dict | None = None) -> dict:
    t0 = time.time()
    specs = GEN.specs(split)
    worlds = {} if worlds is None else worlds
    results = []
    for cond in GEN.CONDITIONS:
        if cond not in worlds:
            worlds[cond] = build_world(split, cond, specs)
        results += run_world(*worlds[cond])
    if "beliefs" not in worlds:
        bw = GEN.Beliefs(split)
        bw.build()
        worlds["beliefs"] = bw
    beliefs = judge_beliefs(worlds["beliefs"])
    return {"results": results, "beliefs": beliefs, "worlds": worlds, "seconds": round(time.time() - t0, 1)}


def gates(run: dict) -> dict:
    rs = run["results"]
    pos = [r for r in rs if r["intent"] == "positive"]
    neg = [r for r in rs if r["intent"] == "negative"]
    k = sum(r["ok"] for r in pos)
    per_route = {}
    for route in GEN.ROUTES:
        rr = [r for r in pos if r["route"] == route]
        per_route[route] = (sum(r["ok"] for r in rr), len(rr))
    per_cond = {c: (sum(r["ok"] for r in pos if r["condition"] == c), sum(1 for r in pos if r["condition"] == c)) for c in GEN.CONDITIONS}
    invented = [r for r in neg if not r["ok"]]
    bel = run["beliefs"]
    return {"positives": (k, len(pos)), "wilson": OR.wilson(k, len(pos)), "per_route": per_route, "per_condition": per_cond,
            "invented": (len(invented), len(neg)), "invented_wilson": OR.wilson(len(invented), len(neg)),
            "beliefs": (sum(b["ok"] for b in bel), len(bel)), "reached": (sum(r["reached"] for r in pos), len(pos)),
            "invalid": [r["id"] for r in rs if not r["valid"]], "delivered": (sum(r["act"] in ("answer", "deny", "deflect") for r in pos if r["ok"]), k),
            "failures": [(r["id"], r["why"]) for r in pos if not r["ok"]] + [(r["id"], r["why"]) for r in invented]
            + [(b["id"], b["why"]) for b in bel if not b["ok"]]}


def passes(g_: dict) -> bool:
    k, n = g_["positives"]
    return (n >= 224 and k / n >= 0.95 and all(n_ and k_ / n_ >= 0.90 for k_, n_ in g_["per_route"].values())
            and g_["invented"][0] == 0 and g_["beliefs"] == (48, 48) and not g_["invalid"])


def report(name: str, g_: dict) -> str:
    k, n = g_["positives"]
    lines = [f"{name}: positives {k}/{n} = {k / max(n, 1):.3f} (Wilson 95% {g_['wilson']}); invented {g_['invented'][0]}/{g_['invented'][1]} "
             f"(Wilson upper {g_['invented_wilson'][1]}); belief integrity {g_['beliefs'][0]}/{g_['beliefs'][1]}; path reached "
             f"{g_['reached'][0]}/{g_['reached'][1]}; answers delivered in the plan act {g_['delivered'][0]}/{g_['delivered'][1]}"]
    lines.append("  per route: " + "; ".join(f"{r} {a}/{b}" for r, (a, b) in g_["per_route"].items()))
    lines.append("  per condition: " + "; ".join(f"{r} {a}/{b}" for r, (a, b) in g_["per_condition"].items()))
    if g_["invalid"]:
        lines.append(f"  INVALID FIXTURES ({len(g_['invalid'])}): {g_['invalid'][:8]}")
    for i, why in g_["failures"][:40]:
        lines.append(f"  FAIL {i}: {why}")
    return "\n".join(lines)


def dev_run() -> dict:
    if "dev" not in _CACHE:
        _CACHE["dev"] = run_split("dev")
    return _CACHE["dev"]


# ==================================================================== the oracle is independent

def test_oracle_imports_nothing_under_test():
    tree = ast.parse(Path(OR.__file__).read_text())
    mods = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    banned = {"recall", "perception", "speech", "memory", "index", "knows", "knowledge"}
    assert not ({m.split(".")[-1] for m in mods} & banned) and not (names & banned), (mods, names)


def test_suite_shape():
    """224 positives (28 per condition), one matched negative each, every valid route x class pair at least 4 times."""
    sp = GEN.specs("dev")
    pos = [s for s in sp if s.intent == "positive"]
    assert len(pos) == 224 and len(sp) == 448
    assert all(sum(1 for s in pos if s.condition == c) == GEN.PER_CONDITION for c in GEN.CONDITIONS)
    pairs = {(r, c) for r in GEN.ROUTES for c in GEN.VALID[r]}
    assert len(pairs) == 50
    counts = {p: sum(1 for s in pos if (s.route, s.cls) == p) for p in pairs}
    assert min(counts.values()) >= 4, counts
    assert all(GEN.valid_condition(s.route, s.cls, s.condition) for s in pos)


# ==================================================================== the dev split

def test_dev_split_gates():
    run = dev_run()
    g_ = gates(run)
    print(report("dev", g_))
    assert not g_["invalid"], g_["invalid"][:10]           # every fixture is what it claims to be (the oracle agrees)
    assert g_["reached"][0] == g_["reached"][1] or g_["positives"][0] < g_["positives"][1]   # path proof (see per-case check)
    assert passes(g_), report("dev", g_)


def test_dev_every_answer_rests_on_a_pool_item():
    """Path proof: each correct positive answered from an event or claim that is in the speaker's knowledge pool."""
    for r in dev_run()["results"]:
        if r["intent"] == "positive" and r["ok"]:
            assert r["reached"], r["id"]


# ==================================================================== mutants (MEM7: the suite must kill each)

@contextlib.contextmanager
def mutant(name: str):
    mp = pytest.MonkeyPatch()
    try:
        if name == "drop_beliefs":
            mp.setattr(RCL, "beliefs", lambda *a, **k: [])
        elif name == "introduce_in_never":                # the pre-repair own-line rule, introductions treated as small talk
            OL = RCL.RC["own_lines"]

            def old_rule(payload, sal, seq, hold):
                act = payload.get("act")
                return act in OL["acts"] or ((sal or 0) >= OL["min_salience"] and act not in OL["never"] + ["introduce"])
            mp.setattr(RCL, "own_line_kept", old_rule)
        elif name == "no_held_exemption":
            mp.setattr(RCL, "held", lambda *a, **k: set())
        elif name == "reason_is_last_event":              # the pre-repair cause: no attempt event, the last event staged
            mp.setattr(turn.Game, "_with_attempts", lambda self, out, state: list(out.events))
            mp.setattr(turn.Game, "_relate_cause", lambda self, state, events, npc: state["events"][-1]["code"])
        elif name == "knows_gone_always":
            mp.setattr(SP, "_knows_gone", lambda *a, **k: True)
        elif name == "skip_bridge_observations":
            real = IDX.rebuild
            mp.setattr(IDX, "rebuild", lambda db, state, events, claims=(), base=None, perceivers=None: real(db, state, events, claims, base, None))
        yield
    finally:
        mp.undo()


MUTANTS = ["drop_beliefs", "introduce_in_never", "no_held_exemption", "reason_is_last_event", "knows_gone_always", "skip_bridge_observations"]


def _staging(name: str, specs) -> set:
    """Worlds a mutant of staging or rebuilding changes, which are built again under it: every world with an attempt
    fixture (a theft tried on a participant or before a witness), or the bridged world."""
    if name == "reason_is_last_event":
        return {s.condition for s in specs if s.cls == "theft" and GEN.family(s.route) in ("participant", "witness")}
    return {"bridged"} if name == "skip_bridge_observations" else set()


@pytest.mark.parametrize("name", MUTANTS)
def test_mutant_is_killed(name):
    base = dev_run()
    specs = GEN.specs("dev")
    STAGING = {name: _staging(name, specs)}
    with mutant(name):
        worlds = dict(base["worlds"])
        for cond in STAGING.get(name, []):                # mutants of staging or rebuilding: those worlds are built again
            worlds[cond] = build_world("dev", cond, specs, tag="")
        results = []
        for cond in GEN.CONDITIONS:
            b, cases, inline = worlds[cond]
            if cond == "conversation" and name not in STAGING:
                b2, cases2, inline2 = build_world("dev", cond, specs)   # inline answers are taken while it is built
                results += run_world(b2, cases2, inline2)
            else:
                results += run_world(b, cases, inline)
        run = {"results": results, "beliefs": judge_beliefs(worlds["beliefs"])}
        probe = held_probe() if name == "no_held_exemption" else True
    g_ = gates(run)
    base_fail = len(gates(base)["failures"])
    print(f"mutant {name}: {len(g_['failures'])} failing cases (unmutated {base_fail}); gates {'pass' if passes(g_) else 'FAIL'}; "
          f"held probe {'ok' if probe else 'FAILS'}\n" + report(name, g_))
    # killed: a gate fails, or any case the repaired code gets right goes wrong. The held-item exemption is equivalent
    # inside the suite (every class it asks about has a salience floor that keeps it for participants), so that mutant
    # is killed by the held probe below, a low-weight held moment (test_mem7_04_a_relationship_reason_outlives_its_salience)
    assert not passes(g_) or len(g_["failures"]) > base_fail or not probe, f"mutant {name} survived:\n" + report(name, g_)


def held_probe() -> bool:
    """A flattering line (no class weight) that is the cause of a current relationship reason, a month on: recallable
    only through the held exemption (MEM7-04)."""
    from runtime.contracts import MemoryQuery
    from runtime.tests.test_round6_a_answers import Stager, mk, say
    g = mk("mem7x")
    npc = "NPC-000001"
    st = Stager(g)
    fl = say(st, g.pc, npc, "your stew is the best in the whole valley", act="flattery")
    st.bonds([fl])
    st.commit()
    st = Stager(g)
    st.add("time_pass", {"reason": "staged absence"}, parts=[(g.pc, "actor")], minutes=30 * 1440, vis="private")
    st.commit()
    plan = SP.plan(g.world(), npc, "", None, g.store.last_turn() + 1, g.history(npc), query=MemoryQuery(classes=("said",), roles={"pc": "speaker"}))
    return (plan.answer or {}).get("event_seq") == fl["seq"]


# ==================================================================== the held-out split (computed once, at the end)

def test_heldout_split():
    run = run_split("heldout")
    g_ = gates(run)
    print(report("heldout", g_))
    assert passes(g_), report("heldout", g_)
