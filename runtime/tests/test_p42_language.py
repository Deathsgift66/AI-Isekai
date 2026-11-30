"""Phase 42 (Language and customs) acceptance tests: comprehension filtered on plans, learning, misgloss, customs."""
import copy

import pytest

from runtime import language as LANG, narration as N, project, prose as P, speech as SP
from runtime.tests.test_p40_offscreen import game


def commit(g, build):
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, evs = build(st, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="Time passes.",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def abroad(seed="p42"):
    """The PC in the first town where the regional tongue is spoken, beside someone who speaks only that tongue."""
    g = game(seed)
    name, areas = LANG.tongue_info(g.region, g.seed)
    far = next(s for s in g.region["settlements"] if areas.get(s["id"]) == "far" and s["kind"] in ("city", "town", "village"))
    g.play(f"go to {far['name']}")
    st = g.state
    local = next((k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                  and LANG.speaks(e, g.region, g.seed) == {"far"}), None)
    assert local, "the town has someone who speaks only its own tongue"
    go(g, st["entities"][local]["loc"])
    return g, local, name


def bilingual(g):
    """Someone in the foreign town who also speaks the common tongue."""
    return next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and LANG.speaks(e, g.region, g.seed) == {"far", "common"})


def go(g, to):
    here = g.state["entities"][g.pc]["loc"]
    if here == to:
        return

    def build(st, t, n):
        st, e = g._raw(st, "move", {"entity": g.pc, "from": here, "to": to, "mode": "walk"}, t, t + 5, n, parts=[(g.pc, "actor")],
                       changes=[(g.pc, "loc", "set", here, to)], loc=to)
        return st, [e]
    commit(g, build)


def set_points(g, n):
    def build(st, t, k):
        have = (st["entities"][g.pc].get("languages") or {}).get("far")
        st, e = g._raw(st, "language", {"entity": g.pc, "lang": "far", "route": "lesson"}, t, t, k,
                       changes=[(g.pc, "languages.far", "set", have, n)])
        return st, [e]
    commit(g, build)


def plant(g, local, statement="the bridge at the ford is closed"):
    def build(st, t, n):
        cid = f"CLM-{1 + max(int(k.split('-')[1]) for k in st['claims']):06d}"
        st, a = g._raw(st, "claim", {"id": cid, "statement": statement, "truth": "true", "sensitivity": "local"}, t, t, n)
        st, b = g._raw(st, "learn", {"entity": local, "claim_id": cid, "route": "witnessed"}, t, t, n, parts=[(local, "actor")])
        return st, [a, b]
    commit(g, build)
    return max(g.state["claims"])


def sharing(monkeypatch, cid):
    real = SP.plan

    def plan(w, npc_id, *a, **k):
        p = real(w, npc_id, *a, **k)
        p.act, p.say, p.claims = "answer", f"tells the PC: {w.state['claims'][cid]['statement']}", [cid]
        return p
    monkeypatch.setattr(SP, "plan", plan)


def holds(g, cid):
    return next((b for b in g.state["beliefs"] if b["holder_id"] == g.pc and b["claim_id"] == cid and b["valid_to"] is None), None)


def test_tongues_by_region_and_who_speaks_them():
    g, local, name = abroad()
    st = g.state
    assert LANG.area_of(g.region, g.seed, st["entities"][g.pc]["loc"]) == "far"
    start = [s for s, a in LANG.tongue_info(g.region, g.seed)[1].items() if a == "common"]
    assert start and name and name[0].isupper()
    inn = next(e for e in st["entities"].values() if e.get("role") == "innkeeper" and LANG.area_of(g.region, g.seed, e["home_loc"]) == "far")
    assert LANG.speaks(inn, g.region, g.seed) == {"far", "common"}                 # traders and innkeepers are bilingual
    assert LANG.used_with_pc(st, g.region, g.seed, inn["id"]) == "common" and LANG.used_with_pc(st, g.region, g.seed, local) == "far"
    lex = LANG.lexicon(str(g.seed), "far")
    assert len(lex) == len(set(lex.values())) == len(LANG.LG["concepts"]) and lex == LANG.lexicon(str(g.seed), "far")


def test_rank_zero_hears_nothing_and_the_narrator_is_not_told(monkeypatch):
    g, local, _ = abroad()
    cid = plant(g, local)
    sharing(monkeypatch, cid)
    g.play(f'I ask the {g.state["entities"][local]["role"]} "Is the bridge open?"')
    assert not holds(g, cid)
    sent = [c for c in g.provider.calls if c.purpose == "narration"]
    assert sent and "closed" not in sent[-1].messages[0]["content"]


