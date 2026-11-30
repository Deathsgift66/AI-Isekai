"""Play evaluation scenarios offline with the scripted narrator (no key, no network, no cost).

The scripted narrator renders the engine's own plain sentences, so a run measures TEMPLATES and the engine's choices
(who speaks, what they may say, scene type, lane), never model prose. Use it to check that every scenario's inputs
run, that its world really contains what it names, that mechanical state checks pass, and to produce a transcript for
analysis.py.

    python3 -m benchmarks.narration_eval.run_offline --scenario S05 --out /tmp/eval_out
    python3 -m benchmarks.narration_eval.run_offline --all --out /tmp/eval_out
    python3 -m benchmarks.narration_eval.run_offline --scenario TH --out /tmp/eval_out     # runs each variant

Outputs per run, in --out: <id>[.<variant>].db (campaign), <id>[.<variant>].jsonl (transcript for analysis.py),
<id>[.<variant>].contracts.jsonl (the assembled contract and the narrator's view of it, per turn), a no-fixture control for
fixture scenarios, run_summary.json and status.md. The harness patches time.time in THIS process only, so the engine's
12-turns-a-minute limiter does not stop a scripted run; no runtime code is changed.

A run is evidence only for what its preconditions prove (Round 6, CRED-01/03). Each scenario may declare
    "fixture":         {"builder": "widow", "args": {"years": 0}}         a deterministic world built through real events (fixtures.py)
    "preconditions":   [{"check": "stage", "npc": "fx:npc", "in": [...]}] run on the authoritative state BEFORE the first input
    "interaction":     [{"check": "npc_spoke", "npc": "role:widow"}]      run after the inputs
    "contract_expect": [{"path": "beats.*.speech.mood", "contains": "loss"}]   on the saved contracts
    "unverifiable_offline": [{"name", "kind", "why"}]   kind is a CLOSED enum (checks.UNVERIFIABLE: needs_model_prose, needs_human,
                                           needs_operator_artefact, needs_missing_mechanic); an implemented check can never be listed here
    "must_map":        [{"must": i, "assert": [interaction specs]} | {"must": i, "unverifiable": kind, "why": ...}]   every expected.must item
                       is tied to a mechanical assertion that reads an outcome, or to a declared kind (R7-F2, TST7-01/02)
    "blocked":         "<mechanic that does not exist>"
A precondition may carry "before_input": n and is then evaluated right before input n, not only at t0. Every run also gets the mandatory
`dead_inputs` check (an input the world refused, or an action that committed nothing, fails the run). INCONCLUSIVE and VALIDATED need at
least one passing OUTCOME assertion (checks.OUTCOME_CHECKS); a counter such as `npc_spoke` is not one, and without one the run is SMOKE ONLY.
Every run ends in one status: VALIDATED / FAILED / INCONCLUSIVE / SMOKE ONLY / BLOCKED (checks.classify). An unknown check
name fails loudly, a missing precondition never reports a pass, and SMOKE ONLY / FAILED / BLOCKED runs are excluded from every
behavioural rate and from the pooled transcript. The exit code is 1 when any run is FAILED.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCEN_DIR = Path(__file__).resolve().parent / "scenarios"
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmarks.narration_eval import checks as CK  # noqa: E402
from benchmarks.narration_eval import fixtures as FX  # noqa: E402

_REAL_TIME = time.time
_OFFSET = [0.0]


def _patch_clock() -> None:
    """Make each scripted turn look 30 s later than the last. Harness process only."""
    time.time = lambda: _REAL_TIME() + _OFFSET[0]


def _restore_clock() -> None:
    time.time = _REAL_TIME


def load_scenarios(selector: str | None = None) -> list[dict]:
    out = []
    for p in sorted(SCEN_DIR.glob("*.json")):
        d = json.loads(p.read_text())
        if selector in (None, "all") or d["id"] == selector:
            out.append(d)
    if not out:
        raise SystemExit(f"no scenario matches {selector!r}")
    return out


def runs_of(sc: dict) -> list[tuple[str, list[str]]]:
    """(label, inputs) for each run a scenario defines: one list, phases joined, or one per variant."""
    if sc.get("offline_drivable") is False or sc.get("blocked"):
        return []
    if sc.get("mode") == "variants":
        return [(p["name"], list(p["inputs"])) for p in sc["phases"]]
    if "phases" in sc:
        seq = [i for p in sc["phases"] for i in p["inputs"]] * max(1, max((p.get("repeat", 1) for p in sc["phases"]), default=1))
        return [("", seq)] if seq else []
    return [("", list(sc["inputs"]))]


def _stem(sc: dict, label: str) -> str:
    return sc["id"] + (f".{label.replace(' ', '_')}" if label else "")


def _world(sc: dict, db: Path, provider, with_fixture: bool):
    """(game, fixture ids). A fixture scenario builds its world through fixtures.py (real events); otherwise the plain seeded
    campaign from the scenario's own brief."""
    from runtime import llm, narration as N, seed as S
    from runtime.turn import Game
    for suffix in ("", "-wal", "-shm"):
        Path(str(db) + suffix).unlink(missing_ok=True)
    spec = sc.get("fixture") if with_fixture else None
    if spec:
        if sc.get("brief", FX.BRIEF) != FX.BRIEF:
            raise ValueError(f"{sc['id']}: fixtures are built on {FX.BRIEF}")
        FX.configure(db=str(db), provider=provider if provider is not None else None)
        try:
            fx = FX.build(spec["builder"], seed=sc["seed"], **spec.get("args", {}))
        finally:
            FX.configure()
        return fx.game, fx.ids
    brief = S.load_brief(REPO / sc.get("brief", FX.BRIEF))
    if provider == FX.NO_NARRATOR:
        prov = None
    else:
        prov = provider or llm.ScriptedProvider(N.scripted_narrator)
    return Game.create(str(db), brief, sc["seed"], prov), {}


