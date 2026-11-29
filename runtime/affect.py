"""Emotional depth: appraisal, episodes, decay, regulation and expression (docs/systems/06_emotional_depth.md).

Emotions are a projection of canon. `update(state, ev)` runs inside `project.apply` after every event: each NPC
who perceived the event appraises it through rules (rules/affect.json) into episodes `{emotion, target, i0, t0,
cause}`. Intensity is never ticked; `intensity(ep, t)` computes it from the episode's family (fade, persist,
wave). Strong episodes leave a permanent trace. Nothing here changes relationships or behavior directly:
`envelope()` separates what is felt from what is shown (display rules, public setting) and returns tendencies
that speech and decisions may weigh, never orders.
"""
from __future__ import annotations

import json
from pathlib import Path

AF = json.loads((Path(__file__).resolve().parents[1] / "rules" / "affect.json").read_text())
EM = AF["emotions"]
A = AF["appraisal"]


# ---------- intensity over time ----------

def intensity(ep: dict, t: int) -> float:
    spec = EM[ep["emotion"]]
    hours = max(0, t - ep["t0"]) / 60
    return round(ep["i0"] * 0.5 ** (hours / spec["half_life_h"]), 3)


def word(i: float) -> str:
    return next(w for lim, w in AF["words"] if i < lim)


# ---------- perception ----------

def perceivers(state: dict, ev: dict) -> set[str]:
    from .perception import perceivers as _p
    return set(_p(state, ev))


def _actor(ev: dict) -> str | None:
    return next((p["id"] for p in ev.get("participants", []) if p["role"] == "actor"), None)


# ---------- appraisal ----------