def test_gist_is_half_sure_and_sometimes_misheard_working_knowledge_is_whole(monkeypatch):
    g, local, _ = abroad("p42b")
    cid = plant(g, local)
    sharing(monkeypatch, cid)
    set_points(g, LANG.LG["rank_points"][1])
    monkeypatch.setitem(LANG.LG, "misgloss_chance", 0.0)
    g.play(f'I ask the {g.state["entities"][local]["role"]} "Is the bridge open?"')
    assert holds(g, cid)["confidence"] == LANG.LG["gist_confidence"]
    g2, local2, _ = abroad("p42c")
    cid2 = plant(g2, local2)
    sharing(monkeypatch, cid2)
    set_points(g2, LANG.LG["rank_points"][1])
    monkeypatch.setitem(LANG.LG, "misgloss_chance", 1.0)
    g2.play(f'I ask the {g2.state["entities"][local2]["role"]} "Is the bridge open?"')
    wrong = next(k for k, c in g2.state["claims"].items() if c.get("derived_from") == cid2)
    c = g2.state["claims"][wrong]
    assert c["truth"] == "false" and "open" in c["statement"] and holds(g2, wrong) and not holds(g2, cid2)
    g3, local3, _ = abroad("p42d")
    cid3 = plant(g3, local3)
    sharing(monkeypatch, cid3)
    set_points(g3, LANG.LG["rank_points"][2])
    g3.play(f'I ask the {g3.state["entities"][local3]["role"]} "Is the bridge open?"')
    assert holds(g3, cid3)["source_kind"].startswith("told_by")
    assert project.records(project.replay(g3.store.events())) == project.records(g3.state)


def test_misgloss_is_deterministic_and_never_touches_known_words(monkeypatch):
    st = {"claims": {"CLM-000001": {"statement": "the north gate is closed at night"}}}
    monkeypatch.setitem(LANG.LG, "misgloss_chance", 1.0)
    a = LANG.misheard(st, "CLM-000001", "s", {}, "far")
    assert a == LANG.misheard(st, "CLM-000001", "s", {}, "far") == "the north gate is open at night"
    assert LANG.misheard(st, "CLM-000001", "s", {"words": {"far": ["closed"]}}, "far") == "the south gate is closed at night"
    assert LANG.misheard({"claims": {"CLM-000001": {"statement": "a fine day"}}}, "CLM-000001", "s", {}, "far") is None


def test_the_filter_by_rank():
    plan = {"speaker": "NPC-000001", "act": "answer", "say": "bread costs 3 copper; the bridge is closed", "topic": "bread",
            "claims": ["CLM-000001"], "mood": {"shown": "calm"}}
    pc = {"words": {"far": ["bread"]}}
    r0 = LANG.filtered(plan, 0, "far", "Semere", "s", pc)
    assert "closed" not in r0["say"] and "claims" not in r0 and r0["words"] == [LANG.lexicon("s", "far")["bread"]]
    r1 = LANG.filtered(plan, 1, "far", "Semere", "s", pc)
    assert "closed" not in r1["say"] and "3" in r1["say"] and "bread" in r1["say"]
    assert LANG.filtered(plan, 2, "far", "Semere", "s", pc)["say"] == plan["say"] and LANG.filtered(plan, 3, "far", "x", "s", pc) == plan


def test_an_invented_foreign_word_is_caught():
    beat = {"id": "b1", "kind": "npc", "fact": "x", "speaker": "NPC-000001",
            "speech": {"speaker": "NPC-000001", "rank": "none", "words": ["mede"], "act": "foreign_answer", "max_words": 4}}
    c = N.NarrationContract(lane="express", beats=[beat], stop="b1", word_target=40, max_tokens=200, location="", refs=[], present=["NPC-000001"])
    bad = N._validate(c, [P.Segment("speech", "Zorvak mede!", beat="b1", speaker="NPC-000001")])
    ok = N._validate(c, [P.Segment("speech", "Mede.", beat="b1", speaker="NPC-000001")])
    assert any(f.kind == "unknown_term" for f in bad) and not any(f.kind == "unknown_term" for f in ok)


