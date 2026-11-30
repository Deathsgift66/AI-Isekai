"""Phase 1 (interpretation) test support: the corpus world (fixtures/p1_brief.yaml, seed "first30-truck"), one base
campaign per setting, a fresh copy per line, and one record of everything a line did (events, state, shown text).
Oracles read the event log and the projected state, never the reader under test."""
import itertools
import os
import sqlite3
import time
from pathlib import Path

import pytest
import yaml

from runtime import llm, narration as N, relationships as REL, security as SEC
from runtime import turn as TURN
from runtime.tests.test_p01_narration import NOW

BRIEF = yaml.safe_load((Path(__file__).parent / "fixtures" / "p1_brief.yaml").read_text())
SEED = "first30-truck"
DEST = {"inn": "The Lantern Hearth", "market": "Bostead Market", "gate": "South Gate", "docks": "Bostead Docks",
        "chapel": "Chapel of the Quiet Saint"}
AXES = ("affection", "trust", "respect", "fear", "resentment")
# what an unchosen line must never leave in the log: a deed resolved, time spent, goods or coin moved, harm, standing
DEED_KINDS = {"roll", "time_pass", "move", "transfer", "damage", "progress", "condition", "relate", "alter", "consume", "make",
              "discover", "create_entity", "learn"}


def patch_clock(mp):
    t = itertools.count()
    real = time.time
    mp.setattr(time, "time", lambda: real() + 30 * next(t))
    mp.setitem(SEC.SR, "turns_per_minute", 10 ** 9)


def build_bases(dirpath, settings=tuple(DEST), seed=SEED, brief=None) -> dict:
    """One campaign per setting, the PC walked there: {setting: db path}. Built once per module."""
    out = {}
    for s in settings:
        p = str(Path(dirpath) / f"{s}.db")
        g = TURN.Game.create(p, brief or BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        if s != "inn":
            for _ in range(6):
                g.play(f"I go to {DEST[s]}.")
                if here(g) == DEST[s]:
                    break
                g.play("I wait.")
            assert here(g) == DEST[s], s
        g.store.db.close()
        out[s] = p
    return out


def fresh(base: str, dst: str):
    """A private copy of a base campaign, opened."""
    for suf in ("", ".index", "-wal", "-shm", ".index-wal", ".index-shm"):
        if os.path.exists(dst + suf):
            os.remove(dst + suf)
    s, t = sqlite3.connect(base), sqlite3.connect(dst)
    s.backup(t)
    s.close()
    t.close()
    return TURN.Game.open(dst, llm.ScriptedProvider(N.scripted_narrator), NOW)


def here(g) -> str:
    return g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]


def _rel(g) -> dict:
    return {p["id"]: REL.axes(g.state, p["id"], g.pc) for p in g.world().present()}


def play(g, line: str) -> dict:
    """Play one line; everything it did, from the store and the state."""
    st = g.state
    seq0, clock0, loc0 = st["seq"], st["clock"], st["entities"][g.pc]["loc"]
    inv0 = dict(st["entities"][g.pc].get("inventory") or {})
    hp0 = {i: e.get("hp") for i, e in st["entities"].items() if e.get("type") in ("npc", "pc")}
    rel0 = _rel(g)
    r = g.play(line)
    st = g.state
    evs = list(g.store.events(seq0 + 1))
    rel1 = _rel(g)
    rel = {}
    for i, a in rel1.items():
        b = rel0.get(i, dict.fromkeys(AXES, 0))
        d = {k: a[k] - b.get(k, 0) for k in AXES if a[k] - b.get(k, 0)}
        if d:
            rel[i] = d
    kinds = [e["kind"] for e in evs]
    return {"kind": r.kind, "text": r.text, "kinds": kinds, "events": evs, "clock": st["clock"] - clock0,
            "moved": st["entities"][g.pc]["loc"] != loc0,
            "inv": dict(st["entities"][g.pc].get("inventory") or {}) != inv0,
            "inv_now": dict(st["entities"][g.pc].get("inventory") or {}), "rel": rel,
            "hp": {i: (hp0.get(i), e.get("hp")) for i, e in st["entities"].items()
                   if e.get("type") in ("npc", "pc") and e.get("hp") != hp0.get(i)},
            "pc_said": [e["payload"].get("text", "") for e in evs if e["kind"] == "utterance" and e["payload"].get("speaker") == g.pc],
            "deeds": sorted(set(kinds) & DEED_KINDS)}


def nothing_done(rec: dict) -> bool:
    """No deed, no time beyond a spoken beat, nothing moved, nobody's standing or health changed."""
    return not rec["deeds"] and not rec["moved"] and not rec["inv"] and not rec["rel"] and not rec["hp"] and rec["clock"] <= 1


@pytest.fixture(scope="module")
def p1_bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    patch_clock(mp)
    try:
        yield build_bases(tmp_path_factory.mktemp("p1bases"))
    finally:
        mp.undo()


@pytest.fixture()
def at(p1_bases, tmp_path, monkeypatch):
    """`at("inn")` -> a fresh game at that setting; `at("inn", "line a", "line b")` plays the prelude first."""
    patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", True)   # the product default (conftest turns it off for old suites)
    n = itertools.count()
    opened = []

    def _at(setting="inn", *prelude):
        g = fresh(p1_bases[setting], str(tmp_path / f"g{next(n)}.db"))
        opened.append(g)
        for line in prelude:
            g.play(line)
        return g
    yield _at
    for g in opened:
        try:
            g.store.db.close()
        except Exception:                                 # noqa: BLE001
            pass
