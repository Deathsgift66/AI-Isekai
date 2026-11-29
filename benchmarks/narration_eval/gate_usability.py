"""Usability cost of the narration claim gate (offline, no model calls).

    python3 benchmarks/narration_eval/gate_usability.py play   --repo <worktree> --out <dir> [--reps 3]   # latency, fallback, gate capture
    python3 benchmarks/narration_eval/gate_usability.py gate   --captures <dir>/captures.pkl --corpus corpus.json --out results.json
    python3 benchmarks/narration_eval/gate_usability.py storage --db <campaign.db> --repo <worktree>

`play` runs every run_offline scenario (scripted narrator) inside the given repo checkout (cwd and sys.path) and times
Game.play per committed turn. At the gate commit it also wraps claims.catalogue/history/check to time them and to capture,
per turn, the exact (view, refs, pc_names, stated) the runtime handed to claims.check, so `gate` can replay hand-written
sentences through the real function. Nothing in runtime/ is modified; all patching is in-process.
"""
from __future__ import annotations
import argparse, json, os, pickle, statistics, sys, tempfile, time
from pathlib import Path


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def play(a):
    repo = Path(a.repo).resolve()
    os.chdir(repo)
    sys.path.insert(0, str(repo))
    from benchmarks.narration_eval import run_offline as RO
    from runtime import turn as T
    try:
        from runtime import claims as CL
    except ImportError:
        CL = None
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    cur = {"turn_rows": None, "cap": None}
    rows, caps = [], []
    gate_t = {"check": 0.0, "catalogue": 0.0, "history": 0.0, "check_calls": 0}
    if CL is not None:
        o_check, o_cat, o_hist = CL.check, CL.catalogue, CL.history
        def check(segs, view, refs, pc_names=(), stated=""):
            t = time.perf_counter()
            try:
                if not a.no_capture and cur["cap"] is not None and not cur["cap"]:
                    cur["cap"].append(pickle.dumps((view, refs, tuple(pc_names), stated)))
                return o_check(segs, view, refs, pc_names, stated)
            finally:
                gate_t["check"] += time.perf_counter() - t; gate_t["check_calls"] += 1
        def cat(*x, **k):
            t = time.perf_counter()
            try: return o_cat(*x, **k)
            finally: gate_t["catalogue"] += time.perf_counter() - t
        def hist(*x, **k):
            t = time.perf_counter()
            try: return o_hist(*x, **k)
            finally: gate_t["history"] += time.perf_counter() - t
        CL.check, CL.catalogue, CL.history = check, cat, hist
        if a.no_gate:       # control: the gate's three entry points replaced by no-ops (check finds nothing, empty view)
            CL.check = lambda *x, **k: []
            CL.catalogue = lambda *x, **k: {}
            CL.history = lambda *x, **k: {}
    orig_drive = RO._drive
    def drive(sc, inputs, db, provider=None, with_fixture=True):
        cur["role"] = "twin" if provider is not None and provider == RO.FX.NO_NARRATOR else "main" if with_fixture else "control"
        return orig_drive(sc, inputs, db, provider, with_fixture)
    RO._drive = drive
    orig_play = T.Game.play
    def timed(self, text, *x, **k):
        cur["cap"] = []
        g0 = dict(gate_t)
        seq0 = self.state["seq"]
        t = time.perf_counter()
        exc = None
        try:
            res = orig_play(self, text, *x, **k)
        except Exception as e:
            exc, res = repr(e), None
        dt = time.perf_counter() - t
        row = {"input": text, "ms": dt * 1000, "kind": res.kind if res else "crash", "exc": exc,
               "events": self.state["seq"] - seq0, "role": cur.get("role"), "path": None, "turn": None,
               "gate_ms": {k2: (gate_t[k2] - g0[k2]) * 1000 for k2 in ("check", "catalogue", "history")},
               "gate_calls": gate_t["check_calls"] - g0["check_calls"], "db": str(getattr(self.store, "path", "")) or None}
        if res is not None and res.kind == "turn":
            sc = self.store.recent_scenes(1)[0]
            row["path"] = sc["meta"].get("path"); row["turn"] = sc["turn"]
            row["findings"] = [f for f in (sc["meta"].get("findings") or [])][:6] if isinstance(sc["meta"].get("findings"), list) else None
            row["scene"] = {"segments": sc["segments"], "scene_type": sc["meta"].get("scene_type")}
            if cur["cap"]:
                caps.append({"scenario": cur["sid"], "role": cur.get("role"), "turn": sc["turn"], "payload": cur["cap"][0]})
        rows.append(dict(row, scenario=cur["sid"], rep=cur["rep"]))
        cur["cap"] = None
        if exc:
            raise RuntimeError(exc)
        return res
    T.Game.play = timed
    scs = RO.load_scenarios(None)
    RO._patch_clock()
    try:
        for rep in range(a.reps):
            cur["rep"] = rep
            for sc in scs:
                cur["sid"] = sc["id"]
                for label, inputs in RO.runs_of(sc):
                    cur["sid"] = sc["id"] + (f".{label}" if label else "")
                    d = out / f"rep{rep}"; d.mkdir(exist_ok=True)
                    try:
                        RO.play(sc, label, inputs, d)
                    except Exception as e:
                        rows.append({"scenario": cur["sid"], "rep": rep, "kind": "harness_crash", "exc": repr(e)[:300], "ms": None})
    finally:
        RO._restore_clock()
    (out / "rows.json").write_text(json.dumps(rows))
    if CL is not None:
        (out / "captures.pkl").write_bytes(pickle.dumps(caps))
    print(f"{len(rows)} play() calls; {len(caps)} captures")


