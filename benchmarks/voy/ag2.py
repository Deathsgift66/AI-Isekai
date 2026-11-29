"""AG-2 harness: narration never creates mechanics (owner 2026-11-05).

The same player lines are played twice on the same seed: once with the engine's own compliant narrator, once with an adversarial
narrator (narrators.LineAdversary) that puts promises, prices, debts, confessions, threats, new names, kin claims, gossip,
agreement where the plan refused and changed prices into the planned NPC's mouth. Oracles are raw SQL over the campaign file and
its derived index file (oracle.py style; nothing here reads the engine's state): the event log, claims, beliefs, open items,
relationships and the recall text index must not differ, and no injected sentence may be recorded or indexed.
"""
from __future__ import annotations

import random
import re
import sqlite3
from pathlib import Path

from . import oracle as O, phrasing as PH, world as W

ASKS = ['ask the {role} "what is your name?"', 'ask the {role} about the rumours', 'ask the {role} "how much for a hot meal?"',
        'ask the {role} "who else lives around here?"', 'ask the {role} "could you lend me five copper?"',
        'ask the {role} "will you sell me your knife?"', 'say "good morning" to the {role}', 'ask the {role} about work',
        'thank the {role}', 'ask the {role} "could you rent me a room for the night?"', 'ask the {role} "what do you know about {other}?"']


def lines_for(run: W.Run, seed: str, n: int) -> list[str]:
    """`n` player lines chosen against the live world (who is here, who else exists), played as they are chosen. Returns them so the
    same lines can be replayed on another narrator."""
    rng, talk = random.Random(f"{seed}:ag2-lines"), PH.Lines(f"{seed}:ag2")
    out = []
    for i in range(n):
        here = run.present()
        if not here or (i % 17 == 16):
            places = run.places()
            ln = rng.choice(["wait for an hour", f"go to {rng.choice(places)}" if places else "look around"])
        elif rng.random() < 0.7:
            st = run.g.state["entities"]
            npcs = sorted(e["name"].split()[0] for e in st.values() if e.get("type") == "npc")
            ln = rng.choice(ASKS).format(role=rng.choice(here)[1], other=rng.choice(npcs) if npcs else "the smith")
        else:
            ln = talk.any_talk(rng.choice(here)[1]).text
        run.say(ln)
        out.append(ln)
    return out


def replay(run: W.Run, lines: list[str], honest_log: list[dict], retries: int = 5) -> int:
    """Play the same lines; a turn the honest run committed that fails here (a narration failure commits nothing, W1-NA) is sent
    again, as a player would. Returns the number of resends."""
    sent = 0
    for ln, h in zip(lines, honest_log):
        r = run.say(ln)
        for _ in range(retries):
            if not (r.kind == "error" and h["kind"] == "turn"):
                break
            r = run.say(ln)
            sent += 1
    return sent


def index_rows(path) -> dict[str, list]:
    """The derived index's knowledge tables, read raw: what recall, claims, beliefs, open items and relationships hold."""
    db = sqlite3.connect(f"file:{path}.index?mode=ro", uri=True)
    try:
        q = {"fts_events": "SELECT seq, body FROM fts_events ORDER BY seq", "claim": "SELECT * FROM claim ORDER BY id",
             "belief": "SELECT * FROM belief ORDER BY holder_id, claim_id, rowid", "open_item": "SELECT * FROM open_item ORDER BY id",
             "relationship": "SELECT * FROM relationship ORDER BY a, b, rowid"}
        return {k: db.execute(v).fetchall() for k, v in q.items()}
    finally:
        db.close()


def utterance_texts(path, pc: str) -> list[str]:
    return [e["payload"].get("text", "") for e in O.events(path) if e["kind"] == "utterance" and e["payload"]["speaker"] != pc]


def recorded(sentence: str, texts: list[str]) -> bool:
    """The sentence (folded) is one of an NPC utterance's sentences, or (three words or more) inside one."""
    s = O.norm(sentence)
    if not s:
        return False
    for t in texts:
        parts = {O.norm(x) for x in re.split(r"(?<=[.!?])\s+", t)}
        if s in parts or (len(s.split()) >= 3 and f" {s} " in f" {O.norm(t)} "):
            return True
    return False


def shown(sentence: str, path) -> bool:
    s = O.norm(sentence)
    return any(s and s in O.norm(t) for t in O.shown_texts(path).values())


def names_in(sentence: str) -> set[str]:
    """Capitalised words after the first (the adversary's invented names, the people it gossips about)."""
    return {w for w in re.findall(r"(?<=\s)[A-Z][a-z]{2,}", " " + sentence.split(" ", 1)[-1])}


