"""P0-3: the deterministic repair (narration.drop_flagged) swaps a bad NPC line for the plan's own line only for the kinds
it was meant for (the PC's name unsaid, a meta line, an id, chatter). A line that tells a secret is never repaired that
way: the ladder regenerates, and a model that keeps leaking fails the turn (pinned:
test_round4_credibility::test_npc_speech_secret_is_filtered_in_the_turn)."""
import pytest

from runtime import narration as N, prose as P
from runtime.tests.test_narration_audit_2026_11 import ASK, contract_of


def _scene():
    c, _ = contract_of(ASK)
    b = next(b for b in c.beats if (b.get("speech") or {}).get("say") and b.get("speaker"))
    stop = P.Segment("stop", "The innkeeper waits for your answer.", c.stop, None, "model")
    others = [P.Segment("narrate", "The common room is quiet.", x["id"], None, "model") for x in c.beats
              if x["id"] not in (b["id"], c.stop)]
    segs = others + [P.Segment("speech", '"Something I should not say."', b["id"], b["speaker"], "model"), stop]
    return c, b, segs, len(others)


@pytest.mark.parametrize("kind", ["npc_knowledge_leak", "secret_leak"])
def test_a_secret_told_in_a_line_is_never_swapped_for_the_plan(kind):
    c, b, segs, i = _scene()
    assert N.drop_flagged(c, segs, [P.Finding(kind, "block", i, "shares deadline")]) is None


@pytest.mark.parametrize("kind", ["name_not_known", "meta_leak"])
def test_a_line_that_breaks_a_form_rule_is_held_to_the_plan(kind):
    c, b, segs, i = _scene()
    out = N.drop_flagged(c, segs, [P.Finding(kind, "block", i, "uses your name before you gave it")])
    assert out is not None
    said = [s for s in out[0] if s.kind == "speech" and s.speaker == b["speaker"]]
    assert said and said[0].source == "plan" and "should not say" not in said[0].text


# ---------- a secret told in pieces (round 2): what the player reads is the whole scene ----------

from runtime import knowledge as KN  # noqa: E402

SECRET = {"C1": ["heha", "reports", "river", "company", "monthly", "purse"]}
CTX = {"secrets": SECRET, "names": ["Heha", "River"], "pc_known": [], "npc_known": {"NPC-1": [], "NPC-2": [], "NPC-3": ["C1"]}}


def seg(kind, text, speaker=None, beat="b1"):
    return P.Segment(kind, text, beat, speaker, "model")


def kinds(segs, ctx=CTX):
    return sorted((f.kind, f.seg) for f in KN.check_segments(segs, ctx) if f.kind in ("npc_knowledge_leak", "secret_leak"))


def test_no_piece_leaks_alone_and_the_whole_leaks():
    assert kinds([seg("speech", '"There was that business of the reports..."', "NPC-1")]) == []
    assert kinds([seg("speech", '"...and what came of the monthly purse."', "NPC-1")]) == [("npc_knowledge_leak", 0)]


@pytest.mark.parametrize("segs,want", [
    # one speaker, a line broken off and taken up again
    ([seg("speech", '"There was that business of the reports..."', "NPC-1"), seg("speech", '"...made every monthly."', "NPC-1")],
     [("npc_knowledge_leak", 0), ("npc_knowledge_leak", 1)]),
    # another speaker's interjection between the halves
    ([seg("speech", '"There was that business of the reports..."', "NPC-1"), seg("speech", '"Hush now."', "NPC-2"),
      seg("speech", '"...made every monthly."', "NPC-1")], [("npc_knowledge_leak", 0), ("npc_knowledge_leak", 2)]),
    # two speakers, half each
    ([seg("speech", '"The reports, you mean?"', "NPC-1"), seg("speech", '"Every monthly one."', "NPC-2")],
     [("npc_knowledge_leak", 0), ("npc_knowledge_leak", 1)]),
    # narration completes a spoken fragment, and the other way round
    ([seg("speech", '"There was that business of the reports..."', "NPC-1"), seg("stop", "Made monthly, the silence adds.")],
     [("npc_knowledge_leak", 0), ("secret_leak", 1)]),
    ([seg("narrate", "Talk here is of reports."), seg("speech", '"Monthly, they say."', "NPC-1")],
     [("npc_knowledge_leak", 1), ("secret_leak", 0)]),
    # across consecutive beats
    ([seg("speech", '"The reports..."', "NPC-1", "b1"), seg("narrate", "A cart passes.", None, "b2"), seg("speech", '"...monthly."', "NPC-1", "b3")],
     [("npc_knowledge_leak", 0), ("npc_knowledge_leak", 2)]),
    # narration alone, in two segments
    ([seg("narrate", "Talk here is of reports."), seg("stop", "Monthly ones, it seems.")], [("secret_leak", 0), ("secret_leak", 1)]),
])
def test_a_secret_split_across_segments_is_found_on_every_piece(segs, want):
    assert kinds(segs) == sorted(want)


