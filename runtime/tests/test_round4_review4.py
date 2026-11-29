"""Round 4 review, batch 4: checkpoint authentication, one watch lead a day, no distant death told without a
knowledge route, and heirs who already inherited (with all-or-nothing off-screen advances)."""
import copy
import hashlib
import json
import types

import pytest
import zstandard

from runtime import (llm, lifecourse as LIFE, mystery as MYS, narration as N, offscreen as OFF, project, scale as SCALE,
                     security as SEC, speech as SP, turn, watch as W)
from runtime import calendar as cal
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.world import _settlement

KEY = "server-secret"


def scripted():
    return llm.ScriptedProvider(N.scripted_narrator)


# ---------- 1. checkpoint contents are authenticated by the server key ----------

def _campaign(tmp_path, monkeypatch, seed="c4a"):
    monkeypatch.setenv(SEC.SR["chain_key_env"], KEY)
    monkeypatch.setitem(SCALE.SC, "checkpoint_every_events", 30)
    path = str(tmp_path / "c.db")
    g = turn.Game.create(path, BRIEF, seed, scripted(), now_fn=NOW)
    for line in ["go to the market", "look around", "wait an hour", "look around"]:
        g.play(line)
    assert g.store.checkpoint_seq() >= 0
    return g, path


def _forge(store, pc, keep_mac=True):
    """What an attacker with write access does: edit the newest checkpoint's state, recompute its (unkeyed) state hash
    and keep the original chain head."""
    seq, header_s, comp = store.db.execute("SELECT seq, header, body FROM checkpoint ORDER BY seq DESC LIMIT 1").fetchone()
    header = json.loads(header_s)
    state = json.loads(zstandard.ZstdDecompressor().decompress(comp, max_output_size=header["size"] * 2 + 1024))
    state["entities"][pc]["inventory"]["copper"] += 1000
    body = project.records(state)
    header |= {"state_hash": hashlib.sha256(body).hexdigest(), "size": len(body)}
    if not keep_mac:
        header.pop("mac", None)
    with store.tx() as db:
        db.execute("UPDATE checkpoint SET header=?, body=? WHERE seq=?",
                   (json.dumps(header), zstandard.ZstdCompressor(level=3).compress(body), seq))
    return seq


@pytest.mark.parametrize("keep_mac", [True, False])
def test_forged_checkpoint_is_rebuilt_from_history_and_reported(tmp_path, monkeypatch, keep_mac):
    g, path = _campaign(tmp_path, monkeypatch)
    real = g.state["entities"][g.pc]["inventory"]["copper"]
    assert g.store.verify()["ok"]
    seq = _forge(g.store, g.pc, keep_mac)
    v = g.store.verify()                                       # verify() now names the forged snapshot
    assert not v["ok"] and any(f"checkpoint at seq {seq}" in p for p in v["problems"])
    b = g.store.bridge()                                       # the bridge never trusts it either
    assert b is None or b[2]["entities"][g.pc]["inventory"]["copper"] < real + 1000
    g2 = turn.Game.open(path, scripted(), now_fn=NOW)
    assert g2.state["entities"][g.pc]["inventory"]["copper"] == real          # not 1000 more
    assert project.records(g2.state) == project.records(project.replay(g2.store.events()))
    # the rebuild left a freshly signed checkpoint, so the next open does not replay everything again
    head = g2.store.head()[0]
    rows = g2.store.db.execute("SELECT seq, header FROM checkpoint").fetchall()
    assert any(s == head for s, _ in rows)
    cid = g2.store.get_meta("campaign_id")
    assert all(SEC.checkpoint_trusted(cid, json.loads(h), KEY.encode()) for _, h in rows)
    assert g2.store.verify()["ok"]


def test_unsigned_checkpoint_is_not_trusted_when_a_key_is_configured(tmp_path, monkeypatch):
    monkeypatch.delenv(SEC.SR["chain_key_env"], raising=False)
    monkeypatch.setitem(SCALE.SC, "checkpoint_every_events", 30)
    path = str(tmp_path / "c.db")
    g = turn.Game.create(path, BRIEF, "c4b", scripted(), now_fn=NOW)
    g.play("go to the market")
    g.play("look around")
    assert g.store.checkpoint_seq() >= 0
    hs = [json.loads(h) for (h,) in g.store.db.execute("SELECT header FROM checkpoint")]
    assert all("mac" not in h for h in hs)                     # no key: written and trusted as before
    real = g.state["entities"][g.pc]["inventory"]["copper"]
    _forge(g.store, g.pc)
    monkeypatch.setenv(SEC.SR["chain_key_env"], KEY)
    st = g.store.state_at()                                    # an unsigned (pre-key) snapshot is rebuilt, not trusted
    assert st["entities"][g.pc]["inventory"]["copper"] == real


