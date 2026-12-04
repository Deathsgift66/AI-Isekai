"""Creative compiler, scenarios B and C (docs/systems/45_creative_compiler.md): the same primitives in different lives.

B. Trade and construction: ordinary materials are bought, a thing is made, its sale is proposed, the buyer names a price,
   the PC agrees, and goods, coin and ownership move once.
C. A made distraction: a real noise elsewhere, someone asked to go and look decides, and what the PC does while they
   are gone is not something they saw.

Real games, offline narrator, dice forced. Oracles: the event log and projected state, with coin counted independently.
"""
import copy
import itertools
import time

import pytest

from runtime import effects as FX
from runtime import llm, narration as N, project, psychology as PSY, turn
from runtime import referee as RF
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_things_m1 import SUCCESS, canon_problems, carried, dice, ents, go, play, thing


@pytest.fixture(autouse=True)
def _pace(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))


def game(seed="cc-b"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def coin(g, eid=None):
    return ents(g)[eid or g.pc]["inventory"].get("copper", 0)


def all_coin(g):
    return sum((e.get("inventory") or {}).get("copper", 0) for e in ents(g).values() if e.get("type") in ("pc", "npc"))


def holders(g, iid):
    return sorted(k for k, e in ents(g).items() if (e.get("inventory") or {}).get(iid))


def made(g):
    return sorted(k for k, q in ents(g)[g.pc]["inventory"].items() if q and ents(g).get(k, {}).get("made_by") == g.pc)


def at_market_with_a_snare(g):
    go(g, "market")
    seller = next(p for p in g.world().present() if p["role"] == "stallholder")["id"]
    play(g, "I buy a rope.")
    play(g, "I craft a snare from the rope.")
    (snare,) = made(g)
    return seller, snare


# ---------- B: make it, then sell it ----------

def test_b_materials_to_thing_to_sale(monkeypatch):
    g = game()
    total = all_coin(g)
    buyer, snare = at_market_with_a_snare(g)
    assert ents(g)[snare]["owner"] == g.pc and "rope" not in {k for k, q in ents(g)[g.pc]["inventory"].items() if q}
    before = (coin(g), coin(g, buyer))
    evs, text = play(g, 'I ask the stallholder, "Will you buy my snare?"')   # the question form: an offer (a plain "I sell" sells at the bid, 2026-12-02)
    assert not [e for e in evs if e["kind"] in ("transfer", "alter", "roll", "promise")]     # a proposal is words (MA-003)
    assert (coin(g), coin(g, buyer)) == before and holders(g, snare) == [g.pc] and "copper" in text
    evs, text = play(g, "yes")
    price = before[1] - coin(g, buyer)
    worth = ents(g)[snare]["value"]
    assert 0 < price <= worth * PSY.PS["buy_made_rate"] and coin(g) == before[0] + price
    assert holders(g, snare) == [buyer] and ents(g)[snare]["owner"] == buyer             # theirs now, in fact and in name
    assert [e["kind"] for e in evs if e["kind"] in ("transfer", "alter")] == ["transfer", "transfer", "alter"]
    assert all_coin(g) == total and not canon_problems(g.state)                          # no coin from nowhere
    evs, _ = play(g, "yes")                                                              # the offer is spent
    assert not [e for e in evs if e["kind"] in ("transfer", "alter")] and coin(g) == before[0] + price
    assert PSY.decide(g.world(), buyer, "buy", snare).choice == "decline"                # nobody agrees to buy what is not in hand
    evs, _ = play(g, 'I ask the stallholder, "Will you buy my snare?"')   # and it is no longer the PC's to sell
    play(g, "yes")
    assert coin(g) == before[0] + price and holders(g, snare) == [buyer]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_b_no_yes_no_sale_and_a_yes_to_someone_else_is_not_a_yes(monkeypatch):
    g = game()
    buyer, snare = at_market_with_a_snare(g)
    c0 = coin(g)
    play(g, 'I ask the stallholder, "Will you buy my snare?"')   # an offer (2026-12-02: the question form)
    play(g, "No, I will keep it.")
    assert holders(g, snare) == [g.pc] and coin(g) == c0
    play(g, "yes")                                                                       # the refusal cancelled it
    assert holders(g, snare) == [g.pc] and coin(g) == c0
    play(g, 'I ask the stallholder, "Will you buy my snare?"')
    go(g, "inn")
    g.play("yes")                                                                        # said to another person, elsewhere
    assert holders(g, snare) == [g.pc] and coin(g) == c0


def test_b_goods_sold_back_never_profit(monkeypatch):
    g = game()
    go(g, "market")
    buyer = next(p for p in g.world().present() if p["role"] == "stallholder")["id"]
    c0, total = coin(g), all_coin(g)
    play(g, "I buy a rope.")
    paid = c0 - coin(g)
    play(g, 'I ask the stallholder, "Will you buy this rope?"')
    play(g, "yes")
    after = coin(g)
    assert ents(g)[g.pc]["inventory"].get("rope", 0) == 0 and 0 < after - (c0 - paid) < paid   # back for less than it cost
    assert all_coin(g) == total
    play(g, 'I ask the stallholder, "Will you buy this rope?"')                         # none left to sell
    evs, _ = play(g, "yes")
    assert coin(g) == after and not [e for e in evs if e["kind"] == "transfer"]


def test_b_who_will_not_buy(monkeypatch):
    g = game()
    keeper = next(p for p in g.world().present() if p["role"] == "innkeeper")["id"]
    play(g, "I break a leg off the table.")
    (leg,) = carried(g)
    w = g.world()
    assert PSY.decide(w, keeper, "buy", leg).say.startswith("says that is theirs already")       # their own table leg
    assert PSY.decide(w, keeper, "buy", "ITM-999999").choice == "decline"                        # nothing of the kind
    assert PSY.decide(w, keeper, "buy", "rope").choice == "decline"                              # not held, not their trade
    nobody = next(k for k, e in sorted(ents(g).items()) if e.get("type") == "npc" and not PSY.ECON["role_sells"].get(e.get("role")))
    assert "no trader" in PSY.decide(w, nobody, "buy", leg).say
    watch = next(k for k, e in ents(g).items() if e.get("keepsake"))
    assert PSY.decide(w, keeper, "buy", watch).choice == "decline"                               # worth nothing to a trader
    go(g, "market")
    buyer = next(p for p in g.world().present() if p["role"] == "stallholder")["id"]
    play(g, "I buy a rope.")
    play(g, "I craft a snare from the rope.")
    (snare,) = made(g)
    w2 = g.world()
    assert PSY.decide(w2, buyer, "buy", snare).choice == "accept"
    w2.state = copy.deepcopy(g.state)
    w2.state["entities"][buyer]["inventory"]["copper"] = 0
    assert "cannot spare the coin" in PSY.decide(w2, buyer, "buy", snare).say and not PSY.decide(w2, buyer, "buy", snare).events


def test_b_sale_builder_and_projector_guards(monkeypatch):
    g = game()
    buyer, snare = at_market_with_a_snare(g)
    st = g.state
    here = ents(g)[g.pc]["loc"]
    assert FX.sold(st, g.pc, buyer, snare, 1, 0, here) == []                             # no price, no sale
    assert FX.sold(st, g.pc, buyer, snare, 1, 10 ** 6, here) == []                       # more than the buyer has
    assert FX.sold(st, buyer, g.pc, snare, 1, 1, here) == []                             # the seller does not hold it
    assert FX.sold(st, g.pc, buyer, "rope", 1, 1, here) == []                            # goods the seller has none of
    base = next(e for e in reversed(g.store.events()) if e["kind"] == "make")
    ev = copy.deepcopy(base)
    ev.update(seq=st["seq"] + 1, id=f"EVT-{st['seq'] + 1:06d}", kind="alter", payload={"item": snare, "by": buyer, "op": "own"},
              changes=[{"entity": snare, "path": "owner", "op": "set", "before": g.pc, "after": buyer}])
    with pytest.raises(project.ProjectError):                                            # owning what one does not hold
        project.apply(st, ev)
    ev["payload"]["op"] = "state"
    ev["changes"][0]["after"] = g.pc
    with pytest.raises(project.ProjectError):                                            # owner is not a state
        project.apply(st, ev)


# ---------- C: a made distraction ----------

def test_c_a_real_noise_an_asked_person_and_a_deed_they_did_not_see(monkeypatch):
    g = game("a2")                                                       # a seed whose innkeeper goes when there is cause
    inn = ents(g)[g.pc]["loc"]
    keeper = next(p for p in g.world().present() if p["role"] == "innkeeper")["id"]
    respect0 = (g.state["relationships"].get(f"{keeper}|{g.pc}") or {}).get("respect", 0)
    go(g, "market")
    play(g, "I smash the crate.")                                        # the distraction: a real change in the world
    assert thing(g, "crate")["condition"] in ("damaged", "broken")
    go(g, "inn")
    evs, _ = play(g, "I ask the innkeeper to go and look at the noise outside.")
    assert ents(g)[keeper]["loc"] == ents(g)[inn]["parent"]              # their decision, on what they heard
    evs, _ = play(g, "I break a leg off the table.")                     # the opening: the owner is not there to see
    seen_by = [e["payload"]["ids"]["by"] for e in evs if e["kind"] == "claim" and e["payload"].get("kind") == "seen"]
    assert keeper not in seen_by and not [e for e in evs if e["kind"] == "relate" and e["payload"]["a"] == keeper]
    held = [b["claim_id"] for b in g.state.get("beliefs", []) if b.get("holder") == keeper]
    assert not [c for c in held if "table" in g.state["claims"][c]["statement"]]          # they do not know who did it
    assert (g.state["relationships"].get(f"{keeper}|{g.pc}") or {}).get("respect", 0) == respect0
    assert thing(g, "table")["parts"] == {"leg": 3}                      # but the table is a leg short all the same


def test_c_the_same_request_without_the_noise_or_to_a_warier_person_fails():
    g = game("a2")
    keeper = next(p for p in g.world().present() if p["role"] == "innkeeper")["id"]
    play(g, "I ask the innkeeper to go and look at the noise outside.")
    assert ents(g)[keeper]["loc"] == ents(g)[g.pc]["loc"]                # nothing to hear: they stay
    g = game("demo")                                                     # an innkeeper who will not leave their post even so
    keeper = next(p for p in g.world().present() if p["role"] == "innkeeper")["id"]
    go(g, "market")
    play(g, "I smash the crate.")
    go(g, "inn")
    _evs, text = play(g, "I ask the innkeeper to go and look at the noise outside.")
    assert ents(g)[keeper]["loc"] == ents(g)[g.pc]["loc"]
    evs, _ = play(g, "I break a leg off the table.")                     # so the deed is seen, and costs something
    assert [e["payload"]["delta"] for e in evs if e["kind"] == "relate" and e["payload"]["a"] == keeper] == [-1]


# ---------- the three scenarios share their primitives ----------

def test_scenarios_share_one_vocabulary():
    """Escape, trade and distraction are built from the same few carriers; none has a kind of its own."""
    thing_kinds = set(FX.FX["families"]["thing"]["carriers"])
    assert thing_kinds == {"alter", "create_entity"}
    assert set(FX.THING_SHAPES) == {"thing.detach", "thing.secure", "thing.release", "thing.damage", "thing.take"}
    assert {"buy", "go_look"} <= set(PSY.PS["requests"])                 # both ride the one request -> decide -> offer path


# ---------- F: a campaign written before the creative compiler ----------

def test_f_a_campaign_from_before_this_work_reopens_replays_and_plays_on(tmp_path, monkeypatch):
    """fixtures/legacy_d4315c0.db was written by the code at d4315c0 (113 events, no `alter` kind, another rules_version).
    It opens under the current rules (its checkpoint is rebuilt by replay), replays to the same records, and takes new
    deeds on things."""
    import shutil
    from pathlib import Path
    from runtime import things as T
    dst = tmp_path / "legacy.db"
    shutil.copy(Path(__file__).parent / "fixtures" / "legacy_d4315c0.db", dst)
    g = turn.Game.open(str(dst), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g.state["seq"] == 113 and not [e for e in g.store.events() if e["kind"] == "alter"]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    play(g, "I break a leg off the table.")
    here = ents(g)[g.pc]["loc"]
    assert [e["parts"] for e in T.at(g.state, here) if e["class"] == "table"] == [{"leg": 3}]
    assert project.records(project.replay(g.store.events())) == project.records(g.state) and not canon_problems(g.state)
    g.store.db.close()
    g2 = turn.Game.open(str(dst), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert project.records(g2.state) == project.records(g.state)
