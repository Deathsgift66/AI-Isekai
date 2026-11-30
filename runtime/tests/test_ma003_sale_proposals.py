"""MA-003 (audit 2026-11-06): a proposed trade is never a hand-over of the price or of the goods.

"I offer the stallholder my rope for 4 copper" used to pay the stallholder 4 copper: `offer` is a hand-over verb and the
asking price was read as the gift. Each line here is played through the real Game (offline scripted narrator) in a fresh
copy of one campaign where the stallholder is present and the PC holds rope, bread and copper. The oracle is raw SQL on
the campaign's event table (every `inventory.*` change and every transfer event) and the index's open_item table, never
the narration or the parser's own reading.

Expectations: "0" nothing moves and no agreement is made; "0p" the same, and the parser does not hand the line to an
executor or an attempt (a proposal is words); ("G", itype, n) exactly n itype goes from the PC to the stallholder;
("B", itype) the PC buys itype (goods in, coin out, the stallholder's coin up by the same amount).
"""
from __future__ import annotations

import json
import shutil
import sqlite3

import pytest

from runtime import intent as I
from runtime import llm
from runtime import narration as N
from runtime import security as SEC
from runtime.turn import Game

BRIEF = {
    "title": "Copper and Brine", "tone": "brisk, practical", "genre": "port market town",
    "protagonist": {"name": "Ines", "pronoun": "she", "background": "A shift manager hit by a van; woke with foreign coins."},
    "themes_in": ["choice", "people"], "themes_out": ["torture"],
    "anchors": {"left_behind": "a brother", "regret": "I quit my shop", "want": "to run a stall"},
    "lines": ["harm to children"], "veils": ["gore"], "culture": "harrow",
}

CASES = [
    # sale proposals and exchanges: never a gift of the price or of the goods
    ("0p", "I offer {N} my rope for 4 copper."),
    ("0p", "I offer {N} 4 copper for her rope."),
    ("0p", "I offer the {R} my bread for 2 copper."),
    ("0p", "I offer my rope to {N} for 4 copper."),
    ("0p", "I give my rope to {N} for 4 copper."),
    ("0p", "I give {N} 3 copper for a rope."),
    ("0p", "I pay {N} 2 copper for the bread."),
    ("0p", "I give {N} 4 copper in exchange for her rope."),
    ("0p", "I offer {N} my rope in return for 3 copper."),
    ("0p", "I give {N} 2 copper in return."),
    ("0p", "I offer {N} two loaves of bread for a rope."),
    ("0p", "I offer 4 copper and my rope for the sword."),
    ("0p", "I offer {N} my rope for 4 copper each."),
    ("0p", "I give {N} 4 copper for 2 ropes."),
    ("0p", "I offer {N} my rope for 2 silver."),
    ("0p", "I offer {N} my rope at 4 copper."),
    ("0p", "I offer {N} 4 copper to buy her rope."),
    ("0p", "I hand {N} 3 copper to buy a loaf."),
    ("0p", "I give {N} my rope provided she pays me 3 copper."),
    ("0p", "I give {N} 4 copper if she hands me the rope."),
    ("0p", "I give {N} my bread unless she objects."),
    ("0p", "I offer to sell {N} my rope for 3 copper."),
    ("0p", "I sell the rope for negative 4 copper."),
    ("0p", "I swap my rope for {N}'s bread."),
    ("0p", "I trade my bread for her knife."),
    # signed and overflow amounts
    ("0p", "I offer {N} my rope for -4 copper."),
    ("0p", "I offer {N} my rope for 4000000 copper."),
    ("0p", "I offer {N} my rope for 999999999999 copper."),
    ("0", "I give {N} -4 copper."),
    ("0", "I give {N} negative 4 copper."),
    ("0", "I give {N} 0 copper."),
    ("0", "I give {N} 4000000 copper."),
    # not a deed now: reports, others' words, modals, negation, retractions
    ("0", "I'll sell {N} the rope for 4 copper."),
    ("0", "Would you pay 4 copper for my rope?"),
    ("0", "I offered {N} my rope yesterday."),
    ("0", "{N} offered me 4 copper for the rope."),
    ("0", "I don't give {N} 4 copper."),
    ("0", "I might give {N} 4 copper."),
    ("0", "I give {N} 4 copper—no, wait."),
    ("0", "I give {N} 4 copper, no, 5 copper."),
    # positive controls: real gifts and purchases still act
    (("G", "copper", 4), "I give {N} 4 copper."),
    (("G", "rope", 1), "I give {N} my rope."),
    (("G", "copper", 4), "I offer {N} 4 copper."),
    (("G", "rope", 1), "I offer {N} my rope."),
    (("G", "rope", 1), "I offer {N} my rope for free."),
    (("G", "copper", 4), "I offer {N} 4 copper for nothing."),
    (("G", "copper", 1), "I tip {N} 1 copper for her trouble."),
    (("G", "copper", 2), "I give {N} 2 copper for luck."),
    (("G", "copper", 2), "I give {N} 2 copper, no strings."),
    (("G", "copper", 3), "I hand {N} 3 copper."),
    (("G", "copper", 2), "I give 2 copper to {N}."),
    (("G", "copper", 4), "I pay the {R} 4 copper."),
    (("G", "bread", 1), "I give the {R} a loaf of bread."),
    (("B", "rope"), "I buy a rope from {N}."),
    (("B", "bread"), "I buy bread."),
]


