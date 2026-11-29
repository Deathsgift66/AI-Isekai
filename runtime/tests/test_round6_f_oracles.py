"""Round 6 F: independent-oracle siblings for Round 5 tests whose expected value came from the code under test (CRED Audit 03).

Each test here takes its expectation from (a) the committed event log, replayed through the projector, or (b) a rule file read as JSON, or
(c) a value computed in the test. None calls the function it checks to learn the answer. The originals in test_round5_b2/b3/b4/b5 are left
alone (parallel batches edit those files); these are siblings, named after the audit row they replace.

  row 1, 4  b3 gifts / "do you remember me"      -> test_gifts_oracle_*
  row 2     b3 five-year absence                  -> test_absence_oracle_*
  row 3     b3 reputation decay                   -> test_reputation_decay_oracle_*
  row 5     b2 news questions                     -> test_news_oracle_*
  row 6     b2 grief for a third party            -> test_grief_oracle_*
  row 7     b2 speech inputs differ across NPCs   -> test_voice_oracle_*
  row 8     b2 loop breaker threshold             -> test_loop_rule_oracle_*
  row 9     b4 today_line weekday                 -> test_weekday_oracle_*
  row 10    b4 catalogue lint                     -> test_catalogue_heldout_*
  row 12    b5 natural time/weather prose         -> test_heldout_prose_*
  row 13    b5 smaller model view                 -> test_view_retains_*
Rows 11, 14, 15 are invariants or budgets (determinism, template rotation, a word count) and are not quality evidence: nothing to add.
Row 16 is test_round5_eval_tools.py (rewritten in place), row 17 is test_round6_f_gaming.py.
"""
from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import pytest

from benchmarks.narration_eval import fixtures as FX
from runtime import affect as AFF, calendar as cal, consequence as CQ, continuity as CT, cost as COST, llm, narration as N, place as PL
from runtime import portrait as POR, project, prose as P, recall as RCL, region as R, relationships as REL, security as SEC, seed as S, speech as SP, turn

ROOT = Path(__file__).resolve().parents[2]
RULES = lambda name: json.loads((ROOT / "rules" / f"{name}.json").read_text())      # noqa: E731
BRIEF = S.load_brief(ROOT / "runtime" / "tests" / "fixtures" / "brief_example.yaml")
NOW = lambda: "2026-11-04T00:00:00Z"                                                 # noqa: E731


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def mk(seed):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def innkeeper(g):
    return next(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e["role"] == "innkeeper")


def stage_by_rules(ax: dict) -> str:
    """rules/relationships.json read by hand: the first stage whose bounds the axes meet."""
    for s in RULES("relationships")["stages"]:
        w = s["when"]
        if all(ax[k] >= v for k, v in w.get("min", {}).items()) and all(ax[k] <= v for k, v in w.get("max", {}).items()) \
                and ax["count"] >= w.get("min_count", 0):
            return s["name"]
    raise AssertionError("no stage")


# ---------------------------------------------------------------------------- rows 1, 4: twelve days of gifts

@pytest.fixture(scope="module")
def gifted():
    mp = pytest.MonkeyPatch()
    mp.setattr(SEC, "rate_ok", lambda *a, **k: True)
    mp.setattr(COST, "admit", lambda *a, **k: None)
    g = mk("o3a")
    k = innkeeper(g)
    nm = g.state["entities"][k]["name"].split()[0]
    g.play(f'say "hello" to {nm}')
    first = next(r for r in g.store.get_meta("last_contract")["contract"]["refs"] if r["id"] == k)["stance"]
    for _ in range(12):
        there = g.state["entities"][k]["loc"]
        if g.state["entities"][g.pc]["loc"] != there:
            g.play(f"go to {g.state['entities'][there]['name']}")
        g.play(f"give 2 copper to {nm}")
        g.play(f'say "thank you" to {nm}')
        g.play("wait a day")
    yield g, k, nm, first
    mp.undo()


