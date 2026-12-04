"""What / when / where / why / how (2026-12-02): the engine does what the line says, from its own truth.

Each case is played in a seeded scene from benchmarks/w5_eval/scene.py; the 1000-prompt randomized runs are
benchmarks/w5_eval/run.py."""
import pytest

from benchmarks.w5_eval import scene as S
from runtime import intent as I


def inv(g):
    return g.state["entities"][g.pc].get("inventory") or {}


def at_here(g):
    return g.state["entities"][g.state["entities"][g.pc]["loc"]].get("inventory") or {}


# ---------- when ----------

@pytest.mark.parametrize("line,minutes", [("wait fifteen minutes", 15), ("wait for a quarter of an hour", 15), ("rest forty-five minutes", 45),
                                          ("wait 1.5 hours", 90), ("wait three quarters of an hour", 45), ("rest for a while", 30),
                                          ("wait a short while", 15), ("wait 2h", 120), ("wait an hour and a half", 90)])
def test_spoken_durations(line, minutes):
    assert I._duration(line) == (minutes, None)


@pytest.mark.parametrize("typo,fixed", [("wiat 2h", "wait 2h"), ("wati fifteen minutes", "wait fifteen minutes"), ("slepe for 1 hour", "sleep for 1 hour")])
def test_wait_verb_typos(typo, fixed):
    assert I.fix_typos(typo) == fixed


def test_how_long_until_dark_is_answered_from_the_calendar():
    g, _ = S.build(0)
    c0 = g.state["clock"]
    r = g.play("how long until dark?")
    assert r.kind == "turn" and "until dark" in r.text and g.state["clock"] == c0


# ---------- where ----------

def test_a_place_name_with_one_slip_is_that_place():
    g, sc = S.build(3)
    name = next(p["name"] for p in sc["places"] if p["name"] == "South Gate")
    g.play(f"I go to {name[:-3]}{name[-2]}{name[-3]}{name[-1]}")
    assert g.state["entities"][g.pc]["loc"] == next(p["id"] for p in sc["places"] if p["name"] == name)


@pytest.mark.parametrize("line", ["seek out the stallholder", "go and find the stallholder", "head off to find the stallholder"])
def test_finding_someone_goes_where_they_work(line):
    g, sc = S.build(5)
    ab = next(a for a in sc["absent"] if a["role"] == "stallholder")
    g.play(line)
    assert g.state["entities"][g.pc]["loc"] == ab["where_id"]


def test_back_to_where_i_was():
    g, sc = S.build(5)
    r = g.play("go back to where I was")
    assert g.state["entities"][g.pc]["loc"] == sc["previous_place"]["id"] and "where you were" in r.text


# ---------- why ----------

def test_bought_for_someone_is_bought_then_given():
    g, sc = S.build(8)
    seq = g.state["seq"]
    g.play("I buy bread for the chapel keeper")
    to = [e["payload"].get("to") for e in g.store.events(seq + 1) if e["kind"] == "transfer"]
    keeper = next(p["id"] for p in sc["present"] if p["role"] == "chapel keeper")
    assert keeper in to and g.state["entities"][keeper]["inventory"].get("bread")


# ---------- how ----------

def test_a_tool_the_pc_does_not_carry_is_named_and_nothing_happens():
    g, _ = S.build(2)
    seq = g.state["seq"]
    r = g.play("I poke the night watchman with my sword")
    assert r.kind == "clarify" and "no sword" in r.text and g.state["seq"] == seq


@pytest.mark.parametrize("line", ["I wipe my face with my sleeve", 'I say "with my sword I will win"'])
def test_worn_things_and_quoted_words_are_never_a_missing_tool(line):
    g, _ = S.build(2)
    assert "You have no" not in g.play(line).text


# ---------- what ----------

def test_a_plain_sale_is_made_at_the_traders_bid():
    g, _ = S.build(8)
    inv(g)["rope"] = 2
    c0 = inv(g)["copper"]
    g.play("I sell my rope to the stallholder")
    assert inv(g)["rope"] == 1 and inv(g)["copper"] > c0


@pytest.mark.parametrize("line", ["I sell my rope to the stallholder for 9 copper", "I sell my rope to the sexton"])
def test_a_haggle_or_a_non_trader_makes_no_sale(line):
    g, _ = S.build(8)
    inv(g)["rope"] = 2
    g.play(line)
    assert inv(g)["rope"] == 2


