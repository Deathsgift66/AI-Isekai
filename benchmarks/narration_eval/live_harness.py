"""Live-model evaluation runner. PREPARED, NEVER EXECUTED by the audit.

Default is --dry-run: it plays the chosen scenarios with the scripted narrator, records every model request the
engine would send, prints token estimates and a cost estimate from rules/pricing.json, and makes no network call.

A real run needs ALL of: --live, --i-have-approval, and a key in the environment (named only to test that it is set;
its value is never read here). Missing any one of them: the program refuses with exit code 2 before it opens a campaign.

    python3 -m benchmarks.narration_eval.live_harness --scenarios S01,S05,TA --out /tmp/eval_dry          # dry run
    python3 -m benchmarks.narration_eval.live_harness --live --i-have-approval --max-usd 3 --out /tmp/eval_live
    python3 -m benchmarks.narration_eval.live_harness --blind a.jsonl b.jsonl [--reference ref.jsonl] --out /tmp/blind

Blinding (--blind, also used by a live run): outputs get shuffled anonymous ids; the id -> source key goes to a
separate sealed file whose SHA-256 is printed, so the packet can be shared with raters while the key stays with
the study lead until scoring is closed. No network is used by --blind.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmarks.narration_eval import run_offline as RO  # noqa: E402

KEY_ENV = "ANTHROPIC_API_KEY"          # tested for presence only; never read, printed or logged
OUTPUT_FRACTION = 0.6                  # assumed share of max_tokens the model really writes (estimate, not measured)
REFUSAL_EXIT = 2


class LiveRefused(Exception):
    pass


# ----------------------------------------------------------------------------- authorisation

def check_live_authorization(live: bool, approval: bool, env: dict | None = None) -> tuple[bool, str]:
    """True only when --live and --i-have-approval are both given and the key variable is set."""
    env = os.environ if env is None else env
    if not live and not approval:
        return False, "dry run (default): no network call will be made"
    if live and not approval:
        return False, "refused: --live needs --i-have-approval (paid calls need explicit sign-off)"
    if approval and not live:
        return False, "refused: --i-have-approval has no effect without --live; staying in dry run"
    if not env.get(KEY_ENV):
        return False, f"refused: --live and --i-have-approval given but {KEY_ENV} is not set"
    return True, "live run authorised"


def require_live(live: bool, approval: bool, env: dict | None = None) -> None:
    ok, why = check_live_authorization(live, approval, env)
    if not ok:
        raise LiveRefused(why)


def _make_live_provider():
    """The only place a network-capable provider is created. Imported lazily; reached only after require_live()."""
    from runtime import llm
    return llm.AnthropicProvider()


# ----------------------------------------------------------------------------- dry run

def _request_tokens(req) -> tuple[int, int, int]:
    from runtime import llm
    total = sum(llm.estimate_tokens(b.text) for b in req.system) + sum(llm.estimate_tokens(m["content"]) for m in req.messages)
    pre = llm.prefix_tokens(req)
    return total, pre, int(req.max_tokens * OUTPUT_FRACTION)


def assemble(scenario_ids: list[str] | None, outdir: Path, samples: int = 1, margin: float = 1.25) -> dict:
    """Play scenarios offline, collect the requests a live run would send, and price them. No network."""
    from runtime import llm
    outdir.mkdir(parents=True, exist_ok=True)
    rows, per_scn = [], defaultdict(lambda: {"requests": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0})
    RO._patch_clock()
    try:
        for sc in RO.load_scenarios(None):
            if scenario_ids and sc["id"] not in scenario_ids:
                continue
            for label, inputs in RO.runs_of(sc):
                from runtime import narration as N
                provider = llm.ScriptedProvider(N.scripted_narrator)
                RO.play(sc, label, inputs, outdir, provider=provider)
                seen_prefix: set[str] = set()
                for req in provider.calls:
                    total, pre, out = _request_tokens(req)
                    key = "".join(b.text for b in req.system if b.cache)
                    hit = key in seen_prefix
                    seen_prefix.add(key)
                    # the first request of a run writes the cache; later ones read the static prefix
                    usage = llm.Usage(input_tokens=total - pre, cache_read_tokens=pre if hit else 0,
                                      cache_write_tokens=0 if hit else pre, output_tokens=out)
                    usd = llm.price(req.model, usage) if req.model in llm.PRICING["per_million_tokens"] else 0.0
                    rows.append({"scenario": sc["id"], "run": label, "purpose": req.purpose, "model": req.model,
                                 "input_tokens": total, "cached_prefix_tokens": pre, "output_tokens_est": out, "usd": usd})
                    p = per_scn[sc["id"]]
                    p["requests"] += 1
                    p["input_tokens"] += total
                    p["output_tokens"] += out
                    p["usd"] += usd
    finally:
        RO._restore_clock()
    base = sum(r["usd"] for r in rows)
    by_model: dict[str, dict] = defaultdict(lambda: {"requests": 0, "usd": 0.0})
    for r in rows:
        by_model[r["model"]]["requests"] += 1
        by_model[r["model"]]["usd"] += r["usd"]
    rep = {
        "mode": "dry-run", "network_calls": 0,
        "caveats": ["Requests are built from a scripted history; a live run's context grows with real prose, so real input is larger.",
                    f"Output tokens assumed at {OUTPUT_FRACTION} x max_tokens (not measured).",
                    "Prices from rules/pricing.json (list prices; re-verify before approval).",
                    "Repair and regenerate calls (about one in a few turns) are not modelled; the margin covers them."],
        "samples_per_scenario": samples, "margin": margin,
        "requests_per_sample": len(rows), "estimate_usd_one_sample": round(base, 4),
        "estimate_usd_with_margin": round(base * samples * margin, 4),
        "by_model": {k: {"requests": v["requests"], "usd": round(v["usd"], 4)} for k, v in sorted(by_model.items())},
        "by_scenario": {k: {**v, "usd": round(v["usd"], 4)} for k, v in sorted(per_scn.items())},
        "rows": rows,
    }
    (outdir / "dry_run_report.json").write_text(json.dumps(rep, indent=2) + "\n")
    return rep


# ----------------------------------------------------------------------------- live run (never run by the audit)

def run_live(scenario_ids: list[str] | None, outdir: Path, label: str, samples: int, max_usd: float,
             live: bool, approval: bool, env: dict | None = None) -> Path:
    """Play scenarios with the real model and write blinded outputs. Refuses unless fully authorised, and refuses when
    the dry-run estimate exceeds `max_usd`. Not exercised by tests or by the audit."""
    require_live(live, approval, env)                    # defence in depth: checked again before any campaign opens
    est = assemble(scenario_ids, outdir / "_estimate", samples)
    if est["estimate_usd_with_margin"] > max_usd:
        raise LiveRefused(f"refused: estimate ${est['estimate_usd_with_margin']} exceeds --max-usd {max_usd}")
    from runtime import narration as N  # noqa: F401
    provider = _make_live_provider()
    samples_out = []
    RO._patch_clock()
    try:
        for sc in RO.load_scenarios(None):
            if scenario_ids and sc["id"] not in scenario_ids:
                continue
            for s in range(samples):
                for run_label, inputs in RO.runs_of(sc):
                    res = RO.play(dict(sc, id=f"{sc['id']}-live{s}"), run_label, inputs, outdir, provider=provider)
                    samples_out += _records(res["transcript"], label, sc["id"], run_label, s)
    finally:
        RO._restore_clock()
    raw = outdir / "live_raw.jsonl"
    raw.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in samples_out))
    build_blind_package(samples_out, outdir / "blind", seed=f"{label}:{len(samples_out)}")
    return raw


def _records(transcript: str, label: str, scenario: str, run: str, sample: int) -> list[dict]:
    out = []
    for line in Path(transcript).read_text().splitlines():
        r = json.loads(line)
        out.append({"source": label, "scenario": scenario, "run": run, "sample": sample, **r})
    return out


# ----------------------------------------------------------------------------- blinding

_ID_PAT = re.compile(r"\b(?:NPC|LOC|ITM|FAC|EVT)-\d+\b")


def _scrub(text: str) -> str:
    return _ID_PAT.sub("someone", text).strip()


def build_blind_package(records: list[dict], outdir: Path, seed: str, excerpt_turns: int = 3) -> dict:
    """records: {source, scenario, run?, sample?, turn, player_input, prose, npc_id?, kind?}. An excerpt is `excerpt_turns`
    consecutive turns of one (source, scenario, run, sample). Writes blinded_samples.jsonl (no source anywhere) and
    SEALED_key.json (id -> source). The shuffle is seeded, so the same inputs always give the same packet."""
    outdir.mkdir(parents=True, exist_ok=True)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        groups[(r["source"], r["scenario"], r.get("run", ""), r.get("sample", 0))].append(r)
    excerpts = []
    for (source, scenario, run, sample), rs in sorted(groups.items()):
        by_turn: dict[int, list[dict]] = defaultdict(list)
        for r in rs:
            by_turn[r["turn"]].append(r)
        turns = sorted(by_turn)
        for i in range(0, len(turns), excerpt_turns):
            chunk = turns[i:i + excerpt_turns]
            body = []
            for t in chunk:
                body.append({"player": by_turn[t][0].get("player_input", ""),
                             "text": "\n\n".join(_scrub(r["prose"]) for r in by_turn[t])})
            excerpts.append({"source": source, "scenario": scenario, "run": run, "sample": sample, "turns": chunk, "body": body})
    rng = random.Random(f"blind:{seed}")
    order = list(range(len(excerpts)))
    rng.shuffle(order)
    key, packet = {}, []
    for n, idx in enumerate(order, 1):
        e = excerpts[idx]
        bid = f"B{n:04d}"
        key[bid] = {k: e[k] for k in ("source", "scenario", "run", "sample", "turns")}
        packet.append({"id": bid, "scenario_hint": "", "excerpt": e["body"]})
    (outdir / "blinded_samples.jsonl").write_text("".join(json.dumps(p, sort_keys=True) + "\n" for p in packet))
    kp = outdir / "SEALED_key.json"
    kp.write_text(json.dumps(key, indent=2, sort_keys=True) + "\n")
    digest = hashlib.sha256(kp.read_bytes()).hexdigest()
    (outdir / "SEALED_key.sha256").write_text(digest + "\n")
    lens: dict[str, list[int]] = defaultdict(list)
    for e in excerpts:
        lens[e["source"]].append(sum(len(b["text"].split()) for b in e["body"]))
    return {"samples": len(packet), "key_sha256": digest,
            "mean_words_by_source": {k: round(sum(v) / len(v), 1) for k, v in sorted(lens.items())},
            "note": "a large length gap between sources lets raters guess the source; equalise or report it"}


# ----------------------------------------------------------------------------- cli

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="(default) assemble prompts and estimate cost; no network")
    ap.add_argument("--live", action="store_true", help="real model calls: also needs --i-have-approval and a key")
    ap.add_argument("--i-have-approval", action="store_true", help="explicit sign-off for paid calls")
    ap.add_argument("--scenarios", default="", help="comma-separated ids (default: all drivable scenarios)")
    ap.add_argument("--samples", type=int, default=1, help="repeats per scenario (cost scales linearly)")
    ap.add_argument("--max-usd", type=float, default=5.0, help="live run refuses if the estimate exceeds this")
    ap.add_argument("--label", default="engine-under-test", help="source label for the sealed key")
    ap.add_argument("--blind", nargs="+", metavar="JSONL", help="build a blinded packet from transcripts; no network")
    ap.add_argument("--reference", help="JSONL of reference passages (record source is forced to 'reference')")
    ap.add_argument("--out", default="eval_live_out")
    a = ap.parse_args(argv)
    out = Path(a.out)
    ids = [s for s in a.scenarios.split(",") if s]

    if a.blind:
        recs = []
        for p in a.blind:
            recs += [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]
        if a.reference:
            recs += [dict(json.loads(x), source="reference") for x in Path(a.reference).read_text().splitlines() if x.strip()]
        print(json.dumps(build_blind_package(recs, out, seed=a.label), indent=2))
        return 0

    ok, why = check_live_authorization(a.live, a.i_have_approval)
    if (a.live or a.i_have_approval) and not ok:
        print(why, file=sys.stderr)
        return REFUSAL_EXIT
    if ok:
        try:
            run_live(ids or None, out, a.label, a.samples, a.max_usd, a.live, a.i_have_approval)
        except LiveRefused as e:
            print(str(e), file=sys.stderr)
            return REFUSAL_EXIT
        return 0
    rep = assemble(ids or None, out, a.samples)
    print(f"DRY RUN (no network). requests per sample: {rep['requests_per_sample']}; "
          f"estimate: ${rep['estimate_usd_one_sample']} per sample, ${rep['estimate_usd_with_margin']} with {a.samples} sample(s) and x{rep['margin']} margin")
    for m, v in rep["by_model"].items():
        print(f"  {m:20s} {v['requests']:5d} requests  ${v['usd']}")
    for c in rep["caveats"]:
        print("  - " + c)
    print(f"report: {out / 'dry_run_report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
