"""World presets and the player's own setting (runtime/worlds.py), /help, Claude Desktop install, and two offline
speech fixes found in play: a gift is thanked, and "ask X to teach me" is the request itself."""
import json

import pytest

from runtime import intent as I, mcp_server as MS, relay as RL, turn as TURN, worlds as W
from runtime.turn import Game


@pytest.mark.parametrize("world", sorted(W.PRESETS))
def test_every_preset_starts_a_story(world, tmp_path):
    brief = {**W.build(world), "peoples": "mixed"}
    g = Game.create(str(tmp_path / "s.db"), brief, "w1", RL.CaptureProvider())
    assert g.play("look around").kind == "turn"


def test_the_players_own_setting_and_character():
    b = W.build("cozy", name="Mira", pronoun="she", tone="wistful and kind", world_rules="Bells ring at dusk.\nCats are lucky.",
                lines="spiders", want="open a bakery")
    assert b["protagonist"]["name"] == "Mira" and b["tone"] == "wistful and kind"
    assert b["world_rules"] == ["Bells ring at dusk.", "Cats are lucky."] and b["anchors"]["want"] == "open a bakery"
    assert "harm to children" in b["lines"] and "spiders" in b["lines"]   # added to the preset's limits, never replacing them
    assert W.build("mystery", name="Mira")["anchors"]["left_behind"] == W.GENERIC_ANCHORS["left_behind"]   # not the example's sister
    with pytest.raises(ValueError):
        W.build("atlantis")


def test_help_shows_examples_and_commands():
    assert "look around" in TURN.HELP_TEXT and "/codex" in TURN.HELP_TEXT and "/help" in TURN.HELP_TEXT


def test_install_claude_keeps_other_servers(tmp_path):
    cfg = tmp_path / "claude_desktop_config.json"
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}))
    MS.install_claude(cfg)
    got = json.loads(cfg.read_text())
    assert got["theme"] == "dark" and "other" in got["mcpServers"] and got["mcpServers"]["ai-isekai"]["args"][0].endswith("isekai_mcp.py")
    assert (tmp_path / "claude_desktop_config.json.bak").exists()


def test_a_gift_is_thanked_and_ask_to_teach_is_a_request(tmp_path):
    assert I.strip_frame("I ask the smith to teach me smithing") == "will you teach me smithing?"
    g = Game.create(str(tmp_path / "g.db"), {**W.build("mystery"), "peoples": "mixed"}, "demo", RL.CaptureProvider())
    text = g.play("give the innkeeper 2 copper").text
    assert any(w in text for w in ("hank", "kind", "generous", "forget")) and "I see" not in text


def test_found_playing_as_the_narrator(tmp_path):
    """Two answers the chat narrator could not have fixed, since it must follow the plan: a common word pulled up an
    old tale, and a question about where to do something was read as a price question."""
    g = Game.create(str(tmp_path / "n.db"), {**W.build("cozy", name="Wren"), "peoples": "mixed"}, "wren2", RL.CaptureProvider())
    assert "Oathfire" not in g.play("ask the innkeeper what people here like to eat").text
    text = g.play('"Is there somewhere I could bake bread in this town?"').text
    assert "price" not in text and "sell" not in text


def test_the_ai_reads_an_unclear_line_instead_of_asking_the_player(tmp_path, monkeypatch, capsys):
    """Free and API play lean on the AI to understand the player: a "what did you mean?" goes to the AI, which resends a
    clear line; a risk confirmation still goes to the player."""
    from runtime import llm, narration as N, play as PLAY
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", True)   # questions on (/confirm on): since 2026-12-01 they are opt-in,
    monkeypatch.setattr(TURN, "ASK_SAID_OR_DONE_DEFAULT", True)   # and this tests where a question goes when one is asked
    srv = MS.Server(tmp_path / "mcp")
    call = lambda tool, **a: srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": tool, "arguments": a}})["result"]["content"][0]["text"]
    call("new_game", accept_terms=True, age_confirmed=True, campaign="r", seed="demo")
    assert "call act again" in call("act", text="lick the wall")
    assert "never answer yes or no for them" in call("act", text="steal from the innkeeper")

    seen = []

    def script(req):
        if req.purpose == "rephrase":
            seen.append(req.messages[0]["content"])
            return "I look around"
        return N.scripted_narrator(req)
    monkeypatch.setattr(llm, "make_provider", lambda *a, **k: llm.ScriptedProvider(script))
    lines = iter(["lick the wall", "/quit"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(lines))
    PLAY.main(["--new", "mystery", "--db", str(tmp_path / "p.db"), "--accept-terms", "--no-create", "--ai-reader"])
    out = capsys.readouterr().out
    assert seen and "<player_line>lick the wall</player_line>" in seen[0]
    assert "(read as: I look around)" in out and "Do you mean to do that" not in out


def test_a_player_who_is_low_gets_a_kind_word(tmp_path):
    g = Game.create(str(tmp_path / "c.db"), {**W.build("cozy", name="Wren"), "peoples": "mixed"}, "wren2", RL.CaptureProvider())
    text = g.play('"I miss my mom"').text
    assert "Another time" not in text and any(w in text for w in ("eases", "alone", "fire", "friend", "kindness", "passes"))


def test_confirm_off_stops_the_are_you_sure_questions(tmp_path, monkeypatch):
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", True)
    g = Game.create(str(tmp_path / "q.db"), {**W.build("mystery"), "peoples": "mixed"}, "demo", RL.CaptureProvider())
    assert "Send yes" in g.play("steal from the innkeeper").text
    g.play("no")
    assert "Unclear lines will not ask" in g.play("/confirm none").text
    assert "Send yes" not in g.play("steal from the innkeeper").text
    r = g.play("lick the wall")
    assert r.kind == "turn" and "Do you mean to do that" not in r.text
    srv = MS.Server(tmp_path / "m")
    srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "new_game", "arguments": {
        "accept_terms": True, "age_confirmed": True, "campaign": "nc", "seed": "demo", "confirmations": False}}})
    assert srv.games["nc"][0].store.get_meta("confirm_risky", True) is False


def test_found_breaking_the_game(tmp_path, monkeypatch):
    """Bugs found by trying to break it: a bad JSON-RPC message, a sticky amount question, JSON typed as play, immortality
    with confirmations off, a downed foe striking back, and a dead one 'acting'."""
    srv = MS.Server(tmp_path / "b")
    assert srv.handle(["batch"])["error"]["code"] == -32600 and srv.handle(42)["error"]["code"] == -32600
    g = Game.create(str(tmp_path / "k.db"), {**W.build("adventure"), "peoples": "mixed"}, "death1", RL.CaptureProvider())
    assert "How much" in g.play("give -10 copper to the innkeeper").text
    assert "How much" not in g.play("wait 3 hours").text
    assert "instruction to the game" in g.play('{"verb": "give", "qty": 999}').text
    g.play("/confirm off")
    inn = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    for _ in range(80):
        r = g.play("attack the innkeeper")
        assert r.kind != "error", r.text                  # never "That cannot happen right now."
        if g.state["entities"][inn["id"]].get("status") == "dead":
            break
    assert g.state["entities"][inn["id"]]["status"] == "dead"
    assert any(e.get("type") == "pc" and e.get("status") == "dead" for e in g.state["entities"].values())   # a fight can kill
    assert g.play("attack the innkeeper").text == "The innkeeper is dead."