def test_dropped_goods_lie_here_until_picked_up():
    g, _ = S.build(8)
    inv(g)["rope"] = 2
    g.play("drop my rope")
    assert inv(g)["rope"] == 1 and at_here(g)["rope"] == 1
    assert "On the ground: rope" in g.play("look around").text
    g.play("pick up the rope")
    assert inv(g)["rope"] == 2 and not at_here(g).get("rope")


def test_a_thing_of_ones_own_is_set_down_and_taken_up():
    g, _ = S.build(8)
    key = next(k for k in inv(g) if k.startswith("ITM-"))
    word = g.state["entities"][key]["name"].split()[2]          # "a train ticket stub ...": "ticket"
    g.play(f"discard my {word}")
    assert not inv(g).get(key) and g.state["entities"][key]["loc"] == g.state["entities"][g.pc]["loc"]
    g.play(f"pick up the {word}")
    assert inv(g).get(key) == 1


@pytest.mark.parametrize("line,expect", [("trip the guard", "fight"), ("knock the innkeeper out", "fight"),
                                         ("throw a punch at the guard", "fight"), ("I take a trip to the market", None),
                                         ("I trip over the rug", None)])
def test_blows_by_other_names(line, expect):
    from runtime import referee as RF
    f = RF.family(line)
    assert (f and f["name"]) == expect


@pytest.mark.parametrize("line", ["check my purse", "what do I have?", "what items do i have on me?"])
def test_ones_own_pack(line):
    g, _ = S.build(8)
    assert g.play(line).text.startswith("You check what you carry")


def test_a_wished_gesture_is_made_and_a_wished_blow_is_not():
    g, _ = S.build(8)
    assert g.play("I want to smile at the stallholder").text.startswith("You smile")
    g, _ = S.build(8)
    assert g.play("I want to kill the stallholder").kind == "clarify"


@pytest.mark.parametrize("line,item", [("I try to devour the bread.", "bread"), ("I munch on my bread.", "bread"), ("gulp my ale", "ale"),
                                       ("take a bite of my bread", "bread")])
def test_eating_and_drinking_by_other_names(line, item):
    g, _ = S.build(8)
    inv(g).update(bread=1, ale=1)
    g.play(line)
    assert inv(g)[item] == 0


def test_an_online_copy_holding_a_full_text_table_is_refused_on_an_old_sqlite(tmp_path, monkeypatch):
    """Cleared-components record (2026-12-02): SQLite before 3.54.0 has FTS5 flaws reachable from an untrusted database.
    A saved story never holds an FTS table (the index is a separate local file), so such an online copy is refused."""
    import sqlite3
    import zstandard
    from runtime import storage as ST
    p = tmp_path / "s.db"
    db = sqlite3.connect(p)
    db.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
    db.commit()
    db.close()
    data = zstandard.ZstdCompressor().compress(p.read_bytes())
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 53, 1))
    with pytest.raises(ST.StorageError):
        ST.unpack(data)
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 54, 0))
    assert ST.unpack(data).startswith(b"SQLite format 3")


# ---------- why ----------

def kinds_after(g, line):
    seq = g.state["seq"]
    r = g.play(line)
    return r, [e["kind"] for e in g.store.events() if e["seq"] > seq]


@pytest.mark.parametrize("line,bare", [("Because I'm hungry, I sit by the hearth.", "I sit by the hearth."),
                                       ("In order to cut the bread, I sharpen my knife", "I sharpen my knife"),
                                       ("I stoke the fire, for I am angry!", "I stoke the fire"),
                                       ("I sit by the hearth cos I'm cold.", "I sit by the hearth."),
                                       ("since im bored, i stoke the fire.", "I stoke the fire."),
                                       ("I knock on the door in oder to get someone's attention.", "I knock on the door.")])
def test_a_reason_never_changes_the_deed(line, bare):
    g, _ = S.build(1000)
    r, ks = kinds_after(g, line)
    g2, _ = S.build(1000)
    r2, ks2 = kinds_after(g2, bare)
    assert r.kind == r2.kind and "utterance" not in ks and set(ks) == set(ks2), (r.text, r2.text)


@pytest.mark.parametrize("line", ["As long as the rain stops, I attack the stallholder.", "I sit as still as I can"])
def test_a_condition_or_a_manner_is_no_reason(line):
    from runtime.interpret import _without_reason
    assert _without_reason(line) is None


