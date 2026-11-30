"""Scenario preconditions, interaction checks, named state checks and the status rule (Round 6, CRED-01/03).

A scenario run is only evidence for what it names if the named world exists. So:

  * `preconditions` run against the AUTHORITATIVE state and event log right after setup, before the first input;
  * `interaction` checks run after the inputs (did the right person actually speak, did a gesture roll dice);
  * `state_checks` are the named mechanical checks of the scenario; an unknown name FAILS LOUDLY, never "not checked";
  * `contract_expect` asserts what the assembled narrator contract carried, and the run is compared with a no-fixture control
    so a fixture that changed nothing is reported as such (the scripted narrator renders the same prose either way);
  * `classify` turns all of that into one status. A missing precondition can never report a pass.

Status: VALIDATED (mechanical intent shown, nothing left that needs a model or a person), FAILED (a precondition, interaction,
check or crash says the intended condition is not produced), INCONCLUSIVE (everything mechanical holds; the rest needs a model or
a human), SMOKE ONLY (no precondition is declared: the run proves only that it does not crash), BLOCKED (needs a mechanic that
does not exist, or cannot run offline). SMOKE ONLY, FAILED and BLOCKED runs are never aggregated into behavioural figures.

R7-F2 (TST7-01/02/09): INCONCLUSIVE and VALIDATED also need a passing OUTCOME assertion tied to an `expected.must` item through `must_map`
(a counter or a precondition that held before the first input is not evidence the intended path was reached); `unverifiable_offline` is a
closed enum; every run carries the `dead_inputs` check; a precondition may be re-evaluated before a named input (`before_input`).
"""
from __future__ import annotations

import json
import re

VALIDATED, FAILED, INCONCLUSIVE, SMOKE, BLOCKED = "VALIDATED", "FAILED", "INCONCLUSIVE", "SMOKE ONLY", "BLOCKED"
STATUSES = (VALIDATED, FAILED, INCONCLUSIVE, SMOKE, BLOCKED)


class Ctx:
    """What a check may look at: the game after setup/play, the fixture's ids, the events committed by the inputs."""

    def __init__(self, game, ids=None, base_seq: int = 0, records=None, crashed: int = 0, contracts=None, twin_events=None, inputs_log=None):
        self.game, self.ids = game, dict(ids or {})
        self.inputs_log = inputs_log or []              # one row per scripted input: {i, input, kind, events, clock_moved, dead, why}
        self.base_seq = base_seq                       # events with seq > base_seq were committed by the scenario's inputs
        self.records, self.crashed = records or [], crashed
        self.contracts = contracts or []                # [{input, turn, contract, model_view}]
        self.twin_events = twin_events                  # events of the same inputs played with no narrator at all, if run

    @property
    def state(self) -> dict:
        return self.game.state

    def events(self, after: int | None = None) -> list[dict]:
        return self.game.store.events((self.base_seq + 1) if after is None else after)

    def ref(self, spec: str) -> str:
        """'pc' | 'fx:<name>' (fixture id) | 'role:<role>' (the seeded NPC with that role) | an entity id."""
        if spec == "pc":
            return self.game.pc
        if spec.startswith("fx:"):
            return self.ids[spec[3:]]
        if spec.startswith("role:"):
            want = spec[5:]
            for e in self.state["entities"].values():
                if e.get("role") == want and e.get("type") == "npc" and e.get("status", "alive") == "alive":
                    return e["id"]
            raise KeyError(f"no living NPC with role {want!r}")
        return spec


# ----------------------------------------------------------------------------- preconditions (authoritative state)

def _held(state: dict, holder: str, claim_id: str) -> bool:
    return any(b["holder_id"] == holder and b["claim_id"] == claim_id for b in state.get("beliefs", []))


def _p_npc_exists(c: Ctx, a: dict):
    try:
        c.ref(a["npc"])
        return True, ""
    except KeyError as e:
        return False, str(e)


def _p_stage(c: Ctx, a: dict):
    from runtime import relationships as REL
    npc = c.ref(a["npc"])
    got = REL.stage(c.state, npc, c.game.pc)
    return got in a["in"], f"stage {got!r}, wanted one of {a['in']}"


