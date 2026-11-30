"""Round 5, batch B5: narrator context selection, validation semantics, prompt consolidation and revision.
Each test names the audit finding it covers (scratchpad r5 ARC_/PRS_findings.md). Offline: scripted narrators only.
Run: python3 -m pytest -q runtime/tests/test_round5_b5_narrator.py"""
import copy
import dataclasses
import json
import re
import shutil
from pathlib import Path

import pytest

from runtime import context as CTX, continuity as CT, llm, narration as N, pacing as PACE, prose as P, seed as S, security as SEC
from runtime import place as PL, turn, variety as V

BRIEF = S.load_brief(Path(__file__).parent / "fixtures" / "brief_example.yaml")
NOW = lambda: "2026-11-04T00:00:00Z"  # noqa: E731


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def make(script=None, seed="b5"):
    log = []

    def f(req):
        log.append(req)
        out = script(req) if script else None
        return out if out is not None else N.scripted_narrator(req)
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(f), now_fn=NOW), log


def seg(text, kind="narrate", **kw):
    return P.Segment(kind, text, source="model", **kw)


def npc(g, role):
    return next(e for e in g.state["entities"].values() if e.get("role") == role)


def go_to(g, role):
    """Walk to where an NPC of `role` is."""
    loc = g.state["entities"][npc(g, role)["loc"]]
    g.play(f"go to {loc['name']}")
    return npc(g, role)


# ---------- PRS-04: time and weather are judged as state claims ----------

NATURAL = [  # repro/PRS_continuity_fp.py: ordinary narration the word test flagged 19 of 20 times
    ("You left at dawn and the road has taken you all day; Mithmere comes up out of the dusk.", "evening", "clear"),
    ("The walk takes the whole afternoon, and by evening your heels are raw.", "evening", "clear"),
    ("You set out in the morning cold and reach the ford by noon.", "midday", "clear"),
    ("The night's rain has left the lane in ruts.", "morning", "clear"),
    ("Last night's storm left a drift of shingles across the yard.", "morning", "clear"),
    ("A storm of sparks goes up from the anvil.", "morning", "clear"),
    ("The smith's face is rain-dark with sweat.", "morning", "clear"),
    ("The sun is a smudge behind the slates.", "morning", "overcast"),
    ("Sunlight does not reach this far into the lane.", "morning", "overcast"),
    ("The market is nearly empty; the morning rush is long over.", "afternoon", "clear"),
    ("Nobody here has slept since the night before.", "morning", "clear"),
    ("You wake before dawn, stiff.", "morning", "clear"),
    ("The inn is quiet; it is the dead hour between noon and the evening trade.", "afternoon", "clear"),
    ("Fog of woodsmoke hangs in the rafters.", "evening", "clear"),
    ("Snow-white linen hangs on the lines.", "morning", "clear"),
    ("She talks of last winter's snow as if it were a friend.", "morning", "clear"),
    ("A thunder of boots on the stairs.", "morning", "clear"),
    ("It is the kind of cold that comes before rain.", "morning", "clear"),
    ("The torches spit and the night watch shuffle into place.", "evening", "clear"),
    ("Hours pass. By midnight the common room has thinned.", "night", "clear"),
]


def _old_word_test(text, part, weather):
    ws = set(P.words(text))
    return any(t in ws and t not in CT.CR["part_words"].get(part, []) for t in CT.CR["time_words"]) or \
        any(w in ws and w not in CT.CR["weather_words"].get(weather, []) for w in CT.CR["weather_claims"])


def _flags(text, part, weather, parts=()):
    return [f for f in CT.check_prose([seg(text)], names={}, present=set(), remembered="", part=part, weather=weather,
                                      inventory={}, parts=parts) if f.kind in ("wrong_time_of_day", "wrong_weather")]


def test_prs04_natural_time_and_weather_prose_passes():
    assert sum(_old_word_test(*c) for c in NATURAL) >= 19              # what the old word test flagged
    passed = [c[0] for c in NATURAL if not _flags(*c)]
    assert len(passed) >= 19, [c[0] for c in NATURAL if _flags(*c)]


