"""Phase 31 (Codex) acceptance tests: the PC's own encyclopedia, dependants made real, the Ash scenario."""
from runtime import codex as CDX, llm, narration as N, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def with_detail(extra):
    def script(req):
        return N.scripted_narrator(req).replace(N.STOP, extra + "\n" + N.STOP)
    return script


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def game(seed="p2"):                                         # the phase 2 seed: the stallholder introduces themself
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def canon_detail(g, owner_id, line, how=None):
    """A detail line canon holds (as a campaign older than AG-2b recorded it, or a world event), committed as one turn; with `how`
    (rules codex.kin.establish) the dependant it names is established too. AG-2b: a narrator's mention alone makes neither."""
    from runtime import project
    seq, t = g.state["seq"] + 1, g.state["clock"]
    key, _, value = line.partition(": ")
    e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": g.store.last_turn() + 1, "t_start": t, "t_end": t, "kind": "author",
         "participants": [], "changes": [], "visibility": "public", **project.stamp(), "recorded_at": NOW(), "summary": f"detail: {key}",
         "salience": 0, "payload": {"entity": owner_id, "section": "details", "patch": line}}
    g._triples = []
    staged = project.apply(g.state, e)
    g._triples.append((g.state, staged, e))
    events = [e]
    if how:
        staged, events = g.promote_dependant(staged, events, owner_id, key, value, e["turn"], e, how)
    g.store.commit_turn(request_id=None, turn=e["turn"], base_seq=g.state["seq"], events=events, scene_text="", segments=[],
                        scene_meta={"kind": "correction"}, usage=[], response={"kind": "command", "text": ""})
    g.memory.after_commit(g._triples)
    g.state = staged


def establish_pet(g, s):
    canon_detail(g, s["id"], "pet: a black cat named Ash", "world")


def meet_and_hear_of_ash(g):
    s = stall(g)
    g.play("talk to the stallholder")
    g.play('"Hello there."')
    g.play('"Nice day."')
    establish_pet(g, s)          # AG-2b: was a narrated `[detail] pet=...`; narration no longer makes a being, canon does
    return s


def test_a_mentioned_pet_becomes_a_being_its_owner_loves():
    # AG-2b (owner 2026-11-05): a narrator's mention makes no being and no bond; a pet canon establishes is one its owner loves
    g = game()
    s = stall(g)
    g.play("talk to the stallholder")
    g.play('"Hello there."')
    g.provider.script = with_detail(f"[detail {s['id']}] pet=a black cat named Ash")
    g.play('"Nice day."')
    g.provider.script = N.scripted_narrator
    assert not any(e.get("type") == "creature" for e in g.state["entities"].values())
    establish_pet(g, s)
    ash = next(e for e in g.state["entities"].values() if e.get("type") == "creature")
    assert ash["name"] == "Ash" and ash["species"] == "cat" and ash["kin_of"] == s["id"] and ash["status"] == "alive"
    assert g.state["relationships"][f"{s['id']}|{ash['id']}"]["affection"] > 0
    text = g.play(f"/who {s['short']}").text
    assert "black cat named Ash" in text and "day" in text and "Last seen" in text or "Here now" in text


def test_the_ash_scenario(monkeypatch):
    g = game()
    s = meet_and_hear_of_ash(g)
    ash = next(e for e in g.state["entities"].values() if e.get("type") == "creature")
    g.play("go to the inn")
    monkeypatch.setitem(CDX.CX, "creature_daily_mortality", 1.0)
    g.play("wait 2 days")                                  # Ash dies while the PC is away
    monkeypatch.setitem(CDX.CX, "creature_daily_mortality", 0.0)
    assert g.state["entities"][ash["id"]]["status"] == "dead"
    who = g.play(f"/who {s['short']}").text
    assert "dead" not in who and "Ash" in who                # the PC does not know yet
    holds = lambda h: [b for b in g.state["beliefs"] if b["holder_id"] == h and g.state["claims"][b["claim_id"]].get("kind") == "loss"]  # noqa: E731
    assert holds(s["id"]) and not holds(g.pc)                # Elara knows; the PC does not
    g.play("go to the market")
    g.play("talk to the stallholder")
    g.play('"Hello again."')                                 # she shares the news
    assert holds(g.pc) and holds(g.pc)[0]["source_kind"].startswith("told_by")
    who = g.play(f"/who {s['short']}").text
    assert "died" in who and f"told by {s['short']}" in who and "black cat named Ash" in who   # history kept
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_the_codex_never_shows_what_the_pc_has_not_perceived():
    g = game()
    s = stall(g)
    stranger = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["loc"] != g.state["entities"][g.pc]["loc"])
    assert stranger["id"] not in CDX.known_people(g)
    assert "nobody" in g.play(f"/who {stranger['name']}").text
    entry = CDX.person(g, s["id"])
    assert entry["name"] == "the stallholder" and not entry["known_name"]   # not yet introduced
    for c in g.state.get("claims", {}).values():             # secrets about them stay out
        if c.get("about") == s["id"]:
            assert c["statement"] not in CDX.render_person(entry)