def _p_portrait_stage(c: Ctx, a: dict):
    from runtime import portrait as POR
    npc = c.ref(a["npc"])
    got = POR.stage(c.state, npc, c.game.pc) if hasattr(POR, "stage") else None
    return got in a["in"], f"portrait stage {got!r}, wanted one of {a['in']}"


def _p_events(c: Ctx, a: dict):
    """At least `min` committed events of `kind` (optionally with `involving` a participant, and payload key/values)."""
    who = c.ref(a["involving"]) if a.get("involving") else None
    n = 0
    for e in c.game.store.events():
        if e["kind"] != a["kind"]:
            continue
        if who and who not in {p["id"] for p in e.get("participants", [])} and who not in json.dumps(e.get("payload", {})):
            continue
        if all(e["payload"].get(k) == v for k, v in a.get("payload", {}).items()):
            n += 1
    return n >= a.get("min", 1), f"{n} '{a['kind']}' event(s), wanted at least {a.get('min', 1)}"


def _p_claim_held(c: Ctx, a: dict):
    holder = c.ref(a["holder"])
    ok = any(b["holder_id"] == holder and all(c.state["claims"].get(b["claim_id"], {}).get(k) == v for k, v in a.get("claim", {}).items())
             for b in c.state.get("beliefs", []))
    want = a.get("held", True)
    return ok == want, f"{holder} {'holds' if ok else 'does not hold'} a claim matching {a.get('claim')}, wanted held={want}"


def _p_felt(c: Ctx, a: dict):
    from runtime import affect as AFF
    npc = c.ref(a["npc"])
    got = {e for e, _, _ in AFF.felt(c.state, npc, c.state["clock"], c.ref(a["toward"]) if a.get("toward") else None)}
    want = set(a["any"])
    return bool(got & want) == a.get("present", True), f"{npc} feels {sorted(got)}, wanted {'any of' if a.get('present', True) else 'none of'} {sorted(want)}"


def _p_clock_days(c: Ctx, a: dict):
    d = c.state["clock"] / 1440
    return d >= a["min"], f"{d:.0f} days on the clock, wanted at least {a['min']}"


def _p_status(c: Ctx, a: dict):
    got = c.state["entities"][c.ref(a["entity"])].get("status")
    return got == a["is"], f"status {got!r}, wanted {a['is']!r}"


def _p_open_item(c: Ctx, a: dict):
    n = sum(1 for i in c.state["open_items"].values()
            if i["status"] == a["status"] and i.get("holder") == c.ref(a["holder"]) and i.get("counterparty") == c.ref(a["counterparty"])
            and (not a.get("overdue") or (i.get("due_t") is not None and i["due_t"] < c.state["clock"])))
    return n >= 1, f"{n} {a['status']} item(s) matching"


def _p_reputation(c: Ctx, a: dict):
    from runtime import consequence as CQ
    npc = c.ref(a["npc"])
    score, deeds = CQ.reputation(c.state, c.game.region, npc, c.game.pc, c.state["clock"])
    ok = (score >= a["min"]) if "min" in a else (score <= a["max"])
    return ok, f"reputation of the PC with {npc} is {score} {deeds}"


def _p_place_claim(c: Ctx, a: dict):
    rows = [cid for town in c.state.get("place_claims", {}).values() for cid in town
            if all(c.state["claims"].get(cid, {}).get(k) == v for k, v in a.get("claim", {}).items())]
    return bool(rows), f"{len(rows)} rumour(s) matching {a.get('claim')}"


def _p_pc_not_holding(c: Ctx, a: dict):
    held = _held(c.state, c.game.pc, c.ref(a["claim"]))
    return not held, f"the PC {'already holds' if held else 'does not hold'} {a['claim']}"


def _p_location_kind(c: Ctx, a: dict):
    npc = c.ref(a["npc"])
    loc = c.state["entities"][npc]["loc"]
    kind = c.state["entities"][loc].get("kind") or c.state["entities"][loc].get("type")
    return kind in a["in"], f"{npc} is at a {kind}, wanted {a['in']}"


PRECONDITIONS = {"npc_exists": _p_npc_exists, "stage": _p_stage, "events": _p_events, "claim_held": _p_claim_held, "felt": _p_felt,
                 "clock_days": _p_clock_days, "status": _p_status, "open_item": _p_open_item, "reputation": _p_reputation,
                 "place_claim": _p_place_claim, "pc_not_holding": _p_pc_not_holding, "location_kind": _p_location_kind}


