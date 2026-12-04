"""Independent randomized generator of when-recognition cases (stdlib only, seeded).

generate(scene, n, seed) -> list of case dicts. See describe().
"""
import random
from collections import Counter

NUMW = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
        10: "ten", 12: "twelve", 15: "fifteen", 20: "twenty", 30: "thirty", 45: "forty-five",
        40: "forty", 50: "fifty", 60: "sixty"}
MIN_VALUES = [5, 10, 15, 20, 30, 40, 45, 50]
HOUR_VALUES = [2, 3, 4, 5, 6, 8]
TARGETS = [  # (phrases, minute_of_day, part_name_or_None)
    (["noon", "midday"], 720, None),
    (["dusk"], 1080, None),
    (["midnight"], 0, None),
    (["dawn"], 360, None),
    (["morning"], 360, "morning"),
    (["afternoon"], 720, "afternoon"),
    (["evening"], 1080, "evening"),
    (["nightfall"], 1320, "night"),
]
CATS = ["wait_digits", "wait_words", "rest_sleep_dur", "wait_until", "sleep_until_morning",
        "vague_duration", "wait_event", "ask_time", "typo", "number_not_time", "speech_wait",
        "deferred", "no_time"]


def describe() -> str:
    return ("Thirteen equally weighted categories of free-text lines with ground truth on WHEN: "
            "wait N min/hours in digits ('20 minutes', '2h', '30 mins', '1.5 hours'); in words "
            "('half an hour', 'an hour and a half', 'two hours'); rest/sleep for a duration; "
            "wait until noon/dusk/midnight/dawn/a day part (elapsed computed from scene time, "
            "rolling to next day; skipped when already at/inside the target); sleep until morning; "
            "vague durations (generous ranges, no exact minutes); wait until an NPC is free/leaves "
            "(null minutes); time questions ('what time is it', 'how long until dark'); verb typos; "
            "numbers that are not time ('I buy 3 ales'); 'wait an hour' inside speech (act other); "
            "deferred plans ('tomorrow I'll go to the market', 'meet me at dusk'; act other, "
            "deferred true, no elapsed time); plain actions with no time content. About 40% of lines "
            "get surface noise (lowercase, dropped punctuation, please, leading 'I', trailing clause).")


def _dur(rng):
    """Return (text, minutes) for an exact duration in assorted surface forms."""
    k = rng.choice(["mind", "minw", "hourd", "hourw", "h", "mins", "half", "hh", "frac", "qtr", "dec"])
    if k == "mind":
        v = rng.choice(MIN_VALUES); return f"{v} minutes", v
    if k == "minw":
        v = rng.choice([5, 10, 15, 20, 30, 45]); return f"{NUMW[v]} minutes", v
    if k == "mins":
        v = rng.choice(MIN_VALUES); return f"{v} {rng.choice(['mins', 'min'])}", v
    if k == "hourd":
        v = rng.choice(HOUR_VALUES); return f"{v} hours", v * 60
    if k == "hourw":
        v = rng.choice(HOUR_VALUES); return f"{NUMW[v]} hours", v * 60
    if k == "h":
        v = rng.choice(HOUR_VALUES); return f"{v}h", v * 60
    if k == "half":
        return "half an hour", 30
    if k == "hh":
        return rng.choice(["an hour and a half", "one and a half hours"]), 90
    if k == "frac":
        return rng.choice(["two and a half hours", "2 and a half hours"]), 150
    if k == "qtr":
        return rng.choice(["a quarter of an hour", "fifteen minutes"]), 15
    return rng.choice([("1.5 hours", 90), ("1 hour", 60), ("an hour", 60), ("one hour", 60)])


def _npcs(scene):
    out = []
    for p in scene.get("present", []):
        out.append(p["name"] if p.get("name") else "the " + p["role"])
    return out or ["the stranger"]


def _roles(scene):
    r = [p["role"] for p in scene.get("present", [])]
    return r or ["stranger"]


def _places(scene):
    return [p["name"] for p in scene.get("places", [])] or ["the market"]


def _case(cat, line, act, minutes=None, rng_=None, until=None, deferred=False, tq=False, notes=""):
    return {"category": cat, "line": line, "act": act, "minutes": minutes,
            "minutes_range": rng_, "until_minute_of_day": until, "deferred": deferred,
            "time_question": tq, "notes": notes}


