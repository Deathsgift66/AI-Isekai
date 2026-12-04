"""Independent randomized generator of how-recognition cases (stdlib only, seeded).

generate(scene, n, seed) -> list of case dicts. See describe().
"""
import random
from collections import Counter

# (adverb, canonical manner, common typo or None)
ADVERBS = [
    ("quietly", "quiet", "quitely"), ("silently", "quiet", "silentley"),
    ("loudly", "loud", "loudley"), ("noisily", "loud", None),
    ("carefully", "careful", "carefuly"), ("quickly", "fast", "quicky"),
    ("hurriedly", "fast", None), ("swiftly", "fast", None),
    ("slowly", "slow", "slowley"), ("gently", "gentle", "gentley"),
    ("roughly", "rough", "roughley"), ("angrily", "angry", "angrly"),
    ("furiously", "angry", "furiosly"), ("calmly", "calm", "calmy"),
    ("secretly", "secret", "secertly"), ("covertly", "secret", None),
    ("politely", "polite", "politly"), ("rudely", "rude", "rudley"),
]
STEALTH_MANNERS = {"quiet", "secret"}
CANON = {"quiet", "loud", "careful", "fast", "slow", "gentle", "rough",
         "angry", "calm", "secret", "polite", "rude"}
# (with-phrase, manner, alt manners also accepted, npc_only)
WITH_MANNER = [("with care", "careful", (), False), ("with great care", "careful", (), False),
               ("with haste", "fast", (), False), ("with anger", "angry", (), False),
               ("with force", "rough", (), False), ("with a gentle touch", "gentle", (), False),
               ("with a smile", "polite", ("gentle",), True)]
PAIRS = [("careful", "quiet"), ("fast", "quiet"), ("slow", "careful"), ("calm", "polite"),
         ("loud", "angry"), ("rude", "loud"), ("gentle", "careful"), ("slow", "quiet")]
CATS = ["adv_pre", "adv_post", "adv_lead", "adv_typo", "multi", "with_my", "using",
        "with_here", "improvised", "not_carried", "combo", "company", "with_manner",
        "stealth", "method", "quoted", "plain"]
THING_ACTS = ["open", "close", "push", "touch", "examine", "knock on", "walk to", "look at"]
NPC_ACTS = ["greet", "talk to", "nod to", "wave at", "walk up to", "look at"]
TOOL_VERBS = ["poke", "prod", "tap", "scratch"]
QUOTES = ["be quiet", "do it quickly", "I am so angry", "speak slowly", "go quietly",
          "you are rude", "be careful", "keep your voice down, secretly"]


def describe() -> str:
    return ("Seventeen categories of free-text lines with ground truth for manner (canonical words), "
            "instrument (+owned / thing-here), stealth, optional method: adverb before/after the verb "
            "or leading with a comma; adverb typos; two manners; 'with my X' / 'using my X' (owned); "
            "'with the stool here' / 'hit the guard with the stool' (improvised from things_here); "
            "claimed tools not carried; adverb + tool combos; 'with' as company (instrument null); "
            "'with care/haste/a smile' as manner; sneaking and not-being-seen lines; method lines "
            "('by climbing'); manner words inside quotes (not the PC's manner); plain lines with no how. "
            "Extra keys: 'manner_alt' (additional manner words that are also acceptable, never required) "
            "and 'method' (hint string or null). Ambiguity rule: 'with a smile' -> polite (gentle also ok); "
            "bare sneak/creep/tiptoe -> manner [] (quiet/secret also ok) with stealth true; quiet/secret "
            "manners always imply stealth; 'by climbing/crawling' items are obstacles, not instruments.")


class _B:
    def __init__(self, scene, rng):
        self.rng = rng
        self.carries = list(scene["pc"].get("carries", []))
        self.npcs = list(scene.get("present", []))
        self.things = list(scene.get("things_here", []))
        self.not_carried = [x for x in scene.get("not_carried", []) if x not in self.carries]

    def npc(self, p=None):
        p = p or self.rng.choice(self.npcs)
        if p.get("name") and self.rng.random() < 0.5:
            return p["name"]
        return "the " + p["role"]

    def thing(self, excl=()):
        c = [t for t in self.things if t not in excl]
        return self.rng.choice(c) if c else None

    def adv(self, typo=False):
        rows = [r for r in ADVERBS if (r[2] or not typo)]
        w, canon, ty = self.rng.choice(rows)
        return (ty if typo else w), canon

    def act(self):
        """-> (verb, rest) with no instrument and no 'with'."""
        r = self.rng
        opts = []
        if self.things:
            opts.append(lambda: (r.choice(THING_ACTS), "the " + self.thing()))
        if self.npcs:
            opts.append(lambda: (r.choice(NPC_ACTS), self.npc()))
        if self.carries:
            opts.append(lambda: (r.choice(["take out", "look at", "put away"]), "my " + r.choice(self.carries)))
        if self.things:
            opts.append(lambda: ("pick up", "the " + self.thing()))
        return r.choice(opts)()


