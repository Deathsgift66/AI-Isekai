"""Acceptance of the legal documents at the start of a new story and after a document changes, the consent record, and the
data-rights helpers (runtime/legal.py). The gate lives in play.py and legal.py; Game.create is unchanged for its callers."""
from __future__ import annotations

import copy
import io
import json
import os
import sqlite3
from types import SimpleNamespace

import pytest

from runtime import legal as LEGAL, llm, narration as N, play as PLAY, seed as S, store as ST, turn

BRIEF_PATH = "runtime/tests/fixtures/brief_example.yaml"
NOW = lambda: "2026-11-11T12:00:00Z"                                      # noqa: E731


def args(**kw):
    base = {"accept_terms": False, "offline": False, "interactive": False}
    base.update(kw)
    return SimpleNamespace(**base)


def feeder(*answers):
    it = iter(answers)
    asked = []

    def ask(prompt=""):
        asked.append(prompt)
        return next(it)
    ask.asked = asked
    return ask


def brief():
    return copy.deepcopy(S.load_brief(BRIEF_PATH))


def game(path=":memory:", seed="lg"):
    return turn.Game.create(str(path), brief(), seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


# ---------- the gate ----------

def test_agreeing_gives_a_full_consent_record():
    out, ask = [], feeder("I agree", "yes")
    c = LEGAL.gate(ask, out.append, brief(), args(interactive=True), now_fn=NOW)
    shown = "\n".join(out)
    assert "AI system" in shown and "18 or older" in shown and "sexual violence" in shown and "/terms" in shown
    assert c["via"] == "interactive" and c["affirmative"] == "I agree" and c["age_affirmative"] == "yes"
    assert c["age_confirmed"] is True and c["minimum_age"] == 18 and c["at"] == NOW()
    assert set(c["accepted"]) == {"terms", "privacy"}
    docs = {d["id"]: d for d in c["documents"]}
    cur = {d["id"]: d for d in LEGAL.documents()}
    for i in ("terms", "privacy"):
        assert docs[i]["version"] == cur[i]["version"] and docs[i]["sha256"] == cur[i]["sha256"]
    assert "18" in ask.asked[1]


@pytest.mark.parametrize("answers", [("no",), ("",), ("I agree", "no"), ("yes", "I am 17")])
def test_declining_or_not_confirming_age_returns_none(answers):
    out = []
    assert LEGAL.gate(feeder(*answers), out.append, brief(), args(interactive=True)) is None
    assert "Nothing was created" in "\n".join(out)


def test_end_of_input_while_asking_is_a_decline():
    def eof(_p=""):
        raise EOFError
    assert LEGAL.gate(eof, lambda *_: None, brief(), args(interactive=True)) is None


def test_flag_and_brief_paths_need_no_input():
    def never(_p=""):
        raise AssertionError("the gate must not ask")
    c = LEGAL.gate(never, lambda *_: None, brief(), args(accept_terms=True), now_fn=NOW)
    assert c["via"] == "flag" and c["affirmative"] == "--accept-terms" and c["age_confirmed"]
    b = {**brief(), "accept_terms": True, "age_confirmed": True}
    c2 = LEGAL.gate(never, lambda *_: None, b, args(), now_fn=NOW)
    assert c2["via"] == "brief" and c2["age_confirmed"]
    assert "accept_terms" not in b and "age_confirmed" not in b          # the brief that seeds the world never carries them
    out = []
    assert LEGAL.gate(never, out.append, {**brief(), "accept_terms": True}, args()) is None
    assert "age_confirmed" in "\n".join(out)


def test_non_interactive_new_game_is_refused_except_the_offline_scripted_path():
    out = []
    assert LEGAL.gate(feeder(), out.append, brief(), args()) is None
    assert "--accept-terms" in "\n".join(out)
    c = LEGAL.gate(feeder(), out.append, brief(), args(offline=True))
    assert c == {"exempt": "offline_unattended"}
    g = game()
    assert LEGAL.record(g, c) is False and LEGAL.history(g) == []


# ---------- through play.main ----------

def run_main(monkeypatch, argv, answers=("/quit",), tty=False):
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _p="": next(it))
    stdin = io.StringIO("")
    stdin.isatty = lambda: tty
    monkeypatch.setattr("sys.stdin", stdin)
    return PLAY.main(argv)


