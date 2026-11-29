"""Three triage fixes: a people's place-need is met until the PC LEAVES the place (not from arrival); "cannot lie" refuses
a false name but not "call me when ..."; "I wait until the next day/tomorrow morning" reaches the wait executor intact."""
import copy

import pytest

from runtime import mechanics as M, pacing as PACE, peoples as PEOP
from runtime.tests.test_peoples_traits import make, _play_fast  # noqa: F401  (autouse fixture)


# ---- T15 ----
def _need(g):
    return next(f for f in PEOP.SPECIES["wingfolk"]["traits"]["burdens"] if f["id"] == "roof_sick")["fx"][0]


def test_place_need_counts_from_departure_not_arrival():
    g = make(species="wingfolk")
    sett = g.region["settlements"][0]
    site = lambda k: next(s for s in sett["sites"] if s["kind"] == k)["id"]
    market, inn = site("market"), site("inn")
    g.play(f"I go to {g.state['entities'][market]['name']}")
    assert g.state["entities"][g.pc]["loc"] == market
    g.play("I wait 2 days")
    g.play(f"I go to {g.state['entities'][inn]['name']}")
    assert g.state["entities"][g.pc]["loc"] == inn
    assert PEOP.need_days(g.state, g.pc, _need(g), {"weaknesses": True}) == 0     # was 2: counted from arrival


def test_place_need_still_lapses_after_leaving_for_long():
    g = make(species="wingfolk")
    sett = g.region["settlements"][0]
    site = lambda k: next(s for s in sett["sites"] if s["kind"] == k)["id"]
    g.play(f"I go to {g.state['entities'][site('market')]['name']}")
    g.play(f"I go to {g.state['entities'][site('inn')]['name']}")
    g.play("I wait 3 days")
    assert PEOP.need_days(g.state, g.pc, _need(g), {"weaknesses": True}) > 0


# ---- T19 ----
@pytest.mark.parametrize("line,refused", [("Please call me when supper is ready.", False), ("Call me later.", False),
                                          ("Call me Morgan.", True), ("My name is Morgan.", True), ("CALL ME Morgan.", True),
                                          ("my name is morgan", True)])
def test_cannot_lie_refuses_only_a_false_name(line, refused):
    g = make(species="fae")
    got = PEOP.refuse_speech(g, line)
    assert (got is not None) == refused, got


def test_cannot_lie_lets_the_true_name_stand():
    g = make(species="fae")
    first = g.state["entities"][g.pc]["name"].split()[0]
    assert PEOP.refuse_speech(g, f"Call me {first}.") is None



@pytest.mark.parametrize("line,refused", [("My name is not Bob.", False), ("my name is not bob", False),
                                          ("My name's not Bob.", False), ("Call me Not.", False),
                                          ("My name is Bob.", True), ("My name is not {first}.", True),
                                          ("I am not called {first}.", True), ("My name is {first}.", False),
                                          ("My name is not Bob, my name is {first}.", False)])
def test_cannot_lie_reads_a_negated_name_as_a_denial(line, refused):
    """'My name is not Bob' asserts no name (`not` is not the name); denying one's own name is a known falsehood."""
    g = make(species="fae")
    first = g.state["entities"][g.pc]["name"].split()[0]
    assert first.lower() not in ("bob", "not")
    got = PEOP.refuse_speech(g, line.format(first=first))
    assert (got is not None) == refused, got


@pytest.mark.parametrize("line,refused", [("Do you think my name is Bob?", False), ('Bob told me, "My name is Bob."', False),
                                          ("She says her name is Bob, and that my name is Bob.", False),
                                          ("I said my name is Bob.", True), ("Do you know me? My name is Bob.", True),
                                          ("Is your name Bob? My name is not {first}.", True), ("Do you think my name is not {first}?", False)])
def test_cannot_lie_judges_only_the_pcs_own_assertions(line, refused):
    """Review: a question about one's name, or someone else's words reported, asserts nothing false; the PC's own
    claim does, wherever it sits in the line."""
    g = make(species="fae")
    first = g.state["entities"][g.pc]["name"].split()[0]
    assert first.lower() not in ("bob", "not")
    got = PEOP.refuse_speech(g, line.format(first=first))
    assert (got is not None) == refused, got


# ---- T26 ----
@pytest.fixture
def at_two_am(monkeypatch):
    monkeypatch.setattr(PACE, "due_interrupt", lambda *a, **k: None)
    g = make(seed="w26")
    now = g.state["clock"]
    g.play(f"I wait {(120 - now % 1440) % 1440} minutes")
    assert g.state["clock"] % 1440 == 120
    return g


@pytest.mark.parametrize("line", ["I wait until tomorrow morning.", "I wait until the next day.", "I wait until the next morning."])
def test_wait_until_next_day_reaches_tomorrow(at_two_am, line):
    g = at_two_am
    t0 = g.state["clock"]
    g.play(line)
    assert g.state["clock"] - t0 == 1740                  # 02:00 -> 07:00 the next day


def test_wait_until_morning_still_means_this_morning(at_two_am):
    g = at_two_am
    t0 = g.state["clock"]
    g.play("I wait until morning.")
    assert g.state["clock"] - t0 == 300