def _c(cat, line, manner=(), inst=None, owned=None, here=False, stealth=False,
       notes="", alt=(), method=None):
    return {"category": cat, "line": line, "manner": list(manner), "instrument": inst,
            "instrument_owned": owned, "instrument_is_thing_here": here,
            "stealth": stealth, "notes": notes, "manner_alt": list(alt), "method": method}


def _st(manners):
    return bool(STEALTH_MANNERS & set(manners))


def _build(cat, b):
    r = b.rng
    if cat in ("adv_pre", "adv_post", "adv_lead", "adv_typo"):
        v, rest = b.act()
        a, m = b.adv(typo=(cat == "adv_typo"))
        form = r.choice(["pre", "post", "lead"]) if cat == "adv_typo" else cat[4:]
        line = {"pre": f"I {a} {v} {rest}", "post": f"I {v} {rest} {a}",
                "lead": f"{a.capitalize()}, I {v} {rest}"}[form]
        return _c(cat, line, [m], stealth=_st([m]), notes="typo of " + m if cat == "adv_typo" else "")
    if cat == "multi":
        m1, m2 = r.choice(PAIRS)
        a1 = r.choice([x for x in ADVERBS if x[1] == m1])[0]
        a2 = r.choice([x for x in ADVERBS if x[1] == m2])[0]
        v, rest = b.act()
        return _c(cat, f"I {a1} and {a2} {v} {rest}", [m1, m2], stealth=_st([m1, m2]))
    if cat in ("with_my", "using", "combo", "not_carried"):
        pool = b.carries if cat != "not_carried" else b.not_carried
        if not pool or not (b.things or b.npcs):
            return None
        item = r.choice(pool)
        tgt = b.npc() if b.npcs and (not b.things or r.random() < 0.5) else "the " + b.thing(excl=(item,)) if b.thing(excl=(item,)) else None
        if tgt is None:
            return None
        verb = r.choice(TOOL_VERBS)
        owned = cat != "not_carried"
        if cat == "using":
            return _c(cat, f"I {verb} {tgt} using my {item}", [], item, True)
        if cat == "combo":
            a, m = b.adv()
            return _c(cat, f"I {a} {verb} {tgt} with my {item}", [m], item, True, stealth=_st([m]))
        return _c(cat, f"I {verb} {tgt} with my {item}", [], item, owned,
                  notes="tool not carried" if not owned else "")
    if cat in ("with_here", "improvised"):
        if not b.things:
            return None
        t = r.choice(b.things)
        if cat == "improvised":
            if not b.npcs:
                return None
            verb = r.choice(["hit", "poke", "prod", "whack", "bonk"])
            return _c(cat, f"I {verb} {b.npc()} with the {t}", [], t, None, True)
        tg = b.npc() if b.npcs else None
        if tg is None:
            o = b.thing(excl=(t,))
            if o is None:
                return None
            tg = "the " + o
        return _c(cat, f"I {r.choice(TOOL_VERBS)} {tg} with the {t} here", [], t, None, True)
    if cat == "company":
        if not b.npcs:
            return None
        n = b.npc()
        opts = [f"I talk with {n}", f"I sit with {n}", f"I chat with {n}", f"I argue with {n}",
                f"I have a drink with {n}", f"I play dice with {n}"]
        if b.things:
            opts += [f"I walk to the {b.thing()} with {n}"]
        opts.append(f"I go to the market with {n}")
        return _c(cat, r.choice(opts), notes="'with' = company, not a tool")
    if cat == "with_manner":
        phrase, m, alt, npc_only = r.choice(WITH_MANNER)
        if npc_only:
            if not b.npcs:
                return None
            v, rest = r.choice(["greet", "nod to", "wave at"]), b.npc()
        else:
            v, rest = b.act()
        note = "'with a smile' mapped to polite" if m == "polite" else f"'{phrase}' -> {m}"
        return _c(cat, f"I {v} {rest} {phrase}", [m], alt=alt, notes=note)
    if cat == "stealth":
        k = r.randrange(6)
        t = b.thing()
        if k == 0 and t:
            return _c(cat, f"I {r.choice(['sneak', 'creep', 'tiptoe'])} to the {t}", [], stealth=True,
                      alt=["quiet", "secret"], method="sneak", notes="manner left open; stealth required")
        if k == 1 and b.npcs:
            return _c(cat, f"I sneak up on {b.npc()}", [], stealth=True, alt=["quiet", "secret"], method="sneak")
        if k == 2 and b.npcs:
            return _c(cat, f"I slip past {b.npc()} while nobody is looking", [], stealth=True)
        if k == 3 and b.carries:
            return _c(cat, f"I take out my {r.choice(b.carries)} while nobody is looking", [], stealth=True)
        if k == 4 and t:
            v, rest = r.choice(["open", "close", "push"]), "the " + t
            return _c(cat, f"I {v} {rest} {r.choice(['without making a sound', 'without a sound'])}",
                      ["quiet"], stealth=True)
        if "table" in b.things:
            return _c(cat, "I hide under the table out of sight", [], stealth=True,
                      notes="table is a hiding place, not an instrument")
        return _c(cat, "I leave the room without being seen", [], stealth=True)
    if cat == "method":
        m = r.choice(["climb", "crawl"])
        t = b.thing()
        if m == "climb":
            line = r.choice(["I get up to the roof by climbing the wall", "I reach the window by climbing the wall"])
        elif t and len(b.things) > 1:
            line = f"I reach the {b.thing(excl=(t,))} by crawling under the {t}"
        else:
            line = "I cross the room by crawling"
        return _c(cat, line, [], method=m, notes="by-phrase is a method, not an instrument")
    if cat == "quoted":
        q = r.choice(QUOTES)
        to = f" to {b.npc()}" if b.npcs else ""
        k = r.randrange(4)
        if k == 0:
            return _c(cat, f'I say "{q}"{to}', notes="manner words inside quotes are not the PC's manner")
        if k == 1 and b.carries:
            return _c(cat, f'I say "hit him with my {r.choice(b.carries)}"{to}', notes="quoted tool not used")
        if k == 2:
            return _c(cat, f'I carefully say "{q}"{to}', ["careful"], notes="only the outer adverb counts")
        return _c(cat, f'I tell {b.npc()} "{q}"' if b.npcs else f'I mutter "{q}"',
                  notes="manner words inside quotes are not the PC's manner")
    if cat == "plain":
        if r.random() < 0.15:
            return _c(cat, r.choice(["I wait", "I look around", "I sit down", "I stretch"]))
        v, rest = b.act()
        return _c(cat, f"I {v} {rest}")
    return None


