"""P4 memory integrity: a telling becomes a stored claim only when the PC tells a present, addressed listener something now.

Decided before running, and read from raw state (the committed event rows, by SQL), never from narration or the
function under test:

  - a present assertive telling by the PC to an addressed listener stores exactly one claim (kind pc_said, by the PC,
    truth unknown: reported information, never canon) and exactly one `tell`, PC -> that listener;
  - nobody else is told: no `tell` or `learn` of that claim reaches anyone but the addressed listener;
  - a negated, hypothetical, supposed, future, embedded or near-miss telling, the PC's account of an earlier telling, a
    question, someone else's narrated or quoted telling, a telling with no content, one taken back later in the same
    line, and words said to the room with nobody addressed store nothing;
  - a passed-on report keeps its source (ids.attributed_to) and is still the PC's report, not the source's claim;
  - a retried request and a repeated telling never duplicate the claim; a reopened campaign replays to the same claims.
"""
import json

import pytest

from runtime import llm, narration as N, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def setup(seed, path=":memory:"):
    g = turn.Game.create(path, BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    m = next(i for i, e in E.items() if e.get("role") == "innkeeper")
    here = {p["id"] for p in g.world().present()}
    o = next(p["id"] for p in g.world().present() if p["id"] != m)
    e = next(i for i, x in sorted(E.items()) if x.get("type") == "npc" and i not in here)
    return g, m, o, e


def rows(g, after=0):
    return [json.loads(b) for (b,) in g.store.db.execute("SELECT body FROM event WHERE seq > ? ORDER BY seq", (after,))]


def told(g, after, marker):
    """(claims whose statement carries the marker, [(speaker, listener)] of every tell or learn of them), from the log."""
    evs = rows(g, after)
    claims = {e["payload"]["id"]: e["payload"] for e in evs if e["kind"] == "claim" and marker in e["payload"]["statement"].lower()}
    to = [(e["payload"]["speaker"], e["payload"]["listener"]) for e in evs if e["kind"] == "tell" and e["payload"]["claim_id"] in claims]
    to += [("learn", e["payload"]["entity"]) for e in evs if e["kind"] == "learn" and e["payload"]["claim_id"] in claims]
    return claims, to


def play(g, m, o, e, line, pre=()):
    E = g.state["entities"]
    fmt = dict(m=E[m]["short"], o=E[o]["short"], e=E[e]["name"])
    for p in pre:
        g.play(p.format(**fmt))
    seq0 = g.state["seq"]
    r = g.play(line.format(**fmt))
    assert r.kind in ("turn", "clarify"), r
    return seq0


VALID = [  # (to, marker, line, prelude)
    ("m", "bridge", "{m}, the bridge is out.", ()),
    ("m", "mill", "I tell {m} that the mill burned down.", ()),
    ("m", "well", 'I tell {m}, "The well is poisoned."', ()),
    ("m", "ford", "I tell {m} that the ford is not safe.", ()),
    ("m", "toll", "I inform {m} that the toll has doubled.", ()),
    ("m", "bandits", "I warn {m} that bandits watch the pass.", ()),
    ("m", "brewer", "I tell {m} that the brewer cheats at dice. I mean it.", ()),
    ("m", "cellar", 'I tell {m}, "The cellar is full of rats," and leave it at that.', ()),
    ("o", "quarry", "I tell {o} that the quarry has flooded.", ("Hello, {m}.",)),
    ("o", "tannery", "{o}, the tannery is closing for good.", ("Hello, {m}.",)),
    ("m", "granary", "The granary is empty.", ("Hello, {m}.",)),
]

NOT_TOLD = [  # (marker, line, prelude)
    ("bridge", "I don't tell {m} that the bridge is out.", ()),
    ("road", "I refuse to tell {m} that the road is flooded.", ()),
    ("ford", "I decide not to tell {m} that the ford is unsafe.", ()),
    ("smith", "I might tell {m} that the smith is a smuggler.", ()),
    ("brewer", "I should tell {m} that the brewer cheats at dice.", ()),
    ("lighthouse", "Suppose I tell {m} that the lighthouse keeper is ill.", ()),
    ("orchard", "I think about telling {m} that the orchard was sold.", ()),
    ("tannery", "I want to tell {m} that the tannery is closing.", ()),
    ("well", "I almost tell {m} that the well is poisoned.", ()),
    ("mill", "I told {m} yesterday that the mill burned down.", ()),
    ("ferry", "Earlier I told {m} that the ferry sank.", ()),
    ("granary", "I had told {m} that the granary is empty.", ()),
    ("bridge", "{m}, is the bridge out?", ()),
    ("ferry", "I ask {m} whether the ferry sank.", ()),
    ("mill", "{e} tells {m} that the mill burned down.", ()),
    ("well", "{o} whispers to {m} that the well is poisoned.", ()),
    ("ferry", '{o} says, "The ferry sank last night."', ()),
    ("bridge", "I tell {m} that the bridge is out. No, wait, I take that back.", ()),
    ("ferry", "I tell {m} that the ferry sank. Actually, no, it didn't, I was wrong.", ()),
    ("mill", "{m}, the mill burned down. No, I'm only joking.", ()),
    ("lighthouse", "I tell {m} that the lighthouse keeper is ill. I'm lying, of course not.", ()),
    ("toll", "I tell {m} everything.", ()),
    ("ferry", "The ferry sank last night.", ()),                       # two people here, nobody addressed
    ("road", "I tell {e} that the road is flooded.", ("Hello, {m}.",)),  # the listener is not here
]


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
@pytest.mark.parametrize("to,marker,line,pre", VALID)
def test_a_present_telling_is_stored_once_for_the_addressed_listener_only(seed, to, marker, line, pre):
    g, m, o, e = setup(seed)
    want = {"m": m, "o": o}[to]
    seq0 = play(g, m, o, e, line, pre)
    claims, to_ = told(g, seq0, marker)
    assert len(claims) == 1, claims
    c = next(iter(claims.values()))
    assert c["kind"] == "pc_said" and c["by"] == g.pc and c["truth"] == "unknown"     # reported, never canon
    assert c.get("origin", {}).get("t") is not None                                   # temporal context
    assert to_ == [(g.pc, want)]                                                      # the addressed listener, nobody else
    assert not [x for x in g.store.db.execute("SELECT 1 FROM event WHERE seq > ? AND json_extract(body, '$.kind') = 'claim' "
                                              "AND json_extract(body, '$.payload.truth') = 'true' AND lower(json_extract(body, "
                                              "'$.payload.statement')) LIKE ?", (seq0, f"%{marker}%"))]


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
@pytest.mark.parametrize("marker,line,pre", NOT_TOLD)
def test_no_claim_for_what_is_not_a_present_telling(seed, marker, line, pre):
    g, m, o, e = setup(seed)
    seq0 = play(g, m, o, e, line, pre)
    claims, to_ = told(g, seq0, marker)
    assert not claims and not to_, (claims, to_)


def test_a_passed_on_report_keeps_its_source_and_stays_the_pcs_report():
    g, m, o, e = setup("cv1")
    seq0 = play(g, m, o, e, "I tell {m} that {e} said the road is flooded.")
    claims, to_ = told(g, seq0, "road")
    assert len(claims) == 1 and to_ == [(g.pc, m)]
    c = next(iter(claims.values()))
    assert c["by"] == g.pc and (c.get("ids") or {}).get("attributed_to") == e and c["truth"] == "unknown"
    assert not [r for r in rows(g, seq0) if r["kind"] in ("tell", "learn") and e in (r["payload"].get("speaker"), r["payload"].get("listener"),
                                                                                   r["payload"].get("entity"))]


def test_a_bystander_and_a_later_listener_never_hold_the_pcs_telling():
    g, m, o, e = setup("cv1")
    seq0 = play(g, m, o, e, "I tell {m} that the mill burned down.")
    play(g, m, o, e, "{o}, what news of the mill?")
    play(g, m, o, e, "{o}, have you heard anything about the mill burning?")
    claims, to_ = told(g, seq0, "mill")
    assert len(claims) == 1 and to_ == [(g.pc, m)]
    pc_claims = {r["payload"]["id"] for r in rows(g) if r["kind"] == "claim" and r["payload"].get("by") == g.pc}
    assert not [r for r in rows(g) if r["kind"] in ("tell", "learn") and r["payload"].get("claim_id") in pc_claims
                and o in (r["payload"].get("listener"), r["payload"].get("entity"))]


def test_retry_and_repetition_never_duplicate_a_claim(tmp_path):
    path = str(tmp_path / "c.db")
    g, m, o, e = setup("cv1", path)
    line = "I tell {m} that the mill burned down.".format(m=g.state["entities"][m]["short"])
    seq0 = g.state["seq"]
    g.play(line, request_id="req-1")
    g.play(line, request_id="req-1")                      # the same request retried: the ledger answers, nothing new
    g.play(line)                                          # told again: they already have it from the PC
    claims, to_ = told(g, seq0, "mill")
    assert len(claims) == 1 and to_ == [(g.pc, m)]
    before = g.store.db.execute("SELECT count(*) FROM event").fetchone()[0]
    state_claims = {k: v["statement"] for k, v in g.state["claims"].items()}
    g.store.db.close()
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)   # replayed from the log
    assert g2.store.db.execute("SELECT count(*) FROM event").fetchone()[0] == before
    assert {k: v["statement"] for k, v in g2.state["claims"].items()} == state_claims
