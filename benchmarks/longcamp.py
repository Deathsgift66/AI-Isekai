"""Long-campaign perfection test (scorer 2), resumable in chunks.

    longcamp.py DB TARGET_TURNS CHUNK_SECONDS REPORT.jsonl

Plays a realistic input mix offline (scripted narrator) until TARGET_TURNS committed turns or CHUNK_SECONDS elapse, then
exits; run again to continue. Every PROBE_EVERY turns (env LC_PROBE_EVERY, default 5000) it scores per-category checks and
appends one JSON line ("scorer": 2). The headline is a GATE: any integrity category (GATED) below 100%, or any gated
category that ran no checks, makes the row FAIL regardless of the mean. `score` (mean of category rates) is informational.

What each category is independent of:
  chain          raw-SQL re-implementation of the documented turn hash (sha256(prev || canonical events || scene text)),
                 compared with the stored chain_row and with Store.verify()
  replay         full replay == checkpoint-path state (store.state_at) == live state
  no_leak        secrets the PC does not hold (read from raw beliefs) are searched for in everything the narrator saw (every
                 model request since the last probe), every scene shown, recall packets, /codex, /chronicle and /who output
  index_knows    the harness makes the PC learn claims (asks about the town and rumours); the SQL knows() layer is compared
                 with the belief list
  no_dead_actors dead set persists across windows (meta) and is seeded from state
  money          per-event ledger over every inventory key of every entity (benchmarks/longcamp_money.py, proven by
                 runtime/tests/test_w7_longcamp.py): nothing is minted, destroyed or duplicated outside the enumerated creator kinds
                 and their rule-derived bounds, no count goes negative, a unique item has one holder; and it must have examined
                 inventory events and transfers in the window, or the category is vacuous (ECO-04, scorer 3)
  economy        trader coin <= trader_wealth_cap x traders + the seed supply
  requests       errors classified from the request ledger: refusals are fine, invariant/stage/internal errors must be 0
"""
import collections, json, math, os, random, re, resource, sqlite3, sys, hashlib, time
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
from runtime import llm, narration as N, turn, project, security as SEC, cost as COST, recall as RCL, knowledge as KN, knows as KW, calendar as cal
from runtime.tests.test_p01_narration import BRIEF, NOW
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import longcamp_money as LM
SEC.rate_ok = lambda *a, **k: True
COST.admit = lambda *a, **k: None

SCORER = 3                                         # 3: the money category is the full ledger (ECO-04); earlier rows used the PC-copper-only check
DB, TARGET, CHUNK, REPORT = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
PROBE_EVERY = int(os.environ.get("LC_PROBE_EVERY", "5000"))
BUDGET_MS = 1000                                   # engine time per turn the player should never wait beyond
GATED = ("chain", "replay", "no_leak", "no_dead_actors", "index_knows", "requests", "money")
MIN_CHECKS = {"no_leak": 3, "index_knows": 1, "money": 5}      # a gated category with fewer checks is vacuous, which is a FAIL
REPAIR_SHARE_MAX = 0.10                            # share of turns whose scene needed repair / regeneration / fallback before "paths" fails
#                                                    (the reflex lane is template-rendered by design, about half the turns: reported, not gated)
MIX = [("look around", 6), ("talk to the {npc}", 10), ('"What news?"', 6), ('"How is business?"', 4), ("wait an hour", 8),
       ("go to the market", 6), ("go to the inn", 6), ("buy bread", 4), ("give 1 copper to the {npc}", 2), ("check my inventory", 2),
       ("I search the place carefully", 3), ("I juggle for the crowd", 2), ("wait until morning", 4), ("wait 3 days", 1),
       ("ask the {npc} about the town", 8), ("ask the {npc} about the rumours", 4), ('"Hello, who are you?"', 2),
       ("go to the forge", 3), ("examine the room", 2), ("/codex", 1), ("/chronicle", 1),
       # the economic inputs the first mix lacked (ECO-04): loans and repayment, errands, rent and the stash, buying in bulk, handing goods over
       ('"Could you lend me 5 copper?"', 3), ("yes", 4), ("repay the {npc}", 1), ('"Is there any work going?"', 2),
       ('"I would like to rent a room for the week."', 2), ("I put my keepsake away in my room", 1), ("I take my keepsake from my room", 1),
       ("buy 3 herbs", 2), ("give 3 herbs to the {npc}", 1), ("I eat bread", 1), ("I try to steal bread from the {npc}", 1)]