def appraise(state: dict, ev: dict) -> list[tuple]:
    """(npc, emotion, target, amount, cause) for each perceiving NPC. Negative amounts soften existing episodes."""
    k, p = ev["kind"], ev.get("payload", {})
    seen = perceivers(state, ev)
    actor = _actor(ev)
    out = []
    if k == "transfer":
        frm, to, qty = p.get("from"), p.get("to"), p.get("qty", 0)
        if to in seen and frm and frm != to:
            base, per, cap = A["gift_gratitude"]
            out += [(to, "gratitude", frm, min(cap, base + per * qty)), (to, "warmth", frm, A["gift_warmth"])]
        if frm in seen and frm != actor and to:
            out += [(frm, "anger", to, A["robbed_anger"]), (frm, "suspicion", to, A["robbed_suspicion"])]
    elif k == "damage":
        victim, amt = p.get("entity"), p.get("amount", 0)
        if victim in seen and actor and actor != victim:
            hp = state["entities"][victim].get("hp", 10)
            bonus = A["hurt_low_hp_fear_bonus"] if hp <= 3 else 0
            out += [(victim, "fear", actor, A["hurt_fear_per_hp"] * amt + bonus), (victim, "anger", actor, A["hurt_anger_per_hp"] * amt)]
        for w in seen - {victim}:
            if actor and w != actor:
                out.append((w, "unease", actor, A["witness_violence_unease"]))
    elif k == "relate":
        a, b, axis, d = p["a"], p["b"], p["axis"], p["delta"]
        rule = A["relate"].get(f"{axis}{'+' if d > 0 else '-'}")
        if rule and state["entities"].get(a, {}).get("type") == "npc":
            out.append((a, rule[0], b, rule[1] * abs(d)))
    elif k == "utterance":
        spk, lst, act = p["speaker"], p["listener"], p["act"]
        if lst in seen:
            if act == "threat":
                slant = state["entities"][lst].get("psychology", {}).get("slant", "neutral")
                out.append((lst, "anger", spk, A["threat_anger"]) if slant in ("suspicious", "bitter") else (lst, "fear", spk, A["threat_fear"]))
            elif act == "apology" and not _apology_heard(state, ev, lst, spk):
                out += [(lst, "anger", spk, -A["apology_soften"]), (lst, "resentment", spk, -A["apology_soften"])]
            elif act == "thanks":
                out.append((lst, "warmth", spk, A["thanks_warmth"]))
        if act == "reveal" and spk in seen:
            out += [(spk, "relief", None, A["own_reveal_relief"]), (spk, "unease", lst, A["own_reveal_unease"])]
    elif k == "tell":
        about = _claim_about(state, p.get("claim_id"))
        if about and about in seen and about != p.get("speaker"):
            out += [(about, "shame", None, A["exposed_shame"]), (about, "anger", p.get("speaker"), A["exposed_anger"])]
    elif k in ("fulfil", "break_promise"):
        item = state["open_items"].get(p.get("item_id"), {})
        cp, holder = item.get("counterparty"), item.get("holder")
        if cp and state["entities"].get(cp, {}).get("type") == "npc":
            if k == "fulfil":
                out += [(cp, "gratitude", holder, A["fulfil_gratitude"]), (cp, "relief", None, A["fulfil_relief"])]
            else:
                out += [(cp, "anger", holder, A["broken_anger"]), (cp, "resentment", holder, A["broken_resentment"])]
    elif k == "status_change" and p.get("to") == "dead":
        dead = p.get("entity")
        for key, r in state["relationships"].items():
            a, b = key.split("|")
            if b == dead and r.get("affection", 0) >= 1 and state["entities"].get(a, {}).get("status", "alive") == "alive":
                out.append((a, "grief", dead, A["death_grief"]))
        for w in seen - {dead}:
            out.append((w, "fear", actor, A["death_witness_fear"]))
    # grief comes back in waves: anything at the place of the loss, or naming the lost, reawakens it
    names = {x["id"] for x in ev.get("participants", [])} | {ev.get("location_id")}
    for npc, eps in state.get("affect", {}).items():
        for ep in eps:
            if ep["emotion"] == "grief" and (ep["target"] in names or ep.get("where") in names) and npc in seen:
                out.append((npc, "grief", ep["target"], A["grief_reminder"]))
    from .personality import appraisal_scale
    ents = state["entities"]
    return [(n, e, t, round(a * appraisal_scale(ents.get(n, {"id": n}), e)) if a > 0 else a, ev["seq"]) for n, e, t, a in out if a]


def _apology_gated(ev: dict) -> bool:
    from . import project                  # lazy: project imports this module
    return ev.get("semantics", 0) >= project.APOLOGY_SEMANTICS


def _apology_heard(state: dict, ev: dict, lst: str, spk: str) -> bool:
    """LIT-06, events since APOLOGY_SEMANTICS only: an apology already softened this listener's anger or resentment
    toward the speaker within the window, and no new offence has come since; a second one softens nothing."""
    if not _apology_gated(ev):
        return False
    win = A["apology_window_minutes"]
    return any(ep.get("softened_t") is not None and ev["t_start"] - ep["softened_t"] < win
               for ep in state.get("affect", {}).get(lst, []) if ep["emotion"] in ("anger", "resentment") and ep["target"] == spk)


def _claim_about(state: dict, cid: str | None) -> str | None:
    return state.get("claims", {}).get(cid, {}).get("about") if cid else None


# ---------- projection ----------

