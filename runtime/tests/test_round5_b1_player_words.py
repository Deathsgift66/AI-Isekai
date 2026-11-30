"""Round-5 batch B1: player words and runner-rendered text (DLG-01/02/05/07/08/16, PRS-01/13/16).
Offline scripted narrator only; no model calls."""
import pathlib
import re
import sys

REPO = str(pathlib.Path(__file__).resolve().parents[2])
sys.path.insert(0, REPO)
import pytest
from runtime import intent as I, llm, narration as N, prose as P, security as SEC, cost as COST, seed as S, turn
from runtime import mechanics as M

BRIEF = S.load_brief(pathlib.Path(REPO) / "runtime/tests/fixtures/brief_example.yaml")
_t = [0]


def NOW():
    return "2026-11-04T00:00:00Z"


@pytest.fixture(autouse=True)
def _open_gates(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def game(seed="b1"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def innkeeper(g):
    return next(e for e in g.world(g.state).present() if e.get("role") == "innkeeper")


def parse(g, text, solo=True):
    """solo: the innkeeper is the only one the player is dealing with (sole present NPC or the conversation partner)."""
    w = g.world(g.state)
    sc = g.scope(w)
    if solo:
        sc.partner = innkeeper(g)["id"]
    return I.parse(text, sc)


# ---- DLG-01 / DLG-02 / PRS-01 -----------------------------------------------------------------
@pytest.mark.parametrize("text", ["hello", "good morning", "thanks", "how are you?", "what rumours are there?", "Hello, innkeeper!",
                                  "what is your name?"])
def test_bare_speech_is_talk(text):
    g = game()
    it = parse(g, text)
    assert not isinstance(it, I.Clarify) and it.verb == "talk", it
    assert it.speech == text


@pytest.mark.parametrize("text", ["greet the innkeeper", "I greet the innkeeper", "hail the innkeeper", "thank the innkeeper",
                                  "say hello to the innkeeper", "ask the innkeeper about rumours"])
def test_framed_unquoted_speech_is_talk_with_target(text):
    g = game()
    it = parse(g, text)
    assert it.verb == "talk" and it.targets == [innkeeper(g)["id"]], it


@pytest.mark.parametrize("text", ["hello", "thanks", "what do you have to drink?", "greet the innkeeper"])
def test_no_you_prefix_and_no_attempt(text):
    g = game()
    g.play("greet the innkeeper")                      # the innkeeper is now the conversation partner
    r = g.play(text)
    assert r.kind == "turn", r.text
    assert not re.search(r"\bYou (hello|thanks|what)\b", r.text), r.text
    assert "attempt comes to nothing" not in r.text and "The attempt" not in r.text, r.text


def test_strip_frame():
    assert I.strip_frame("greet the innkeeper") == "hello"
    assert I.strip_frame("I thank the innkeeper for the ale") == "thank you"
    assert I.strip_frame("ask the innkeeper about rumours") == "what do you know about rumours?"
    assert I.strip_frame("ask the innkeeper how business is going") == "how business is going?"
    assert I.strip_frame("tell the innkeeper my name is Ren") == "my name is ren"
    assert I.strip_frame("say hello to the innkeeper") == "hello"


def test_two_present_asks_who():
    g = game()
    assert isinstance(parse(g, "hello", solo=False), I.Clarify)
    it = parse(g, "Hello, innkeeper!", solo=False)
    assert it.verb == "talk" and it.targets == [innkeeper(g)["id"]]


def test_framed_greet_gets_greeting_act():
    g = game()
    w = g.world(g.state)
    it = parse(g, "greet the innkeeper")
    out = M.resolve(w, it)
    assert out.beats[0].speech["act"] in ("greet", "introduce"), out.beats[0].speech


# ---- DLG-08 -----------------------------------------------------------------------------------
def test_ask_about_without_target_uses_partner():
    g = game()
    it = parse(g, "I ask about the missing compass")  # partner set by parse()
    assert it.verb == "talk" and it.targets == [innkeeper(g)["id"]] and not it.target_text, it


# ---- DLG-05 -----------------------------------------------------------------------------------
def test_room_price_is_room_price():
    g = game()
    w = g.world(g.state)
    for q in ("how much is a room?", "how much for a bed?"):
        out = M.resolve(w, parse(g, q))
        assert "room night" in out.beats[0].speech["say"], out.beats[0].speech


# ---- DLG-07 -----------------------------------------------------------------------------------
def test_unquoted_turn_recorded_in_history():
    g = game()
    pc = g.pc
    g.play("ask the innkeeper about rumours")
    pcs = [e for e in g.store.events() if e["kind"] == "utterance" and e["payload"]["speaker"] == pc]
    assert pcs and "rumours" in pcs[-1]["payload"]["text"]


# ---- DLG-16 -----------------------------------------------------------------------------------
def test_article_names_never_match():
    e = {"id": "NPC-9", "name": "The Esstead", "short": "The", "role": "crier", "kind": "npc"}
    assert "the" not in I._names(e)
    assert I.resolve("the war", [e]) == []
    assert I.resolve("the esstead", [e]) == [e]


# ---- PRS-16 -----------------------------------------------------------------------------------
def test_pc_speech_one_capitalised_line():
    segs = [P.Segment("action", "You say to the innkeeper.", source="runner"), P.Segment("pcsay", "good morning", source="runner")]
    assert P.render(segs) == 'You say to the innkeeper, "Good morning."'
    assert P.render([P.Segment("pcsay", "what is your name?", source="runner")]) == '"What is your name?"'
    assert P.render([P.Segment("action", "You say.", source="runner"), P.Segment("pcsay", "hello", source="runner")]) == 'You say, "Hello."'


def test_played_quote_is_one_paragraph_with_reply():
    g = game()
    r = g.play('I say "good morning" to the innkeeper')
    first = r.text.split("\n\n")[0]
    assert '"Good morning."' in first and "You say" in first, r.text


# ---- PRS-13 -----------------------------------------------------------------------------------
def test_inventory_reads_naturally():
    g = game()
    r = g.play("inventory")
    assert not re.search(r"\b\d+ an? ", r.text), r.text
    assert "20 copper" in r.text and r.text.startswith("You carry") or "On you" in r.text or "belongings" in r.text
