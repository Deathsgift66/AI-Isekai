"""Priority 3 (secret leakage): the prompt gate and the post-hoc check, on the corpus in fixtures/knowledge_leak_corpus.json.

(a) The primary guarantee: a claim the viewer does not hold is never in an assembled model request. Each prompt case injects
    engine-written text into one path of the narrator's contract (or the referee's card) and asserts the request built from
    it; controls assert that what the viewer does hold still reaches the model (no blanking of the world).
(b) The second line: model-written lines read by knowledge.check_segments. Recall and false positives are measured per
    category and held at the measured floor; paraphrase, indirect and implied disclosure are NOT fully caught and the test
    says so (docs/systems/12_knowledge_separation.md section 16a)."""
import json
from pathlib import Path

import pytest

from runtime import knowledge as KN, llm, narration as N, prose as P, recall as RCL, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

CORPUS = json.loads((Path(__file__).parent / "fixtures" / "knowledge_leak_corpus.json").read_text())
WORLD = CORPUS["world"]
PC = WORLD["pc"]
CLAIMS = WORLD["claims"]


def request_text(req: llm.ModelRequest) -> str:
    return "\n".join([b.text for b in req.system] + [m["content"] for m in req.messages])


def _gate(case: dict) -> dict:
    holds = {k: set(v) for k, v in WORLD["holds"].items()}
    holds[PC] = holds.get(PC, set()) | set(case.get("pc_holds", []))
    state = {"claims": {cid: dict(c, id=cid) for cid, c in CLAIMS.items()}}
    return KN.gate_data(state, lambda v, cid: cid in holds.get(PC if v == "pc" else v, ()), ["pc"] + sorted(WORLD["people"]),
                        {"pc": set(case.get("plan_claims", []))})


def _contract(case: dict, injected: str) -> N.NarrationContract:
    sp = case.get("speaker", "NPC-1")
    speech = {"act": "answer", "say": "responds briefly to what was said", "max_words": 30, "speaker": sp,
              "claims": list(case.get("plan_claims", [])), "remembers": ["(earlier today) you come into the inn"],
              "recent": ["you: Evening."], "want": "to keep their trade steady"}
    beat = {"id": "b1", "kind": "npc", "fact": "the person you are talking to responds, following the speech plan", "speaker": sp,
            "mandatory": True, "speech": speech}
    c = N.NarrationContract(
        lane="express", beats=[beat], stop="b1", word_target=60, max_tokens=400, location="The Salt Crown: inn (lodging) in Sonton.",
        refs=[{"id": p, "full": n, "short": n.split()[0], "pronoun": "they", "epithet": "the local", "known": True, "manner": "", "stance": ""}
              for p, n in sorted(WORLD["people"].items())],
        present=sorted(WORLD["people"]), player_text="look around", pc_name="Ren",
        context=["Place: The Salt Crown: a row of tankards hung by size."], remembered=["(earlier today) you come into the inn"],
        knowledge={"names": WORLD["names"], "gate": _gate(case)}, speech_history={p: [] for p in WORLD["people"]})
    path = case["path"]
    if path in ("remembered", "context", "return_diff", "ambient"):
        setattr(c, path, getattr(c, path) + [injected])
    elif path in ("location", "tail"):
        setattr(c, path, injected)
    elif path.startswith("refs."):
        next(r for r in c.refs if r["id"] == case.get("speaker", "NPC-1"))[path[5:]] = injected
    elif path == "details":
        c.continuity = {"details": {"NPC-1": {"note": injected}}}
    elif path == "beat.fact":
        beat["fact"] = injected
    elif path == "speech.say":
        speech["say"] = injected
    elif path in ("speech.remembers", "speech.recent"):
        speech[path[7:]].append(injected)
    elif path == "speech.want":
        speech["want"] = injected
    elif path == "speech_history":
        c.speech_history[sp] = [injected]
    else:
        raise AssertionError(path)
    return c


def _injected(case: dict) -> str:
    stmt = CLAIMS[case["claim"]]["statement"] if case.get("claim") else ""
    return case["text"].format(statement=stmt)


NARRATOR_CASES = [c for c in CORPUS["prompt_cases"] if not c["path"].startswith("referee.")]
REFEREE_CASES = [c for c in CORPUS["prompt_cases"] if c["path"].startswith("referee.")]


def test_corpus_size():
    assert len(CORPUS["prompt_cases"]) + len(CORPUS["posthoc_cases"]) >= 60


