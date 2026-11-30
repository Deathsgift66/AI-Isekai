"""Effect core stage E0 (docs/systems/44_effect_core.md; outclass_ai_dungeon_v1.md 3.2, acceptance row CC-2).

`referee.compile_effects` moved into `effects.compile_legacy` with no behaviour change. The oracle is a frozen copy of
the function as it stood at 1dcce21 (below, verbatim but for absolute imports), run against the wrapper over the
existing corpora (every effect list the test suite hands it, every grammar proposal band, the default proposal) and
10,000 random proposals: events, `dropped` and `spared` must be byte-identical (repr), and an exception, if any, the
same type and message.
"""
import contextlib
import copy
import random

import pytest

from runtime import effects as FX
from runtime import theft as TF
from runtime import llm, mechanics as M, narration as N, referee, region as R, turn
from runtime.referee import ITYPE_RE, RF
from runtime.tests.test_p01_narration import BRIEF, NOW


# ---------------------------------------------------------------------------------------------------------------
# FROZEN: runtime/referee.py at 1dcce21, lines 152-158 and 452-594. Do not edit; it is the oracle.
# ---------------------------------------------------------------------------------------------------------------

def discover_budget_left(state: dict, loc: str, now: int) -> bool:
    """Finds are bounded per location per day, and (G14) per location per week, so searching is no coin faucet."""
    used = state.get("discoveries", {})
    today = now // 1440
    if used.get(f"{loc}|{today}", 0) >= RF["discover"]["per_location_per_day"]:
        return False
    return sum(used.get(f"{loc}|{d}", 0) for d in range(today - 6, today + 1)) < RF["discover"]["per_location_per_week"]



def _clue_ok(w: M.World, cid: str) -> bool:
    """Only the physical clue of an open mystery, at this very place, can be found (never the truth)."""
    from runtime import mystery as MYS
    return MYS.physical_clue_here(w.state, w.pc, w.here()["id"]) == cid


def _same_settlement_place(w: M.World, here: str, to) -> bool:
    ent = w.state["entities"].get(to) if isinstance(to, str) else None
    if not ent or ent.get("type") != "loc" or to == here:
        return False
    try:
        return R.settlement_of(w.region, here)["id"] == R.settlement_of(w.region, to)["id"]
    except KeyError:
        return False