@pytest.mark.parametrize("line", ["I pay you back for the bread tomorrow", "I give you the coin for it tomorrow", "I pay you back on Friday"])
def test_a_deed_set_for_tomorrow_is_still_a_promise(line):
    # only until/till/til reach back over words ("until the next day"); "for the bread tomorrow" is still a deed set later
    import re
    from runtime import interpret as IN
    ws = re.findall(r"[a-z']+", line.lower())
    assert IN._promise([(ws, False)], ws) == "a deed set at a future time"


# ---- review: a denial is refused only when it can concern an open promise ----
def _holding(g, wording, cp_name="Marta"):
    import copy
    npc = next(p for p in g.world().present())
    st = copy.deepcopy(g.state)
    st["entities"][npc["id"]]["name"] = cp_name
    st["open_items"]["PRM-x"] = {"id": "PRM-x", "kind": "promise", "holder": g.pc, "counterparty": npc["id"], "status": "open",
                                 "wording": wording, "event_seq": 1}
    g.state = st
    return npc


@pytest.mark.parametrize("line,refused", [
    ("I never promised to buy a horse.", False),              # true: the promise held is another
    ("I didn't agree to sell you my sword.", False),
    ("I never promised you anything.", True),                 # general: it takes in the promise held
    ("I never agreed to that.", True),
    ("I never promised Marta anything.", True),               # the promisee, nothing particular
    ("I never promised to repay the copper.", True),          # the very thing promised
    ("We never swore to repaying anyone, ha. I have not promised.", True),
    ("I never promised Marta a horse.", False),
    ("I never promised to pay you back.", True),               # 'pay' is inside 'repay': the same promise in other words
    ("I never promised you any money.", True),                # money is what the promise is about
])
def test_cannot_lie_refuses_a_denial_only_of_an_open_promise(line, refused):
    g = make(species="fae")
    _holding(g, "I will repay Marta three copper by the new moon")
    got = PEOP.refuse_speech(g, line)
    assert (got is not None) == refused, got


@pytest.mark.parametrize("line,refused", [
    ("Are you saying I never promised to repay three copper?", False),        # a question asserts nothing
    ('Bob told me, "I never promised to repay three copper."', False),        # someone else's words, reported
    ("Did I ever say that? I never promised to repay three copper.", True),   # the PC's own claim after a question
    ("I said I never promised to repay three copper.", True),                 # the PC's own claim, reported by the PC
])
def test_cannot_lie_judges_only_the_pcs_own_promise_denials(line, refused):
    """Review: a promise denial is judged only where it is the PC's own assertion, as the name check is."""
    g = make(species="fae")
    _holding(g, "I will repay Marta three copper by the new moon")
    got = PEOP.refuse_speech(g, line)
    assert (got is not None) == refused, got


def test_cannot_lie_lets_any_denial_stand_with_no_open_promise():
    g = make(species="fae")
    assert PEOP.refuse_speech(g, "I never promised you anything.") is None


@pytest.mark.parametrize("line,same_as", [("I give {n} a hug lol", "I hug {n} lol"), ("I give {n} a quick hug", "I hug {n}"),
                                          ("I give {n} a smile", "I smile at {n}"), ("I give {n} a nod", "I nod at {n}")])
def test_giving_someone_a_hug_or_a_smile_is_the_gesture_not_a_handover(line, same_as):
    """Playtest: "I give Mira a hug lol" answered "Nothing changes hands." A hug, kiss, smile or nod given is that gesture:
    the line plays as the gesture itself would, with its own checks."""
    a, b = make(), make()
    n = next(iter(a.world().present()))["name"].split()[0]
    ra, rb = a.play(line.format(n=n)), b.play(same_as.format(n=n))
    assert "changes hands" not in ra.text
    assert ra.text == rb.text, (ra.text, rb.text)


@pytest.mark.parametrize("line,picks", [("I sell the barrel stave to the stallholder.", None), ("I sell the barrel to the stallholder.", None),
                                        ("I sell the barrel hoop to the stallholder.", "hoop"), ("I sell the hoop.", "hoop"),
                                        ("I sell the hoops.", "hoop"), ("I give Mira the table leg.", "leg")])
def test_a_carried_thing_is_named_by_its_head_noun(line, picks):
    """Review: a word the thing shares with something else ("barrel" of a barrel hoop) did not name it; "the barrel
    stave" picked the hoop and the trader made terms for a thing never offered."""
    from runtime import outcomes as OUTC
    g = make()
    st = copy.deepcopy(g.state)
    for iid, name in (("ITM-900001", "a barrel hoop"), ("ITM-900002", "a table leg")):
        st["entities"][iid] = {"id": iid, "type": "item", "name": name, "owner": g.pc}
        st["entities"][g.pc].setdefault("inventory", {})[iid] = 1
    g.state = st
    w = g.world()
    want = {"hoop": "ITM-900001", "leg": "ITM-900002", None: None}[picks]
    assert OUTC.carried_item(w, line) == want and OUTC.offered_item(w, line) == want


def test_wait_until_tomorrow_at_a_clock_time_reaches_tomorrows(at_two_am):
    g = at_two_am
    t0 = g.state["clock"]
    g.play("I wait until tomorrow at 9 pm.")
    assert g.state["clock"] - t0 == 1440 - 120 + 21 * 60  # 02:00 -> 21:00 the next day, not 21:00 today
