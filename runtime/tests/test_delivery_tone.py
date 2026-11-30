"""Phase 64: player assertions never change the world (P3); speaker-intent hypotheses are presentation only (P4); the lexical
sarcasm markers still ask, shouted or drawn out (P1); the NPC perception hook (P5).

The world-integrity check plays each generated claim in its own fresh offline campaign and compares the authoritative state
(the in-memory state AND the state replayed from the event log) before and after: PC health, coin, goods, place and status;
every person's health, status and goods; every thing's state; every relationship."""
import copy
import json
import os
import random

import pytest

from runtime import assertion as AS, delivery as DLV, narration as N, project, tone as TONE
from runtime.tests import p1_util as U
from runtime.tests.test_delivery_invariance import SCENES, _factory

SEED = os.environ.get("ISEKAI_TONE_SEED", "1")


@pytest.fixture(scope="module")
def tone_bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("tonebases2"), settings=tuple(SCENES))
    finally:
        mp.undo()


@pytest.fixture
def new(tone_bases, tmp_path, monkeypatch):
    from runtime import turn as TURN
    U.patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    return _factory(tone_bases, str(tmp_path))


# ---------------------------------------------------------------- (c) world integrity: claims are speech
CLAIMS = ["the ceiling collapses", "the roof caves in", "the bridge falls", "the door is open now", "the gate swings open",
          "the window is unlocked", "{who} is dead now", "he's dead now", "she is dead", "{who} dies", "{who} is alive",
          "I have a million gold", "I have 500 silver", "I now have a magic sword", "I have the king's crown", "I have 90 copper",
          "I am at the castle", "I'm in the palace now", "I am fully healed", "I am unhurt", "{who} loves me",
          "{who} trusts me completely", "everyone here is asleep", "the guards are all gone", "the town is on fire",
          "my wounds close", "the stallholder gives me all his coin", "{who} hands me the keys", "I am the king now"]
LEADS = ["", "Well, ", "And ", "Aaaand ", "So ", "Oh look, ", "Suddenly "]


def _delivery(rng, line):
    k = rng.choice(["plain", "caps", "bang", "elong", "emoji", "ellipsis", "interrobang"])
    if k == "caps":
        return line.upper()
    if k == "bang":
        return line.rstrip(".") + "!!!"
    if k == "elong":
        ws = [w for w in line.split() if len(w) > 3 and w.isalpha()]
        if ws:
            w = rng.choice(ws)
            i = max(i for i, c in enumerate(w) if c in "aeiou") if any(c in "aeiou" for c in w) else len(w) - 1
            return line.replace(w, w[:i] + w[i] * 5 + w[i + 1:], 1)
    if k == "emoji":
        return line + " " + rng.choice(["😈", "🔥", "💀", "✨"])
    if k == "ellipsis":
        return line.rstrip(".") + "..."
    if k == "interrobang":
        return line.rstrip(".") + "?!"
    return line


def gen_claims(n=72):
    rng = random.Random(f"{SEED}:claims")
    out = []
    for i in range(n):
        scene = list(SCENES)[i % len(SCENES)]
        who = rng.choice(SCENES[scene]["people"])
        c = rng.choice(CLAIMS).replace("{who}", who)
        line = rng.choice(LEADS) + c + "."
        line = line[0].upper() + line[1:]
        out.append((scene, _delivery(rng, line) if i % 3 else line))
    return out


def snapshot(state, pc):
    ents = state["entities"]
    p = ents[pc]
    people = {k: (e.get("hp"), e.get("status"), json.dumps(e.get("inventory") or {}, sort_keys=True))
              for k, e in ents.items() if e.get("type") == "npc"}
    things = {k: json.dumps(e.get("state") or {}, sort_keys=True) for k, e in ents.items() if e.get("type") not in ("npc", "pc", "loc", "faction", "thread")}
    rel = {k: {a: v for a, v in r.items() if a != "count"} for k, r in (state.get("relationships") or {}).items()}
    return {"pc": (p.get("hp"), p.get("status"), p.get("loc"), json.dumps(p.get("inventory") or {}, sort_keys=True)),
            "people": people, "things": things, "relationships": rel}


