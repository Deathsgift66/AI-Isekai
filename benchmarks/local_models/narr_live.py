"""Live narration on a local model: scripted players (benchmarks/quality/players.py) through the real turn path, with
LocalProvider (openai dialect) as the narrator. Records per turn: narration path (model / regenerated / fallback / template),
block findings (P4 integrity and the rest), prompt-screen count (P3), post-hoc leak hits, latency and tokens per call, and
the slop score over the model's prose. Run from the session-branch checkout:
    python3 narr_live.py BASE_URL LABEL STYLE TURNS SEED OUT.json"""
import json
import sys
import time
from collections import Counter

sys.path.insert(0, ".")
from benchmarks.quality import players as PL, session as SE, slop as SL  # noqa: E402
from runtime import llm, seed as S  # noqa: E402
from runtime.turn import Game  # noqa: E402

base, label, style, turns, seed, out = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5], sys.argv[6]


class Timed:
    def __init__(self, inner):
        self.inner, self.calls = inner, []
        self.live = True

    def __getattr__(self, k):
        return getattr(self.inner, k)

    def complete(self, req):
        t = time.time()
        try:
            r = self.inner.complete(req)
            self.calls.append({"purpose": req.purpose, "s": round(time.time() - t, 2), "ok": True, "stop": r.stop_reason,
                               "in": r.usage.input_tokens, "out": r.usage.output_tokens})
            return r
        except Exception as e:  # noqa: BLE001
            self.calls.append({"purpose": req.purpose, "s": round(time.time() - t, 2), "ok": False, "err": str(e)[:200]})
            raise


p = Timed(llm.LocalProvider(base, label, "openai", 8192))
SE.patch_clock()
SE._OFFSET[0] = 0.0
import tempfile  # noqa: E402
d = tempfile.mkdtemp(prefix="narr_")
g = Game.create(f"{d}/c.db", S.load_brief(SE.REPO / SE.BRIEF), seed, p)
player = PL.make_player(style, seed)
rows, paths, kinds = [], Counter(), Counter()
last, model_text = "", []
for i in range(turns):
    v = SE._view(g)
    v.last_text = last
    text, tag, novel = player.next(v)
    SE._OFFSET[0] += 30
    n0, t0 = len(p.calls), time.time()
    try:
        res = g.play(text)
        if res.kind == "confirm":
            SE._OFFSET[0] += 30
            res = g.play("yes")
        err = None
    except Exception as e:  # noqa: BLE001
        res, err = None, repr(e)[:300]
    sc = g.store.recent_scenes(1)[-1]
    m = sc.get("meta") or {}
    path = str(m.get("path")) if err is None else "error"
    paths[path] += 1
    blocks = sorted({f.get("kind") for f in (m.get("findings") or []) if isinstance(f, dict) and f.get("severity") == "block"})
    for k in blocks:
        kinds[k] += 1
    body = getattr(res, "text", "") or ""
    if path in ("model", "regenerated"):
        model_text.append(body)
    leak = any("leak" in (k or "") or "secret" in (k or "") for k in blocks)   # the validator's own leak findings
    rows.append({"i": i, "line": text, "path": path, "blocks": blocks, "err": err, "secs": round(time.time() - t0, 1),
                 "calls": p.calls[n0:], "leak": bool(leak) if not isinstance(leak, str) else leak,
                 "screened": (m.get("contract") or {}).get("screened") if isinstance(m.get("contract"), dict) else None,
                 "text": body[:600]})
    last = body
    print(f"{i:3} {path:12} {rows[-1]['secs']:6}s {','.join(blocks)[:60]:60} {text[:50]}", flush=True)
SE.restore_clock()
calls = [c for r in rows for c in r["calls"]]
narr = [c for c in calls if c["ok"] and c["purpose"] == "narration"]
summary = {"model": label, "style": style, "turns": turns, "paths": dict(paths), "block_kinds": dict(kinds),
           "errors": sum(1 for r in rows if r["err"]), "leak_turns": sum(1 for r in rows if r["leak"] is True),
           "calls": len(calls), "failed_calls": sum(1 for c in calls if not c["ok"]),
           "by_purpose": dict(Counter(c["purpose"] for c in calls)),
           "narr_mean_s": round(sum(c["s"] for c in narr) / max(1, len(narr)), 1),
           "narr_out_tok_mean": round(sum(c["out"] for c in narr) / max(1, len(narr)), 1),
           "narr_max_tokens_stops": sum(1 for c in narr if c["stop"] == "max_tokens"),
           "turn_mean_s": round(sum(r["secs"] for r in rows) / max(1, len(rows)), 1),
           "slop": SL.score("\n".join(model_text), SL.game_words()) if model_text else None}
json.dump({"summary": summary, "rows": rows}, open(out, "w"), indent=1)
print(json.dumps(summary)[:1500])
