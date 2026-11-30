"""One rule decides who may go in (consistency.entry), whichever path asks: every caller passes the campaign's difficulty
flags. Before this, the effect compiler (legacy and typed), the flee resolver and /look answered with the unset defaults,
so a people's threshold burden a difficulty switches off still shut the door on those paths (and only those)."""
import ast
from pathlib import Path

import pytest

from runtime import consistency as CON, difficulty as D, effects as FX, peoples as PEOP
from runtime.tests.test_peoples_traits import make

ROOT = Path(__file__).resolve().parents[2]
LEVELS = ["easy", "moderate", "realism", None]


def test_every_caller_of_entry_passes_the_difficulty_flags():
    missing = []
    for p in sorted((ROOT / "runtime").glob("*.py")):
        for node in ast.walk(ast.parse(p.read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "entry" \
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "CON":
                if not any(k.arg == "flags" for k in node.keywords):
                    missing.append(f"{p.name}:{node.lineno}")
    assert not missing, missing


def _manor(g):
    E = g.state["entities"]
    town = E[E[g.pc]["loc"]].get("parent") or E[g.pc]["loc"]
    return next((e for e in E.values() if e.get("type") == "loc" and e.get("kind") == "manor" and e.get("parent") == town), None)


@pytest.mark.parametrize("level", LEVELS)
def test_the_compiler_the_flee_resolver_and_look_agree_with_an_ordinary_walk(level):
    """A vampire at a private threshold: whatever the level decides for a walk (mechanics._move passes w.difficulty), the
    effect compiler's pc_move, the core's entry check, the flee resolver's ways out and /look decide the same."""
    from runtime import inspection as INS, outcomes as OUTC
    g = make(species="vampire", level=level)
    manor = _manor(g)
    assert manor, "fixture changed: no manor in the home town"
    w = g.world()
    flags = D.flags(g)
    assert PEOP.flags_of(w) == flags
    walk_ok, why = CON.entry(g.state, g.pc, manor, g.state["clock"] + 15, flags=flags)
    legacy, dropped = FX.compile_legacy(w, [{"type": "pc_move", "to": manor["id"]}], None, trusted=True)[:2]
    moved = any(e.get("kind") == "move" for e in legacy)
    refused_here = FX.entry_refused(g.state, g.pc, manor["id"], g.state["clock"] + 15, flags) is not None
    assert moved == walk_ok or any("pc_move" in d and "uninvited" not in d for d in dropped)   # hours or a lock, not the people rule
    assert refused_here == (not walk_ok)
    ways = OUTC._flee.__code__.co_names
    assert "entry" in ways                                                     # the resolver asks the same door
    told = INS.describe(g, manor["id"]) if hasattr(INS, "describe") else None
    if told is not None and not walk_ok and "uninvited" in why:
        assert "uninvited" in told


def test_the_levels_really_differ_so_the_agreement_is_not_vacuous():
    seen = set()
    for level in LEVELS:
        g = make(species="vampire", level=level)
        manor = _manor(g)
        ok, why = CON.entry(g.state, g.pc, manor, g.state["clock"] + 15, flags=D.flags(g))
        seen.add((ok, "uninvited" in why))
        w = g.world()
        legacy = FX.compile_legacy(w, [{"type": "pc_move", "to": manor["id"]}], None, trusted=True)
        dropped = legacy[1]
        assert any("uninvited" in d for d in dropped) == ("uninvited" in why), (level, dropped, why)
    assert len({x[1] for x in seen}) == 2, seen                                # on somewhere, off somewhere
