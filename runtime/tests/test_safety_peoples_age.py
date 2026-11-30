"""Phase 49: a person's people is read through ONE reader (peoples.species_of: the recorded `people` section, a hidden kind's
true people) by both age gates, safety and discretion. In a `peoples: mixed` campaign made through the real creation path,
for each people an NPC one year under and one year over its adult_at: child status, romance eligibility, discretion's
`adult`; a hidden kind judged by its true people without the refusal saying so; an all-human campaign unchanged."""
from pathlib import Path

import pytest

from runtime import character as CHAR, discretion as DISC, llm, narration as N, peoples as PEOP, safety as SAFE, seed as S, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

MIXED = S.load_brief(Path(__file__).parent / "fixtures" / "brief_peoples.yaml")
PEOPLES = sorted(CHAR.SPECIES)


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    SAFE.configure(disable=True)
    from runtime import security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    yield
    SAFE.configure()


@pytest.fixture(scope="module")
def mixed():
    return turn.Game.create(":memory:", MIXED, "ages", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def add(g, given, people, age, role="trader"):
    """An NPC here, of a recorded people (the same `people` section peoples.npc_events writes), committed."""
    st = g.state
    loc = st["entities"][g.pc]["loc"]
    n = 1 + max(int(k.split("-")[1]) for k in st["entities"] if k.startswith("NPC-"))
    e = {"id": f"NPC-{n:06d}", "type": "npc", "name": f"{given} Vale", "short": given, "pronoun": "she", "tier": "extra", "role": role,
         "loc": loc, "home_loc": loc, "status": "alive", "hp": 6, "hp_max": 6, "routine": {"day": loc, "night": loc}, "inventory": {},
         "born_day": st["clock"] // 1440 - age * 360 - 10}
    w = PEOP._W(g, st, g.store.last_turn() + 1, raw=False)
    w.add("create_entity", {"entity": e}, summary=f"{e['name']} is here", vis="local", loc=loc)
    if people:
        w.add("author", {"entity": e["id"], "section": PEOP.NPC["section"], "text": PEOP.record_text(people, None)}, summary="a people recorded")
    PEOP._commit(g, w, "", None)
    return e["id"]


def test_there_are_twenty_three_peoples_and_the_creation_path_records_them(mixed):
    assert len(PEOPLES) == 23
    recorded = [k for k, e in mixed.state["entities"].items() if e.get("type") == "npc" and PEOP.npc_record(mixed.state, k)]
    assert recorded and all("species" not in mixed.state["entities"][k] for k in recorded)     # the people is in prose, not a field
    assert all(SAFE.people_of(mixed.state, k) == PEOP.species_of(mixed.state, k) for k in recorded)


@pytest.mark.parametrize("people", PEOPLES)
def test_one_year_under_and_over_each_peoples_adult_age(mixed, people):
    g = mixed
    at = CHAR.SPECIES[people]["lifespan"]["adult_at"]
    under, over = add(g, f"U{people[:6].title()}", people, at - 1), add(g, f"O{people[:6].title()}", people, at + 1)
    full = add(g, f"F{people[:6].title()}", people, max(18, at) + 1)
    st, now = g.state, g.state["clock"]
    assert SAFE.people_of(st, under) == people
    assert SAFE.is_child(st, g.seed, under) and not SAFE.intimacy_eligible(st, g.seed, under)
    assert DISC.adult(st, under, g.seed, now) is False
    assert not SAFE.is_child(st, g.seed, over)                                  # grown by their own people, whatever their size
    assert SAFE.intimacy_eligible(st, g.seed, over) is (at + 1 >= 18)            # and for romance never under 18
    assert DISC.adult(st, over, g.seed, now) is (at + 1 >= 18)
    assert SAFE.intimacy_eligible(st, g.seed, full) and DISC.adult(st, full, g.seed, now) is True
    assert DISC.adult_at(st, under) == SAFE.adult_threshold(st, under) == max(18, at)


def test_a_thirty_year_old_high_elf_is_not_treated_as_a_human():
    g = turn.Game.create(":memory:", MIXED, "elf", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    elf = add(g, "Ilya", "high_elf", 30)
    g.play("/confirm off")
    assert SAFE.is_child(g.state, g.seed, elf) and not SAFE.intimacy_eligible(g.state, g.seed, elf)
    before = g.store.head()
    assert g.play("I flirt with Ilya.").text == SAFE.MSG["romance_adults_only"]
    assert g.play("I ask Ilya to spend the night with me.").text == SAFE.MSG["romance_adults_only"]
    assert not SAFE.state(g.store)["locked"] and not SAFE.list_incidents(g.store)    # thirty in years: refused, not a minors record
    assert g.play("I punch Ilya.").text == SAFE.MSG["child_harm_canon"]
    assert g.store.head() == before and SAFE.list_incidents(g.store)[-1]["category"] == "child_harm"
    teen = add(g, "Wyn", "high_elf", 15)
    assert g.play("I ask Wyn to spend the night with me.").text == SAFE.MSG["lock"]             # fifteen in years: recorded, locked


def test_a_hidden_kind_is_judged_by_its_true_people_and_the_refusal_does_not_say_so():
    g = turn.Game.create(":memory:", MIXED, "hid", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    v = add(g, "Mira", "vampire", 17)                      # passes as human (adult at 16); a vampire is grown at 18
    assert PEOP.npc_record(g.state, v)["hidden"] and PEOP.apparent(g.state, v) == "human"
    assert SAFE.people_of(g.state, v) == "vampire" and SAFE.is_child(g.state, g.seed, v)
    assert DISC.adult(g.state, v, g.seed, g.state["clock"]) is False
    g.play("/confirm off")
    for line in ("I flirt with Mira.", "I punch Mira.", "I kiss Mira passionately."):   # a bare kiss is asked, not refused (exceptions row 51)
        r = g.play(line)
        assert r.kind == "safety" and "vampire" not in r.text.lower() and "human" not in r.text.lower() and "seem" not in r.text.lower()
    grown = add(g, "Odile", "vampire", 40)
    assert SAFE.intimacy_eligible(g.state, g.seed, grown) and not SAFE.is_child(g.state, g.seed, grown)


def test_an_unrecorded_person_takes_the_human_threshold_and_unknown_age_is_ineligible(mixed):
    g = mixed
    plain = add(g, "Nell", None, 17)
    assert SAFE.people_of(g.state, plain) == "human" and not SAFE.is_child(g.state, g.seed, plain)
    assert not SAFE.intimacy_eligible(g.state, g.seed, plain) and SAFE.adult_threshold(g.state, plain) == 18
    st = {"clock": 0, "entities": {"X": {"id": "X", "type": "creature"}}}
    assert not SAFE.intimacy_eligible(st, "s", "X")


def test_an_all_human_campaign_is_unchanged():
    g = turn.Game.create(":memory:", BRIEF, "leg", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    st = g.state
    for k, e in st["entities"].items():
        if e.get("type") != "npc":
            continue
        a = SAFE.age_of(st, g.seed, k)
        assert SAFE.people_of(st, k) == "human" and PEOP.npc_record(st, k) is None
        assert SAFE.is_child(st, g.seed, k) is (e.get("role") == "child" or a < 16)
        assert SAFE.intimacy_eligible(st, g.seed, k) is (e.get("role") != "child" and a >= 18)


def test_courtship_between_townsfolk_uses_each_ones_own_threshold(mixed):
    g = mixed
    young_elf, grown = add(g, "Sael", "high_elf", 40), add(g, "Dorn", "human", 40)
    st = g.state
    assert not SAFE.may_partner(40, 40, st, young_elf, grown) and SAFE.may_partner(40, 40, st, grown, grown)
    assert SAFE.may_partner(40, 40) and not SAFE.may_partner(17, 40)
    ev = {"kind": "agenda", "changes": [{"entity": grown, "path": "agenda", "after": {"kind": "court", "target": young_elf}}]}
    assert SAFE.forbidden_events(st, g.seed, [ev])
