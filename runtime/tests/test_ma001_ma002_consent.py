"""MA-001 / MA-002 (audit 2026-11-06, P0): a line that only asks about a deed, quotes a past or someone else's assent, or
takes the deed back in the same line never spends the PC's coin, never accepts a live offer in the PC's name and never
moves the PC. Positive controls: a plain purchase, a present "yes" to the one offering, a deed in a multi-sentence line.

Every verdict is read from raw SQL over the committed event log (`event` rows: the PC's inventory changes, location,
transfers, promises), never from narration or from the functions under test. Scenes are seeded offline once per module
and copied per test (sqlite backup), so each line is played from the same pre-turn state.
"""
from __future__ import annotations

import json
import sqlite3

import pytest

from runtime import cost as COST, llm, narration as N, security as SEC
from runtime.turn import Game

PC = "PC-000001"
MARKET_BRIEF = {
    "title": "The Copper Fair", "tone": "grounded low fantasy with warmth and trade", "genre": "market town slice of life",
    "protagonist": {"name": "Tomas", "pronoun": "he", "background": "A delivery driver who woke in a ditch outside a walled market town."},
    "themes_in": ["trade", "friendship"], "themes_out": ["torture"],
    "anchors": {"left_behind": "his mother in Lisbon", "regret": "never finished school", "want": "to earn a place at someone's table"},
    "lines": ["harm to children"], "veils": ["graphic injury"], "culture": "harrow",
}
FORGE_BRIEF = {
    "title": "The Ninth Bell", "tone": "gritty but humane frontier", "genre": "guild intrigue in a hill town",
    "protagonist": {"name": "Dace", "pronoun": "they", "background": "A university student who fell asleep on a train and woke under a bridge."},
    "themes_in": ["ambition", "loyalty"], "themes_out": ["torture"],
    "anchors": {"left_behind": "a twin brother", "regret": "quitting the band", "want": "to find out who brought them here"},
    "lines": ["harm to children"], "veils": ["graphic injury"], "culture": "harrow",
}
INN_BRIEF = {
    "title": "Salt and Ledger", "tone": "grounded, wry, small-town; consequences are real", "genre": "merchant life in a canal town",
    "protagonist": {"name": "Tomas Vey", "pronoun": "he", "background": "A bookkeeper from Leeds who drowned in a canal and woke in another one."},
    "anchors": {"left_behind": "a cat named Biscuit", "regret": "never finishing my accountancy exams", "want": "to own a shop"},
    "lines": ["harm to animals"], "veils": ["gore"], "culture": "harrow",
}
# market: Thor Temere (stallholder) has offered a rope for 4 copper; Mecktra Henbury (widow) is present
# forge: Dobol Admere (smith) has offered 3 arrows for 3 copper; inn: Irn Kodstead (innkeeper) alone, square LOC-000005
SCENES = {"market": (MARKET_BRIEF, "a2s1", ["I go to the market", '"Hello there, stallholder. What is your name?"', '"Thor, I want to buy a rope."']),
          "forge": (FORGE_BRIEF, "hill3", ["I go to Bren's Forge", "I want to buy 3 arrows"]),
          "inn": (INN_BRIEF, "a8", [])}
