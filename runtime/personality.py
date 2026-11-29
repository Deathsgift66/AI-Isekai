"""Personality: a stable, recognisable profile for every NPC (docs/systems/13_personality.md).

Eight traits on a -2..+2 scale: warmth, assertiveness, honesty, caution, curiosity, temper, pride, sociability.
New campaigns store them on the NPC at seeding; older campaigns derive the same values on demand from the
campaign seed, the NPC id, the NPC's role and outlook, so nothing changes on replay. Traits never act alone:
they scale how strongly events are felt (affect), shape voice and dialogue choices (speech), set how hard the
NPC is to sway (referee factors), and give each person one signature habit that is exempt from variety caps.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

PR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "personality.json").read_text())
NAMES = list(PR["traits"])
LO, HI = PR["range"]


def _h(*parts) -> int:
    return int.from_bytes(hashlib.sha256(":".join(map(str, parts)).encode()).digest()[:8], "big")


def derive(seed, npc: dict) -> dict:
    out = {}
    pri = dict(PR["role_priors"].get(npc.get("role", ""), {}))
    for k, v in PR["slant_priors"].get(npc.get("psychology", {}).get("slant", ""), {}).items():
        pri[k] = pri.get(k, 0) + v
    for t in NAMES:
        base = (_h(seed, "trait", npc["id"], t) % 5) - 2            # -2..2 uniform
        out[t] = max(LO, min(HI, round((base + 2 * pri.get(t, 0)) / 2) if pri.get(t) else base))
    return out


def traits(npc: dict, seed="0") -> dict:
    return npc.get("traits") or derive(seed, npc)


def signature(npc: dict, seed="0") -> str:
    return npc.get("signature") or PR["signature_gestures"][_h(seed, "sig", npc["id"]) % len(PR["signature_gestures"])]


def describe(tr: dict) -> str:
    words = [PR["traits"][t]["high" if v > 0 else "low"] for t, v in sorted(tr.items(), key=lambda kv: (-abs(kv[1]), kv[0])) if abs(v) >= 1]
    return ", ".join(words[:3]) or "unremarkable"


def appraisal_scale(npc: dict, emotion: str, seed="0") -> float:
    rule = PR["appraisal_scale"].get(emotion)
    if not rule:
        return 1.0
    return max(0.3, 1.0 + rule[1] * traits(npc, seed)[rule[0]])


def sentence_shift(npc: dict, seed="0") -> float:
    tr = traits(npc, seed)
    return sum(PR["sentence_shift"][k] * tr[k] for k in PR["sentence_shift"])


def distance(a: dict, b: dict) -> int:
    return sum(abs(a[t] - b[t]) for t in NAMES)


def spread(seed, npcs: list[dict]) -> list[dict]:
    """Nudge derived trait sets apart so no two NPCs in one place are near-copies (distance < min_distance).
    Deterministic: later NPCs move away from earlier ones along their most extreme free trait."""
    out = []
    for n in npcs:
        tr = dict(traits(n, seed))
        for other in out:
            k = 0
            while distance(tr, other) < PR["min_distance"] and k < len(NAMES):
                t = NAMES[(_h(seed, "spread", n["id"], k)) % len(NAMES)]
                tr[t] = HI if tr[t] <= 0 else LO
                k += 1
        out.append(tr)
    return out
