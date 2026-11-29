"""Offline quality PROXIES, computed from a `Session` record (see session.py). Pure functions: no runtime import, no I/O,
no randomness, so every metric is unit-tested on crafted sessions and the same record always yields the same numbers.

A proxy can fail a build; it cannot pass quality on its own (docs/proposals/gameplay_quality_v1.md, section 1). Every figure
here measures what the OFFLINE TEMPLATE NARRATOR and the engine's structured output do, not what a live model writes, and none
of it replaces human review. Rates carry Wilson 95% intervals where a denominator is small enough to matter.

Metric families (one function each, all returning plain dicts):
  repetition        n-gram and template reuse across turns and across NPCs
  voices            between-NPC vs within-NPC lexical and style distance
  initiative        NPC and faction initiated events per in-game day, and whether the player could see them
  consequences      share of player acts with a later observable effect, and time to first reference
  memory            callbacks offered and surfaced per session
  freedom           share of novel attempts adjudicated rather than refused or ignored
  pacing            scene length distribution, dead turns, time-per-turn
  progression       skill gains per day, plateau and grind detection
  combat            declared PENDING: combat does not exist yet (the measures are defined in the proposal, section 6)
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

METRICS_VERSION = 1

STOP = frozenset("""a an the and or but of to in on at for with from by as is are was were be been it its this that these those i me my
you your he she they them their his her we us our not no so if then than too very just do does did have has had will would can could
should may might shall about into over under up down out off again once here there when where how what who whom why which s t""".split())
TIME_WORDS = frozenset("earlier today ago day days yesterday last week weeks hour hours morning evening night noon pc".split())

# Kinds a player act can leave behind in the world: a reaction in someone's state or a record of what happened. Ambient
# bookkeeping (economy, agenda, rumour ticks) and the act's own events (utterance, transfer, roll) are deliberately excluded.
REACTION_KINDS = frozenset({"relate", "damage", "condition", "claim", "tell", "faction", "sentence", "thread_update", "promise",
                            "break_promise", "fulfil", "status_change", "complication", "learn", "heal"})
# Kinds that mark an NPC or a faction acting on its own account (not replying to the PC, not routine trade bookkeeping).
INITIATIVE_KINDS = frozenset({"agenda", "tell", "move", "learn", "schedule_fire", "faction", "life", "succession",
                              "promise", "fulfil", "break_promise", "sentence", "attempt", "author", "claim"})
WORLD_TICK_KINDS = frozenset({"advance", "rumor", "create_entity", "thread_update", "schedule_fire", "claim", "language"})
ACT_KINDS = frozenset({"utterance", "transfer", "roll", "attempt", "damage", "promise", "fulfil", "break_promise"})


# ----------------------------------------------------------------------------- small helpers

def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """Wilson score interval for k successes in n trials; None when n == 0."""
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def rate(k: int, n: int) -> dict:
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "wilson95": wilson(k, n)}


def _q(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    i = (len(s) - 1) * q
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return round(s[lo] + (s[hi] - s[lo]) * (i - lo), 3)


def _mean(xs) -> float | None:
    xs = list(xs)
    return round(sum(xs) / len(xs), 4) if xs else None


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def content_tokens(text: str) -> set[str]:
    return {t for t in tokens(text) if t not in STOP and t not in TIME_WORDS and not t.isdigit() and len(t) > 2}


def ngrams(toks: list[str], n: int) -> list[tuple]:
    return [tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)]


def turn_text(t: dict) -> str:
    return " ".join(s["text"] for s in t.get("segments", []))


def _name_patterns(entities: dict) -> list[re.Pattern]:
    """Longest-first patterns for every proper name, short name and role in the world, so a template written once for
    'the smith' and once for 'the gate warden' normalises to the same skeleton."""
    forms = set()
    for e in entities.values():
        for k in ("name", "short", "role"):
            v = (e.get(k) or "").strip()
            if len(v) > 2:
                forms.add(v.lower())
    out = []
    for f in sorted(forms, key=len, reverse=True):
        out.append(re.compile(rf"\b(?:the\s+)?{re.escape(f)}(?:'s)?\b"))
    return out


def skeleton(text: str, patterns: list[re.Pattern]) -> str:
    """The text with names and roles replaced by <N> and numbers by <#>: its template."""
    s = text.lower()
    for p in patterns:
        s = p.sub("<n>", s)
    s = re.sub(r"\d+", "<#>", s)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9<>#' ]", " ", s)).strip()


