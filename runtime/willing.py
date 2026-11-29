"""Willingness, patience and one affective stance (Round 6 batch B: HUM-01/02/03/04/09/11/12, PIPE-08, CNV-07/11).

Everything here is read-side. It is derived at plan time from canon (the relationship axes and the portrait stage,
traits, slant, values, felt emotion) and from the conversation history that the speech plan already receives.
Nothing is stored, and no seed draw order changes.

- `stance()` is the one relationship-and-affect summary for an NPC toward the PC. The plan's act, its `mood`, the
  reference sheet's "visibly" and the feelings answer all read it, so they cannot disagree (PIPE-08).
- `willing()` decides whether an NPC opens up on a personal subject to this asker (HUM-01). Below the bar the plan
  uses the existing acts `deflect` and `refuse`, with a stated reason.
- `patience()` and `spent()` give a per-NPC budget of questions in one sitting, and what this sitting has used of
  it. When the budget runs out, the plan ends the talk with a stated reason (HUM-02).
- `can_confide()` is the secret gate (HUM-04). Trust earned by the clock alone counts only up to a cap, the bond must
  be warm, and no grudge may be live.
- `heat()` and `repair()` give a conversation an arc: arguments escalate, apologies land, and "no, I meant X"
  re-targets the question (CNV-11, CNV-07).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

from . import affect as AFF
from . import personality as PER
from . import relationships as REL


def _wr() -> dict:
    from .speech import SR
    return SR["willing"]


NEGATIVE = ("anger", "resentment", "contempt", "suspicion")


@dataclass(frozen=True)
class Stance:
    stage: str
    tone: str                         # warm | neutral | cool | hostile
    grudge: tuple | None              # (emotion, intensity) of the strongest negative feeling toward the PC, if not faint
    resentment: int                   # the relationship axis
    score: float                      # willingness to open up to the PC, before the subject's bar


def _values(npc: dict) -> set[str]:
    """Held values, plus the one the NPC acts on when it says otherwise (psychology.contradiction, HUM-12)."""
    psy = npc.get("psychology") or {}
    out = set(psy.get("values") or [])
    m = re.search(r"acts on (\w+)", psy.get("contradiction") or "")
    if m:
        out.add(m.group(1))
    return out


def grudge(state: dict, npc_id: str, pc: str, t: int) -> tuple | None:
    """The strongest negative feeling the NPC holds toward the PC, when it is more than faint."""
    live = _wr()["grudge_at"]
    for e, i, tgt in AFF.felt(state, npc_id, t, pc):
        if e in NEGATIVE and tgt == pc and i >= live:
            return (e, round(i))
    return None


def _grudge_cost(state: dict, npc_id: str, pc: str, t: int) -> float:
    """What the strongest negative feeling toward the PC takes off willingness: nothing up to `grudge_at`, then a ramp to
    `grudge_cost_max` at full intensity, so a hair more anger is a hair less willingness (R7 BEH7-08: it was a 0.5 step)."""
    WR = _wr()
    top = max((i for e, i, tgt in AFF.felt(state, npc_id, t, pc) if e in NEGATIVE and tgt == pc), default=0.0)
    return WR["grudge_cost_max"] * max(0.0, top - WR["grudge_at"]) / max(1e-9, 100.0 - WR["grudge_at"])


def stance(w, npc: dict, por: dict | None = None) -> Stance:
    """One summary of how this NPC stands toward the PC now: the stage, a tone, the live grudge and a willingness score."""
    from . import portrait as POR
    WR = _wr()
    st = w.state
    if por is None:
        por = w.portrait(npc["id"]) if getattr(w, "portrait", None) else POR.describe(st, npc["id"], w.pc, None, w.region)
    stage = por["stage"]
    ax = REL.axes(st, npc["id"], w.pc)
    g = grudge(st, npc["id"], w.pc, w.now)
    tr = PER.traits(npc, w.seed)
    slant = (npc.get("psychology") or {}).get("slant", "neutral")
    AW = WR["axis_weights"]                              # one function of the five axes, each counted once (R7 BEH7-07)
    parts = {"stage": WR["stage_score"].get(stage, 0.0),
             "affection": AW["affection"] * ax["affection"],
             "trust": AW["trust"] * ax["trust"] if ax["trust"] >= 0 else AW["trust_loss"] * ax["trust"],
             "respect": AW["respect"] * ax["respect"],
             "resentment": -AW["resentment"] * max(0, ax["resentment"]),
             "fear": -AW["fear"] * max(0, ax["fear"]),
             "sociability": WR["trait_weights"]["sociability"] * tr["sociability"],
             "caution": WR["trait_weights"]["caution"] * tr["caution"], "warmth": WR["trait_weights"]["warmth"] * tr["warmth"],
             "slant": WR["slant_score"].get(slant, 0.0),
             "grudge": -_grudge_cost(st, npc["id"], w.pc, w.now)}
    vals = _values(npc)
    for v, rule in WR["value_terms"].items():          # values raise willingness as well as lower it (HUM-12)
        if v in vals and (not rule.get("stages") or stage in rule["stages"]):
            parts[f"value:{v}"] = rule["score"]
    score = round(sum(parts.values()), 3)
    if stage in WR["hostile_stages"] or (g and g[1] >= AFF.AF["nudge_at"]):
        tone = "hostile"
    elif stage in WR["cool_stages"] or g or ax["resentment"] >= 1:
        tone = "cool"
    elif stage in WR["warm_stages"]:
        tone = "warm"
    else:
        tone = "neutral"
    return Stance(stage, tone, g, ax["resentment"], score)


# ---------- disclosure ----------

def willing(s: Stance, subject: str) -> bool:
    """Does this NPC open up on this subject to the PC? Each subject has its own bar (rules/speech.json willing.bar)."""
    return s.score >= _wr()["bar"].get(subject, -9)


def decline(w, npc: dict, s: Stance, subject: str) -> tuple[str, str]:
    """(act, say) for a personal subject the NPC will not open up on, with a reason that fits who is asking."""
    WR = _wr()
    tr = PER.traits(npc, w.seed)
    if s.tone == "hostile" or s.stage in WR["hostile_stages"]:
        why = WR["decline_reasons"]["enemy"]
    elif s.tone == "cool":
        why = WR["decline_reasons"]["cool"]
    elif s.stage in ("stranger", "acquaintance", "customer"):
        why = WR["decline_reasons"]["stranger"]
    else:
        why = WR["decline_reasons"]["private"]
    blunt = s.tone == "hostile" or tr["assertiveness"] >= WR["blunt_assertiveness"] or (npc.get("psychology") or {}).get("slant") == "suspicious"
    what = WR["subject_words"].get(subject, "that")
    return ("refuse" if blunt else "deflect"), f"will not talk about {what}: {why}"


# ---------- secrets ----------

def confide_trust(state: dict, npc_id: str, pc: str, rows=None) -> int:
    """Trust as it counts for a secret: what the NPC started with, plus one for each deed the PC has done for them that
    shows trustworthiness (`earned_deeds`), plus whatever else came (the clock, time together, gifts and payments,
    courtesies, a loan repaid at once) only up to `clock_trust_cap` in all (R7 BEH7-02/10). Trust is attributed to
    deeds, not to the kind of whichever event came before a relate: the state keeps only each axis's top reasons, so
    the deeds themselves are the record, read from the event log and index (`deed_rows`, D9). `rows` are those
    index rows; without them only the deeds the state itself records (promises, confided secrets) count."""
    rel = state["relationships"].get(f"{npc_id}|{pc}")
    if not rel:
        return 0
    cap = _wr()["clock_trust_cap"]
    if rel["trust"] <= cap:
        return rel["trust"]
    net = sum(r["delta"] for r in state.get("relate_log", []) if r["a"] == npc_id and r["b"] == pc and r["axis"] == "trust")
    start = rel["trust"] - net                              # trust the NPC began with (kin and old friends), never earned from the PC
    return min(rel["trust"], start + earned_deeds(state, npc_id, pc, rows) + cap)


def _deed_classes() -> tuple[str, ...]:
    E = _wr()["earned"]
    return tuple(dict.fromkeys(E["rescue"]["classes"] + E["help"]["classes"] + E["kindness"]["classes"] + E["threat_classes"]))


def deed_rows(db, npc_id: str, pc: str) -> list[tuple[int, int, str, str]]:
    """(seq, t_start, memory class, the PC's role) of every event of a deed class that both the PC and this NPC are in
    and in which the NPC did not act, from the index (event, event_entity and memory_class, D9): what the PC did to or
    for them. One indexed join, read only when a secret is asked."""
    cls = _deed_classes()
    q = ("SELECT e.seq, e.t_start, mc.cls, a.role FROM event_entity a JOIN event_entity b ON b.seq = a.seq AND b.entity_id = ? "
         "JOIN event e ON e.seq = a.seq JOIN memory_class mc ON mc.seq = a.seq "
         f"WHERE a.entity_id = ? AND b.role != 'actor' AND mc.cls IN ({','.join('?' * len(cls))}) ORDER BY e.seq")
    return [tuple(r) for r in db.execute(q, (npc_id, pc, *cls)).fetchall()]


def _kept_promises(state: dict, npc_id: str, pc: str) -> int:
    """Promises the PC made to this NPC that were held at least `earned.min_hold_days` and then kept."""
    hold = _wr()["earned"]["min_hold_days"] * 1440
    events, n = state.get("events", []), 0
    from . import project
    for item in state.get("open_items", {}).values():
        if item.get("kind") != "promise" or item.get("status") != "fulfilled" or item.get("holder") != pc or item.get("counterparty") != npc_id:
            continue
        made, kept = item.get("event_seq"), None
        atom = project.find_atom(state, item["code"]) if item.get("code") else None
        if atom is not None:
            kept = atom["valid_from"]                       # the status atom opened by the fulfil: when it was kept
        if made is None or made >= len(events) or kept is None:
            continue
        if kept - events[made]["t_start"] >= hold:
            n += 1
    return n


def _broken_promises(state: dict, npc_id: str, pc: str) -> int:
    """Promises the PC broke to this NPC while both lived: a promise that lapsed because its other party died is not a
    broken word (D1: the death rule closes it), so a dead counterparty's items are not counted."""
    if state["entities"].get(npc_id, {}).get("status", "alive") != "alive":
        return 0
    return sum(1 for i in state.get("open_items", {}).values()
               if i.get("kind") == "promise" and i.get("status") == "broken" and i.get("holder") == pc and i.get("counterparty") == npc_id)


def secrets_kept(state: dict, npc_id: str, pc: str, min_days: float = 0, within: float | None = None) -> tuple[list[dict], int]:
    """(the secrets this NPC confided to the PC that the PC still keeps, held at least `min_days`; how many the PC passed
    on), read from the beliefs: a secret-sensitivity claim the PC holds `told_by:<npc>`; passed on when anyone holds it
    `told_by:<pc>`. With `within` days, only beliefs up to min_days + within old are read (a scan that stops early)."""
    claims = state.get("claims", {})
    now, kept, spread = state["clock"], [], 0
    told = {}
    for b in reversed(state.get("beliefs", [])):
        if within is not None and now - b["valid_from"] > (min_days + within) * 1440:
            break
        c = claims.get(b["claim_id"])
        if b["holder_id"] == pc and b["source_kind"] == f"told_by:{npc_id}" and c and c.get("sensitivity") == "secret" and b["valid_to"] is None:
            told[b["claim_id"]] = b
    if not told:
        return [], 0
    passed = {b["claim_id"] for b in state.get("beliefs", []) if b["source_kind"] == f"told_by:{pc}" and b["claim_id"] in told}
    for cid, b in told.items():
        if cid in passed:
            spread += 1
        elif now - b["valid_from"] >= min_days * 1440:
            kept.append(b)
    return kept, spread


def deeds(state: dict, npc_id: str, pc: str, rows=None) -> dict:
    """What the PC has done to earn this NPC's trust, counted (D9). Promises kept after a hold and confided secrets kept
    come from the state; rescues, help, sustained kindness and threats come from the index `rows` (`deed_rows`).
    One deed per game day across the rescue and help kinds (a cheap deed the same day earns nothing more), `max_deeds`
    in all, and unreliability and coercion take deeds away."""
    E = _wr()["earned"]
    rows = list(rows or ())
    secret, spread = secrets_kept(state, npc_id, pc, E["secret"]["hold_days"])
    used: set[int] = set()
    out = {"promise": _kept_promises(state, npc_id, pc), "secret": len(secret)}

    def days(classes) -> list[int]:
        return sorted({t // 1440 for _s, t, cls, role in rows if cls in classes and role == "actor"} - used)
    for kind in ("rescue", "help"):
        ds = days(E[kind]["classes"])
        out[kind] = len(ds)
        used.update(ds)
    out["kindness"] = len(days(E["kindness"]["classes"])) // E["kindness"]["days"]
    threats = len({t // 1440 for _s, t, cls, role in rows if cls in E["threat_classes"] and role == "actor"})
    gross = sum(out.values())
    broken = _broken_promises(state, npc_id, pc)
    out |= {"broken": broken, "spread": spread, "threat_days": threats}
    net = gross - E["cancel"]["broken"] * broken - E["cancel"]["spread"] * spread - E["cancel"]["threat_day"] * threats
    out["earned"] = max(0, min(E["max_deeds"], net))
    return out


def earned_deeds(state: dict, npc_id: str, pc: str, rows=None) -> int:
    """How many deeds count as earned trust (`deeds`): a promise to this NPC held at least `earned.min_hold_days` and then
    kept is one; so is a rescue, real help, sustained kindness or a secret kept (D9). A loan repaid in the turn it was
    made, or on the same day, is not a deed: it cost the PC nothing and showed nothing."""
    return deeds(state, npc_id, pc, rows)["earned"]


def coerced(w, npc_id: str, history: list[dict]) -> bool:
    """RV6-04: coercion is a property of the sitting, not of one line. A threat (or a veiled one) anywhere in this
    sitting, apology or not, or a speaker who is afraid of the PC right now, means nothing private is confided for the
    rest of it. Earlier lines are read with the same threat reader as the current one (social.threat_read, RF2), and
    the stored act counts too."""
    from . import social as SOC
    from .speech import veiled
    for h in _recent(w, history):
        if h["speaker"] != w.pc:
            continue
        text = h.get("text") or ""
        if h.get("act") == "threat" or (text and (SOC.threat_read(text) or veiled(text))):   # RF2's one threat reader
            return True
    return any(e == "fear" and tgt == w.pc and i >= AFF.AF["nudge_at"] for e, i, tgt in AFF.felt(w.state, npc_id, w.now, w.pc))


def confide_need(w, npc_id: str, need: float, claim: dict | None = None) -> int:
    """The trust this person needs to confide this secret (R7 BEH7-09): the base `need`, more for the careful and the
    close-mouthed and less for the talkative, more for a value they hold (pride), more for a fear the secret would touch
    (a man afraid of being found out, a guilty secret) and for a shameful kind, within [confide.min, confide.cap].
    `claim` is the secret itself ({kind, sensitivity}); without it only who is asked counts."""
    C = _wr()["confide"]
    npc = w.state["entities"][npc_id]
    tr = PER.traits(npc, w.seed)
    add = sum(wt * tr[k] for k, wt in C["traits"].items())
    add += sum(C["values"].get(v, 0.0) for v in _values(npc))
    if claim:
        kind = claim.get("kind")
        add += C["kind"].get(kind, 0.0)
        fears = (npc.get("psychology") or {}).get("fears") or []
        add += C["fear_step"] * sum(1 for f in fears if kind in C["fears"].get(f, ()))
    return max(_wr()["clock_trust_cap"] + 1, min(C["cap"], math.ceil(need + add - 0.5)))      # to the nearest whole step, a half rounds down


def can_confide(w, npc_id: str, need: int, coerced: bool = False, claim: dict | None = None) -> tuple[bool, str]:
    """The secret gate (HUM-04): no threat or veiled threat in the asking, enough trust that was earned (not merely
    waited for) for this person and this secret (`confide_need`), a warm bond, and no live grudge. A secret is confided,
    never extracted."""
    if coerced:
        return False, "coerced"
    WR = _wr()
    st = w.state
    ax = REL.axes(st, npc_id, w.pc)
    rows = w.deed_rows(npc_id) if getattr(w, "deed_rows", None) else None
    if confide_trust(st, npc_id, w.pc, rows) < confide_need(w, npc_id, need, claim):
        return False, "trust"
    if ax["affection"] < WR["confide_min_affection"]:
        return False, "affection"
    if ax["resentment"] > 0 or grudge(st, npc_id, w.pc, w.now):
        return False, "grudge"
    return True, ""


# ---------- patience ----------

ASKING = ("question", "ask_where", "ask_price", "ask_name", "ask_memory", "request", "statement", "offer")
COURTESY = ("thanks", "flattery", "apology", "forgive", "condolence")


def sitting(w, history: list[dict]) -> list[dict]:
    """This sitting: the newest run of lines with no pause longer than `conversation.gap_minutes`, the newest within that
    of now (the definition speech.conversation uses, so patience, heat, coercion and the loop all read the same
    sitting; R7 BEH7-12). Not a sliding window: asking, waiting a while and asking again is one sitting if no pause
    passes the gap, and a pause past it starts a new one."""
    from .speech import SR
    C = SR["conversation"]
    out, t_next = [], w.now
    for h in reversed(history):
        t = h.get("t", t_next)
        if t_next - t > C["gap_minutes"]:
            break
        out.append(h)
        t_next = t
    return list(reversed(out))[-C["cap"]:]


_recent = sitting


TELLING = ("statement",)


def _cost(act: str | None) -> float:
    """A question costs one; a statement (the PC telling their own story) asks less of the listener and costs half."""
    return _wr()["patience"]["statement_cost"] if act in TELLING else 1.0 if act in ASKING else 0.0


def spent(w, history: list[dict], p_act: str) -> float:
    """How much of the NPC's patience this sitting has used: the PC's asking lines in this conversation (the whole
    sitting, not its newest lines), this one included. A courtesy gives one back, once a sitting: thanks between every
    question does not make anyone endlessly patient (RV6-14)."""
    n, refunded, run = 0.0, False, 0
    step = _wr()["patience"]["monologue_step"]
    for h in _recent(w, history):
        if h["speaker"] != w.pc:
            continue
        run = run + 1 if h.get("act") in TELLING else 0   # S25: an unbroken run of the PC's own telling (nothing asked of the
        if h.get("act") in ASKING:                        # listener, no courtesy to them) wears on them more with each line
            n += _cost(h.get("act")) + step * max(0, run - 1)
        elif h.get("act") in COURTESY and not refunded and n > 0:
            n, refunded = max(0.0, n - 1), True
    run = run + 1 if p_act in TELLING else 0
    return n + _cost(p_act) + step * max(0, run - 1)


def _telling(w, history: list[dict], p_act: str) -> bool:
    """The PC has mostly been telling, not asking, this sitting (so 'enough questions' is the wrong reason)."""
    acts = [h.get("act") for h in _recent(w, history) if h["speaker"] == w.pc and h.get("act") in ASKING] + [p_act]
    return sum(a in TELLING for a in acts) * 2 > len(acts)


def on_duty(npc: dict, t: int) -> bool:
    """Is this hour part of the NPC's working day, by their role's timetable (place.json timetable, the off-screen
    routine's own hours)? An innkeeper or a watchman works the night; a stallholder rests (RV6-14)."""
    from . import calendar as cal
    from .place import PLC
    tt = PLC["timetable"]
    return tt["roles"].get(npc.get("role") or "", tt["default"]).get(cal.date(t)["part"], "post") == "post"


def _mood(w, npc: dict) -> int:
    """-1 when a strong unpleasant feeling (grief, anger, fear...) is on the NPC now, +1 for a strong pleasant one, else 0."""
    strong = [AFF.EM.get(e, {}).get("valence", 0) for e, i, _ in AFF.felt(w.state, npc["id"], w.now, None) if i >= AFF.AF["nudge_at"]]
    return -1 if any(v < 0 for v in strong) else 1 if any(v > 0 for v in strong) else 0


def patience(w, npc: dict, s: Stance) -> tuple[int, str]:
    """(budget, reason) for questions in one sitting, from temperament (sociability, warmth, temper), the bond, the mood
    and the hour."""
    from . import calendar as cal
    from .autonomy import AU
    from . import social as SOC
    WR = _wr()
    P = WR["patience"]
    tr = PER.traits(npc, w.seed)
    slant = (npc.get("psychology") or {}).get("slant", "neutral")
    mood = _mood(w, npc)
    b = P["base"] + P["sociability"] * tr["sociability"] + P["warmth"] * tr["warmth"] - P["temper"] * max(0, tr["temper"])
    b += P["tone"].get(s.tone, 0) + P["slant"].get(slant, 0) - P["rank"] * max(0, SOC.rank(npc) - 1)
    b += P["mood"]["negative"] if mood < 0 else P["mood"]["positive"] if mood > 0 else 0
    reason = "busy"
    night = cal.date(w.now)["part"] in AU["night_parts"]
    if night and not on_duty(npc, w.now):                 # the hours they would be resting, not every night role by name
        b *= P["night_factor"]
        reason = "tired"
    elif tr["sociability"] <= -1 or tr["temper"] >= 2 or mood < 0:
        reason = "weary"
    if slant == "suspicious" or s.tone in ("cool", "hostile"):
        reason = "wary"
    return max(P["min"], int(b + 0.5)), reason


def wears_out_now(w, npc: dict, s: Stance, history: list[dict]) -> bool:
    """The sitting was within the NPC's patience before this line: this is the line that wears it out (S25)."""
    return spent(w, history, None) <= patience(w, npc, s)[0]


def out_of_patience(w, npc: dict, s: Stance, history: list[dict], p_act: str) -> tuple[str, str] | None:
    """(act, say) when this question is one more than the NPC will take in one sitting, else None."""
    budget, reason = patience(w, npc, s)
    if spent(w, history, p_act) <= budget:
        return None
    act = "refuse" if reason == "wary" else "leave"
    if _telling(w, history, p_act):
        reason = "listened" if reason != "tired" else reason   # a story told is not "enough questions" (RV6-14), from the wary too
    say = _wr()["patience"]["say"][reason]
    return act, say


# ---------- the arc of a conversation ----------

HOSTILE_PC = ("insult", "threat")
HOSTILE_ACTS = ("rebuke", "refuse", "warn", "doubt", "confront", "leave")


def heat(w, history: list[dict], p_act: str) -> int:
    """The PC's hostile lines in this sitting, this one included (CNV-11). The first apology or thanks after a quarrel
    cools it; later ones do not, so insult-apology-insult-apology is not a free loop (R7 BEH7-03, INV-8): like a courtesy
    giving a question back, an apology wipes the slate once a sitting."""
    n, cooled = 0, False
    for h in sitting(w, history):
        if h["speaker"] != w.pc:
            continue
        if h.get("act") in HOSTILE_PC:
            n += 1
        elif h.get("act") in ("apology", "thanks", "forgive") and n > 0 and not cooled:
            n, cooled = 0, True
    return n + (1 if p_act in HOSTILE_PC else 0)


def apology_reply(w, npc_id: str, history: list[dict], s: Stance) -> str:
    """How an apology lands: after a quarrel in this sitting, repeated, against an old grudge, or for nothing."""
    WR = _wr()["apology"]
    lines = [h for h in _recent(w, history) if h["speaker"] == w.pc]
    last_sorry = max((i for i, h in enumerate(lines) if h.get("act") == "apology"), default=-1)
    hostile_since = any(h.get("act") in HOSTILE_PC for h in lines[last_sorry + 1:])
    if last_sorry >= 0 and not hostile_since:
        return WR["again"]
    if any(h.get("act") in HOSTILE_PC for h in lines):
        return WR["after_quarrel"]
    if s.grudge or s.resentment > 0 or s.stage in ("betrayed", "estranged", "enemy", "rival"):
        return WR["grudge"]
    return WR["nothing"]


_REPAIR: dict = {}


def repair(text: str) -> tuple[str, str] | None:
    """A repair move by the PC (CNV-07): ("meant", the words meant) re-targets the question; ("restart", rest),
    ("misread", "") and ("drop", "") are acknowledged instead of answered as a new question."""
    WR = _wr()["repair"]
    if not _REPAIR:
        _REPAIR.update({k: re.compile(v, re.I) for k, v in WR.items() if not k.startswith("_")})
    t = text.strip()
    m = _REPAIR["meant"].search(t)
    if m:
        meant = re.split(r",?\s+(?:not|rather than|instead of)\s+", m.group(1), maxsplit=1)[0].strip(" .!?")
        return ("meant", meant) if meant else ("misread", "")
    m = _REPAIR["restart"].search(t)
    if m:
        return "restart", t[m.end():].strip(" .!?,")
    if _REPAIR["misread"].search(t):
        return "misread", ""
    if _REPAIR["drop"].search(t):
        return "drop", ""
    from .interpret import refuses                        # P1-C1: a decline in any of its words lets the matter drop as "no thanks" does
    if refuses(t):
        return "drop", ""
    return None


# ---------- what shows (PIPE-08) ----------

def _cooled(s: Stance | None, act: str | None) -> str | None:
    if act in HOSTILE_ACTS:
        return "hostile" if s and s.tone == "hostile" else "cool"
    if s and s.tone in ("cool", "hostile"):
        return s.tone
    return None


def shown(s: Stance | None, items: list[str], act: str | None = None) -> list[str]:
    """The shown feelings that agree with the stance and the act: a pleasant feeling does not show while the NPC is
    rebuking, refusing or holding a grudge against the PC."""
    if not _cooled(s, act):
        return list(items)
    pos = {e for e, spec in AFF.EM.items() if spec["valence"] > 0}
    return [x for x in items if not any(re.search(rf"\b{e}\b", x) for e in pos)]


def mood(m: dict, s: Stance | None, act: str | None, tendency: str | None = None) -> dict:
    """The plan's mood, reconciled with the stance and act; `tendency` (an expression style) replaces the stock one."""
    out = dict(m)
    if out.get("shown"):
        out["shown"] = shown(s, out["shown"], act)
        if not out["shown"]:
            out.pop("shown")
    if tendency:
        out["tendency"] = tendency
    cool = _cooled(s, act)
    if cool and out.get("tendency") in {AFF.AF["tendencies"][e] for e, spec in AFF.EM.items() if spec["valence"] > 0}:
        out["tendency"] = _wr()["tone_tendency"][cool]
    elif cool and not out.get("tendency") and s and s.grudge:
        out["tendency"] = _wr()["tone_tendency"][cool]
    return out


def feelings_toward_pc(w, npc: dict, s: Stance, masked: bool) -> tuple[str, str] | None:
    """When the PC asks how the NPC feels and the NPC holds something against them, the answer says so (or hides it
    visibly), never "nothing on their mind" beside a cold manner (PIPE-08)."""
    if not s.grudge and s.resentment <= 0 and s.stage not in ("betrayed", "estranged", "enemy", "rival"):
        return None
    WR = _wr()["feelings"]
    if masked:
        return "deflect", WR["masked"]
    if s.grudge:
        return "answer", WR["grudge"].format(feeling=f"{AFF.word(s.grudge[1])} {s.grudge[0]}")
    return "answer", WR["sore"]
