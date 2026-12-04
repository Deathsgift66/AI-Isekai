"""Gameplay-quality proxy harness (offline, deterministic, no key, no network, no cost).

Plays scripted-player sessions (talker, explorer, trader, troublemaker, long_haul) across several seeds with the OFFLINE
TEMPLATE NARRATOR and reports the proxies defined in metrics.py. Every number printed is an offline-narrator proxy:
it describes the engine's structured output and the template layer, never what a live model would write. The template narrator
is expected to score low on variety; that is information, not a failure. See docs/proposals/gameplay_quality_v1.md.

    python3 -m benchmarks.quality.run_quality --out /tmp/qh                       # default: 3 seeds x 5 styles
    python3 -m benchmarks.quality.run_quality --seeds q1,q2 --styles talker,trader --turns 60 --out /tmp/qh
    python3 -m benchmarks.quality.run_quality --out /tmp/qh --save-sessions       # keep the raw session records too
    python3 -m benchmarks.quality.run_quality --compare before.json after.json    # side by side headline table

Output (in --out): quality_report.json (sessions, per-style and overall aggregates, headline table) and quality_report.md.
The report holds no timestamps, so two runs of the same code, seeds and turns produce byte-identical JSON.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmarks.quality import metrics as MX  # noqa: E402
from benchmarks.quality import players as PL  # noqa: E402

LABEL = "offline-narrator proxy (scripted template narrator): not model prose, not a quality score"
DEFAULT_SEEDS = ("q1", "q2", "q3")
TURNS = {"talker": 80, "explorer": 80, "trader": 80, "troublemaker": 60, "long_haul": 160}

# (path, label, which direction is better, kind). kind "rate" reads .rate, "num" reads the number itself.
HEADLINE = [
    ("repetition.ngram_reuse_share", "4-gram reuse across turns", "lower", "num"),
    ("repetition.template_reuse", "template reuse (segments)", "lower", "rate"),
    ("repetition.cross_npc_shared_line_share", "NPC lines shared by 2+ NPCs", "lower", "rate"),
    ("repetition.distinct_template_ratio", "distinct templates / segments", "higher", "num"),
    ("voices.voice_gap", "voice gap, between minus within JSD (bits)", "higher", "num"),
    ("voices.voice_ratio", "voice ratio, between / within", "higher", "num"),
    ("initiative.initiated_per_day", "NPC/faction initiated events per day", "higher", "num"),
    ("initiative.spontaneous_per_day", "spontaneous NPC/faction events per day (player not acting)", "higher", "num"),
    ("initiative.initiated_touching_pc_per_day", "initiated events touching the PC per day", "higher", "num"),
    ("initiative.initiated_in_pc_scene", "initiated events where the PC was", "higher", "rate"),
    ("consequences.immediate_effect", "acts with an immediate reaction", "higher", "rate"),
    ("consequences.any_later_effect", "acts with a later observable effect", "higher", "rate"),
    ("consequences.median_turns_to_first_reference", "median turns to first reference", "lower", "num"),
    ("memory.offered_per_100_turns", "memory callbacks offered per 100 turns", "higher", "num"),
    ("memory.offered_substantive_per_100_turns", "substantive memory callbacks offered per 100 turns", "higher", "num"),
    ("memory.surfaced_per_100_turns", "memory callbacks surfaced in text per 100 turns", "higher", "num"),
    ("freedom.adjudicated", "novel attempts adjudicated", "higher", "rate"),
    ("pacing.words_p50", "words per turn, median", "n/a", "num"),
    ("pacing.dead_turns", "dead turns", "lower", "rate"),
    ("pacing.near_equal_adjacent_share", "adjacent turns of near-equal length", "lower", "rate"),
    ("progression.points_per_day", "skill points per in-game day", "n/a", "num"),
]


def commit_id() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True, timeout=10).stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def _get(d: dict, path: str):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _val(d: dict, path: str, kind: str):
    v = _get(d, path)
    if kind == "rate":
        return v if isinstance(v, dict) else None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def aggregate(sessions: list[dict]) -> dict:
    """Pool rates (k, n summed, Wilson recomputed) and average numbers across sessions; None values are skipped and counted."""
    out = {}
    for path, label, better, kind in HEADLINE:
        vals = [_val(s["metrics"], path, kind) for s in sessions]
        got = [v for v in vals if v is not None and (kind != "rate" or v.get("n"))]
        if kind == "rate":
            k, n = sum(v["k"] for v in got), sum(v["n"] for v in got)
            out[path] = dict(MX.rate(k, n), sessions=len(got), of=len(sessions))
        else:
            out[path] = {"mean": MX._mean(got), "min": min(got) if got else None, "max": max(got) if got else None,
                         "sessions": len(got), "of": len(sessions)}
    spans = [s["metrics"]["progression"] for s in sessions if s["metrics"]["progression"].get("plateau") is not None]
    out["progression.plateau"] = dict(MX.rate(sum(1 for p in spans if p["plateau"]), len(spans)), sessions=len(spans), of=len(sessions))
    out["progression.grind"] = dict(MX.rate(sum(1 for p in spans if p["grind"]), len(spans)), sessions=len(spans), of=len(sessions))
    return out


def f_framework(sessions: list[dict]) -> dict | None:
    """The existing Round 5 analyser (benchmarks/narration_eval/analysis.py) run on the pooled transcripts, so the two
    frameworks report on the same text. Not duplicated: only its headline repetition, separability and template figures."""
    try:
        from benchmarks.narration_eval import analysis as AN
    except Exception:  # noqa: BLE001
        return None
    turns, n = [], 0
    for s in sessions:
        for t in s["turns"]:
            if not t["segments"]:
                continue
            n += 1
            narr = [g["text"] for g in t["segments"] if g["kind"] == "narration"]
            speech = [(g["speaker"], g["text"].strip('"“” ')) for g in t["segments"] if g["kind"] == "speech"]
            turns.append(AN.Turn(n, t["input"], narr, speech, t.get("scene_type") or "unknown", t.get("path") or ""))
    if not turns:
        return None
    r = AN.analyse(turns)
    return {"turns": r["turns"], "words": r["words"],
            "campaign_repeated_ngram_share": _get(r, "repetition.campaign_repeated_ngram_share"),
            "window_repeated_ngram_mean": _get(r, "repetition.window_repeated_ngram_mean"),
            "voice_separability": _get(r, "voices.separability"), "template_share": _get(r, "template"),
            "flags": [f["flag"] for f in r["flags"]]}


def run(seeds, styles, turns_override: int | None, save_dir: Path | None) -> dict:
    from benchmarks.quality import session as SS
    from benchmarks.quality import slop as SL
    sessions = []
    for style in styles:
        for seed in seeds:
            n = turns_override or TURNS[style]
            sess = SS.play_session(seed, style, n)
            if save_dir:
                save_dir.mkdir(parents=True, exist_ok=True)
                (save_dir / f"{style}.{seed}.json").write_text(json.dumps(sess, sort_keys=True))
            sessions.append({"seed": seed, "style": style, "turns": sess["turns"], "pc": sess["pc"], "entities": sess["entities"],
                             "metrics": MX.compute(sess), "slop": SL.slop(sess)})
    by_style = {st: aggregate([s for s in sessions if s["style"] == st]) for st in styles}
    overall = aggregate(sessions)
    return {"label": LABEL, "metrics_version": MX.METRICS_VERSION, "commit": commit_id(), "seeds": list(seeds), "styles": list(styles),
            "turns": {st: (turns_override or TURNS[st]) for st in styles}, "overall": overall, "by_style": by_style,
            "f_framework": f_framework(sessions),
            "slop_words_per_1k": [s["slop"]["slop_words_per_1k"] for s in sessions],
            "sessions": [{k: v for k, v in s.items() if k not in ("turns", "entities", "pc")} for s in sessions]}


def _fmt(a: dict, kind_hint: str | None = None) -> str:
    if a is None:
        return "n/a"
    if "rate" in a:
        if a["rate"] is None:
            return "n/a"
        ci = a["wilson95"]
        return f"{a['rate']:.3f} [{ci[0]:.2f},{ci[1]:.2f}] ({a['k']}/{a['n']})"
    return "n/a" if a["mean"] is None else f"{a['mean']:.3f} ({a['min']:.2f}..{a['max']:.2f})"


def to_markdown(rep: dict) -> str:
    L = [f"# Gameplay-quality proxies (commit {rep['commit']})", "", f"**{rep['label']}.**", "",
         f"Seeds {', '.join(rep['seeds'])}; styles {', '.join(rep['styles'])}; turns per session {rep['turns']}. Rates show the pooled rate, a Wilson 95% "
         "interval and k/n; numbers show the mean over sessions with min..max. A proxy can fail a build; it cannot pass quality.", ""]
    cols = ["overall"] + rep["styles"]
    L += ["| Proxy | better | " + " | ".join(cols) + " |", "|---|---|" + "---|" * len(cols)]
    for path, label, better, _k in HEADLINE:
        row = [_fmt(rep["overall"][path])] + [_fmt(rep["by_style"][st][path]) for st in rep["styles"]]
        L.append(f"| {label} | {better} | " + " | ".join(row) + " |")
    for path, label in (("progression.plateau", "sessions of 3+ days flagged plateau"), ("progression.grind", "sessions flagged grind")):
        row = [_fmt(rep["overall"][path])] + [_fmt(rep["by_style"][st][path]) for st in rep["styles"]]
        L.append(f"| {label} | lower | " + " | ".join(row) + " |")
    L += ["", "Combat: PENDING (no combat system yet; measures defined in the proposal).", ""]
    ff = rep.get("f_framework")
    if ff:
        L += ["## Round 5 analyser on the same pooled text (not duplicated, cross-check)", "",
              f"{ff['turns']} turns, {ff['words']} words; campaign repeated 4-gram share {ff['campaign_repeated_ngram_share']}; window mean "
              f"{ff['window_repeated_ngram_mean']}; voice separability {ff['voice_separability']}; flags: {', '.join(ff['flags']) or 'none'}.", ""]
    return "\n".join(L) + "\n"


def compare(a: dict, b: dict) -> str:
    L = ["| Proxy | before | after |", "|---|---|---|"]
    for path, label, _b, _k in HEADLINE:
        L.append(f"| {label} | {_fmt(a['overall'][path])} | {_fmt(b['overall'][path])} |")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", default=",".join(DEFAULT_SEEDS))
    ap.add_argument("--styles", default="all")
    ap.add_argument("--turns", type=int, default=None, help="override turns per session for every style")
    ap.add_argument("--out", default="quality_out")
    ap.add_argument("--save-sessions", action="store_true")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"))
    a = ap.parse_args(argv)
    if a.compare:
        print(compare(*[json.loads(Path(p).read_text()) for p in a.compare]))
        return 0
    styles = list(PL.STYLES) if a.styles == "all" else a.styles.split(",")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rep = run(a.seeds.split(","), styles, a.turns, out / "sessions" if a.save_sessions else None)
    (out / "quality_report.json").write_text(json.dumps(rep, indent=1, sort_keys=True) + "\n")
    md = to_markdown(rep)
    (out / "quality_report.md").write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