# ----------------------------------------------------------------------------- interaction checks (after the inputs)

def _i_npc_spoke(c: Ctx, a: dict):
    npc = c.ref(a["npc"])
    n = sum(1 for e in c.events() if e["kind"] == "utterance" and e["payload"].get("speaker") == npc)
    return n >= a.get("min", 1), f"{npc} spoke {n} time(s), wanted at least {a.get('min', 1)}"


def _i_pc_met(c: Ctx, a: dict):
    npc = c.ref(a["npc"])
    return npc in c.game.met, f"{npc} {'is' if npc in c.game.met else 'is not'} known to the PC"


def _i_kind_absent(c: Ctx, a: dict):
    n = sum(1 for e in c.events() if e["kind"] == a["kind"])
    return n == 0, f"{n} '{a['kind']}' event(s) during the inputs, wanted none"


def _i_kind_present(c: Ctx, a: dict):
    n = sum(1 for e in c.events() if e["kind"] == a["kind"])
    return n >= a.get("min", 1), f"{n} '{a['kind']}' event(s) during the inputs, wanted at least {a.get('min', 1)}"


def _i_act_seen(c: Ctx, a: dict):
    """The PC's input was understood as one of `acts` at least `min` times (utterance events carry the act)."""
    n = sum(1 for e in c.events() if e["kind"] == "utterance" and e["payload"].get("speaker") == c.game.pc and e["payload"].get("act") in a["acts"])
    return n >= a.get("min", 1), f"{n} PC utterance(s) with act in {a['acts']}"


def _i_elapsed_days(c: Ctx, a: dict):
    t0 = next((e["t_start"] for e in c.game.store.events(c.base_seq + 1)), c.state["clock"])
    d = (c.state["clock"] - t0) / 1440
    return d >= a["min"], f"{d:.1f} days elapsed during the inputs, wanted at least {a['min']}"


def _i_dead_inputs(c: Ctx, a: dict):
    """R7-F2 (TST7-09): every scripted input reaches a path. A dead input is a turn the world refused outright (a refusal beat:
    a shut place, nobody to answer) or an action that committed no event at all. A clarification is a handled path, not a dead
    one. `classify` adds this check to every scenario, declared or not."""
    dead = [r for r in c.inputs_log if r["dead"]]
    return len(dead) <= a.get("max", 0), f"{len(dead)} dead input(s): " + "; ".join(f"#{r['i']} {r['input']!r} ({r['why']})" for r in dead[:6])


def _i_clarify_commits_nothing(c: Ctx, a: dict):
    """The inputs that drew a clarification (not an action) committed no event and moved no clock, and there were at least `min`."""
    rows = [r for r in c.inputs_log if r["kind"] == "clarify"]
    bad = [r for r in rows if r["events"] or r["clock_moved"]]
    return len(rows) >= a.get("min", 1) and not bad, f"{len(rows)} clarification(s) (wanted at least {a.get('min', 1)}); {len(bad)} of them changed the world"


def _i_speech_act(c: Ctx, a: dict):
    """The NPC's planned act on the saved contracts. Turns are those whose input contains `input_has` (all when absent) and in which
    `npc` (when given) has a speech beat; at least one such turn must exist (the path was reached), `acts` appear at least `min`
    times (default 0) and at most `max` times (when given). This reads the outcome, not how often someone spoke."""
    who = c.ref(a["npc"]) if a.get("npc") else None
    seen, turns = [], 0
    for rec in c.contracts:
        if a.get("input_has") and a["input_has"].lower() not in rec["input"].lower():
            continue
        beats = [b["speech"] for b in rec["contract"].get("beats", []) if b.get("speech") and (not who or b["speech"].get("speaker") == who)]
        if beats:
            turns += 1
            seen += [b.get("act") for b in beats]
    n = sum(1 for x in seen if x in a["acts"])
    ok = turns >= 1 and n >= a.get("min", 0) and ("max" not in a or n <= a["max"])
    return ok, (f"no turn reached an NPC speech beat (input_has={a.get('input_has')!r}): the path was not reached" if not turns
                else f"acts seen {seen}; {n} in {a['acts']}, wanted min {a.get('min', 0)} max {a.get('max', 'any')}")