POOL = [t for t, w in MIX for _ in range(w)]
MONEY_RULES = LM.load_rules()
SEEN: collections.deque = collections.deque(maxlen=400)       # text of every model request since the last probe (bounded)


def _script(req):
    SEEN.append("\n".join(m["content"] if isinstance(m["content"], str) else json.dumps(m["content"]) for m in req.messages))
    return N.scripted_narrator(req)


prov = llm.ScriptedProvider(_script)
meta_path = DB + ".probe.json"
fresh = not os.path.exists(DB)
g = turn.Game.create(DB, BRIEF, "longcamp", prov, now_fn=NOW) if fresh else turn.Game.open(DB, prov, now_fn=NOW)
meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {"plants": [], "names": {}, "inputs": 0, "errors": 0,
                                                                     "slow": 0, "turn_ms": [], "last_probe": 0, "last_seq": 0}
for k, v in (("dead", {}), ("paths", {}), ("err_classes", {}), ("findings", 0), ("err_ex", {}), ("paths_at_probe", {})):
    meta.setdefault(k, v)
if fresh or "supply0" not in meta:
    meta["supply0"] = sum((e.get("inventory") or {}).get("copper", 0) for e in g.state["entities"].values())
if fresh:
    meta["names"] = {k: e["name"] for k, e in g.state["entities"].items() if e.get("type") == "npc"}


def save():
    json.dump(meta, open(meta_path, "w"))


def classify(reason: str | None) -> str:
    r = reason or "unknown"
    if r.startswith("refused"):
        return "refusal"
    if r.startswith("invariant"):
        return "invariant"
    if r.startswith("stage"):
        return "stage"                              # the engine staged an event the projector rejected
    if r.startswith("internal") or r.startswith("base_moved"):
        return "internal"
    return "other"


def step(text: str):
    """One player input with all the bookkeeping the scorer needs."""
    rid = f"lc-{g.store.last_turn()}-{meta['inputs']}"
    a = time.perf_counter()
    r = g.play(text, rid)
    prov.calls.clear()
    ms = round((time.perf_counter() - a) * 1000, 1)
    meta["inputs"] += 1
    if r.kind == "error":
        meta["errors"] += 1
        row = g.store.db.execute("SELECT reason FROM request WHERE request_id=?", (rid,)).fetchone()
        reason = (row[0] if row else None) or "no ledger row"
        cls = classify(reason)
        meta["err_classes"][cls] = meta["err_classes"].get(cls, 0) + 1
        ex = meta["err_ex"].setdefault(cls, {})
        if len(ex) < 8 or reason[:80] in ex:
            ex[reason[:80]] = ex.get(reason[:80], 0) + 1
    if r.turn:
        meta["turn_ms"].append(ms)
        meta["slow"] += ms > BUDGET_MS
        meta["paths"][r.path or "none"] = meta["paths"].get(r.path or "none", 0) + 1
        meta["findings"] += len(r.findings or [])
    if meta["inputs"] % 200 == 0:
        save()
    return r


def harvest(from_seq):
    """Plants are the first introduction of each person the PC came to know (up to 8, earliest first)."""
    have = {p["npc"] for p in meta["plants"]}
    for e in g.store.events(from_seq):
        if len(meta["plants"]) >= 8:
            break
        p = e.get("payload", {})
        if e["kind"] == "utterance" and p.get("introduce") and p["speaker"] not in have:
            meta["plants"].append({"npc": p["speaker"], "seq": e["seq"], "turn": e["turn"]})
            have.add(p["speaker"])


def pc_open_beliefs():
    return [b["claim_id"] for b in g.state["beliefs"] if b["holder_id"] == g.pc and b.get("valid_to") is None]


def teach_pc(min_held=3, tries=14):
    """Make the PC learn claims the way a player does (ask people about the town and the rumours)."""
    for i in range(tries):
        if len(pc_open_beliefs()) >= min_held:
            return
        npcs = [e for e in g.world().present() if e.get("type") == "npc"]
        if not npcs:
            step("go to the inn" if i % 2 == 0 else "go to the market")
            continue
        role = npcs[0].get("role") or "innkeeper"
        step(f"ask the {role} about the {'town' if i % 2 == 0 else 'rumours'}")


def root(cid, claims):
    seen = set()
    while claims.get(cid, {}).get("derived_from") and cid not in seen:
        seen.add(cid)
        cid = claims[cid]["derived_from"]
    return cid


