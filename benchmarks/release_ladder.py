"""Release-survival harness (G8; world_genesis_v1.2.md section 20.8; XC-1 and XC-2 in outclass_ai_dungeon_v1.md section 10).

    python3 benchmarks/release_ladder.py build  [--releases C1,C2,...] [--policies P1,...] [--turns N]
    python3 benchmarks/release_ladder.py check  [--corpus DIR] [--play K] [--json OUT]
    python3 benchmarks/release_ladder.py ladder [--releases ...] [--play K] [--json OUT]      (heavy: one worktree per release)

`build` makes the frozen corpus: for each real historical release (a commit of this repository, pinned in its own
`git worktree` under a scratch directory), each deterministic policy plays a brief-seeded campaign through that release's
own `runtime.play --offline` in a subprocess. That same release then records the campaign's historical digests:
`sha256(project.records(state))` at the end of every turn, the chain head and a per-key snapshot of the state. The database
(one file, rollback journal) is stored zstd-compressed with a manifest in `benchmarks/release_ladder/`.

`check` opens every frozen campaign with today's code and requires, per campaign:
  1. the compat canary is `ok` or `bridged` (never `blocked`), and the schema migrates on a copy;
  2. every historical digest is reproduced by replaying the prefix under today's projector (no silent reinterpretation),
     or the run is reported as bridged from a checkpoint;
  3. `Store.verify` is clean and the chain head is the one the release recorded;
  4. `Game.open` migrates it (after a verified backup), `Game.health` is clean (checkpoint path, index rebuilt from canon
     equal to the live index by `index.checksums`);
  5. play continues for K turns, health stays clean, a checkpoint and a backup without checkpoints are written, and the
     backup restores, verifies and plays on.

`ladder` is the multi-release run: each frozen campaign is opened by every later release in order (K turns each through
that release's `runtime.play`), then by today's code (as in `check`); and, backwards, a campaign today's code wrote is
opened by each older release, which must refuse to write (read-only) or leave it readable by today's code.
Exit status 1 if any campaign is blocked or any step fails.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "benchmarks" / "release_ladder"
sys.path.insert(0, str(ROOT))

# Real historical releases of this repository, oldest first (label, commit). Each was an integrated, green tip.
RELEASES = [
    ("p30", "0908e23", "phase 30 tip (security and integrity, hardened)"),
    ("p37", "9fc57cd", "phase 37 (inspect)"),
    ("p43", "7bee400", "phase 43 (faction strategy): all 43 phases"),
    ("r5", "12960bb", "round 4 and 5 integrated (PR 3)"),
    ("r6", "f3d60ca", "round 6 integration (SEMANTICS 5)"),
    ("r7", "4df03e8", "W7/R7 integration (SEMANTICS 6)"),
    ("d7", "f551f18", "D7 authorisation ledger in the chain (chain version 2)"),
    ("g12", "82866f2", "World Genesis v1.2 baseline"),
    ("w1", "1dcce21", "wave 1 base (owner decisions D1-D10 partly in)"),
]

# Deterministic input policies (section 20.8: brief-seeded, violent, social, wanderer, merchant). Genesis origins are not
# in any release yet (G1/G2), so the corpus has none; add them when a release ships Genesis.
POLICIES = {
    "wanderer": ["look around", "go to the market", "examine the room", "go to the inn", "wait an hour", "go to the forge",
                 "I search the place carefully", "wait until morning", "go to the market", "look around", "wait 3 days",
                 "go to the inn", "/chronicle", "look around", "go to the forge", "wait an hour", "examine the room",
                 "go to the market", "I juggle for the crowd", "wait until morning"],
    "social": ['"Hello, who are you?"', "talk to the innkeeper", '"What news?"', "ask the innkeeper about the town",
               "go to the market", "talk to the stallholder", '"How is business?"', "ask the stallholder about the rumours",
               '"Is there any work going?"', "wait an hour", "go to the inn", '"What news?"', "talk to the innkeeper",
               "/codex", '"Hello, who are you?"', "ask the innkeeper about the rumours", "go to the forge",
               "talk to the smith", '"How is business?"', "wait until morning"],
    "merchant": ["go to the market", "buy bread", "check my inventory", "buy 3 herbs", "give 1 copper to the stallholder",
                 '"Could you lend me 5 copper?"', "yes", "I eat bread", "go to the inn",
                 '"I would like to rent a room for the week."', "yes", "I put my keepsake away in my room",
                 "I take my keepsake from my room", "go to the market", "repay the stallholder", "buy bread",
                 "give 3 herbs to the stallholder", "wait an hour", "check my inventory", "buy 3 herbs"],
    "violent": ["go to the market", "I try to steal bread from the stallholder", "yes", "look around",
                "I shove the stallholder", "yes", "go to the inn", "I threaten the innkeeper", "yes", "wait an hour",
                "I punch the innkeeper", "yes", "look around", "go to the forge", "I try to steal from the smith", "yes",
                "wait until morning", "go to the market", "I kick the stall over", "yes"],
}
# A longer campaign (about 500 events) at a few releases, so the frozen file holds that release's own checkpoints: the
# bridge path and the digests read from old checkpoint headers are exercised on real data.
POLICIES["long"] = (POLICIES["wanderer"] + POLICIES["social"] + POLICIES["merchant"]) * 4
LONG_AT = {"p30", "r6", "r7", "w1"}
ON_HEAD = ["look around", "go to the market", '"What news?"', "wait an hour", "buy bread", "go to the inn"]

# Run inside a release's worktree: its own runtime.play, with only the wall-clock rate limit lifted (inputs arrive faster
# than a person types; nothing else is patched).
PLAY = ("import sys; sys.path.insert(0, '.')\n"
        "import runtime.security as SEC\n"
        "SEC.rate_ok = lambda *a, **k: True\n"
        "from runtime import play\n"
        "play.main(sys.argv[1:])\n")

# Run inside a release's worktree (or today's tree): the historical digests, computed by that release's projector.
DIGEST = r'''
import hashlib, json, sqlite3, sys
sys.path.insert(0, '.')
from runtime import project
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
events = [json.loads(b) for (b,) in db.execute("SELECT body FROM event ORDER BY seq")]
meta = {k: json.loads(v) for k, v in db.execute("SELECT key, value FROM meta")}
ends = {}
for e in events:
    ends[e["turn"]] = e["seq"]
want = set(ends.values())
state, digests, at = None, {}, 0
for i, e in enumerate(events):
    if e["seq"] in want:
        state = project.replay(events[at:i + 1], state)
        at = i + 1
        digests[str(e["seq"])] = hashlib.sha256(project.records(state)).hexdigest()
def sha(v):
    return hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:16]
pc = (state or {}).get("entities", {}).get(meta.get("pc_id"), {})
snap = {"keys": {k: sha(v) for k, v in sorted((state or {}).items())},
        "pc": {k: sha(pc.get(k)) for k in ("skills", "abilities", "class", "affinity", "weakness", "inventory", "hp", "loc", "status")}}
row = db.execute("SELECT max(turn), count(*) FROM chain_row").fetchone()
print(json.dumps({"digests": digests, "head_hash": meta.get("head_hash"), "head_seq": meta.get("head_seq"),
                  "last_turn": row[0], "turns": row[1], "events": len(events), "written_by": meta.get("written_by"),
                  "semantics": getattr(project, "SEMANTICS", None),
                  "rules_version": project.rules_version() if hasattr(project, "rules_version") else None,
                  "snapshot": snap}))
'''


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


class Worktrees:
    """One detached `git worktree` per release under a scratch directory, removed afterwards."""

    def __init__(self, base: Path):
        self.base, self.made = Path(base), []

    def get(self, commit: str) -> Path:
        p = self.base / commit
        if not (p / "runtime" / "play.py").exists():
            if p.exists():
                shutil.rmtree(p)
            _git("worktree", "add", "--detach", str(p), commit)
            self.made.append(p)
        return p

    def close(self) -> None:
        for p in self.made:
            subprocess.run(["git", "worktree", "remove", "--force", str(p)], cwd=ROOT, capture_output=True)
        self.made = []


def _nice() -> list[str]:
    return ["nice", "-n", "19"] if shutil.which("nice") else []


def play_at(wt: Path, db: str, inputs: list[str], new: str | None = None, seed: str = "0", timeout: int = 900) -> dict:
    """Drive a release's `runtime.play --offline` over stdin. Returns rc, the number of turns and the output tail."""
    args = ["--db", db, "--offline"] + (["--new", new, "--seed", seed] if new else [])
    r = subprocess.run(_nice() + [sys.executable, "-c", PLAY, *args], cwd=wt, input="\n".join(inputs) + "\n",
                       capture_output=True, text=True, timeout=timeout)
    return {"rc": r.returncode, "out": r.stdout[-600:], "err": r.stderr[-1200:]}


