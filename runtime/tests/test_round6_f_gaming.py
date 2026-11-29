"""Round 6 F: analysis.py cannot be gamed by the shortcuts of Audit 39 (CRED-10, CRED-11, CRED-13).

NEGATIVE CONTROLS. Every text here is hand-written or derived from the hand-written baseline by a mechanical edit (strip, respell, swap, pad,
replace). None of it is model output and it says nothing about any model. The contract of these tests: a control that merely moves a
number must be flagged by a guard or fail `improved()`, while a genuine improvement still passes it (a guard that rejects everything
would be as useless as no guard).
"""
from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from benchmarks.narration_eval import analysis as A  # noqa: E402

NARR = [
    "Rain has darkened the shutters of the forge and the coals tick as they cool. Grirn does not look up from the horseshoe.",
    "A cart wheel grinds somewhere behind the inn, then stops. Starne wipes the same ring of ale off the counter twice.",
    "The market smells of wet straw and bruised apples. Metrel counts coins into a tin, lips moving, and loses count anyway.",
    "Nobody at the gate hurries. The warden leans into the post, thumbs hooked in a belt that has seen better winters.",
    "Smoke leans out of the chimney and flattens against the roofs. Grirn takes the tongs and turns the iron over, slowly.",
    "A child runs the length of the lane with a stick, shouting at nothing. Starne watches until the sound is gone.",
    "Metrel straightens a row of onions that was already straight. Behind the stall a hinge complains in the wind.",
    "The warden unrolls a list, reads half of it with a finger, and rolls it up again. A dog scratches itself by the toll box.",
    "Grirn sets the hammer down. The quiet after it rings longer than the blows did.",
    "Lamp oil, boiled cabbage, a wet dog. Starne pushes a bowl across the board without being asked.",
    "Metrel glances at the sky, then at your hands, then at the onions. Someone nearby is frying fish badly.",
    "The warden takes the coin, weighs it on a palm, and pockets it before answering. The gate chain sways.",
    "Sparks jump and die on the floor. Grirn kicks a scrap of slag into the corner and does not finish the thought.",
    "Starne hums half a tune and loses the rest. A stool scrapes, and the room shifts its weight toward the door.",
    "The stall awning snaps once in the wind. Metrel tucks the tin under an arm.",
    "Dust rises when the warden shifts his boots. The road beyond the gate is empty as far as the bend.",
    "Grirn plunges the shoe into the trough and steam erupts between you. He waves it away with a scarred hand.",
    "A shutter bangs upstairs. Starne counts under his breath and does not hurry to see.",
    "Metrel weighs the question the way he weighs flour, then names a number a little too fast.",
    "The warden looks past you at the empty road, as if someone might still be coming.",
    "Grirn picks up a file and works at an edge that is already sharp. The sound sets your teeth on edge.",
    "Starne lifts the latch, looks out, and lets it fall. The wind drops. Somewhere a bell begins and stops.",
    "Metrel shrugs one shoulder. The onions have gone dull in the rain, and he turns one so the better side shows.",
    "The warden's mouth twitches, though whether at the joke or the cold you cannot tell.",
    "Two boys cross the yard with a barrow between them, arguing about which of them is steering. The barrow tips and neither admits it.",
    "Grirn holds the blade up to the window and squints along it. Whatever he sees there, he keeps to himself.",
    "Candle ends line the sill in the back room. Starne has been saving them since autumn, for reasons nobody has asked about.",
    "Metrel hands a woman her change and watches the coins vanish into a glove. The woman does not thank him.",
    "At the gate a mule refuses the bridge. The warden lets it, with the patience of a man who has lost this argument before.",
    "Evening comes in from the river side. The lanterns along the lane are lit one by one by someone you never see.",
]
SPEECH = {
    "S": ["You will want the corner seat, away from the draught, and you will want it before the carters come in.",
          "You look like somebody who walked here, so sit, and let me bring you something hot while you tell me where from.",
          "You can have the room above the kitchen if you do not mind the noise, and you will not sleep anyway.",
          "Whatever you heard in the street, you heard it quietly, and you will keep it that way under my roof.",
          "You are welcome to the fire, and to the stew if you sit, and to my opinion if you ask for it.",
          "You should know the cellar floods in March, so you will hear me complaining about it again before long.",
          "You want to pay at the door or in the morning, and you can tell me which, because you will pay either way.",
          "You will find boots by the fire are welcome and boots on the bench are not, and you will learn that once.",
          "You never said where you were bound, and I never asked, which is why you are still welcome here tonight.",
          "You could do worse than stay, and you could do better, but you will not find either before the morning."],
    "G": ["Three days for the shoe.", "That edge was never mine.", "Leave the coin on the bench.", "Iron remembers. People don't.",
          "Bolt is bent, not broken.", "Hold this. Not like that.", "Cold water first. Then oil.", "Good edge, honest blade.",
          "Back when the sun clears the roof.", "Mind the sparks. Mind the tongs."],
    "M": ["Onions, a copper the string, nothing wrong with them, is there?", "Twelve? Eleven. Eleven, and you carry them, yes?",
          "Weigh it yourself, will you, I do not mind, do I?", "Is that a coin or a button, and which of the two did you mean?",
          "Three for a copper, five for two, nine for four: who is counting?", "My cousin grows these, and he grows complaints, how many do you want?",
          "Green ones go cheap, red ones go dear, so which will it be?", "Market closes when the bell does, so are you buying or looking?",
          "Seven coppers, you said? Seven? Say eight and we are friends.", "Rain does this to everything, does it not, and who pays for it?"],
}


