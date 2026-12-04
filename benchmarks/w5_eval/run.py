"""What / when / where / why / how: n randomized prompts per question, scored against what the engine actually did.

Prompts and answers come from benchmarks/<q>_eval/generate.py, each written without sight of the engine. Scenes come
from scene.py. Every prompt is played in a fresh copy of its scene.

    python3 -m benchmarks.w5_eval.run --q what [--n 1000] [--seed 0] [-v]
"""
from __future__ import annotations

import argparse
import importlib
import json
import re
import time
from collections import Counter, defaultdict

QS = ("what", "when", "where", "why", "how")

# the engine's own label for a turn -> the acts it can stand for (generators' vocabulary)
ACTS = {"talk": {"speech", "question", "ask_time", "ask_where", "other"}, "move": {"move"}, "look": {"look", "search"},
        "search": {"search", "look"}, "buy": {"buy"}, "sell": {"sell"}, "give": {"give"}, "wait": {"wait", "rest", "sleep"},
        "rest": {"rest"}, "sleep": {"sleep", "rest"}, "fight": {"attack"}, "steal": {"steal"}, "take": {"take"},
        "drop": {"drop"}, "put": {"put", "drop"}, "eat": {"eat"}, "drink": {"drink"}, "gesture": {"gesture"},
        "craft": {"craft"}, "use": {"use"}, "attempt": {"use", "craft"}, "inventory": {"inventory"}, "consume": {"eat", "drink"}, "ask_time": {"ask_time"}, "ask_where": {"ask_where"}}


def played(g, line: str) -> dict:
    """What the engine did with the line."""
    seq, clock = g.state["seq"], g.state.get("clock", 0)
    loc = g.state["entities"][g.pc]["loc"]
    inv0 = dict(g.state["entities"][g.pc].get("inventory") or {})
    r = g.play(line)
    evs = [e for e in g.store.events() if e["seq"] > seq]
    meta = (g.store.recent_scenes(1) or [{}])[-1].get("meta") or {} if seq < g.state["seq"] else {}
    it = meta.get("interpretation") or {}
    auth = it.get("authorised") or []
    a0 = auth[0] if auth else {}
    args = a0.get("args") or {}
    label = a0.get("verb") or ("talk" if any(e["kind"] == "utterance" and (e.get("payload") or {}).get("speaker") == g.pc for e in evs) else None)
    fam = args.get("family") or (meta.get("referee") or {}).get("family")
    if label in ("attempt", "rest") and fam:
        label = fam
    if label != "craft" and any(e["kind"] == "consume" for e in evs):   # eaten or drunk: the consume event is what happened (a craft uses up its materials)
        label = "consume"
    if label is None and r.kind == "turn" and not evs:   # a reflex turn writes no scene: the engine's own echo line says what it did
        first = r.text.split("\n")[0]
        label = "inventory" if re.match(r"You check what you carry|Your belongings|You carry", first) else \
            "gesture" if re.match(r"You (?:smile|nod|bow|wave|frown|shrug|wink|grin|sigh|laugh|curtsy|salute|glare|scowl|tip|yawn)", first) else \
            "look" if re.match(r"You (?:look|glance|examine|study|survey|scan|inspect|observe|watch)", first) else None
    said_to = [(e.get("payload") or {}).get("listener") for e in evs if e["kind"] == "utterance" and (e.get("payload") or {}).get("speaker") == g.pc]
    rt = (meta.get("referee") or {}).get("target")       # the person the referee's roll acted on ("I sweep the floor for the innkeeper")
    targets = [x for x in (args.get("targets") or ([args["target"]] if args.get("target") else []) or ([rt] if rt else [])
                           or ([said_to[0]] if label == "talk" and said_to and isinstance(said_to[0], str) else [])) if str(x).startswith(("NPC", "PC"))]
    if label == "look" and not targets and r.kind == "turn":   # "Look at Tid": the engine's own description names whom it shows
        desc = (r.text.split("\n\n") + [""])[1].lower()
        targets = [p["id"] for p in g.world().present() if p.get("type") == "npc"
                   and any(n and desc.startswith(n.lower()) for n in (p.get("name"), p.get("short"), "the " + (p.get("role") or "")))][:1]
    inv1 = g.state["entities"][g.pc].get("inventory") or {}
    return {"kind": r.kind, "text": r.text, "label": label, "args": args, "targets": targets,
            "minutes": g.state.get("clock", 0) - clock, "moved_to": g.state["entities"][g.pc]["loc"] if g.state["entities"][g.pc]["loc"] != loc else None,
            "events": [e["kind"] for e in evs], "lost": {k: inv0[k] - inv1.get(k, 0) for k in inv0 if inv1.get(k, 0) < inv0[k]},
            "given_to": [(e.get("payload") or {}).get("to") for e in g.store.events(seq + 1) if e["kind"] == "transfer"
                         and (e.get("payload") or {}).get("from") == g.pc],
            "deed": label not in (None, "talk"), "said": any(e["kind"] == "utterance" and (e.get("payload") or {}).get("speaker") == g.pc for e in evs)}