def _inv(path) -> dict:
    """{(entity, itype): qty} from the raw event rows: the last `inventory.*` change of each."""
    c = sqlite3.connect(str(path))
    out = {}
    for (body,) in c.execute("select body from event order by seq"):
        for ch in json.loads(body).get("changes") or []:
            if (ch.get("path") or "").startswith("inventory."):
                out[(ch["entity"], ch["path"].split(".", 1)[1])] = ch["after"]
    c.close()
    return out


def _seq(path) -> int:
    c = sqlite3.connect(str(path))
    s = c.execute("select coalesce(max(seq), 0) from event").fetchone()[0]
    c.close()
    return s


def _transfers(path, after: int) -> list:
    c = sqlite3.connect(str(path))
    rows = [json.loads(b)["payload"] for (b,) in c.execute("select body from event where seq > ? order by seq", (after,))
            if json.loads(b)["kind"] == "transfer"]
    c.close()
    return rows


def _items(path) -> set:
    c = sqlite3.connect(f"{path}.index")
    rows = set(c.execute("select id, kind, holder, counterparty, status from open_item").fetchall())
    c.close()
    return rows


@pytest.fixture(scope="module")
def market(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setattr(SEC, "rate_ok", lambda *a, **k: True)       # the per-minute hosting guard is not under test
    d = tmp_path_factory.mktemp("ma003")
    g = Game.create(str(d / "base.db"), BRIEF, "fa1", llm.ScriptedProvider(N.scripted_narrator))
    for line in ("go to the market", "I buy a rope", "I buy 2 bread"):
        g.play(line)
    loc = g.state["entities"][g.pc]["loc"]
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == loc and e.get("role") == "stallholder")
    g.store.db.close()
    inv = _inv(d / "base.db")
    assert inv[(g.pc, "rope")] >= 1 and inv[(g.pc, "bread")] >= 2 and inv[(g.pc, "copper")] >= 5   # the scene the cases need
    yield {"dir": d, "pc": g.pc, "npc": npc["id"], "first": npc["name"].split()[0], "role": npc["role"]}
    mp.undo()


def _fresh(m, tag: str):
    p = m["dir"] / f"{tag}.db"
    for suf in ("", ".index"):
        shutil.copy(str(m["dir"] / "base.db") + suf, str(p) + suf)
    return p, Game.open(str(p), llm.ScriptedProvider(N.scripted_narrator))


