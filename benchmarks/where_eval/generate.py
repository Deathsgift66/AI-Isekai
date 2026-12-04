"""Independent randomized generator of where-recognition cases (stdlib only, seeded).

generate(scene, n, seed) -> list of case dicts. See describe() for categories.
"""
import random
from collections import Counter

CATS = ["move_known", "move_typo", "move_kind", "move_back", "move_nonexistent",
        "stay", "move_person", "ask_where_person", "ask_where_place", "ask_where_here",
        "look", "put", "not_move"]
GO = ["go to {x}", "head to {x}", "walk over to {x}", "walk to {x}", "make my way to {x}",
      "travel to {x}", "run to {x}", "I go to {x}", "let's go to {x}", "I want to go to {x}",
      "off to {x}", "take me to {x}", "I head over to {x}"]
BACK = ["go back", "return to where I was", "head back to where I came from",
        "go back to where I was", "I go back", "return", "go back to where I just was"]
STAY = ["stay here", "I sit down", "I wait here", "I stay put", "I stand where I am",
        "I stay here", "I sit and rest", "I wait"]
FIND = ["go find {x}", "go look for {x}", "seek out {x}", "I go find {x}", "head off to find {x}",
        "go and find {x}"]
WHERE = ["where is {x}?", "where's {x}?", "where can I find {x}?", "do you know where {x} is?",
         "where would I find {x}?"]
WHERE_HERE = ["where am I?", "where are we?", "what is this place?", "where am i", "what place is this?"]
WHERE_PLACE = ["where is {x}?", "how do I get to {x}?", "which way to {x}?", "where's {x}?"]
LOOK = ["look at {t}", "examine {t}", "inspect {t}"]
LOOK_PREP = ["look under {t}", "look behind {t}", "peek behind {t}", "check under {t}"]
NOT_MOVE = ["I tell {h} {x} is busy today", "I ask about {x}", "I think about {x}",
            "I tell {h} that {x} sounds noisy", "I say \"{x} is closed today\"",
            "I remember {x} fondly", "I ask {h} about {x}", "I mention {x} to {h}",
            "I complain about {x}"]
SURFACE = {"table", "bar", "counter", "shelf", "desk", "bench", "altar", "stool", "chair", "mantel"}
CONTAINER = {"chest", "barrel", "crate", "cupboard", "hearth", "pot", "basket", "sack", "bag",
             "box", "cabinet", "drawer"}
NO_PREP = {"door", "hearth", "window", "wall", "fire", "floor", "ceiling", "fireplace"}
PUT = ["put {i} {p} {t}", "place {i} {p} {t}", "set {i} {p} {t}", "I put {i} {p} {t}", "leave {i} {p} {t}"]
OBJ = {"he": "him", "she": "her", "they": "them"}


def describe() -> str:
    return ("Thirteen equally weighted categories of player lines with id-based ground truth: "
            "move_known (go/head/walk to a known place by name), move_typo (one transposed word "
            "or 'teh'), move_kind (go to 'the <kind>' only when exactly one place has that kind), "
            "move_back (dest back, previous_place id), move_nonexistent, stay (act other, dest "
            "here, dest_id here id), move_person (go find an absent unique person -> their "
            "where_id), ask_where_person / ask_where_place / ask_where_here (act ask_where, "
            "about_id set, dest none, dest_id null), look (thing, dest none), put (carried item on "
            "a surface or in a container here, thing set, dest none), not_move (place named in "
            "speech/thought/narration -> act other, dest none, dest_id null, about_id null). "
            "About 25% of lines get light noise (lowercase, dropped punctuation, 'please'). "
            "Ambiguous cases (substring-overlapping names, duplicate roles, kind == here kind, "
            "'back to <place>') are never generated.")


def _core(n):
    n = n.lower().strip()
    return n[4:] if n.startswith("the ") else n


def _typo(rng, s):
    words = s.split(" ")
    cands = [i for i, w in enumerate(words) if len(w) >= 5 and w.lower() != "the"]
    if not cands:
        return None
    i = rng.choice(cands)
    w = words[i]
    pos = [k for k in range(1, len(w) - 2) if w[k] != w[k + 1] and w[k].isalpha() and w[k + 1].isalpha()]
    if not pos:
        return None
    k = rng.choice(pos)
    words[i] = w[:k] + w[k + 1] + w[k] + w[k + 2:]
    if words[0].lower() == "the" and rng.random() < 0.5:
        words[0] = "teh"
    return " ".join(words)