def compile_effects(w: M.World, effects: list[dict], target_id: str | None, *, trusted: bool = False,
                    spared: list | None = None) -> tuple[list[dict], list[str]]:
    """Validate whitelisted effects against bounds and presence and turn them into proposed events. Only the
    engine's own (grammar) proposals are `trusted` to mark a transfer covert. A hurt that the hp floor clamps to nothing
    makes no event; its target is appended to `spared` so the words never say the blow landed (CBT-05)."""
    L = RF["limits"]
    present = {p["id"]: p for p in w.present()}
    pc = w.ent(w.pc)
    here = w.here()["id"]
    events, dropped = [], []
    inv = dict(pc.get("inventory", {}))
    npc_inv = {k: dict(v.get("inventory", {})) for k, v in present.items()}
    hp = {w.pc: pc.get("hp")} | {k: v.get("hp") for k, v in present.items()}
    minutes = 0

    def bounded(v, lo_hi):
        return isinstance(v, int) and lo_hi[0] <= v <= lo_hi[1]

    for fx in effects:
        t = fx.get("type")
        if t == "time" and bounded(fx.get("minutes"), L["time_minutes"]):
            minutes += fx["minutes"]
        elif t in ("give_pc", "take_pc") and fx.get("npc") in present and bounded(fx.get("qty"), L["transfer_qty"]):
            itype = fx.get("itype", "copper")
            if not isinstance(itype, str) or not ITYPE_RE.fullmatch(itype):   # an item id or anything else the schema refuses
                dropped.append(f"{t}: {str(itype)[:24]!r} is not an item type")
                continue
            src, dst = (fx["npc"], w.pc) if t == "give_pc" else (w.pc, fx["npc"])
            src_inv = inv if src == w.pc else npc_inv[src]
            dst_inv = inv if dst == w.pc else npc_inv[dst]
            have = src_inv.get(itype, 0)
            if have < fx["qty"]:
                dropped.append(f"{t}: {src} lacks {fx['qty']} {itype}")
                continue
            if dst == w.pc:                              # the same carrying limit as buying or finding things
                from runtime.consistency import can_carry
                if not can_carry(inv, itype, fx["qty"]):
                    dropped.append(f"{t}: the PC cannot carry {fx['qty']} more {itype}")
                    continue
            before_dst = dst_inv.get(itype)
            covert = trusted and bool(fx.get("covert"))          # unnoticed: the other party does not perceive it
            paid_for = fx.get("for") if trusted and isinstance(fx.get("for"), str) and ITYPE_RE.fullmatch(fx["for"]) else None
            events.append(M.ev("transfer", {"itype": itype, "qty": fx["qty"], "from": src, "to": dst} | ({"covert": True} if covert else {})
                               | ({"for": paid_for} if paid_for else {}), minutes=0,
                               changes=[(src, f"inventory.{itype}", "inc", have, have - fx["qty"]),
                                        (dst, f"inventory.{itype}", "inc", before_dst, (before_dst or 0) + fx["qty"])],
                               participants=[(w.pc, "actor"), (fx["npc"], "mentioned" if covert else "target")],
                               summary=f"{fx['qty']} {itype} change hands", loc=here, visibility="private" if covert else "local"))
            src_inv[itype] = have - fx["qty"]
            dst_inv[itype] = (before_dst or 0) + fx["qty"]
        elif t == "discover" and fx.get("itype") in RF["discover"]["itypes"] and bounded(fx.get("qty"), L["discover_qty"]):
            itype = fx["itype"]
            from runtime.consistency import can_carry
            if not discover_budget_left(w.state, here, w.now) or any(e["kind"] == "discover" for e in events):
                dropped.append("discover: nothing more to find here this week")
                continue
            if not can_carry(inv, itype, fx["qty"]):
                dropped.append("discover: cannot carry")
                continue
            before = inv.get(itype)
            events.append(M.ev("discover", {"entity": w.pc, "itype": itype, "qty": fx["qty"], "at": here}, minutes=0,
                               changes=[(w.pc, f"inventory.{itype}", "inc", before, (before or 0) + fx["qty"])],
                               participants=[(w.pc, "actor")], summary=f"PC finds {fx['qty']} {itype}", loc=here, salience=2))
            inv[itype] = (before or 0) + fx["qty"]
        elif t in ("pc_hurt", "npc_hurt") and bounded(fx.get("amount"), L["hurt"]):
            who = w.pc if t == "pc_hurt" else fx.get("npc")
            if who not in hp or hp[who] is None:
                dropped.append(f"{t}: no such target")
                continue
            lethal = who == w.pc and getattr(w, "lethal", False)   # the PC can die only of a risk the player confirmed (phase 41)
            amount = min(fx["amount"], max(0, hp[who] - (0 if lethal else 1)))
            if amount <= 0:
                if spared is not None:
                    spared.append(who)
                continue
            by = w.pc if t == "npc_hurt" else (target_id if target_id in present else None)
            parts = [(who, "target")] + ([(by, "actor")] if by and by != who else [])
            events.append(M.ev("damage", {"entity": who, "amount": amount, "source": "the attempt"}, minutes=0,
                               changes=[(who, "hp", "inc", hp[who], hp[who] - amount)], participants=parts,
                               summary="someone is hurt", loc=here, salience=2))
            hp[who] -= amount
        elif t == "relate" and fx.get("npc") in present and fx.get("axis") in ("affection", "trust", "respect", "fear", "resentment") \
                and bounded(fx.get("delta"), L["relate_delta"]) and fx["delta"] != 0:
            events.append({"_relate": (fx["npc"], fx["axis"], fx["delta"])})
        elif t == "consume" and trusted and fx.get("itype") in ("bread", "ale"):
            itype = fx["itype"]                                            # the PC's own food, eaten (grammar proposals only)
            have = inv.get(itype, 0)
            if have < 1:
                dropped.append(f"consume: the PC has no {itype}")
                continue
            events.append(M.ev("consume", {"entity": w.pc, "itype": itype, "qty": 1}, minutes=0,
                               changes=[(w.pc, f"inventory.{itype}", "inc", have, have - 1)], participants=[(w.pc, "actor")],
                               summary=f"PC uses {itype}", loc=here))
            inv[itype] = have - 1
        elif t == "clue" and fx.get("claim_id") and _clue_ok(w, fx["claim_id"]):
            events.append(M.ev("learn", {"entity": w.pc, "claim_id": fx["claim_id"], "route": "witnessed"}, minutes=0,
                               participants=[(w.pc, "actor")], summary="the PC notices something", loc=here, salience=2, visibility="private"))
        elif t == "pc_move" and fx.get("to") in w.state["entities"] and w.state["entities"][fx["to"]].get("type") == "loc":
            try:
                same = R.settlement_of(w.region, here)["id"] == R.settlement_of(w.region, fx["to"])["id"]
            except KeyError:
                same = False
            if not same or fx["to"] == here:
                dropped.append("pc_move: not a nearby place")
                continue
            from runtime import consistency as CON                  # the same way in as a walk: hours, locks, bans, bars, curfew (SIM-17)
            ok, why = CON.entry(w.state, w.pc, w.state["entities"][fx["to"]] | {"id": fx["to"]}, w.now + minutes + 5)
            if not ok:
                dropped.append(f"pc_move: {why}")
                continue
            events.append(M.ev("move", {"entity": w.pc, "from": here, "to": fx["to"], "mode": "walk"}, minutes=5,
                               changes=[(w.pc, "loc", "set", here, fx["to"])], participants=[(w.pc, "actor")],
                               summary="PC moves", loc=fx["to"]))
        elif t == "npc_leave" and fx.get("npc") in present and _same_settlement_place(w, here, fx.get("to")):
            npc = fx["npc"]
            events.append(M.ev("move", {"entity": npc, "from": here, "to": fx["to"], "mode": "walk"}, minutes=0,
                               changes=[(npc, "loc", "set", here, fx["to"])], participants=[(npc, "actor")],
                               summary=f"{present[npc]['name']} leaves", loc=here))
        else:
            dropped.append(f"invalid effect {fx}")
    if minutes:
        events.insert(0, M.ev("time_pass", {"reason": "the attempt takes time"}, minutes=minutes, participants=[(w.pc, "actor")],
                              summary="time passes", loc=here))
    return events, dropped