def digests_at(wt: Path, db: str) -> dict:
    r = subprocess.run(_nice() + [sys.executable, "-c", DIGEST, db], cwd=wt, capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(f"digest at {wt.name} failed: {r.stderr[-800:]}")
    return json.loads(r.stdout)


def freeze(src: str, dest_zst: Path) -> int:
    """A single-file copy (no WAL) of a campaign, zstd-19 compressed. Returns the raw size."""
    import zstandard
    tmp = f"{src}.frozen"
    if os.path.exists(tmp):
        os.remove(tmp)
    s, d = sqlite3.connect(src), sqlite3.connect(tmp)
    s.backup(d)
    d.execute("PRAGMA journal_mode=DELETE")
    d.execute("VACUUM")
    d.close()
    s.close()
    raw = Path(tmp).read_bytes()
    os.remove(tmp)
    dest_zst.parent.mkdir(parents=True, exist_ok=True)
    dest_zst.write_bytes(zstandard.ZstdCompressor(level=19).compress(raw))
    return len(raw)


def thaw(zst: Path, dest: str) -> str:
    import zstandard
    Path(dest).write_bytes(zstandard.ZstdDecompressor().decompress(Path(zst).read_bytes()))
    return dest


def build(releases: list[tuple], policies: list[str], work: Path, corpus: Path = CORPUS) -> dict:
    manifest_p = corpus / "manifest.json"
    manifest = json.loads(manifest_p.read_text()) if manifest_p.exists() else {"campaigns": []}
    have = {(c["release"], c["policy"]) for c in manifest["campaigns"]}
    wts = Worktrees(work / "wt")
    try:
        for label, commit, about in releases:
            wt = wts.get(commit)
            for pol in policies:
                if (label, pol) in have or (pol == "long" and label not in LONG_AT):
                    continue
                db = str(work / f"{label}_{pol}.db")
                for f in (db, db + "-wal", db + "-shm", db + ".index"):
                    if os.path.exists(f):
                        os.remove(f)
                t0 = time.time()
                r = play_at(wt, db, POLICIES[pol], new="runtime/tests/fixtures/brief_example.yaml", seed=f"rl-{pol}")
                if r["rc"]:
                    raise RuntimeError(f"{label}/{pol}: play failed: {r['err']}")
                d = digests_at(wt, db)
                name = f"{label}_{pol}.db.zst"
                size = freeze(db, corpus / name)
                manifest["campaigns"].append({"release": label, "commit": commit, "about": about, "policy": pol,
                                              "seed": f"rl-{pol}", "file": name, "raw_bytes": size,
                                              "built_s": round(time.time() - t0, 1), **d})
                manifest_p.write_text(json.dumps(manifest, indent=1, sort_keys=True))
                print(f"built {label}/{pol}: {d['turns']} turns, {d['events']} events, {size} B", flush=True)
    finally:
        wts.close()
    return manifest


# ---------- today's code ----------

def _game(path: str, now=None):
    from runtime import llm, narration as N, turn
    kw = {"now_fn": now} if now else {}
    return turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), **kw)