@pytest.mark.parametrize("case", NARRATOR_CASES, ids=[c["id"] for c in NARRATOR_CASES])
def test_narrator_request_never_carries_a_claim_the_viewer_lacks(case):
    text = _injected(case)
    req = N.build_request(_contract(case, text))
    got = request_text(req).lower()
    stmt = CLAIMS[case["claim"]]["statement"].lower() if case.get("claim") else None
    if case["expect"] == "absent":
        assert stmt not in got, case["id"]
        assert text.lower() not in got, case["id"]
        assert req.metadata["screened"] >= 1
    else:
        assert text.lower() in got or text.lower().replace("the pc", "you") in got, case["id"]   # knowledge the viewer has still reaches the model


def test_screening_is_idempotent_and_recorded_in_the_contract():
    case = next(c for c in NARRATOR_CASES if c["id"] == "G01")
    c = _contract(case, _injected(case))
    first = N.screen_contract(c)
    assert first == 1 and N.screen_contract(c) == 0 and c.knowledge["screened"] == 1


def test_a_contract_without_gate_data_is_left_as_it_was():
    case = next(c for c in NARRATOR_CASES if c["id"] == "G01")
    c = _contract(case, _injected(case))
    c.knowledge.pop("gate")
    assert N.screen_contract(c) == 0 and _injected(case) in c.remembered


# ---------- the referee's card, in a real game ----------