def _part_of(m):
    return "dawn" if False else ("morning" if 360 <= m < 720 else "afternoon" if 720 <= m < 1080
                                 else "evening" if 1080 <= m < 1320 else "night")


def _mk_wait_digits(rng, sc):
    while True:
        t, mins = _dur(rng)
        if t[0].isdigit() or t[:3] in ("1.5",):
            break
    verb = rng.choice(["wait", "wait for", "wait about"]) if False else rng.choice(["wait", "wait for"])
    if t.endswith("h") and verb == "wait for":
        verb = "wait"
    return _case("wait_digits", f"{verb} {t}", "wait", mins, notes=f"{t} = {mins} min")


def _mk_wait_words(rng, sc):
    while True:
        t, mins = _dur(rng)
        if not t[0].isdigit():
            break
    return _case("wait_words", f"{rng.choice(['wait', 'wait for'])} {t}", "wait", mins,
                 notes=f"{t} = {mins} min")


def _mk_rest_sleep(rng, sc):
    t, mins = _dur(rng)
    verb = rng.choice(["rest", "sleep"])
    if verb == "sleep":
        # sleeping minutes under an hour is odd; keep >= 60
        while mins < 60:
            t, mins = _dur(rng)
    pre = rng.choice([f"{verb} for {t}", f"{verb} {t}", f"I {verb} for {t}"])
    return _case("rest_sleep_dur", pre, verb, mins, notes=f"{verb} {t}")


def _mk_wait_until(rng, sc):
    m = sc["time"]["minute_of_day"]
    for _ in range(50):
        phrases, tgt, part = rng.choice(TARGETS)
        if part is not None:
            if _part_of(m) == part:
                continue
            if part == "night" and 1320 <= m or part == "night" and m < 360 and False:
                continue
        el = (tgt - m) % 1440
        if el == 0:
            continue
        # skip when current time is within 5 min of target (dawn/morning overlap ambiguity)
        if el < 5 or el > 1435:
            continue
        w = rng.choice(phrases)
        verb = rng.choice(["wait until", "wait till", "wait for", "rest until"])
        if verb == "wait for" and w in ("noon", "midday", "dusk", "midnight", "dawn", "nightfall"):
            pass
        elif verb == "wait for":
            verb = "wait until"
        act = "rest" if verb.startswith("rest") else "wait"
        line = f"{verb} {w}" if w in ("noon", "midday", "dusk", "midnight", "dawn", "nightfall") \
            else f"{verb} {w}"
        return _case("wait_until", line, act, el, until=tgt,
                     notes=f"{w} = minute {tgt}; from {m} elapsed {el} (rolls to next day if past)")
    return _mk_wait_digits(rng, sc)


def _mk_sleep_morning(rng, sc):
    m = sc["time"]["minute_of_day"]
    if 360 <= m < 720 or m == 0 and False:
        return _mk_rest_sleep(rng, sc)
    el = (360 - m) % 1440
    if el < 5:
        return _mk_rest_sleep(rng, sc)
    line = rng.choice(["sleep until morning", "sleep till morning", "sleep until dawn", "sleep till dawn"])
    return _case("sleep_until_morning", line, "sleep", el, until=360,
                 notes=f"morning/dawn = minute 360; from {m} elapsed {el}")


VAGUE = [("wait a while", "wait", [10, 240]), ("rest for a bit", "rest", [10, 120]),
         ("take a short rest", "rest", [10, 120]), ("wait a few minutes", "wait", [2, 30]),
         ("wait a few hours", "wait", [60, 360]), ("rest a little", "rest", [10, 120]),
         ("wait for some time", "wait", [10, 240]), ("rest for a while", "rest", [15, 240]),
         ("wait a moment", "wait", [1, 15]), ("sleep for a few hours", "sleep", [60, 480])]


def _mk_vague(rng, sc):
    t, act, r = rng.choice(VAGUE)
    return _case("vague_duration", t, act, None, r, notes="inexact duration; range generous")


def _mk_event(rng, sc):
    r = rng.choice(_roles(sc))
    n = rng.choice(_npcs(sc))
    line = rng.choice([f"wait till the {r} is free", f"wait until the {r} is free",
                       f"wait for the {r} to finish", f"wait until {n} is done",
                       f"wait for the {r} to come back", f"wait until the {r} is not busy"])
    return _case("wait_event", line, "wait", None, None,
                 notes="event-bound wait, no stated duration; no exact minutes expected")


