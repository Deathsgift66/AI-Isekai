"""Phase 39 (Town watch) acceptance tests: the watch knows only what people saw or reported, and every response
the player has (pay, argue, bribe, refuse, flee, report) is resolved by rules, never forced."""
import copy

import pytest

from runtime import consistency as CON, llm, narration as N, project, referee as RF, speech as SP, turn, watch as W
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.world import _settlement


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)          # witnesses always report in these tests
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)     # the seeded mystery stays out of the way


def game(seed="p39"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def warden(g):
    return next(k for k, e in g.state["entities"].items() if W.is_watch(e))


def town(g):
    return _settlement(g.region, g.state["entities"][g.pc]["loc"])


def commit(g, build):
    """Commit planted events as a real turn, so later play continues from them."""
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, evs = build(st, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="Time passes.",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def crime(g, deed="damage", about=None, witnesses=(), route="witnessed", truth="true", kind="incident"):
    about = about or g.pc

    def build(st, t, n):
        evs = []
        cid = f"CLM-{1 + max(int(k.split('-')[1]) for k in st['claims']):06d}"
        st, e = g._raw(st, "claim", {"id": cid, "statement": f"{about} did {deed}", "truth": truth, "sensitivity": "local", "about": about,
                                     "kind": kind, "deed": deed, "origin": {"place": st["entities"][g.pc]["loc"], "t": t}}, t, t, n)
        evs.append(e)
        for h in witnesses:
            st, e = g._raw(st, "learn", {"entity": h, "claim_id": cid, "route": route}, t, t, n, parts=[(h, "actor")])
            evs.append(e)
        return st, evs
    commit(g, build)
    return max(g.state["claims"])


def npcs(g, n, exclude=()):
    here = town(g)
    return [k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and not W.is_watch(e) and k not in exclude
            and _settlement(g.region, e.get("loc", "")) == here][:n]


def go_to(g, eid):
    """Walk the PC to someone as an ordinary committed move."""
    to = g.state["entities"][eid]["loc"]
    here = g.state["entities"][g.pc]["loc"]
    if to == here:
        return

    def build(st, t, n):
        st, e = g._raw(st, "move", {"entity": g.pc, "from": here, "to": to, "mode": "walk"}, t, t + 5, n, parts=[(g.pc, "actor")],
                       changes=[(g.pc, "loc", "set", here, to)], loc=to)
        return st, [e]
    commit(g, build)


def set_copper(g, n):
    """Coin changes hands with a townsperson so the PC holds exactly n copper."""
    def build(st, t, k):
        c = st["entities"][g.pc]["inventory"].get("copper", 0)
        if c == n:
            return st, []
        other = next(e for e in sorted(st["entities"]) if st["entities"][e].get("type") == "npc"
                     and (n < c or st["entities"][e].get("inventory", {}).get("copper", 0) >= n - c))
        o = st["entities"][other].get("inventory", {}).get("copper")
        q = abs(n - c)
        src, dst = (other, g.pc) if n > c else (g.pc, other)
        ch = [(g.pc, "inventory.copper", "inc", c, n), (other, "inventory.copper", "inc", o, (o or 0) + (c - n))]
        st, e = g._raw(st, "transfer", {"itype": "copper", "qty": q, "from": src, "to": dst}, t, t, k,
                       parts=[(g.pc, "target"), (other, "actor")], changes=ch)
        return st, [e]
    commit(g, build)


def confronted(g, deed="damage", copper=40):
    """A crime seen by two townsfolk, reported, a warrant, and the warden meets the PC."""
    set_copper(g, copper)
    crime(g, deed, witnesses=npcs(g, 2))
    m = warden(g)
    go_to(g, m)
    g.play("wait 10 minutes")
    case = W.confronted(g.state, g.pc)
    assert case, "the warden should stop the PC"
    return case, m


def replay_ok(g):
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_an_unseen_crime_opens_no_case():
    g = game()
    cid = crime(g)                                                 # nobody holds it, nobody talks
    t0 = g.state["claims"][cid]["origin"]["t"]
    g.play("wait 6 hours")                                         # well past the in-town dwell, so talk would have arrived
    from runtime.world import WR
    assert g.state["clock"] - t0 > WR["rumor"]["in_town_dwell_minutes"]
    assert not any(cid in rows for rows in g.state.get("place_claims", {}).values())
    assert W.cases(g.state, g.pc) == [] and W.evidence(g.state, g.region, town(g), g.pc) == 0


def test_one_report_is_a_case_two_witnesses_are_a_warrant():
    g = game()
    crime(g, witnesses=npcs(g, 1))
    g.play("wait 10 minutes")
    case = W.cases(g.state, g.pc)
    assert len(case) == 1 and g.state["entities"][case[0]]["stage"] == "open"          # hearsay alone is not enough
    assert W.evidence(g.state, g.region, town(g), g.pc) == pytest.approx(0.8)
    crime(g, witnesses=npcs(g, 2)[1:])
    g.play("wait 10 minutes")
    assert g.state["entities"][case[0]]["stage"] == "warrant"
    replay_ok(g)


def test_the_warden_confronts_and_paying_closes_the_case():
    g = game()
    case, m = confronted(g)
    d = g.state["entities"][case]["demand"]
    assert d["step"] == "fine" and d["fine"] == W.WT["fines"]["damage"] and d["by"] == m
    g.play('"Fine, I\'ll pay."')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    assert g.state["entities"][case]["stage"] == "fined"
    assert g.state["entities"][g.pc]["inventory"]["copper"] == 40 - d["fine"]
    assert W.record(g.state, g.pc) == 1
    g.play("wait 10 minutes")                                       # a settled crime stays settled (review fix)
    assert W.cases(g.state, g.pc) == [] and W.evidence(g.state, g.region, town(g), g.pc) == 0
    replay_ok(g)


def test_giving_the_coin_also_pays():
    g = game()
    case, m = confronted(g)
    fine = g.state["entities"][case]["demand"]["fine"]
    g.play(f"give {fine} copper to {g.state['entities'][m]['name']}")
    assert g.state["entities"][case]["stage"] == "fined"
    t = next(e for e in g.store.events() if e["kind"] == "transfer" and e["payload"].get("for") == "fine")
    assert t["payload"]["qty"] == fine


def test_cannot_pay_what_you_do_not_have_and_refusing_means_the_cells():
    g = game()
    case, m = confronted(g, copper=2)
    g.play('"I\'ll pay."')                                         # two copper will not cover it: treated as refusal
    st = g.state
    assert st["entities"][case]["stage"] == "jailed"
    assert st["entities"][g.pc]["inventory"]["copper"] == 2        # refusing never takes the money
    assert st["entities"][g.pc]["loc"] == W.watch_house(st, g.region, town(g))
    night = next(e for e in g.store.events() if e["kind"] == "time_pass" and e["payload"]["reason"] == "a night in the cells")
    assert night["t_end"] - night["t_start"] == W.WT["cell_minutes"]
    replay_ok(g)


@pytest.mark.parametrize("base,stage", [(5.0, "dropped"), (-5.0, "confronted")])
def test_arguing_is_weighed_against_the_evidence(monkeypatch, base, stage):
    g = game()
    case, m = confronted(g)
    monkeypatch.setitem(W.WT, "argue_base", base)
    g.play('"I\'m innocent, you have the wrong person."')
    assert g.state["entities"][case]["stage"] == stage


def test_a_bribe_works_only_on_a_crooked_watchman(monkeypatch):
    import runtime.personality as PER
    real = PER.traits
    for honesty, stage in ((-2, "bribed"), (2, "confronted")):
        g = game()
        case, m = confronted(g)
        fine = g.state["entities"][case]["demand"]["fine"]
        monkeypatch.setattr(PER, "traits", lambda npc, seed="0", h=honesty: dict(real(npc, seed), honesty=h) if W.is_watch(npc) else real(npc, seed))
        g.play('"Perhaps something extra for your trouble, and you look the other way?"')
        if stage == "bribed":                                                # (an honest one refuses: no terms to accept)
            g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
        assert g.state["entities"][case]["stage"] == stage
        if stage == "confronted":
            assert g.state["entities"][case]["demand"]["fine"] == fine * 2          # an insult to an honest watchman
        else:
            assert g.state["entities"][g.pc]["inventory"]["copper"] == 40 - fine // 2
        monkeypatch.setattr(PER, "traits", real)


def test_fleeing_turns_on_the_roll(monkeypatch):
    g = game()
    case, m = confronted(g)
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g.play("I make a run for it")
    assert g.state["entities"][case]["stage"] == "warrant" and g.state["entities"][case]["demand"]["fled"]
    assert any(c.get("deed") == "fled" and c["about"] == g.pc for c in g.state["claims"].values())
    g2 = game()
    case2, _ = confronted(g2)
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [1, 1])
    g2.play("I make a run for it")
    assert g2.state["entities"][case2]["stage"] == "jailed"
    replay_ok(g2)


def test_a_repeat_offender_who_refuses_is_banished_and_kept_out():
    g = game()
    for i in range(W.WT["banish_at_record"] - 1):                  # earlier cases already closed
        case, m = confronted(g)
        g.play('"I\'ll pay."')
        g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
        assert g.state["entities"][case]["stage"] == "fined"
    case, m = confronted(g)
    assert g.state["entities"][case]["demand"]["step"] == "banish"
    g.play('"I refuse. Make me."')
    st = g.state
    home = town(g)
    assert st["entities"][case]["stage"] == "banished"
    assert W.is_banned(st, g.pc, home_town := st["entities"][case]["town"], st["clock"])
    assert _settlement(g.region, st["entities"][g.pc]["loc"]) != home_town and home != home_town
    ok, why = CON.entry(st, g.pc, st["entities"][home_town], st["clock"])
    assert not ok and "banished" in why
    later = st["entities"][g.pc]["banned"][home_town] + 1
    assert CON.entry(st, g.pc, st["entities"][home_town], later)[0]                  # it ends
    replay_ok(g)


def test_a_first_minor_offence_gets_a_warning():
    g = game()
    set_copper(g, 40)
    crime(g, "false_report", witnesses=())                          # not a crime deed: no case from talk
    assert W.cases(g.state, g.pc) == []
    m = warden(g)

    def build(st, t, n):                                            # a minor case already at warrant
        st, e = g._raw(st, "create_entity", {"entity": {"id": "THR-000900", "type": "thread", "kind": "case", "name": "a case",
                                                        "scope": "local", "stage": "warrant", "participants": [], "visibility": "private",
                                                        "suspect": g.pc, "deed": "false_report", "severity": 1, "town": town(g),
                                                        "heat": 1, "clock": 0}}, t, t, n)
        return st, [e]
    commit(g, build)
    go_to(g, m)
    g.play("wait 10 minutes")
    assert g.state["entities"]["THR-000900"]["stage"] == "warned"
    assert g.state["entities"][g.pc]["inventory"]["copper"] == 40


def test_npc_culprits_are_arrested_and_held():
    g = game()
    thief = npcs(g, 1)[0]
    crime(g, "theft", about=thief, witnesses=npcs(g, 3, exclude=(thief,))[:2])
    g.play("wait 10 minutes")
    st = g.state
    case = W.cases(st, thief, open_only=False)
    assert case and st["entities"][case[0]]["stage"] == "jailed"
    house = W.watch_house(st, g.region, town(g))
    assert st["entities"][thief]["loc"] == house and st["entities"][thief]["jailed_until"] > st["clock"]
    assert any(c.get("kind") == "news" and c["about"] == thief for c in st["claims"].values())
    g.play("wait 2 hours")
    assert g.state["entities"][thief]["loc"] == house                # no routine while in the cells
    replay_ok(g)


def test_reporting_what_you_saw_passes_it_on():
    g = game()
    thief = npcs(g, 1)[0]
    cid = crime(g, "theft", about=thief, witnesses=(g.pc,))
    m = warden(g)
    go_to(g, m)
    name = g.state["entities"][thief]["name"]
    plan = SP.plan(g.world(), m, f'"I want to report {name}. I saw them steal."', f"I want to report {name}. I saw them steal.", 9, [])
    assert plan.act == "report_taken"
    g.play(f'"I want to report {name}. I saw them steal."')
    assert W._holds(g.state, m, cid)["source_kind"] == f"told_by:{g.pc}"


def test_a_false_report_can_frame_and_can_be_found_out(monkeypatch):
    g = game()
    victim = npcs(g, 1)[0]
    m = warden(g)
    go_to(g, m)
    here, was = g.state["entities"][m]["loc"], g.state["entities"][victim]["loc"]

    def build(st, t, n):                                             # the PC can only name someone present, met or heard of
        st, e = g._raw(st, "move", {"entity": victim, "from": was, "to": here, "mode": "walk"}, t, t + 5, n, parts=[(victim, "actor")],
                       changes=[(victim, "loc", "set", was, here)], loc=here)
        return st, [e]
    commit(g, build)
    name = g.state["entities"][victim]["name"]
    g.play(f'I tell the gate warden "I want to report {name}. I saw them steal from the market."')
    rep = next(k for k, c in g.state["claims"].items() if c.get("kind") == "report")
    c = g.state["claims"][rep]
    assert c["truth"] == "false" and c["by"] == g.pc and c["about"] == victim
    assert W.evidence(g.state, g.region, town(g), victim) == pytest.approx(0.8)
    assert W.cases(g.state, victim)                                  # the watch takes it seriously
    monkeypatch.setitem(W.WT, "frame_detect_daily", 5.0)
    g.play("wait 10 minutes")
    st = g.state
    assert rep in W.exposed(st) and W.evidence(st, g.region, town(g), victim) == 0
    assert all(st["entities"][k]["stage"] == "dropped" for k in W.cases(st, victim, open_only=False))
    mine = [k for k in W.cases(st, g.pc, open_only=False) if st["entities"][k]["deed"] == "false_report"]
    assert len(mine) == 1
    g.play("wait 10 minutes")
    assert len([k for k in W.cases(g.state, g.pc, open_only=False) if g.state["entities"][k]["deed"] == "false_report"]) == 1
    replay_ok(g)


def test_a_sentence_must_close_a_real_case():
    g = game()
    st = copy.deepcopy(g.state)
    ev = W.sentence_ev(st, next(k for k, e in st["entities"].items() if e.get("type") == "thread"), "fined", g.pc, town(g), st["clock"])
    with pytest.raises(project.ProjectError):
        g._raw(st, ev["kind"], ev["payload"], st["clock"], st["clock"], 99, changes=[tuple(c.values()) for c in ev["changes"]])


def test_the_dead_report_nothing():
    """A witness who has died since the crime never reports it, and play goes on (review fix)."""
    g = game()
    wit = npcs(g, 1)
    crime(g, witnesses=wit)

    def build(st, t, n):
        st, e = g._raw(st, "status_change", {"entity": wit[0], "from": "alive", "to": "dead"}, t, t, n, parts=[(wit[0], "target")],
                       changes=[(wit[0], "status", "set", "alive", "dead")])
        return st, [e]
    commit(g, build)
    assert g.play("wait 10 minutes").kind == "turn"
    assert W.cases(g.state, g.pc) == []