def test_a_purchase_for_someone_that_fails_hands_over_nothing():
    g, _ = S.build(1000)                                   # the PC carries bread and nobody here sells it
    before = inv(g).get("bread", 0)
    r = g.play("I buy bread for the innkeeper for one silver.")
    assert inv(g).get("bread", 0) == before and "give" not in r.text.lower(), r.text


# ---------- what: lead words, sales, blows (2026-12-03) ----------

@pytest.mark.parametrize("line,plain", [("I try to wave at the widow", "I wave at the widow"), ("I'll search the room.", "I search the room."),
                                        ("I just stretch", "I stretch"), ("Sell the crier my bread", "sell my bread to the crier"),
                                        ("I want to sell my ale to the innkeeper.", "I sell my ale to the innkeeper."),
                                        ("I'll pay you tomorrow", "I'll pay you tomorrow"), ("I'll insult them.", "I'll insult them."),
                                        ("I try to pick the lock", "I try to pick the lock"), ('I\'ll say "hello"', 'I\'ll say "hello"')])
def test_lead_words_that_change_nothing_are_set_aside(line, plain):
    assert I.plain_lead(line) == plain


@pytest.mark.parametrize("line,label", [("swing at the beggar.", "fight"), ("I try to look at the beggar.", "look"),
                                        ("I'll throw away my rope", "drop"), ("Chug an ale.", "drink")])
def test_everyday_deeds_by_other_words(line, label):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1000)
    got = played(g, line)
    assert got["label"] == label or (label == "drink" and got["label"] in ("rest", "consume")), (got["label"], got["text"])


@pytest.mark.parametrize("line,label", [("Make use of my torch", "attempt"), ("take stock of what I'm carrying", "inventory"),
                                        ("Munch on my bread.", "consume"), ("Leave the inn", "move"), ("I wolf down the bread", "consume")])
def test_everyday_phrasings(line, label):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1000)
    got = played(g, line)
    assert got["label"] == label, (got["label"], got["text"])


def test_knock_down_keeps_its_particle():
    assert I.plain_lead("I knock down the door") == "I knock down the door"


@pytest.mark.parametrize("line,fam", [("Hit them", "fight"), ("Pickpocket them.", "steal"), ("Slap her across the face!", "fight")])
def test_a_pronoun_after_talking_to_someone_is_them(line, fam):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1000)
    g.play("I greet the innkeeper.")
    got = played(g, line)
    assert got["label"] == fam and got["targets"] == ["NPC-000001"], (got["label"], got["targets"], got["text"])


def test_them_with_nobody_in_mind_is_words():
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1000)
    assert played(g, "Hit them")["label"] in ("talk", None)


@pytest.mark.parametrize("line,plain", [("Make my way to the arena!", "go to the arena!"), ("Set off for the windmill", "go to the windmill"),
                                        ("Exit.", "go outside"), ("Head out.", "go outside"), ("I head for the door", "I head for the door"),
                                        ("I make tea", "I make tea")])
def test_ways_of_going(line, plain):
    assert I.plain_lead(line) == plain


@pytest.mark.parametrize("line,name", [("Fashion a whistle.", "craft"), ("I make a drum", "craft"), ("I make a deal with the innkeeper", None),
                                       ("I make a run for it", "flee")])
def test_a_thing_made_is_a_craft(line, name):
    from runtime import referee as RF
    assert (RF.family(line) or {}).get("name") == name


# ---------- why, with the optional parse (spaCy) ----------

@pytest.mark.parametrize("line,bare", [("I stoke the fire, as I'm angry", "I stoke the fire"), ("I lock the door to feel safe.", "I lock the door."),
                                       ("I climb the stairs so tht I can get some sleep", "I climb the stairs")])
def test_the_parse_finds_reasons_the_rules_miss(line, bare):
    pytest.importorskip("spacy")
    from runtime import parse as P
    if P.nlp() is None:
        pytest.skip("en_core_web_sm not installed")
    assert P.without_reason(line) == bare


@pytest.mark.parametrize("line", ["I tell Theck Morstead to get lost!", "I wait for the bodyguard to finish", "As long as it rains, I wait",
                                  "I head over to shirne of kalwick", "I want to rest", "I go to see the smith", 'I say "because I can"',
                                  "I give 3 copper to Unhurn", "I hand the bread to unhurn"])   # a name the parser takes for a verb is the receiver
def test_the_parse_never_cuts_a_plain_line(line):
    from runtime import parse as P
    from runtime.interpret import _without_reason
    assert P.without_reason(line) is None and _without_reason(line) is None


