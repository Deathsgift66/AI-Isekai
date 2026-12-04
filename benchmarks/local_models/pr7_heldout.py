"""PR #7's AI reader (runtime/reading.py via Game.ai_interpreter) on the held-out 5W1H bank, against a live
OpenAI-compatible server. Run from the PR #7 worktree:  python3 pr7_heldout.py BASE_URL MODEL OUT.json"""
import json
import sys
import time
from collections import Counter

sys.path.insert(0, ".")
from runtime import llm  # noqa: E402
from runtime.tests import interp_heldout as H  # noqa: E402

base, model, out = sys.argv[1], sys.argv[2], sys.argv[3]


class Timed:
    def __init__(self, inner):
        self.inner, self.calls = inner, []
        self.self_priced = getattr(inner, "self_priced", False)

    def complete(self, req):
        t = time.time()
        try:
            r = self.inner.complete(req)
            self.calls.append({"purpose": req.purpose, "s": round(time.time() - t, 2), "ok": True,
                               "in": r.usage.input_tokens, "out": r.usage.output_tokens, "text": r.text[:400]})
            return r
        except Exception as e:  # noqa: BLE001
            self.calls.append({"purpose": req.purpose, "s": round(time.time() - t, 2), "ok": False, "err": str(e)[:200]})
            raise


rows, score = [], Counter()
for case in H.CASES:
    p = Timed(llm.OpenAIProvider(model, base))

    def before(g, p=p):
        g.ai_interpreter = (p, model)
    t = time.time()
    try:
        r = H.run(case, None, before)
        s = r["score"]
    except Exception as e:  # noqa: BLE001
        r, s = {"error": repr(e)[:300]}, "error"
    score[s] += 1
    reads = [c for c in p.calls if c["purpose"] != "narration"]
    rows.append({"w": case.w, "line": case.line, "score": s, "verdict": r.get("verdict"), "kind": r.get("kind"),
                 "secs": round(time.time() - t, 1), "calls": reads})
    print(f"{s:8} {case.w:12} {case.line}", flush=True)

summary = {"reader": "pr7", "model": model, "score": dict(score),
           "model_calls": sum(len(r["calls"]) for r in rows),
           "failed_calls": sum(1 for r in rows for c in r["calls"] if not c["ok"]),
           "mean_call_s": round(sum(c["s"] for r in rows for c in r["calls"]) / max(1, sum(len(r["calls"]) for r in rows)), 2)}
json.dump({"summary": summary, "rows": rows}, open(out, "w"), indent=1)
print(json.dumps(summary))
