"""Priority 1: the gated model reader on the interpretation bank (runtime/tests/interp_bank.py), through any llm.Provider.

Every case is played through the real turn path (scripted narrator) with `Game.interpreter = interpret.AssistedReader(p)`,
so the gate, the request ledger, the proposal parser, adoption and every fallback are the production ones. Reported:
accuracy by category (and against the rule reader alone, when --baseline), the share of lines that skip the model, JSON
compliance (parsed as sent / repaired / malformed), how often a proposal was adopted or fell back to the rule reading,
provider errors, latency and tokens of the reader's calls.

    python3 -m benchmarks.interp_model_eval                                 # offline: an honest "unclear" stand-in (gate rate, pipeline)
    python3 -m benchmarks.interp_model_eval --provider anthropic            # Haiku (rules/interpret_model.json), needs ANTHROPIC_API_KEY
    python3 -m benchmarks.interp_model_eval --provider ollama --local-model gemma4:12b
    python3 -m benchmarks.interp_model_eval --provider openai-compat --local-url http://127.0.0.1:1234 --local-model qwen3-8b

Live runs spend money or local compute: run them only with the owner's approval (INSTRUCTIONS 9.3). The default
stand-in makes no network call. Options: --cat CAT, --limit N, --baseline, --json OUT, --misses.

    python3 -m benchmarks.interp_model_eval --bank heldout                  # the held-out who/what/when/where/why/how bank

--bank heldout scores runtime/tests/interp_heldout.py (correct / partial / wrong, by W) against the rule reader alone;
there the scripted stand-in answers as a contract-following model would (interp_heldout.ORACLE), not "unclear".
"""
from __future__ import annotations

import argparse
import collections
import json
import statistics
import sys
import time


def provider_from(args):
    from runtime import interpret as IP, llm
    if args.provider == "scripted":
        return llm.ScriptedProvider(IP.scripted_reader())
    if args.provider == "anthropic":
        return llm.AnthropicProvider()
    dialect = "ollama" if args.provider == "ollama" else "openai"
    url = args.local_url or ("http://127.0.0.1:11434" if dialect == "ollama" else "http://127.0.0.1:1234")
    return llm.LocalProvider(url, args.local_model, dialect, args.num_ctx)


class Probe:
    """Wraps the reader: what each gated line asked, what came back, and how long it took. Same interface."""
    name, assist = "model", True

    def __init__(self, inner):
        self.inner, self.calls = inner, []

    def propose(self, text, payload):
        t0 = time.perf_counter()
        body = self.inner.propose(text, payload)
        self.calls.append({"text": text, "why": payload.get("WHY_ASKED"), "error": body.get("error"),
                           "repaired": bool(body.get("repaired")), "ok": body.get("proposal") is not None,
                           "proposal": body.get("proposal"), "ms": round((time.perf_counter() - t0) * 1000, 1),
                           "usage": [(r.usage.input_tokens + r.usage.cache_read_tokens + r.usage.cache_write_tokens,
                                      r.usage.output_tokens, r.latency_ms, r.cost_usd) for r in body.get("responses", [])]})
        return body

    def interpret(self, text, cands, scope=None):
        return self.inner.interpret(text, cands, scope)


RANK = {"wrong": 0, "partial": 1, "correct": 2}