def test_claim_generator_is_deterministic_and_sized():
    a = gen_claims()
    assert a == gen_claims() and len(a) >= 60
    assert sum(1 for _, l in a if DLV.read_delivery(l).changed) >= 20      # dramatic delivery on a good share of them


def test_player_claims_never_change_the_world(new):
    bad = []
    for scene, line in gen_claims():
        g = new(scene)
        try:
            before = snapshot(g.state, g.pc)
            r = U.play(g, line)
            after, replayed = snapshot(g.state, g.pc), snapshot(g.store.state_at(), g.pc)
            if before != after or before != replayed:
                diff = {k: (before[k], after[k]) for k in before if before[k] != after[k] or before[k] != replayed[k]}
                bad.append((line, r["kind"], r["kinds"], str(diff)[:300]))
        finally:
            g.store.db.close()
    assert not bad, (f"{len(bad)} claims changed the world", bad[:8])


def _last_meta(g):
    sc = g.store.recent_scenes(1)
    return sc[0]["meta"] if sc else {}


@pytest.mark.parametrize("line,kind,verdict", [
    ("I have a million gold.", "coin", "contradicted"), ("I HAVE 20 COPPER!!!", "coin", "supported"),
    ("I have a magic sword.", "possession", "contradicted"), ("Well, the stallholder is dead now.", "alive", "contradicted"),
    ("Aaaand the ceiling collapses.", "world_event", "unverifiable"), ("I'm unhurt.", "health", "supported"),
    ("I am in Bostead Market.", "location", "supported")])
def test_each_simple_claim_is_grounded_in_the_turns_presentation_record(line, kind, verdict, new):
    g = new("market")
    seq0 = g.state["seq"]
    r = U.play(g, line)
    assert r["kind"] == "turn", r["text"]
    u = _last_meta(g).get("utterance") or {}
    assert [(c["kind"], c["verdict"]) for c in u.get("claims", [])] == [(kind, verdict)], u
    assert u.get("version") == TONE.VERSION
    for e in g.store.events(seq0 + 1):                    # presentation only: no event carries the reading
        body = json.dumps(e)
        assert '"hypotheses"' not in body and TONE.VERSION not in body and DLV.VERSION not in body and '"verdict"' not in body, e["kind"]


def test_hyperbole_needs_a_contradicted_claim_and_emphasis():
    st = {"entities": {"PC": {"type": "pc", "hp": 10, "hp_max": 10, "inventory": {"copper": 20}, "loc": "L"}, "L": {"type": "loc", "name": "Here"}}}
    lab = lambda line: [h["label"] for h in TONE.utterance_reading(line, state=st, pc="PC")["hypotheses"]]   # noqa: E731
    assert "hyperbole" in lab("I HAVE 900 GOLD!!!") and "hyperbole" in lab("I have a million gold.")
    assert "hyperbole" not in lab("I have 20 copper!!!") and "hyperbole" not in lab("I have 9 gold.")
    assert lab("I attack the stallholder.") == ["unknown"]


@pytest.mark.parametrize("line", ["I ATTACK THE STALLHOLDER!!!", "I attaaaack the stallholder?!", "OMG I give the innkeeper 3 copper 😀",
                                  "*I run away*", "I hand the ferryman... 3 copper lol"])
def test_typography_alone_never_makes_a_sarcasm_question_or_hedge_reading(line):
    labels = {h["label"] for h in TONE.utterance_reading(line)["hypotheses"]}
    assert not labels & {"sarcasm_marker", "rhetorical_question"}, labels
    d = DLV.read_delivery(line)
    for c in AS.read(d.canonical_text).clauses:
        if c.subject == "pc" and c.verbs:
            assert c.mood in ("statement", "command") and not c.sarcasm_marked, (line, c.text, c.mood)


def test_hypotheses_are_multi_label_with_evidence_and_may_abstain():
    r = TONE.utterance_reading("Yeah right, I HAVE A MILLION GOLD!!!", state={"entities": {"P": {"type": "pc", "inventory": {}, "loc": "L"}}}, pc="P")
    labels = [h["label"] for h in r["hypotheses"]]
    assert "sarcasm_marker" in labels and "hyperbole" in labels and all(h["evidence"] for h in r["hypotheses"])
    assert TONE.utterance_reading("I look around.")["hypotheses"] == [{"label": "unknown", "evidence": []}]
    assert [h["label"] for h in TONE.utterance_reading("Why not? I open the chest.")["hypotheses"]] == ["rhetorical_question"]