def test_declining_in_play_creates_nothing(monkeypatch, tmp_path, capsys):
    db = tmp_path / "x.db"
    assert run_main(monkeypatch, ["--new", BRIEF_PATH, "--seed", "lg", "--db", str(db), "--offline"], ("no",), tty=True) == 2
    assert not db.exists() and os.listdir(tmp_path) == []
    assert "Nothing was created" in capsys.readouterr().out
    assert run_main(monkeypatch, ["--new", BRIEF_PATH, "--seed", "lg", "--db", str(db), "--offline"], ("I agree", "no"),
                    tty=True) == 2
    assert not db.exists() and "only for people aged 18 or older" in capsys.readouterr().out


def test_non_interactive_online_new_game_is_refused_before_anything(monkeypatch, tmp_path, capsys):
    db = tmp_path / "y.db"
    monkeypatch.setattr(PLAY.llm, "AnthropicProvider", lambda: llm.ScriptedProvider(N.scripted_narrator))
    assert run_main(monkeypatch, ["--new", BRIEF_PATH, "--seed", "lg", "--db", str(db)]) == 2
    assert not db.exists() and "--accept-terms" in capsys.readouterr().out


def test_accept_flag_records_consent_that_survives_reopen_and_is_exportable(monkeypatch, tmp_path, capsys):
    db = tmp_path / "z.db"
    run_main(monkeypatch, ["--new", BRIEF_PATH, "--seed", "lg", "--db", str(db), "--offline", "--accept-terms", "--no-create"])
    capsys.readouterr()
    g = turn.Game.open(str(db), llm.ScriptedProvider(N.scripted_narrator))
    hist = LEGAL.history(g)
    assert len(hist) == 1 and hist[0]["via"] == "flag" and hist[0]["age_confirmed"]
    assert LEGAL.export_player_data(g)["consent"] == hist
    run_main(monkeypatch, ["--db", str(db), "--offline"], ("/terms", "/terms 2", "/legal", "/quit"))
    out = capsys.readouterr().out
    assert LEGAL.spec("terms")["summary"][0] in out and LEGAL.pages("terms")[1].splitlines()[0] in out
    assert "Privacy Policy" in out and LEGAL.LG["session_ai_line"] in out
    assert "Unknown command" not in out


def test_game_create_is_unchanged_for_its_callers(monkeypatch, tmp_path, capsys):
    """The default campaign's event log is the same whether it was made by Game.create directly, by play.py on the offline
    unattended path (no consent recorded), or by play.py with --accept-terms (consent in meta only)."""
    def events(path):
        s = ST.Store(str(path))
        return [{k: v for k, v in e.items() if k != "recorded_at"} for e in s.events()]
    b = brief()
    b["peoples"] = "mixed"
    turn.Game.create(str(tmp_path / "direct.db"), b, "same", llm.ScriptedProvider(N.scripted_narrator))
    run_main(monkeypatch, ["--new", BRIEF_PATH, "--seed", "same", "--db", str(tmp_path / "plain.db"), "--offline"])
    run_main(monkeypatch, ["--new", BRIEF_PATH, "--seed", "same", "--db", str(tmp_path / "flag.db"), "--offline", "--accept-terms"])
    capsys.readouterr()
    direct = events(tmp_path / "direct.db")
    assert direct == events(tmp_path / "plain.db") == events(tmp_path / "flag.db")
    assert ST.Store(str(tmp_path / "plain.db")).get_meta("legal_consent") is None
    assert ST.Store(str(tmp_path / "direct.db")).get_meta("legal_consent") is None
    assert ST.Store(str(tmp_path / "flag.db")).get_meta("legal_consent")[0]["via"] == "flag"
    assert ST.Store(str(tmp_path / "plain.db")).get_world("brief") == ST.Store(str(tmp_path / "direct.db")).get_world("brief")