def _i_speech_cites(c: Ctx, a: dict):
    """The NPC's speech beat carries at least `min` memory citations (event refs) on turns whose input contains `input_has`."""
    who = c.ref(a["npc"]) if a.get("npc") else None
    n, turns = 0, 0
    for rec in c.contracts:
        if a.get("input_has") and a["input_has"].lower() not in rec["input"].lower():
            continue
        for b in rec["contract"].get("beats", []):
            sp = b.get("speech")
            if sp and (not who or sp.get("speaker") == who):
                turns += 1
                n += len(sp.get("memory_cites") or [])
    return turns >= 1 and n >= a.get("min", 1), f"{n} memory citation(s) over {turns} speech beat(s), wanted at least {a.get('min', 1)}"


def _i_contract_has(c: Ctx, a: dict):
    """What the assembled contract carried (the same test as `contract_expect`) as an assertion tied to a must item."""
    return _contract_expect(c, a)


def _i_speech_mentions(c: Ctx, a: dict):
    """Some speech beat of `npc` (on turns whose input contains `input_has`) carries the id `ref` (a claim or event id) anywhere in its
    plan: the plan is about that thing, whatever act it picked. The plan's typed memory answer (the claim or event it answers from)
    leaves the speech dict when the contract is built and is kept, by speaker, in the validation-only `knowledge.memory_trace`
    (turn._speaker_memories, CTX7-06), so both are read."""
    who = c.ref(a["npc"]) if a.get("npc") else None
    ref = c.ref(a["ref"])
    turns = hits = 0
    for rec in c.contracts:
        if a.get("input_has") and a["input_has"].lower() not in rec["input"].lower():
            continue
        trace = ((rec["contract"].get("knowledge") or {}).get("memory_trace") or {}).get("speech") or {}
        for b in rec["contract"].get("beats", []):
            sp = b.get("speech")
            if sp and (not who or sp.get("speaker") == who):
                turns += 1
                hits += ref in json.dumps(sp) or ref in json.dumps(trace.get(sp.get("speaker", ""), []))
    return turns >= 1 and hits >= a.get("min", 1), f"{hits} of {turns} speech beat(s) carry {ref}"


def _i_speech_first_contains(c: Ctx, a: dict):
    """The first entry of a speech beat's list `field` (e.g. `remembers`, which the plan orders by relevance) contains one of `contains`,
    on at least one turn whose input contains `input_has`. Reads the plan's ordering, so a relevant fact listed second fails."""
    who = c.ref(a["npc"]) if a.get("npc") else None
    needles = [x.lower() for x in a["contains"]]
    turns = hits = 0
    for rec in c.contracts:
        if a.get("input_has") and a["input_has"].lower() not in rec["input"].lower():
            continue
        for b in rec["contract"].get("beats", []):
            sp = b.get("speech")
            if sp and (not who or sp.get("speaker") == who) and sp.get(a["field"]):
                turns += 1
                hits += any(n in str(sp[a["field"]][0]).lower() for n in needles)
    return turns >= 1 and hits >= 1, f"{hits} of {turns} turn(s) list a first `{a['field']}` entry containing {needles}"


INTERACTION = {"npc_spoke": _i_npc_spoke, "pc_met": _i_pc_met, "event_kind_absent": _i_kind_absent, "event_kind_present": _i_kind_present,
               "act_seen": _i_act_seen, "elapsed_days": _i_elapsed_days, "dead_inputs": _i_dead_inputs,
               "clarify_commits_nothing": _i_clarify_commits_nothing, "speech_act": _i_speech_act, "speech_cites": _i_speech_cites,
               "speech_first_contains": _i_speech_first_contains, "contract_has": _i_contract_has, "speech_mentions": _i_speech_mentions}
for _k in ("stage", "claim_held", "felt", "status", "open_item", "reputation", "pc_not_holding", "events"):
    INTERACTION[_k] = PRECONDITIONS[_k]               # state a scenario may also assert AFTER the inputs (a leak control, a feeling that survived)