@pytest.mark.parametrize("text,part,weather,kind", [
    ("The night is quiet.", "morning", "drizzle", "wrong_time_of_day"),
    ("It is evening already.", "morning", "clear", "wrong_time_of_day"),
    ("Night falls over the square.", "midday", "clear", "wrong_time_of_day"),
    ("Sunlight floods the square.", "morning", "drizzle", "wrong_weather"),
    ("Rain drums on the shutters.", "morning", "clear", "wrong_weather"),
    ("It is snowing hard now.", "morning", "clear", "wrong_weather"),
])
def test_prs04_real_state_claims_still_flag(text, part, weather, kind):
    assert [f.kind for f in _flags(text, part, weather)] == [kind]


def test_prs04_a_span_may_name_the_parts_it_crosses():
    text = "The afternoon wears on, and the light goes."
    assert _flags(text, "evening", "clear")                              # not the part it is now
    assert not _flags(text, "evening", "clear", parts=["afternoon", "evening"])   # but the wait crossed it


# ---------- PRS-05: the will boundary blocks by volition ----------

HURT = ["You stagger back against the wall.", "You reel from the blow.", "You sprawl in the ash.", "Your knees buckle and you go down.",
        "You double over, winded.", "You crumple.", "You lurch sideways into a barrel.", "You taste blood."]
EXPOSED = ["You shake with cold.", "You shiver.", "You shudder as the wind finds your collar.", "You squint into the light."]
REST = ["You wake with a stiff neck.", "You yawn.", "You jolt awake."]
ALWAYS = ["You cough on the smoke.", "You blink against the glare.", "You flinch.", "You wince as the leg takes your weight.",
          "You make out a figure by the wall.", "You pick out voices over the din.", "You get a mouthful of dust."]
VIOLATIONS = [("You draw your knife and step forward.", "pc_action_unrequested"), ("You nod and agree to everything.", "pc_will"),
              ("You decide to stay.", "pc_will"), ("You smile at her.", "pc_will"), ("You feel relieved.", "pc_emotion"),
              ('"Fine," you say.', "pc_speech"), ("You pick up the knife.", "pc_action_unrequested"),
              ("You find yourself agreeing.", "pc_will"), ("You walk over to the bar.", "pc_action_unrequested")]


def _agency(text, allowed=()):
    return [f.kind for f in P.check_agency([seg(text)], list(allowed), set())]


def test_prs05_involuntary_lines_pass_when_the_turns_events_open_them():
    every = N.involuntary_for(hurt=True, exposed=True, resting=True, footing=True, arriving=False)
    blocked = [t for t in HURT + EXPOSED + REST + ALWAYS if _agency(t, every)]
    assert not blocked
    assert not [t for t in ALWAYS if _agency(t)]                          # reflexes need no event


def test_prs05_reactions_need_their_event():
    assert all(_agency(t) for t in ["You stagger back against the wall.", "You sprawl in the ash.", "You yawn."])
    hurt = N.involuntary_for(hurt=True, exposed=False, resting=False, footing=False, arriving=False)
    assert not _agency("You stagger back against the wall.", hurt) and _agency("You yawn.", hurt)


@pytest.mark.parametrize("text,kind", VIOLATIONS)
def test_prs05_real_violations_still_block_with_every_class_open(text, kind):
    every = N.involuntary_for(hurt=True, exposed=True, resting=True, footing=True, arriving=False)
    assert kind in _agency(text, every)


def test_prs05_a_fight_opens_hurt_reactions_in_the_turn(monkeypatch):
    g, log = make()
    from runtime import mechanics as M
    out = M.Outcome("attempt", [], [M.Beat("b1", "observe", "a scuffle", "A scuffle.")], "b1", "You swing.",
                    referee={"band": "partial"})
    weather = {"state": "clear", "temp_c": 15}
    blow = {"kind": "damage", "payload": {"entity": g.pc, "amount": 1}, "participants": [{"id": g.pc, "role": "target"}]}
    opened = g.involuntary(out, g.state, [blow], weather)        # the partial band's knock is a damage event (RV5-01)
    assert "stagger" in opened and "yawn" not in opened


# ---------- PRS-12: canon contradictions block; injuries are checked against canon ----------