# ---------- re-acceptance when a document changes ----------

def older(consent):
    c = copy.deepcopy(consent)
    for d in c["documents"]:
        if d["id"] == "terms":
            d["version"] = "2026.10.1"
    return c


def test_a_changed_document_needs_reacceptance_before_the_next_turn(tmp_path):
    g = game(tmp_path / "r.db")
    first = LEGAL.gate(feeder("I agree", "yes"), lambda *_: None, brief(), args(interactive=True), now_fn=NOW)
    LEGAL.record(g, older(first))
    assert LEGAL.stale(LEGAL.history(g)[-1]) == ["terms"]
    out = []
    assert LEGAL.on_open(g, feeder("nope"), out.append, args(interactive=True)) is False
    shown = "\n".join(out)
    assert LEGAL.LG["reaccept_head"] in shown and "First version of the Terms of Service." in shown
    assert len(LEGAL.history(g)) == 1
    out = []
    assert LEGAL.on_open(g, feeder("I agree"), out.append, args(interactive=True), now_fn=NOW) is True
    hist = LEGAL.history(g)
    assert len(hist) == 2 and hist[-1]["via"] == "reaccept" and LEGAL.stale(hist[-1]) == []
    assert hist[-1]["age_confirmed"] and hist[-1]["affirmative"] == "I agree"
    g2 = turn.Game.open(str(tmp_path / "r.db"), llm.ScriptedProvider(N.scripted_narrator))
    out = []
    assert LEGAL.on_open(g2, feeder(), out.append, args()) is True and out == [LEGAL.LG["session_ai_line"]]


def test_reacceptance_paths_without_a_terminal(tmp_path):
    g = game(tmp_path / "n.db")
    LEGAL.record(g, older(LEGAL.gate(feeder(), lambda *_: None, brief(), args(accept_terms=True), now_fn=NOW)))
    assert LEGAL.on_open(g, feeder(), lambda *_: None, args()) is False                 # online, piped: refused
    assert LEGAL.on_open(g, feeder(), lambda *_: None, args(offline=True)) is True      # offline scripted: not recorded
    assert len(LEGAL.history(g)) == 1
    assert LEGAL.on_open(g, feeder(), lambda *_: None, args(accept_terms=True), now_fn=NOW) is True
    assert LEGAL.history(g)[-1]["via"] == "flag" and not LEGAL.stale(LEGAL.history(g)[-1])


def test_a_campaign_with_no_record_asks_on_open_in_a_terminal(tmp_path):
    g = game(tmp_path / "o.db")
    assert LEGAL.on_open(g, feeder("no"), lambda *_: None, args(interactive=True)) is False
    assert LEGAL.on_open(g, feeder("I agree", "yes"), lambda *_: None, args(interactive=True), now_fn=NOW) is True
    assert LEGAL.history(g)[-1]["via"] == "interactive"


def test_record_on_the_account_ledger(tmp_path):
    from runtime import account as A
    acct = A.Account(str(tmp_path / "acct.db"), "acc-1", "adventurer", now_fn=NOW)
    c = LEGAL.gate(feeder(), lambda *_: None, brief(), args(accept_terms=True), now_fn=NOW)
    LEGAL.record_account(acct, c)
    LEGAL.record_account(acct, c)
    assert acct._meta("legal_consent") == [c, c]
    assert LEGAL.record_account(acct, {"exempt": "offline_unattended"}) is False


# ---------- data rights ----------

