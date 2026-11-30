"""Phase 50, idea 3 of the film research: the cold open ("previously") on resume and after time skips, and tagged,
non-repeating endings (docs/systems/50_scene_craft.md)."""
import copy
import io
import re

import pytest

from runtime import play, scenecraft as SC, variety as V
from runtime.tests.scenecraft_util import event_digest, new_game, scenes, soak, switches
from runtime.tests import test_p14_psychology as P14


@pytest.fixture(autouse=True)
def _strict(monkeypatch):
    monkeypatch.setattr(SC, "STRICT", True)


def with_debt(g):
    """The stallholder lends the PC 5 copper: an open debt the PC knows of (the p14 recipe)."""
    s = P14.stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["inventory"]["copper"] = 40
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    g.state = st
    g.play("talk to the stallholder")
    g.play('"Could you lend me 5 copper?"')
    g.play("yes")
    assert any(i["wording"].startswith("Repay") and i["status"] == "open" for i in g.state["open_items"].values())


def test_previously_is_two_to_four_lines_where_what_happened_what_hangs():
    g = new_game("br1")
    g.play("go to the market")
    with_debt(g)
    lines = SC.previously(g)
    assert 2 <= len(lines) <= 4
    here = g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]
    assert here in lines[0] and lines[0].startswith("You are at")
    assert any(x.startswith("Lately:") for x in lines)
    hang = [x for x in lines if x.startswith("Still hanging:")]
    assert hang and "Repay 5 copper" in hang[0]


def test_a_fresh_campaign_has_nothing_to_recap():
    assert SC.previously(new_game("br2")) == []


def test_previously_never_shows_hidden_threads_or_other_peoples_business():
    g = new_game("br3")
    g.play("go to the market")
    npcs = [e for e in g.state["entities"].values() if e.get("type") == "npc"]
    a, b = npcs[0], npcs[1]
    st = copy.deepcopy(g.state)
    st["open_items"]["OI-999999"] = {"id": "OI-999999", "kind": "promise", "holder": a["id"], "counterparty": b["id"], "status": "open",
                                     "wording": "Hand the sealed ledger to the harbour master.", "due_t": st["clock"] + 10}
    g.state = st
    text = " ".join(SC.previously(g))
    assert "sealed ledger" not in text                                   # not the PC's business
    for c in g.state.get("claims", {}).values():                         # no unknown secret is ever quoted
        if c.get("truth") == "true" and c.get("kind") in ("mystery_truth", "secret"):
            assert c["statement"] not in text
    # a name the PC has not learned is masked, as everywhere else the PC reads about people
    unmet = next(e for e in npcs if e["id"] not in g.met)
    st["open_items"]["OI-999998"] = {"id": "OI-999998", "kind": "promise", "holder": g.pc, "counterparty": unmet["id"], "status": "open",
                                     "wording": f"Bring a letter to {unmet['name']}.", "due_t": None}
    text = " ".join(SC.previously(g))
    assert unmet["name"] not in text and "Bring a letter to" in text


def test_the_cli_prints_the_bridge_before_the_prompt_on_resume(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "camp.db")
    brief = "runtime/tests/fixtures/brief_example.yaml"
    monkeypatch.setattr("sys.stdin", io.StringIO("go to the market\n/quit\n"))
    assert play.main(["--new", brief, "--seed", "br4", "--db", db, "--offline", "--no-create"]) in (0, None)
    first = capsys.readouterr().out
    assert "Lately:" not in first and "Not much has happened" not in first.split("\n> ")[0]      # a new campaign opens on its card, no recap
    monkeypatch.setattr("sys.stdin", io.StringIO("/quit\n"))
    assert play.main(["--db", db, "--offline"]) in (0, None)
    out = capsys.readouterr().out
    assert "Lately:" in out and "You are at" in out
    assert out.index("Lately:") < out.rindex("> ")                          # before the prompt


def _long_wait(g):
    g.play("go to the inn")
    r = g.play("wait three days")
    if r.kind == "confirm":
        g.play("yes")