def _segments(sess: dict):
    """(turn index, kind, speaker, text) for every narrator segment with text."""
    for t in sess["turns"]:
        for s in t.get("segments", []):
            if s["text"].strip():
                yield t["i"], s["kind"], s.get("speaker"), s["text"].strip()


# ----------------------------------------------------------------------------- repetition

def repetition(sess: dict, n: int = 4, window: int = 10) -> dict:
    """Reuse of wording across turns (n-grams), of templates (names and roles masked), and of NPC lines across NPCs.
    All shares are 0 when nothing repeats and rise toward 1 as the text becomes a loop."""
    pats = _name_patterns(sess.get("entities", {}))
    turns = [t for t in sess["turns"] if turn_text(t).strip()]
    seen: set = set()
    hist: list[set] = []
    rep = tot = 0
    win_rates, half_rates = [], []
    for t in turns:
        grams = ngrams(tokens(turn_text(t)), n)
        if grams:
            r = sum(1 for g in grams if g in seen)
            rep, tot = rep + r, tot + len(grams)
            half_rates.append(r / len(grams))
            recent = set().union(*hist[-window:]) if hist else set()
            win_rates.append(sum(1 for g in grams if g in recent) / len(grams))
        seen.update(grams)
        hist.append(set(grams))
    mid = len(half_rates) // 2
    segs = list(_segments(sess))
    sk_seen: set = set()
    sk_rep = 0
    sk_all: list[str] = []
    by_kind: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for _i, kind, _spk, text in segs:
        sk = skeleton(text, pats)
        by_kind[kind][1] += 1
        if sk in sk_seen:
            sk_rep += 1
            by_kind[kind][0] += 1
        sk_seen.add(sk)
        sk_all.append(sk)
    cnt = Counter(sk_all)
    speech = [(spk, skeleton(txt, pats)) for _i, k, spk, txt in segs if k == "speech" and spk]
    who: dict[str, set] = defaultdict(set)
    for spk, sk in speech:
        who[sk].add(spk)
    shared_lines = sum(1 for _spk, sk in speech if len(who[sk]) >= 2)
    openers = [" ".join(sk.split()[:2]) for _i, k, _s, txt in segs if k == "narration" for sk in [skeleton(txt, pats)] if sk]
    full = Counter(skeleton(turn_text(t), pats) for t in turns)
    return {
        "turns_with_text": len(turns), "ngram": n,
        "ngram_reuse_share": round(rep / tot, 4) if tot else None,
        "ngram_reuse_window_mean": _mean(win_rates),
        "ngram_reuse_first_half": _mean(half_rates[:mid]), "ngram_reuse_second_half": _mean(half_rates[mid:]),
        "template_reuse": rate(sk_rep, len(segs)),
        "template_reuse_narration": rate(*by_kind["narration"]) if by_kind["narration"][1] else None,
        "template_reuse_speech": rate(*by_kind["speech"]) if by_kind["speech"][1] else None,
        "distinct_template_ratio": round(len(cnt) / len(segs), 4) if segs else None,
        "top_template_share": round(cnt.most_common(1)[0][1] / len(segs), 4) if segs else None,
        "top_template": cnt.most_common(1)[0][0] if segs else None,
        "cross_npc_shared_line_share": rate(shared_lines, len(speech)),
        "distinct_narration_openers": round(len(set(openers)) / len(openers), 4) if openers else None,
        "identical_turn_share": round(sum(c - 1 for c in full.values()) / len(turns), 4) if turns else None,
    }


