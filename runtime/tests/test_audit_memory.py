"""Audit regressions for the memory-facing views: codex, chronicle, recall, knowledge firewall."""
import copy

from runtime import chronicle as CHR, codex as CDX, knowledge as KN, lifecourse as LIFE, prose as P, recall as RCL, referee as RF, turn
from runtime.tests.test_p31_codex import game, meet_and_hear_of_ash, stall
from runtime.tests.test_p41_lifecourse import commit


def test_correct_retcon_events_do_not_crash_who_and_inspect():
    g = game()
    s = meet_and_hear_of_ash(g)
    assert "Corrected" in g.play(f"/correct {s['short']} pet is a grey dog named Pip").text
    who = g.play(f"/who {s['short']}").text
    assert "grey dog named Pip" in who and "black cat named Ash" not in who.split("What you know:")[1].split("\n")[1]
    assert "Pip" in g.play(f"/inspect {s['short']}").text
    assert "Corrected" in CHR.render(g, "all")


def test_mask_names_hides_unmet_npcs_only():
    g = game()
    s = stall(g)
    other = next(e for k, e in g.state["entities"].items() if e.get("type") == "npc" and k != s["id"] and k not in g.met)
    st, met = g.state, {s["id"]}
    out = CDX.mask_names(f"{other['name']} and {s['name']} met; {other.get('short')}'s hat.", st, met, g.pc)
    assert other["name"] not in out and s["name"] in out and f"the {other['role']}" in out.lower()
    assert CDX.mask_names(f"{other['name']} left", st, met | {other["id"]}, g.pc) == f"{other['name']} left"


def test_unmet_speaker_is_masked_in_codex_chronicle_and_recall():
    g = game()
    s = stall(g)
    assert s["id"] not in g.met
    claim = {"id": "CLM-900", "kind": "rumor", "statement": f"{s['name']} keeps a hidden ledger", "about": s["id"], "sensitivity": "public"}
    st = copy.deepcopy(g.state)
    st["claims"]["CLM-900"] = claim
    st["beliefs"].append({"holder_id": g.pc, "claim_id": "CLM-900", "stance": "true", "confidence": 0.9, "source_kind": f"told_by:{s['id']}",
                          "source_event": 1, "valid_from": st["clock"], "valid_to": None, "slant": "neutral", "code": "x"})
    g.state = st
    entry = CDX.person(g, s["id"])
    text = CDX.render_person(entry)
    assert s["name"] not in text and s["short"] not in text and "the stallholder" in text
    w = g.world()
    line = RCL.render_text(w, "utterance", "x", {"speaker": s["id"], "text": "hi"}, g.pc)
    assert s["short"] not in line and "stallholder" in line
    assert s["name"] not in RCL.render_text(w, "move", f"{s['name']} walks in", {}, g.pc)
    for r in CHR.entries(g):
        assert s["name"] not in r["text"] or s["id"] in g.met


def test_confidence_and_history_labels():
    g = game()
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["claims"]["CLM-901"] = {"id": "CLM-901", "kind": "fact", "statement": "she sells good bread", "about": s["id"]}
    base = {"holder_id": g.pc, "claim_id": "CLM-901", "stance": "true", "source_kind": "told_by:" + s["id"], "source_event": 1,
            "slant": "neutral", "code": "x"}
    st["beliefs"] += [dict(base, confidence=0.4, valid_from=1, valid_to=5), dict(base, confidence=0.4, valid_from=6, valid_to=None)]
    g.state = st
    e = CDX.person(g, s["id"])
    assert [b["certain"] for b in e["beliefs"] if b["text"] == "she sells good bread"] == [False]
    assert not [h for h in e["history"] if h["text"] == "she sells good bread"]
    assert "unconfirmed" in CDX.render_person(e)


def test_rumour_not_heard_merely_because_it_reached_a_visited_town():
    g = game()
    town = next(t for t in g.region["settlements"] if t["id"] in g.state["location_visit"] or any(x["id"] in g.state["location_visit"] for x in t["sites"]))
    st = copy.deepcopy(g.state)
    st["claims"]["CLM-902"] = {"id": "CLM-902", "kind": "rumor", "statement": "the mill is cursed", "about": town["id"]}
    st["place_claims"] = dict(st.get("place_claims", {})) | {town["id"]: {"CLM-902": {"arrived": 0, "hops": 1}}}
    g.state = st
    assert not [t for t in CDX._talk_heard(g) if t["text"] == "the mill is cursed"]
    assert not CDX.place(g, town["id"])["heard"]
    st["beliefs"] = st["beliefs"] + [{"holder_id": g.pc, "claim_id": "CLM-902", "stance": "true", "confidence": 0.5, "source_kind": "rumor",
                                      "source_event": 1, "valid_from": 1, "valid_to": None, "slant": "neutral", "code": "x"}]
    assert [t for t in CDX._talk_heard(g) if t["text"] == "the mill is cursed"]


def test_firewall_checks_detail_values():
    ctx = {"secrets": {"C1": ["pawned", "guild", "seal"]}, "pc_known": [], "names": []}
    seg = P.Segment("detail", "secret=She pawned the guild seal")
    assert [f.kind for f in KN.check_segments([seg], ctx)] == ["secret_leak"]
    assert not KN.check_segments([P.Segment("detail", "pet=a black cat")], ctx)


def test_mention_index_is_memory_only_and_never_writes_the_store():
    g = game()
    before = g.store.get_meta("codex_mentions")
    CDX.known_factions(g)
    assert g.store.get_meta("codex_mentions") == before and hasattr(g, "_codex_mentions")


def test_heir_does_not_see_the_old_pcs_observations(monkeypatch):
    g = game()
    s = meet_and_hear_of_ash(g)
    old = g.pc
    assert any("Ash" in k["text"] for k in CDX.person(g, s["id"])["know"])
    assert any("Noted about" in r["text"] for r in CHR.entries(g))

    def frail(st, t, n):
        hp = st["entities"][g.pc]["hp"]
        st, e = g._raw(st, "damage", {"entity": g.pc, "amount": hp - 2, "source": "a fever"}, t, t, n, parts=[(g.pc, "target")],
                       changes=[(g.pc, "hp", "inc", hp, 2)])
        return st, [e]
    commit(g, frail)
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [1, 1])
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    g.play(f"I punch {s['name'] if s['id'] in g.met else 'the stallholder'}")
    g.play("yes")
    assert g.pc != old and g.state["entities"][g.pc]["heir_of"] == old
    assert CDX.person(g, s["id"])["know"] == []
    assert not [r for r in CHR.entries(g) if "Noted about" in r["text"]]
    assert CDX.pc_birth_turn(g) >= 0 and LIFE.lineage(g.state, g.pc)