def check_one(entry: dict, work: Path, play: int = 4, corpus: Path = CORPUS, path: str | None = None) -> dict:
    """Open one frozen campaign (or, with `path`, that campaign after later releases played it) with today's code;
    returns {status, problems, ...}."""
    from runtime import compat, security as SEC, store as ST
    SEC.rate_ok = lambda *a, **k: True
    work.mkdir(parents=True, exist_ok=True)
    if path is None:
        path = str(work / f"{entry['release']}_{entry['policy']}.db")
        for f in Path(work).glob(f"{entry['release']}_{entry['policy']}.db*"):
            f.unlink()
        thaw(corpus / entry["file"], path)
    out = {"release": entry["release"], "policy": entry["policy"], "problems": []}
    bad = out["problems"].append
    c = compat.check(path)
    out["canary"] = c["status"]
    out["canary_line"] = {k: v for k, v in c.items() if k != "db"}
    if c["status"] not in ("ok", "bridged"):
        bad(f"canary {c['status']}: {c.get('reason')}")
        return out
    st = ST.Store(path, readonly=True)
    try:
        dig = compat.digest_check(st, want={int(k): v for k, v in entry["digests"].items()})
        out["historical_digests"] = f"{dig['equal']}/{len(entry['digests'])}"
        if dig["differ"]:
            bad(f"historical digests differ at seq {dig['differ'][:5]}")
        elif dig["unreplayable_from"] is not None and c["status"] != "bridged":
            bad(f"history unreplayable from {dig['unreplayable_from']} but not bridged")
        elif dig["equal"] != len(entry["digests"]) and c["status"] != "bridged":
            bad("not every historical digest was checked")
        from runtime import chain                       # world-schema drift (section 20.8): reported per campaign, not gated
        out["event_schema_errors"] = sum(bool(chain.event_errors(ev)) for ev in st.events())
        v = st.verify(allow_bridge=True)
        if not v["ok"]:
            bad(f"verify: {v['problems'][:3]}")
        row = st.db.execute("SELECT hash FROM chain_row WHERE turn=?", (entry["last_turn"],)).fetchone()
        if not row or row[0] != entry["head_hash"]:
            bad("the chain at the frozen turn differs from the head the release recorded")
    finally:
        st.db.close()
    g = _game(path)                                     # migrates (after a verified backup), stamps, indexes
    out["schema"] = f"{entry.get('written_by', {}) and entry['written_by'].get('schema_version', 1) or 1}->{g.store.schema_version}"
    if g.store.migration:
        bad(f"migration did not run: {g.store.migration}")
    if g.store.schema_version == ST.SCHEMA_VERSION and not list(Path(path).parent.glob(Path(path).name + ".schema*.bak")):
        bad("migration ran without its verified backup")
    h = g.health()
    if not h["ok"]:
        bad(f"health after open: {h['problems'][:3]}")
    turns0 = g.store.last_turn()
    kinds = []
    for i in range(play):
        r = g.play(ON_HEAD[i % len(ON_HEAD)], f"rl-{i}")
        kinds.append(r.kind)
    out["played"] = kinds
    if g.store.last_turn() <= turns0:
        bad("play did not continue")
    g.store.put_checkpoint(g.state, 3, 8)
    h = g.health()
    if not h["ok"]:
        bad(f"health after play: {h['problems'][:3]}")
    v = g.store.backup(str(work / "b.bak"))
    if not v["ok"]:
        bad(f"backup: {v['problems'][:3]}")
    restored = str(work / f"{entry['release']}_{entry['policy']}.restored.db")
    for f in Path(work).glob(f"{entry['release']}_{entry['policy']}.restored.db*"):
        f.unlink()
    rv = ST.Store.restore(str(work / "b.bak"), restored)
    if not rv["ok"] or rv["state_hash"] != v["state_hash"]:
        bad(f"restore: {rv['problems'][:3]}")
    g.store.db.close()
    g2 = _game(restored)
    r = g2.play("look around", "rl-after-restore")
    if r.kind not in ("turn", "clarify", "command"):
        bad(f"play after restore: {r.kind} {r.text[:80]}")
    c2 = compat.check(restored)
    if c2["status"] != "ok":
        bad(f"canary after restore: {c2}")
    out["digests_after"] = c2.get("digests")
    g2.store.db.close()
    out["status"] = "fail" if out["problems"] else out["canary"]
    return out