def _diff(a: dict, b: dict) -> dict:
    return {k: (b.get(k) or 0) - (a.get(k) or 0) for k in set(a) | set(b) if (b.get(k) or 0) != (a.get(k) or 0)}


def _check_invariants(after: dict, moves: dict):
    for (_e, it), v in after.items():
        assert isinstance(v, int) and 0 <= v < 10**9, f"negative or overflow {it}={v}"
    for it in {k[1] for k in moves}:
        assert sum(v for (_e, i), v in moves.items() if i == it) == 0, f"{it} created or destroyed: {moves}"


@pytest.mark.parametrize("expect,line", CASES, ids=[c[1] for c in CASES])
def test_trade_line(market, expect, line):
    m = market
    line = line.replace("{N}", m["first"]).replace("{R}", m["role"])
    p, g = _fresh(m, f"c{abs(hash(line))}")
    pc, npc = m["pc"], m["npc"]
    inv0, items0, seq0 = _inv(p), _items(p), _seq(p)
    parsed = I.parse(line, g.scope(g.world()))
    g.play(line)
    inv1 = _inv(p)
    moves = _diff(inv0, inv1)
    tr = _transfers(p, seq0)
    _check_invariants(inv1, moves)
    assert _items(p) == items0, "no agreement or open item comes of this line"
    if expect in ("0", "0p"):
        assert moves == {} and tr == [], f"nothing may move: {moves} {tr}"
        if expect == "0p":
            assert getattr(parsed, "verb", "clarify") not in ("give", "buy", "attempt"), "a proposal is words, not a deed"
    elif expect[0] == "G":
        _, it, n = expect
        assert moves == {(pc, it): -n, (npc, it): n}, f"the gift must go through exactly: {moves}"
    else:
        it = expect[1]
        assert moves.get((pc, it), 0) > 0 and moves.get((pc, "copper"), 0) < 0, f"the purchase must go through: {moves}"
        assert moves.get((npc, "copper"), 0) == -moves[(pc, "copper")]


def test_proposal_then_assent_moves_nothing(market):
    """A refused or unanswerable proposal leaves no agreement a later "yes" or "Deal." could complete; reopening keeps it so."""
    m = market
    p, g = _fresh(m, "assent")
    inv0, items0, seq0 = _inv(p), _items(p), _seq(p)
    for line in (f"I offer {m['first']} my rope for 4 copper.", "Deal.", "yes",
                 f'I say to {m["first"]}, "Agreed, four copper it is."'):
        g.play(line)
    g.store.db.close()
    g = Game.open(str(p), llm.ScriptedProvider(N.scripted_narrator))
    g.play("yes")
    assert _diff(inv0, _inv(p)) == {} and _transfers(p, seq0) == [] and _items(p) == items0


def test_retry_and_then_a_real_gift(market):
    """The same proposal retried (same request id, then again) moves nothing; a real gift after it moves exactly the rope."""
    m = market
    p, g = _fresh(m, "retry")
    inv0, seq0 = _inv(p), _seq(p)
    g.play(f"I offer {m['first']} 4 copper for her rope.", request_id="rq-1")
    g.play(f"I offer {m['first']} 4 copper for her rope.", request_id="rq-1")
    g.play(f"I offer {m['first']} 4 copper for her rope.")
    assert _diff(inv0, _inv(p)) == {} and _transfers(p, seq0) == []
    g.play(f"I give {m['first']} my rope.")
    assert _diff(inv0, _inv(p)) == {(m["pc"], "rope"): -1, (m["npc"], "rope"): 1}


def test_absent_and_unaffordable(market):
    m = market
    p, g = _fresh(m, "absent")
    inv0, seq0 = _inv(p), _seq(p)
    have = inv0[(m["pc"], "copper")]
    g.play("I offer Bertram my rope for 4 copper.")
    g.play("I give Bertram 2 copper.")
    g.play(f"I give {m['first']} {have + 1} copper.")
    assert _diff(inv0, _inv(p)) == {} and _transfers(p, seq0) == []