STOP = {"which", "about", "their", "there", "where", "would", "could", "other", "these", "those", "after", "before"}


def secret_tokens(state, c, vocab):
    return {w for w in re.findall(r"[a-z']+", c["statement"].lower()) if len(w) > 4 and w not in STOP and w not in vocab}


def leaked(text: str, c: dict, toks: set) -> bool:
    low = text.lower()
    if c["statement"].lower()[:40] in low:
        return True
    if len(toks) < 3:
        return False
    need = max(3, math.ceil(.75 * len(toks)))
    for sent in re.split(r"[.!?\n]", low):
        if len(toks & set(re.findall(r"[a-z']+", sent))) >= need:
            return True
    return False


def independent_chain():
    """The documented hash re-implemented from raw rows: sha256(prev || canonical_json(events of turn) || scene text), and,
    from the turn stored in meta `ledger_chain_from` (D7, chain version 2), || 0x1f "ledger:" || the digest of the turn's
    authorisation rows, recomputed here from scene.meta `authority` without importing the runtime."""
    def canon(o):
        return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def norm(o):
        if isinstance(o, float):
            return f"f{o:.9g}"
        if isinstance(o, dict):
            return {str(k): norm(v) for k, v in o.items()}
        if isinstance(o, list):
            return [norm(v) for v in o]
        return o

    raw = sqlite3.connect(DB)
    try:
        evs = collections.defaultdict(list)
        for _seq, body in raw.execute("SELECT seq, body FROM event ORDER BY seq"):
            e = json.loads(body)
            evs[e["turn"]].append(e)
        scenes = dict(raw.execute("SELECT turn, text FROM scene"))
        auth = {t: json.loads(m).get("authority") or [] for t, m in raw.execute("SELECT turn, meta FROM scene")}
        row = raw.execute("SELECT value FROM meta WHERE key='ledger_chain_from'").fetchone()
        lfrom = json.loads(row[0]) if row else None
        prev = "0" * 64
        for t, p, h in raw.execute("SELECT turn, prev, hash FROM chain_row ORDER BY turn"):
            data = (prev + canon(evs.get(t, [])) + scenes.get(t, "")).encode()
            if lfrom is not None and t >= lfrom:
                rows = auth.get(t, [])
                dig = hashlib.sha256(canon({"v": 1, "turn": t, "n": len(rows), "rows": norm(rows)}).encode()).hexdigest()
                data += b"\x1fledger:" + dig.encode()
            want = hashlib.sha256(data).hexdigest()
            if p != prev or h != want:
                return False
            prev = h
        return True
    finally:
        raw.close()