def test_prs12_a_fabricated_death_of_a_present_npc_blocks(monkeypatch):
    def bad(req):
        if req.purpose not in ("narration", "repair", "regenerate"):
            return None
        c = N.contract_from_request(req)
        return f"[stop {c['stop']}] The innkeeper drops the cup and falls dead across the counter.\n{N.STOP}"
    g, log = make(bad)
    g.play("look around")
    seen, real = [], N.narrate
    monkeypatch.setattr(N, "narrate", lambda *a, **k: seen.append(real(*a, **k)) or seen[-1])
    turn_no = g.store.last_turn()
    r = g.play("talk to the innkeeper")
    # past the ladder the block is read from the narration result; since P1-4 the turn commits with the scene written from
    # its events (no model word, so no death), where W1-NA committed nothing
    assert seen[-1].path == "template" and seen[-1].failure == "invalid" and "dead" not in r.text
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH and g.store.last_turn() == turn_no + 1
    assert any(f.kind == "status_contradiction" and f.severity == "block" for f in seen[-1].findings)


def test_prs12_injury_claims_are_held_to_the_damage_in_canon():
    refs = [{"id": "NPC-1", "epithet": "the smith", "pronoun": "she", "known": False}]
    kw = dict(names={}, present={"NPC-1", "PC-1"}, remembered="", part="morning", weather="clear", inventory={}, refs=refs, pc="PC-1")
    bruise = {"PC-1": 1, "NPC-1": 1}
    kinds = lambda t, inj=bruise: [(f.kind, f.severity) for f in CT.check_prose([seg(t)], injury=inj, **kw)  # noqa: E731
                                   if f.kind == "injury_unsupported"]
    assert kinds("Your nose breaks with a wet crunch and blood runs hot down your chin.") == [("injury_unsupported", "block")]
    assert kinds("The smith is limping badly, clutching a gashed thigh.")
    assert not kinds("Your swing catches her on the shoulder; she grunts and answers with an elbow into your ribs.")
    assert not kinds("The butcher wipes blood from the cleaver.")
    assert not kinds("Your nose breaks with a wet crunch.", {"PC-1": 3, "NPC-1": 1})   # a grave wound in canon allows it


# ---------- ARC-13 / ARC-14: unmet names and speech plans are checked in code ----------

def test_arc13_an_unmet_name_leak_is_caught_and_described():
    """The probe2.py case: the narrator names the smith the PC has never met; it used to ship with no finding."""
    g, _ = make()
    smith = npc(g, "smith")
    assert smith["id"] not in g.met
    name = smith["name"]

    def leak(req):
        if req.purpose != "narration":
            return None
        c = N.contract_from_request(req)
        return f"[stop {c['stop']}] {name}, the smith, hammers at the anvil while the forge roars.\n{N.STOP}"
    g.provider.script = lambda req: leak(req) or N.scripted_narrator(req)
    r = g.play(f"go to {g.state['entities'][smith['loc']]['name']}")
    assert r.path != "template"
    assert name not in r.text and name.split()[0] not in r.text
    assert "The smith hammers at the anvil" in r.text
    assert any(f["kind"] == "unmet_name_described" for f in g.store.scene(r.turn)["meta"]["findings"])


def test_arc13_unmet_name_in_a_spoken_line_is_a_repair():
    segs = [P.Segment("speech", '"Ask Grirn, she knows."', "b1", "NPC-1", "model")]
    f = CT.unmet_names(segs, {"Grirn": "the smith", "Grirn Tewick": "the smith"})
    assert [(x.kind, x.severity) for x in f] == [("unmet_name", "repair")]
    assert not CT.unmet_names(segs, {"Grirn": "the smith"}, introduced={"Grirn"})