def summarize(rows_path, reps_of_interest=None):
    rows = json.loads(Path(rows_path).read_text())
    turns = [r for r in rows if r.get("kind") == "turn" and r.get("role") == "main"]
    out = {"note": "main drive only (twin/control re-drives excluded)", "calls": len(rows), "committed_turns": len(turns)}
    byrep = {}
    for r in turns:
        byrep.setdefault(r["rep"], []).append(r["ms"])
    out["per_rep"] = {str(k): {"n": len(v), "median_ms": statistics.median(v), "p95_ms": pct(v, .95), "mean_ms": statistics.mean(v)} for k, v in sorted(byrep.items())}
    allms = [r["ms"] for r in turns]
    out["pooled"] = {"median_ms": statistics.median(allms), "p95_ms": pct(allms, .95), "mean_ms": statistics.mean(allms)}
    r0 = [r for r in turns if r["rep"] == 0]
    out["fallback_turns_rep0"] = sum(1 for r in r0 if r["path"] == "event_fallback")
    out["turns_rep0"] = len(r0)
    out["non_turn_kinds_rep0"] = {}
    for r in rows:
        if r["rep"] == 0 and r.get("kind") != "turn":
            out["non_turn_kinds_rep0"][r.get("kind")] = out["non_turn_kinds_rep0"].get(r.get("kind"), 0) + 1
    out["paths_rep0"] = {}
    for r in r0:
        out["paths_rep0"][str(r["path"])] = out["paths_rep0"].get(str(r["path"]), 0) + 1
    g = [r["gate_ms"] for r in turns if "gate_ms" in r]
    if g:
        out["gate_ms_mean_per_turn"] = {k: statistics.mean(x[k] for x in g) for k in ("check", "catalogue", "history")}
        out["gate_check_calls_mean"] = statistics.mean(r["gate_calls"] for r in turns)
    return out