def test_practice_immersion_lessons_and_words_heard(monkeypatch):
    g, local, name = abroad("p42")
    st = g.state
    p0 = st["entities"][g.pc]["languages"]["far"]                               # immersion began on arrival
    role = st["entities"][local]["role"]
    for _ in range(LANG.LG["practice_daily_cap"] + 2):
        g.play(f'I say to the {role} "Hello!"')
    pc = g.state["entities"][g.pc]
    assert pc["languages"]["far"] - p0 == LANG.LG["practice_daily_cap"]          # practice is capped per day
    assert "hello" in pc["words"]["far"]                                         # heard often enough where its meaning is plain
    d = g.state["clock"] // 1440
    g.play("wait 2 days")
    assert g.state["entities"][g.pc]["languages"]["far"] >= pc["languages"]["far"] + (g.state["clock"] // 1440 - d)
    inn = bilingual(g)
    go(g, g.state["entities"][inn]["loc"])
    before = g.state["entities"][g.pc]["languages"]["far"]
    copper = g.state["entities"][g.pc]["inventory"]["copper"]
    g.play(f'I ask the {g.state["entities"][inn]["role"]} "Will you teach me {name}?"')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    assert g.state["entities"][g.pc]["languages"]["far"] == min(before + LANG.LG["lesson_points"], LANG.LG["rank_points"][2])
    assert g.state["entities"][g.pc]["inventory"]["copper"] == copper - LANG.LG["lesson_price"]
    out = g.play("/codex words")
    assert name in out.text and "hello" in out.text
    assert f"written in {name}" in g.play("/inspect here").text
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_customs_grace_then_offence_then_apology(monkeypatch):
    monkeypatch.setitem(LANG.LG, "witness_daily", 0.0)                         # nothing learned by watching first
    g, local, _ = abroad("p42f")
    role = g.state["entities"][local]["role"]
    g.play(f'I say to the {role} "Where is the well?"')                         # no greeting: forgiven and explained
    graced = g.state["entities"][g.pc].get("customs_graced") or []
    assert any(k.startswith("greeting_first:") for k in graced) and LANG.knows_custom(g.state, g.pc, "greeting_first", "far")
    aff = lambda: g.state["relationships"].get(f"{local}|{g.pc}", {}).get("affection", 0)  # noqa: E731
    g.play("wait until morning")
    go(g, g.state["entities"][local]["loc"])
    a0 = aff()
    g.play(f'I say to the {role} "Where is the well?"')                         # now the PC knows better
    assert aff() == a0 - 1
    g.play(f'I say to the {role} "I am sorry, I forgot to greet you."')
    assert aff() > a0 - 1
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_customs_are_asked_about_and_seen(monkeypatch):
    monkeypatch.setitem(LANG.LG, "witness_daily", 0.0)
    g, local, _ = abroad("p42b")
    inn = bilingual(g)
    go(g, g.state["entities"][inn]["loc"])
    assert not LANG.known_customs(g.state, g.pc, "far")
    g.play(f'I ask the {g.state["entities"][inn]["role"]} "What are the customs here?"')
    assert LANG.known_customs(g.state, g.pc, "far")
    monkeypatch.setitem(LANG.LG, "witness_daily", 1.0)
    g.play("wait 2 days")
    assert {c["custom"] for c in LANG.known_customs(g.state, g.pc, "far")} == {c["id"] for c in LANG.customs_for("far")}
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_the_projector_keeps_language_to_its_fields():
    g = game()
    st = copy.deepcopy(g.state)
    t = st["clock"]
    with pytest.raises(project.ProjectError):
        g._raw(st, "language", {"entity": g.pc, "lang": "far", "route": "practice"}, t, t, 99, changes=[(g.pc, "hp", "set", st["entities"][g.pc]["hp"], 99)])
    st2, _ = g._raw(st, "language", {"entity": g.pc, "lang": "far", "route": "practice"}, t, t, 99, changes=[(g.pc, "languages.far", "set", None, 5)])
    with pytest.raises(project.ProjectError):
        g._raw(st2, "language", {"entity": g.pc, "lang": "far", "route": "practice"}, t, t, 99, changes=[(g.pc, "languages.far", "set", 5, 2)])


def test_gist_survives_a_claim_made_in_the_same_reply():
    """At gist level, asking a local about customs (a claim created in that very reply) works (review fix)."""
    g, local, _ = abroad("p42h")
    set_points(g, LANG.LG["rank_points"][1])
    r = g.play(f'I ask {g.state["entities"][local]["name"]} "What are the customs here?"')
    assert r.kind == "turn" and LANG.known_customs(g.state, g.pc, "far")