def _noise(rng, s):
    r = rng.random()
    if r < 0.25:
        s = s.lower()
    elif r < 0.5:
        s = s.rstrip("?.!")
    elif r < 0.75:
        s = s.rstrip("?.!") + " please" if not s.endswith("?") else s
    return s


def _case(i, seed, cat, line, act, dest, dest_id=None, thing=None, about_id=None, notes=""):
    return {"id": f"where-{seed}-{i}", "category": cat, "line": line, "prelude": [], "act": act,
            "dest_id": dest_id, "dest": dest, "thing": thing, "about_id": about_id, "notes": notes}


def generate(scene: dict, n: int, seed) -> list:
    rng = random.Random(f"where-{seed}")
    here = scene["here"]
    hcore = _core(here["name"])
    places = [p for p in scene.get("places", []) if p["id"] != here["id"] and _core(p["name"]) != hcore]
    cores = {p["id"]: _core(p["name"]) for p in places}
    allcores = list(cores.values()) + [hcore]
    # places whose core name is not a substring of / containing any other known name
    clean = [p for p in places
             if not any(c != cores[p["id"]] and (c in cores[p["id"]] or cores[p["id"]] in c) for c in allcores)
             and allcores.count(cores[p["id"]]) == 1]
    things = [t for t in scene.get("things_here", [])]
    present, absent = scene.get("present", []), scene.get("absent", [])
    roles = Counter([p["role"] for p in present] + [a["role"] for a in absent])
    prev = scene.get("previous_place")
    nonex = [x for x in scene.get("nonexistent_places", [])
             if not any(_core(x) in c or c in _core(x) for c in allcores)]
    kinds = Counter(p["kind"] for p in places)
    kind_places = [p for p in clean if kinds[p["kind"]] == 1 and p["kind"] != here.get("kind")
                   and not any(p["kind"] in c.split() or p["kind"] in t for c in allcores for t in things + [c])
                   and not any(p["kind"] in _core(x) for x in nonex)]
    pplaces = {p["id"]: p for p in places}
    uabs = [a for a in absent if roles[a["role"]] == 1 and a.get("where_id") and a["where_id"] != here["id"]]
    uany = [p for p in present + absent if roles[p["role"]] == 1]
    carries = [c for c in scene["pc"].get("carries", []) if c not in things]
    put_things = [t for t in things if t in SURFACE | CONTAINER]
    look_things = things
    avail = {
        "move_known": bool(clean), "move_typo": bool(clean), "move_kind": bool(kind_places),
        "move_back": bool(prev), "move_nonexistent": bool(nonex), "stay": True,
        "move_person": bool(uabs), "ask_where_person": bool(uany), "ask_where_place": bool(clean),
        "ask_where_here": True, "look": bool(look_things),
        "put": bool(carries and put_things), "not_move": bool(clean or nonex),
    }
    cats = [c for c in CATS if avail[c]]

    def surf(p):
        s = p["name"]
        return rng.choice([s, s.lower()]) if s.lower().startswith("the ") else s

    def pdesc(p):
        if p.get("name"):
            return rng.choice([p["name"], p["name"].split()[0]]) if roles[p["role"]] else p["name"]
        return "the " + p["role"]

    def phrase(p):  # unambiguous reference to a unique-role person
        if p.get("name") and rng.random() < 0.5:
            full = p["name"]
            return rng.choice([full, full.split()[0]])
        return "the " + p["role"]

    out = []
    for i in range(n):
        cat = rng.choice(cats)
        noisy = True
        if cat == "move_known":
            p = rng.choice(clean)
            line = rng.choice(GO).format(x=surf(p))
            c = _case(i, seed, cat, line, "move", "known", p["id"])
        elif cat == "move_typo":
            for _ in range(10):
                p = rng.choice(clean)
                t = _typo(rng, p["name"].lower())
                if t:
                    break
            else:
                t = None
            if not t:
                p = rng.choice(clean)
                line, noisy = rng.choice(GO).format(x=surf(p)), True
            else:
                line, noisy = rng.choice(GO).format(x=t), False
            c = _case(i, seed, cat, line, "move", "known", p["id"], notes="typo")
        elif cat == "move_kind":
            p = rng.choice(kind_places)
            line = rng.choice(GO).format(x="the " + p["kind"])
            c = _case(i, seed, cat, line, "move", "known", p["id"], notes="by kind")
        elif cat == "move_back":
            c = _case(i, seed, cat, rng.choice(BACK), "move", "back", prev["id"])
        elif cat == "move_nonexistent":
            x = rng.choice(nonex)
            line = rng.choice(GO).format(x=x if x.lower().startswith("the ") else "the " + x)
            c = _case(i, seed, cat, line, "move", "nonexistent", None)
        elif cat == "stay":
            c = _case(i, seed, cat, rng.choice(STAY), "other", "here", here["id"])
        elif cat == "move_person":
            a = rng.choice(uabs)
            c = _case(i, seed, cat, rng.choice(FIND).format(x=phrase(a)), "move", "known",
                      a["where_id"], about_id=a["id"], notes="go to person's location")
        elif cat == "ask_where_person":
            a = rng.choice(uany)
            c = _case(i, seed, cat, rng.choice(WHERE).format(x=phrase(a)), "ask_where", "none",
                      None, about_id=a["id"])
        elif cat == "ask_where_place":
            p = rng.choice(clean)
            c = _case(i, seed, cat, rng.choice(WHERE_PLACE).format(x=surf(p)), "ask_where", "none",
                      None, about_id=p["id"])
        elif cat == "ask_where_here":
            c = _case(i, seed, cat, rng.choice(WHERE_HERE), "ask_where", "none", None, about_id=here["id"])
        elif cat == "look":
            t = rng.choice(look_things)
            tpl = LOOK + ([] if t in NO_PREP else LOOK_PREP)
            c = _case(i, seed, cat, rng.choice(tpl).format(t="the " + t), "look", "none", None, thing=t)
        elif cat == "put":
            t, item = rng.choice(put_things), rng.choice(carries)
            prep = "on" if t in SURFACE else "in"
            line = rng.choice(PUT).format(i="the " + item, p=prep, t="the " + t)
            c = _case(i, seed, cat, line, "put", "none", None, thing=t, notes=f"item={item}")
        else:  # not_move
            h = OBJ[rng.choice(present)["pronoun"]] if present else "him"
            pool = [surf(p) for p in clean] + [x if x.lower().startswith("the ") else "the " + x for x in nonex]
            x = rng.choice(pool)
            c = _case(i, seed, cat, rng.choice(NOT_MOVE).format(x=x, h=h), "other", "none", None)
        if noisy and rng.random() < 0.25:
            c["line"] = _noise(rng, c["line"])
        out.append(c)
    return out