def test_gifts_oracle_counts_come_from_the_event_log(gifted):
    g, k, nm, _ = gifted
    events = g.store.events()
    gifts = [e for e in events if e["kind"] == "transfer" and e["payload"].get("from") == g.pc and e["payload"].get("to") == k
             and e["payload"]["itype"] == "copper"]
    talk = [e for e in events if e["kind"] == "utterance" and {e["payload"]["speaker"], e["payload"].get("listener")} == {g.pc, k}]
    assert len(gifts) >= 10                                                  # the run really gave (some days the giver could not reach the NPC)
    ax = project.replay(events)["relationships"][f"{k}|{g.pc}"]              # replayed from events, not the live game state
    w = g.world()
    pk = RCL.packet(g.memory, w, k, RCL.cues(w, "do you remember me?", [w.pc]), 3)
    hist = next(e for e in pk if e.kind == "history")
    # the cumulative line states the numbers the log has
    assert f"{len(talk)} exchanges" in hist.text, (hist.text, len(talk))
    hands = [e for e in events if e["kind"] == "transfer" and {e["payload"].get("from"), e["payload"].get("to")} == {g.pc, k}]
    assert f"{len(hands)} times" in hist.text, (hist.text, len(hands))
    # the bond the log earned decides the stage, by the rule file
    live = {a: ax[a] for a in ("affection", "trust", "respect", "fear", "resentment", "count")}
    assert live["affection"] >= 2 and stage_by_rules(live) == REL.stage(g.state, k, g.pc)


def test_gifts_oracle_the_sheet_changed_because_of_the_gifts(gifted):
    g, k, nm, _ = gifted
    # control: the same innkeeper in a fresh campaign, introduced but with no history. Its sheet line is the stranger line.
    c = mk("o3a")
    ck = innkeeper(c)
    c.play(f'ask {nm} "what is your name?"')
    c.play("look around")
    control = next(r for r in c.store.get_meta("last_contract")["contract"]["refs"] if r["id"] == ck)["stance"]
    assert control and "stranger" in control
    there = g.state["entities"][k]["loc"]
    if g.state["entities"][g.pc]["loc"] != there:
        g.play(f"go to {g.state['entities'][there]['name']}")
    g.play(f'ask {nm} "what is your name?"')
    g.play("look around")
    now = next(r for r in g.store.get_meta("last_contract")["contract"]["refs"] if r["id"] == k)["stance"]
    assert now and now != control and "stranger" not in now                   # twelve days of gifts moved the sheet off the stranger line
    # and the memory line names the giver correctly: the PC gave, the NPC did not
    w = g.world()
    pk = RCL.packet(g.memory, w, k, RCL.cues(w, "do you remember me?", [w.pc]), 3)
    gift = next(e for e in pk if e.kind == "transfer")
    ev = next(e for e in g.store.events() if e["seq"] == gift.seq)
    assert ev["payload"]["from"] == g.pc and ev["payload"]["to"] == k
    assert f"{ev['payload']['qty']} {ev['payload']['itype']}" in gift.text


# ---------------------------------------------------------------------------- row 2: an absence, from events

def test_absence_oracle_reports_exactly_the_deaths_the_log_recorded():
    g = mk("o2")
    here = g.state["entities"][g.pc]["loc"]
    other = next(l for l in g.world().places() if l["id"] != here and l.get("type") == "loc")
    assert g.play(f"go to {other['name']}").kind == "turn"
    visit = RCL.last_visit(g.memory, g.world(), here)
    assert visit
    locals_ = [k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("home_loc") == here]
    victim = locals_[0]
    st = FX.Stage(g, dt=3 * 365 * 1440)
    st.raw("status_change", {"entity": victim, "from": "alive", "to": "dead"}, parts=[(victim, "target")],
           changes=[(victim, "status", "set", "alive", "dead")], summary="a local dies", salience=3)
    st.raw("life", {"entity": victim, "step": "death"}, parts=[(victim, "actor")], summary="a local dies of age")
    st.commit()
    assert g.state["clock"] - visit["last_t"] >= 3 * 365 * 1440
    out = RCL.since_last_visit(g.memory, g.store, g.world(), g.region, visit)
    # expected, from the log alone: every local NPC with a status_change to dead after the visit
    died = {e["payload"]["entity"] for e in g.store.events(visit["last_seq"]) if e["kind"] == "status_change" and e["payload"]["to"] == "dead"
            and e["payload"]["entity"] in locals_}
    assert died == {victim}
    met = set(g.state.get("names_known", {}).get(g.pc, ()))
    label = g.state["entities"][victim]["name"] if victim in met else f"the {g.state['entities'][victim]['role']}"
    assert f"{label} died" in out, (out, label)
    assert sum(" died" in x for x in out) == len(died)                      # nothing invented, nothing doubled
    # and a short stay reports nothing
    assert RCL.since_last_visit(g.memory, g.store, g.world(), g.region, dict(visit, last_t=g.state["clock"] - 60)) == []