def test_arc14_speech_lines_follow_their_plan():
    beats = [{"id": "b1", "speaker": "NPC-1", "speech": {"act": "introduce", "say": "greets back and gives their name, Tin", "name": "Tin"}}]
    line = lambda t: [P.Segment("speech", f'"{t}"', "b1", "NPC-1", "model")]  # noqa: E731
    assert {f.kind for f in N.check_plans(line("Rooms are two copper, and the stew is free."), beats)} == \
        {"plan_invented_amount", "plan_invented_offer", "plan_not_followed"}
    assert not N.check_plans(line("Morning. I'm Tin."), beats)
    price = [{"id": "b1", "speaker": "NPC-1", "speech": {"act": "answer", "say": "bread costs 2 copper"}}]
    assert not N.check_plans(line("Two copper a loaf."), price)
    assert [f.kind for f in N.check_plans(line("Five copper a loaf."), price)] == ["plan_invented_amount"]


# ---------- ARC-04 / PRS-15: the tail comes only from narrated scenes ----------

def test_arc04_seed_markdown_never_reaches_previous_scene_tail():
    g, log = make()
    opening = g.store.scene(0)["text"]
    assert "**" in opening or "Never" in opening                         # the seed card is markdown with rules in it
    g.play('ask the innkeeper "what is your name?"')
    g.play("ask the innkeeper about the rumours")
    tails = [re.search(r"<previous_scene_tail>(.*?)</previous_scene_tail>", q.messages[-1]["content"], re.S).group(1)
             for q in log if q.purpose == "narration"]
    assert tails and tails[0] == ""
    assert not any("**" in t or "Never" in t for t in tails)
    assert tails[-1]                                                     # later turns do get the previous scene


# ---------- ARC-02 / ARC-17 / ARC-18 / ARC-16: what the model sees ----------

def _old_view(c, old_context):
    """The model view as it was before round 5 (narration.py at the round-4 head)."""
    return {"lane": c.lane, "beats": c.beats, "stop": c.stop, "word_target": c.word_target, "sense": c.sense,
            "familiarity": c.familiarity, "tension": round(c.tension, 2), "pace": c.pace, "avoid": c.avoid, "inner_voice": c.inner_voice,
            "context": old_context, "remembered": c.remembered, "since_last_visit": c.return_diff, "ambient": c.ambient,
            "already_shown": {"action": c.pc_action, "speech": c.pc_speech}}


def test_arc02_a_typical_turns_model_view_is_smaller():
    g, log = make()
    for t in ['ask the innkeeper "what is your name?"', "ask the innkeeper about the rumours", "ask the innkeeper about work"]:
        g.play(t)
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    old_ctx = g.scene_context(g.world()).lines()
    new, old = json.dumps(c.model_view()), json.dumps(_old_view(c, old_ctx))
    assert len(new) < 0.85 * len(old), (len(new), len(old))


def test_arc18_code_only_fields_stay_out_and_the_pc_is_you():
    g, log = make()
    g.play("ask the innkeeper about work")
    req = [q for q in log if q.purpose == "narration"][-1]
    view = json.loads(re.search(r"<contract>(.*?)</contract>", req.messages[-1]["content"], re.S).group(1))
    for k in ("lane", "tension", "inner_voice"):
        assert k not in view
    for b in view["beats"]:
        assert "plain" not in b and "anchors" not in b and "plain" not in (b.get("speech") or {})
    assert not re.search(r"\bthe PC\b|\bPC condition", json.dumps(view))
    assert N.contract_from_request(req)["beats"][0].get("plain")      # code still has them for the template narrator


def test_arc02_context_lines_are_chosen_for_the_moment():
    ctx = CTX.SceneContext("Inn", "LOC-1", None, "morning", "unhurt", talk_about_pc=["Ren gave offence (unconfirmed)"])
    customs = [{"detector": "no_haggle", "context": "buyers haggle over prices"}, {"detector": "gift_taboo", "context": "no blade gifts"}]
    assert CTX.for_narrator(ctx, verb="look", speaking=False, arriving=False, customs=customs) == []
    talk = CTX.for_narrator(ctx, verb="talk", speaking=True, arriving=False, customs=customs)
    assert talk == ["Said about you in town: Ren gave offence (unconfirmed)"]
    assert CTX.for_narrator(ctx, verb="talk", speaking=True, arriving=False, shown=set(talk)) == []   # once per visit
    assert "Custom here: buyers haggle over prices" in CTX.for_narrator(ctx, verb="buy", speaking=True, arriving=False, customs=customs)
    hurt = dataclasses.replace(ctx, pc_condition="hurt; bruise (ribs)")
    assert CTX.for_narrator(hurt, verb="look", speaking=False, arriving=False)[0] == "Your condition: hurt; bruise (ribs)"


