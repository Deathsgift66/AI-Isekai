"""Origins as mechanical contracts (Genesis G1; world_genesis_v1.2 §3-§6, §17.5, and the owner rulings in its appendix).

Three contracts, each small and enforced by the projector (`project._h_origin`, from rules/disciplines.json
`origin_contracts`):
* **Truck-kun**: never a class, no affinity, no weakness. Abilities only from `rank` and `taught`. Every discipline is
  learnable within its prerequisites (`disciplines.reachable`). Long-term flexibility has a concrete mechanical value,
  the recorded G1 choice: the *breadth bonus*, +1 practice point on every gain in any discipline below "skilled"
  (rules/origins.json `bonuses.truck_breadth`), inside the per-gain maximum and the daily cap.
* **Goddess**: a class chosen from a generated offer list (`classes.generate`), only by explicit acceptance of an offer
  id (the R7-I accept-by-id contract; never by keywords), then a disclosure of the class terms and the weakness in
  mechanical terms on that turn (owner ruling 4), then a confirmation on the next turn. Refusing every class is allowed
  through the standing decline offer, with the same disclosure: the character stays unclassed with ordinary skills and
  still receives exactly one weakness (owner ruling 3). A class specialises progression and never closes a discipline
  (ruling 9). After the opening, a class can be offered again only through an opportunity that cites the canon events
  establishing it; nothing schedules the goddess's return.
* **Hero**: exactly one primary affinity, drawn by the engine from the six elements with equal probability on its own
  purpose stream (`disciplines.draw_index` over `<seed>:affinity:<pc>`), persisted by `origin.affinity`, and verified
  by the projector against its key. The narrator never chooses it. The affinity opens the element's discipline and its
  domain, whose effects come from the world's magic framework: `MagicFramework`, stubbed here for G2.

Titles are presentation only: `title()` is the only reader of `titles`, and no function here or in the projector
branches on a title.

Builders return *specs* `{kind, payload, parts, changes, causes, summary}`; `stage` turns specs into full events
through `project.apply`, as the seed commit is built.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from . import classes as CLS
from . import disciplines as DSC
from . import weakness as WK
from . import weakness_compose as WC

OR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "origins.json").read_text())
ORIGIN_KINDS = DSC.ORIGIN_KINDS
DECLINE_OFFER = OR["ids"]["decline"]


def title(origin_kind: str) -> dict:
    """Presentation only (§2.1): the selection-screen title and subtitle. Nothing mechanical reads it."""
    return dict(OR["titles"][origin_kind])


def spec(kind: str, payload: dict, parts=(), changes=(), causes=None, summary: str = "", vis: str = "private",
         salience: int = 2) -> dict:
    return {"kind": kind, "payload": payload, "parts": list(parts), "changes": [tuple(c) for c in changes],
            "causes": list(causes or []), "summary": summary, "vis": vis, "salience": salience}


def stage(state: dict, specs: list, turn: int, t: int, recorded_at: str = "2026-11-05T00:00:00Z") -> tuple[dict, list]:
    """Full events for `specs`, each applied through `project.apply` on a staged copy (raises on the first refusal)."""
    from . import project
    events = []
    for s in specs:
        seq = state["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": t, "t_end": t, "kind": s["kind"],
             "participants": [{"id": i, "role": r} for i, r in s["parts"]],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in s["changes"]],
             "visibility": s["vis"], **project.stamp(), "recorded_at": recorded_at, "summary": s["summary"][:160],
             "salience": s["salience"], "payload": s["payload"]}
        if s["causes"]:
            e["causes"] = s["causes"]
        state = project.apply(state, e)
        events.append(e)
    return state, events


def _row(state: dict, pc_id: str) -> dict:
    return (state.get("origins") or {}).get(pc_id) or {}


# ---------- the contract ----------

def contract(pc_id: str, origin_kind: str, title_id: str | None = None, patron: str | None = None) -> dict:
    if origin_kind not in ORIGIN_KINDS:
        raise ValueError(origin_kind)
    p = {"step": "contract", "entity": pc_id, "origin_kind": origin_kind, "title_id": title_id or origin_kind}
    if patron:
        p["patron"] = patron
    return spec("origin", p, [(pc_id, "actor")], [(pc_id, "origin_kind", "set", None, origin_kind)],
                summary="the PC's origin is fixed")


def draw_affinity(seed: str, pc_id: str) -> tuple[str, dict]:
    """The engine's draw: one of the six elements, each with probability exactly 1/6. Never a model, never the narrator."""
    key = DSC.affinity_key(seed, pc_id)
    idx = DSC.draw_index(key, len(DSC.ELEMENTS))
    return DSC.ELEMENTS[idx], {"key": key, "index": idx}