def gate(a):
    repo = Path(a.repo).resolve()
    os.chdir(repo); sys.path.insert(0, str(repo))
    from runtime import claims as CL, prose as P
    caps = pickle.loads(Path(a.captures).read_bytes())
    key = {(c["scenario"], c["turn"]): pickle.loads(c["payload"]) for c in caps if c.get("role") == "main"}
    corpus = json.loads(Path(a.corpus).read_text())
    res, blocked, n = [], [], 0
    for item in corpus["items"]:
        k = (item["scenario"], item["turn"])
        if k not in key:
            res.append({"id": item["id"], "error": "no capture"}); continue
        view, refs, pcn, stated = key[k]
        for s in item["sentences"]:
            n += 1
            seg = P.Segment("narrate", s, "b", source="model")
            f = CL.check([seg], view, refs, pcn, stated)
            nm = CL.people(refs, view["pc"], pcn, view.get("people"))
            exercised = [c["rule"] for sent, plain in CL.split_sentences(s) for c in CL.claims_in(plain, nm, view["pc"])]
            r = {"id": item["id"], "scenario": item["scenario"], "turn": item["turn"], "sentence": s, "blocked": bool(f),
                 "reason": [x.detail for x in f], "rules_exercised": exercised}
            res.append(r)
            if f:
                blocked.append(r)
    out = {"sentences": n, "blocked": len(blocked), "false_rejection_rate": len(blocked) / max(n, 1),
           "sentences_exercising_a_rule": sum(1 for r in res if r.get("rules_exercised")), "turns_with_a_block": len({(b["scenario"], b["turn"]) for b in blocked}), "turns": len(corpus["items"]), "results": res}
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "results"}))


def storage(a):
    """Index size and row counts of the longest main-drive campaign in --dir (most scenes), and the time of
    provenance.acquisition (indexed read, and the log-scan fallback) on every (holder, key) the provenance table holds.
    A checkout without runtime/provenance.py (the base) reports sizes and whichever of the tables exist."""
    import sqlite3, glob
    repo = Path(a.repo).resolve(); os.chdir(repo); sys.path.insert(0, str(repo))
    from runtime.store import Store
    try:
        from runtime import provenance as PV
    except ImportError:
        PV = None
    best = None
    for f in glob.glob(str(Path(a.dir) / "*.db")):
        n = Path(f).name
        if ".twin." in n or ".control." in n:
            continue
        c = sqlite3.connect(f)
        k = c.execute("select count(*) from scene").fetchone()[0]
        c.close()
        if best is None or k > best[0]:
            best = (k, f)
    scenes, db = best
    idx = db + ".index"
    sizes = {"db": os.path.getsize(db), "index": os.path.getsize(idx) if os.path.exists(idx) else None}
    ic = sqlite3.connect(idx)
    counts = {t: ic.execute(f"select count(*) from {t}").fetchone()[0] for t in ("provenance", "cause", "event")
              if ic.execute("select 1 from sqlite_master where name=?", (t,)).fetchone()}
    pairs = [tuple(r) for r in ic.execute("select distinct holder, key from provenance")] if "provenance" in counts else []
    st = Store(db, readonly=True)
    def bench(fn, reps):
        ts = []
        for _ in range(reps):
            t = time.perf_counter(); fn(); ts.append((time.perf_counter() - t) * 1000)
        return {"median_ms": statistics.median(ts), "p95_ms": pct(ts, .95), "n": len(ts)}
    out = {"db": db, "scenes": scenes, "bytes": sizes, "row_counts": counts, "distinct_holder_key_pairs": len(pairs)}
    if pairs and PV:
        out["acquisition_indexed_all_pairs"] = bench(lambda: [PV.acquisition(st, h, k, db=ic) for h, k in pairs], 200)
        out["acquisition_indexed_per_query_ms"] = out["acquisition_indexed_all_pairs"]["median_ms"] / len(pairs)
        out["acquisition_logscan_3_pairs"] = bench(lambda: [PV.acquisition(st, h, k) for h, k in pairs[:3]], 5)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("play"); p.add_argument("--repo", required=True); p.add_argument("--out", required=True); p.add_argument("--reps", type=int, default=3); p.add_argument("--no-gate", action="store_true"); p.add_argument("--no-capture", action="store_true")
    g = sub.add_parser("gate"); g.add_argument("--repo", required=True); g.add_argument("--captures", required=True); g.add_argument("--corpus", required=True); g.add_argument("--out", required=True)
    s = sub.add_parser("storage"); s.add_argument("--repo", required=True); s.add_argument("--dir", required=True)
    m = sub.add_parser("summ"); m.add_argument("rows")
    a = ap.parse_args()
    if a.cmd == "play": play(a)
    elif a.cmd == "gate": gate(a)
    elif a.cmd == "storage": storage(a)
    else: print(json.dumps(summarize(a.rows), indent=1))
