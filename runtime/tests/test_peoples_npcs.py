"""Phase 47 part B: NPCs belong to a people (docs/systems/47_peoples_in_play.md).

A brief with `peoples: mixed` (fixtures/brief_peoples.yaml; `runtime.play --new` sets it unless --humans-only) records a
people on every NPC by events appended after the seed commit, weighted by the town headcounts and how well a people fits
the NPC's work; dwarves make the best smiths. Vampires and werewolves pass as human. A brief that does not say keeps
today's all-human townsfolk, byte for byte."""
import collections
import copy
import math
import types

import pytest

from runtime import character as C, difficulty as D, llm, narration as N, peoples as PEOP, progression as PROG, project
from runtime import psychology as PSY, region as R, scale as SCALE, seed as S, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

MIXED = S.load_brief("runtime/tests/fixtures/brief_peoples.yaml")


@pytest.fixture(autouse=True)
def _play_fast(monkeypatch):
    from runtime import security
    monkeypatch.setitem(security.SR, "turns_per_minute", 10 ** 9)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)


def make(seed="mx47", brief=None, **pro):
    b = copy.deepcopy(brief or MIXED)
    b["protagonist"].update(pro)
    return turn.Game.create(":memory:", b, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def replays(g) -> bool:
    return project.records(project.replay(g.store.events())) == project.records(g.state)


def peopled_world(seed):
    """The seeded world with every settlement peopled (the pure functions the turn engine calls), then given peoples."""
    res = S.seed_campaign(MIXED, seed, recorded_at=NOW())
    st, region = res["state"], res["region"]
    w = PEOP._W(types.SimpleNamespace(now_fn=NOW), st, 0, raw=False)
    for sett in region["settlements"]:
        for npc in SCALE.populate(w.state, sett, seed):
            w.add("create_entity", {"entity": npc}, summary="lives here")
    st = w.state
    for e in PEOP.creation_events(st, region, seed, NOW()):
        st = project.apply(st, e)
    return st, region


@pytest.fixture(scope="module")
def fifty():
    return [peopled_world(f"dist{i}") for i in range(50)]


# ---------- the distribution ----------

def test_npc_peoples_follow_the_town_table_and_role_fit(fifty):
    seen, expect, n = collections.Counter(), collections.Counter(), 0
    smiths, by_town = collections.Counter(), collections.defaultdict(collections.Counter)
    for st, region in fifty:
        for eid, e in st["entities"].items():
            if e.get("type") != "npc":
                continue
            sp = PEOP.species_of(st, eid)
            assert sp in PEOP.SPECIES, eid                              # every NPC has a people
            seen[sp] += 1
            n += 1
            ws = PEOP.weights(e.get("role") or "", True, {})
            tot = sum(ws.values())
            for k, v in ws.items():
                expect[k] += v / tot
            if e.get("role") == "smith":
                smiths[sp] += 1
            town = R.settlement_of(region, e["home_loc"])
            by_town[(id(st), town["id"])][sp] += 1
    for sp, exp in expect.items():                                      # within four standard errors of what the table says
        if exp / n > 0.01 and sp not in PEOP.NPC["caps_per_settlement"] and sp not in PEOP.NPC["port_only"]:
            p = exp / n
            assert abs(seen[sp] / n - p) <= 4 * math.sqrt(p * (1 - p) / n) + 0.005, (sp, seen[sp] / n, p)
    assert seen["human"] / n >= 0.7
    towns = [c for c in by_town.values() if sum(c.values()) >= 8]
    assert sum(c["human"] for c in towns) / sum(sum(c.values()) for c in towns) >= 0.7
    shares = sorted(c["human"] / sum(c.values()) for c in towns)
    assert shares[len(shares) // 2] >= 0.7                              # the typical town
    assert sum(1 for s in shares if s > 0.5) >= 0.95 * len(shares)      # nearly every town mostly human
    assert smiths["dwarf"] / sum(smiths.values()) > 4 * seen["dwarf"] / n   # dwarves make the best smiths
    for c in by_town.values():                                          # covens and packs within their caps
        for sp, cap in PEOP.NPC["caps_per_settlement"].items():
            assert c[sp] <= cap


def test_hidden_kinds_are_recorded_under_a_code_and_merfolk_live_by_the_sea(fifty):
    hidden = 0
    for st, region in fifty:
        for eid, e in st["entities"].items():
            if e.get("type") != "npc":
                continue
            text = st["prose"][eid]["people"]
            assert ":" not in text                                       # no details reader takes it for a look line
            sp = PEOP.species_of(st, eid)
            if sp in PEOP.HIDDEN:
                hidden += 1
                assert "vampire" not in text and "werewolf" not in text and PEOP.apparent(st, eid) == "human"
            if sp in PEOP.NPC["port_only"]:
                assert PEOP._port(region, e["home_loc"])[0]
    assert hidden <= 50 * 4


# ---------- the campaign ----------

def test_a_mixed_campaign_records_peoples_after_the_seed_and_replays():
    g = make()
    plain = make(brief=BRIEF)
    a, b = g.store.events(), plain.store.events()
    strip = lambda es: [{k: v for k, v in e.items() if k != "rules_version"} for e in es]  # noqa: E731
    seeded = [e for e in b if e["turn"] == 0]
    assert strip(a[: len(seeded)]) == strip(seeded)                     # the seed, the mystery and the keepsake are untouched
    tail = a[len(seeded):]
    assert tail and {e["kind"] for e in tail} <= {"author", "relate", "claim", "learn"}
    assert all(PEOP.species_of(g.state, eid) for eid, e in g.state["entities"].items() if e.get("type") == "npc")
    assert not any(PEOP.npc_record(plain.state, eid) for eid in plain.state["entities"])   # a brief that does not say: all human
    assert replays(g)


def test_townsfolk_met_later_are_given_a_people_in_the_same_turn():
    g = make()
    other = next(s for s in g.region["settlements"] if s["id"] != g.region["settlements"][0]["id"] and s["kind"] != "waypoint")
    g.play(f"I go to {other['name']}")
    sites = {x["id"] for x in other["sites"]} | {other["id"]}
    folk = [eid for eid, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("home_loc") in sites]
    assert folk and all(PEOP.species_of(g.state, eid) for eid in folk)
    assert replays(g)


def _force(monkeypatch, role, sp):
    real, real_grown = PEOP.draw, PEOP.grown_draw
    monkeypatch.setattr(PEOP, "draw", lambda seed, npc_id, r, port, counts: (sp, None) if r == role else real(seed, npc_id, r, port, counts))
    # the forced people stands even where the grown redraw would replace it (the redraw keeps a working adult grown by their
    # people; these tests need the forced people itself, whatever the role's age)
    monkeypatch.setattr(PEOP, "grown_draw", lambda seed, npc_id, r, port, counts, age: (sp, None) if r == role
                        else real_grown(seed, npc_id, r, port, counts, age))


def test_a_hidden_kind_is_never_shown_to_the_narrator_or_in_the_codex(monkeypatch):
    _force(monkeypatch, "innkeeper", "vampire")
    g = make()
    keeper = next(eid for eid, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    assert PEOP.species_of(g.state, keeper) == "vampire" and PEOP.apparent(g.state, keeper) == "human"
    monkeypatch.undo()
    for t in ["look around", 'I ask the innkeeper "What news is there?"', "I greet the innkeeper", "/codex", "/inspect innkeeper"]:
        r = g.play(t)
        assert "vampire" not in r.text.lower() and "nq7" not in r.text
    import json
    contract = json.dumps(g.store.get_meta("last_contract"))
    assert "vampire" not in contract.lower() and "nq7" not in contract
    assert "vampire" not in PEOP.voice_line(g.state, keeper, g.pc).lower()
    assert replays(g)


def test_codex_and_inspect_name_a_persons_people_once_seen(monkeypatch):
    _force(monkeypatch, "innkeeper", "dwarf")
    g = make()
    monkeypatch.undo()
    keeper = next(eid for eid, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    far = next(eid for eid, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("loc") != g.state["entities"][g.pc]["loc"]
               and eid not in g.met)
    assert PEOP.seen_people(g, keeper).startswith("A dwarf")
    assert PEOP.seen_people(g, far) is None
    assert "dwarf" in g.play("/inspect innkeeper").text.lower()


# ---------- first impressions between NPCs and the PC, and the regard cue ----------

def test_a_dwarf_is_cold_to_a_high_elf_on_first_meeting(monkeypatch):
    _force(monkeypatch, "innkeeper", "dwarf")
    g = make(species="high elf")
    monkeypatch.undo()
    keeper = next(eid for eid, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    g.play("look around")
    assert g.state["relationships"][f"{keeper}|{g.pc}"]["trust"] == -2
    cue = PEOP.voice_line(g.state, keeper, g.pc, D.flags(g))
    assert "people: a dwarf" in cue and "regard by people: cold" in cue
    e = make(species="high elf")
    D.set_level(e, "easy")
    assert "regard" not in PEOP.voice_line(e.state, keeper, e.pc, D.flags(e))
    assert replays(g)


def test_npc_regard_for_each_other_is_seeded_from_their_peoples():
    for i in range(30):
        st, _ = peopled_world(f"rel{i}")
        for key, r in st["relationships"].items():
            a, b = key.split("|")
            if st["entities"].get(a, {}).get("type") == "npc" and st["entities"].get(b, {}).get("type") == "npc":
                sa, sb = PEOP.species_of(st, a), PEOP.apparent(st, b)
                att = PEOP.SPECIES[sa]["relations"].get(sb, {}).get("attitude", 0) if sa != sb else 0
                if att:
                    assert r["trust"] != 0 or att == 0
                    return
    pytest.skip("no mixed pair in thirty worlds")


# ---------- dwarves make the best smiths ----------

def _teach(monkeypatch, sp):
    _force(monkeypatch, "smith", sp)
    g = make(seed="forge47")
    monkeypatch.undo()
    smith = next(eid for eid, e in g.state["entities"].items() if e.get("role") == "smith")
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["skills"] = {"craft": PROG.PG["thresholds"][2]}         # practiced: past a common teacher's reach
    st["entities"][g.pc]["practiced_at"] = {"craft": 0}
    st["entities"][smith]["loc"] = st["entities"][g.pc]["loc"]
    w = g.world(st)
    return PSY.decide(w, smith, "teach"), g, smith


def test_a_dwarf_smith_teaches_further_than_a_human_smith(monkeypatch):
    human, _, _ = _teach(monkeypatch, "human")
    dwarf, g, smith = _teach(monkeypatch, "dwarf")
    assert human.reasons == ["taught all they can"]
    assert dwarf.reasons != ["taught all they can"]
    assert PEOP.excel(g.state, smith) and PEOP.npc_skill_bonus(g.state, smith, "craft") == 1
    assert "master of the trade" in PEOP.voice_line(g.state, smith, g.pc)


# ---------- the shared history is something people know ----------

def test_the_shared_history_is_held_by_the_peoples_it_names_and_can_be_asked_about():
    g = make(seed="hist1")
    st = g.state
    hist = {cid: c for cid, c in st["claims"].items() if c.get("kind") == "history"}
    assert hist
    for b in st["beliefs"]:
        if b["claim_id"] in hist:
            entry = next(h for h in PEOP.SP["history"] if h["what"][:40] in hist[b["claim_id"]]["statement"])
            assert PEOP.apparent(st, b["holder_id"]) in entry["between"]
    keeper = next(eid for eid, e in st["entities"].items() if e.get("role") == "innkeeper")
    held = [hist[b["claim_id"]] for b in st["beliefs"] if b["holder_id"] == keeper and b["claim_id"] in hist]
    if held:
        name = next(h["name"] for h in PEOP.SP["history"] if h["what"][:40] in held[0]["statement"])
        what = next(h["what"] for h in PEOP.SP["history"] if h["name"] == name)
        r = g.play(f'I ask the innkeeper "What happened in {name}?"')
        assert what[:40] in r.text, r.text                     # told when asked (phase 47): the innkeeper recites it
    assert replays(g)


@pytest.mark.xfail(strict=True, reason="open defect (found 2026-11-21): a memory answer ('Word is, ...') carries no claim, so the "
                   "PC is never recorded as told the history. Before causal S1 this test's tell check passed only because an "
                   "unrelated watch report fell on the same turn.")
def test_a_history_told_when_asked_is_recorded_as_told_to_the_pc():
    g = make(seed="hist1")
    st = g.state
    hist = {cid for cid, c in st["claims"].items() if c.get("kind") == "history"}
    s0 = g.state["seq"]
    g.play('I ask the innkeeper "What happened in the Bargain Laws?"')
    assert any(e["kind"] == "tell" and e["payload"]["claim_id"] in hist and e["payload"]["listener"] == g.pc
               for e in g.store.events(s0 + 1))


# ---------- legacy ----------

def test_npcs_without_a_record_are_human_unspecified_everywhere():
    g = make(brief=BRIEF)
    npc = next(eid for eid, e in g.state["entities"].items() if e.get("type") == "npc")
    assert PEOP.species_of(g.state, npc) is None and PEOP.apparent(g.state, npc) == "human"
    assert PEOP.voice_line(g.state, npc, g.pc) == "" and PEOP.seen_people(g, npc) is None
    assert PEOP.teach_extra(g.state, npc, "craft") == 0


def test_play_new_sets_mixed_unless_humans_only(monkeypatch, tmp_path, capsys):
    import io
    from runtime import play as PLAY, store
    for flags, want in (([], "mixed"), (["--humans-only"], "human")):
        feed = iter(["/quit"])
        monkeypatch.setattr("builtins.input", lambda _p="": next(feed))
        monkeypatch.setattr("sys.stdin", io.StringIO(""))
        db = tmp_path / f"{want}.db"
        PLAY.main(["--new", "runtime/tests/fixtures/brief_example.yaml", "--seed", "p47", "--db", str(db), "--offline"] + flags)
        capsys.readouterr()
        assert store.Store(str(db)).get_world("brief")["peoples"] == want


def test_a_child_born_with_a_parents_list_inherits_the_first_parents_people():
    """lifecourse._births stores `parents: [k, p]`; the child's people is the parent's, not a draw from the population."""
    st, region = peopled_world("kin-parents")
    npcs = sorted(e for e, v in st["entities"].items() if v.get("type") == "npc" and PEOP.species_of(st, e) not in (None, "human"))
    assert len(npcs) >= 2
    k = npcs[0]
    p = next(x for x in npcs if PEOP.species_of(st, x) != PEOP.species_of(st, k))
    home = st["entities"][k].get("home_loc") or st["entities"][k]["loc"]
    ids = [f"NPC-9{i:05d}" for i in range(12)]
    w = PEOP._W(types.SimpleNamespace(now_fn=NOW), st, 0, raw=False)
    for cid in ids:
        child = {"id": cid, "type": "npc", "name": f"Kid {cid[-2:]}", "short": "Kid", "pronoun": "they", "tier": "extra", "role": "child",
                 "loc": home, "home_loc": home, "status": "alive", "hp": 4, "hp_max": 4, "routine": {"day": home, "night": home},
                 "inventory": {}, "born_day": 1, "parents": [k, p]}
        w.add("create_entity", {"entity": child}, summary="is born")

    def make(s, kind, payload, summary):
        w.state = s
        e = w.add(kind, payload, summary=summary, salience=0)
        return w.state, e
    state, _ = PEOP.npc_events(w.state, region, "kin-parents", ids, make)
    assert [PEOP.species_of(state, c) for c in ids] == [PEOP.species_of(st, k)] * len(ids)