def affinity(state: dict, seed: str, pc_id: str, t: int) -> dict:
    element, draw = draw_affinity(seed, pc_id)
    pc = state["entities"][pc_id]
    changes = [(pc_id, "affinity", "set", None, {"element": element, "since": t}),
               (pc_id, f"disciplines.{element}", "set", None, DSC.DC["affinity_start_points"])]
    changes += [(pc_id, f"abilities.{a}", "set", None, {"source": "affinity", "since": t, "by": "affinity"})
                for a in DSC.affinity_abilities(element) if not DSC.stored(pc, a)]
    return spec("origin", {"step": "affinity", "entity": pc_id, "element": element, "draw": draw}, [(pc_id, "actor")],
                changes, summary=f"the PC's affinity is {element}")


def catalogue(pc_id: str, rows: list, patron: str | None = None, opportunity: str | None = None) -> dict:
    p = {"step": "catalogue", "entity": pc_id, "classes": rows}
    if patron:
        p["patron"] = patron
    if opportunity:
        p["opportunity"] = opportunity
    return spec("origin", p, [(pc_id, "target")] + ([(patron, "actor")] if patron else []), summary="classes are offered")


def _next_offer(state: dict, pc_id: str, extra: int = 0) -> str:
    return OR["ids"]["offer"].format(n=len(_row(state, pc_id).get("offers") or {}) + 1 + extra)


def offers(state: dict, pc_id: str, rows: list, opportunity: str | None = None, patron: str | None = None,
           with_decline: bool = True) -> list:
    """One standing class offer per catalogue row, plus (at the opening) the standing offer to go on without a class."""
    out = []
    for i, r in enumerate(rows):
        p = {"step": "offer", "entity": pc_id, "offer_id": _next_offer(state, pc_id, i), "offer_kind": "class",
             "class_id": r["class_id"]}
        if opportunity:
            p["opportunity"] = opportunity
        out.append(spec("origin", p, [(pc_id, "target")] + ([(patron, "actor")] if patron else []), summary="a class is offered"))
    if with_decline and not opportunity and DECLINE_OFFER not in (_row(state, pc_id).get("offers") or {}):
        out.append(spec("origin", {"step": "offer", "entity": pc_id, "offer_id": DECLINE_OFFER, "offer_kind": "decline"},
                        [(pc_id, "target")], summary="going on without a class is offered"))
    return out


def begin(state: dict, seed: str, pc_id: str, origin_kind: str, t: int, patron: str | None = None,
          title_id: str | None = None) -> list:
    """The origin's opening specs, applied in order: the contract, then the Hero's affinity or the Goddess's catalogue and
    standing offers. Truck-kun has nothing more: no class, no affinity, no weakness."""
    out = [contract(pc_id, origin_kind, title_id, patron)]
    if origin_kind == "hero":
        out.append(affinity(state, seed, pc_id, t))
    elif origin_kind == "goddess":
        rows = CLS.generate(seed, "opening")
        out.append(catalogue(pc_id, rows, patron))
        st = {"origins": {pc_id: {"offers": {}}}}
        out += offers(st, pc_id, rows, patron=patron)
    return out


def live_offers(state: dict, pc_id: str) -> list:
    """The PC's live origin offers in the shape `interpret.candidates(offers=...)` takes: accepted only by id."""
    row = _row(state, pc_id)
    out = []
    for oid, o in sorted((row.get("offers") or {}).items()):
        if o["status"] != "live" or (o.get("opportunity") and row["opportunities"].get(o["opportunity"], {}).get("status") != "live"):
            continue
        by = (row["opportunities"].get(o["opportunity"]) or {}).get("source") if o.get("opportunity") else row.get("patron")
        out.append({"id": oid, "npc": by or "", "offer_kind": "origin_" + o["offer_kind"], "class_id": o.get("class_id")})
    return out


# ---------- reading an acceptance (§17.5 step 3; R7-I accept-by-id) ----------

