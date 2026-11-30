"""Phase 50 (scene craft) before/after measurements, offline, no model call: scripted narrator over a seeded soak.

    python3 -m benchmarks.scenecraft_measure                 # every piece, on vs off, 3 seeds x 100 turns
    python3 -m benchmarks.scenecraft_measure establishing    # one piece

For each piece the same inputs are played twice (the piece's switch off, then on) and compared on: prompt tokens per
narration call (split by prompt block), the piece's own counts, repeated-wording rate, the template-fallback rate and a
digest of the event log (canon must be identical). Token counts use llm.estimate_tokens (about four characters a token,
the method the efficiency tests use), so they are estimates, not billed tokens.
"""
from __future__ import annotations

import collections
import re
import sys

from runtime import llm, narration as N
from runtime.tests.scenecraft_util import event_digest, new_game, scenes, soak, switches

SEEDS = ("alpha", "beta", "gamma")
PIECES = ("establishing", "bridge", "ending", "one_action", "rhythm", "style_bible", "look")
ALL = PIECES + ("all",)


def _blocks(provider) -> list[tuple[int, int, int, int]]:
    out = []
    for r in provider.calls:
        if r.purpose != "narration":
            continue
        s = [llm.estimate_tokens(b.text) for b in r.system]
        out.append((s[0], s[1] if len(s) > 1 else 0, s[2] if len(s) > 2 else 0, llm.estimate_tokens(r.messages[-1]["content"]),
                    re.search(r'"kind":\s*"arrive"', r.messages[-1]["content"]) is not None))
    return out


def run(seed: str, n: int, **sw):
    prov = llm.ScriptedProvider(N.scripted_narrator)
    import itertools
    import random
    import time
    from runtime.tests.scenecraft_util import fast_clock
    from runtime.tests.test_life_soak import line
    rng = random.Random(f"life:{seed}")
    with fast_clock(), switches(**sw):
        g = new_game(seed, provider=prov)
        for i in range(n):
            r = g.play(line(g, rng, i))
            if r.kind == "confirm":
                g.play("yes")
    return g, prov


_NORM = re.compile(r"\b[A-Z][\w']*(?: [A-Z][\w']*)*\b")


def _stem(sentence: str) -> str:
    return _NORM.sub("X", sentence).lower()


def measure(n: int = 100, seeds=SEEDS, **sw) -> dict:
    res = collections.Counter()
    blocks = []
    arrivals: list[list[str]] = []
    spreads: list[float] = []
    digests = []
    for seed in seeds:
        g, prov = run(seed, n, **sw)
        blocks += _blocks(prov)
        digests.append(event_digest(g))
        seq = []
        runlen = 0
        last = None
        tg = []
        for _t, text, m in scenes(g):
            if m.get("kind") == "seed":
                continue
            res["scenes"] += 1
            if m.get("lane") not in (None, "reflex"):
                res["model_scenes"] += 1
                res["fallback"] += m.get("path") == "template"
            if m.get("lane") == "express" and m.get("word_target") and (m.get("pace") or {}).get("mode") != "compress":
                tg.append(m["word_target"])
            if (m.get("scenecraft") or {}).get("rhythm"):
                res["rhythm_jitters"] += 1
            if m.get("verb") == "move" and (m.get("contract") or {}).get("beats", [{}])[0].get("kind") == "arrive":
                res["move_scenes"] += 1
                sc = (m.get("scenecraft") or {}).get("estab")
                res["with_establishing"] += bool(sc)
                if sc:
                    res["form_" + sc["form"]] += 1
                body = text.split("\n\n", 1)[-1]
                seq.append(_stem(re.split(r"(?<=[.!?])\s+", body)[0]))
            if (m.get("scenecraft") or {}).get("estab", {}).get("form") == "wake":
                res["wake"] += 1
            et = (m.get("scenecraft") or {}).get("end_type")
            if et:
                res["end_" + et] += 1
                runlen = runlen + 1 if et == last else 1
                last = et
                res["end_type_max_run"] = max(res["end_type_max_run"], runlen)
            for k in ("lint", "capped"):
                if (m.get("scenecraft") or {}).get(k):
                    res["beats_" + k] += m["scenecraft"][k]
            if any(f.get("kind") == "two_actions" for f in m.get("findings", [])):
                res["output_splits"] += 1
            if (m.get("scenecraft") or {}).get("end_rule"):
                res["end_rule_fired"] += 1
            if (m.get("scenecraft") or {}).get("bridge"):
                res["skip_bridges"] += 1
            if (m.get("scenecraft") or {}).get("skip"):
                res["skips"] += 1
        arrivals.append(seq)
        best = cur = 1
        for a, b in zip(tg, tg[1:]):
            cur = cur + 1 if abs(b - a) / max(a, 1) < 0.15 else 1
            best = max(best, cur)
        res["target_longest_run_no_compress"] = max(res["target_longest_run_no_compress"], best)
        import statistics
        spreads.append(statistics.pstdev(tg) / statistics.mean(tg) if len(tg) > 1 else 0)
    rep = tot = 0
    for seq in arrivals:
        for i, s in enumerate(seq):
            tot += 1
            rep += s in seq[max(0, i - 3):i]
    calls = len(blocks) or 1
    out = dict(res)
    out["narration_calls"] = len(blocks)
    out["target_spread_cv_no_compress"] = round(sum(spreads) / len(spreads), 3)
    for k, name in enumerate(("static", "campaign", "scene", "user")):
        out["tok_" + name] = round(sum(b[k] for b in blocks) / calls, 1)
    out["tok_total"] = round(sum(sum(b[:4]) for b in blocks) / calls, 1)
    arr = [b for b in blocks if b[4]]
    out["arrival_calls"] = len(arr)
    out["tok_total_on_arrival_calls"] = round(sum(sum(b[:4]) for b in arr) / len(arr), 1) if arr else 0
    out["repeat_rate_first_sentence"] = round(rep / tot, 3) if tot else 0.0
    out["fallback_rate"] = round(res["fallback"] / res["model_scenes"], 4) if res["model_scenes"] else 0.0
    out["digest"] = digests
    return out


def compare(piece: str, n: int = 100) -> None:
    from runtime import scenecraft as SC
    if piece == "ending":                       # off = types still recorded, the run rule disabled
        keep = SC.CFG["ending"]["max_run"]
        SC.CFG["ending"]["max_run"] = 10 ** 6
        off = measure(n)
        SC.CFG["ending"]["max_run"] = keep
        on = measure(n)
    elif piece == "all":
        off = measure(n, **{k: False for k in PIECES if k != "all"})
        on = measure(n, **{k: True for k in PIECES if k != "all"})
    else:
        off = measure(n, **{piece: False})
        on = measure(n, **{piece: True})
    keys = sorted(set(off) | set(on) - {"digest"})
    print(f"== {piece}: 3 seeds x {n} turns, scripted narrator")
    print(f"{'metric':32}{'off':>14}{'on':>14}")
    for k in keys:
        if k == "digest":
            continue
        print(f"{k:32}{str(off.get(k, 0)):>14}{str(on.get(k, 0)):>14}")
    print(f"{'event log identical':32}{str(off['digest'] == on['digest']):>28}")


if __name__ == "__main__":
    for p in (sys.argv[1:] or ALL):
        compare(p)