# ---------- 2. one investigation lead per day, across turns ----------

def test_the_watch_gathers_at_most_one_lead_a_day(monkeypatch):
    monkeypatch.setitem(W.WT, "investigate_daily", 1.0)
    monkeypatch.setitem(W.WT, "report_base", 0.0)
    g = turn.Game.create(":memory:", BRIEF, "p34", scripted(), now_fn=NOW)
    g.play("go to the market")
    tid = MYS.open_mysteries(g.state)[0]
    cl = MYS.clues(g.state, tid)
    leads = {c for r, c in cl.items() if r not in ("truth", "announce", "physical")}
    ms = W.members(g.state, g.region, _settlement(g.region, g.state["entities"][tid]["site"]))
    st = copy.deepcopy(g.state)
    st["clock"] += 3 * 1440
    out = types.SimpleNamespace(beats=[], stop=None, referee=None)
    told = 0
    for _ in range(3):                                         # three turns at the same world time
        st, evs = g.justice(st, [], out, 99)
        told += sum(1 for e in evs if e["kind"] == "tell" and e["payload"]["claim_id"] in leads and e["payload"]["listener"] in ms)
    assert told == 1
    assert st["entities"][tid]["stage"] == "open"
    st = copy.deepcopy(st)
    st["clock"] += 1440                                        # the next day brings the next lead
    st, evs = g.justice(st, [], out, 99)
    assert any(e["kind"] == "tell" and e["payload"]["claim_id"] in leads for e in evs)


# ---------- 3. a distant death is told only by someone with a way to know it ----------

def _distant_dead(seed="c4s"):
    g = turn.Game.create(":memory:", BRIEF, seed, scripted(), now_fn=NOW)
    g.play("go to the market")
    here = _settlement(g.region, g.state["entities"][g.pc]["loc"])
    far = next(s for s in g.region["settlements"] if s["id"] != here)
    st = copy.deepcopy(g.state)
    ents = st["entities"]
    speaker = next(k for k, e in sorted(ents.items()) if e.get("type") == "npc" and e.get("loc") == ents[g.pc]["loc"]
                   and e.get("status", "alive") == "alive")
    template = next(e for e in ents.values() if e.get("type") == "npc")
    ents["NPC-999999"] = dict(copy.deepcopy(template), id="NPC-999999", name="Oswin Farrow", short="Oswin", loc=far["id"],
                              home_loc=far["id"], status="dead", partner=None)
    return g, st, speaker


def _ask(g, st, speaker):
    w = g.world(st)
    return SP.plan(w, speaker, '"Where is Oswin Farrow?"', "Where is Oswin Farrow?", 9, [])


def test_a_distant_death_is_not_disclosed_without_a_knowledge_route():
    g, st, speaker = _distant_dead()
    p = _ask(g, st, speaker)
    assert "gone" not in p.say and p.act == "dont_know", (p.act, p.say)


def test_a_distant_death_is_told_by_someone_who_heard_of_it():
    g, st, speaker = _distant_dead()
    cid = "CLM-%06d" % (1 + max(int(k.split("-")[1]) for k in st["claims"]))
    t, n = st["clock"], g.store.last_turn() + 1
    st, _ = g._raw(st, "claim", {"id": cid, "statement": "Oswin Farrow has died", "truth": "true", "sensitivity": "local",
                                 "about": "NPC-999999", "kind": "news", "deed": "death"}, t, t, n)
    st, _ = g._raw(st, "learn", {"entity": speaker, "claim_id": cid, "route": "told_by"}, t, t, n, parts=[(speaker, "actor")])
    p = _ask(g, st, speaker)
    assert p.act == "answer" and "gone" in p.say


# ---------- 4. an heir who already inherited, and all-or-nothing advances ----------

def _dying_trader_with_partner(seed="lc6"):
    g = turn.Game.create(":memory:", BRIEF, seed, scripted(), now_fn=NOW)
    g.play("go to the market")
    here = _settlement(g.region, g.state["entities"][g.pc]["loc"])
    folk = OFF.townsfolk(g.state, g.region, here)
    trader = next(k for k in folk if OFF._sells(g.state["entities"][k].get("role")))
    other = next(k for k in folk if k != trader and not OFF._sells(g.state["entities"][k].get("role")))
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][trader] |= {"partner": other, "illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying",
                                                              "dying_since": d - 1, "treated_until": None}}
    st["entities"][other]["partner"] = trader
    return g, st, here, trader, other, d