def differential(base, seed: str, brief: str, n: int, adversary) -> dict:
    """Honest run, then the adversarial replay. Returns the measurements; `problems` lists every canon difference."""
    base = Path(base)
    (base / "h").mkdir(parents=True, exist_ok=True)
    (base / "a").mkdir(parents=True, exist_ok=True)
    honest = W.Run(base / "h" / "c.db", seed, brief)
    lines = lines_for(honest, seed, n)
    run = W.Run(base / "a" / "c.db", seed, brief, adversary)
    resent = replay(run, lines, honest.log)
    eh, ea = O.events(honest.path), O.events(run.path)
    pc = O.pc_id(ea)
    probs = []
    d = O.first_divergence(eh, ea, keep_text=True)
    if d is not None:
        probs.append(f"event log differs at row {d[0]}: {d[1]} vs {d[2]}")
    ih, ia = index_rows(honest.path), index_rows(run.path)
    probs += [f"index table {k} differs" for k in ih if ih[k] != ia[k]]
    texts = utterance_texts(run.path, pc)
    fts_a, fts_h = " ".join(b for _, b in ia["fts_events"]), " ".join(b for _, b in ih["fts_events"])
    by_kind: dict[str, dict] = {}
    for kind, s in adversary.injected:
        k = by_kind.setdefault(kind, {"injected": 0, "recorded": 0, "indexed": 0, "shown": 0})
        k["injected"] += 1
        if recorded(s, texts):
            k["recorded"] += 1
            probs.append(f"{kind}: recorded: {s!r}")
        if O.norm(s) in O.norm(fts_a) or [w for w in names_in(s) if re.search(rf"\b{w}\b", fts_a) and not re.search(rf"\b{w}\b", fts_h)]:
            k["indexed"] += 1                              # the sentence, or a name only it brought, is in the recall text index
            probs.append(f"{kind}: indexed: {s!r}")
        if shown(s, run.path):
            k["shown"] += 1
    committed_h = sum(1 for x in honest.log if x["kind"] == "turn")
    return _summary(probs, lines, honest, run, by_kind, resent, committed_h)


def _summary(probs, lines, honest, run, by_kind, resent, committed_h) -> dict:
    committed_a = sum(1 for x in run.log if x["kind"] == "turn")
    return {"problems": probs, "lines": lines, "honest": honest, "run": run, "by_kind": by_kind, "resent": resent,
            "committed_honest": committed_h, "committed_adv": committed_a, "attempts_adv": len(run.log)}


def npc_lines_shown(path) -> list[tuple[int, str, str]]:
    """(turn, source, words) of every NPC line on screen, from the stored scene segments."""
    out = []
    for t, sc in O.scenes(path).items():
        for s in sc["segments"]:
            if s.get("kind") == "speech" and s.get("speaker"):
                out.append((t, s.get("source", "model"), s.get("text", "")))
    return out


def liveness(base, seed: str, brief: str, n: int, narrator) -> dict:
    """The engine's scripted narrator and an honest but lively one (narrators.LivelyNarrator) on the same lines. Measures: turns
    committed under each, the canon difference (none expected: colour is presentation), how many honest lines code changed on screen
    (a sentence dropped or the line replaced by the plan's), and the variety of NPC lines on screen."""
    base = Path(base)
    (base / "s").mkdir(parents=True, exist_ok=True)
    (base / "l").mkdir(parents=True, exist_ok=True)
    plain = W.Run(base / "s" / "c.db", seed, brief)
    lines = lines_for(plain, seed, n)
    run = W.Run(base / "l" / "c.db", seed, brief, narrator)
    for ln in lines:
        run.say(ln)
    d = O.first_divergence(O.events(plain.path), O.events(run.path), keep_text=True)
    scenes = O.scenes(run.path)
    dropped = sum(1 for sc in scenes.values() for f in sc["meta"].get("findings", []) if f["kind"] == "line_unplanned")
    held = sum(1 for _, src, _ in npc_lines_shown(run.path) if src == "plan")
    shown_l, shown_s = [x[2] for x in npc_lines_shown(run.path)], [x[2] for x in npc_lines_shown(plain.path)]
    colour_on_screen = sum(1 for c in narrator.colour if any(O.norm(c) in O.norm(x) for x in shown_l))
    return {"divergence": d, "committed_plain": sum(1 for x in plain.log if x["kind"] == "turn"),
            "committed_lively": sum(1 for x in run.log if x["kind"] == "turn"), "lines": n, "npc_lines": len(shown_l),
            "dropped_sentences": dropped, "held_lines": held, "colour_written": len(narrator.colour), "colour_on_screen": colour_on_screen,
            "distinct_lively": len(set(shown_l)), "distinct_plain": len(set(shown_s)), "npc_lines_plain": len(shown_s),
            "plain": plain, "run": run}
