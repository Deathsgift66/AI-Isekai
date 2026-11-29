"""Knowledge separation: nobody knows what they never learned (docs/systems/12_knowledge_separation.md).

Holding a claim requires a route (witnessed, told, read, inferred, rumor): `learn` and `tell` events write
beliefs; rumors and group knowledge arrive through the layered `knows()` query over the index. This module is
the firewall around the models: it lists what a viewer holds, finds secret content in any text by distinctive
words, sanitises referee beats before the narrator sees them, and flags narration or NPC lines that reveal a
secret the viewer does not hold. It also guards names: an NPC may address the player by name only after the
player has introduced themself.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import knows as K
from . import prose as P

MIN_LEN = json.loads((Path(__file__).resolve().parents[1] / "rules" / "speech.json").read_text())["distinctive_word_min_len"]
COMMON = set("about above after again against because before being below between could doing during every further having "
             "might other ought should their there these those through under until where which while would years since".split())


def distinctive(statement: str) -> set[str]:
    return {w for w in P.content_words(statement) if len(w) >= MIN_LEN and w not in COMMON}


def secret_words(state: dict) -> dict[str, set[str]]:
    return {cid: distinctive(c["statement"]) for cid, c in state.get("claims", {}).items() if c.get("sensitivity") == "secret"}


def holds(db, holder: str, claim: str, t: int) -> bool:
    return K.knows(db, holder, claim, t).layer < 4


def known_secrets(db, state: dict, holder: str, t: int) -> set[str]:
    return {cid for cid in secret_words(state) if holds(db, holder, cid, t)}


RARITY = P.NR["leak_rarity"]
EVERYDAY = frozenset(RARITY["everyday"])


def leaks(text: str, secrets: dict[str, set[str]], known: set[str], names: set[str] = frozenset(),
          everyday: set[str] = frozenset()) -> list[str]:
    """Secret claims whose content appears in `text` and that the viewer does not hold: two or more distinctive
    words, ignoring names of people and places (not secret by themselves), weighted by rarity (VAL-08). An everyday
    word ("night", "nothing", "market"), or one the scene itself supplies (`everyday`), weighs a fraction of a rare
    one, so ordinary scenery that shares two common words with a secret is no leak; two rare words still are."""
    low_names = {n.lower() for n in names}
    ws = set(P.words(text)) - low_names
    common = EVERYDAY | set(everyday)
    out = []
    for cid, words in secrets.items():
        if cid in known:
            continue
        hit = (words - low_names) & ws
        if len(hit) >= 2 and sum(RARITY["everyday_weight"] if w in common else 1.0 for w in hit) >= RARITY["threshold"]:
            out.append(cid)
    return out


def sanitize_beats(beats: list, secrets: dict, pc_known: set, names: set) -> int:
    """Referee beats are written by a truth-seeing model; any beat that would hand the narrator a secret the PC
    does not hold is replaced by what is visible. Returns the number of beats changed."""
    n = 0
    for b in beats:
        if leaks(b.fact, secrets, pc_known, names):
            b.fact = "show only what the PC can see happen; nothing more is known"
            b.plain = "Whatever else is going on, you cannot tell from here."
            n += 1
    return n


def check_segments(segs: list, ctx: dict, everyday: set[str] = frozenset()) -> list:
    """Narration may not reveal secrets the PC lacks; an NPC line may not reveal secrets that NPC lacks, and may
    not use the PC's name before the PC has introduced themself to that NPC. `everyday`: the scene's own words
    (see leaks). Findings say which words matched (never an id) so a repair knows what to change."""
    out = []
    if not ctx:
        return out
    secrets = {k: set(v) for k, v in ctx.get("secrets", {}).items()}
    names = set(ctx.get("names", []))

    def why(text, cids):
        ws = set(P.words(text))
        return "shares " + ", ".join(sorted({w for c in cids for w in secrets[c] & ws} - {n.lower() for n in names})[:4])

    flagged = set()                                       # (segment, claim) already found by the segment on its own
    viewer = {}                                           # segment -> the secrets its viewer holds (model segments only)
    for i, s in enumerate(segs):
        if s.source != "model":
            continue
        if s.kind == "detail":                             # `[detail ENTITY key=value]`: key and value are canon-bound text
            viewer[i] = set(ctx.get("pc_known", []))
            hit = leaks(s.text, secrets, viewer[i], names, everyday)
            if hit:
                out.append(P.Finding("secret_leak", "block", i, why(s.text, hit)))
                flagged.update((i, c) for c in hit)
            continue
        if s.kind == "speech" and s.speaker:
            viewer[i] = set(ctx.get("npc_known", {}).get(s.speaker, []))
            hit = leaks(s.text, secrets, viewer[i], names, everyday)
            if hit:
                out.append(P.Finding("npc_knowledge_leak", "block", i, why(s.text, hit)))
                flagged.update((i, c) for c in hit)
            pcn = ctx.get("pc_names", [])
            if any(n and n.lower() in P.words(s.text) for n in pcn) and s.speaker not in ctx.get("knows_pc_name", []):
                out.append(P.Finding("name_not_known", "block", i, "uses your name before you gave it"))
        else:
            viewer[i] = set(ctx.get("pc_known", []))
            hit = leaks(s.text, secrets, viewer[i], names, everyday)
            if hit:
                out.append(P.Finding("secret_leak", "block", i, why(s.text, hit)))
                flagged.update((i, c) for c in hit)
    # What the player reads is the whole scene, not one segment: a secret told in pieces (a line broken off and taken up
    # again, a fragment another speaker interrupts, narration that completes what was half said, one beat after another)
    # is a secret told. For each secret, the words of every model segment whose viewer does not hold it are read together;
    # a line by someone who does hold it is theirs to say and adds nothing. A piece that is a spoken line is an
    # npc_knowledge_leak (never repaired: the turn fails as for a line that tells it whole); a piece of narration is a
    # secret_leak (that sentence goes).
    low_names = {n.lower() for n in names}
    for cid, words in secrets.items():
        parts = [i for i in viewer if cid not in viewer[i]]
        if len(parts) < 2:
            continue
        joined = " ".join(segs[i].text for i in parts)
        if cid not in leaks(joined, {cid: words}, set(), names, everyday):
            continue
        for i in parts:
            mine = (words - low_names) & set(P.words(segs[i].text))
            if not mine or (i, cid) in flagged:
                continue
            sg = segs[i]
            kind = "npc_knowledge_leak" if sg.kind == "speech" and sg.speaker else "secret_leak"
            span = next((x.strip() for x in P.sentences(sg.text) if mine & set(P.words(x))), None) if kind == "secret_leak" else None
            out.append(P.Finding(kind, "block", i, "shares, with the rest of the scene, " + ", ".join(sorted(mine)[:4]), span=span))
    return out