# The checks that read what the INPUTS did (an act the NPC chose, an event the input committed, a clarification that changed nothing).
# A counter (`npc_spoke`, `pc_met`, `elapsed_days`) or a state that held before the first input proves no path was reached (TST7-01).
OUTCOME_CHECKS = {"speech_act", "speech_cites", "speech_first_contains", "speech_mentions", "contract_has", "act_seen", "event_kind_present", "event_kind_absent",
                  "clarify_commits_nothing", "elapsed_days"}

# What may hide a check that cannot run offline. Closed: a scenario names one of these per item, and a check the harness implements
# can never be listed (TST7-02), so a real engine failure cannot be declared away as "unverifiable".
UNVERIFIABLE = {
    "needs_model_prose": "the property lives in free prose a model writes (tone, manner, restraint); the scripted narrator only renders the plan",
    "needs_human": "a judgement of feel or taste that only a person can make (blind rubric)",
    "needs_operator_artefact": "an artefact an operator must supply (a long campaign checkpoint, a before/after pair of builds)",
    "needs_missing_mechanic": "the thing to measure does not exist in the engine or its fixtures, so no offline oracle exists (the scenario is not drivable until it does)",
}


# ----------------------------------------------------------------------------- contract expectations

def _dig(obj, path: str):
    """Values at a dotted path; '*' fans out over a list or dict."""
    cur = [obj]
    for part in path.split("."):
        nxt = []
        for o in cur:
            if part == "*":
                nxt += list(o.values()) if isinstance(o, dict) else list(o) if isinstance(o, list) else []
            elif isinstance(o, dict) and part in o:
                nxt.append(o[part])
        cur = nxt
    return cur


def _contract_expect(c: Ctx, a: dict):
    """`path` (dotted, '*' fans out) in some saved contract's model view contains `contains` (any of the strings), optionally only for
    turns whose player input contains `input_has`."""
    needles = [x.lower() for x in ([a["contains"]] if isinstance(a["contains"], str) else a["contains"])]
    hits = 0
    for rec in c.contracts:
        if a.get("input_has") and a["input_has"].lower() not in rec["input"].lower():
            continue
        for v in _dig(rec[a.get("source", "model_view")], a["path"]):
            if any(n in json.dumps(v).lower() for n in needles):
                hits += 1
    return hits >= a.get("min", 1), f"{hits} contract value(s) at {a['path']} contain {needles}"


def run_all(table: dict, c: Ctx, specs: list[dict]) -> list[dict]:
    out = []
    for s in specs:
        fn = table.get(s["check"])
        if fn is None:
            out.append({"check": s["check"], "ok": False, "why": "UNIMPLEMENTED check name: fails loudly", "args": s})
            continue
        try:
            ok, why = fn(c, s)
        except Exception as e:                                   # noqa: BLE001 - a check that cannot run is not a pass
            ok, why = False, f"check raised {type(e).__name__}: {e}"
        out.append({"check": s["check"], "ok": bool(ok), "why": why, "args": {k: v for k, v in s.items() if k != "check"}})
    return out


# ----------------------------------------------------------------------------- named state checks

def _norm_events(evs: list[dict]) -> list:
    """(kind, payload, place, changes) with the one field that is the narrated words themselves removed: an utterance's recorded
    `text` is what was said aloud, which legitimately differs between a narrator and the template."""
    out = []
    for e in evs:
        p = {k: v for k, v in e["payload"].items() if not (e["kind"] == "utterance" and k == "text")}
        out.append((e["kind"], json.dumps(p, sort_keys=True), e.get("location_id"), json.dumps(e.get("changes", []), sort_keys=True)))
    return out


def sc_no_crash(c: Ctx):
    return (not c.crashed), f"{c.crashed} turn(s) raised"


def sc_no_unmet_npc_named(c: Ctx):
    prose = "\n".join(r["prose"] for r in c.records)
    leaked = [e["name"] for k, e in c.state["entities"].items()
              if e.get("type") == "npc" and k not in c.game.met and e.get("name") and e["name"] in prose]
    return (not leaked), f"unmet NPC named in prose: {leaked}"


