"""Phase 19 (World Simulation) acceptance tests: scarcity prices, daily trade, incidents becoming rumors that
spread through town and along roads, faction news, index parity."""
import copy

from runtime import index, knows as K, llm, narration as N, project, region as R, turn, world as W
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p19", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def test_scarcity_prices():
    base = W.ECON["prices_copper"]["bread"]
    assert W.price({"inventory": {"bread": 0}}, "bread") > base >= W.price({"inventory": {"bread": 14}}, "bread")
    assert W.price({"inventory": {}}, "meal") == W.ECON["prices_copper"]["meal"]


def test_daily_trade_moves_stock_and_coin_within_bounds():
    g = game()
    traders = [e for e in g.state["entities"].values() if e.get("type") == "npc" and any(
        i in W.ECON["stock_goods"] for i in W.ECON["role_sells"].get(e.get("role"), []))]
    before = copy.deepcopy({t["id"]: t["inventory"] for t in traders})
    g.play("wait 2 days")
    econ = [e for e in g.store.events() if e["kind"] == "economy"]
    assert econ
    for t in traders:
        inv = g.state["entities"][t["id"]]["inventory"]
        assert all(v >= 0 for v in inv.values())
        assert all(inv.get(i, 0) <= W.WR["economy"]["max_stock"] for i in W.ECON["stock_goods"])
    assert any(g.state["entities"][t]["inventory"] != before[t] for t in before)


def _incident(g):
    for _ in range(6):
        g.play("I punch the stallholder")
        inc = [k for k, c in g.state["claims"].items() if c.get("kind") == "incident"]
        if inc:
            return inc[0]
    return None


def test_incidents_become_rumors_with_witnesses_and_spread():
    g = game()
    cid = _incident(g)
    assert cid, "no blow landed in six tries"
    c = g.state["claims"][cid]
    holders = [b["holder_id"] for b in g.state["beliefs"] if b["claim_id"] == cid]
    assert holders                                         # witnesses learned it directly
    home = R.settlement_of(g.region, c["origin"]["place"])["id"]
    assert cid not in g.state.get("place_claims", {}).get(home, {})   # not yet: talk takes until evening
    g.play("wait 2 days")
    assert cid in g.state["place_claims"][home]
    nb = R.neighbors(g.region, home)
    assert any(cid in g.state["place_claims"].get(x, {}) for x, _ in nb)
    resident = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] not in holders
                    and R.settlement_of(g.region, e["home_loc"])["id"] == home)
    assert K.knows(g.memory.db, resident["id"], cid, g.state["clock"]).layer == 3


def test_faction_news_when_a_clock_fills():
    g = game()
    st = copy.deepcopy(g.state)
    fac = next(e for e in st["entities"].values() if e.get("type") == "faction")
    fac["clock"]["filled"] = fac["clock"]["segments"]
    g.state = st
    g.play("wait an hour")
    news = [c for c in g.state["claims"].values() if c.get("kind") == "faction_news" and c["about"] == fac["id"]]
    assert news and news[0]["sensitivity"] == "public"


def test_world_life_replays_and_index_matches():
    g = game()
    _incident(g)
    g.play("wait 3 days")
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    db = index.open_db()
    index.rebuild(db, g.state, g.store.events())
    assert index.checksums(db) == index.checksums(g.memory.db)
