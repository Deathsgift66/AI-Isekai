"""P1-1 (docs/working/PROVENANCE_AUDIT_AND_PLAN_2026-11-20.md, failure E): generated narration never becomes evidence.

(a) A narrated `[detail]` is recorded only about a person or place the PC perceives this turn (from canon, not the contract's
word), never when it asserts a mechanical change or a past deed, and the Codex shows it only as "described in narration".
(b) The Codex knows a faction, and where it is based, from canonical evidence (the seed card, beliefs, talk, observations);
the scene-text scan is a read-only fallback for a campaign with no faction claims, and never sets `based`.
(c) The previous scene's prose reaches the narrator labelled as earlier narration for style, not evidence.
Oracles are the event list record_details returns, the Codex's own read model and the request the narrator receives.
"""
import re
from types import SimpleNamespace

from runtime import codex as CDX, llm, narration as N, prose as P
from runtime.tests.test_p31_codex import NOW, game, stall, with_detail


def _record(g, owner, key, value, allowed=None):
    """record_details for one narrated detail, with a contract that (wrongly or rightly) lists `allowed` as in the scene."""
    seg = P.Segment("detail", f"{key}={value}", None, owner, "model")
    c = SimpleNamespace(continuity={"allowed": list(allowed or [owner, g.state["entities"][g.pc]["loc"]])}, beats=[])
    return g.record_details(g.state, [], [seg], c, 99)[1]


def _elsewhere_npc(g):
    here = g.state["entities"][g.pc]["loc"]
    return next(k for k, e in sorted(g.state["entities"].items())
                if e.get("type") == "npc" and e.get("status", "alive") == "alive" and e.get("loc") != here)


# ------------------------------------------------------------------------------------------------ (a) narrated details

def test_a_detail_about_someone_or_somewhere_the_pc_does_not_perceive_is_not_recorded():
    """The contract's list is not evidence: canon says who is here. A person in another place, or a place the PC is not in,
    is never described into canon, even when the contract lists them."""
    g = game()
    away = _elsewhere_npc(g)
    inn = next(k for k, e in g.state["entities"].items() if e.get("kind") == "inn")
    assert inn != g.state["entities"][g.pc]["loc"]
    assert _record(g, away, "hair", "grey, cropped short") == []
    assert _record(g, inn, "door", "red, its paint peeling") == []
    assert g.perceived_now(g.state, []) >= {stall(g)["id"], g.state["entities"][g.pc]["loc"]}
    assert away not in g.perceived_now(g.state, []) and inn not in g.perceived_now(g.state, [])


def test_a_detail_asserting_a_mechanical_change_or_a_past_deed_is_not_recorded():
    g = game()
    s, here = stall(g)["id"], g.state["entities"][g.pc]["loc"]
    for owner, key, value in [(here, "door", "now barred"), (here, "shutters", "now bolted"),          # the claim gate (thing_state)
                              (s, "coat", "won at dice"), (s, "apron", "handed down"), (s, "ring", "pawned twice"),  # changed hands
                              (here, "door", "kicked in"), (here, "counter", "broken by thieves"),                  # forced, by doers
                              (here, "door", "splintered where it was forced"), (s, "coat", "torn in a brawl")]:
        assert _record(g, owner, key, value) == [], (key, value)


def test_a_look_or_sound_of_a_present_person_or_this_place_is_still_recorded():
    """Negative control: the feature is narrowed, not removed."""
    g = game()
    s, here = stall(g)["id"], g.state["entities"][g.pc]["loc"]
    for owner, key, value in [(s, "hair", "grey, cropped short"), (s, "voice", "low and unhurried"), (here, "door", "red, its paint peeling")]:
        ev = _record(g, owner, key, value)
        assert [e["kind"] for e in ev] == ["author"] and ev[0]["payload"]["patch"] == f"{key}: {value}"


def test_a_model_scene_records_only_the_honest_detail_of_a_present_person_and_the_codex_calls_it_narration():
    """End to end through a played turn: the model writes three details; only the look of the present stallholder becomes canon,
    and /who shows it as described in narration, never as something the PC saw or heard."""
    g = game()
    s = stall(g)
    here = g.state["entities"][g.pc]["loc"]
    g.provider.script = with_detail(f"[detail {s['id']}] hair=grey, cropped short\n[detail {s['id']}] coat=won at dice\n"
                                    f"[detail {here}] door=now barred")
    g.play("talk to the stallholder")
    g.provider.script = N.scripted_narrator
    rows = [e for e in g.store.events() if e["kind"] == "author" and e["payload"].get("section") == "details"]
    assert [(e["payload"]["entity"], e["payload"]["patch"]) for e in rows] == [(s["id"], "hair: grey, cropped short")]
    know = CDX.person(g, s["id"])["know"]
    assert [k["how"] for k in know] == ["described in narration"]
    assert "you saw or heard it" not in CDX.render_person(CDX.person(g, s["id"]))


# ------------------------------------------------------------------------------------------------ (b) faction knowledge