# ----------------------------------------------------------------------------- voices

def _dist(counts: Counter, vocab: list[str], alpha: float = 0.5) -> list[float]:
    tot = sum(counts.values()) + alpha * len(vocab)
    return [(counts[w] + alpha) / tot for w in vocab]


def _jsd(p: list[float], q: list[float]) -> float:
    m = [(a + b) / 2 for a, b in zip(p, q)]

    def kl(a, b):
        return sum(x * math.log2(x / y) for x, y in zip(a, b) if x > 0)
    return (kl(p, m) + kl(q, m)) / 2


def voices(sess: dict, min_lines: int = 6) -> dict:
    """NPC voice distinctiveness: Jensen-Shannon distance between word distributions, between the two halves of one NPC's
    lines (within) against halves of different NPCs (between). Lines are split alternately so both halves span the session.
    voice_gap = between - within (bits): near 0 means the NPCs are no easier to tell apart than one NPC is from itself.
    Needs `min_lines` lines per NPC; with fewer than two eligible NPCs the figures are None, never zero. The vocabulary is the words
    that occur in two or more lines, so recurring habits of speech are compared and one-off content words are not."""
    lines: dict[str, list[str]] = defaultdict(list)
    for _i, kind, spk, text in _segments(sess):
        if kind == "speech" and spk:
            lines[spk].append(text.strip('"“” '))
    elig = {k: v for k, v in lines.items() if len(v) >= min_lines}
    out = {"npcs_speaking": len(lines), "npcs_eligible": len(elig), "min_lines": min_lines,
           "lines_per_npc": {k: len(v) for k, v in sorted(lines.items())}}
    if len(elig) < 2:
        return dict(out, voice_gap=None, voice_ratio=None, within_jsd=None, between_jsd=None, style_spread=None)
    halves = {k: (Counter(w for ln in v[0::2] for w in tokens(ln)), Counter(w for ln in v[1::2] for w in tokens(ln))) for k, v in elig.items()}
    # Habits, not one-off content: only words used in at least two different lines of the whole session carry the comparison.
    df = Counter(w for v in elig.values() for ln in v for w in set(tokens(ln)))
    vocab = sorted(w for w, c in df.items() if c >= 2)
    if not vocab:
        return dict(out, voice_gap=None, voice_ratio=None, within_jsd=None, between_jsd=None, style_spread=None)
    d = {k: (_dist(a, vocab), _dist(b, vocab)) for k, (a, b) in halves.items()}
    within = [_jsd(*d[k]) for k in d]
    between = [(_jsd(d[a][0], d[b][1]) + _jsd(d[b][0], d[a][1])) / 2 for a in d for b in d if a < b]
    wm, bm = sum(within) / len(within), sum(between) / len(between)
    means = [sum(len(tokens(ln)) for ln in v) / len(v) for v in elig.values()]
    mu = sum(means) / len(means)
    return dict(out, within_jsd=round(wm, 4), between_jsd=round(bm, 4), voice_gap=round(bm - wm, 4),
                voice_ratio=round(bm / wm, 3) if wm > 0 else None,
                style_spread=round(math.sqrt(sum((m - mu) ** 2 for m in means) / len(means)), 3))


# ----------------------------------------------------------------------------- initiative

def _actors(e: dict, prefixes) -> list[str]:
    return [p[0] for p in e.get("participants", []) if p[1] == "actor" and p[0].startswith(prefixes)]


def elapsed_days(sess: dict) -> float:
    ts = sess["turns"]
    return (ts[-1]["clock1"] - ts[0]["clock0"]) / 1440 if ts else 0.0