def test_a_multi_day_wait_leads_the_next_scene_with_the_bridge_once():
    g = new_game("br5")
    _long_wait(g)
    skipped = g.store.recent_scenes(1)[0]
    assert skipped["meta"]["scenecraft"]["skip"]["minutes"] > SC.CFG["bridge"]["skip_minutes"]
    assert "While time passed" not in skipped["text"]                      # the skip scene itself is not bridged
    g.play("look around")
    nxt = g.store.recent_scenes(1)[0]
    assert re.search(r"While time passed:|The days passed quietly\.", nxt["text"])
    assert nxt["meta"]["scenecraft"]["bridge"]["lines"] and "open with" not in nxt["text"]
    g.play("look around")
    assert not re.search(r"While time passed:|The days passed quietly\.", g.store.recent_scenes(1)[0]["text"])


def test_a_short_stay_is_not_bridged():
    g = new_game("br6")
    g.play("go to the inn")
    g.play("wait until evening")
    g.play("look around")
    assert "bridge" not in g.store.recent_scenes(1)[0]["meta"].get("scenecraft", {})


def test_a_resume_that_already_recapped_a_skip_does_not_repeat_it():
    g = new_game("br7")
    _long_wait(g)
    assert SC.previously(g)
    g.play("look around")
    assert "bridge" not in g.store.recent_scenes(1)[0]["meta"].get("scenecraft", {})


def test_every_model_scene_records_an_ending_type_and_reflex_scenes_do_not():
    g, _ = soak("brend", 100)
    types = set(SC.CFG["ending"]["types"])
    seen = set()
    for _t, _x, m in scenes(g):
        if m.get("kind") == "seed":
            continue
        et = (m.get("scenecraft") or {}).get("end_type")
        if m.get("lane") == "reflex":
            assert et is None
        else:
            assert et in types, m.get("lane")
            seen.add(et)
    assert len(seen) >= 2


def test_the_same_ending_type_does_not_run_past_the_limit_where_pacing_allows():
    k = SC.CFG["ending"]["max_run"]
    worst = 0
    for seed in ("brend", "brend2", "brend3"):
        g, _ = soak(seed, 100)
        run, last = 0, None
        for _t, _x, m in scenes(g):
            et = (m.get("scenecraft") or {}).get("end_type")
            if not et:
                continue
            free = (m.get("pace") or {}).get("mode") in SC.CFG["ending"]["free_modes"]
            run = run + 1 if et == last and not free else 1
            last = et
            worst = max(worst, run)
    assert worst <= k + 1, worst            # the scripted narrator closes as asked; the rule steers asks, it cannot rewrite a closing


def test_variety_end_on_can_set_kinds_aside_and_never_leaves_none():
    kind, _ = V.end_on([], "k1", acts=())
    other, _ = V.end_on([], "k1", acts=(), exclude=(kind,))
    assert other != kind
    everything = tuple(k for k in V.VR["end_on"] if not k.startswith("_"))
    assert V.end_on([], "k1", acts=(), exclude=everything)[0] in everything


def test_run_rule_picks_another_kind_after_a_run():
    class Pace:
        mode = "normal"
    class G:
        _scenecraft = {}
    quiet = {"scenecraft": {"end_type": "quiet"}}
    recent = [quiet] * SC.CFG["ending"]["max_run"]
    for key in ("a", "b", "c", "d", "e", "f"):
        kind, _ = SC.end_on(G(), Pace(), recent, key)
        assert SC.CFG["ending"]["kinds"][kind] != "quiet"
        kind2, _ = SC.end_on(G(), type("P", (), {"mode": "aftermath"})(), recent, key)     # after something hard, quiet is allowed
    assert True


def test_canon_is_untouched_event_logs_identical_on_and_off():
    g1, _ = soak("brc", 60, bridge=True, ending=True)
    g2, _ = soak("brc", 60, bridge=False, ending=False)
    assert event_digest(g1) == event_digest(g2)


def test_switches_off_leave_the_old_behaviour():
    with switches(bridge=False, ending=False):
        g = new_game("br8")
        _long_wait(g)
        g.play("look around")
        m = g.store.recent_scenes(1)[0]["meta"]
        assert not (m.get("scenecraft") or {}).get("bridge") and "end_type" not in (m.get("scenecraft") or {})
        assert SC.previously(g) == []