def check(corpus: Path = CORPUS, work: Path | None = None, play: int = 4, only: list[str] | None = None) -> list[dict]:
    manifest = json.loads((corpus / "manifest.json").read_text())
    tmp = Path(work or tempfile.mkdtemp(prefix="rl-check-"))
    res = []
    for e in manifest["campaigns"]:
        if only and f"{e['release']}_{e['policy']}" not in only:
            continue
        try:
            res.append(check_one(e, tmp / f"{e['release']}_{e['policy']}", play, corpus))
        except Exception as ex:                          # noqa: BLE001 - a crash is a failed step, reported
            res.append({"release": e["release"], "policy": e["policy"], "status": "fail", "problems": [f"{type(ex).__name__}: {ex}"]})
    return res


def ladder(releases: list[tuple], work: Path, play: int = 3, corpus: Path = CORPUS, forward: bool = True) -> dict:
    """Forward: every frozen campaign through every later release, then today's code. Backward: a campaign today's code
    wrote, opened by each older release."""
    from runtime import compat
    manifest = json.loads((corpus / "manifest.json").read_text())
    order = [lbl for lbl, _, _ in RELEASES]
    commit = {lbl: c for lbl, c, _ in RELEASES}
    wts = Worktrees(work / "wt")
    rep = {"forward": [], "backward": []}
    try:
        for e in manifest["campaigns"] if forward else []:
            path = str(work / f"ladder_{e['release']}_{e['policy']}.db")
            for f in Path(work).glob(f"ladder_{e['release']}_{e['policy']}.db*"):
                f.unlink()
            thaw(corpus / e["file"], path)
            steps = []
            for lbl in order[order.index(e["release"]) + 1:]:
                if lbl not in {r[0] for r in releases}:
                    continue
                c = compat.check(path, digests=False)  # today's canary between steps (read-only)
                r = play_at(wts.get(commit[lbl]), path, ON_HEAD[:play])
                after = digests_at(ROOT, path)          # today's projector replays what that release wrote
                steps.append({"release": lbl, "rc": r["rc"], "canary_before": c["status"], "events": after["events"],
                              "err": r["err"][-300:] if r["rc"] else ""})
            final = check_one(e, work / f"ladder_{e['release']}_{e['policy']}", play, corpus, path=path)
            rep["forward"].append({"campaign": f"{e['release']}/{e['policy']}", "steps": steps,
                                   "final_canary": final.get("canary"), "final": final.get("status", "fail"),
                                   "problems": final["problems"]})
        # backward: today's code writes, each older release opens it
        src = None
        for e in manifest["campaigns"]:
            if e["release"] == order[-1]:
                src = e
                break
        if src:
            for lbl, c, _ in releases:
                path = str(work / f"back_{lbl}.db")
                for f in Path(work).glob(f"back_{lbl}.db*"):
                    f.unlink()
                thaw(corpus / src["file"], path)
                g = _game(path)
                g.play("look around", "rl-back-0")
                g.store.db.close()
                before = _core(path)
                r = play_at(wts.get(c), path, ["look around", "go to the market"])
                after = _core(path)
                refused = "read-only" in (r["out"] + r["err"]).lower() or "newer" in (r["out"] + r["err"]).lower()
                c2 = compat.check(path)
                from runtime import store as ST
                st = ST.Store(path, readonly=True)
                try:
                    v = st.verify(allow_bridge=True)
                finally:
                    st.db.close()
                canon = ("event", "chain_row", "scene", "ledger_digest", "usage")
                rep["backward"].append({"release": lbl, "rc": r["rc"], "refused": refused,
                                        "wrote_history": [t for t in canon if before.get(t) != after.get(t)],
                                        "wrote_other": [t for t in after if t not in canon and before.get(t) != after.get(t)],
                                        "error": r["err"].strip().splitlines()[-1][:200] if r["rc"] and r["err"].strip() else "",
                                        "canary_today": c2["status"], "verify_today": v["ok"], "problems": v["problems"][:3]})
    finally:
        wts.close()
    return rep