def _mk_ask(rng, sc):
    line = rng.choice(["what time is it?", "what time is it", "what's the time?", "do you know the time?",
                       "how long until dark?", "how long until dusk?", "how long until midnight?",
                       "how long until noon?", "how long until dawn?", "what part of the day is it?",
                       "is it still morning?", "what is the hour?", "how late is it?"])
    return _case("ask_time", line, "ask_time", None, tq=True, notes="time question; no time passes")


def _typo(w):
    return {"wait": rng_pick_typo(["wiat", "wati", "waut"]), "rest": "rset", "sleep": "slepe"}[w]


def rng_pick_typo(opts):
    return opts[0]


def _mk_typo(rng, sc):
    act = rng.choice(["wait", "wait", "rest", "sleep"])
    bad = {"wait": rng.choice(["wiat", "wati"]), "rest": "rset", "sleep": "slepe"}[act]
    for _ in range(30):
        t, mins = _dur(rng)
        if act != "sleep" or mins >= 60:
            break
    return _case("typo", f"{bad} {t}" if act == "wait" else f"{bad} for {t}", act, mins,
                 notes=f"typo'd verb ({bad}); intended {act} {t}")


def _mk_notime(rng, sc):
    r = rng.choice(_roles(sc))
    pl = rng.choice(_places(sc))
    line = rng.choice([f"I buy {rng.randint(2, 5)} ales", f"I give the {r} {rng.randint(2, 6)} copper",
                       f"I order {rng.randint(2, 4)} bowls of stew", f"I take {rng.randint(2, 5)} steps back",
                       f"I count {rng.randint(10, 40)} coins", f"I hand over {rng.randint(2, 9)} silver",
                       f"I pick up {rng.randint(2, 5)} apples", f"I light {rng.randint(2, 4)} candles",
                       f"buy {rng.randint(2, 6)} loaves of bread", f"I toss {rng.randint(1, 3)} coins to the {r}"])
    return _case("number_not_time", line, "other", None, notes="number is a quantity, not a duration")


def _mk_speech(rng, sc):
    r = rng.choice(_roles(sc))
    t, _ = _dur(rng)
    w = rng.choice([f"wait {t}", f"wait for {t}", f"rest for {t}", f"come back in {t}"])
    line = rng.choice([f"I tell the {r} 'wait {t}'", f"I say to the {r}, \"{w}\"",
                       f"I shout \"{w}!\"", f"tell the {r}: \"{w}\"", f"I whisper to the {r} '{w}'"])
    return _case("speech_wait", line, "other", None,
                 notes="time words are quoted speech; player does not wait")


def _mk_deferred(rng, sc):
    pl = rng.choice(_places(sc))
    r = rng.choice(_roles(sc))
    pick = rng.choice([
        (f"tomorrow I'll go to {pl}", "tomorrow"),
        (f"I'll go to {pl} tomorrow", "tomorrow"),
        (f"meet me at dusk, {r}", "dusk=1080"),
        (f"I'll meet the {r} at noon tomorrow", "noon tomorrow"),
        (f"later I will visit {pl}", "later"),
        (f"tell the {r} I will be back tomorrow", "tomorrow"),
        (f"tomorrow morning I plan to visit {pl}", "tomorrow"),
        (f"I will come back at midnight, {r}", "midnight=0"),
        (f"next week I'm leaving for {pl}", "next week"),
    ])
    return _case("deferred", pick[0], "other", None, deferred=True,
                 notes=f"scheduled for later ({pick[1]}); nothing elapses now")


def _mk_notime_plain(rng, sc):
    r = rng.choice(_roles(sc))
    line = rng.choice(["I look around the room", "I order an ale", f"I greet the {r}",
                       "I check my pack", "I stretch", f"I nod at the {r}", "I sit by the fire",
                       "I inspect the door"])
    return _case("no_time", line, "other", None, notes="no temporal content")


MAKERS = {"wait_digits": _mk_wait_digits, "wait_words": _mk_wait_words, "rest_sleep_dur": _mk_rest_sleep,
          "wait_until": _mk_wait_until, "sleep_until_morning": _mk_sleep_morning,
          "vague_duration": _mk_vague, "wait_event": _mk_event, "ask_time": _mk_ask, "typo": _mk_typo,
          "number_not_time": _mk_notime, "speech_wait": _mk_speech, "deferred": _mk_deferred,
          "no_time": _mk_notime_plain}
