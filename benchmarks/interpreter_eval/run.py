"""Interpreter eval (pipeline stage 2, docs/proposals/pipeline_v1.md section 8.8): replay the cases in cases.json against one
model and score each reading. Real calls only; nothing is estimated.

    python3 -m benchmarks.interpreter_eval.run MODEL [--base-url http://localhost:11434/v1]

A reading is right when: the reply is valid; the engine line is speech (has quotes) exactly when the case is speech; the
target role is aimed at; every absent person's word stays in the line; the engine line matches line_re; and the guards in
reading.engine_line accept it (no invented sums, no deed put in someone's mouth)."""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from pathlib import Path

from runtime import llm, reading as RD

CASES = json.loads((Path(__file__).with_name("cases.json")).read_text())


def judge(case: dict, rd, w) -> tuple[bool, str]:
    """(right, why) for one reading."""
    if rd is None:
        return False, "no valid reading"
    line = RD.engine_line(rd, case["line"])
    if line is None:
        return bool(case.get("ok_if_rejected")), "rejected by the engine-line guards (the rules read the typed line)"
    speech = bool(re.search(r"[\"\u201c]", line) or re.search(r"(?i)\b(?:say|says|ask|asks|tell|tells|shout|yell)\b[^']*'[^']{2,}'", line)
                  or re.match(r"(?i)\s*i\s+(?:ask|tell|say|greet|thank)\b", line))
    kind = case.get("kind", "any")
    if kind == "speech" and not speech:
        return False, f"wanted words, got a deed: {line!r}"
    if kind == "deed" and speech:
        return False, f"wanted a deed, got words: {line!r}"
    want = case.get("target")
    if want:
        roles = {p["id"]: p.get("role") for p in w.present()}
        hit = any(roles.get(t) == want for t in rd.targets + ([rd.addressee] if rd.addressee else [])) or want in line.lower()
        if not hit:
            return False, f"not aimed at the {want}: {line!r} targets={rd.targets}"
    for word in case.get("absent", []):
        if word not in line.lower():
            return False, f"swapped the absent {word}: {line!r}"
    if case.get("line_re") and not re.search(case["line_re"], line, re.I):
        return False, f"line does not match {case['line_re']!r}: {line!r}"
    return True, line


def run(provider, model: str, cases=None, verbose: bool = True) -> dict:
    from runtime import security, turn
    from runtime.tests.test_survival_switch import make
    security.SR["turns_per_minute"] = 10 ** 9
    turn.CONFIRM_RISKY_DEFAULT = False
    rows = []
    for case in cases or CASES["cases"]:
        g = make(CASES["seed"])
        for pre in case.get("prelude", []):
            g.play(pre)
        w = g.world()
        t0 = time.perf_counter()
        rd, resp = RD.read(w, case["line"], provider, model, "", g.scope(w), RD.recent_turns(g.store, 2))
        dt = time.perf_counter() - t0
        ok, why = judge(case, rd, w)
        rows.append({"line": case["line"], "ok": ok, "why": why, "secs": round(dt, 2),
                     "valid": rd is not None, "prompt": (resp.usage.input_tokens + resp.usage.cache_read_tokens) if resp else 0})
        if verbose:
            print(f"{'OK ' if ok else 'BAD'} {case['line']!r:58} {why[:110]}  ({dt:.1f}s)", flush=True)
    n = len(rows)
    out = {"model": model, "cases": n, "right": sum(r["ok"] for r in rows), "valid": sum(r["valid"] for r in rows),
           "mean_secs": round(statistics.mean(r["secs"] for r in rows), 2) if rows else 0,
           "mean_prompt_tokens": round(statistics.mean(r["prompt"] for r in rows)) if rows else 0}
    if verbose:
        print(json.dumps(out))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--base-url", default="http://localhost:11434/v1")
    a = ap.parse_args()
    run(llm.OpenAIProvider(a.model, base_url=a.base_url, api_key=""), a.model)