def test_kin_mentioned_elsewhere_are_placed_with_their_owner_and_can_be_met():   # round 4: never in another town
    g = game()
    s = stall(g)
    far = next(x for x in g.region["settlements"] if x["kind"] != "city")
    g.play("talk to the stallholder")
    g.provider.script = with_detail(f"[detail {s['id']}] brother=Tam, in {far['name']}")
    g.play('"Nice day."')
    assert not any(e.get("relation") == "brother" for e in g.state["entities"].values())      # D10b: a mention alone makes no person
    # AG-2b: the narrated line is not canon either; a line canon holds (an older campaign's) is what asking establishes
    canon_detail(g, s["id"], f"brother: Tam, in {far['name']}")
    g.provider.script = N.scripted_narrator
    g.play('"Tell me about your brother."')                                                  # asked about: now established
    tam = next(e for e in g.state["entities"].values() if e.get("relation") == "brother")
    assert tam["name"] == "Tam" and tam["loc"] == s["home_loc"] != far["id"] and tam["type"] == "npc" and tam["pronoun"] == "he"


def test_places_and_index_are_free_and_reflect_visits():
    g = game()
    g.play("go to the inn")
    turns = g.store.last_turn()
    idx = g.play("/codex").text
    assert "Places:" in idx and turns == g.store.last_turn()
    inn = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    place = g.play(f"/place {g.state['entities'][inn['home_loc']]['name']}").text
    assert "Last there: day" in place


def _play_a_while(g):
    for line in ["talk to the stallholder", '"Hello there."', "look around", "wait an hour", "go to the inn", "look around"] * 3:
        g.play(line)


def test_threads_show_your_own_aims_and_only_hints_of_others():
    g = game()
    _play_a_while(g)
    known = CDX.known_threads(g)
    own = [t for t in known if g.pc in g.state["entities"][t]["participants"]]
    assert own and "What you want" in g.play(f"/codex {CDX.thread(g, own[0])['title']}").text
    for tid, e in g.state["entities"].items():
        if e.get("type") != "thread" or g.pc in e.get("participants", []):
            continue
        text = CDX.render_thread(CDX.thread(g, tid))
        assert (e.get("stakes") or "\x00") not in text and str(e.get("deadline_t", "-")) not in text
        if tid not in known:
            assert "nothing" in g.play(f"/codex {e['name']}").text or e["name"].startswith("Word from")


def test_factions_show_what_was_heard_never_their_true_aims():
    import copy
    g = game()
    _play_a_while(g)
    for fid in CDX.known_factions(g):
        f = g.state["entities"][fid]
        text = CDX.render_faction(CDX.faction(g, fid))
        assert f["goal"] not in text and f["clock"]["on_fill"] not in text
    fid = next(k for k, e in g.state["entities"].items() if e.get("type") == "faction")
    st = copy.deepcopy(g.state)                              # a rumor about the faction reaches the PC
    t = st["clock"]
    st, _ = g._raw(st, "claim", {"id": "CLM-990001", "statement": "the guild is buying up iron", "truth": "true",
                                 "sensitivity": "local", "about": fid, "kind": "incident"}, t, t, 99, summary="talk")
    st, _ = g._raw(st, "learn", {"entity": g.pc, "claim_id": "CLM-990001", "route": "rumor"}, t, t, 99, parts=[(g.pc, "actor")])
    g.state = st
    assert fid in CDX.known_factions(g)
    text = CDX.render_faction(CDX.faction(g, fid))
    assert "buying up iron" in text and "unconfirmed" in text and "heard as talk" in text
    assert "Factions:" in g.play("/codex").text and "Stories:" in g.play("/codex").text


def test_paraphrased_faction_names_are_recognised_without_false_hits():
    g = game()
    st = g.state
    company = next(k for k, e in st["entities"].items() if e.get("type") == "faction" and e["name"].endswith("Company"))
    guild = next(k for k, e in st["entities"].items() if e.get("type") == "faction" and e["name"].endswith("Guild"))
    pc, pg = CDX.faction_matcher(st, company), CDX.faction_matcher(st, guild)
    for text in ("the River Company", "the barge company", "The Company raised its tolls", "the river traders"):
        assert pc.search(text), text
    for text in ("the Smiths’ Guild", "smith's guild", "the Guild", "the smiths guild hall"):
        assert pg.search(CDX._norm(text)), text
    for text in ("she wanted company", "keep company with fools", "a company of players"):
        assert not pc.search(text), text
    assert not pg.search("the guildless smith")


def test_a_faction_heard_only_by_paraphrase_enters_the_codex(monkeypatch):
    """The scene-text scan, now only the read-only fallback for a campaign with no faction claims (P1-1b): simulated here."""
    monkeypatch.setattr(CDX, "faction_claims_exist", lambda state: False)
    g = game()
    company = next(k for k, e in g.state["entities"].items() if e.get("type") == "faction" and e["name"].endswith("Company"))
    with g.store.tx() as db:                                 # pretend no earlier scene named it
        g.store.set_meta("codex_mentions", {"upto": g.store.last_turn(), "first": {}}, db)
    assert company not in CDX.known_factions(g)
    import re
    g.play("talk to the stallholder")
    g.provider.script = lambda req: re.sub(r"(\[stop [^\]]+\][^\n]*)", r"\1 Everyone grumbles about the barge company.",
                                           N.scripted_narrator(req), count=1)
    g.play('"Nice day."')
    g.provider.script = N.scripted_narrator
    assert "barge company" in g.store.recent_scenes(1)[-1]["text"]
    assert company in CDX.known_factions(g)
    assert CDX.faction(g, company)["first_heard_day"] is not None
