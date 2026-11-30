"""Conversation realism, step 1 (MA-013, MA-014, MA-023): the NPC line realiser.

The plan decides what and why; voice.realise says it as this person, first person, from the plan's slots. Checked as
structure: no engine brief or rationale is spoken, plans that agree to nothing carry no assent wording, each speaker's
lines are told apart from the others', the same text is shown, held and recorded, and closing lines do not repeat."""
import collections
import math
import re

import pytest

from runtime import llm, narration as N, speech as SP, turn, voice as VO
from runtime.psychology import PS
from runtime.tests.test_p01_narration import BRIEF, NOW

LINES_A = {"greet": "Hello, how are you today?", "favour": "Would you look after my bag for a little while?",
           "insult": "You're a dim-witted old goat.", "thanks": "Thank you kindly for that.",
           "news": "Did you hear? A barn burned on the east road last night.", "haggle": "Could you knock a copper off the price?",
           "invite": "Come and have supper with me this evening?", "work": "Is there any work going for me?",
           "lend": "Could you lend me three copper for a week?", "teach": "Would you teach me what you know?",
           "family": "Have you got family hereabouts?", "secret": "What are you keeping from everyone?",
           "joke": "A pig walked into the tavern and ordered nothing. Ha!", "warn": "Be careful, there are cutpurses in the square."}
LINES_B = {"greet": "Good evening to you.", "favour": "Can you carry this sack up to the gate for me?",
           "insult": "What a pathetic excuse for a worker.", "thanks": "I'm grateful for your help.",
           "news": "Terrible news: the ferry sank with three aboard.", "haggle": "Too dear. Would you take less?",
           "invite": "Will you walk with me to the fair tomorrow?", "work": "Do you need a hand with anything?",
           "lend": "Can I borrow two copper till market day?", "teach": "Can you show me your trade?",
           "family": "Are you married?", "secret": "You're hiding something, aren't you?",
           "joke": "I'd tell you a joke about the bridge, but you'd never get over it.", "warn": "Mind yourself, the river's rising fast."}