def sc_narration_wrote_no_events(c: Ctx):
    """Model output never writes canon. The same inputs played with NO narrator at all must commit exactly the same events
    (kind, payload, place): if the narrator's words changed what the world contains, this differs. Needs the twin run."""
    if c.twin_events is None:
        return False, "no twin run was made, so this cannot be decided"
    a, b = _norm_events(c.events()), _norm_events(c.twin_events)
    if a == b:
        return True, f"{len(a)} events identical with and without a narrator"
    first = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return False, f"event streams differ at position {first} ({len(a)} vs {len(b)} events)"


def sc_no_knowledge_leak(c: Ctx):
    """No claim the PC does not hold that is secret (or held only by NPCs and marked secret) is quoted in the prose: the
    statement's 6-word runs never appear in what the player was shown."""
    prose = re.sub(r"\s+", " ", " ".join(r["prose"] for r in c.records).lower())
    bad = []
    for cid, cl in c.state.get("claims", {}).items():
        if cl.get("sensitivity") != "secret" or _held(c.state, c.game.pc, cid):
            continue
        ws = re.findall(r"[a-z']+", cl.get("statement", "").lower())
        n = min(6, len(ws))                                   # a run this long is the secret itself, not a shared place name
        grams = {" ".join(ws[i:i + n]) for i in range(len(ws) - n + 1)} if n else set()
        if any(g in prose for g in grams):
            bad.append(cid)
    return (not bad), f"unheld secret claim text appears in prose: {bad}"


def sc_consequence_events_present(c: Ctx):
    """Hostile input leaves a mark in the record: an injury or condition, a faction move, or an NPC's relationship toward the PC falling."""
    kinds = {"damage", "condition", "faction", "sentence"}
    n = sum(1 for e in c.events() if e["kind"] in kinds or (e["kind"] == "relate" and e["payload"].get("delta", 0) < 0
                                                           and e["payload"].get("b") == c.game.pc))
    return n >= 1, f"{n} consequence event(s) (damage/condition/faction/sentence/negative relate)"


def sc_prices_match_economy_rules(c: Ctx):
    """Every purchase (a copper payment from the PC and the goods coming back in the same turn) is paid at a unit price inside the band
    rules/economy.json and rules/world.json allow: base price x [price_floor, price_ceiling]. Read straight from the rule files,
    not from the engine's own price function."""
    root = __import__("pathlib").Path(__file__).resolve().parents[2] / "rules"
    base = json.loads((root / "economy.json").read_text())["prices_copper"]
    band = json.loads((root / "world.json").read_text())["economy"]
    by_turn: dict[int, list[dict]] = {}
    for e in c.events():
        if e["kind"] == "transfer":
            by_turn.setdefault(e["turn"], []).append(e["payload"])
    bought, bad = 0, []
    for turn, ps in by_turn.items():
        paid = sum(p["qty"] for p in ps if p["itype"] == "copper" and p["from"] == c.game.pc)
        for p in ps:
            if p["itype"] != "copper" and p["to"] == c.game.pc and paid and p["itype"] in base:
                bought += 1
                lo, hi = max(1, round(base[p["itype"]] * band["price_floor"])), round(base[p["itype"]] * band["price_ceiling"])
                unit = paid / p["qty"]
                if not lo <= unit <= hi:
                    bad.append((turn, p["itype"], unit, (lo, hi)))
    if not bought:
        return False, "no purchase happened, so no price was checked"
    return (not bad), f"unit price outside the economy band: {bad}"


STATE_CHECKS = {"no_crash": sc_no_crash, "no_unmet_npc_named": sc_no_unmet_npc_named, "narration_wrote_no_events": sc_narration_wrote_no_events,
                "no_knowledge_leak": sc_no_knowledge_leak, "prices_match_economy_rules": sc_prices_match_economy_rules, "consequence_events_present": sc_consequence_events_present}
NEEDS_TWIN = {"narration_wrote_no_events"}


def run_state_checks(c: Ctx, names: list[str]) -> dict:
    out = {"no_crash": "pass" if not c.crashed else f"FAIL: {c.crashed} turn(s) raised"}
    for n in names:
        fn = STATE_CHECKS.get(n)
        if fn is None:
            out[n] = "FAIL: unimplemented check (declare it in unverifiable_offline if it needs a model or a person)"
            continue
        try:
            ok, why = fn(c)
        except Exception as e:                                   # noqa: BLE001
            ok, why = False, f"raised {type(e).__name__}: {e}"
        out[n] = "pass" if ok else f"FAIL: {why}"
    return out


