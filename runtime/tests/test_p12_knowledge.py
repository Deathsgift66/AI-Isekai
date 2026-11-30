"""Phase 12 (Knowledge Separation) acceptance tests: secret leaks blocked in narration and NPC lines, referee
beats sanitised, names learned in both directions, secrets about others need the holder and high trust."""
import copy

from runtime import knowledge as KN, llm, narration as N, prose as P, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p12", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def a_secret(g):
    cid, c = next((k, v) for k, v in g.state["claims"].items() if v["sensitivity"] == "secret")
    return cid, c


def test_leak_detection():
    secrets = {"C1": {"pawned", "guild", "seal"}}
    assert KN.leaks("She pawned the guild seal last winter.", secrets, set()) == ["C1"]
    assert KN.leaks("She pawned the guild seal last winter.", secrets, {"C1"}) == []
    assert KN.leaks("The guild hall is busy.", secrets, set()) == []


def test_narration_cannot_reveal_what_the_pc_does_not_know():
    g = game()
    cid, c = a_secret(g)
    words = sorted(KN.distinctive(c["statement"]))[:3]
    g.provider.script = lambda req, w=words: N.scripted_narrator(req).replace("[stop", f"[narrate b1] Word is that {' '.join(w)}.\n[stop", 1)
    r = g.play("look around now")
    r = g.play("I search the stalls")
    assert not KN.leaks(r.text, {cid: KN.distinctive(c["statement"])}, set())


def test_npc_lines_checked_against_that_npcs_knowledge():
    ctx = {"secrets": {"C1": ["pawned", "guild", "seal"]}, "npc_known": {"N1": ["C1"]}, "names": [], "pc_names": ["Ren"],
           "knows_pc_name": []}
    seg = lambda spk, t: P.Segment("speech", f'"{t}"', "b1", spk)  # noqa: E731
    assert not KN.check_segments([seg("N1", "She pawned the guild seal.")], ctx)
    assert [f.kind for f in KN.check_segments([seg("N2", "She pawned the guild seal.")], ctx)] == ["npc_knowledge_leak"]
    assert [f.kind for f in KN.check_segments([seg("N1", "Morning, Ren.")], ctx)] == ["name_not_known"]
    assert not KN.check_segments([seg("N1", "Morning, Ren.")], ctx | {"knows_pc_name": ["N1"]})


def test_player_introduction_teaches_the_npc_the_pc_name():
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    pc = g.state["entities"][g.pc]
    g.play(f'"Hello. I\'m {pc["name"].split()[0]}."')
    assert g.pc in g.state["names_known"].get(s["id"], [])


def test_referee_beats_are_sanitised():
    g = game()
    cid, c = a_secret(g)
    from runtime.mechanics import Beat
    beats = [Beat("b1", "observe", "the stallholder notices; " + c["statement"], "x")]
    n = KN.sanitize_beats(beats, KN.secret_words(g.state), set(), {e["name"] for e in g.state["entities"].values()})
    assert n == 1 and not KN.leaks(beats[0].fact, KN.secret_words(g.state), set())


def test_secrets_about_others_need_holder_and_trust():
    g = game()
    s = stall(g)
    cid, c = a_secret(g)
    from runtime import relationships as RLS                                       # D5: not a secret of their spouse or betrothed,
    if c.get("about") == s["id"] or RLS.loyalty(g.state, s["id"], c["about"]) >= RLS.RL["loyalty_protects_at"]:   # which loyalty keeps
        cid, c = next((k, v) for k, v in sorted(g.state["claims"].items()) if v["sensitivity"] == "secret" and v.get("about") != s["id"]
                      and RLS.loyalty(g.state, s["id"], v["about"]) < RLS.RL["loyalty_protects_at"])
    words = " ".join(sorted(KN.distinctive(c["statement"]))[:3]) + "?"
    w = g.world()
    assert SP.plan(w, s["id"], words, words, 9, []).act not in ("reveal",)          # does not hold it
    held = copy.deepcopy(g.state)
    w2 = g.world(held)
    w2.holds = lambda h, x: h == s["id"] and x == cid
    assert SP.plan(w2, s["id"], words, words, 9, []).act in ("deflect", "refuse")   # holds it, trust 0
    # Round 6 HUM-04: the gate also needs a warm bond (affection >= 1), not trust alone
    held["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 1, "trust": 3, "respect": 0, "fear": 0, "resentment": 0,
                                                  "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    w3 = g.world(held)
    w3.holds = w2.holds
    p = SP.plan(w3, s["id"], words, words, 9, [])
    assert p.act == "reveal" and p.claims == [cid]