# ---------------------------------------------------------------------------- row 3: talk about the PC fades by the rule file

def test_reputation_decay_oracle_follows_the_half_life_in_the_rules():
    half = RULES("consequences")["half_life_days"]
    fx = FX.community_reputation(deed="default", rumour=True)           # claim + rumor events through the projector
    g = fx.game
    k = innkeeper(g)
    here = g.state["entities"][g.pc]["loc"]
    st = g.state
    st.setdefault("names_known", {}).setdefault(k, []).append(g.pc)     # causal S1 (D1): the innkeeper knows who the PC is
    town = fx.ids["town"]
    arrived = st["place_claims"][town][fx.ids["claim"]]["arrived"]
    statement = st["claims"][fx.ids["claim"]]["statement"]
    weight = lambda days: 0.5 ** (days / half)                           # computed here, not by consequence._decay    # noqa: E731
    assert weight(1) > 0.9 and weight(365) < 0.001
    soon = POR.heard_lines(st, g.region, g.pc, here, [k], arrived + 1 * 1440, 2)
    assert any(statement in x for x in soon), soon
    later = POR.heard_lines(st, g.region, g.pc, here, [k], arrived + 365 * 1440, 2)
    assert later == []
    # the stored reputation agrees with the arithmetic: score = deed value x hearsay weight x decay
    rule = RULES("consequences")
    want = rule["deeds"]["default"] * rule["hearsay_weight"] * weight(1)
    got, deeds = CQ.reputation(st, g.region, k, g.pc, arrived + 1 * 1440)
    assert deeds == ["default"] and got == pytest.approx(want, abs=0.01), (got, want)


# ---------------------------------------------------------------------------- row 5: the news an NPC shares is a claim they hold

def test_news_oracle_the_claim_shared_is_one_the_speaker_holds_and_the_pc_does_not():
    g = mk("o5")
    holder = innkeeper(g)
    third = next(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and k != holder)
    s = FX.Stage(g)
    cid = FX.next_claim(g)
    s.raw("claim", {"id": cid, "statement": "a cart of salt overturned on the east road", "truth": "true", "sensitivity": "public",
                    "about": third, "kind": "news"}, summary="claim: salt cart")
    s.raw("learn", {"entity": holder, "claim_id": cid, "route": "told_by:carter"}, parts=[(holder, "actor")])
    s.commit()
    held = {b["claim_id"] for b in g.state["beliefs"] if b["holder_id"] == holder and b["valid_to"] is None}
    pc_held = {b["claim_id"] for b in g.state["beliefs"] if b["holder_id"] == g.pc and b["valid_to"] is None}
    assert cid in held and cid not in pc_held                              # oracle: from the belief records
    w = g.world()
    for q in ("any news?", "what is the news?", "heard anything lately?"):
        p = SP.plan(w, holder, q, q, w.turn, [])
        if p.act == "share_rumour":
            assert set(p.claims) <= held - pc_held, (q, p.claims)
            assert "salt" in p.say or "overturned" in p.say
            break
    else:
        pytest.fail("no news question produced a shared claim although the speaker holds one")


# ---------------------------------------------------------------------------- row 6: grief by the real path

