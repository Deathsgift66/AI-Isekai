"""Culture name generators and sociolects (Implementation Spec ticket 1.5, Design v3 section 10 and seeding).

A *culture* is a small phonology (onsets, nuclei, codas, syllable patterns) plus naming customs
(surname style, place-name endings). Everything is a pure function of `(culture, seed)` through
`random.Random`, so a campaign regenerates the same names and the same slang from its seed.

`NameBook` hands out person names per city: exact duplicates within a city are refused, and
pairs within Levenshtein distance 2 are recorded in `collisions` so seeding can rename one of them
(the Narrator must never have to tell Mara from Marra).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

# ---------- phonology ----------

# Weighted inventories. Weights are small integers; `_pick` turns them into a choice.
CULTURES: dict[str, dict] = {
    # Hard, clipped; place-based surnames. Thornwick, Mara Vell.
    "harrow": {
        "onsets": {"b": 3, "d": 3, "g": 2, "h": 3, "k": 2, "m": 4, "n": 3, "r": 3, "s": 3, "t": 4, "w": 3, "th": 2,
                   "br": 1, "gr": 1, "tr": 1, "st": 1, "": 2},
        "nuclei": {"a": 5, "e": 5, "i": 3, "o": 4, "u": 1, "ae": 1, "ea": 1},
        "codas": {"n": 4, "r": 3, "l": 3, "s": 2, "t": 2, "d": 2, "ck": 1, "th": 1, "rn": 1, "ld": 1, "": 4},
        "patterns": {"CVC": 5, "CV": 3, "VC": 1},
        "given_syllables": (1, 2), "surname": "place", "place_endings": ["wick", "ton", "ford", "ham", "mere", "stead", "bury"],
        "sacred": ["the Ninth Bell", "the Hearth", "the Old Oak", "the Quiet Saint"],
    },
    # Open vowels, liquids; two-part flowing names. Vaelirin, Ilsea Moraven.
    "vael": {
        "onsets": {"l": 5, "r": 3, "s": 3, "v": 3, "m": 3, "n": 3, "th": 2, "f": 2, "y": 1, "sh": 1, "": 4},
        "nuclei": {"a": 4, "e": 4, "i": 4, "ae": 2, "ia": 2, "ea": 1, "o": 2, "ie": 1},
        "codas": {"n": 4, "l": 3, "r": 3, "s": 2, "th": 1, "": 6},
        "patterns": {"CV": 5, "CVC": 3, "VC": 1, "V": 1},
        "given_syllables": (2, 3), "surname": "flow", "place_endings": ["lin", "mar", "iel", "wen", "ora", "esse"],
        "sacred": ["the Long Water", "the First Lamp", "the Grey Lady", "the Veil"],
    },
    # Northern; patronymics; heavy codas. Sigrun Halvardsdottir, Torvald Eiriksson.
    "dorn": {
        "onsets": {"b": 2, "d": 2, "f": 2, "g": 3, "h": 4, "k": 3, "r": 3, "s": 4, "t": 3, "v": 2, "th": 2, "sk": 1, "kn": 1, "": 2},
        "nuclei": {"a": 5, "e": 3, "i": 3, "o": 3, "u": 2, "ei": 1, "au": 1},
        "codas": {"r": 4, "n": 3, "l": 3, "ld": 2, "rd": 2, "nn": 1, "k": 2, "g": 1, "rg": 1, "": 2},
        "patterns": {"CVC": 6, "CV": 2, "VC": 1},
        "given_syllables": (1, 2), "surname": "patronymic", "place_endings": ["vik", "fjell", "stad", "dal", "heim", "nes"],
        "sacred": ["the Ice", "the Thunderer", "the Long Night", "the Salt"],
    },
    # Southern trade coast; al-/ibn- forms, long vowels. Samira al-Qadir, Idris ibn Rashid.
    "sahir": {
        "onsets": {"s": 4, "m": 3, "r": 3, "n": 3, "k": 3, "h": 2, "z": 2, "f": 2, "d": 2, "j": 2, "q": 1, "b": 2, "sh": 1, "": 2},
        "nuclei": {"a": 6, "i": 4, "u": 2, "aa": 2, "ii": 1, "ai": 1},
        "codas": {"r": 3, "n": 3, "m": 2, "d": 2, "l": 2, "s": 2, "f": 1, "": 5},
        "patterns": {"CVC": 4, "CV": 4, "CVCC": 0, "VC": 1},
        "given_syllables": (2, 3), "surname": "nisba", "place_endings": ["abad", "ara", "ir", "una", "iyya", "ash"],
        "sacred": ["the Hundred Names", "the Tide", "the Burning Glass", "the Caravan Star"],
    },
}

# Ten-plus semantic slots a culture's slang fills; the generator coins the local words.
SLANG_SLOTS = ["money", "outsider", "a guard", "drunk", "a lie", "good", "bad", "a fool", "hurry", "trouble",
               "a friend", "the boss", "food", "cheap", "home"]
GREETING_SLOTS = ["hello", "goodbye", "well met", "good night", "thank you"]
IDIOM_SHAPES = [("to {verb} the {noun}", "to {meaning}"), ("{noun} before {noun2}", "{meaning}"),
                ("as {adj} as a {noun}", "very {adj}"), ("the {noun} remembers", "{meaning}")]
IDIOM_MEANINGS = ["waste effort", "owe a debt", "speak the truth", "lose your nerve", "arrive too late",
                  "be cheated", "forgive", "keep a secret", "work hard", "be unlucky", "be stubborn"]
IDIOM_WORDS = {"verb": ["carry", "burn", "count", "wake", "salt", "mend", "cross", "feed"],
               "noun": ["lantern", "river", "gate", "anvil", "well", "bell", "goat", "ash", "boat", "wall"],
               "adj": ["grey", "patient", "cold", "loud", "sharp", "hungry"]}


def _pick(rng: random.Random, table: dict[str, int]) -> str:
    keys, weights = zip(*((k, w) for k, w in table.items() if w > 0))
    return rng.choices(keys, weights)[0]


def syllable(rng: random.Random, culture: dict) -> str:
    pat = _pick(rng, culture["patterns"])
    s = ""
    for i, ch in enumerate(pat):
        if ch == "C":
            s += _pick(rng, culture["onsets"]) if i == 0 else _pick(rng, culture["codas"])
        elif ch == "V":
            s += _pick(rng, culture["nuclei"])
    return s


def word(rng: random.Random, culture: dict, syllables: int) -> str:
    out = ""
    for _ in range(syllables):
        out += syllable(rng, culture)
    return _tidy(out)


def _tidy(s: str) -> str:
    """Collapse triple letters and awkward doubles at joins; title-case."""
    out = []
    for ch in s:
        if len(out) >= 2 and out[-1] == ch and out[-2] == ch:
            continue
        out.append(ch)
    return "".join(out).capitalize()


def derive_culture(seed: str | int, label: str) -> dict:
    """A procedural culture: a sample of the inventories above, re-weighted, with its own endings.
    Used when seeding wants a people the built-in tables do not cover."""
    rng = random.Random(f"{seed}:culture:{label}")
    base = CULTURES[rng.choice(sorted(CULTURES))]
    cult = {}
    for key in ("onsets", "nuclei", "codas"):
        items = [(k, w) for k, w in base[key].items()]
        keep = rng.sample(items, max(3, len(items) * 2 // 3))
        cult[key] = {k: max(1, w + rng.randint(-1, 2)) for k, w in keep}
        if key != "nuclei":
            cult[key].setdefault("", 2)
    cult["patterns"] = {"CVC": rng.randint(2, 6), "CV": rng.randint(2, 6), "VC": 1}
    lo = rng.randint(1, 2)
    cult["given_syllables"] = (lo, lo + 1)
    cult["surname"] = rng.choice(["place", "flow", "patronymic", "nisba", "trade"])
    cult["place_endings"] = rng.sample(sum((c["place_endings"] for c in CULTURES.values()), []), 5)
    cult["sacred"] = rng.sample(sum((c["sacred"] for c in CULTURES.values()), []), 3)
    cult["label"] = label
    return cult


def culture(name_or_spec: str | dict) -> dict:
    return CULTURES[name_or_spec] if isinstance(name_or_spec, str) else name_or_spec


# ---------- names ----------

TRADES = ["Smith", "Cooper", "Fletcher", "Miller", "Weaver", "Tanner", "Carter", "Mason", "Fisher", "Baker"]


# A given name is matched in text as a word (memory, name masking, address): one that is also a common small word of
# English ("The Malham", "Dad Unton", found cycling games) turns every "the" or "dad" into that person.
NOT_A_NAME = frozenset("""the and but not nor for yet you your his her him its our they them this that then than there
    who what when where why how all any are was were has had have can may might must will shall did does done one two
    off out per via yes now new old own sir mam mum mom dad pop papa mama son kin man men boy lad lass gal guy bro sis
    wife aunt uncle nan gran lord lady king dame sire god gods hey hello hi bye see say said ask yes nay aye""".split())


def _not_a_word(w: str) -> str:
    """A name that is a common word, changed without drawing again (the shared stream, and every name after this one in
    the world, stay exactly as they were): "The" -> "Thea", "Dad" -> "Dada"."""
    for tail in ("a", "o", "is", "an", "el"):
        if (w + tail).lower() not in NOT_A_NAME:
            return w + tail
    return w + "ael"


def given_name(rng: random.Random, culture: dict) -> str:
    lo, hi = culture["given_syllables"]
    for _ in range(20):
        w = word(rng, culture, rng.randint(lo, hi))
        if 3 <= len(w) <= 10:
            return _not_a_word(w) if w.lower() in NOT_A_NAME else w
    return _not_a_word(w) if w.lower() in NOT_A_NAME else w


def surname(rng: random.Random, culture: dict, parent_given: str | None = None) -> str:
    style = culture["surname"]
    if style == "place":
        return word(rng, culture, 1) + rng.choice(culture["place_endings"])
    if style == "patronymic":
        parent = parent_given or given_name(rng, culture)
        return parent + rng.choice(["sson", "sdottir", "sen"])
    if style == "nisba":
        return rng.choice(["al-", "ibn ", "bint "]) + given_name(rng, culture)
    if style == "trade":
        return rng.choice(TRADES)
    return word(rng, culture, 2)  # flow


def place_name(rng: random.Random, culture: dict) -> str:
    return _tidy(word(rng, culture, rng.randint(1, 2)).lower() + rng.choice(culture["place_endings"]))


# ---------- collision detection ----------

def levenshtein(a: str, b: str, cap: int = 2) -> int:
    """Edit distance, or cap+1 for any distance over `cap`."""
    try:
        from rapidfuzz.distance import Levenshtein
    except ImportError:
        return _levenshtein_py(a, b, cap)
    return Levenshtein.distance(a, b, score_cutoff=cap)


def _levenshtein_py(a: str, b: str, cap: int = 2) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return min(prev[-1], cap + 1)


def _deletions(s: str, depth: int = 2) -> set[str]:
    out, frontier = {s}, {s}
    for _ in range(depth):
        frontier = {w[:i] + w[i + 1:] for w in frontier for i in range(len(w))}
        out |= frontier
    return out


@dataclass
class NameBook:
    """Hands out unique person names per city and flags near-collisions.

    `collisions` lists `(city, new_name, existing_name, distance)` for every pair within edit
    distance 2 (case-insensitive). Exact duplicates within a city never happen; the generator
    retries. Across cities duplicates are allowed (two villages can each have a Tam)."""
    culture: dict
    seed: str | int
    names: dict[str, set[str]] = field(default_factory=dict)
    _index: dict[str, dict[str, set[str]]] = field(default_factory=dict)
    collisions: list[tuple[str, str, str, int]] = field(default_factory=list)
    _rng: random.Random = field(init=False)

    def __post_init__(self):
        self.culture = culture(self.culture)
        self._rng = random.Random(f"{self.seed}:names:{self.culture.get('label', '')}")

    def person(self, city: str) -> str:
        taken = self.names.setdefault(city, set())
        for _ in range(200):
            full = f"{given_name(self._rng, self.culture)} {surname(self._rng, self.culture)}"
            if full.lower() not in {n.lower() for n in taken}:
                break
        else:
            raise RuntimeError(f"name space exhausted in {city}")
        self._flag(city, full)
        taken.add(full)
        return full

    def _flag(self, city: str, full: str) -> None:
        idx = self._index.setdefault(city, {})
        key = full.lower()
        seen = set()
        for d in _deletions(key):
            for other in idx.get(d, ()):
                if other in seen:
                    continue
                seen.add(other)
                dist = levenshtein(key, other)
                if dist <= 2:
                    orig = next(n for n in self.names[city] if n.lower() == other)
                    self.collisions.append((city, full, orig, dist))
        for d in _deletions(key):
            idx.setdefault(d, set()).add(key)

    def place(self) -> str:
        return place_name(self._rng, self.culture)


# ---------- sociolects ----------

def sociolect(culture_spec: str | dict, seed: str | int, city: str = "", n: int | None = None) -> list[dict]:
    """10-20 local terms with usage rates: `{term, kind, meaning, rate}`.

    kinds: greeting (said on meeting or parting), oath (sworn by something sacred here), slang
    (a local word for a common thing), idiom (a figure of speech). `rate` is how often a
    resident uses the term where the slot comes up; the prose check in Implementation Spec
    section 9.2 wants at least one local term per 8 lines from residents whose voice card says so."""
    cult = culture(culture_spec)
    rng = random.Random(f"{seed}:sociolect:{cult.get('label', culture_spec if isinstance(culture_spec, str) else '')}:{city}")
    n = n if n is not None else rng.randint(10, 20)
    out, used = [], set()

    def coin(syl=(1, 2)):
        for _ in range(30):
            w = word(rng, cult, rng.randint(*syl)).lower()
            if w not in used and len(w) >= 2:
                used.add(w)
                return w
        return w

    greetings = rng.sample(GREETING_SLOTS, min(len(GREETING_SLOTS), max(2, n // 5)))
    for g in greetings:
        out.append({"term": coin().capitalize(), "kind": "greeting", "meaning": g, "rate": round(rng.uniform(0.5, 0.9), 2)})
    for sacred in rng.sample(cult["sacred"], min(len(cult["sacred"]), max(1, n // 6))):
        out.append({"term": f"By {sacred}!", "kind": "oath", "meaning": "an oath of surprise or anger",
                    "rate": round(rng.uniform(0.1, 0.3), 2)})
    n_idiom = max(1, n // 5)
    for shape, gloss in rng.sample(IDIOM_SHAPES, min(len(IDIOM_SHAPES), n_idiom)):
        fill = {k: rng.choice(v) for k, v in IDIOM_WORDS.items()}
        fill["noun2"] = rng.choice([w for w in IDIOM_WORDS["noun"] if w != fill["noun"]])
        meaning = rng.choice(IDIOM_MEANINGS)
        out.append({"term": shape.format(**fill), "kind": "idiom", "meaning": gloss.format(meaning=meaning, **fill),
                    "rate": round(rng.uniform(0.05, 0.15), 2)})
    slots = rng.sample(SLANG_SLOTS, min(len(SLANG_SLOTS), n - len(out)))
    for s in slots:
        out.append({"term": coin(), "kind": "slang", "meaning": s, "rate": round(rng.uniform(0.2, 0.5), 2)})
    return out[:max(10, min(20, n))]


if __name__ == "__main__":  # pragma: no cover
    for c in CULTURES:
        book = NameBook(c, "demo")
        print(c, [book.person("capital") for _ in range(6)], book.place())
    for t in sociolect("harrow", "demo", "Thornwick"):
        print(t)