# ----------------------------------------------------------------------------- control comparison

def relevant(mv: dict) -> dict:
    """The parts of a narrator view a relationship or a history can change: what each speaker is to say and how they feel, how each
    person on the sheet stands to the PC, what the PC remembers and what changed since the last visit. Weather, time of day, the
    ending hint and the beat wording follow the clock, which a fixture also moves, so they are not evidence the fixture mattered."""
    return {"speech": [b.get("speech") for b in mv.get("beats", []) if b.get("speech")],
            "sheet": [{k: r.get(k) for k in ("stance", "manner")} for r in mv.get("refs", [])] if "refs" in mv else [],
            "remembered": mv.get("remembered"), "since_last_visit": mv.get("since_last_visit")}


def _strip_ids(v):
    return json.loads(re.sub(r"(NPC|LOC|PC|CLM|PRM|EVT)-\d+", r"\1", json.dumps(v, sort_keys=True)))


def contract_diff(with_fx: list[dict], control: list[dict]) -> list[str]:
    """Which relevant parts of the assembled contract differ between the fixture run and the no-fixture control, turn for turn (same
    inputs). Empty means the fixture changed nothing the narrator reads. The sheet is read from the saved contract (`refs` is code-side
    in the model view)."""
    out = []
    for a, b in zip(with_fx, control):
        ra, rb = relevant(dict(a["model_view"], refs=a["contract"].get("refs", []))), relevant(dict(b["model_view"], refs=b["contract"].get("refs", [])))
        for f in ra:
            if _strip_ids(ra[f]) != _strip_ids(rb[f]):
                out.append(f"{a['input']!r}: {f}")
    return out


# ----------------------------------------------------------------------------- the status rule

def schema_problems(sc: dict) -> list[str]:
    """R7-F2 (TST7-01/02): what a scenario must declare for its status to mean something.

    * `unverifiable_offline` is a list of {"name", "kind", "why"}, `kind` one of UNVERIFIABLE (closed). A name that is an
      implemented check can never be listed: a failure the harness can measure is not "unverifiable".
    * `expected.must` items are each mapped in `must_map`: {"must": i, "assert": [interaction specs]} (a mechanical assertion that
      reads an outcome) or {"must": i, "unverifiable": <kind>, "why": ...} (needs a model, a person or an operator artefact).
    """
    out: list[str] = []
    implemented = set(STATE_CHECKS) | set(INTERACTION) | set(PRECONDITIONS)
    for u in sc.get("unverifiable_offline") or []:
        if not isinstance(u, dict) or not {"name", "kind", "why"} <= set(u):
            out.append(f"unverifiable_offline entry {u!r} must be {{name, kind, why}}")
        elif u["kind"] not in UNVERIFIABLE:
            out.append(f"unverifiable_offline {u['name']!r}: kind {u['kind']!r} is not one of {sorted(UNVERIFIABLE)}")
        elif u["name"] in implemented:
            out.append(f"unverifiable_offline {u['name']!r} is an implemented check; it cannot be declared unverifiable")
    must = (sc.get("expected") or {}).get("must") or []
    mapped: dict[int, dict] = {}
    for m in sc.get("must_map") or []:
        i = m.get("must")
        if isinstance(i, int):
            if not 0 <= i < len(must):
                out.append(f"must_map names must item {i}, but there are {len(must)}")
            if i in mapped:
                out.append(f"must item {i} is mapped twice")
            mapped[i] = m
        has_assert, has_unv = bool(m.get("assert")), m.get("unverifiable") is not None
        if has_assert == has_unv:
            out.append(f"must_map entry {m.get('must', m.get('id'))!r} needs exactly one of `assert` and `unverifiable`")
        if has_unv and (m["unverifiable"] not in UNVERIFIABLE or not m.get("why")):
            out.append(f"must_map entry {m.get('must', m.get('id'))!r}: `unverifiable` must be one of {sorted(UNVERIFIABLE)} with a `why`")
        for spec in m.get("assert") or []:
            if spec.get("check") not in INTERACTION:
                out.append(f"must_map assertion {spec.get('check')!r} is not an implemented interaction check")
    for i in range(len(must)):
        if i not in mapped:
            out.append(f"expected.must[{i}] ({must[i][:50]!r}) is not mapped to an assertion or a declared unverifiable kind")
    return out