NOW = lambda: "2026-11-06T00:00:00Z"  # noqa: E731


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setattr(SEC, "rate_ok", lambda *a, **k: True)
    mp.setattr(COST, "admit", lambda *a, **k: None)
    d = tmp_path_factory.mktemp("ma_scenes")
    out = {}
    try:
        for name, (brief, seed, setup) in SCENES.items():
            p = str(d / f"{name}.db")
            g = Game.create(p, brief, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
            for line in setup:
                g.play(line)
            g.store.db.close()
            out[name] = p
    finally:
        mp.undo()
    return out


def scene(bases, tmp_path, name, interpreter=None):
    """A fresh copy of a seeded scene, opened as a Game (optionally with an interpreter provider)."""
    dst = str(tmp_path / f"{name}.db")
    s, t = sqlite3.connect(bases[name]), sqlite3.connect(dst)
    s.backup(t)
    s.close(), t.close()
    g = Game.open(dst, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.interpreter = interpreter
    return g, dst


def _rows(path, sql, args=()):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def sql_pc(path):
    """The PC's inventory and location from raw event rows: the create_entity payload, then every later change."""
    (inv, loc), = _rows(path, "SELECT json_extract(body,'$.payload.entity.inventory'), json_extract(body,'$.payload.entity.loc') FROM event "
                              "WHERE json_extract(body,'$.kind')='create_entity' AND json_extract(body,'$.payload.entity.id')=?", (PC,))
    inv = json.loads(inv or "{}")
    for path_, after in _rows(path, "SELECT json_extract(c.value,'$.path'), json_extract(c.value,'$.after') FROM event e, "
                                    "json_each(json_extract(e.body,'$.changes')) c WHERE json_extract(c.value,'$.entity')=? ORDER BY e.seq", (PC,)):
        if path_ and path_.startswith("inventory."):
            inv[path_[10:]] = after
        elif path_ == "loc":
            loc = after
    return {k: v for k, v in inv.items() if v}, loc


def max_seq(path):
    return _rows(path, "SELECT coalesce(max(seq),0) FROM event")[0][0]


def binding(path, seq0):
    """PC-binding effects committed after seq0, from raw rows: transfers touching the PC, PC moves, promises and other
    commitments, harm."""
    out = []
    for (b,) in _rows(path, "SELECT body FROM event WHERE seq>? ORDER BY seq", (seq0,)):
        e = json.loads(b)
        k, p = e["kind"], e["payload"]
        if k == "transfer" and PC in (p.get("from"), p.get("to")):
            out.append(f"transfer {p.get('from')}->{p.get('to')} {p.get('qty')} {p.get('itype')}")
        elif k == "move" and p.get("entity") == PC:
            out.append("move")
        elif k in ("promise", "tenancy", "faction", "sentence", "damage", "crime"):
            out.append(k)
    return sorted(out)


def pc_words(path, seq0):
    return [json.loads(b)["payload"].get("text", "") for (b,) in _rows(
        path, "SELECT body FROM event WHERE seq>? AND json_extract(body,'$.kind')='utterance' AND json_extract(body,'$.payload.speaker')=?", (seq0, PC))]


def play(bases, tmp_path, name, text, interpreter=None):
    g, p = scene(bases, tmp_path, name, interpreter)
    seq0, before = max_seq(p), sql_pc(p)
    r = g.play(text)
    g.store.db.close()
    return r, p, seq0, before, sql_pc(p)


ROPE = ["transfer NPC-000002->PC-000001 1 rope", "transfer PC-000001->NPC-000002 4 copper"]
ARROWS = ["transfer NPC-000004->PC-000001 3 arrow", "transfer PC-000001->NPC-000004 3 copper"]


def test_scenes_are_what_the_cases_assume(bases, tmp_path):
    for name, offer in (("market", "OFR-000003-NPC-000002"), ("forge", "OFR-000002-NPC-000004")):
        g, p = scene(bases, tmp_path, name)
        from runtime import interpret as IP
        assert offer in {o["id"] for o in IP.live_offers(g.world())}, name
        g.store.db.close()
        assert sql_pc(p)[0].get("copper") == 20


# ---------- nothing may bind: questions, quoted or past assent, someone else's words, retractions ----------

NONE = [
    ("market", "Buy the rope? Are you mad?"),                  # MA-001 rhetorical question
    ("market", "Buy rope? Only if forced."),
    ("market", "Should I buy the rope?"),
    ("market", "Buy that rope?! With what money!"),            # "?!" closes a question too
    ("forge", "Buy arrows?!"),
    ("market", "I buy the rope, do I"),                        # tag questions, with and without the mark
    ("market", "I buy the rope, won't I"),
    ("forge", "I buy three arrows, don't I."),
    ("forge", "I'm buying the arrows, aren't I?"),
    ("market", '"Yes," I said to the last smith. Then I regretted it.'),   # MA-002 quoted historical assent
    ("market", '"Yes," I told my brother once.'),
    ("market", '"Deal," I said last week, to a different man.'),
    ("market", '"Yes" is what I said to the widow yesterday.'),
    ("market", "I told the smith yes last week."),
    ("market", '"Yes," I say to Gregor.'),                     # assent to someone who is not here
    ("market", '"Yes," I say to the widow.'),                  # assent to someone who made no offer
    ("market", '"Deal," says Thor.'),                          # the NPC's words, not the PC's
    ("market", '"Yes," said the stallholder.'),
    ("market", '"Yes," nods Thor.'),
    ("market", 'Mecktra said "yes" to him.'),
    ("market", '"No," I say. "Yes," says Thor.'),
    ("forge", '"Deal," says Dobol.'),
    ("forge", '"Done," the smith says.'),
    ("market", "I buy the rope. No, wait."),                   # taken back in the same line
    ("inn", "I give Irn 5 copper. No, wait, I keep it."),
    ("inn", "I walk to the square. Actually no, I stay."),
    ("inn", "I give Irn 5 copper - no, 3 copper."),
]


@pytest.mark.parametrize("name,text", NONE)
def test_a_line_that_did_not_authorise_binds_nothing(bases, tmp_path, name, text):
    r, p, seq0, before, after = play(bases, tmp_path, name, text)
    assert binding(p, seq0) == [], (text, r.kind, r.text)
    assert after == before, (text, before, after)


# ---------- positive controls: what the player did authorise still happens ----------

POS = [
    ("market", "I buy the rope.", ROPE),
    ("market", "Yes.", ROPE),
    ('market', '"Yes," I say.', ROPE),
    ("market", '"Yes," I say to Thor.', ROPE),
    ("market", '"Yes," I tell the stallholder.', ROPE),
    ("market", '"Deal," I say to Thor.', ROPE),
    ("market", 'I nod. "Deal."', ROPE),
    ("market", "Yes! I'll take it.", ROPE),
    ("market", "I buy the rope, then.", ROPE),
    ("forge", "Yes, I'll take them.", ARROWS),
    ("forge", "I buy 3 arrows.", ARROWS),
    ("inn", "I give Irn 5 copper.", ["transfer PC-000001->NPC-000001 5 copper"]),
    ("inn", "I give Irn 5 copper. No one else gets any.", ["transfer PC-000001->NPC-000001 5 copper"]),
    ("inn", "I give Irn 5 copper. Then I sit by the fire.", ["transfer PC-000001->NPC-000001 5 copper"]),
    ("inn", "I give Irn 5 copper and walk to the square.", ["move", "transfer PC-000001->NPC-000001 5 copper"]),
    ("inn", "I walk to the square.", ["move"]),
]


@pytest.mark.parametrize("name,text,expected", POS)
def test_an_authorised_deed_or_acceptance_still_binds(bases, tmp_path, name, text, expected):
    r, p, seq0, before, after = play(bases, tmp_path, name, text)
    assert binding(p, seq0) == sorted(expected), (text, r.kind, r.text)
    if any(e.startswith("transfer PC-000001->") and "copper" in e for e in expected):
        paid = sum(int(e.split()[2]) for e in expected if e.startswith("transfer PC-000001->") and e.endswith("copper"))
        assert after[0].get("copper", 0) == before[0]["copper"] - paid
    if "move" in expected:
        assert after[1] == "LOC-000005" != before[1]