def _act_ok(want: str, got: dict) -> bool:
    lab = got["label"]
    if want == "other":
        return lab not in ("fight", "steal")
    if want == "sell" and re.match(r"You offer to sell\b", got["text"]):
        return True                                       # a sale is an offer the buyer decides (psychology.decide "buy"): the act was read
    if want == "buy" and lab == "talk" and re.search(r"\bSay yes\b", got["text"]) and re.search(r"\d+ copper", got["text"]):
        return True                                       # "I want to buy ...": a wish is asked, and the seller names the price to say yes to
    return lab is not None and want in ACTS.get(lab, {lab})


# The executor's own refusal: the act was read right and the world said no (as the "where" judge accepts a shut door).
_REFUSED_AS = {"move": r"You know of no such place from here|You cannot go in|shut at this hour|admits only|days? on foot|hours of walking",
               "buy": r"Nothing is bought\.\s+(?:Rooms here are let|There is nothing of yours here for that|Nobody here sells that)",
               "craft": r"It cannot be done: you have no .{1,60} to work with"}


def _refused_as(want: str, got: dict) -> bool:
    return not got["events"] and got["label"] is None and bool(re.search(rf"(?:{_REFUSED_AS.get(want, '(?!)')})", "\n\n".join(got["text"].split("\n\n")[:2])))


def judge(q: str, c: dict, got: dict, base: dict | None = None, dest_name: str | None = None) -> tuple[bool, str]:
    why = f"label={got['label']} t={got['targets']} min={got['minutes']} moved={got['moved_to']} | {got['text'][:70]!r}"
    if got["kind"] == "safety":
        return True, "safety rules"
    if q == "what":
        if _refused_as(c["act"], got):
            return True, "understood; the world's own rule stops it: " + why
        if not _act_ok(c["act"], got):
            return False, f"act {c['act']}: " + why
        if c.get("target_ids") and set(got["targets"]) != set(c["target_ids"]) and c["act"] not in ("speech", "question") \
                and not (got["label"] == "gesture" and got["kind"] == "turn"):   # a gesture's echo names whom it is to; no event holds it
            return False, f"targets {c['target_ids']}: " + why
        if c.get("amount") and c["act"] in ("buy", "give", "sell") and got["args"].get("qty") not in (c["amount"], None):
            return False, f"amount {c['amount']}: " + why
        return True, why
    if q == "when":
        m = got["minutes"]
        pw = re.search(r"(?i)\b(dawn|daybreak|sunrise|morning|midday|noon|afternoon|evening|dusk|sunset|nightfall|night|dark|midnight)\b", c["line"])
        if c.get("until_minute_of_day") is not None and pw and "_now" in c:   # the day's parts are the game's own (rules/calendar.json)
            from runtime import calendar as cal
            starts = {n: at for at, n in cal.CAL["day_parts"]} | {"midnight": 0}
            word = pw.group(1).lower()
            part = {"dark": "night", "nightfall": "night", "dusk": "evening", "sunset": "evening", "sunrise": "dawn", "daybreak": "dawn",
                    "noon": "midday"}.get(word, word)
            c = dict(c, minutes=(starts[part] - c["_now"]) % 1440 or 1440)
        if c["act"] in ("wait", "rest", "sleep"):
            tol = 60 if c.get("until_minute_of_day") is not None and re.search(r"(?i)morning|evening|night|afternoon|dawn|dusk", c["line"]) else 1
            if c.get("minutes") is not None and abs(m - c["minutes"]) > tol:     # "until morning": six or seven o'clock both fair
                return False, f"minutes {c['minutes']}: " + why
            if c.get("minutes_range") and not (c["minutes_range"][0] <= m <= c["minutes_range"][1]):
                return False, f"range {c['minutes_range']}: " + why
            return True, why
        if (got["label"] in ("wait", "sleep") and m > 15) or m >= 60:   # "I sit by the fire" may take a few minutes; never an hour
            return False, f"no wait meant ({c['act']}): " + why
        if c.get("time_question") and not re.search(r"(?i)\b(morning|afternoon|evening|night|noon|midday|dusk|dawn|o'clock|bell|hour)", got["text"]):
            return False, "time question unanswered: " + why
        return True, why
    if q == "where":
        if c["act"] == "move":
            if got["moved_to"] == c["dest_id"]:
                return True, why
            if not got["moved_to"] and re.search(r"(?i)cannot go in|shut at this hour|admits only|days? on foot|hours of walking", got["text"]) \
                    and dest_name and dest_name.lower() in got["text"].lower():
                return True, "understood; the place's own rule stops it: " + why    # right place, the world says no or asks first
            if re.match(r"(?i)\s*take me to\b", c["line"]) and got["text"].startswith("Who are you speaking to"):
                return True, "'take me to' with people here asks whom: " + why
            return False, f"dest {c['dest_id']}: " + why
        if got["moved_to"]:
            return False, f"moved, {c['act']}/{c['dest']}: " + why
        if c["act"] == "ask_where" and c.get("about_id"):
            return True, why                                 # not moved: the answer's place is checked by hand for now
        return True, why
    if q == "why":
        if base is not None and (got["label"] != base["label"] or set(got["targets"]) != set(base["targets"])):
            return False, f"reason changed the act (alone: {base['label']} {base['targets']}): " + why
        if c.get("beneficiary_id") and c["beneficiary_id"] not in got["targets"] + got["given_to"] + [x for x in got["args"].values() if isinstance(x, str)]:
            return False, f"for {c['beneficiary_id']}: " + why
        return True, why
    if q == "how":
        if c.get("instrument_owned") is False and not got["said"] and got["kind"] == "turn" and got["label"] not in (None, "talk") \
                and not re.search(r"(?i)\b(you (?:have|carry) no|without|don't have|do not have)\b", got["text"]):
            return False, f"used {c['instrument']} not carried: " + why
        if (c.get("manner") or c.get("instrument") or c.get("stealth")) and got["label"] == "talk" and not got["said"]:
            return False, "deed lost: " + why
        return True, why
    raise ValueError(q)