def test_grief_oracle_feeling_and_tendency_come_from_events_and_the_rule_file():
    fx = FX.widow(0)
    g, w_id, h = fx.game, fx.ids["npc"], fx.ids["husband"]
    # the events (bond, witnessed death) are the cause; replay them rather than trust the live state
    replayed = project.replay(g.store.events())
    felt = {e: i for e, i, t in AFF.felt(replayed, w_id, replayed["clock"], h)}
    assert felt.get("grief", 0) >= 50
    tendency = RULES("affect")["tendencies"]["grief"]                       # the sentence in the rule file, not the engine's copy
    w = g.world()
    p = SP.plan(w, w_id, "how are you?", "how are you?", w.turn, [])
    assert tendency in json.dumps(p.mood) or "grief" in p.say or "loss" in p.say, (p.mood, p.say)
    ten = FX.widow(10)                                                      # ten years on, the same events have decayed
    w2 = ten.game.world()
    p2 = SP.plan(w2, w_id, "how are you?", "how are you?", w2.turn, [])
    assert tendency not in json.dumps(p2.mood)


# ---------------------------------------------------------------------------- row 7: voices follow the recorded fingerprint

def test_voice_oracle_sentence_targets_follow_each_npcs_recorded_fingerprint():
    g = mk("o7")
    rule = RULES("speech")["sentence_len_words"]                            # {"short": n, "medium": n, "long": n}
    by = {}
    for e in g.state["entities"].values():
        if e.get("type") == "npc":
            by.setdefault(e.get("voice", {}).get("fingerprint", {}).get("sentence_len", "medium"), []).append(SP.sentence_target(e, g.seed))
    assert len(by) >= 2, by
    mean = {k: sum(v) / len(v) for k, v in by.items()}
    for a, b in (("short", "medium"), ("medium", "long"), ("short", "long")):
        if a in mean and b in mean:
            assert rule[a] < rule[b] and mean[a] < mean[b], (a, b, mean)    # the order the rule file gives is the order the NPCs speak in
    for k, v in by.items():
        assert abs(sum(v) / len(v) - rule[k]) <= 4, (k, v, rule[k])         # temperament shifts a target by a few words, not by a class


# ---------------------------------------------------------------------------- row 8: the loop breaker, stated as a rule

def test_loop_rule_oracle_the_limit_is_the_one_in_the_rule_file():
    limit = RULES("speech")["loop"]["same_act_topic_limit"]
    g = mk("o8")
    npc = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    w = g.world()
    hist, acts = [], []
    for i in range(limit + 3):
        w = dataclasses.replace(w, turn=10 + i)
        p = SP.plan(w, npc["id"], "what is the road like?", "what is the road like?", 10 + i, hist)
        acts.append(p.act)
        hist += [{"speaker": g.pc, "act": "question", "topic": p.topic_id, "text": "what is the road like?", "t": g.state["clock"]},
                 {"speaker": npc["id"], "act": p.act, "topic": p.topic_id, "text": "x", "t": g.state["clock"]}]
    breakers = RULES("speech")["loop"]["breakers"]
    assert not any(a in breakers for a in acts[:limit]), acts          # up to the limit the question is answered
    assert acts[limit] in breakers, acts                               # the next one ends it


# ---------------------------------------------------------------------------- row 9: the weekday, computed from the calendar rules

def test_weekday_oracle_the_line_names_the_weekday_the_calendar_rules_give():
    weekdays = RULES("calendar")["weekdays"]
    reg = R.generate("o9")
    city = R.starting_city(reg)
    for day in (0, 1, 5, 6, 7, 40, 123, 359):
        want = weekdays[day % len(weekdays)]
        line = PL.today_line("o9", reg, city["id"], day * 1440 + 600)
        assert want in line, (day, want, line)
        assert not any(w in line for w in weekdays if w != want and w not in want and want not in w), (day, want, line)


# ---------------------------------------------------------------------------- row 10: a held-out lint for the place catalogue

HELD_OUT = ["rain", "raining", "drizzle", "snow", "snowing", "fog", "foggy", "sunrise", "sunset", "dusk", "dawn", "midnight", "tonight", "thunder"]