def game(seed="rz1"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def npcs(g):
    return [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"]


def spoken(w, npc_id, text, turn_no=7, history=()):
    p = SP.plan(w, npc_id, text, text, turn_no, list(history))
    pl = dict(p.to_dict(), speaker=npc_id)
    return pl, SP.scripted_line(pl).strip('"')


@pytest.fixture(scope="module")
def corpus():
    out = []
    for seed in ("rz1", "rz2"):
        g = game(seed)
        w = g.world()
        for e in npcs(g):
            for gen, lines in (("A", LINES_A), ("B", LINES_B)):
                for sit, text in lines.items():
                    pl, line = spoken(w, e["id"], text)
                    out.append({"spk": f"{seed}:{e['id']}", "gen": gen, "sit": sit, "plan": pl, "line": line})
    return out


_BRIEF_MARKS = re.compile(r"\bthe PC\b|\bby nature\b|a yes from|\bthemself\b|\bthey (?:hold|are cold|cannot spare)\b|"
                          r"\bnothing is agreed until then\b|\bmakes no promise\b|\bresponds (?:honestly|briefly)\b", re.I)


def test_no_engine_brief_is_spoken(corpus):
    """MA-013: the brief is the engine's private note. No line carries its stage directions, its third-person verb as the
    opening word, or a decision's rationale ('declines, because they ... are cold by nature')."""
    reasons = {v for v in list(PS["reason_phrases"].values()) + list(PS.get("reason_phrases_neg", {}).values())
               if re.search(r"\b(?:they|their|them|nature)\b", v)}       # the rationale as the engine words it, about the speaker
    bad = []
    for x in corpus:
        pl, line = x["plan"], x["line"]
        say = pl.get("say", "")
        head = say.split()[0].strip(",:").lower() if say and say[:1].islower() else ""
        first = line.split()[0].strip(",.:!?").lower() if line.split() else ""
        if _BRIEF_MARKS.search(line) or (head and head.endswith("s") and first == head) or any(r in line for r in reasons) \
                or (say[:1].islower() and re.search(r"(?:^|[.!?,]\s+)" + re.escape(say[:24]), line, re.I)):
            bad.append((pl["act"], say[:60], line))
    assert not bad, bad[:5]


def test_every_line_is_said_in_the_first_person(corpus):
    """Self-descriptions are 'I', not 'is the smith at ...'; the listener is 'you'."""
    for x in corpus:
        pl, line = x["plan"], x["line"]
        if pl["act"] == "answer" and pl.get("say", "").startswith("is the "):
            assert re.match(r"(?:\W*\w+[,.]?\s+){0,4}(?:I'm|I am|we're)\b", line), line


def _assent_re():
    """An assent lexicon of the test's own: the narration plan checks' classes plus everyday agreement words."""
    words = set(N.PC_["assent_anywhere"]) | {"fair enough", "could be", "of course", "gladly", "sure", "all right", "alright", "yes",
                                             "deal", "agreed", "very well", "happy to", "count me in"}
    opener = "|".join(re.escape(x) for x in sorted(N.PC_["assent_openers"], key=len, reverse=True))
    anywhere = "|".join(re.escape(x) for x in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?:^|[.!?]\s+)\W*(?:{opener})(?![\w'])|(?<![\w'])(?:{anywhere})(?![\w'])", re.I)


ASSENT = _assent_re()


def test_assent_detector():
    for yes in ("Fair enough.", "Aye, done.", "Sure, why not.", "All right then.", "The loaf is yours.", "Could be."):
        assert not VO.assent_free(yes) and ASSENT.search(yes), yes
    for no in ("No.", "I'll not promise anything.", "Not today, friend.", "Everyone here knows it.", "I can't spare it."):
        assert VO.assent_free(no) and not ASSENT.search(no), no


def test_realiser_tables_hold_no_assent_where_the_plan_agrees_to_nothing():
    """Data-level: every wording the realiser may choose for a refusal, an evasion, a non-commitment, small talk or a
    decline is free of agreement, before any guard runs."""
    A = VO.RZ["acts"]
    def walk(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)
    tables = [A[a] for a in VO.NO_ACTS + ("small_talk",) if a in A] + [A["acknowledge"], A["decide"]["decline"],
                                                                          A["decide"]["condition"], VO.RZ["openers"],
                                                                          VO.RZ["fillers"], VO.RZ["asides"], VO.RZ["address"]]
    bad = [t for tb in tables for t in walk(tb) if ASSENT.search(t)]
    assert not bad, bad


def test_plans_that_agree_to_nothing_carry_no_assent(corpus):
    """MA-014: a refusal, a deferral, an evasion, a non-commitment or small talk is never worded as agreement. Uses the
    narration plan checks' own assent classes (narration._assents, check_plans) and the realiser's polarity."""
    seen = collections.Counter()
    for x in corpus:
        pl, line = x["plan"], x["line"]
        pol = VO.polarity(pl)
        seen[pol] += 1
        if pol in ("no", "open", "condition"):
            assert not ASSENT.search(line), (pl["act"], pl.get("say"), line)
            if N.refuses(pl):
                assert N._assents(line) is None, (pl["act"], line)
                seg = [N.P.Segment("speech", f'"{line}"', "b1", pl["speaker"], "model")]
                assert not N.check_plans(seg, [{"id": "b1", "speaker": pl["speaker"], "speech": pl}]), line
    assert seen["no"] and seen["open"]
    inv = [x for x in corpus if x["sit"] == "invite"]
    assert inv and all(VO.polarity(x["plan"]) != "yes" and not ASSENT.search(x["line"]) for x in inv)


def test_terms_keep_their_sum_and_ask_for_a_yes():
    """Terms a yes would bind are said with their figures and the consent they need; nothing else is promised."""
    g = game("rz3")
    w = g.world()
    hits = 0
    for e in npcs(g):
        sells = SP.ECON["role_sells"].get(e.get("role"), [])
        if not sells:
            continue
        pl, line = spoken(w, e["id"], f"Would you sell me one {sells[0].replace('_', ' ')}?")
        if pl["act"] != "offer_terms":
            continue
        hits += 1
        assert set(re.findall(r"\d+", line)) >= set(re.findall(r"\d+", pl["say"].split(";")[0])), (pl["say"], line)
        assert re.search(r"\byes\b", line, re.I) and "?" not in line, line
    assert hits


def _grams(t, n=3):
    t = f" {t.lower()} "
    return collections.Counter(t[i:i + n] for i in range(len(t) - n + 1))


def _cos(a, b):
    num = sum(v * b.get(k, 0) for k, v in a.items())
    da, db = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    return num / (da * db) if da and db else 0.0


def test_speakers_are_told_apart_without_names(corpus):
    """MA-023: a reader who sees one battery of a speaker's lines (names, numbers and the plan's own content words
    masked) picks the same speaker out of the others' second battery well above chance."""
    def anon(x):
        line = re.sub(r"\d+", "N", x["line"])
        for word in set(re.findall(r"[A-Z][a-z]+", x["plan"].get("say", "") + " " + x["plan"].get("name", ""))):
            line = line.replace(word, "X")
        return line
    by = collections.defaultdict(lambda: {"A": [], "B": []})
    for x in corpus:
        by[x["spk"]][x["gen"]].append(anon(x))
    keys = sorted(by)
    prof = {k: _grams(" || ".join(by[k]["A"])) for k in keys}
    hits = 0
    for k in keys:
        q = _grams(" || ".join(by[k]["B"]))
        best = max(keys, key=lambda j: (_cos(q, prof[j]), j))
        hits += best == k
    assert len(keys) >= 15 and hits / len(keys) >= 4 / len(keys) + 0.2, (hits, len(keys))


def test_most_lines_are_not_another_speakers(corpus):
    """MA-023: the same words for the same situation from two different people are the exception, not the rule."""
    norm = lambda q: re.sub(r"\b[A-Z][a-z]+\b", "N", re.sub(r"\d+", "#", q))   # noqa: E731
    who = collections.defaultdict(set)
    for x in corpus:
        who[norm(x["line"])].add(x["spk"])
    shared = sum(1 for x in corpus if len(who[norm(x["line"])]) > 1)
    assert shared / len(corpus) < 0.3, shared / len(corpus)


def test_idiolect_is_individual_and_never_self_contradictory():
    """Separate dimensions, derived from traits; a curt speaker never has long sentences, a warm one is never wary
    (MA-052), and the card the model sees agrees with the idiolect the realiser uses."""
    g = game("rz4")
    w = g.world()
    ids = []
    for e in npcs(g):
        idi = VO.idiolect(e, w)
        pr = VO.profile(e, w)
        assert set(idi) >= {"vocabulary", "construction", "directness", "formality", "humour", "disclosure", "initiative",
                            "conflict", "habit"}
        assert not (pr["register"] == "curt" and pr["sentences"] == "long")
        assert not (pr["register"] == "warm" and pr["stance"].startswith("wary"))
        assert {"clipped": "short", "plain": "medium", "flowing": "long"}[idi["construction"]] == pr["sentences"]
        ids.append(tuple(idi[k] for k in ("register", "directness", "formality", "humour", "disclosure", "conflict", "construction")))
    assert len(set(ids)) >= len(ids) * 0.6


def test_the_shown_line_is_the_recorded_line_and_closing_lines_vary():
    """AG-2: offline, the scripted line, the held line (said_line) and the utterance recorded are one text. A talk the
    NPC has closed is not answered with one stock line ('I've work to do.' x73): repeats are bounded."""
    g = game("rz5")
    g.play("go to the market")
    npc = next(e for e in npcs(g) if e.get("role") == "stallholder")
    g.play("talk to the stallholder")
    lines = []
    for i in range(36):
        r = g.play(f'"Tell me something, anything at all? Question {i}."' if i % 2 else '"What else can you tell me about this town?"')
        q = " ".join(re.findall(r'"([^"]*)"', r.text.split("\n\n", 1)[-1]))
        u = [x for x in g.store.utterances(npc["id"], g.pc) if x["speaker"] == npc["id"]]
        if q and u:
            assert u[-1]["text"] in q or q in u[-1]["text"], (q, u[-1]["text"])
            lines.append(q)
    assert len(lines) >= 20
    top = collections.Counter(lines).most_common(1)[0][1]
    assert top <= max(4, len(lines) // 4), collections.Counter(lines).most_common(3)


def test_pragmatic_replies_are_realised_not_read_out():
    """The replies to jokes, teases, warnings, news and invitations (speech.pragmatic_reply) each have their own wording in
    the realiser; none falls back to the brief, and a declined invitation carries no assent."""
    acts = {"banter", "laugh", "concern", "thank", "accept_invitation", "decline_invitation"}
    assert acts <= set(VO.RZ["acts"])
    known = set(VO.RZ["acts"]["acknowledge"]) | set(VO.RZ["acts"]["refuse"]) | set(VO.RZ["acts"]["laugh"])
    assert set(SP._PRAG_KIND.values()) <= known
    for act, say in (("decline_invitation", "declines politely; they hardly know the PC"), ("laugh", "laughs at the joke"),
                     ("concern", "is troubled by the news and asks to hear the rest of it")):
        line = SP.scripted_line({"speaker": "NPC-9", "act": act, "say": say, "max_words": 20}).strip('"')
        assert not line.lower().startswith(say.split()[0]) and "the PC" not in line, line
        if act == "decline_invitation":
            assert not ASSENT.search(line), line