def update(state: dict, ev: dict) -> None:
    """Called by project.apply after the event's own handler; mutates `state` (a private copy)."""
    hits = appraise(state, ev)
    if not hits:
        return
    from . import project                  # lazy: project imports this module
    t = ev["t_start"]
    aff = state.setdefault("affect", {})
    for npc, emo, target, amount, cause in hits:
        eps = aff.setdefault(npc, [])
        ep = next((e for e in eps if e["emotion"] == emo and e["target"] == target), None)
        cur = intensity(ep, t) if ep else 0.0
        if amount > 0:
            new = cur + (100 - cur) * min(100, amount) / 100
        else:
            new = cur * (1 + amount)
        if ep is None:
            if new < AF["prune_below"]:
                continue
            ep = {"emotion": emo, "target": target, "cause": cause}
            if emo == "grief":
                ep["where"] = ev.get("location_id")
            eps.append(ep)
        ep["i0"], ep["t0"] = round(new, 3), t
        ep["last_cause"] = cause
        if emo in ("anger", "resentment") and _apology_gated(ev):     # LIT-06: one softening per window, reopened by an offence
            if amount < 0:
                ep["softened_t"] = t
            else:
                ep.pop("softened_t", None)
        if new >= AF["trace_at"]:
            tr = state.setdefault("traces", {}).setdefault(npc, [])
            if not any(x["cause"] == cause and x["emotion"] == emo for x in tr):
                tr.append({"emotion": emo, "target": target, "cause": cause, "t": t, "peak": round(new, 1)})
                tr.sort(key=lambda x: (-x["peak"], x["cause"]))
                if ev.get("semantics", 0) >= project.TRACE_PAIR_SEMANTICS:     # NPC-09: grief reminders must not fill every slot
                    seen: dict = {}
                    tr[:] = [x for x in tr if seen.__setitem__((x["emotion"], x["target"]), seen.get((x["emotion"], x["target"]), 0) + 1)
                             or seen[(x["emotion"], x["target"])] <= project.TRACES_PER_PAIR]
                del tr[AF["max_traces"]:]
    for npc in {h[0] for h in hits}:
        eps = [e for e in aff[npc] if intensity(e, t) >= AF["prune_below"]]
        eps.sort(key=lambda e: (-intensity(e, t), e["emotion"], str(e["target"])))
        aff[npc] = eps[:AF["max_episodes"]]
        if not aff[npc]:
            del aff[npc]


# ---------- reading: felt, shown, tendencies ----------

def felt(state: dict, npc: str, t: int, toward: str | None = None) -> list[tuple[str, float, str | None]]:
    out = []
    for ep in state.get("affect", {}).get(npc, []):
        i = intensity(ep, t)
        if i >= AF["prune_below"] and (toward is None or ep["target"] in (toward, None)):
            out.append((ep["emotion"], i, ep["target"]))
    return sorted(out, key=lambda x: (-x[1], x[0]))


def envelope(state: dict, npc: str, t: int, toward: str | None, public: bool) -> dict:
    """What the NPC feels about `toward` (or in general), what shows, and how it colours speech."""
    emos = felt(state, npc, t, toward)[:3]
    if not emos:
        return {}
    rule = AF["display"].get(state["entities"][npc].get("psychology", {}).get("shows_emotion", ""), "leaks")
    shown = []
    for e, i, _ in emos:
        if rule == "open" or (rule == "masked_in_public" and not public):
            shown.append(f"{word(i)} {e}")
        elif i >= AF["leak_at"]:
            shown.append(f"a {e} they are trying to hide")
    voice = 1.0
    for e, i, _ in emos:
        voice *= 1 + (EM[e]["voice"]["sent_len"] - 1) * min(1.0, i / 75)
    valences = {EM[e]["valence"] for e, i, _ in emos if i >= AF["nudge_at"]}
    return {"felt": [(e, round(i)) for e, i, _ in emos], "shown": shown,
            "tendency": AF["tendencies"][emos[0][0]] if emos[0][1] >= AF["nudge_at"] else "",
            "conflicted": len(valences) > 1, "sent_len_scale": round(voice, 3),
            "top": emos[0][0] if emos[0][1] >= AF["nudge_at"] else None}


def tension(state: dict, npcs: list[str], pc: str, t: int) -> float:
    worst = 0.0
    for n in npcs:
        for e, i, target in felt(state, n, t, pc):
            if EM[e]["valence"] < 0 and target == pc:
                worst = max(worst, i)
    return round(min(1.0, worst / 100 * AF["tension_weight"]), 3)
