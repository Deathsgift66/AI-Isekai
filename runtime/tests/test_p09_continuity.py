"""Phase 9 (Continuity) acceptance tests: binding details, conflict rejection, prose against canon, /correct,
campaign audit."""
from runtime import continuity as CT, llm, narration as N, project, prose as P, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(script=None):
    prov = llm.ScriptedProvider(script or N.scripted_narrator)
    g = turn.Game.create(":memory:", BRIEF, "p9", prov, now_fn=NOW)
    return g


def with_detail(extra):
    def script(req):
        out = N.scripted_narrator(req)
        return out.replace(N.STOP, extra + "\n" + N.STOP)
    return script


def test_detail_becomes_canon_and_shows_in_later_scene_cards():
    holder = {}
    def script(req):
        holder.setdefault("reqs", []).append(req)
        loc = holder.get("loc")
        return with_detail(f"[detail {loc}] door=red" if loc else "")(req)
    g = game(script)
    holder["loc"] = g.state["entities"][g.pc]["loc"]
    g.play("go to the market")
    g.play("go to the inn")
    assert CT.details(g.state, holder["loc"]).get("door") == "red"
    g.play("go to the market")
    g.play("go to the inn")
    card = holder["reqs"][-1].messages[-1]["content"]   # details ride in the user message as quoted data
    assert "door=red" in card


def test_conflicting_or_invalid_details_never_reach_canon():
    g = game()
    loc = g.state["entities"][g.pc]["loc"]
    g.provider.script = with_detail(f"[detail {loc}] door=red")
    g.play("look around now")
    g.play("I search the room")
    g.provider.script = with_detail(f"[detail {loc}] door=blue\n[detail NPC-000099] scar=left cheek\n[detail {loc}] BAD KEY!=x")
    g.play("I search the room again")
    assert CT.details(g.state, loc).get("door") == "red"
    assert not CT.details(g.state, "NPC-000099")


def test_prose_checks():
    seg = lambda t: P.Segment("narrate", t)  # noqa: E731
    kw = dict(names={"Mara": "NPC-1"}, present=set(), remembered="", part="morning", weather="drizzle", inventory={"copper": 12})
    kinds = lambda t: {f.kind for f in CT.check_prose([seg(t)], **kw)}  # noqa: E731
    assert "absent_person" in kinds("Mara stands at the bar.")
    assert "wrong_time_of_day" in kinds("The night is quiet.")
    assert "wrong_weather" in kinds("Sunlight floods the square.")
    assert "wrong_amount" in kinds("Your purse holds 30 copper.")
    assert kinds("The morning drizzle beads on the slates. Your purse holds 12 copper.") == set()
    assert not CT.check_prose([seg("Mara stands at the bar.")], **(kw | {"remembered": "mara said: hello"}))


def test_correct_retcons_details_and_logs_other_reports():
    g = game()
    loc = g.state["entities"][g.pc]["loc"]
    g.provider.script = with_detail(f"[detail {loc}] door=red")
    g.play("I search the room")
    name = g.state["entities"][loc]["name"]
    r = g.play(f"/correct {name} door is green")
    assert "Corrected" in r.text and CT.details(g.state, loc)["door"] == "green"
    assert "Corrected what you knew" in g.play("/chronicle all").text      # the chronicle reads a correction (review fix)
    assert "logged" in g.play("/correct the moon was full").text
    assert g.store.get_meta("continuity_reports")
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    assert not [p for p in CT.audit(g.store) if p["kind"] == "detail_rewritten"]


def test_audit_flags_rewrites_without_retcon():
    g = game()
    loc = g.state["entities"][g.pc]["loc"]
    for v in ("red", "blue"):
        s = g.state
        e = {"id": f"EVT-{s['seq'] + 1:06d}", "seq": s["seq"] + 1, "turn": g.store.last_turn() + 1, "t_start": s["clock"],
             "t_end": s["clock"], "kind": "author", "participants": [], "changes": [], "visibility": "public",
             "rules_version": "0" * 12, "recorded_at": NOW(), "payload": {"entity": loc, "section": "details", "patch": f"door: {v}"}}
        g.state = project.apply(s, e)
        g.store.commit_turn(request_id=None, turn=e["turn"], base_seq=e["seq"] - 1, events=[e], scene_text="", segments=[],
                            scene_meta={}, usage=[], response={})
    assert any(p["kind"] == "detail_rewritten" for p in CT.audit(g.store))