def _drive(sc: dict, inputs: list[str], db: Path, provider=None, with_fixture: bool = True) -> dict:
    """Build the world, evaluate the preconditions on it, then play the inputs. Returns everything a check may want."""
    from runtime import narration as N
    game, ids = _world(sc, db, provider, with_fixture)
    ctx0 = CK.Ctx(game, ids, base_seq=game.state["seq"])
    specs = sc.get("preconditions", [])
    pre = CK.run_all(CK.PRECONDITIONS, ctx0, [s for s in specs if "before_input" not in s]) if with_fixture else []
    late = [s for s in specs if "before_input" in s] if with_fixture else []   # R7-F2: checked right before that input, not only at t0 (S23)
    _OFFSET[0] = 0.0
    records, contracts, crashed, kinds, log = [], [], 0, {}, []
    for idx, text in enumerate(inputs):
        _OFFSET[0] += 30
        for s in [s for s in late if s["before_input"] == idx]:
            r = CK.run_all(CK.PRECONDITIONS, CK.Ctx(game, ids, base_seq=ctx0.base_seq), [s])[0]
            pre.append(dict(r, why=r["why"] + f" (checked before input #{idx})"))
        seq0, clock0 = game.state["seq"], game.state["clock"]
        try:
            res = game.play(text)
        except Exception as e:                                   # a crash is a finding, not a harness failure
            crashed += 1
            kinds["crash:" + type(e).__name__] = kinds.get("crash:" + type(e).__name__, 0) + 1
            log.append({"i": idx, "input": text, "kind": "crash", "events": 0, "clock_moved": False, "dead": False, "why": ""})
            continue
        kinds[res.kind] = kinds.get(res.kind, 0) + 1
        row = {"i": idx, "input": text, "kind": res.kind, "events": game.state["seq"] - seq0, "clock_moved": game.state["clock"] != clock0,
               "dead": False, "why": ""}
        log.append(row)
        if res.kind != "turn":
            continue
        sc_row = game.store.recent_scenes(1)[0]
        meta = sc_row["meta"]
        verb = (meta.get("intent") or {}).get("verb")
        beats = [b.get("kind") for b in (meta.get("contract") or {}).get("beats", [])]
        if "refusal" in beats:                                   # the world refused outright (a shut place, a blocked way)
            row["dead"], row["why"] = True, "the world refused it"
        elif verb not in ("look", "inventory", "gesture") and not row["events"]:     # a gesture is prose only, by design
            row["dead"], row["why"] = True, f"a '{verb}' that committed nothing (nobody to answer, or already there)"
        base = {"turn": sc_row["turn"], "player_input": text, "scene_type": meta.get("scene_type") or "unknown",
                "path": meta.get("path") or ""}
        cm = game.store.get_meta("last_contract")
        if cm and cm["turn"] == sc_row["turn"]:                  # the assembled contract, and what the narrator was shown of it
            contracts.append({"turn": sc_row["turn"], "input": text, "path": base["path"], "contract": cm["contract"],
                              "model_view": N.NarrationContract(**cm["contract"]).model_view()})
        for seg in sc_row["segments"]:
            if seg.get("source") == "runner":
                continue
            rec = dict(base, prose=seg["text"])
            if seg["kind"] == "speech":
                rec["npc_id"] = seg.get("speaker")
            records.append(rec)
    return {"game": game, "ids": ids, "pre": pre, "records": records, "contracts": contracts, "crashed": crashed, "kinds": kinds,
            "base_seq": ctx0.base_seq, "inputs_log": log}