def _noise(line, rng, cat):
    if cat == "adv_typo":
        return line
    x = rng.random()
    if x < 0.2:
        return line.lower() if '"' not in line else line
    if x < 0.4:
        return line + "."
    return line


def generate(scene: dict, n: int, seed) -> list:
    rng = random.Random(f"how-{seed}")
    b = _B(scene, rng)
    out = []
    for i in range(n):
        k = i % len(CATS)
        case = None
        for j in range(len(CATS)):
            case = _build(CATS[(k + j) % len(CATS)], b)
            if case:
                break
        assert case, "scene too sparse"
        case["line"] = _noise(case["line"], rng, case["category"])
        case["id"] = f"how-{seed}-{i:04d}"
        out.append(case)
    rng.shuffle(out)
    return out


def _check(c):
    for k, t in [("id", str), ("category", str), ("line", str), ("manner", list), ("instrument_is_thing_here", bool),
                 ("stealth", bool), ("notes", str), ("manner_alt", list)]:
        assert isinstance(c[k], t), (k, c)
    assert set(c["manner"]) <= CANON and set(c["manner_alt"]) <= CANON, c
    assert c["instrument"] is None or isinstance(c["instrument"], str), c
    assert c["instrument_owned"] in (True, False, None), c
    assert (c["instrument"] is None) == (c["instrument_owned"] is None and not c["instrument_is_thing_here"]), c
    assert not c["instrument_is_thing_here"] or c["instrument"], c
    if STEALTH_MANNERS & set(c["manner"]):
        assert c["stealth"], c
    assert c["category"] in CATS, c


if __name__ == "__main__":
    scene = {"pc": {"id": "PC", "carries": ["dagger", "rope", "bread"], "coin": 12},
             "present": [{"id": "NPC-000003", "role": "innkeeper", "name": "Tam Rook", "pronoun": "she"},
                         {"id": "NPC-000004", "role": "guard", "name": None, "pronoun": "he"}],
             "here": {"id": "LOC-1", "name": "The Gilded Goose", "kind": "inn"},
             "things_here": ["table", "hearth", "door", "stool"], "not_carried": ["sword", "bow", "lantern"]}
    cases = generate(scene, 1000, 1)
    assert cases == generate(scene, 1000, 1)
    for c in cases:
        _check(c)
    for k, v in sorted(Counter(c["category"] for c in cases).items()):
        print(f"{k:12s}{v}")
    for c in random.Random(0).sample(cases, 15):
        print(c["category"], "|", c["line"], "|", c["manner"], c["instrument"], c["instrument_owned"],
              c["instrument_is_thing_here"], c["stealth"])
    print("ok")