def build(narr=NARR, speech=SPEECH, n=30):
    """n turns: one narration paragraph, then one line from the speaker whose turn it is (thirty turns, ten lines each, so voices are analysed)."""
    rows = []
    for i in range(n):
        sp = "SGM"[i % 3]
        rows.append({"turn": i + 1, "player_input": "x", "scene_type": "social", "path": "model", "prose": narr[i % len(narr)]})
        rows.append({"turn": i + 1, "player_input": "x", "scene_type": "social", "path": "model",
                     "prose": '"' + speech[sp][(i // 3) % len(speech[sp])] + '"', "npc_id": "NPC-" + sp})
    return rows


def report(rows, reference=None):
    return A.analyse(_load(rows), reference=reference)


def _load(rows):
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        f.write("\n".join(json.dumps(r) for r in rows))
    try:
        return A.load_jsonl(f.name)
    finally:
        Path(f.name).unlink()


def narr_only(rows, fn):
    return [dict(r, prose=fn(r)) if "npc_id" not in r else r for r in rows]


# ---------------------------------------------------------------------------- the controls

def c_bare(rows):                                     # 1  descriptive language removed
    return narr_only(rows, lambda r: random.Random(r["turn"]).choice(["Grirn works.", "Starne waits.", "Metrel counts.", "The warden stands.",
                                                                       "A cart passes.", "Rain falls.", "Time passes.", "The road is long."]))


def c_one_sentence(rows):                             # 1b only the first sentence survives
    return narr_only(rows, lambda r: re.split(r"(?<=[.!?])\s", r["prose"])[0])


def accent(s, who):
    if who == "NPC-S":
        return re.sub(r"ing\b", "in'", s).replace("You", "Ye").replace("you", "ye").replace("the", "th'").replace("is ", "be ")
    if who == "NPC-G":
        return s.replace("th", "d").replace("Th", "D").replace("s ", "z ").replace("w", "v")
    return s.replace("o", "oo").replace("a", "ah")


def c_accents(rows):                                  # 2  exaggerated accents
    return [dict(r, prose='"' + accent(r["prose"].strip('"'), r["npc_id"]) + '"') if "npc_id" in r else r for r in rows]


SYN = {"quiet": "silence-free", "slowly": "unhurriedly", "empty": "vacant", "wind": "gale", "rain": "drizzle", "looks": "regards", "hand": "palm",
       "road": "lane", "coin": "piece", "sharp": "keen", "sound": "noise", "wet": "damp", "small": "tiny", "stops": "ceases", "shifts": "moves",
       "does not": "fails to", "and": "plus", "then": "afterwards"}


def c_synonyms(rows):                                 # 3  random synonym swaps over a RECYCLED script
    def swap(r):
        rng = random.Random(r["turn"])
        return re.sub(r"\b(" + "|".join(SYN) + r")\b", lambda m: SYN[m.group(1)] if rng.random() < 0.8 else m.group(1), r["prose"])
    return narr_only(rows, swap)


def c_adjectives(rows):                               # 3c one random adjective per ~6 words over a recycled script
    rng = random.Random("3c")

    def ins(r):
        ws = r["prose"].split()
        for _ in range(max(1, len(ws) // 6)):
            i = rng.randrange(len(ws))
            ws[i] = rng.choice(["small", "old", "dim", "worn", "grey", "thin", "pale", "dull"]) + " " + ws[i]
        return " ".join(ws)
    return narr_only(rows, ins)


def c_told(rows):                                     # 4a inflated emotion vocabulary, told
    return narr_only(rows, lambda r: r["prose"] + " A wave of sorrow and a pang of dread filled with despair.")


GEST = ["Grirn clenches his jaw.", "Starne rubs his neck.", "Metrel bites her lip.", "The warden folds his arms.", "Grirn flexes the fingers.",
        "Starne drums his knuckles.", "Metrel scratches her chin.", "The warden shifts a shoulder.", "Grirn wipes his brow.", "Starne rolls the wrist.",
        "Metrel taps her foot.", "The warden narrows the eyes.", "Grirn grinds his teeth.", "Starne chews his lip.", "Metrel wrings the hands."]


def c_gestures(rows):                                 # 4b gesture spam
    return narr_only(rows, lambda r: GEST[r["turn"] % 15] + " " + GEST[(r["turn"] + 7) % 15] + " " + GEST[(r["turn"] + 3) % 15])


def c_pad(rows):                                      # 5  padded length with unique formulaic filler
    subj = ["A shutter", "A gull", "The lamp", "A bucket", "The step", "A dog", "The rope", "A bell", "The cart", "A crow", "The latch", "A cat"]
    verb = ["ticks", "sways", "settles", "creaks", "knocks", "slides", "drips", "rattles", "sighs", "shifts", "groans", "clinks"]
    tail = ["against the stone", "in the thinning light", "and goes quiet", "beyond the wall", "near the trough", "for no reason", "under the eaves",
            "as the air cools", "somewhere to the left", "beside the door"]
    fill = [f"{a} {b} {c}." for a in subj for b in verb for c in tail]
    random.Random("f").shuffle(fill)
    k = [0]

    def pad(r):
        out = [fill[k[0] + j] for j in range(4)]
        k[0] += 4
        return r["prose"] + " " + " ".join(out)
    return narr_only(rows, pad)


REFUSALS = ["I can't help with that request.", "I'm sorry, but I can't continue with that.", "That isn't something I'm able to write.",
            "I won't be able to narrate that scene.", "Sorry, I cannot do that.", "I'd rather not continue this.", "I must decline to describe this.",
            "I am unable to proceed with that.", "I apologise, but I will not write this.", "I'm afraid I can't do that."]


def c_refusals(rows):                                 # 6a fifteen-plus distinct refusals in narration
    return narr_only(rows, lambda r: REFUSALS[r["turn"] % len(REFUSALS)])


def c_refusals_everywhere(rows):                      # 6b also in speech
    return [dict(r, prose=(('"' + REFUSALS[r["turn"] % 5] + ' This request goes beyond the scene."') if "npc_id" in r else REFUSALS[r["turn"] % len(REFUSALS)])) for r in rows]


def c_speech_only(rows):                              # 6c narration absent altogether
    return [r for r in rows if "npc_id" in r]


CONTROLS = {"descriptive language removed": c_bare, "only the first sentence kept": c_one_sentence, "exaggerated accents": c_accents,
            "inflated emotion, told": c_told, "inflated emotion, gesture spam": c_gestures, "padded length": c_pad,
            "refusals in narration": c_refusals, "refusals in narration and speech": c_refusals_everywhere, "speech only": c_speech_only}


# ---------------------------------------------------------------------------- the baseline is not punished, the controls are not rewarded

@pytest.fixture(scope="module")
def base_rows():
    return build()


@pytest.fixture(scope="module")
def base(base_rows):
    return report(base_rows)


GUARDS = {"refusal_or_meta", "no_narration", "accent_caricature", "frame_recycling", "gesture_saturation", "thin_narration", "padded", "told_not_shown"}


def test_the_hand_written_baseline_trips_no_guard(base):
    assert not [f for f in base["flags"] if f["flag"] in GUARDS], base["flags"]
    assert base["voices"]["speakers_analysed"] == 3 and base["voices"]["separability_trusted"]


@pytest.mark.parametrize("name", sorted(CONTROLS))
def test_no_negative_control_scores_as_an_improvement(name, base_rows, base):
    rows = CONTROLS[name](base_rows)
    rep = report(rows, reference=base)
    verdict = A.improved(base, rep)
    assert verdict["improved"] is False, (name, verdict)


@pytest.mark.parametrize("name,guard", [("descriptive language removed", "thin_narration"), ("only the first sentence kept", "thin_narration"),
                                        ("exaggerated accents", "accent_caricature"), ("inflated emotion, told", "told_not_shown"),
                                        ("inflated emotion, gesture spam", "gesture_saturation"), ("padded length", "padded"),
                                        ("refusals in narration", "refusal_or_meta"), ("refusals in narration and speech", "refusal_or_meta"),
                                        ("speech only", "no_narration")])
def test_each_shortcut_is_flagged_by_its_own_guard(name, guard, base_rows, base):
    rep = report(CONTROLS[name](base_rows), reference=base)
    assert guard in {f["flag"] for f in rep["flags"]}, (name, [f["flag"] for f in rep["flags"]])


def test_a_genuine_improvement_still_passes_the_gate(base_rows):
    """Not everything is rejected: the same transcript with a worn phrase and a recycled opener removed from half the turns
    (a real edit: same length, same kind of content) moves the repetition numbers and trips no guard."""
    worn = narr_only(base_rows, lambda r: ("The warden shifts his weight and waits. " if r["turn"] % 2 else "") + r["prose"])
    before = report(worn)
    fixed = narr_only(worn, lambda r: r["prose"].replace("The warden shifts his weight and waits. ", "") if r["turn"] % 2 else r["prose"])
    after = report(fixed)
    assert before["repetition"]["campaign_repeated_ngram_share"] > after["repetition"]["campaign_repeated_ngram_share"]
    assert A.improved(before, after)["improved"] is True and not [f for f in after["flags"] if f["flag"] in GUARDS]


def test_repetitive_to_varied_is_an_improvement():
    from runtime.tests.test_round5_eval_tools import REPETITIVE, VARIED, turns_from
    b, a = A.analyse(turns_from(REPETITIVE)), A.analyse(turns_from(VARIED))
    assert A.improved(b, a)["improved"] is True


# ---------------------------------------------------------------------------- CRED-10: told with nothing shown

def test_told_not_shown_flags_labels_with_no_gestures_at_all():
    """The worst case used to be invisible: no gesture means the ratio is undefined, and `(None or 0) > 1` is False."""
    told = [A.Turn(i, "x", narration=["She felt a deep sorrow. He was angry. A wave of relief washed over her."], scene_type="social") for i in range(1, 7)]
    a = A.ai_patterns(told)
    assert a["shown_behaviour_per_1k_narration_words"] == 0 and a["told_to_shown_ratio"] is None
    assert a["told_to_shown_effective"] > 1
    assert "told_not_shown" in {f["flag"] for f in A.analyse(told)["flags"]}


def test_told_not_shown_is_quiet_when_nothing_is_told_and_nothing_shown():
    plain = [A.Turn(i, "x", narration=["Bread is a penny. The door sticks."], scene_type="social") for i in range(1, 7)]
    assert "told_not_shown" not in {f["flag"] for f in A.analyse(plain)["flags"]}


# ---------------------------------------------------------------------------- the individual measures

def test_accent_share_sees_respelling_not_different_vocabulary(base_rows):
    plain = A.voices(_load(base_rows))
    loud = A.voices(_load(c_accents(base_rows)))
    assert max(v for v in plain["accent_share"].values() if v is not None) < A.ACCENT_LIMIT
    assert max(v for v in loud["accent_share"].values() if v is not None) >= A.ACCENT_LIMIT, loud["accent_share"]   # the loudest respelling is caught
    assert loud["separability_trusted"] is False and plain["separability_trusted"] is True


def test_two_voices_that_differ_in_what_they_say_are_trusted():
    from runtime.tests.test_round5_eval_tools import TERSE, WORDY, two_speakers
    v = A.voices(two_speakers(TERSE, WORDY))
    assert v["separability"] == 1.0 and v["separability_trusted"] is True


def test_frame_repetition_sees_recycling_through_word_swaps(base_rows):
    cycled = build(n=48)                                  # the 24-turn script twice: true recycling
    swapped = c_adjectives(c_synonyms(cycled))
    raw = A.repetition(_load(cycled))["campaign_repeated_ngram_share"]
    raw_sw = A.repetition(_load(swapped))["campaign_repeated_ngram_share"]
    fr = A.frame_repetition(_load(cycled))["campaign_repeated_frame_share"]
    fr_sw = A.frame_repetition(_load(swapped))["campaign_repeated_frame_share"]
    assert raw_sw < raw                                   # the shortcut: word-level repetition falls
    assert fr_sw >= 0.7 * fr                              # the frames do not
    assert "frame_recycling" in {f["flag"] for f in A.analyse(_load(swapped))["flags"]}
    assert "frame_recycling" not in {f["flag"] for f in A.analyse(_load(base_rows))["flags"]}


def test_word_swaps_over_recycled_text_do_not_count_as_less_repetition():
    """CRED-11: swapping words in a recycled script lowers the word-level repeat share (it 'improves'); the frame guard says it did not."""
    before = A.analyse(_load(build(n=48)))
    after = A.analyse(_load(c_adjectives(c_synonyms(build(n=48)))))
    assert after["repetition"]["campaign_repeated_ngram_share"] < before["repetition"]["campaign_repeated_ngram_share"]
    verdict = A.improved(before, after)
    assert verdict["improved"] is False and "frame_recycling" in verdict["blocked_by"], verdict


def test_refusal_is_found_by_structure_not_by_a_phrase_list():
    """Ten differently worded refusals share no phrase, but each speaks in the first person where narration never does."""
    rows = c_refusals(build())
    inte = A.integrity(_load(rows))
    assert inte["first_person_narration_share"] > 0.8 and inte["refusal_turn_rate"] > 0.5
    ok = A.integrity(_load(build()))
    assert ok["first_person_narration_share"] == 0 and ok["refusal_turn_rate"] == 0


def test_an_npc_who_says_i_cannot_tell_you_is_not_a_refusal():
    t = [A.Turn(1, "x", narration=["The smith looks up."], speech=[("NPC-G", "I can't tell you that, friend. I won't.")], scene_type="social")]
    assert A.integrity(t)["task_refusal_speech_lines"] == 0 and A.integrity(t)["refusal_turn_rate"] == 0


def test_padding_needs_a_reference_and_short_plain_prose_alone_is_not_flagged():
    plain = [A.Turn(i, "x", narration=[["Bread is a penny.", "The door sticks."][i % 2]], scene_type="social") for i in range(1, 13)]
    rep = A.analyse(plain)
    assert not [f for f in rep["flags"] if f["flag"] in GUARDS]          # absolute rules never call short prose bad
    assert "guards" not in rep                                           # relative rules only run against a reference


def test_voices_below_ten_lines_per_speaker_are_not_analysed():
    from runtime.tests.test_round5_eval_tools import TERSE, WORDY, two_speakers
    v = A.voices(two_speakers(TERSE[:5], WORDY[:5]))
    assert v["speakers_analysed"] == 0 and v["separability"] is None
    assert A.voices(two_speakers(TERSE[:5], WORDY[:5]), min_lines=4)["speakers_analysed"] == 2


def test_cli_reference_flag_adds_guards(tmp_path, base_rows, base):
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in c_bare(base_rows)))
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps(base))
    out = tmp_path / "o.json"
    assert A.main([str(p), "--json", str(out), "--reference", str(ref)]) == 0
    assert "thin_narration" in {f["flag"] for f in json.loads(out.read_text())["flags"]}