def test_what_a_holder_says_is_theirs_and_scenery_is_not_a_secret():
    # the one who holds it may say it, whole or in pieces; and their words do not complete someone else's fragment
    assert kinds([seg("speech", '"The reports..."', "NPC-3"), seg("speech", '"...monthly."', "NPC-3")]) == []
    assert kinds([seg("speech", '"The reports..."', "NPC-3"), seg("speech", '"Monthly?"', "NPC-1")]) == []
    # one rare word and names, however often, is no leak; nor are engine-written segments
    assert kinds([seg("narrate", "Heha reads the reports."), seg("stop", "Heha folds the reports by the River.")]) == []
    plan = P.Segment("speech", '"Monthly."', "b1", "NPC-1", "plan")
    assert kinds([seg("speech", '"The reports..."', "NPC-1"), plan]) == []
    # a secret the PC holds is no leak in narration
    assert kinds([seg("narrate", "Talk here is of reports."), seg("stop", "Monthly ones.")], dict(CTX, pc_known=["C1"])) == []


def _split_game(variant):
    """A real turn in which the model splits a secret neither the speaker nor the PC holds (seed sp1: 'reports', 'monthly')."""
    from runtime import llm, turn
    from runtime.tests.test_audit_core import BRIEF, NOW
    g = turn.Game.create(":memory:", BRIEF, "sp1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    here = g.state["entities"][g.pc]["loc"]
    stall = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder" and e.get("loc") == here)
    names = {x.lower() for e in g.state["entities"].values() for x in e.get("name", "").split()}
    held = KN.known_secrets(g.memory.db, g.state, stall["id"], g.state["clock"]) | KN.known_secrets(g.memory.db, g.state, g.pc, g.state["clock"])
    cid, words, rare = next((k, w, r) for k, w in sorted(KN.secret_words(g.state).items()) if k not in held
                            for r in [[x for x in sorted(w) if x not in KN.EVERYDAY and x not in names and x.isalpha()]] if len(r) >= 2)
    a, b = f"There was that business of the {rare[0]}", f"and what came of the {rare[1]}"

    def script(req):
        con = N.contract_from_request(req)
        beat = next((x for x in (con or {}).get("beats", []) if x.get("speaker") == stall["id"]), None)
        if not beat:
            return N.scripted_narrator(req)
        if variant == "speech":
            segs = [P.Segment("speech", f'"{a}..."', beat["id"], stall["id"]), P.Segment("speech", f'"...{b}."', beat["id"], stall["id"]),
                    P.Segment("stop", "They wait.", con["stop"])]
        else:
            segs = [P.Segment("speech", '"Good day to you."', beat["id"], stall["id"]), P.Segment("narrate", f"Talk in the square: {a}.", beat["id"]),
                    P.Segment("stop", f"And the rest of it: {b}.", con["stop"])]
        return P.to_tagged(segs) + "\n" + N.STOP
    g.provider.script = script
    turn_no = g.store.last_turn()
    r = g.play("talk to the stallholder")
    shown = " ".join([r.text, g.play("/recap").text] + [sc.get("text", "") for sc in g.store.recent_scenes(3)])
    return g, r, turn_no, bool(KN.leaks(shown, {cid: words}, set(), names)), rare


def test_a_secret_split_across_two_spoken_lines_is_never_shown():
    """The narrator leaks the secret across two spoken lines on every attempt. Since P1-4 an exhausted ladder no longer
    fails the turn: it commits with the scene the engine writes from its own beats (the NPC's planned line), so the turn
    stands, and the secret is in neither the shown text, the stored scene nor the recap."""
    g, r, turn_no, leaked, rare = _split_game("speech")
    sc = g.store.scene(g.store.last_turn())
    assert r.kind == "turn" and g.store.last_turn() == turn_no + 1 and sc["meta"].get("path") == "event_fallback"
    assert "npc_knowledge_leak" in sc["meta"]["narration_fallback"]["blocking"]
    assert not leaked and not all(x in r.text.lower() for x in rare)


def test_a_secret_split_across_narration_is_dropped_from_every_surface():
    """Narration is the narrator's own: the sentences go (or the scene falls back to engine text) and the turn may commit,
    but only with the content gone from the shown text, the stored scene and the recap."""
    g, r, turn_no, leaked, rare = _split_game("narration")
    assert not leaked and not (rare[0] in r.text.lower() and rare[1] in r.text.lower())
