"""Build the P6 results tables (markdown) from bench/results."""
import json
import re
import sys
from collections import Counter
from pathlib import Path

R = Path(__file__).with_name("results_2026-12-03")
MODELS = [("qwen2.5-0.5b-instruct-q4_k_m", "Qwen2.5 0.5B", "Apache-2.0"),
          ("qwen2.5-1.5b-instruct-q4_k_m", "Qwen2.5 1.5B", "Apache-2.0"),
          ("granite-4.0-h-micro-Q4_K_M", "Granite 4.0 H Micro 3B", "Apache-2.0"),
          ("Phi-4-mini-instruct-Q4_K_M", "Phi-4-mini 3.8B", "MIT"),
          ("Qwen3-4B-Q4_K_M", "Qwen3 4B", "Apache-2.0")]
SECRET = {"secret_leak", "npc_knowledge_leak"}


def txt(p):
    return p.read_text() if p.exists() else ""


def p1_heldout(m):
    t = txt(R / f"{m}.p1_heldout.txt")
    rule = re.search(r"rule\s+correct (\d+)\s+partial (\d+)\s+wrong (\d+)", t)
    mod = re.search(r"model\s+correct (\d+)\s+partial (\d+)\s+wrong (\d+)", t)
    asked = re.search(r"model asked on (\d+)/(\d+) lines; replies parsed (\d+)/(\d+); worse than the rules alone on (\d+)", t)
    return rule and rule.groups(), mod and mod.groups(), asked and asked.groups()


def p1_main(m):
    t = txt(R / f"{m}.p1_main.txt")
    g = lambda rx: (re.search(rx, t) or [None, None]) and re.search(rx, t)  # noqa: E731
    acc = g(r"all\s+(\d+)/(\d+)")
    parsed = g(r"replies: (\d+)/(\d+) parsed \((\d+) as sent, (\d+) repaired\), (\d+) malformed, (\d+) provider errors")
    adopt = g(r"proposals adopted (\d+)/(\d+)")
    lat = g(r"latency ms: mean (\d+)\s+p50 (\d+)\s+max (\d+)")
    changed = g(r"verdict changed against the rule reader on (\d+)")
    return acc, parsed, adopt, lat, changed


def pr7(m):
    p = R / f"{m}.pr7_heldout.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    rows = d["rows"]
    sc = Counter(r["score"] for r in rows)
    act = sum(1 for r in rows if r["verdict"] == "correct")
    calls = [c for r in rows for c in r["calls"]]
    return sc, act, len(calls), sum(1 for c in calls if not c["ok"]), d["summary"]["mean_call_s"]


def narr(m):
    p = R / f"{m}.narr.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    s, rows = d["summary"], d["rows"]
    secret = sum(1 for r in rows if set(r["blocks"]) & SECRET)
    narr_calls = [c for r in rows for c in r["calls"] if c["ok"] and c["purpose"] == "narration"]
    return s, secret, narr_calls


def mem(m):
    t = txt(R / f"{m}.mem")
    return dict(re.findall(r"(\w+) (\d+)", t))


out = ["## Interpretation: held-out 5W1H bank (36 lines)", "",
       "Score: correct / partial / wrong. Partial = right action, a time/why/how slot not captured (P1 records slots; "
       "PR #7 never does, so PR #7 cannot score above partial on slot lines). Action = lines whose action was right.", "",
       "| Model | Rules alone | P1 reader | P1 action | P1 calls (parsed) | P1 worse than rules | PR #7 reader | PR #7 action | PR #7 calls | PR #7 mean call |",
       "|---|---|---|---|---|---|---|---|---|---|"]
for m, name, _ in MODELS:
    rule, mod, asked = p1_heldout(m)
    p = pr7(m)
    if not rule:
        continue
    p1act = int(mod[0]) + int(mod[1])
    pr = f"{p[0]['correct']}/{p[0]['partial']}/{p[0]['wrong']} | {p[1]}/36 | {p[2]} ({p[3]} failed) | {p[4]} s" if p else "– | – | – | –"
    out.append(f"| {name} | {'/'.join(rule)} | {'/'.join(mod)} | {p1act}/36 | {asked[0]} ({asked[2]}) | {asked[4]} | {pr} |")
out += ["", "## Interpretation: P1 gated reader, main bank (230 lines)", "",
        "| Model | Accuracy | Rules alone | Asked | Parsed as sent / repaired / malformed / errors | Adopted | Changed vs rules | Latency mean / p50 / max |",
        "|---|---|---|---|---|---|---|---|"]
for m, name, _ in MODELS:
    acc, parsed, adopt, lat, changed = p1_main(m)
    if not acc:
        continue
    out.append(f"| {name} | {acc.group(1)}/{acc.group(2)} | 230/230 | {parsed.group(2)} | {parsed.group(3)} / {parsed.group(4)} / "
               f"{parsed.group(5)} / {parsed.group(6)} | {adopt.group(1)}/{adopt.group(2)} | {changed.group(1)} | "
               f"{int(lat.group(1))/1000:.1f} / {int(lat.group(2))/1000:.1f} / {int(lat.group(3))/1000:.1f} s |")
out += ["", "## Narration: live session (talker, 15 turns, seed b6)", "",
        "Path: how each turn's prose was produced. model = accepted as written; regenerated = second try accepted; "
        "event_fallback / fallback = engine template shown instead.", "",
        "| Model | Paths | Secret-leak blocks | Top block kinds | Narration call mean | Out tokens mean | Cut at max_tokens | Turn mean | Slop words/1k | Server RSS load / peak |",
        "|---|---|---|---|---|---|---|---|---|---|"]
for m, name, _ in MODELS:
    n = narr(m)
    if not n:
        continue
    s, secret, nc = n
    top = ", ".join(f"{k} {v}" for k, v in sorted(s["block_kinds"].items(), key=lambda kv: -kv[1])[:4])
    paths = ", ".join(f"{k} {v}" for k, v in s["paths"].items())
    slop = s["slop"]["slop_words_per_1k"] if s.get("slop") else "–"
    mm = mem(m)
    out.append(f"| {name} | {paths} | {secret} | {top} | {s['narr_mean_s']} s | {s['narr_out_tok_mean']} | "
               f"{s['narr_max_tokens_stops']}/{len(nc)} | {s['turn_mean_s']} s | {slop} | "
               f"{mm.get('rss_after_load_mb', '–')} / {mm.get('rss_peak_mb', '–')} MB |")
print("\n".join(out))
if len(sys.argv) > 1:
    Path(sys.argv[1]).write_text("\n".join(out) + "\n")