def read_acceptance(it, state: dict, pc_id: str) -> tuple[str | None, str]:
    """The live offer id a validated `Interpretation` explicitly accepts, or (None, why not). Code checks every guard; a
    keyword alone never gets here (the rule provider sets `accepts` only for a bare acceptance with exactly one offer from
    the listener), and passing this guard only opens the disclosure: binding needs a confirmation on the next turn."""
    from . import interpret as INT
    acc = OR["accept"]
    live = {o["id"]: o for o in live_offers(state, pc_id)}
    if it is None or it.accepts is None:
        return None, "no_acceptance"
    if it.accepts not in live:
        return None, "not_a_live_offer"
    a = INT.primary(it)
    if a is None or a.act != acc["act"] or a.force != acc["force"]:
        return None, "not_a_literal_accept"
    if a.target != "addressee" or a.conf < INT.FLOORS["authorise"]:
        return None, "not_addressed_or_unsure"
    if any(c.mode in acc["bad_claim_modes"] for c in it.claims):
        return None, "hypothetical_or_denied"
    if not INT._outside_quotes(it.text, a.span or it.text):
        return None, "quoted"
    if it.clarification.needed:
        return None, "clarification_pending"
    return it.accepts, "ok"


# ---------- disclosure before binding (owner ruling 4) ----------

def class_row(state: dict, pc_id: str, class_id: str) -> dict:
    return next(r for r in _row(state, pc_id)["catalogue"] if r["class_id"] == class_id)


def class_terms(row: dict) -> str:
    """The class's terms in mechanical words, written by code."""
    syn = row["synergy"]
    return (f"{row['name']}: core {', '.join(row['core'])} start at {row['proficiency']} practice points and gain "
            f"+{row['rate_bonus']} per practice; techniques {', '.join(row['techniques'])}"
            + (f"; {syn['to']} gains +1 once {syn['from']} reaches rank {syn['min_rank']}" if syn else "")
            + ". Permanent. It closes no discipline.")


def disclose(state: dict, seed: str, pc_id: str, offer_id: str, composer=None, history=None) -> tuple[dict, dict]:
    """(spec, meta): the disclosure for an accepted offer. For a Goddess PC with no weakness yet, the weakness is composed
    now (provider, then the validator, then the procedural fallback), and its mechanical terms are disclosed with the
    class terms BEFORE any binding. Same class, same weakness: the composition is keyed by (seed, PC, class), so
    accepting and refusing in turn cannot fish for a better one."""
    row = _row(state, pc_id)
    o = row["offers"][offer_id]
    pc = state["entities"][pc_id]
    cls = class_row(state, pc_id, o["class_id"]) if o["offer_kind"] == "class" else None
    rec, meta = None, {"provider": None}
    if DSC.CONTRACTS[row["kind"]]["weakness"] and pc.get("weakness") is None:
        req = WC.ComposeRequest(seed=seed, pc_id=pc_id, scope=cls["class_id"] if cls else "character",
                                class_id=cls["class_id"] if cls else None, core=list(cls["core"]) if cls else [],
                                history=list(history or []))
        rec, meta = WC.compose(req, composer)
    did = OR["ids"]["disclosure"].format(n=len(row.get("disclosures") or {}) + 1)
    p = {"step": "disclose", "entity": pc_id, "disclosure_id": did, "offer_id": offer_id, "weakness": rec,
         "terms": WK.mechanics_text(rec) if rec else None}
    meta = dict(meta, disclosure_id=did, class_terms=class_terms(cls) if cls else "No class: ordinary skills only.",
                weakness_terms=p["terms"])
    return spec("origin", p, [(pc_id, "target")], summary="the terms are disclosed"), meta


def pending(disclosure_event: dict) -> dict:
    """The confirmation token a turn keeps after a disclosure (store meta in G4; cleared on reopen): bound to the
    disclosure id, its offer and the head seq it was written at."""
    p = disclosure_event["payload"]
    return {"disclosure_id": p["disclosure_id"], "offer_id": p["offer_id"], "seq": disclosure_event["seq"],
            "turn": disclosure_event["turn"]}