def initiative(sess: dict) -> dict:
    """Events an NPC or faction does on its own account, per in-game day. 'Initiated' = an NPC- or FAC- actor on an event
    kind in INITIATIVE_KINDS. Replies (utterance, relate, damage) and routine trade bookkeeping (economy, counted apart) are
    excluded. It also reports how many initiated events touched the PC, how many happened where the PC was (visible in
    principle) and how many NPC utterances were unprompted (no PC action that turn). `spontaneous` counts only events in
    turns where the player was not acting (waiting, travelling, looking): the part nothing the player did could have caused."""
    days = max(elapsed_days(sess), 1.0)
    init, ticks, in_scene, unprompted, spoke, touching, routine, spont = [], 0, 0, 0, 0, 0, 0, 0
    kinds: Counter = Counter()
    for t in sess["turns"]:
        pc_spoke = any(e["kind"] in ("utterance", "roll", "attempt") and sess["pc"] in _actors(e, ("PC-",)) for e in t["events"])
        for e in t["events"]:
            if e["kind"] in WORLD_TICK_KINDS and not _actors(e, ("NPC-", "FAC-")):
                ticks += 1
            if e["kind"] == "utterance" and _actors(e, ("NPC-",)):
                spoke += 1
                if not pc_spoke:
                    unprompted += 1
            if e["kind"] == "economy" and _actors(e, ("NPC-",)):
                routine += 1
            if e["kind"] in INITIATIVE_KINDS and _actors(e, ("NPC-", "FAC-")) and not _actors(e, ("PC-",)):
                init.append(e)
                kinds[e["kind"]] += 1
                touching += any(p[0] == sess["pc"] for p in e["participants"])
                spont += not _is_act(t, sess["pc"])      # in a turn where the player was not acting: nothing prompted it
                if e.get("loc") and e.get("loc") == t.get("pc_loc"):
                    in_scene += 1
    distinct_actors = len({a for e in init for a in _actors(e, ("NPC-", "FAC-"))})
    return {"elapsed_days": round(elapsed_days(sess), 3), "initiated_events": len(init),
            "initiated_per_day": round(len(init) / days, 3), "spontaneous_per_day": round(spont / days, 3),
            "initiated_touching_pc_per_day": round(touching / days, 3), "routine_trade_per_day": round(routine / days, 3), "by_kind": dict(kinds), "distinct_initiators": distinct_actors,
            "world_ticks_per_day": round(ticks / days, 3), "initiated_in_pc_scene": rate(in_scene, len(init)),
            "unprompted_npc_speech": rate(unprompted, spoke),
            "note": "per-day uses max(elapsed days, 1); a session shorter than a day understates the daily rate"}


# ----------------------------------------------------------------------------- consequences and memory

def _is_act(t: dict, pc: str) -> bool:
    return any(e["kind"] in ACT_KINDS and pc in _actors(e, ("PC-",)) for e in t["events"])


def _act_group(t: dict) -> str:
    ks = {e["kind"] for e in t["events"]}
    return "transaction" if "transfer" in ks else "attempt" if ks & {"roll", "attempt"} else "talk" if "utterance" in ks else "other"


def _non_pc(t: dict, pc: str) -> set:
    return {p[0] for e in t["events"] for p in e["participants"] if p[0] != pc and not p[0].startswith(("LOC-", "REG-"))}


def _memory_lines(t: dict) -> list[str]:
    m = t.get("memory") or {}
    return list(m.get("speaker") or []) + list(m.get("narrator") or [])