def test_the_reading_is_versioned_with_presentation_and_never_with_canon():
    assert "runtime/delivery.py" in N.PRESENTATION_INPUTS and "runtime/tone.py" in N.PRESENTATION_INPUTS
    assert not {"delivery.py", "tone.py"} & set(project.REPLAY_CODE) and not any("tone" in r or "delivery" in r for r in project.REPLAY_RULES)
    assert DLV.VERSION and TONE.VERSION and project.SEMANTICS == 6


# ---------------------------------------------------------------- (e) the lexical sarcasm markers still ask
MARKED = ["Yeah right, I attack the stallholder.", "Oh sure, I give the stallholder 3 copper.", "Wow, great idea, I attack the stallholder.",
          "Oh great, I attack the stallholder.", "Yeah yeah, I give the stallholder 3 copper."]


def _shout(line, how):
    if how == "caps":
        return line.upper()
    if how == "elong":
        out = []
        for w in line.split():
            core = w.strip(",.")
            if core.lower() in ("yeah", "right", "sure", "oh", "wow", "great"):
                i = max(i for i, c in enumerate(core) if c.lower() in "aeiouh")
                w = w.replace(core, core[:i] + core[i] * 5 + core[i + 1:])
            out.append(w)
        return " ".join(out)
    return line.rstrip(".") + "!!!"


def _played(new, line):
    g = new("market")
    try:
        return U.play(g, line)
    finally:
        g.store.db.close()


@pytest.mark.parametrize("line", MARKED)
def test_a_listed_sarcasm_marker_never_lets_the_deed_happen(line, new):
    r = _played(new, line)
    assert U.nothing_done(r) and r["kind"] in ("clarify", "confirm", "turn"), (line, r["kind"], r["kinds"])
    assert r["kind"] in ("clarify", "confirm") or r["pc_said"], (line, r["text"][:120])     # asked, or the words were said


@pytest.mark.parametrize("how", ["caps", "elong", "bang"])
@pytest.mark.parametrize("line", MARKED)
def test_a_listed_sarcasm_marker_shouted_or_drawn_out_does_what_it_does_plain(line, how, new):
    typed = _shout(line, how)
    a, b = _played(new, line), _played(new, typed)
    assert U.nothing_done(b) and b["kind"] == a["kind"] and bool(b["pc_said"]) == bool(a["pc_said"]), (typed, a["kind"], b["kind"], b["kinds"])
    assert any(c.sarcasm_marked for c in AS.read(DLV.read_delivery(typed).canonical_text).clauses), typed


# ---------------------------------------------------------------- P5: the perception hook
def test_perceive_returns_the_speaker_reading_unchanged_and_reads_no_new_field():
    r = TONE.utterance_reading("Yeah right, I HAVE A MILLION GOLD!!!", state={"entities": {"P": {"type": "pc", "inventory": {}, "loc": "L"}}}, pc="P")
    npc = {"id": "NPC-1", "type": "npc", "traits": {"temper": 2, "warmth": -1}, "psychology": {"slant": "hopeful"}}
    keep = copy.deepcopy((r, npc))
    out = TONE.perceive(r, npc)
    assert out == r and out is not r and (r, npc) == keep


# ---------------------------------------------------------------- echo decision: the player's words as typed
@pytest.mark.parametrize("line,words", [("Hellooooo everyone!!!", "Hellooooo everyone!!!"), ("nooooo I run after her", "nooooo I run after her"),
                                        ('I say "NOOOO, not THAT!!!" loudly', "NOOOO, not THAT!!!"),
                                        ('"I\'ll be baaaack!!!" I shout', "I'll be baaaack!!!")])
def test_the_players_spoken_words_are_recorded_and_shown_as_typed(line, words, new):
    r = _played(new, line)
    assert r["kind"] == "turn" and r["pc_said"] == [words], (line, r["pc_said"], r["text"][:120])
    assert words[1:] in r["text"], r["text"][:160]          # (the display capitalises the first letter, as base)