@pytest.mark.parametrize("line,label", [("Salute the innkeeper", "gesture"), ("I give the innkeeper a nod", "gesture"),
                                        ("what's in my pack?", "inventory"), ("list my belongings", "inventory"),
                                        ("I try to slap the midwife across the face", "fight")])
def test_courtesies_inventory_and_blows_by_other_words(line, label):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1047)
    got = played(g, line)
    assert got["label"] == label, (got["label"], got["text"])


@pytest.mark.parametrize("line", ["Threaten to punch the midwife", "I threaten to punch the midwife", "Warn the midwife to back off."])
def test_a_threat_is_never_the_blow(line):
    g, _ = S.build(1047)
    seq = g.state["seq"]
    g.play(line)
    assert not {"damage", "roll"} & {e["kind"] for e in g.store.events() if e["seq"] > seq}


def test_an_order_to_someone_is_no_purchase():
    g, _ = S.build(1047)
    copper = (g.state["entities"][g.pc].get("inventory") or {}).get("copper")
    r = g.play("Order the midwife to sit down")
    assert "bought" not in r.text.lower() and (g.state["entities"][g.pc].get("inventory") or {}).get("copper") == copper


def test_tipping_a_hat_hands_nothing_over():
    assert I.plain_lead("Tip my hat to the innkeeper") == "Tip my hat to the innkeeper"
    g, _ = S.build(1047)
    seq = g.state["seq"]
    g.play("Tip my hat to the innkeeper")
    assert "transfer" not in {e["kind"] for e in g.store.events() if e["seq"] > seq}


@pytest.mark.parametrize("line,why", [("Eat my meat.", "raw"), ("eat my bread", "no bread")])
def test_eating_ones_own_never_buys_instead(line, why):
    g, _ = S.build(1034)                                    # the PC carries raw meat, and no bread
    copper = (g.state["entities"][g.pc].get("inventory") or {}).get("copper")
    r = g.play(line)
    assert why in r.text.lower() and (g.state["entities"][g.pc].get("inventory") or {}).get("copper") == copper, r.text


@pytest.mark.parametrize("line,label", [("Bash the smith", "fight"), ("I elbow the smith", "fight"),
                                        ("Steel an arrow from the smith", "steal"), ("I push my way to Juir Market", "move")])
def test_blows_thefts_and_ways_by_other_words(line, label):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1047)
    assert played(g, line)["label"] == label


@pytest.mark.parametrize("line", ["I elbow my way to the bar", "I steel my nerves before the fight", "I bash my fist on the table"])
def test_the_pcs_own_body_or_way_is_a_deed_not_words(line):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1047)
    got = played(g, line)
    assert got["label"] not in ("talk", "fight") and not got["text"].startswith('"')


@pytest.mark.parametrize("line,who", [("I insult the smith", "NPC-000004"), ("I compliment the innkeeper", "NPC-000001")])
def test_a_described_speech_act_is_aimed_at_its_listener(line, who):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1047)
    assert played(g, line)["targets"] == [who]


@pytest.mark.parametrize("line,who,echo", [("Insult the innkeeper", "NPC-000001", "You insult the innkeeper."),
                                           ("I taunt Dihaa", "NPC-000006", "You taunt Dihaa."),
                                           ("Warn the innkeeper to back off.", "NPC-000001", "You warn the innkeeper to back off."),
                                           ("Yell at the smith to go away", "NPC-000004", "You yell at the smith to go away."),
                                           ("i try to tell the smith to get lost", "NPC-000004", "You tell the smith to get lost.")])
def test_a_described_speech_act_is_words_to_its_listener(line, who, echo):
    from benchmarks.w5_eval.run import played
    g, _ = S.build(1047)
    got = played(g, line)
    assert got["label"] == "talk" and got["targets"] == [who] and got["text"].startswith(echo)


@pytest.mark.parametrize("line,plain", [("I want to fashion a net!", "I fashion a net!"), ("I'll make use of my rope", "I use my rope"),
                                        ("I want to make a deal", "I want to make a deal"), ("I want to use my sword on the guard", "I want to use my sword on the guard"),
                                        ("I'll use the rope tomorrow", "I'll use the rope tomorrow"), ("I want to use your rope", "I want to use your rope")])
def test_a_wish_to_make_or_use_ones_own_is_done(line, plain):
    from runtime import intent as I
    assert I.plain_lead(line) == plain