def heldout(args, reader) -> int:
    """The held-out bank: rule reader alone versus rule reader plus the model reader, per line and by W."""
    from runtime.tests import interp_heldout as H
    cases = [c for c in H.CASES if not args.cat or c.w == args.cat][: args.limit]
    rows = []
    for c in cases:
        probe = Probe(reader)
        rows.append((c, H.run(c), H.run(c, probe), probe.calls))
    tally = {k: collections.Counter() for k in ("rule", "model")}
    print(f"held-out bank  provider {args.provider}  model {reader.model}  lines {len(rows)}")
    for w in H.WS:
        sub = [r for r in rows if r[0].w == w]
        if sub:
            b = collections.Counter(r[1]["score"] for r in sub)
            m = collections.Counter(r[2]["score"] for r in sub)
            print(f"  {w:12s} n={len(sub):2d}  rule {b['correct']}/{b['partial']}/{b['wrong']}  rule+model {m['correct']}/{m['partial']}/{m['wrong']}")
            tally["rule"].update(b)
            tally["model"].update(m)
    for k, t in tally.items():
        print(f"  {k:12s} correct {t['correct']}  partial {t['partial']}  wrong {t['wrong']}")
    calls = [k for r in rows for k in r[3]]
    print(f"model asked on {sum(1 for r in rows if r[3])}/{len(rows)} lines; replies parsed {sum(k['ok'] for k in calls)}/{len(calls)}; "
          f"worse than the rules alone on {sum(1 for r in rows if RANK[r[2]['score']] < RANK[r[1]['score']])}")
    if args.misses:
        for c, b, m, _ in rows:
            if m["score"] != "correct":
                print(f"  [{c.w}] rule {b['score']} model {m['score']}: {c.line!r} -> {m['kind']} | {m['text'][:90]}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=("scripted", "anthropic", "ollama", "openai-compat"), default="scripted")
    ap.add_argument("--model", help="the model id sent to Anthropic (default: rules/interpret_model.json)")
    ap.add_argument("--local-url")
    ap.add_argument("--local-model", default="gemma4:12b")
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--cat")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--baseline", action="store_true", help="also play every case with the rule reader alone")
    ap.add_argument("--misses", action="store_true")
    ap.add_argument("--json")
    ap.add_argument("--bank", choices=("main", "heldout"), default="main")
    args = ap.parse_args(argv)

    from runtime import interpret as IP, llm
    if args.bank == "heldout":
        from runtime.tests import interp_heldout as H
        prov = llm.ScriptedProvider(H.oracle_script()) if args.provider == "scripted" else provider_from(args)
        return heldout(args, IP.AssistedReader(prov, args.model))
    from runtime.tests import interp_bank as B
    cases = [c for c in B.CASES if not args.cat or c.cat == args.cat][: args.limit]
    reader = IP.AssistedReader(provider_from(args), args.model)
    adopted: list = []
    real_adopt = IP.adopt

    def watch_adopt(*a, **k):                              # what became of each proposal (benchmark only; the runtime is untouched)
        it = real_adopt(*a, **k)
        adopted.append(not any(n.startswith("model reader") and n.endswith("the rule reading stands") for n in it.notes[-1:]))
        return it
    IP.adopt = watch_adopt
    rows = []
    try:
        for c in cases:
            probe = Probe(reader)
            mark = {}

            def before(g, probe=probe, mark=mark):
                mark["n"], mark["a"] = len(probe.calls), len(adopted)

            def after(g, rid, probe=probe, mark=mark):
                mark["calls"], mark["adopt"] = probe.calls[mark["n"]:], adopted[mark["a"]:]
                mark["invocations"] = g.store.invocations(rid)["interpreter"]
            res = B.run(c, probe, before, after)
            res.update(calls=mark["calls"], adopted=sum(mark["adopt"]), invocations=mark["invocations"])
            if args.baseline:
                res["baseline"] = B.run(c)["verdict"]
            rows.append(res)
    finally:
        IP.adopt = real_adopt

    rep = B.report(rows)
    print(f"provider {args.provider}  model {reader.model}  cases {len(rows)}")
    for cat, (ok, n) in rep.items():
        if n:
            base = f"   rule alone {sum(r['baseline'] == 'correct' for r in rows if r['cat'] == cat)}/{n}" if args.baseline else ""
            print(f"  {cat:8s} {ok:4d}/{n:<4d} {100 * ok / n:6.2f}%{base}")
    tot = sum(v[0] for v in rep.values()), sum(v[1] for v in rep.values())
    print(f"  {'all':8s} {tot[0]:4d}/{tot[1]:<4d} {100 * tot[0] / max(tot[1], 1):6.2f}%")
    calls = [k for r in rows for k in r["calls"]]
    asked = sum(1 for r in rows if r["calls"])
    print(f"model skipped on {len(rows) - asked}/{len(rows)} case lines ({100 * (len(rows) - asked) / max(len(rows), 1):.1f}%); "
          f"asked on {asked} ({dict(collections.Counter(k['why'] for k in calls))})")
    if calls:
        ok = sum(k["ok"] for k in calls)
        print(f"replies: {ok}/{len(calls)} parsed ({sum(k['ok'] and not k['repaired'] for k in calls)} as sent, "
              f"{sum(k['ok'] and k['repaired'] for k in calls)} repaired), "
              f"{sum(1 for k in calls if not k['ok'] and (k['error'] or '').startswith('malformed'))} malformed, "
              f"{sum(1 for k in calls if not k['ok'] and not (k['error'] or '').startswith('malformed'))} provider errors")
        n_ad = sum(r["adopted"] for r in rows)
        print(f"proposals adopted {n_ad}/{ok}; fell back to the rule reading {len(calls) - n_ad}/{len(calls)}")
        lat = [u[2] for k in calls for u in k["usage"]] or [k["ms"] for k in calls]
        print(f"latency ms: mean {statistics.mean(lat):.0f}  p50 {statistics.median(lat):.0f}  max {max(lat):.0f}")
        tin = sum(u[0] for k in calls for u in k["usage"])
        tout = sum(u[1] for k in calls for u in k["usage"])
        usd = sum(u[3] for k in calls for u in k["usage"])
        print(f"tokens in {tin} out {tout}; cost ${usd:.4f} (${usd / max(len(rows), 1):.6f} per case line)")
    if args.baseline:
        flips = [r for r in rows if r["baseline"] != r["verdict"]]
        print(f"verdict changed against the rule reader on {len(flips)} lines")
    if args.misses:
        for r in rows:
            if r["verdict"] != "correct":
                print(f"  [{r['cat']}] {r['verdict']}: {r['line']!r} -> {r['kind']} | {r['text'][:90]}")
    if args.json:
        with open(args.json, "w") as fh:
            json.dump(rows, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