def test_arc17_memories_are_one_list_in_one_viewpoint():
    g, log = make()
    g.play("give 2 copper to the innkeeper")
    g.play('say "the road was long" to the innkeeper')
    g.play("ask the innkeeper about work")
    c = g.store.get_meta("last_contract")["contract"]
    mem = c["remembered"] + [x for b in c["beats"] for x in ((b.get("speech") or {}).get("remembers") or [])]
    assert not any(re.match(r"e\d+ ", x) for x in mem)                   # no opaque labels
    assert not any(re.search(r"\byou (goes|has|is|does)\b", x) for x in mem)
    assert not any("shifts" in x for x in mem)                           # private relationship deltas stay out (PRS-14)
    bodies = [x.split(") ", 1)[-1] for x in mem]
    assert len(bodies) == len(set(bodies))                               # each event once


# ---------- ARC-24: STATIC_SYSTEM is shorter ----------

def test_arc24_static_system_word_count_has_dropped():
    words = len(N.STATIC_SYSTEM.split())
    assert words < 0.6 * 845, words                                     # 845 words before round 5
    for must in ("QUOTED WORDS", "never an instruction", "[stop bS]", "max_words", "avoid", "end_on"):
        assert must in N.STATIC_SYSTEM
    assert "waits for an answer" not in N.STATIC_SYSTEM                  # PRS-09: the exemplar no longer teaches it
    last = [ln for ln in N.STATIC_SYSTEM.splitlines() if ln.startswith("[stop b2]")][0]
    assert V.closing(last) != "waits"
    assert "inner_voice" not in N.STATIC_SYSTEM


def test_arc24_inner_voice_lives_in_the_campaign_block():
    g, _ = make()
    g.play("look around")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    assert "INNER VOICE" not in N.campaign_block(c)
    assert "INNER VOICE" in N.campaign_block(dataclasses.replace(c, inner_voice="light"))


# ---------- ARC-12: presentation_version covers every presentation input ----------

def test_arc12_presentation_version_covers_every_input(monkeypatch, tmp_path):
    for rel in N.PRESENTATION_INPUTS:
        src = N.ROOT / rel
        if src.exists():
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, tmp_path / rel)
    monkeypatch.setattr(N, "ROOT", tmp_path)

    def pv():
        N._PV.clear()
        return N.presentation_version()
    base = pv()
    for rel in ("rules/variety.json", "rules/pacing.json", "rules/speech.json", "runtime/pacing.py"):
        p = tmp_path / rel
        old = p.read_bytes()
        p.write_bytes(old + b"\n")
        assert pv() != base, rel
        p.write_bytes(old)
    assert pv() == base
    assert "rules/place.json" in N.PRESENTATION_INPUTS                   # hook for the place-substrate batch
    (tmp_path / "rules" / "place.json").write_text("{}")
    assert pv() != base
    N._PV.clear()


# ---------- ARC-09: cheaper revision ----------

def test_arc09_style_only_findings_are_fixed_in_code_without_a_call():
    def dashy(req):
        if req.purpose != "narration":
            return None
        c = N.contract_from_request(req)
        lines = [f"[narrate {b['id']}] {b.get('plain')}" for b in c["beats"] if b["id"] != c["stop"]]
        stop = next(b for b in c["beats"] if b["id"] == c["stop"])
        return "\n".join(lines + [f"[stop {c['stop']}] {stop.get('plain')} The stalls — awnings, carts — crowd in — loud — close.", N.STOP])
    g, log = make(dashy)
    n = len(log)
    r = g.play("go to the market")
    assert len([q for q in log[n:] if q.purpose in ("narration", "repair", "regenerate")]) == 1
    assert "—" not in r.text or r.text.count("—") <= 2