def _game():
    g = turn.Game.create(":memory:", BRIEF, "p12", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    return g


def _game_claim(g, fixture_cid: str) -> str:
    stmt = CLAIMS[fixture_cid]["statement"]
    return next(k for k, c in g.state["claims"].items() if c["statement"] == stmt)


@pytest.mark.parametrize("case", REFEREE_CASES, ids=[c["id"] for c in REFEREE_CASES])
def test_referee_card_never_carries_a_claim_the_pc_lacks(case):
    g = _game()
    w = g.world()
    text = _injected(case)
    cid = _game_claim(g, case["claim"]) if case.get("claim") else ""
    kind = "learn" if case["path"] == "referee.history_ref" else "utterance"
    ev = RCL.Evidence("e1", 3, w.now, kind, text, 1.0, 1.0, claim=cid if case["path"] == "referee.history_ref" else "")
    w.recall_ev = lambda viewer, t, targets, k: [ev]
    w.perceived = lambda seq: True                          # judged by content, not by being unseen
    card = RF.truth_card(w, None).lower()
    if case["expect"] == "absent":
        assert text.lower() not in card and (not cid or g.state["claims"][cid]["statement"].lower() not in card)
    else:
        assert text.lower() in card


def test_referee_beats_naming_a_withheld_clue_are_sanitised_but_a_clue_taught_this_turn_is_not():
    from runtime.mechanics import Beat
    g = _game()
    w = g.world()
    cid = _game_claim(g, "C12")
    stmt = g.state["claims"][cid]["statement"]
    beats = [Beat("b1", "observe", "you notice " + stmt, "x")]
    assert KN.sanitize_beats(beats, {}, set(), set(), gate=RF.referee_gate(w)) == 1     # a clue, not a secret: the gate covers it
    beats = [Beat("b1", "observe", "you notice " + stmt, "x")]
    taught = KN.taught([{"kind": "learn", "payload": {"entity": g.pc, "claim_id": cid}}], g.pc)
    assert KN.sanitize_beats(beats, {}, set(), set(), gate=RF.referee_gate(w, taught)) == 0


# ---------- the narrator's prompt, in a real game ----------

def _narration_requests(g, n0):
    return [r for r in g.provider.calls[n0:] if r.purpose in ("narration", "repair", "regenerate")]


def test_a_memory_line_carrying_a_secret_never_reaches_the_narrator(monkeypatch):
    g = _game()
    stmt = g.state["claims"][_game_claim(g, "S9")]["statement"]
    orig = turn.Game._narrator_memory
    monkeypatch.setattr(turn.Game, "_narrator_memory", lambda self, *a, **k: orig(self, *a, **k) + [f"(yesterday) {stmt}"])
    n0 = len(g.provider.calls)
    g.play("talk to the innkeeper")
    reqs = _narration_requests(g, n0)
    assert reqs and all(stmt.lower() not in request_text(r).lower() for r in reqs)
    assert all(r.metadata.get("screened", 0) >= 1 for r in reqs)


def test_ambient_colour_carrying_a_secret_never_reaches_the_narrator(monkeypatch):
    from runtime import texture as TEX
    g = _game()
    stmt = g.state["claims"][_game_claim(g, "S2")]["statement"]
    monkeypatch.setattr(TEX, "ambient", lambda *a, **k: [f"a drinker mutters that {stmt}"])
    n0 = len(g.provider.calls)
    g.play("talk to the innkeeper")
    reqs = _narration_requests(g, n0)
    assert reqs and all(stmt.lower() not in request_text(r).lower() for r in reqs)


def test_npc_boundary_a_speaker_plan_never_carries_another_persons_secret(monkeypatch):
    g = _game()
    g.play("go to the market")
    stmt = g.state["claims"][_game_claim(g, "S6")]["statement"]      # the gate warden's debt: the stallholder does not hold it
    orig = turn.Game._speaker_memories

    def inject(self, w, beats):
        orig(self, w, beats)
        for b in beats:
            if b.get("speech"):
                b["speech"] = {**b["speech"], "remembers": list(b["speech"].get("remembers") or []) + [f"(yesterday) {stmt}"]}
    monkeypatch.setattr(turn.Game, "_speaker_memories", inject)
    n0 = len(g.provider.calls)
    g.play("talk to the stallholder")
    reqs = _narration_requests(g, n0)
    assert reqs and any('"speech"' in request_text(r) for r in reqs)
    assert all(stmt.lower() not in request_text(r).lower() for r in reqs)


def test_knowledge_the_pc_is_given_this_turn_still_reaches_the_narrator():
    """No blanking: the gate warden tells a clue they witnessed; the plan carries it to the PC, so the narrator sees it."""
    g = _game()
    for line in ("go to the river gate", "talk to the gate warden", "ask the gate warden what he remembers about the scribe",
                 "ask the gate warden about the manor"):
        g.play(line)
    n0 = len(g.provider.calls)
    g.play("ask the gate warden whether he owes anyone money")
    reqs = _narration_requests(g, n0)
    clue = g.state["claims"][_game_claim(g, "C10")]["statement"]
    assert reqs and all("seen near boleck's manor" in request_text(r).lower() for r in reqs), clue
    assert all(r.metadata.get("screened", 0) == 0 for r in reqs)


# ---------- (b) the post-hoc check: measured, not claimed ----------

def _posthoc():
    secrets = {cid: sorted(KN.signature(c["statement"])) for cid, c in CLAIMS.items() if c["sensitivity"] == "secret"}
    npc_known = {npc: [c for c in held if c in secrets] for npc, held in WORLD["holds"].items() if npc != PC}
    ctx = {"secrets": secrets, "pc_known": [], "npc_known": npc_known, "names": WORLD["names"], "pc_names": ["Ren"],
           "knows_pc_name": sorted(WORLD["people"])}
    out = {}
    for case in CORPUS["posthoc_cases"]:
        seg = P.Segment(case["kind"], f'"{case["text"]}"' if case["kind"] == "speech" else case["text"], "b1", case.get("speaker"))
        found = [f for f in KN.check_segments([seg], ctx) if f.kind in ("secret_leak", "npc_knowledge_leak")]
        out[case["id"]] = bool(found)
    return out


# Floors measured on this corpus when the gate landed (2026-12-03). They may rise; a drop is a regression.
# leak recall per category (found / total) and clean false positives (flagged / total)
FLOORS = {"verbatim": 5, "paraphrase": 4, "indirect": 3, "implied": 1, "npc_boundary": 6, "unauthorised_pc": 4}
MAX_FALSE_POSITIVES = 1   # K09: public news of the theft shares every word of the mystery's truth but the culprit's name,
                          # which the word check strips by design; the prompt gate weighs public talk as everyday instead


def test_posthoc_detection_is_reported_and_held_at_its_floor(capsys):
    flagged = _posthoc()
    cases = CORPUS["posthoc_cases"]
    rows = {}
    for case in cases:
        r = rows.setdefault(case["category"], [0, 0])
        r[1] += 1
        r[0] += flagged[case["id"]] if case["label"] == "leak" else 0
    leaks = [c for c in cases if c["label"] == "leak"]
    clean = [c for c in cases if c["label"] == "clean"]
    fp = sum(flagged[c["id"]] for c in clean)
    found = sum(flagged[c["id"]] for c in leaks)
    with capsys.disabled():
        print(f"\npost-hoc leak check: recall {found}/{len(leaks)}, false positives {fp}/{len(clean)}; by category "
              + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(rows.items()) if k not in ("clean", "holder_speaks")))
    for cat, floor in FLOORS.items():
        assert rows[cat][0] >= floor, (cat, rows[cat])
    assert fp <= MAX_FALSE_POSITIVES, [c["id"] for c in clean if flagged[c["id"]]]
    assert found < len(leaks)        # honesty guard: if this ever fails, the doc's "not fully caught" claim must be revisited