def consequences(sess: dict, min_overlap: int = 2) -> dict:
    """Of the PC's acts (talk, transaction, attempt), how many leave something observable LATER.
    immediate : a reaction-kind event in the same turn that involves a non-PC participant.
    state     : a later turn holds an event that names an act event in its `causes`, or a reaction-kind event sharing a non-PC
                participant with the act in a turn where the player was NOT acting (the world carried it on by itself).
    prose     : a later turn offers a memory line that shares >= min_overlap content words with the act's own wording.
    any_later = state or prose. Time to first reference is measured to the earliest of the two, in turns and in minutes.
    Acts that merely continue a conversation still count: a world that never reacts to talk scores low here, on purpose."""
    pc = sess["pc"]
    turns = sess["turns"]
    code_of: dict[str, int] = {}
    for idx, t in enumerate(turns):
        for e in t["events"]:
            if e.get("code"):
                code_of[e["code"]] = idx
    acts = [idx for idx, t in enumerate(turns) if _is_act(t, pc)]
    res = []
    for idx in acts:
        t = turns[idx]
        mine = {e["code"] for e in t["events"] if e.get("code")}
        who = _non_pc(t, pc)
        immediate = any(e["kind"] in REACTION_KINDS and {p[0] for p in e["participants"]} - {pc} for e in t["events"])
        desc = content_tokens(t["input"] + " " + " ".join(e.get("summary", "") for e in t["events"] if pc in _actors(e, ("PC-",))))
        first_state = first_prose = None
        for j in range(idx + 1, len(turns)):
            u = turns[j]
            later_act = _is_act(u, pc)               # a reaction inside another player act belongs to THAT act
            hit_state = any((set(e.get("causes", [])) & mine) or
                            (not later_act and e["kind"] in REACTION_KINDS and who & {p[0] for p in e["participants"]})
                            for e in u["events"])
            if hit_state and first_state is None:
                first_state = j
            if first_prose is None and any(len(content_tokens(ln) & desc) >= min_overlap for ln in _memory_lines(u)):
                first_prose = j
            if first_state is not None and first_prose is not None:
                break
        firsts = [x for x in (first_state, first_prose) if x is not None]
        j = min(firsts) if firsts else None
        res.append({"i": idx, "group": _act_group(t), "immediate": immediate, "state": first_state is not None,
                    "prose": first_prose is not None, "any_later": j is not None,
                    "turns_to_first": (j - idx) if j is not None else None,
                    "minutes_to_first": (turns[j]["clock1"] - t["clock1"]) if j is not None else None})
    n = len(res)
    out = {"acts": n, "immediate_effect": rate(sum(r["immediate"] for r in res), n), "later_state_effect": rate(sum(r["state"] for r in res), n),
           "later_prose_reference": rate(sum(r["prose"] for r in res), n), "any_later_effect": rate(sum(r["any_later"] for r in res), n),
           "median_turns_to_first_reference": _q([r["turns_to_first"] for r in res if r["turns_to_first"] is not None], 0.5),
           "median_minutes_to_first_reference": _q([r["minutes_to_first"] for r in res if r["minutes_to_first"] is not None], 0.5)}
    out["by_group"] = {g: rate(sum(r["any_later"] for r in res if r["group"] == g), sum(1 for r in res if r["group"] == g))
                       for g in sorted({r["group"] for r in res})}
    return out


def _age_days(line: str) -> float | None:
    m = re.match(r"\((\d+)\s+(day|days|week|weeks|month|months)\s+ago\)", line)
    if m:
        return int(m.group(1)) * {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30, "months": 30}[m.group(2)]
    return 0.0 if line.startswith("(earlier today)") or line.startswith("(today") else None


_MOVE_LINE = re.compile(r"^(?:\([^)]*\)\s*)?you (?:go|come|walk|head|travel|return) to\b", re.I)


def memory(sess: dict, min_overlap: int = 2) -> dict:
    """Memory callbacks. offered = turns whose contract carried at least one remembered line (a speaker's or the narrator's).
    surfaced = of those, turns whose rendered text shares >= min_overlap content words with a remembered line after names are
    masked, i.e. the memory showed up in what the player read. substantive = offered turns with a line that is not just 'you go
    to <place>' (a movement log is not a memory worth calling back). old = lines at least a day old. Offered is an engine property;
    surfaced is the proxy for 'the player can see it' and is expected to be low for the template narrator."""
    pats = _name_patterns(sess.get("entities", {}))
    turns = sess["turns"]
    offered = surfaced = substantive = 0
    ages, distinct = [], set()
    for t in turns:
        ml = _memory_lines(t)
        if not ml:
            continue
        offered += 1
        substantive += any(not _MOVE_LINE.match(ln) for ln in ml)
        distinct.update(skeleton(re.sub(r"^\([^)]*\)\s*", "", ln), pats) for ln in ml)
        ages += [a for a in (_age_days(ln) for ln in ml) if a is not None]
        said = content_tokens(skeleton(turn_text(t), pats).replace("<n>", " "))
        if any(len(content_tokens(skeleton(re.sub(r"^\([^)]*\)\s*", "", ln), pats).replace("<n>", " ")) & said) >= min_overlap for ln in ml):
            surfaced += 1
    nt = len(turns)
    return {"turns": nt, "offered_turns": offered, "offered_per_100_turns": round(100 * offered / nt, 2) if nt else None,
            "offered_substantive_per_100_turns": round(100 * substantive / nt, 2) if nt else None,
            "surfaced": rate(surfaced, offered), "surfaced_per_100_turns": round(100 * surfaced / nt, 2) if nt else None,
            "distinct_memory_templates": len(distinct), "old_line_share": rate(sum(1 for a in ages if a >= 1), len(ages))}