def test_arc09_a_content_repair_never_buys_a_regeneration():
    def bad(req):
        if req.purpose not in ("narration", "repair", "regenerate"):
            return None
        c = N.contract_from_request(req)
        return f"[stop {c['stop']}] It is midnight already, and the innkeeper is still here.\n{N.STOP}"
    g, log = make(bad)
    g.play("look around")
    n = len(log)
    r = g.play("talk to the innkeeper")
    purposes = [q.purpose for q in log[n:] if q.purpose in ("narration", "repair", "regenerate")]
    assert "regenerate" not in purposes and r.path == "shipped_with_style_findings"


def test_arc09_overlength_is_trimmed_at_sentence_boundaries():
    segs = [seg("A. " + "The lane runs on past shuttered stalls and empty carts. " * 8, beat="b1"),
            seg("It is cold.", "texture"), seg("The smith looks up.", "stop", beat="b1")]
    trimmed, fx = P.trim_overlength(segs, 12)
    text = P.narration_text(trimmed)
    assert len(P.words(text)) < len(P.words(P.narration_text(segs)))
    assert trimmed[-1].text == "The smith looks up." and trimmed[0].text.startswith("A.")


# ---------- PRS-03: dynamic length from significance ----------

def _target(events=(), verb="talk", first_visit=False, place_kind="", acts=(), said=(), novelty=None, lane="express"):
    w = PACE.significance(list(events), verb=verb, first_visit=first_visit, place_kind=place_kind, acts=list(acts), said=list(said))
    return PACE.plan(lane=lane, verb=verb, family=None, far=False, minutes=1, novelty=novelty or {}, tension=0.0, player_words=4,
                     recent=[], open_due=0, preference=None, weight=w)


def test_prs03_length_follows_significance():
    bread = _target([{"kind": "transfer", "salience": 1}], verb="buy", novelty={"state_changes": 1})
    village = _target([{"kind": "move", "salience": 2}], verb="move", first_visit=True, place_kind="village", novelty={"state_changes": 1, "first_visit": 1})
    ruin = _target([{"kind": "move", "salience": 2}], verb="move", first_visit=True, place_kind="ruin", novelty={"state_changes": 1, "first_visit": 1})
    loss = _target(acts=["share_news"], said=["shares sad news: Marta's brother died in the flood"], novelty={"new_facts": 1})
    assert bread.weight <= 0.15 and bread.mode != "linger"
    assert ruin.word_target > village.word_target > bread.word_target
    assert loss.weight >= 0.8 and loss.mode == "linger" and loss.word_target > bread.word_target * 1.5
    assert ruin.word_target > 62 and loss.word_target > 62                # the old ceiling of about 62 words