def _commit(g, specs):
    """Canon events (kind, payload, parts, vis) committed as one engine turn with no scene text: the world, not narration."""
    st, t, turn = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples, events = [], []
    for kind, payload, parts, vis in specs:
        after, e = g._raw(st, kind, payload, t, t, turn, parts=parts, summary=kind, vis=vis)
        g._triples.append((st, after, e))
        st = after
        events.append(e)
    g.store.commit_turn(request_id=None, turn=turn, base_seq=g.state["seq"], events=events, scene_text="", segments=[],
                        scene_meta={"kind": "correction"}, usage=[], response={"kind": "command", "text": ""})
    g.memory.after_commit(g._triples)
    g.state = st


def _new_faction(g):
    """A faction made after the seed card (so no engine text ever named it), based at the inn."""
    inn = next(k for k, e in g.state["entities"].items() if e.get("kind") == "inn")
    fid = "FAC-000900"
    _commit(g, [("create_entity", {"entity": {"id": fid, "type": "faction", "name": "the Ashen Hand", "kind": "cult", "home_loc": inn,
                                              "goal": "to own the river tolls", "clock": {"size": 6, "filled": 0, "on_fill": "the tolls fall"}}},
                 (), "secret")])
    return fid, g.state["entities"][inn]["name"]


def _narrate(g, line, said='"Nice day."'):
    g.provider.script = lambda req: re.sub(r"(\[stop [^\]]+\][^\n]*)", r"\1 " + line, N.scripted_narrator(req), count=1)
    r = g.play(said)
    g.provider.script = N.scripted_narrator
    assert line.split(" and ")[0] in g.store.scene(r.turn)["text"]


def test_a_faction_named_only_in_narration_is_not_codex_knowledge_while_canon_has_faction_claims():
    g = game()
    g.play("talk to the stallholder")
    assert any("Company" in c["statement"] or "Guild" in c["statement"] for c in g.state["claims"].values())   # the seed's
    fid, home = _new_faction(g)                                # secrets name the town's factions: canon has faction claims
    _narrate(g, f"Everyone mutters about the Ashen Hand and its hall at {home}.")
    assert fid not in CDX.known_factions(g)
    f = CDX.faction(g, fid)
    assert f["first_heard_day"] is None and f["based"] is None
    assert CDX.faction_claims_exist(g.state)


def test_a_faction_the_pc_was_told_about_is_known_and_based_only_where_the_telling_put_it():
    g = game()
    fid, home = _new_faction(g)
    _narrate(g, f"Everyone mutters about the Ashen Hand and its hall at {home}.")
    _commit(g, [("claim", {"id": "CLM-990900", "statement": "the Ashen Hand has been buying up rope", "truth": "true",
                           "sensitivity": "local", "about": fid, "kind": "incident"}, (), "secret"),
                ("learn", {"entity": g.pc, "claim_id": "CLM-990900", "route": "rumor"}, [(g.pc, "actor")], "private")])
    assert fid in CDX.known_factions(g)
    f = CDX.faction(g, fid)
    assert f["first_heard_day"] is not None and f["based"] is None      # told of it, never told where it sits
    _commit(g, [("claim", {"id": "CLM-990901", "statement": f"the Ashen Hand meets at {home}", "truth": "true",
                           "sensitivity": "local", "about": fid, "kind": "incident"}, (), "secret"),
                ("learn", {"entity": g.pc, "claim_id": "CLM-990901", "route": "rumor"}, [(g.pc, "actor")], "private")])
    assert CDX.faction(g, fid)["based"] == home


def test_the_seed_cards_powers_stay_known_without_a_base_from_narration():
    """Engine text the player was shown (the seed card's powers in town) is evidence that they heard of a faction; it says
    nothing about where one is based."""
    g = game()
    facs = sorted(k for k, e in g.state["entities"].items() if e.get("type") == "faction")
    assert CDX.known_factions(g) == facs
    assert all(CDX.faction(g, f)["based"] is None and CDX.faction(g, f)["first_heard_day"] is not None for f in facs)


def test_the_scene_text_fallback_never_sets_based(monkeypatch):
    """A campaign with no faction claims at all (simulated) still hears of a faction by its name in a scene, read-only, but
    a scene naming the faction with its hall is never where it is based."""
    monkeypatch.setattr(CDX, "faction_claims_exist", lambda state: False, raising=False)
    g = game()
    fid, home = _new_faction(g)
    _narrate(g, f"Everyone mutters about the Ashen Hand and its hall at {home}.")
    assert fid in CDX.known_factions(g)
    f = CDX.faction(g, fid)
    assert f["first_heard_day"] is not None and f["based"] is None


# ------------------------------------------------------------------------------------------------ (c) narrator context

def test_the_previous_scenes_prose_is_labelled_style_not_evidence():
    g = game()
    seen = []

    def script(req):
        seen.append(req)
        return N.scripted_narrator(req)
    g.provider.script = script
    g.play("talk to the stallholder")
    g.play('"Nice day."')
    user = seen[-1].messages[-1]["content"]
    tail = re.search(r"<previous_scene_tail>(.*?)</previous_scene_tail>", user, re.S).group(1)
    assert tail.strip()
    head = user[:user.index("<previous_scene_tail>")]
    assert "earlier narration" in head and "not evidence" in head and "beats" in head
    assert N.TAIL_LABEL.strip() in head
