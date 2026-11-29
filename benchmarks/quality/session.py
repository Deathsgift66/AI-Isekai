"""Drive one scripted-player session against the real engine and return a plain-JSON `Session` record.

The record is everything the metrics read (`metrics.py` never imports the runtime), so metrics are unit-tested on crafted
sessions and replayed on saved JSON. Offline only: the narrator is `narration.scripted_narrator` behind `llm.ScriptedProvider`,
no key and no network. The harness patches `time.time` inside its own process (as `benchmarks/narration_eval/run_offline.py`
does) so the 12-turns-a-minute limiter does not stop a scripted run; no runtime file changes.

Session record
    {"seed", "style", "narrator": "scripted-offline", "pc", "commit_note",
     "entities": {id: {"name","short","role","kind"}},          # for name normalisation and speaker labels
     "turns": [turn, ...]}
turn
    {"i", "input", "tag", "novel", "result": turn|clarify|confirm-resolved|error, "path", "lane", "scene_type", "verb", "family",
     "day0", "day1", "clock0", "clock1", "refused": bool, "beats": [kinds], "confirmed": bool,
     "segments": [{"kind": "narration"|"speech", "speaker": id|None, "text"}],      # narrator prose only, never the PC's own words
     "events": [{"seq","kind","code","causes","t_start","loc","participants":[[id,role]],"summary"}],
     "memory": {"speaker": [lines], "narrator": [lines]}}
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmarks.quality import players as PL  # noqa: E402

BRIEF = "runtime/tests/fixtures/brief_example.yaml"
_REAL_TIME = time.time
_OFFSET = [0.0]


def patch_clock() -> None:
    time.time = lambda: _REAL_TIME() + _OFFSET[0]


def restore_clock() -> None:
    time.time = _REAL_TIME


def _view(game) -> PL.View:
    import json
    st = game.state
    ents = st["entities"]
    pc = ents[game.pc]
    here = ents[pc["loc"]]
    settle = here if here.get("kind") in PL.SETTLEMENT_KINDS else ents.get(here.get("parent"), here)
    sellers = {r: g for r, g in _economy()["role_sells"].items() if g}
    present = [{"id": e["id"], "role": e.get("role", ""), "name": e["name"]} for e in ents.values()
               if e.get("type") == "npc" and e.get("loc") == pc["loc"] and e.get("status", "alive") == "alive"]
    places = [{"id": e["id"], "name": e["name"], "kind": e.get("kind"), "hours": e.get("hours", "always"), "access": e.get("access", "public")}
              for e in ents.values() if e.get("type") == "loc" and e.get("parent") == settle["id"] and e["id"] != pc["loc"]
              and e.get("kind") not in PL.SETTLEMENT_KINDS and e.get("status", "active") == "active"]
    settlements = [{"id": e["id"], "name": e["name"]} for e in ents.values()
                   if e.get("type") == "loc" and e.get("kind") in PL.SETTLEMENT_KINDS and e["id"] != settle["id"]]
    inv = pc.get("inventory") or {}
    goods = {k: q for k, q in inv.items() if not k.startswith("ITM-") and isinstance(q, int) and q > 0}
    items = [{"id": k, "name": ents.get(k, {}).get("name", "")} for k, q in sorted(inv.items())
             if k.startswith("ITM-") and q and ents.get(k, {}).get("name")]
    return PL.View(clock=st["clock"], place_id=pc["loc"], place_name=here["name"], place_kind=here.get("kind", ""),
                   present=present, places=places, settlements=settlements, sellers=sellers,
                   copper=int(inv.get("copper", 0)), goods=goods, items=items, prices=dict(_economy()["prices_copper"]))


_ECON: dict = {}


def _economy() -> dict:
    import json
    if not _ECON:
        _ECON.update(json.loads((REPO / "rules" / "economy.json").read_text()))
    return _ECON


def _event_row(e: dict) -> dict:
    return {"seq": e["seq"], "kind": e["kind"], "code": e.get("code"), "causes": list(e.get("causes") or []),
            "t_start": e.get("t_start"), "loc": e.get("location_id") or e.get("loc"),
            "participants": [[p["id"], p["role"]] for p in (e.get("participants") or [])], "summary": e.get("summary", ""),
            **({"payload": {k: e["payload"][k] for k in ("skill", "delta", "rank", "source") if k in e["payload"]}}
               if e["kind"] == "progress" and e.get("payload") else {}),
            **({"pl": _outcome_payload(e)} if e["kind"] in OUTCOME_PAYLOAD else {})}


# What the outcome metrics (benchmarks/quality/outcomes.py) read of an event's payload: the ids that let a later event be
# traced back to it, and the few fields that type it. Additive: the gameplay-quality metrics never read `pl`.
OUTCOME_PAYLOAD = {
    "roll": ("band", "check", "mods"), "claim": ("id", "kind", "about", "sensitivity", "statement", "feature"), "learn": ("entity", "claim_id", "route"),
    "tell": ("claim_id", "speaker", "listener"), "rumor": ("claim_id", "place"), "make": ("entity", "item", "itype", "qty"),
    "create_entity": ("entity",), "promise": ("id", "holder", "counterparty", "wording", "due_t"), "fulfil": ("item_id",),
    "break_promise": ("item_id",), "transfer": ("itype", "item", "qty", "from", "to", "for"), "consume": ("entity", "itype", "qty"),
    "discover": ("entity", "itype", "qty", "at"), "relate": ("a", "b", "axis", "delta"), "move": ("entity", "from", "to", "mode"),
    "damage": ("entity", "amount"), "condition": ("entity", "cid", "status", "kind"), "heal": ("entity", "amount"),
}


def _outcome_payload(e: dict) -> dict:
    p = e.get("payload") or {}
    out = {k: p[k] for k in OUTCOME_PAYLOAD[e["kind"]] if k in p}
    if e["kind"] == "create_entity":
        ent = p.get("entity") or {}
        out["entity"] = {k: ent[k] for k in ("id", "type", "name", "kind", "made_by", "owner", "quality", "loc", "tool") if k in ent}
    return out


def _events_since(game, seq0: int) -> list[dict]:
    """The turn's events: bodies (participants, causes) from the store, each event's own canon code from the projected state."""
    codes = {e["seq"]: e.get("code") for e in game.state["events"][seq0 + 1:]}
    rows = []
    for e in game.store.events(seq0 + 1):
        r = _event_row(e)
        r["code"] = r["code"] or codes.get(e["seq"])
        if e["kind"] == "condition" and "pl" in r:      # the injury's own fact, which a later roll's modifier cites (outcome metrics)
            from runtime.project import _open_atom
            for c in e.get("changes") or []:
                a = _open_atom(game.state, c["entity"], c["path"])
                if a and c["path"].startswith("conditions."):
                    r["pl"]["atom"] = a["code"]
        rows.append(r)
    return rows


def _memory(game) -> dict:
    cm = game.store.get_meta("last_contract")
    if not cm:
        return {"turn": None, "speaker": [], "narrator": []}
    c = cm["contract"]
    spk = []
    for b in c.get("beats", []):
        sp = b.get("speech") or {}
        spk += [str(x) for x in (sp.get("remembers") or [])]
    return {"turn": cm["turn"], "speaker": spk, "narrator": [str(x) for x in (c.get("remembered") or [])]}


def _record_turn(game, i: int, text: str, tag: str, novel: bool, res, seq0: int, clock0: int, confirmed: bool) -> dict:
    t = {"i": i, "input": text, "tag": tag, "novel": novel, "result": res.kind, "path": res.path or "", "lane": res.lane or "",
         "day0": clock0 // 1440, "day1": game.state["clock"] // 1440, "clock0": clock0, "clock1": game.state["clock"],
         "confirmed": confirmed, "pc_loc": game.state["entities"][game.pc].get("loc"), "refused": False, "beats": [], "scene_type": "", "verb": "", "family": "", "segments": [],
         "events": _events_since(game, seq0), "memory": {"speaker": [], "narrator": []}}
    if res.kind != "turn":
        t["refused"] = res.kind in ("clarify", "error")
        return t
    sc = game.store.recent_scenes(1)[0]
    meta = sc["meta"]
    intent = meta.get("intent") or {}
    t["scene_type"] = meta.get("scene_type") or ""
    t["verb"], t["family"] = intent.get("verb", ""), intent.get("family", "")
    t["targets"] = [x for x in (intent.get("targets") or []) if isinstance(x, str)]
    ref_target = (meta.get("referee") or {}).get("target")       # an attempt's target is the referee's, not the parser's
    if isinstance(ref_target, str) and ref_target not in t["targets"]:
        t["targets"].append(ref_target)
    t["beats"] = [b.get("kind") for b in (meta.get("contract") or {}).get("beats", [])]
    t["refused"] = "refusal" in t["beats"]
    # what the engine handed the narrator this turn (its own facts, not the narrator's prose), and who spoke in what stance:
    # the outcome metrics look here for an outcome the world shows the player again (an item in the pack, a feature in a look)
    t["facts"] = [str(b.get("fact", "")) for b in (meta.get("contract") or {}).get("beats", [])]
    t["unresolved"] = bool(meta.get("unresolved"))      # an open attempt the offline default answered: no ruling without the referee model
    t["speech"] = [[b.get("speaker"), (b.get("speech") or {}).get("act", ""), (b.get("speech") or {}).get("stance", "")]
                   for b in (meta.get("contract") or {}).get("beats", []) if b.get("speech")]
    for seg in sc["segments"]:
        if seg.get("source") == "runner":
            continue
        if seg["kind"] == "speech":
            t["segments"].append({"kind": "speech", "speaker": seg.get("speaker"), "text": seg["text"]})
        else:
            t["segments"].append({"kind": "narration", "speaker": None, "text": seg["text"]})
    mem = _memory(game)
    if mem["turn"] == sc["turn"]:
        t["memory"] = {"speaker": mem["speaker"], "narrator": mem["narrator"]}
    return t


def _final(game) -> dict:
    """The end state the outcome metrics check for effects that silently vanished: what the PC holds and knows, how people
    regard the PC, the open items, and the things that exist (made, found, or discovered)."""
    st, pc = game.state, game.pc
    held = sorted({b["claim_id"] for b in st.get("beliefs", []) if b["holder_id"] == pc and b.get("valid_to") is None})
    rel = {k.split("|")[0]: {a: r.get(a, 0) for a in ("affection", "trust", "respect", "fear", "resentment")}
           for k, r in st.get("relationships", {}).items() if k.endswith("|" + pc)}
    return {"inventory": dict(st["entities"][pc].get("inventory") or {}), "beliefs": held, "relationships": rel,
            "open_items": {k: {"status": i.get("status"), "holder": i.get("holder")} for k, i in st.get("open_items", {}).items()},
            "entities": sorted(k for k, e in st["entities"].items() if e.get("type") in ("item", "group", "thread")),
            "claims": sorted(st.get("claims", {}))}


def play_session(seed: str, style: str, max_turns: int = 60, max_days: int | None = None, db_dir: str | Path | None = None) -> dict:
    """Play `style` for up to `max_turns` acts (a confirm and its "yes" are one act) or until `max_days` in-game days pass."""
    import tempfile
    from runtime import llm, narration as N, seed as S
    from runtime.turn import Game
    own = db_dir is None
    tmp = tempfile.TemporaryDirectory(prefix="qh_") if own else None
    d = Path(tmp.name if own else db_dir)
    db = d / f"{style}.{seed}.db"
    for suf in ("", "-wal", "-shm"):
        Path(str(db) + suf).unlink(missing_ok=True)
    patch_clock()
    _OFFSET[0] = 0.0
    try:
        game = Game.create(str(db), S.load_brief(REPO / BRIEF), seed, llm.ScriptedProvider(N.scripted_narrator))
        player = PL.make_player(style, seed)
        ents = game.state["entities"]
        sess = {"seed": seed, "style": style, "narrator": "scripted-offline", "pc": game.pc,
                "entities": {}, "turns": [], "start_clock": game.state["clock"]}
        last = ""
        for i in range(max_turns):
            if max_days is not None and game.state["clock"] // 1440 - sess["start_clock"] // 1440 >= max_days:
                break
            v = _view(game)
            v.last_text = last                            # what the player just read (only the outcome players look at it)
            text, tag, novel = player.next(v)
            _OFFSET[0] += 30
            seq0, clock0 = game.state["seq"], game.state["clock"]
            res = game.play(text)
            confirmed = False
            if res.kind == "confirm":                     # a risky act: the player says yes (one act, resolved)
                _OFFSET[0] += 30
                res = game.play("yes")
                confirmed = True
            sess["turns"].append(_record_turn(game, i, text, tag, novel, res, seq0, clock0, confirmed))
            last = getattr(res, "text", "") or ""
        for e in game.state["entities"].values():
            if e.get("type") in ("npc", "pc", "loc", "faction"):
                sess["entities"][e["id"]] = {"name": e.get("name", ""), "short": e.get("short", ""), "role": e.get("role", ""),
                                             "kind": e.get("kind", ""), "type": e["type"]}
        pcs = game.state["entities"][game.pc]
        sess["skills"] = dict(pcs.get("skills") or {})
        sess["final"] = _final(game)
        return sess
    finally:
        restore_clock()
        if tmp:
            tmp.cleanup()