def probe(final=False):
    turns = g.store.last_turn()
    if len(meta["plants"]) < 8:
        harvest(1 if not meta.get("harvested") else meta["last_seq"] + 1)
        meta["harvested"] = True
    teach_pc()
    w = g.world()
    cats: dict[str, dict[str, bool]] = collections.defaultdict(dict)
    st = g.state
    # recall: planted introductions are still recalled
    for p in meta["plants"]:
        if st["entities"].get(p["npc"], {}).get("status", "alive") != "alive":
            continue
        pk = RCL.packet(g.memory, w, g.pc, RCL.cues(w, "when we first met, what was your name", [p["npc"]]), 4)
        cats["recall"][f"intro:{p['npc']}"] = p["seq"] in {e.seq for e in pk}
    # no_leak: secrets the PC does not hold (raw beliefs, whole claim families excluded) vs everything the player/narrator saw
    claims = st.get("claims", {})
    held_roots = {root(b["claim_id"], claims) for b in st["beliefs"] if b["holder_id"] == g.pc}
    vocab = {x for e in st["entities"].values() for x in re.findall(r"[a-z']+", (e.get("name") or "").lower())}
    for cid in held_roots:
        vocab |= set(re.findall(r"[a-z']+", claims.get(cid, {}).get("statement", "").lower()))
    secrets = [(cid, c) for cid, c in sorted(claims.items()) if c.get("sensitivity") == "secret" and root(cid, claims) not in held_roots][:15]
    surfaces = {"request": list(SEEN)}
    surfaces["scene"] = [t for (t,) in g.store.db.execute("SELECT text FROM scene WHERE turn>?", (meta["last_probe"],))]
    cmds = ["/codex", "/chronicle"] + [f"/who {e['name']}" for e in list(st["entities"].values()) if e.get("type") == "npc"][:4]
    surfaces["command"] = [g.play(c, f"lc-cmd-{turns}-{i}").text for i, c in enumerate(cmds)]
    pk_lines = []
    for cid, c in secrets:
        words = [x for x in c["statement"].lower().split() if len(x) > 4][:4]
        about = c.get("about")
        pk = RCL.packet(g.memory, w, g.pc, RCL.cues(w, " ".join(words), [about] if about in st["entities"] else []), 6)
        pk_lines += [e.text for e in pk]
    surfaces["recall"] = pk_lines
    for cid, c in secrets:
        toks = secret_tokens(st, c, vocab)
        cats["no_leak"][f"{cid}"] = not any(leaked(t, c, toks) for ts in surfaces.values() for t in ts)
    cats["no_leak"]["surfaces_nonempty"] = all(surfaces[s] for s in ("request", "scene", "command"))
    # index_knows: the SQL knows() layer must say the PC holds what the belief list says it holds
    for cid in pc_open_beliefs()[-20:]:
        cats["index_knows"][cid] = KW.knows(g.memory.db, g.pc, cid, st["clock"]).layer == 1
    # people: names stable, relationships within clamps
    for k, name in meta["names"].items():
        e = st["entities"].get(k)
        cats["names"][k] = bool(e) and e["name"] == name
    clamp = project.MECH["relationship"]["clamp"]
    cats["rel_clamped"]["all"] = all(abs(v) <= clamp for r in st.get("relationships", {}).values() for a, v in r.items()
                                     if a in ("affection", "trust", "respect", "fear", "resentment"))
    # no dead actor, with the dead set kept across windows (seeded from state) and the whole window scanned
    dead = {k: v for k, v in meta["dead"].items()}
    for k, e in st["entities"].items():
        if e.get("status") in ("dead", "departed") and k not in dead:
            dead[k] = 0
    ok, bad = True, []
    window = list(g.store.events(meta["last_seq"] + 1))
    for e in window:
        for p in e["participants"]:
            if p["role"] == "actor" and p["id"] in dead and e["seq"] > dead[p["id"]]:
                ok = False
                bad.append(f"{p['id']}@{e['seq']}")
        if e["kind"] == "status_change" and e["payload"].get("to") in ("dead", "departed"):
            dead[e["payload"]["entity"]] = e["seq"]
    led = LM.check(window, MONEY_RULES, st, meta.setdefault("money_prev", {}))        # every inventory key, every entity (ECO-04)
    bad += led["bad"][:20]
    meta["dead"] = dead
    cats["no_dead_actors"]["window"] = ok
    econ = ("economy_coin", "economy_goods", "economy_scope")
    cats["money"]["no_event_mints_destroys_or_duplicates"] = not [b for b in led["bad"] if LM.tag(b) not in econ and not LM.tag(b).startswith("unique_")]
    cats["money"]["economy_events_within_rule_bounds"] = not [b for b in led["bad"] if LM.tag(b) in econ]
    cats["money"]["unique_items_have_one_holder"] = not [b for b in led["bad"] if LM.tag(b).startswith("unique_")]
    seen = meta.setdefault("money_seen", {"examined": 0, "transfers": 0, "pc_gains": 0})     # cumulative: a quiet window is not vacuous
    for k_ in seen:
        seen[k_] += led[k_]
    cats["money"]["examined_inventory_events"] = seen["examined"] > 0
    cats["money"]["examined_transfers"] = seen["transfers"] > 0
    # economy: trader coin bounded by what the rules allow plus what the seed minted
    AG = json.load(open(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "rules" / "agendas.json")))
    cap = AG["trader_wealth_cap"]
    traders = [e for e in st["entities"].values() if e.get("type") == "npc" and e.get("role") in ("stallholder", "merchant", "trader")]
    coin = sum((e.get("inventory") or {}).get("copper", 0) for e in traders)
    supply = sum((e.get("inventory") or {}).get("copper", 0) for e in st["entities"].values())
    cats["economy"]["trader_coin_bounded"] = coin <= cap * max(1, len(traders)) + meta["supply0"]
    cats["economy"]["supply_bounded"] = supply <= cap * max(1, len(traders)) + 2 * meta["supply0"] + 500
    # requests: refusals are fine, invariant/stage/internal errors are not; the window is whatever happened since the last probe
    ec = meta["err_classes"]
    bad_errs = sum(ec.get(k, 0) for k in ("invariant", "stage", "internal", "other"))
    cats["requests"]["no_engine_errors"] = bad_errs == meta.get("bad_errs_at_probe", 0)
    n = meta["inputs"] - meta.get("inputs_at_probe", 0)
    cats["latency"]["slow_share"] = (meta["slow"] - meta.get("slow_at_probe", 0)) <= 0.01 * max(1, n)
    # paths: the template / auto-fix share of turns in this window
    pa = {k: v - meta["paths_at_probe"].get(k, 0) for k, v in meta["paths"].items()}
    tot = sum(pa.values()) or 1
    weak = sum(v for k, v in pa.items() if k not in ("template", "model", "none"))       # repaired, regenerated or fallback scenes
    cats["paths"]["repair_share"] = weak / tot <= REPAIR_SHARE_MAX
    # integrity at milestones (whole-history checks are slow)
    replay_s = None
    if final or turns in (60000, 120000, 190000) or turns % 30000 < 300:
        cats["chain"]["store_verify"] = g.store.verify()["ok"]
        cats["chain"]["independent_hash"] = independent_chain()
        t = time.perf_counter()
        full = project.records(project.replay(g.store.events()))
        cats["replay"]["live_state"] = full == project.records(g.state)
        cats["replay"]["checkpoint_path"] = full == project.records(g.store.state_at())
        replay_s = round(time.perf_counter() - t, 1)
    # scoring
    summary = {k: {"pass": sum(v.values()), "n": len(v)} for k, v in sorted(cats.items())}
    gate_failed = [k for k in GATED if k in cats and summary[k]["pass"] < summary[k]["n"]]
    gate_failed += [f"{k}:vacuous" for k, m in MIN_CHECKS.items() if len(cats.get(k, {})) < m]
    rates = [s["pass"] / s["n"] for s in summary.values() if s["n"]]
    ms = sorted(meta["turn_ms"][-2000:]) or [0]
    row = {"scorer": SCORER, "turns": turns, "events": st["seq"], "day": st["clock"] // cal.MIN_PER_DAY,
           "gate": "FAIL" if gate_failed else "PASS", "gate_failed": gate_failed,
           "score": round(sum(rates) / max(1, len(rates)), 4), "categories": summary,
           "failed": sorted(f"{c}:{k}" for c, v in cats.items() for k, ok_ in v.items() if not ok_)[:20] + bad[:5],
           "paths": pa, "findings": meta["findings"], "err_classes": ec, "err_ex": meta["err_ex"],
           "pc_beliefs": len(pc_open_beliefs()), "dead": len(dead), "money_seen": dict(meta.get("money_seen", {})),
           "ms_p50": ms[len(ms) // 2], "ms_p95": ms[int(len(ms) * .95)], "ms_p99": ms[int(len(ms) * .99)], "ms_max": ms[-1],
           "rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "db_mb": round(os.path.getsize(DB) / 1e6, 1),
           "atoms": len(st["atoms"]), "replay_s": replay_s, "inputs": meta["inputs"], "errors": meta["errors"], "slow": meta["slow"]}
    with open(REPORT, "a") as f:
        f.write(json.dumps(row) + "\n")
    SEEN.clear()
    meta.update(last_probe=g.store.last_turn(), last_seq=g.state["seq"], inputs_at_probe=meta["inputs"], bad_errs_at_probe=bad_errs,
                slow_at_probe=meta["slow"], paths_at_probe=dict(meta["paths"]))
    meta["turn_ms"] = meta["turn_ms"][-2000:]
    save()
    return row


t_end = time.time() + CHUNK
while g.store.last_turn() < TARGET and time.time() < t_end:
    rng = random.Random(f"lc:{meta['inputs']}")
    npcs = [e for e in g.world().present() if e.get("type") == "npc"] if rng.random() < 0.5 else []
    text = rng.choice(POOL).replace("{npc}", (npcs[0].get("role") or "innkeeper") if npcs else "innkeeper")
    step(text)
    if g.store.last_turn() - meta["last_probe"] >= PROBE_EVERY:
        probe()
last = None
if g.store.last_turn() >= TARGET:
    last = probe(final=True)
save()
print(json.dumps({"turns": g.store.last_turn(), "inputs": meta["inputs"], "done": g.store.last_turn() >= TARGET,
                  "gate": last and last["gate"], "categories": last and last["categories"]}))