def test_catalogue_heldout_no_weather_or_clock_words_written_independently_of_the_validator():
    """A lint, not a behaviour test: the words below were chosen without reading continuity.json, so the catalogue is checked against a list
    the validator did not produce."""
    texts = []

    def walk(x):
        if isinstance(x, str):
            texts.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    cat = json.loads((ROOT / "rules" / "place.json").read_text())
    for k in ("settlement_features", "site_features", "ambient", "ambient_root", "ambient_closed", "festivals", "looks", "street", "standing",
              "visible_pc", "local_fair"):
        walk(cat[k])
    hits = sorted({(w, t) for t in texts for w in HELD_OUT if re.search(rf"\b{w}\b", t, re.I)})
    assert not hits, hits[:5]


# ---------------------------------------------------------------------------- row 12: a held-out set for the time/weather validator

HELD_OUT_PROSE = [  # written fresh for this test, not tuned to the validator: ordinary narration that mentions time or weather in passing
    ("The baker has been up since before light and it shows in the flour on his sleeves.", "midday", "clear"),
    ("You can still smell last night's smoke on your coat.", "morning", "clear"),
    ("By the time the cart reaches the ford the afternoon is half gone.", "afternoon", "clear"),
    ("A child counts raindrops off the sill, though the sky is plain overcast.", "morning", "overcast"),
    ("The tavern was quiet last night, and the floor has not forgiven it.", "morning", "clear"),
    ("Somebody mends a net and hums a song about the sea and the dark.", "midday", "clear"),
    ("Tomorrow the market opens early; the stallholders are already arguing about it.", "afternoon", "clear"),
    ("The road to Mithmere is mud in spring and dust the rest of the year.", "midday", "clear"),
    ("You think of the storm that took the old mill, years ago.", "evening", "clear"),
    ("He says the winter was long, and he says it every year.", "morning", "clear"),
    ("There is bread, and there is the heel of last week's loaf.", "evening", "clear"),
    ("The smith works until the light fails on the forge floor, which in this season is early.", "afternoon", "clear"),
]


def _flags(text, part, weather):
    return [f.kind for f in CT.check_prose([P.Segment("narrate", text, source="model")], names={}, present=set(), remembered="", part=part,
                                           weather=weather, inventory={}) if f.kind in ("wrong_time_of_day", "wrong_weather")]


def test_heldout_prose_false_positive_rate_on_sentences_the_validator_was_not_tuned_on():
    flagged = [(t, _flags(t, p, w)) for t, p, w in HELD_OUT_PROSE if _flags(t, p, w)]
    rate = len(flagged) / len(HELD_OUT_PROSE)
    assert rate <= 0.17, (rate, flagged)                                  # measured on the held-out set; two sentences at most


def test_heldout_real_claims_are_still_caught():
    for t, p, w, kind in [("Night has fallen, and the lamps are lit along the lane.", "midday", "clear", "wrong_time_of_day"),
                          ("Rain hammers the roof and runs down the glass.", "midday", "clear", "wrong_weather"),
                          ("It is snowing again, and the lane is white.", "morning", "clear", "wrong_weather")]:
        assert kind in _flags(t, p, w), (t, _flags(t, p, w))


# ---------------------------------------------------------------------------- row 13: the smaller view still carries the facts

def test_view_retains_every_fact_the_contract_holds():
    g = mk("o13")
    for t in ['ask the innkeeper "what is your name?"', "ask the innkeeper about the rumours", "ask the innkeeper about work"]:
        g.play(t)
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    v = c.model_view()
    assert len(v["beats"]) == len(c.beats)
    for b_src, b_view in zip(c.beats, v["beats"]):
        want = re.sub(r"\bthe PC\b", "you", b_src["fact"])                   # the narrator says "you"; nothing else about the fact changes
        assert b_view["fact"] == want or re.sub(r"\bPC\b", "you", b_src["fact"]) == b_view["fact"], (b_src["fact"], b_view["fact"])
        sp_src, sp_view = b_src.get("speech") or {}, b_view.get("speech") or {}
        for key in ("act", "say"):
            assert bool(sp_view.get(key)) == bool(sp_src.get(key)), (key, sp_src.get(key), sp_view.get(key))
    assert v["stop"] == c.stop and v["word_target"] == c.word_target
    assert len(v.get("remembered", [])) == len(c.remembered)
    assert v["already_shown"]["action"]