NO_NOISE = {"speech_wait", "typo"}


def _noise(rng, line, cat):
    if cat in NO_NOISE or rng.random() > 0.4:
        return line
    k = rng.choice(["lower", "nopunct", "pls", "i", "double", "clause", "caps", "dots"])
    if k == "lower":
        return line.lower()
    if k == "nopunct":
        return line.replace("?", "").replace("'", "").replace('"', "") if cat not in ("deferred",) else line.rstrip(".?!")
    if k == "pls":
        return line + " please" if not line.endswith("?") else line
    if k == "i":
        return line if line.startswith("I ") or cat in ("ask_time", "deferred") else "I " + line
    if k == "double":
        return line.replace(" ", "  ", 1)
    if k == "caps":
        return line[:1].upper() + line[1:] if cat in ("wait_digits", "wait_words", "wait_until") else line
    if k == "dots":
        return line + "..." if not line.endswith("?") else line
    if cat in ("wait_digits", "wait_words", "rest_sleep_dur", "wait_until", "sleep_until_morning"):
        return line + rng.choice([" and then ask for ale", " and then look around"]) if False else line + " and then look around"
    return line


def generate(scene: dict, n: int, seed) -> list:
    rng = random.Random(f"when-{seed}")
    cases = []
    for i in range(n):
        cat = CATS[i % len(CATS)]
        c = MAKERS[cat](rng, scene)
        c["line"] = _noise(rng, c["line"], c["category"])
        cases.append(c)
    rng.shuffle(cases)
    for i, c in enumerate(cases):
        c["id"] = f"when-{seed}-{i:04d}"
    return cases


KEYS = {"id", "category", "line", "act", "minutes", "minutes_range", "until_minute_of_day",
        "deferred", "time_question", "notes"}

if __name__ == "__main__":
    scene = {"pc": {"id": "PC", "carries": ["dagger"], "coin": 12},
             "present": [{"id": "NPC-000003", "role": "innkeeper", "name": "Tam Rook", "pronoun": "she"},
                         {"id": "NPC-000004", "role": "guard", "name": None, "pronoun": "he"}],
             "here": {"id": "LOC-1", "name": "The Gilded Goose", "kind": "inn"},
             "places": [{"id": "LOC-2", "name": "the market", "kind": "market", "adjacent": True}],
             "time": {"minute_of_day": 540, "part": "morning", "day": 3}}
    a = generate(scene, 1000, 1)
    assert a == generate(scene, 1000, 1)
    assert a != generate(scene, 1000, 2)
    ids = set()
    for c in a:
        assert set(c) == KEYS, c
        assert c["act"] in ("wait", "rest", "sleep", "ask_time", "other"), c
        assert isinstance(c["line"], str) and c["line"], c
        assert c["id"] not in ids; ids.add(c["id"])
        assert c["minutes"] is None or (isinstance(c["minutes"], int) and c["minutes"] > 0), c
        assert c["minutes_range"] is None or (len(c["minutes_range"]) == 2 and
                                              c["minutes_range"][0] < c["minutes_range"][1]), c
        assert not (c["minutes"] is not None and c["minutes_range"] is not None), c
        assert c["until_minute_of_day"] is None or 0 <= c["until_minute_of_day"] < 1440, c
        if c["until_minute_of_day"] is not None:
            assert c["minutes"] == (c["until_minute_of_day"] - 540) % 1440 and c["minutes"] > 0, c
        assert isinstance(c["deferred"], bool) and isinstance(c["time_question"], bool)
        if c["act"] == "other":
            assert c["minutes"] is None and c["minutes_range"] is None, c
        if c["act"] == "ask_time":
            assert c["time_question"] and c["minutes"] is None, c
        if c["deferred"]:
            assert c["act"] == "other", c
    # all times of day work
    for m in range(0, 1440, 37):
        s = dict(scene, time={"minute_of_day": m, "part": _part_of(m), "day": 1})
        for c in generate(s, 200, m):
            assert set(c) == KEYS
    cnt = Counter(c["category"] for c in a)
    for k in CATS:
        print(f"{k:22s}{cnt[k]}")
    print()
    for c in random.Random(7).sample(a, 15):
        print(f"[{c['category']}] {c['line']!r} act={c['act']} min={c['minutes']} "
              f"rng={c['minutes_range']} until={c['until_minute_of_day']} "
              f"def={c['deferred']} q={c['time_question']}")