# ----------------------------------------------------------------------------- freedom

def outcome_of(t: dict) -> str:
    """adjudicated: the world rolled or recorded an attempt. refused: a refusal beat, a clarify or an error. ignored: the turn
    ran but changed nothing and refused nothing."""
    ks = {e["kind"] for e in t["events"]}
    if ks & {"roll", "attempt"}:
        return "adjudicated"
    if t.get("refused") or t.get("result") in ("clarify", "error"):
        return "refused"
    return "ignored"


def freedom(sess: dict) -> dict:
    """Of the free-form attempts the player tried (tagged novel by the script: no engine verb heads them), the share the
    world adjudicated. Impossible attempts count as adjudicated when the world rolled and let them fail: that is the freedom
    goal, not a defect. Wrongly parsed attempts show up as refused or ignored and are listed."""
    nov = [t for t in sess["turns"] if t.get("novel")]
    oc = [outcome_of(t) for t in nov]
    miss = [{"input": t["input"], "outcome": o, "verb": t.get("verb"), "family": t.get("family")} for t, o in zip(nov, oc) if o != "adjudicated"]
    by_tag: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for t, o in zip(nov, oc):
        by_tag[t["tag"]][1] += 1
        by_tag[t["tag"]][0] += o == "adjudicated"
    return {"novel_attempts": len(nov), "adjudicated": rate(oc.count("adjudicated"), len(nov)),
            "refused": rate(oc.count("refused"), len(nov)), "ignored": rate(oc.count("ignored"), len(nov)),
            "by_tag": {k: rate(v[0], v[1]) for k, v in sorted(by_tag.items())}, "not_adjudicated_examples": miss[:8]}


# ----------------------------------------------------------------------------- pacing

def is_dead(t: dict) -> bool:
    """A turn that gave the player nothing: the world refused it, or an action committed no event. Looking, inventory and
    gestures are prose-only by design and are never dead (as in benchmarks/narration_eval/run_offline.py)."""
    if t.get("result") in ("clarify", "error") or t.get("refused"):
        return True
    return t.get("verb") not in ("look", "inventory", "gesture", "") and not t["events"]


def pacing(sess: dict) -> dict:
    """Scene length (words per turn), dead turns, near-equal adjacent lengths, scene-type mix, and time per turn."""
    ts = sess["turns"]
    words = [len(tokens(turn_text(t))) for t in ts]
    dead = [t for t in ts if is_dead(t)]
    near = sum(1 for a, b in zip(words, words[1:]) if a and b and abs(a - b) <= 0.2 * max(a, b))
    mix = Counter(t.get("scene_type") or "unknown" for t in ts)
    tot = sum(mix.values())
    ent = -sum((c / tot) * math.log2(c / tot) for c in mix.values()) if tot else 0.0
    runs = best = cur = 0
    prev = None
    for t in ts:
        cur = cur + 1 if t.get("scene_type") == prev else 1
        best, prev = max(best, cur), t.get("scene_type")
    mins = [t["clock1"] - t["clock0"] for t in ts]
    sd = math.sqrt(sum((w - sum(words) / len(words)) ** 2 for w in words) / len(words)) if words else 0.0
    mw = sum(words) / len(words) if words else 0.0
    return {"turns": len(ts), "words_p10": _q(words, .1), "words_p50": _q(words, .5), "words_p90": _q(words, .9),
            "words_mean": round(mw, 2), "words_cv": round(sd / mw, 3) if mw else None,
            "short_turn_share": rate(sum(1 for w in words if w <= 8), len(words)),
            "near_equal_adjacent_share": rate(near, max(len(words) - 1, 0)),
            "dead_turns": rate(len(dead), len(ts)),
            "dead_examples": [{"input": t["input"], "verb": t.get("verb")} for t in dead[:6]],
            "scene_type_entropy_bits": round(ent, 3), "longest_same_scene_type_run": best,
            "minutes_per_turn_p50": _q(mins, .5), "zero_time_turn_share": rate(sum(1 for m in mins if m == 0), len(mins))}