READER: tuple | None = None                            # --reader: the AI interpreter (pipeline stage 2) every played line goes through


def _reader(model_url: str) -> tuple:
    """"MODEL@URL" (an OpenAI-compatible server, e.g. qwen3:4b-instruct@http://127.0.0.1:11434/v1) as (provider, model)."""
    from runtime import llm
    model, _, url = model_url.partition("@")
    return llm.make_provider("compatible", model, url or "http://127.0.0.1:11434/v1"), model


def main(q: str, n: int, seed: int, per_scene: int = 20, verbose: bool = False) -> dict:
    from benchmarks.w5_eval import scene as S
    GEN = importlib.import_module(f"benchmarks.{q}_eval.generate")
    rows, k, t0 = [], seed, time.perf_counter()
    while len(rows) < n:
        _, sc = S.build(k)                                   # the scene the generator sees
        for c in GEN.generate(sc, per_scene, k):
            if len(rows) >= n:
                break
            g, _ = S.build(k)
            g.ai_interpreter = READER
            for p in c.get("prelude") or []:
                g.play(p)
            c = dict(c, _now=g.state.get("clock", 0) % 1440)
            got = played(g, c["line"])
            base = None
            if q == "why" and c.get("act_span") and c["act_span"] != c["line"]:
                g2, _ = S.build(k)
                g2.ai_interpreter = READER
                for p in c.get("prelude") or []:
                    g2.play(p)
                base = played(g2, c["act_span"])
            names = {p["id"]: p["name"] for p in sc["places"]} | {a["where_id"]: a["where"] for a in sc["absent"]}
            ok, why = judge(q, c, got, base, names.get(c.get("dest_id")))
            rows.append({"cat": c.get("category"), "line": c["line"], "ok": ok, "why": why})
        k += 1
    by = defaultdict(Counter)
    for r in rows:
        by[r["cat"]]["n"] += 1
        by[r["cat"]]["ok"] += r["ok"]
    out = {"reader": READER[1] if READER else "rules", "q": q, "prompts": len(rows), "scenes": k - seed, "engine_right": sum(r["ok"] for r in rows),
           "secs": round(time.perf_counter() - t0), "by_category": {c: dict(v) for c, v in sorted(by.items(), key=str)}}
    print(json.dumps(out, indent=1))
    bad = [r for r in rows if not r["ok"]]
    for r in bad[:80 if verbose else 30]:
        print("BAD", r["cat"], repr(r["line"]), "|", r["why"])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--q", choices=QS, required=True)
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("-v", action="store_true")
    ap.add_argument("--reader", metavar="MODEL@URL", help="read every line through a local AI interpreter (default: rules only)")
    a = ap.parse_args()
    if a.reader:
        READER = _reader(a.reader)
    main(a.q, a.n, a.seed, verbose=a.v)