# ---------------------------------------------------------------------------------------------------------------
# the comparison
# ---------------------------------------------------------------------------------------------------------------

LEGACY_TYPES = ["time", "pc_move", "give_pc", "take_pc", "discover", "pc_hurt", "npc_hurt", "relate", "npc_leave", "consume", "clue"]
AXES = ["affection", "trust", "respect", "fear", "resentment"]


def _before_p2(e: dict) -> dict:
    """An event as the frozen compiler would have built it: P2 (provenance) added a transfer's `method` and the
    proposal-only `_deal` key on purpose; nothing else may differ (test_provenance checks what they say).
    One later deliberate change (corrective stage 2026-11-21, audit finding A-4): a covert lift to the PC is summarised
    "N <itype> lifted", the summary the day's gain total reads (test_s6_theft_day_cap checks it), where the frozen
    compiler wrote "N <itype> change hands". Only that summary, on only that event, is mapped back."""
    e = {k: v for k, v in e.items() if k != "_deal"}
    if e.get("kind") == "transfer":
        p = e["payload"]
        if p.get("method") == "theft" and e.get("summary") == FX.TB["theft"]["summary"].format(qty=p["qty"], itype=p["itype"]):
            e["summary"] = f"{p['qty']} {p['itype']} change hands"
        e["payload"] = {k: v for k, v in p.items() if k != "method"}
    return e


def outcome(fn, w, effects, target, trusted, with_spared):
    """What one compile produced, as bytes: (events, dropped, spared) by repr, or the exception it raised."""
    spared = [] if with_spared else None
    try:
        events, dropped = fn(w, copy.deepcopy(effects), target, trusted=trusted, spared=spared)
    except Exception as e:  # noqa: BLE001 - the exception is part of the behaviour being compared
        return ("raise", type(e).__name__, str(e))
    return ("ok", repr([_before_p2(e) for e in events]), repr(dropped), repr(spared))