def _check(c):
    keys = {"id", "category", "line", "prelude", "act", "dest_id", "dest", "thing", "about_id", "notes"}
    assert set(c) == keys, c
    assert c["act"] in {"move", "look", "ask_where", "put", "other"}, c
    assert c["dest"] in {"known", "unknown", "nonexistent", "back", "here", "none"}, c
    assert isinstance(c["line"], str) and c["line"].strip() and isinstance(c["prelude"], list), c
    if c["dest"] in {"known", "back", "here"}:
        assert c["dest_id"], c
    else:
        assert c["dest_id"] is None, c
    if c["act"] in {"look", "put"}:
        assert c["thing"], c


if __name__ == "__main__":
    scene = {
        "pc": {"id": "PC", "carries": ["dagger", "bread", "coin purse"]},
        "present": [{"id": "NPC-000003", "role": "innkeeper", "name": "Tam Rook", "pronoun": "she"},
                    {"id": "NPC-000004", "role": "farmer", "name": None, "pronoun": "he"}],
        "absent": [{"id": "NPC-000005", "role": "smith", "name": "Hobb Ironhand", "where_id": "LOC-2", "where": "the forge"},
                   {"id": "NPC-000006", "role": "priest", "name": None, "where_id": "LOC-3", "where": "the chapel"}],
        "here": {"id": "LOC-1", "name": "The Gilded Goose", "kind": "inn", "parent_id": "LOC-0"},
        "places": [{"id": "LOC-1", "name": "The Gilded Goose", "kind": "inn", "adjacent": True},
                   {"id": "LOC-2", "name": "the forge", "kind": "smithy", "adjacent": True},
                   {"id": "LOC-3", "name": "the chapel", "kind": "temple", "adjacent": False},
                   {"id": "LOC-4", "name": "the market", "kind": "market", "adjacent": True},
                   {"id": "LOC-5", "name": "Old Mill", "kind": "mill", "adjacent": False}],
        "previous_place": {"id": "LOC-4", "name": "the market"},
        "nonexistent_places": ["the docks", "the lighthouse"],
        "things_here": ["table", "hearth", "door", "barrel", "bar"],
    }
    cases = generate(scene, 1000, 1)
    assert cases == generate(scene, 1000, 1)
    for c in cases:
        _check(c)
    print(describe())
    print(sorted(Counter(c["category"] for c in cases).items()))
    for c in random.Random(0).sample(cases, 15):
        print(c["category"], "|", c["line"], "|", c["act"], c["dest"], c["dest_id"], c["thing"], c["about_id"])