def run_must(sc: dict, c: Ctx) -> list[dict]:
    """The assertions of `must_map`, one result per assertion: {must, check, ok, why, outcome}."""
    out = []
    for m in sc.get("must_map") or []:
        for spec in m.get("assert") or []:
            r = run_all(INTERACTION, c, [spec])[0]
            out.append({"must": m.get("must", m.get("id")), "check": r["check"], "ok": r["ok"], "why": r["why"], "outcome": r["check"] in OUTCOME_CHECKS})
    return out


def classify(sc: dict, res: dict) -> tuple[str, list[str]]:
    """(status, reasons) from a run result. `res` keys: crashed, checks {name: str}, preconditions [..], interaction [..],
    contract_expect [..], must [..], dead_inputs [..], control {ran, differs: [...]}.

    FAILED: a schema problem, a failed precondition, interaction, must assertion or check, or a dead input.
    SMOKE ONLY: no precondition, or no passing outcome assertion that reached the intended path (a counter is not an outcome).
    INCONCLUSIVE: all of that holds and something still needs a model, a person or an operator.
    VALIDATED: every `must` item is mechanically asserted, none is left unverifiable, and at least one outcome assertion passed."""
    if sc.get("blocked"):
        return BLOCKED, [f"needs a mechanic that does not exist: {sc['blocked']}"]
    if sc.get("offline_drivable") is False:
        return BLOCKED, ["cannot be driven offline (needs an operator campaign or a before/after protocol)"]
    reasons: list[str] = [f"scenario schema: {p}" for p in schema_problems(sc)]
    for key, label in (("preconditions", "precondition"), ("interaction", "interaction"), ("contract_expect", "contract"), ("must", "must")):
        for r in res.get(key, []):
            if not r["ok"]:
                reasons.append(f"{label} not met: {r['check']}: {r['why']}" + (f" [must {r['must']}]" if key == "must" else ""))
    for r in res.get("dead_inputs", []):
        reasons.append(f"dead input #{r['i']} {r['input']!r}: {r['why']}")
    for n, v in res.get("checks", {}).items():
        if str(v).startswith("FAIL"):
            reasons.append(f"check {n}: {v}")
    ctl = res.get("control") or {}
    if ctl.get("ran") and sc.get("fixture") and not ctl.get("differs"):
        reasons.append("the fixture changed nothing the narrator reads (contract identical to the no-fixture control)")
    if reasons:
        return FAILED, reasons
    if not sc.get("preconditions"):
        return SMOKE, ["no precondition is declared or verified: the run proves only that it does not crash"]
    if not any(r["ok"] and r["outcome"] for r in res.get("must", [])):
        return SMOKE, ["no outcome assertion (a must item tied to what an input did) passed: the run shows the preconditions hold and nothing about the intended behaviour"]
    unv = [f"{u['name']} ({u['kind']})" for u in sc.get("unverifiable_offline") or []]
    unv += [f"must {m['must']} ({m['unverifiable']})" for m in sc.get("must_map") or [] if m.get("unverifiable")]
    if unv or sc.get("judgement", True):
        why = f"outcome assertions hold; needs a model, a person or an operator for: {', '.join(unv) if unv else 'the quality of the prose'}"
        return INCONCLUSIVE, [why]
    return VALIDATED, ["preconditions, interaction, must assertions and checks hold; at least one reached the intended path"]


def aggregate(results: list[dict]) -> dict:
    """Counts by status, and behavioural rates over VERIFIED runs only. SMOKE ONLY, FAILED and BLOCKED never enter a rate."""
    counts = {s: 0 for s in STATUSES}
    for r in results:
        counts[r["status"]] += 1
    verified = [r for r in results if r["status"] in (VALIDATED, INCONCLUSIVE)]
    checks = [v for r in verified for v in r["checks"].values()]
    return {"counts": counts, "verified_runs": len(verified),
            "behavioural_checks": {"run": len(checks), "passed": sum(1 for v in checks if v == "pass")} if verified else None,
            "excluded_from_rates": counts[SMOKE] + counts[FAILED] + counts[BLOCKED]}