def test_export_holds_the_players_world_and_never_safety_data(tmp_path):
    g = game(tmp_path / "e.db")
    LEGAL.record(g, LEGAL.gate(feeder(), lambda *_: None, brief(), args(accept_terms=True), now_fn=NOW))
    typed = 'I look around and say "hello there"'
    g.play(typed)
    with g.store.tx() as db:                       # records the safety system (another phase) keeps: never exported
        g.store.set_meta("safety_log", [{"category": "x", "hash": "h", "sealed": "SEALED-CIPHERTEXT"}], db)
        g.store.set_meta("safety_sealed", {"blob": "SEALED-CIPHERTEXT"}, db)
        g.store.set_meta("incidents", [{"error": "INTERNAL-ONLY"}], db)
    path = tmp_path / "export.json"
    bundle = LEGAL.export_player_data(g, path)
    raw = path.read_text()
    assert json.loads(raw) == bundle
    assert bundle["format"].startswith("player-data-export") and "not legal advice" in bundle["note"].lower()
    assert any(t["typed"] == typed for t in bundle["turns"])
    assert bundle["turns"][0]["turn"] == 0 and all(t["shown"] for t in bundle["turns"])
    assert bundle["character"]["id"] == g.pc and bundle["character"]["name"] == "Ren"
    assert bundle["consent"] and bundle["settings"]["tone"] == g.config.get("tone", "")
    for secret in ("SEALED-CIPHERTEXT", "INTERNAL-ONLY", "safety_log", "safety_sealed"):
        assert secret not in raw
    assert set(bundle) == set(LEGAL.EXPORT_KEYS)


def test_export_carries_the_players_own_authored_character_sections(tmp_path):
    g = game(tmp_path / "c.db")
    for c, ok in (("/character sheet A wandering cartographer who keeps lists", "saved"),
                  ("/character note learning to trust strangers", "Noted"),
                  ("/appearance hair is black and cropped short", "Recorded"),
                  ("/pronouns they/them", "Pronouns set")):
        assert ok in g.command(c).text
    path = tmp_path / "export.json"
    authored = LEGAL.export_player_data(g, path)["character"].get("authored", {})
    raw = path.read_text()
    for text in ("wandering cartographer", "learning to trust strangers", "black and cropped short"):
        assert text in raw
    assert authored.get("sheet") == "A wandering cartographer who keeps lists"
    assert "learning to trust strangers" in authored["identity"]
    assert "hair: black and cropped short" in authored["details"]
    assert authored["pronouns"] == "they/them"
    note = LEGAL.export_player_data(g, path)["character"]["authored_note"]      # the player's words are labelled as theirs,
    assert "your own words" in note.lower() and "not what the world holds true" in note   # never presented as canon


def test_export_leaves_out_engine_records_claims_and_other_peoples_prose(tmp_path):
    from runtime import character as CHAR, survival as SURV
    g = game(tmp_path / "n.db")
    g.command("/character sheet A wandering cartographer")
    assert "claim" in g.command("/character relative my uncle Brannoch keeps bees in the hills").text
    npc = next(i for i, e in g.state["entities"].items() if e.get("type") == "npc")
    prose = {k: dict(v) for k, v in g.state.get("prose", {}).items()}
    prose[g.pc] |= {SURV.SECTION: "SURVIVAL-RECORD", CHAR.SECTION: "SPECIES-GRANT", "moon": "MOON-RECORD"}
    prose.setdefault(npc, {})
    prose[npc] |= {"sheet": "NPC-SHEET", "details": "hair: NPC-HAIR"}
    g.state = {**g.state, "prose": prose}
    raw = json.dumps(LEGAL.export_player_data(g))
    assert "A wandering cartographer" in raw
    for secret in ("SURVIVAL-RECORD", "SPECIES-GRANT", "MOON-RECORD", "NPC-SHEET", "NPC-HAIR", "Brannoch"):
        assert secret not in raw


def test_deletion_plan_describes_and_deletes_nothing(tmp_path):
    g = game(tmp_path / "d.db")
    g.play("look around")
    before = g.store.events()
    plan = LEGAL.deletion_plan(g)
    assert plan["performed"] is False
    erase = {e["what"] for e in plan["erase"]}
    assert {"campaign history", "typed text and scenes", "character", "settings"} <= erase
    keep = " ".join(r["what"] + " " + r["why"] for r in plan["retain"]).lower()
    assert "consent" in keep and "safety" in keep and "billing" in keep and "2258a" in keep
    assert all(r["period"] for r in plan["retain"])
    assert g.store.events() == before