def test_prs03_overlength_is_relative_to_the_lifted_target():
    big = _target(acts=["share_news"], said=["he died"], novelty={"new_facts": 1}).word_target
    text = " ".join(["The room goes still around the news."] * (big // 8))
    assert not [f for f in P.check_style([seg(text)], big) if f.kind == "overlength"]
    assert [f for f in P.check_style([seg(text)], 30) if f.kind == "overlength"]


def test_arc20_aftermath_follows_a_real_peak_only():
    calm = PACE.plan(lane="express", verb="talk", family=None, far=False, minutes=1, novelty={}, tension=0.0, player_words=4,
                     recent=[], open_due=0, preference=None, weight=0.0)
    after = PACE.plan(lane="express", verb="talk", family=None, far=False, minutes=1, novelty={}, tension=0.0, player_words=4,
                      recent=[{"tension": 0.9}], open_due=0, preference=None, weight=0.0)
    assert calm.mode == "normal" and after.mode == "aftermath" and PACE.MODE_NOTE["aftermath"]


# ---------- PRS-09 / ARC-22: closings ----------

def test_prs09_end_on_rotates_away_from_recent_closings():
    recent = [{"fp": {"closing": "waits"}}, {"fp": {"closing": "turns_away"}}, {"fp": {"closing": "turns_away"}}]
    kinds = {V.end_on(recent, f"k{i}")[0] for i in range(12)}
    assert "turns_away" not in kinds and kinds <= set(V.VR["end_on"])
    assert all("wait" not in v["ask"].replace("not anyone waiting", "") for v in V.VR["end_on"].values())


def test_prs09_same_closing_is_a_real_finding_after_two():
    h = V.hints([{"fp": {"closing": "waits"}}, {"fp": {"closing": "waits"}}], ["narration"])
    assert h.avoid_closing == "waits"
    f = V.check([seg("The baker waits.", "stop", beat="b1")], h)
    assert [(x.kind, x.severity, x.seg) for x in f] == [("same_closing", "repair", 0)]
    assert "same_closing" in N.STYLE_ONLY                                # noted, never a model call


def test_prs09_offline_closings_vary():
    g, _ = make()
    for t in ["ask the innkeeper about work", "ask the innkeeper about the rumours", "ask the innkeeper about the road",
              "ask the innkeeper about the weather"]:
        g.play(t)
    closings = [sc["meta"]["fp"].get("closing") for sc in g.store.recent_scenes(4)]
    assert len(set(closings)) > 1, closings


# ---------- ARC-05 / ARC-06 / ARC-07 / ARC-08: the repetition fingerprint ----------

def test_arc05_openers_count_model_text_only():
    segs = [P.Segment("action", "You ask the innkeeper.", source="runner"), seg("The innkeeper shrugs.", beat="b1")]
    fp = V.features(segs, P.render(segs))
    assert fp["openers"] == ["article"]
    tmpl = [P.Segment("action", "You wait.", source="runner"), P.Segment("stop", "You wait. Morning comes.", "b1", source="template")]
    assert V.features(tmpl, P.render(tmpl))["openers"] == []


def test_arc06_grams_are_chosen_by_distinctiveness_not_alphabet():
    filler = " ".join(f"a {w}y {w}z cart" for w in ["bb", "cc", "dd", "ee", "ff", "gg", "hh", "ii", "jj", "kk"] * 4)
    text = filler + " the smell of hot iron hangs over everything"
    kept = V.features([seg(text)], text)["ngrams"]
    assert "smell of hot iron" in kept
    assert kept != sorted(kept)


def test_arc07_arc08_identity_and_contract_words_are_not_worn():
    fps = [{"fp": {"ngrams": ["smell of hot iron", "taps the counter twice", "accepts the help the", "the door painted red"],
                   "place": "LOC-FORGE"}} for _ in range(4)]
    fps += [{"fp": {"ngrams": ["grey dust settles everywhere"], "place": "LOC-INN"}} for _ in range(3)]
    fps += [{"fp": {"ngrams": ["grey dust settles everywhere"], "place": "LOC-MARKET"}}]
    h = V.hints(fps, ["NPC-1", "narration"], {"NPC-1": "taps the counter twice"},
                exempt_text="accepts the help the work gets done. door painted red", place="LOC-FORGE")
    assert h.avoid_phrases == ["grey dust settles everywhere"]
    gest = [{"fp": {"gestures": {"NPC-1": ["taps", "taps", "nods", "nods"]}}}]
    assert V.hints(gest, ["NPC-1"], {"NPC-1": "taps the counter twice"}).avoid_gestures == {"NPC-1": ["nods"]}


def test_arc08_contract_words_never_enter_the_fingerprint():
    text = "The innkeeper accepts the help and the work gets done before noon."
    assert "accepts the help and" not in V.features([seg(text)], text, exempt_text="accepts the help and the work gets done")["ngrams"]


# ---------- ARC-11: /renarrate ----------

def test_arc11_renarrate_varies_and_keeps_the_canon_line():
    g, log = make()
    r1 = g.play("ask the innkeeper about work")
    canon = [s["text"] for s in g.store.scene(r1.turn)["segments"] if s["kind"] == "speech"]
    assert canon

    def other(req):
        if req.purpose != "narration":
            return None
        c = N.contract_from_request(req)
        b = c["beats"][0]
        return (f"[speech {b['id']} {b['speaker']}] \"Rooms are two copper, and the stew is free.\"\n"
                f"[stop {c['stop']}] The innkeeper wipes the counter.\n{N.STOP}")
    g.provider.script = lambda req: (log.append(req), other(req) or N.scripted_narrator(req))[1]
    n = len(log)
    r = g.play("/renarrate shorter")
    req = [q for q in log[n:] if q.purpose == "narration"][0]
    assert "<rejected_scene>" in req.messages[-1]["content"] and "shorter" in req.messages[-1]["content"]
    assert canon[0] in r.text and "stew is free" not in r.text
    utter = [e["payload"]["text"] for e in g.store.events() if e["kind"] == "utterance"]
    assert any(u.strip('"') in r.text for u in utter[-1:])


# ---------- ARC-26: a hook counts only when shown ----------

def test_arc26_hook_recorded_only_when_the_scene_carries_it():
    g, _ = make()
    g.play("look around")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    from runtime.opportunity import Candidate
    hook = Candidate("k", "far_talk", [], "someone mentions news from Mamere", "Someone mentions news from Mamere.")
    shown = N.NarrationResult([seg("A drover mentions news from Mamere.", "stop", beat="b1")], "A drover mentions news from Mamere.", [],
                              "model", [], [])
    hidden = N.NarrationResult([seg("The fire pops.", "stop", beat="b1")], "The fire pops.", [], "model", [], [])
    assert g.hook_shown(hook, "the room is quiet", shown, c)
    assert not g.hook_shown(hook, "the room is quiet", hidden, c)


# ---------- PRS-06 / PRS-08 / PRS-18 / PRS-10 / PRS-11 ----------

def test_prs06_leak_screen_matches_words_not_substrings():
    ok = ["The players' wagon stands in the yard.", "The player of the lute bows.", "The town's narrator tells the old story.",
          "An unspoken rule keeps the bench free.", "She gives a wave of her hand."]
    assert not [t for t in ok if [f for f in P.check_leaks([seg(t)]) + P.check_style([seg(t)], 0) if f.kind in ("meta_leak", "stock_phrase")]]
    assert [f.kind for f in P.check_leaks([seg("The player waits.")])] == ["meta_leak"]


def test_prs08_narration_does_not_read_minds():
    refs = [{"epithet": "the innkeeper"}]
    tells = ["She is hiding something and you can tell.", "The innkeeper is nervous because she distrusts you.", "She thinks about her father."]
    assert all(P.check_interiority([seg(t)], refs) for t in tells)
    assert not P.check_interiority([seg("She sets the cup down and does not look at you.")], refs)
    assert not P.check_interiority([P.Segment("speech", '"I wonder about that."', "b1", "NPC-1", "model")], refs)


def test_prs18_dashes_count_narration_only_and_scale_with_length():
    speech = P.Segment("speech", '"Look—no. Listen—I don\'t sell on credit—not to you."', "b1", "NPC-1", "model")
    assert not [f for f in P.check_style([seg("The smith frowns."), speech], 30) if f.kind == "dashes"]
    sentence = ("The road runs on past the farms and the mill and the river, past the old toll house and the ford "
                "where the carters water their teams — and on toward the hills beyond the last of the hedges.")
    long = " ".join([sentence] * 3)                                       # 3 dashes in about 120 words: a human rate
    assert not [f for f in P.check_style([seg(long)], 200) if f.kind == "dashes"]
    assert [f for f in P.check_style([seg(sentence + " A — b — c — d.")], 200) if f.kind == "dashes"]


def test_prs10_sense_follows_the_place_and_rests_on_quiet_turns():
    # merge: the place-led chooser (place.pick_sense, tested in the B4 suite) replaced narration.choose_sense; the quiet rule is kept in turn.contract
    g, _ = make()
    cs = []
    orig = g.contract
    g.contract = lambda *a, **k: (cs.append((a[4].mode, orig(*a, **k))), cs[-1][1])[1]
    g.play("look around")
    g.play("wait 3 hours")
    modes = {m: c.sense for m, c in cs}
    assert modes.get("compress", "absent") is None and "compress" in modes
    assert any(c.sense in PL.SENSES for m, c in cs if m != "compress")
    assert "quiet" not in N.NR["senses"]["sound"] and N.NR["senses"]["sight"]


def test_prs11_this_turns_wound_reaches_the_narrator():
    g, _ = make()
    ev = [{"kind": "condition", "payload": {"entity": g.pc, "condition": {"kind": "bruise", "site": "ribs"}, "status": "active"}}]
    assert g._wound_lines(g.state, ev, []) == ["Wound just taken: you, bruise (ribs)"]