def confirm(state: dict, pc_id: str, token: dict | None, text: str, turn: int, t: int) -> dict | None:
    """The binding spec when, and only when, the line is a bare confirmation (agency.is_confirmation) on the very turn
    after the disclosure, with the pending token intact (a reopen clears it) and the disclosure still the live one.
    Anything else binds nothing and returns None."""
    from . import agency as AG
    if not token or not AG.is_confirmation(text):
        return None
    row = _row(state, pc_id)
    d = (row.get("disclosures") or {}).get(token["disclosure_id"])
    if not d or d["status"] != "live" or d["seq"] != token["seq"] or turn != d["turn"] + 1 or d["offer_id"] != token["offer_id"]:
        return None
    o = row["offers"].get(d["offer_id"])
    if not o or o["status"] != "live":
        return None
    pc = state["entities"][pc_id]
    auth = {"accept_turn": d["turn"], "confirm_turn": turn}
    changes = [(pc_id, "weakness", "set", None, d["weakness"])] if d["weakness"] is not None else []
    if o["offer_kind"] == "decline":
        changes.append((pc_id, "origin_state", "set", None, "unclassed"))
        return spec("origin", {"step": "decline", "entity": pc_id, "offer_id": d["offer_id"],
                               "disclosure_id": token["disclosure_id"], "auth": auth}, [(pc_id, "actor")], changes,
                    summary="the PC goes on without a class")
    cr = class_row(state, pc_id, o["class_id"])
    rec = {k: cr[k] for k in ("class_id", "name", "core", "techniques", "proficiency", "rate_bonus", "synergy")}
    changes.append((pc_id, "class", "set", None, dict(rec, since=t, offer_id=d["offer_id"])))
    changes += [(pc_id, f"abilities.{a}", "set", None, {"source": "class", "since": t, "by": cr["class_id"]})
                for a in cr["techniques"] if not DSC.stored(pc, a)]
    for dd in cr["core"]:
        if DSC.points(pc, dd) < cr["proficiency"]:
            root = "skills" if DSC.is_skill(dd) else "disciplines"
            changes.append((pc_id, f"{root}.{dd}", "set", (pc.get(root) or {}).get(dd), cr["proficiency"]))
    return spec("origin", {"step": "bind_class", "entity": pc_id, "offer_id": d["offer_id"], "class_id": cr["class_id"],
                           "disclosure_id": token["disclosure_id"], "auth": auth}, [(pc_id, "actor")], changes,
                summary=f"the PC takes the class {cr['name']}")


# ---------- a later class: only through an established opportunity (owner ruling 3) ----------

def opportunity(state: dict, pc_id: str, source: str, causes: list, reason: str = "") -> dict:
    """An opportunity to take a class later, established by canon: `causes` are the codes of the events that make it
    real (a shrine found, a teacher met, a quest's outcome). The projector refuses one without causes, and refuses any
    class offer after the opening that is not tied to a live opportunity. Nothing here schedules anyone's return."""
    row = _row(state, pc_id)
    oid = OR["ids"]["opportunity"].format(n=len(row.get("opportunities") or {}) + 1)
    return spec("origin", {"step": "opportunity", "entity": pc_id, "opportunity_id": oid, "source": source,
                           "reason": reason[:200]}, [(pc_id, "target"), (source, "actor")], causes=causes,
                summary="a chance at a class appears")


# ---------- progression bonuses (read by progression.practice_gain for PCs with an origin) ----------

def bonus(pc: dict, discipline: str) -> int:
    """Extra practice per gain from the PC's origin, class or affinity; 0 for any character without an origin (every
    pre-Genesis campaign), so today's practice gains are unchanged."""
    kind = pc.get("origin_kind")
    if not kind:
        return 0
    b, r = OR["bonuses"], DSC.rank(pc, discipline)
    total = 0
    if kind == "truck" and r < b["truck_breadth"]["below_rank"]:
        total += b["truck_breadth"]["gain"]
    cls = pc.get("class")
    if cls:
        if discipline in cls["core"]:
            total += cls["rate_bonus"]
        syn = cls.get("synergy")
        if syn and discipline == syn["to"] and DSC.rank(pc, syn["from"]) >= syn["min_rank"]:
            total += b["class_synergy"]["gain"]
    if (pc.get("affinity") or {}).get("element") == discipline:
        total += b["hero_affinity"]["gain"]
    return min(b["max_total"], total)


# ---------- the magic framework seam (G2) ----------

class MagicFramework(Protocol):
    """The world's magic framework (spec §8.3 S4; combat §15): per-element domains whose applications compile to existing
    carriers. G2 builds it as a canon `framework` entity; G1 only reads through this interface."""

    def domain(self, element: str) -> dict: ...

    def applications(self, element: str) -> list: ...


class StubFramework:
    """No framework exists yet: every domain is present but empty, and an invocation is refused with a free clarify."""
    status = "pending_g2"

    def domain(self, element: str) -> dict:
        if element not in DSC.ELEMENTS:
            raise KeyError(element)
        return {"element": element, "status": self.status, "applications": []}

    def applications(self, element: str) -> list:
        return []

    def invoke(self, element: str, application: str) -> dict:
        return {"ok": False, "reason": "no_framework", "clarify": True}


def domain(state: dict, pc_id: str, framework: MagicFramework | None = None) -> dict | None:
    """The PC's affinity domain, as the framework defines it (None without an affinity). Its effects derive from the
    framework, never from the affinity record itself."""
    aff = state["entities"][pc_id].get("affinity")
    if not aff:
        return None
    return dict((framework or StubFramework()).domain(aff["element"]), rank=DSC.rank(state["entities"][pc_id], aff["element"]))
