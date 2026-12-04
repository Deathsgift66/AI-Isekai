"""Bring-your-own-AI play: the MCP server (runtime/mcp_server.py), the relay packet (runtime/relay.py) and the offline fixes
found playing it (a short wait's wording, a wish said as typed, the opening place kept in the codex)."""
import json

import pytest

from runtime import mcp_server as MS


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    return MS.Server(tmp_path_factory.mktemp("isekai"))


def _call(srv, tool, **args):
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})
    res = r["result"]
    return res["content"][0]["text"], res.get("isError", False)


def test_handshake_lists_tools_and_gives_the_guide(srv):
    init = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})["result"]
    assert init["capabilities"] == {"tools": {}} and "narrator" in init["instructions"]
    assert srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = {t["name"] for t in srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
    assert names == {"new_game", "act", "resume_game", "list_games"}


def test_no_story_without_consent(srv):
    text, err = _call(srv, "new_game", accept_terms=True, age_confirmed=False, campaign="nope")
    assert not err and text.startswith("Nothing was created") and not (srv.home / "nope.db").exists()


def test_bad_campaign_name_is_refused(srv):
    text, err = _call(srv, "new_game", accept_terms=True, age_confirmed=True, campaign="../x")
    assert err and "letters" in text


def test_play_through_mcp(srv):
    text, err = _call(srv, "new_game", accept_terms=True, age_confirmed=True, campaign="t1", name="Mira", pronoun="she",
                      background="A nurse who fell asleep on a night shift", want="find who summoned me", seed="demo")
    assert not err and "Mira" in text and "find who summoned me" in text and "Aya" not in text
    text, err = _call(srv, "act", text="ask the innkeeper about work")
    assert not err and "NARRATION BRIEF" in text and "ENGINE TEXT" in text and "SCENE CARD" in text
    brief = json.loads(text.split("NARRATION BRIEF\n", 1)[1].split("\n\n", 1)[0])
    assert brief["beats"] and "idiolect" not in json.dumps(brief)
    text, _ = _call(srv, "act", text="ask the innkeeper about work")
    assert "SCENE CARD" not in text                       # sent again only when it changes
    text, _ = _call(srv, "act", text="I want to go home to my sister")
    assert '"I want to go home to my sister."' in text     # words said as typed, never the deed-tidied "I go home"
    _call(srv, "act", text="walk to the market")
    text, _ = _call(srv, "act", text="/codex")
    places = text.split("Places: ", 1)[1].split("\n", 1)[0]
    assert "Market" in places and len(places.split(", ")) >= 2   # the inn the story opened in is still known
    text, _ = _call(srv, "act", text="look around")
    assert "narrate the engine text" in text           # a look has no brief, but the chat model still tells it
    text, _ = _call(srv, "act", text="/who innkeeper")
    assert "show the engine text to the player as it is" in text
    text, _ = _call(srv, "act", text="/terms")
    assert text.startswith("Game page")
    srv.games.clear()
    text, err = _call(srv, "resume_game", campaign="t1")
    assert not err and "reopened" in text
    assert "t1" in _call(srv, "list_games")[0]


def test_short_wait_does_not_announce_the_same_part_of_day(srv):
    _call(srv, "act", campaign="t1", text="wait 10 minutes")
    text, _ = _call(srv, "act", campaign="t1", text="wait 10 minutes")
    engine = text.split("ENGINE TEXT\n", 1)[1]
    assert not any(s in engine for s in ("comes.", "slip by into", "It is morning now", "it is morning."))