def test_an_heir_who_already_inherited_is_passed_over_consistently(monkeypatch):
    g, st, here, trader, other, d = _dying_trader_with_partner()
    earlier = next(k for k in OFF.townsfolk(st, g.region, here) if k not in (trader, other))
    st["entities"][other]["heir_of"] = earlier                 # the partner already carries on someone else's place
    role0 = st["entities"][other]["role"]
    monkeypatch.setitem(LIFE.LC, "bands", [dict(b, death_daily=1.0, recover_daily=0.0) for b in LIFE.LC["bands"]])
    props, news = OFF.advance(st, g.region, here, d, d + 1, g.seed)
    g._triples, g._news = [], news
    st2, evs = g.apply_offscreen(st, [], props, 99)
    assert len(evs) == len([p for p in props]), "every proposed step applies: none is silently skipped"
    e = st2["entities"]
    assert e[trader]["status"] == "dead"
    assert e[other]["heir_of"] == earlier and e[other]["role"] == role0
    succ = [x for x in evs if x["kind"] == "succession"]
    # R7-F2: nobody else can take the place over in this setup (no apprentice, no grown child), so `succ` is empty and the loop that
    # checks "any heir chosen" never ran. The no-heir path is now asserted to be the one under test; the heir loop has its own test below.
    assert not succ, "this setup has no other heir: the partner is passed over and nobody takes over"
    assert not any(n["deed"] == "succession" for n in news)
    assert e[other]["inventory"] == st["entities"][other]["inventory"]


def test_an_apprentice_inherits_when_the_partner_is_passed_over(monkeypatch):
    """R7-F2: the other half of the test above, where there IS another heir: the partner who already carries on someone's place is
    passed over and the apprentice takes over, and the proposal applies cleanly. Negative control: the same step without the apprentice
    produces no succession (the test above)."""
    g, st, here, trader, other, d = _dying_trader_with_partner()
    folk = OFF.townsfolk(st, g.region, here)
    earlier = next(k for k in folk if k not in (trader, other))
    apprentice = next(k for k in folk if k not in (trader, other, earlier))
    st["entities"][other]["heir_of"] = earlier
    st["entities"][apprentice]["master"] = trader
    monkeypatch.setitem(LIFE.LC, "bands", [dict(b, death_daily=1.0, recover_daily=0.0) for b in LIFE.LC["bands"]])
    props, news = OFF.advance(st, g.region, here, d, d + 1, g.seed)
    g._triples, g._news = [], news
    st2, evs = g.apply_offscreen(st, [], props, 99)
    succ = [x for x in evs if x["kind"] == "succession"]
    assert succ, "the apprentice should take over: the path under test was not reached"
    for x in succ:
        assert x["payload"]["heir"] == apprentice and x["payload"]["heir"] != other and x["payload"]["basis"] == "apprentice"
    assert st2["entities"][apprentice]["heir_of"] == trader and st2["entities"][other]["heir_of"] == earlier


def test_a_rejected_offscreen_step_leaves_none_of_the_advance_applied(monkeypatch):
    g, st, here, trader, other, d = _dying_trader_with_partner()
    monkeypatch.setitem(LIFE.LC, "bands", [dict(b, death_daily=1.0, recover_daily=0.0) for b in LIFE.LC["bands"]])
    props, news = OFF.advance(st, g.region, here, d, d + 1, g.seed)
    assert any(p.get("kind") == "succession" for p in props) and any(p.get("kind") == "economy" for p in props)
    bad = copy.deepcopy(props)
    for p in bad:                                              # the projector rejects this step (as with a second heir_of)
        if p.get("kind") == "succession":
            p["payload"]["basis"] = "apprentice"
    g._triples, g._news = [], list(news)
    events = []
    st2, evs = g.apply_offscreen(st, events, bad, 99)
    assert evs == [] and st2 is st and g._triples == [] and g._news == []
    assert any(i["request_id"] == "world-step:offscreen" for i in g.store.get_meta("incidents", []))
    g._triples = []
    st3, evs3 = g.apply_offscreen(st, [], props, 99)         # the consistent proposal applies whole
    assert len(evs3) == len(props) and st3["entities"][other]["heir_of"] == trader