def play(sc: dict, label: str, inputs: list[str], outdir: Path, provider=None) -> dict:
    """Play `inputs` into a fresh scratch db and classify the run. `provider` defaults to a new scripted narrator; when one is
    passed (the live harness) the no-fixture control and the no-narrator twin are skipped, because they would cost model calls."""
    stem = _stem(sc, label)
    db = outdir / f"{stem}.db"
    live = provider is not None
    run = _drive(sc, inputs, db, provider)
    game, ids = run["game"], run["ids"]
    jsonl = outdir / f"{stem}.jsonl"
    jsonl.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in run["records"]))
    cfile = outdir / f"{stem}.contracts.jsonl"
    cfile.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in run["contracts"]))

    twin = None
    names = sc.get("state_checks", [])
    if not live and CK.NEEDS_TWIN & set(names):
        t = _drive(sc, inputs, outdir / f"{stem}.twin.db", FX.NO_NARRATOR)
        twin = t["game"].store.events(t["base_seq"] + 1)
    ctx = CK.Ctx(game, ids, run["base_seq"], run["records"], run["crashed"], run["contracts"], twin, run["inputs_log"])
    checks = CK.run_state_checks(ctx, names)
    interaction = CK.run_all(CK.INTERACTION, ctx, sc.get("interaction", []))
    must = CK.run_must(sc, ctx)
    dead = [r for r in run["inputs_log"] if r["dead"]]
    expect = CK.run_all({"contract": CK._contract_expect}, ctx, [dict(x, check="contract") for x in sc.get("contract_expect", [])])

    control = {"ran": False}
    if sc.get("fixture") and not live:
        c = _drive(sc, inputs, outdir / f"{stem}.control.db", None, with_fixture=False)
        (outdir / f"{stem}.control.contracts.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in c["contracts"]))
        control = {"ran": True, "differs": CK.contract_diff(run["contracts"], c["contracts"])}

    result = {"id": sc["id"], "run": label, "db": str(db), "transcript": str(jsonl), "contracts": str(cfile), "inputs": len(inputs),
              "turns_recorded": len({r["turn"] for r in run["records"]}), "result_kinds": run["kinds"], "checks": checks,
              "fixture": (sc.get("fixture") or {}).get("builder"), "preconditions": run["pre"], "interaction": interaction,
              "contract_expect": expect, "must": must, "dead_inputs": dead, "inputs_log": run["inputs_log"], "control": control}
    result["status"], result["reasons"] = CK.classify(sc, result)
    result["preconditions_verified"] = bool(sc.get("preconditions")) and all(p["ok"] for p in run["pre"])
    return result


def state_checks(game, records: list[dict], names: list[str], crashed: int) -> dict:
    """Kept for callers of the old signature: the named checks that need no twin run. Unknown names FAIL (they are never skipped)."""
    return CK.run_state_checks(CK.Ctx(game, {}, 0, records, crashed), names)


def pool_adversarial(summary: list[dict], dest: Path) -> int:
    """Join the S01-S30 transcripts into one file with continuous turn numbers (one baseline for analysis.py). Only VALIDATED and
    INCONCLUSIVE runs enter: SMOKE ONLY, FAILED and BLOCKED runs say nothing about behaviour and are never aggregated."""
    n, rows = 0, []
    for s in summary:
        if not s.get("transcript") or not s["id"].startswith("S") or s.get("status") not in (CK.VALIDATED, CK.INCONCLUSIVE):
            continue
        last = None
        for line in Path(s["transcript"]).read_text().splitlines():
            r = json.loads(line)
            if r["turn"] != last:
                n, last = n + 1, r["turn"]
            rows.append(dict(r, turn=n))
    dest.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    return n


def status_table(summary: list[dict], titles: dict[str, str] | None = None) -> str:
    titles = titles or {}
    lines = ["| ID | Status | Fixture | Why |", "|---|---|---|---|"]
    for s in summary:
        lbl = s["id"] + (f" ({s['run']})" if s.get("run") else "")
        why = "; ".join(s.get("reasons") or [])[:260].replace("|", "/")
        lines.append(f"| {lbl} {titles.get(s['id'], '')} | {s['status']} | {s.get('fixture') or ''} | {why} |")
    agg = CK.aggregate(summary)
    lines += ["", "Counts: " + ", ".join(f"{k} {v}" for k, v in agg["counts"].items()),
              f"Behavioural rates are computed over {agg['verified_runs']} verified run(s) only; "
              f"{agg['excluded_from_rates']} SMOKE ONLY / FAILED / BLOCKED run(s) are excluded from every rate and from the pooled transcript."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--scenario", help="scenario id, e.g. S05 or TA")
    g.add_argument("--all", action="store_true")
    g.add_argument("--list", action="store_true")
    ap.add_argument("--out", default="eval_out", help="scratch directory for dbs and transcripts")
    a = ap.parse_args(argv)
    if a.list:
        for s in load_scenarios():
            print(f"{s['id']:4s} {s['title']}")
        return 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary, titles = [], {}
    _patch_clock()
    try:
        for sc in load_scenarios(None if a.all else a.scenario):
            titles[sc["id"]] = sc.get("title", "")
            rs = runs_of(sc)
            if not rs:
                status, why = CK.classify(sc, {})
                summary.append({"id": sc["id"], "run": "", "status": status, "reasons": why, "checks": {}, "skipped": "not drivable offline"})
                continue
            for label, inputs in rs:
                summary.append(play(sc, label, inputs, out))
    finally:
        _restore_clock()
    (out / "run_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    table = status_table(summary, titles)
    (out / "status.md").write_text(table)
    if a.all:
        pool_adversarial(summary, out / "pooled_adversarial.jsonl")
    print(table)
    bad = [s for s in summary if s["status"] == CK.FAILED]
    print(f"{len(summary)} runs, {len(bad)} FAILED; summary in {out / 'run_summary.json'}, status table in {out / 'status.md'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