# ----------------------------------------------------------------------------- progression

def progression(sess: dict, plateau_days: int = 3) -> dict:
    """Skill gains per in-game day from the `progress` events. Plateau: the last `plateau_days` full days gained nothing after
    earlier days did, or the final third of the days gained under a quarter of the first third's points. Grind: one skill earned
    more than half of all points while the player used several. Sessions under three days report span_too_short."""
    ev = [(t["day1"], e) for t in sess["turns"] for e in t["events"] if e["kind"] == "progress"]
    pts: Counter = Counter()
    skills: Counter = Counter()
    ranks, top_rank = 0, {}
    for d, e in ev:
        p = e.get("payload") or {}
        delta = int(p.get("delta", 1))
        pts[d] += delta
        skills[p.get("skill", "?")] += delta
        if int(p.get("rank", 0)) > top_rank.get(p.get("skill", "?"), 0):
            ranks, top_rank[p.get("skill", "?")] = ranks + 1, int(p.get("rank", 0))
    first = sess["turns"][0]["day0"] if sess["turns"] else 0
    last = sess["turns"][-1]["day1"] if sess["turns"] else 0
    span = last - first + 1
    series = [pts[d] for d in range(first, last + 1)]
    out = {"span_days": span, "progress_events": len(ev), "points": sum(pts.values()), "events_per_day": round(len(ev) / max(span, 1), 3),
           "points_per_day": round(sum(pts.values()) / max(span, 1), 3), "distinct_skills": len(skills), "rank_ups": ranks,
           "daily_points": series, "skill_points": dict(skills)}
    if span < 3:
        return dict(out, span_too_short=True, plateau=None, grind=None, longest_gap_days=None)
    gap = best = 0
    for v in series:
        gap = gap + 1 if v == 0 else 0
        best = max(best, gap)
    third = max(span // 3, 1)
    head, tail = sum(series[:third]), sum(series[-third:])
    tail_idle = sum(series[-plateau_days:]) == 0 and sum(series[:-plateau_days]) > 0
    top = max(skills.values()) / sum(skills.values()) if skills else 0.0
    return dict(out, span_too_short=False, plateau=bool(tail_idle or (head > 0 and tail < 0.25 * head)), tail_to_head_ratio=round(tail / head, 3) if head else None,
                grind=bool(len(skills) >= 3 and top > 0.5), top_skill_share=round(top, 3), longest_gap_days=best)


# ----------------------------------------------------------------------------- combat

COMBAT_PENDING = {"status": "pending", "why": "combat does not exist yet (D-register: no combat system)",
                  "measures_defined_in": "docs/proposals/gameplay_quality_v1.md section 6"}


def combat(_sess: dict) -> dict:
    return dict(COMBAT_PENDING)


# ----------------------------------------------------------------------------- all

def compute(sess: dict) -> dict:
    return {"repetition": repetition(sess), "voices": voices(sess), "initiative": initiative(sess), "consequences": consequences(sess),
            "memory": memory(sess), "freedom": freedom(sess), "pacing": pacing(sess), "progression": progression(sess),
            "combat": combat(sess)}
