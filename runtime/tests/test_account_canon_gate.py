"""Account gate: every slash command that appends events to a campaign is held when the subscription has lapsed
(archived: read and export only) and in the `read_only` exhaustion mode. Read-only commands stay available.
Driven through Account.play on real campaigns; the oracle is the campaign's own event log and state hash."""
from __future__ import annotations

import pytest

from runtime import account as ACC, calendar as cal, chain, survival as SURV, turn
from runtime.tests.test_account_ledger import Clock, account, rules
from runtime.tests.test_peoples_traits import _hurt_starborn, make, wait_days

READ_ONLY_COMMANDS = ["/status", "/health", "/codex", "/help", "/where", "/who", "/usage", "/recap", "/chronicle", "/home", "/standing"]


def _setup(tmp_path, mode, g):
    if mode == "lapsed":
        acct = account(tmp_path, Clock())
        acct.attach(g)
        acct.lapse()
    else:
        acct = account(tmp_path, Clock(), rules=rules(allowance=1, exhaustion_mode="read_only"))
        acct.attach(g)
        acct.play(g, "I juggle")                         # spends the one AI turn: the account is now exhausted
    return acct


def _held(acct, g, cmd):
    n, h = len(g.store.events()), chain.state_hash(g.state)
    r = acct.play(g, cmd)
    assert r.kind == "limit", (cmd, r.kind, r.text)
    assert len(g.store.events()) == n and chain.state_hash(g.state) == h, cmd
    assert acct.rows()[-1]["class"] in ("archived", "exhausted"), cmd


@pytest.mark.parametrize("mode", ["lapsed", "read_only"])
def test_gift_is_held(tmp_path, monkeypatch, mode):
    s, cid = _hurt_starborn(monkeypatch)
    acct = _setup(tmp_path, mode, s)
    c0 = dict(s.state["entities"][s.pc]["conditions"][cid])
    _held(acct, s, "/gift healing_touch")
    assert s.state["entities"][s.pc]["conditions"][cid] == c0


@pytest.mark.parametrize("mode", ["lapsed", "read_only"])
def test_feed_is_held(tmp_path, monkeypatch, mode):
    g = make(seed="p47v", species="vampire")
    monkeypatch.setattr(SURV, "on_road", lambda state, pc: True)      # an animal can be fed on from the open road
    acct = _setup(tmp_path, mode, g)
    _held(acct, g, "/feed animal")


@pytest.mark.parametrize("mode", ["lapsed", "read_only"])
def test_restrain_is_held(tmp_path, mode):
    g = make(seed="moon47", species="werewolf")
    wait_days(g, cal.next_full(0))
    acct = _setup(tmp_path, mode, g)
    _held(acct, g, "/restrain")
    assert "restrained" not in g.state["prose"][g.pc].get("moon", "")


@pytest.mark.parametrize("mode", ["lapsed", "read_only"])
@pytest.mark.parametrize("cmd", ["/difficulty realism", "/pronouns she/her", "/appearance hair is black",
                                 "/character note a scar", "/correct innkeeper eyes is green"])
def test_other_event_writers_are_held(tmp_path, mode, cmd):
    g = make(seed="gate1")
    acct = _setup(tmp_path, mode, g)
    _held(acct, g, cmd)


@pytest.mark.parametrize("mode", ["lapsed", "read_only"])
def test_read_only_commands_still_work(tmp_path, mode):
    g = make(seed="gate2")
    acct = _setup(tmp_path, mode, g)
    for cmd in READ_ONLY_COMMANDS:
        assert acct.play(g, cmd).kind == "command", cmd


def test_every_event_writing_command_is_registered_with_the_gate():
    """Drift guard: a command added to the engine's write list is either handled by the gate's own branches or listed."""
    handled = {"renarrate", "review", "reinterpret"}                 # metered or re-narration holds in Account.play
    settings = {"pace", "voice", "mortality", "rest", "confirm", "flag", "style"}     # campaign settings/reports: no event, not canon
    gate = set(ACC.AR["canon_write_commands"])
    assert turn.WRITE_COMMANDS - handled - settings <= gate
