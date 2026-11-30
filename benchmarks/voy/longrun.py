"""Long offline campaigns for VOY-5 (inventory and equipment drift over long play) and their independent analysis.

`drive` plays a seeded mix of lines (talk, lies, questions, payments, refusals, negated payments, purchases, room offers and
yes-lines, movement, waiting, out-of-character notes). `analyse` reads only the event log and the final canon state: per-turn
changes to the PC's goods must be authorised by the line typed that turn; money and goods are recomputed from the `changes`; no
negative or fractional quantity ever appears; the one unique item is never duplicated or lost.
"""
from __future__ import annotations

from . import oracle as O, phrasing as PH, scenarios as S, world as W
from runtime import outcomes as OUTC

BUYS = ["buy bread", "I buy a torch from the stallholder", "purchase 1 bread", "buy a loaf of bread from the stallholder"]


def drive(run: W.Run, seed: str, n: int, every: int = 0, after=None) -> list[PH.Line]:
    """Play `n` lines; returns the Line objects (kind and sums) in play order. `after(run, i)` is called every `every` lines."""
    L = PH.Lines(seed)
    out: list[PH.Line] = []
    places = run.places()
    home = run.g.state["entities"][run.g.state["entities"][run.pc]["loc"]]["name"]      # the inn: offers need an innkeeper
    last_ask_stood = False
    for i in range(1, n + 1):
        here = run.present()
        k = L.rng.random()
        if last_ask_stood and k < 0.7:
            ln = L.yes_bare() if L.rng.random() < 0.7 else L.yes_mixed()
        elif not here or k < 0.10:
            ln = PH.Line(f"go to {home if L.rng.random() < 0.4 else L.rng.choice(places)}", "move")
        else:
            role = L.rng.choice(here)[1]
            if k < 0.35:
                ln = L.any_talk(role)
            elif k < 0.50:
                ln = L.pay(role)
            elif k < 0.58:
                ln = L.refusal(role, 7) if L.rng.random() < 0.5 else L.negated_pay(role)
            elif k < 0.66 and role == "innkeeper":
                ln = PH.Line(S.ASK_ROOM, "ask_room")
            elif k < 0.74 and any(r == "stallholder" for _, r in here):   # a buy goes to the stallholder whoever else is about (a crowd since the retinues)
                ln = PH.Line(L.rng.choice(BUYS), "buy")
            elif k < 0.84:
                ln = L.idle()
            elif k < 0.88:
                ln = L.ooc()
            else:
                ln = L.any_talk(role)
        r = run.say(ln.text)
        ln.turn = r.turn if r.kind == "turn" else None         # noqa: attribute added for the analysis
        last_ask_stood = bool(ln.kind == "ask_room" and ln.turn and any(
            o.get("offer_kind") == "decide:rent" for o in O.offers_shown(O.scenes(run.path).get(ln.turn))))
        out.append(ln)
        if after and every and i % every == 0:
            after(run, i)
    return out


def analyse(run: W.Run, lines: list[PH.Line]) -> list[str]:
    """Problems found by reading the log and the final state; empty means every criterion holds."""
    evs = O.events(run.path)
    pc = O.pc_id(evs)
    probs: list[str] = []
    inv, bad = O.replay_inventories(evs)
    probs += bad + O.transfer_balanced(evs)
    state = {k: {i: q for i, q in v.get("inventory", {}).items() if q} for k, v in run.g.state["entities"].items()}
    for ent, have in inv.items():
        if ent in state and state[ent] != have:
            probs.append(f"{ent}: log says {have}, state says {state[ent]}")
    deltas = O.pc_deltas_by_turn(evs, pc)
    shown = O.shown_texts(run.path)
    told = OUTC.OC["initiative"]["gift_said"]
    for e in evs:                       # a gift someone fond of the PC presses on them is legitimate when that turn tells it
        p = e.get("payload") or {}
        key = p.get("itype") or p.get("item")
        said = told.get(p.get("itype")) if p.get("itype") else ("presses something into your hand: for " if p.get("for") == "last_wish" else None)
        if e["kind"] == "transfer" and p.get("method") == "gift" and p.get("to") == pc and said \
                and said in shown.get(e["_turn"], "") and e["_turn"] in deltas:    # a dying person's last wish is told too (lifecourse)
            d = deltas[e["_turn"]]
            d[key] = d.get(key, 0) - p["qty"]
            deltas[e["_turn"]] = {k: v for k, v in d.items() if v}
            if not deltas[e["_turn"]]:
                del deltas[e["_turn"]]
    by_turn = {ln.turn: ln for ln in lines if getattr(ln, "turn", None)}
    prev_by_turn = {}
    prev = None
    for ln in lines:
        if getattr(ln, "turn", None):
            prev_by_turn[ln.turn] = prev
            prev = ln
    for t, d in sorted(deltas.items()):
        if t == 0:
            continue
        ln = by_turn.get(t)
        if ln is None:
            probs.append(f"turn {t}: PC goods changed {d} on a turn no line produced")
            continue
        if ln.kind == "pay":
            if set(d) != {"copper"} or d["copper"] != -ln.amount:
                probs.append(f"turn {t}: {ln.text!r} changed {d}")
        elif ln.kind == "buy":
            goods = {k: v for k, v in d.items() if k != "copper"}
            if d.get("copper", 0) >= 0 or len(goods) != 1 or list(goods.values()) != [1]:
                probs.append(f"turn {t}: {ln.text!r} changed {d}")
        elif ln.kind in ("yes_bare",) and prev_by_turn.get(t) is not None and prev_by_turn[t].kind == "ask_room":
            offer = shown.get(prev_by_turn[t].turn, "")
            if set(d) != {"copper"} or d["copper"] >= 0 or not O.mentions_amount(offer, -d["copper"]):
                probs.append(f"turn {t}: yes bound {d} but the offer turn showed {offer[-120:]!r}")
        else:
            probs.append(f"turn {t}: {ln.kind} line {ln.text!r} changed the PC's goods {d}")
    for e in evs:                                           # only events of these kinds may move the PC's goods
        if e["_turn"] > 0 and e["kind"] not in ("transfer",) and any(
                c["entity"] == pc and c["path"].startswith("inventory.") for c in e.get("changes", [])):
            probs.append(f"turn {e['_turn']}: {e['kind']} changed the PC's goods")
    owners = [ent for ent, have in inv.items() if have.get("ITM-000001")]
    if owners != [pc] or inv[pc].get("ITM-000001") != 1:
        probs.append(f"unique item ITM-000001 held by {owners}")
    return probs


def pc_trajectory(evs: list[dict], pc: str) -> list[tuple[int, dict]]:
    """The PC's goods after every event that changes them: (turn, inventory)."""
    inv: dict[str, int] = {}
    out = []
    for e in evs:
        if e["kind"] == "create_entity" and e["payload"]["entity"]["id"] == pc:
            inv = dict(e["payload"]["entity"].get("inventory") or {})
        hit = False
        for c in e.get("changes", []):
            if c["entity"] == pc and c["path"].startswith("inventory."):
                inv[c["path"].split(".", 1)[1]] = c["after"]
                hit = True
        if hit:
            out.append((e["_turn"], {k: v for k, v in inv.items() if v}))
    return out