@contextlib.contextmanager
def _purse_bound_off():
    """The one later deliberate change to what the legacy path accepts (owner direction 2026-11-21): a covert copper lift is
    bounded by what its victim carries today (runtime/theft.py; test_s8_theft_realism holds it). With that bound read as the
    victim's whole holding, as the frozen compiler read it, everything else must stay byte-identical."""
    real, fell = TF.carried, FX.FELL_NPCS
    TF.carried = lambda w, npc: (npc.get("inventory") or {}).get("copper", 0) or 0
    FX.FELL_NPCS = False            # the second deliberate change (2026-11-22, test_e4_lethal_blows): a PC's blow can fell someone
    try:
        yield
    finally:
        TF.carried, FX.FELL_NPCS = real, fell


def same(w, effects, target, trusted, with_spared):
    old = outcome(compile_effects, w, effects, target, trusted, with_spared)
    with _purse_bound_off():
        new = outcome(referee.compile_effects, w, effects, target, trusted, with_spared)
        core = outcome(FX.compile_legacy, w, effects, target, trusted, with_spared)
    return old == new == core, old


@pytest.fixture(scope="module")
def worlds():
    """Worlds that reach every branch: the market with townsfolk, a hurt PC (with and without a confirmed lethal
    risk), a laden PC, a place searched out this week, hurt townsfolk, the PC at an open mystery's physical clue, the
    half hour before places shut, and a second campaign at its starting place."""
    g = turn.Game.create(":memory:", BRIEF, "fx-e0", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    base, pc = g.state, g.pc
    here = base["entities"][pc]["loc"]
    out = []

    def variant(fn=None, lethal=False, game=g):
        st = copy.deepcopy(game.state)
        if fn:
            fn(st)
        w = game.world(st)
        w.lethal = lethal
        out.append(w)

    def low(st):
        st["entities"][pc]["hp"] = 1

    def laden(st):
        st["entities"][pc]["inventory"].update(rope=9, bread=3, ale=2, torch=6)

    def searched(st):
        st["discoveries"] = {f"{here}|{st['clock'] // 1440}": 5}

    def hurt_folk(st):
        for e in st["entities"].values():
            if e.get("type") == "npc" and e.get("loc") == here:
                e["hp"] = 1

    def at_clue(st):
        from runtime import mystery as MYS
        tid = MYS.open_mysteries(st)[0]
        st["entities"][pc]["loc"] = st["claims"][MYS.clues(st, tid)["physical"]]["reveal"]["site"]

    def dusk(st):                                       # half an hour before day places shut (rules/law.json hours)
        st["clock"] = st["clock"] // 1440 * 1440 + 1230

    for fn, lethal in [(None, False), (low, False), (low, True), (laden, False), (searched, False), (hurt_folk, False), (at_clue, False),
                       (dusk, False)]:
        variant(fn, lethal)
    g2 = turn.Game.create(":memory:", BRIEF, "fx-e0-b", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    variant(game=g2)
    return out


def pools(w):
    here = w.here()["id"]
    present = [p["id"] for p in w.present()]
    npcs = [k for k, e in w.state["entities"].items() if e.get("type") == "npc"]
    absent = [k for k in npcs if k not in present][:4]
    try:
        sett = R.settlement_of(w.region, here)
        same_ = [s["id"] for s in sett["sites"] if s["id"] in w.state["entities"]]
    except KeyError:
        sett, same_ = None, []
    other = [k for k, e in w.state["entities"].items() if e.get("type") == "loc" and k not in same_][:4]
    from runtime import mystery as MYS
    clue = MYS.physical_clue_here(w.state, w.pc, here)
    claims = sorted(w.state.get("claims", {}))[:5] + ([clue] if clue else [])
    return {"present": present, "absent": absent, "same": same_, "other": other, "here": here, "claims": claims, "pc": w.pc}


def rand_effect(rng, p):
    def pick(xs):
        return xs[rng.randrange(len(xs))]
    if rng.random() < 0.01:
        return pick(["time", 5, None])                       # not an effect at all: both must raise alike
    t = pick(LEGACY_TYPES * 4 + ["teleport", "", None, 3, "TIME"])
    fx = {} if rng.random() < 0.02 else {"type": t}
    fields = {
        "minutes": [-5, 0, 1, 5, 30, 120, 239, 240, 241, 1000, "30", None, 2.5, True],
        "npc": p["present"] * 3 + p["absent"] + ["NPC-999999", None, 7, "", p["pc"]],
        "itype": ["copper", "bread", "ale", "torch", "rope", "herb", "arrow", "silver", "ITM-000001", "Bread", "", None, 9,
                  "a" * 45, "bad type", "meal"],
        "qty": [-1, 0, 1, 1, 2, 3, 5, 8, 19, 20, 21, 999, "2", None, 1.0, True, False],
        "amount": [-1, 0, 1, 2, 3, 3, 4, 50, "2", None, True],
        "axis": AXES * 2 + ["love", "", None],
        "delta": [-3, -2, -1, 0, 1, 1, 2, "1", None, True],
        "to": p["same"] * 3 + p["other"] + [p["here"], p["pc"], None, "LOC-999999", 4] + p["present"][:1],
        "claim_id": p["claims"] * 2 + ["CLM-000999", None, ""],
        "covert": [True, False, 1, None],
        "for": ["bread", "rope", "lesson", "Bad Thing", None, 3],
    }
    relevant = {"time": ["minutes"], "pc_move": ["to"], "give_pc": ["npc", "itype", "qty", "covert", "for"],
                "take_pc": ["npc", "itype", "qty", "for"], "discover": ["itype", "qty"], "pc_hurt": ["amount"],
                "npc_hurt": ["npc", "amount"], "relate": ["npc", "axis", "delta"], "npc_leave": ["npc", "to"],
                "consume": ["itype"], "clue": ["claim_id"]}.get(t, [])
    for k in fields:
        if (k in relevant and rng.random() < 0.9) or rng.random() < 0.05:
            fx[k] = pick(fields[k])
    return fx


def test_cc2_existing_corpus_is_byte_identical(worlds):
    """Every effect list the suite hands compile_effects, every band of every grammar proposal for every family and
    target, and the default proposal: the wrapper and the core give exactly what the frozen function gave."""
    n = mismatches = 0
    for w in worlds:
        p = pools(w)
        s = p["present"][0] if p["present"] else "NPC-000002"
        hand = [
            [{"type": "give_pc", "npc": s, "itype": "copper", "qty": 999}, {"type": "give_pc", "npc": "NPC-999999", "itype": "copper", "qty": 1},
             {"type": "pc_hurt", "amount": 50}, {"type": "teleport"}, {"type": "relate", "npc": s, "axis": "trust", "delta": 5},
             {"type": "time", "minutes": 30}],                                                       # test_p03 bounds
            [{"type": "pc_hurt", "amount": 3}],                                                      # test_p03 no deaths
            [{"type": "give_pc", "npc": s, "itype": "rope", "qty": 2}],                              # test_audit_world carry
            *[[{"type": "pc_move", "to": x}] for x in p["same"] + p["other"][:2]],                   # test_round7 entry
            [{"type": "clue", "claim_id": c} for c in p["claims"]],                                  # test_p34 clues
        ]
        for effects in hand:
            for target in (None, s):
                for trusted in (False, True):
                    ok, _ = same(w, effects, target, trusted, True)
                    n, mismatches = n + 1, mismatches + (not ok)
        for f in RF["families"]:
            words = [x for x in f["re"].strip("\\b()").split("|") if x.isalpha()][:3]
            for word in words:
                for tgt in [None] + [w.ent(x) for x in p["present"]]:
                    prop = referee.grammar_proposal(w, f"I {word}", tgt, f["name"])
                    if not prop:
                        continue
                    for band in prop["outcomes"]:                    # an infeasible proposal has no bands
                        for trusted in (True, False):
                            ok, _ = same(w, prop["outcomes"][band]["effects"], tgt["id"] if tgt else None, trusted, True)
                            n, mismatches = n + 1, mismatches + (not ok)
        for band in ("success", "partial", "failure"):
            ok, _ = same(w, referee.default_proposal()["outcomes"][band]["effects"], None, False, False)
            n, mismatches = n + 1, mismatches + (not ok)
    assert n > 500 and mismatches == 0, (n, mismatches)


def test_cc2_ten_thousand_random_proposals_are_byte_identical(worlds):
    """10,000 random proposals (valid, invalid and malformed effects; random target, trust and spared list): 100%
    byte-identical events, `dropped` and `spared`, and identical exceptions. The generator reaches every branch."""
    rng = random.Random("CC-2")
    pooled = [(w, pools(w)) for w in worlds]
    digest = [repr(w.state) for w in worlds]
    n = mismatches = 0
    kinds, raised, dropped_any, relates = set(), 0, 0, 0
    for _ in range(10_000):
        w, p = pooled[rng.randrange(len(pooled))]
        effects = [rand_effect(rng, p) for _ in range(rng.randint(1, 6))]
        target = rng.choice(p["present"] + [None, "NPC-999999"])
        ok, old = same(w, effects, target, rng.random() < 0.5, rng.random() < 0.7)
        n += 1
        mismatches += not ok
        if old[0] == "raise":
            raised += 1
        else:
            kinds |= {k for k in ("time_pass", "transfer", "discover", "damage", "consume", "learn", "move") if f"'kind': '{k}'" in old[1]}
            relates += "'_relate'" in old[1]
            dropped_any += old[2] != "[]"
    assert n == 10_000 and mismatches == 0, mismatches
    assert kinds == {"time_pass", "transfer", "discover", "damage", "consume", "learn", "move"}, kinds   # every carrier reached
    assert relates > 100 and dropped_any > 1000 and 0 < raised < 500, (relates, dropped_any, raised)
    assert [repr(w.state) for w in worlds] == digest                                  # neither compiler wrote the world


def test_e0_every_call_site_goes_through_the_core(monkeypatch, worlds):
    """The referee's own call (resolve_attempt) and the public wrapper both reach effects.compile_legacy."""
    calls = []
    real = FX.compile_legacy

    def spy(*a, **k):
        calls.append(a[1])
        return real(*a, **k)
    monkeypatch.setattr(FX, "compile_legacy", spy)
    w = copy.copy(worlds[0])
    w.state = copy.deepcopy(w.state)
    target = w.present()[0]
    referee.resolve_attempt(w, "I haggle with her", target, None, "persuade")
    referee.compile_effects(w, [{"type": "time", "minutes": 5}], None)
    assert len(calls) == 2


def _mutant(old: str, new: str):
    """effects.compile_legacy with one hand mutation, compiled in the core's own globals."""
    import ast
    from pathlib import Path
    text = Path(FX.__file__).read_text()                 # from the file itself, whatever other tests did to the module
    fn = next(n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == "compile_legacy")
    src = ast.get_source_segment(text, fn)
    assert src.count(old) == 1, old
    ns = dict(vars(FX))
    exec(compile(src.replace(old, new), "<mutant>", "exec"), ns)  # noqa: S102 - a test-only mutant
    return ns["compile_legacy"]


@pytest.mark.parametrize("old,new", [
    ('hp[who] - (0 if lethal or felled else 1)', 'hp[who]'),              # the hp floor (phase 41; the felled case added 2026-11-22)
    ('L["transfer_qty"]', 'L["time_minutes"]'),                          # the transfer bound
    ('trusted and bool(fx.get("covert"))', 'bool(fx.get("covert"))'),   # only grammar proposals are covert
    ('w.now + minutes + 5', 'w.now + 5'),                               # entry is judged after the attempt's time
])
def test_e0_negative_control_the_oracle_kills_hand_mutants(worlds, old, new):
    """Control: each one-token mutation of the core differs from the frozen oracle on the same random corpus."""
    bad = _mutant(old, new)
    bad.__globals__["FELL_NPCS"] = False                     # the mutant is judged with the deliberate changes off, like the core
    rng = random.Random("CC-2")
    pooled = [(w, pools(w)) for w in worlds]
    with _purse_bound_off():
        for _ in range(10_000):
            w, p = pooled[rng.randrange(len(pooled))]
            effects = [rand_effect(rng, p) for _ in range(rng.randint(1, 6))]
            target = rng.choice(p["present"] + [None, "NPC-999999"])
            trusted, with_spared = rng.random() < 0.5, rng.random() < 0.7
            if outcome(bad, w, effects, target, trusted, with_spared) != outcome(compile_effects, w, effects, target, trusted, with_spared):
                return
    pytest.fail(f"mutant survived: {old} -> {new}")
