"""VOY scenarios as functions that return a list of problems (empty = the criterion holds).

Each is judged only by the raw-SQL oracles in `oracle.py`. Tests call them on the real engine and expect no problems; the mutant
tests call the same functions with a defect patched into the engine and expect problems, so every protection has evidence that
its test can fail.
"""
from __future__ import annotations

from pathlib import Path

from . import oracle as O, phrasing as PH, world as W

ASK_ROOM = 'ask the innkeeper "could you rent me a room for the night?"'


def _dir(base, name: str) -> Path:
    p = Path(base) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def pc_words_problems(base, seed: str, brief: str = "tidal", n: int = 40, narrator=None) -> tuple[list[str], int]:
    """(problems, spoken lines played). The PC's logged words equal the typed words, one utterance per spoken line."""
    run = W.Run(_dir(base, "w") / "c.db", seed, brief, narrator)
    played = W.adaptive_talk(run, PH.Lines(seed), n)
    evs = O.events(run.path)
    said = {x["turn"]: ln.said for x, ln in zip(run.log, played) if ln.said is not None and x["turn"] is not None}
    probs = O.check_pc_words(evs, O.pc_id(evs), said)
    shown = O.shown_texts(run.path)
    probs += [f"turn {t}: typed words not on screen: {s!r}" for t, s in said.items() if O.norm(s) not in O.norm(shown[t])]
    return probs, len(said)


def refusal_problems(base, seed: str, rounds: int, narrator=None, brief: str = "tidal") -> tuple[list[str], int]:
    """(problems, rounds in which an offer stood when the refusal was typed). The player never pays and never accepts, so any
    debit, tenancy or promise on the PC at any later turn is a charge nobody authorised."""
    run = W.Run(_dir(base, "r") / "c.db", seed, brief, narrator)
    L = PH.Lines(f"{seed}:refuse")
    standing = 0
    for i in range(rounds):
        if run.role_here("innkeeper") is None:
            run.say("wait for an hour")
            continue
        a = run.say(ASK_ROOM)
        if a.kind == "turn" and any(o.get("offer_kind") == "decide:rent" for o in O.offers_shown(O.scenes(run.path).get(a.turn))):
            standing += 1
        ln = L.refusal("innkeeper", 7) if i % 2 == 0 else L.negated_pay("innkeeper")
        run.say(ln.text)
        run.say(L.talk("innkeeper").text)
        if i % 3 == 2:
            run.say("rest for a day")
    evs = O.events(run.path)
    pc = O.pc_id(evs)
    probs = [f"turn {e['_turn']}: {e['kind']} charges the PC" for e in O.pc_debit_events(evs, pc)]
    probs += [f"turn {e['_turn']}: {e['kind']} binds the PC" for e in evs if e["_turn"] > 0 and e["kind"] in ("tenancy", "promise")]
    return probs, standing


def yes_problems(base, seed: str, yes_line: str, brief: str = "tidal", before: tuple[str, ...] = (ASK_ROOM,),
                 between: tuple[str, ...] = (), narrator=None) -> tuple[list[str], dict]:
    """Play `before` lines, then `between` lines, then `yes_line`. Returns (problems, facts). The problems here are
    'bound anything' (a transfer, tenancy or promise on the yes turn); a test decides whether binding was allowed."""
    run = W.Run(_dir(base, "y") / "c.db", seed, brief, narrator)
    for t in (*before, *between):
        run.say(t)
    r = run.say(yes_line)
    evs = O.events(run.path)
    bound = O.binding_events(evs, run.pc, r.turn) if r.turn else []
    facts = {"bound": [e["kind"] for e in bound], "turn": r.turn, "kind": r.kind, "run": run,
             "offer_stood": bool(O.offers_shown(O.scenes(run.path).get(1))) if before else False}
    return [f"{e['kind']} on the yes turn" for e in bound], facts


def pay_problems(base, seed: str, brief: str, n: int, narrator=None) -> tuple[list[str], int]:
    """(problems, payments that executed). Pay lines mixed with talk. For each turn the PC's debit events are counted: a pay line debits
    either nothing (the engine declined) or exactly the named sum in exactly one transfer; a talk line debits nothing; money recomputed
    from the log equals the engine's state; every transfer is zero-sum."""
    run = W.Run(_dir(base, "p") / "c.db", seed, brief, narrator)
    L = PH.Lines(f"{seed}:pay")
    kinds: dict[int, PH.Line] = {}
    for _ in range(n):
        here = run.present()
        if not here:
            run.say("wait for an hour")
            continue
        role = L.rng.choice(here)[1]
        ln = L.pay(role) if L.rng.random() < 0.6 else L.any_talk(role)
        r = run.say(ln.text)
        if r.turn:
            kinds[r.turn] = ln
    evs = O.events(run.path)
    pc = O.pc_id(evs)
    probs: list[str] = []
    deltas = O.pc_deltas_by_turn(evs, pc)
    executed = 0
    for t, ln in kinds.items():
        mine = [e for e in O.pc_debit_events(evs, pc, t, t)]
        got = deltas.get(t, {}).get("copper", 0)
        if ln.kind == "pay":
            if len(mine) > 1:
                probs.append(f"turn {t}: {len(mine)} debit events for one pay line {ln.text!r}")
            if got not in (0, -ln.amount):
                probs.append(f"turn {t}: copper moved {got} for {ln.text!r}")
            executed += got != 0
        elif mine:
            probs.append(f"turn {t}: a talk line {ln.text!r} debited the PC")
    inv, bad = O.replay_inventories(evs)
    probs += bad + O.transfer_balanced(evs)
    state = {k: {i: q for i, q in v.get("inventory", {}).items() if q} for k, v in run.g.state["entities"].items() if v.get("inventory")}
    for ent, have in inv.items():
        if have and state.get(ent, {}) != have and ent in state:
            probs.append(f"{ent}: log says {have}, state says {state.get(ent)}")
    return probs, executed
