"""An innkeeper sells services, not stock goods, but still has a trade: it must never open a market stall and abandon the inn."""
from runtime import offscreen as OFF


def test_innkeeper_and_smith_keep_their_trade():
    assert not OFF._tradeless("innkeeper")
    assert not OFF._tradeless("smith")
    assert not OFF._tradeless("stallholder")


def test_people_without_a_trade_may_open_a_stall():
    assert OFF._tradeless(None)
    assert OFF._tradeless("water carrier")