def _core(path: str) -> dict:
    from runtime import store as ST
    s = ST.Store(path, readonly=True)
    try:
        return s.core_digest()
    finally:
        s.db.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=["build", "check", "ladder"])
    ap.add_argument("--releases", default=",".join(lbl for lbl, _, _ in RELEASES))
    ap.add_argument("--policies", default=",".join(POLICIES))
    ap.add_argument("--corpus", default=str(CORPUS))
    ap.add_argument("--work", default=None)
    ap.add_argument("--play", type=int, default=4)
    ap.add_argument("--json", default=None)
    ap.add_argument("--backward-only", action="store_true")
    a = ap.parse_args(argv)
    rels = [r for r in RELEASES if r[0] in a.releases.split(",") or r[1] in a.releases.split(",")]
    work = Path(a.work or tempfile.mkdtemp(prefix="rl-"))
    work.mkdir(parents=True, exist_ok=True)
    if a.cmd == "build":
        m = build(rels, a.policies.split(","), work, Path(a.corpus))
        print(f"{len(m['campaigns'])} campaigns in the corpus")
        return 0
    if a.cmd == "check":
        res = check(Path(a.corpus), work, a.play)
        for r in res:
            print(f"{r['release']:>4} {r['policy']:<9} {r['status']:<8} {r.get('historical_digests', '')} "
                  f"{r.get('schema', '')} {'; '.join(r['problems'])[:200]}")
        if a.json:
            Path(a.json).write_text(json.dumps(res, indent=1))
        return 1 if any(r["status"] not in ("ok", "bridged") for r in res) else 0
    rep = ladder(rels, work, a.play, Path(a.corpus), forward=not a.backward_only)
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep, indent=1)[:4000])
    return 1 if any(s["rc"] for f in rep["forward"] for s in f["steps"]) or any(f["final"] not in ("ok", "bridged") for f in rep["forward"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
