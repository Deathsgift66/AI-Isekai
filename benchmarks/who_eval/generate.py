"""Independent randomized generator of who-recognition cases (stdlib only, seeded).

generate(cast, n, seed) -> list of case dicts with ground truth in IDS.
See describe() for the categories.
"""
import random
from collections import Counter

DEEDS = ["attack", "hit", "punch", "shove", "kick", "grab", "slap", "tackle", "hug",
         "poke", "push", "trip", "bump", "nudge", "stab", "pinch", "kiss", "tickle"]
POSS_VERBS = ["grab", "pinch", "tug", "pull", "poke", "kiss", "shake", "slap"]
PARTS = ["purse", "hand", "sleeve", "arm", "hair", "cloak", "nose", "belt", "hat"]
PRON = {"he": "him", "she": "her", "they": "them"}
SAYINGS = ["good evening", "I need a room for the night", "I mean no harm",
           "it is cold tonight", "hello there", "can you help me"]
GLANCES = ["glares at me", "sighs", "laughs", "nods", "walks over to me", "looks away",
           "frowns", "smiles at me", "shrugs", "mutters something"]
CATS = ["deed_role", "deed_name", "pronoun", "possessive", "speech", "about",
        "narration", "absent", "dup_role", "self_room"]
NOISE = ["lower", "nopunct", "lol", "pls", "i", "double", "typo", "clause"]
CLAUSES = ["and then sit down", "and then look around", "then wait", "and then stretch"]
NO_I = {"speech", "narration", "self_room"}
NO_CLAUSE = {"narration"}


def describe() -> str:
    return ("Ten equally weighted categories of randomized player lines with id-based ground truth: "
            "deed by role (many verbs, optional articles); deed by known name (full/first/lowercase); "
            "pronoun deed after a 'talk to X' prelude; possessive/body part ('the widow's hand', with "
            "or without apostrophe); speech to someone (say/tell/ask/whisper/shout/thank/greet, quoted "
            "or not, vocative); talking about Y to X (addressee X, mentioned Y); third-person narration "
            "(actor other); deeds against absent or nonexistent people (none); duplicate roles "
            "(singular -> target_any_of, plural/both -> target_ids); self deeds and room addresses. "
            "About 40% of lines get messiness: lowercase, dropped punctuation, lol/pls, leading 'i', "
            "double spaces, a one-letter verb typo (never in names/roles), or a trailing clause.")


def _plural(r):
    if r.endswith("y") and len(r) > 1 and r[-2] not in "aeiou":
        return r[:-1] + "ies"
    return r + ("es" if r.endswith(("s", "sh", "ch", "x")) else "s")


class _Build:
    def __init__(self, cast, rng, typo):
        self.rng, self.typo, self.typod = rng, typo, False
        self.present = cast.get("present", [])
        self.absent = cast.get("absent", [])
        self.nonexist = cast.get("nonexistent_roles", [])
        cnt = Counter(p["role"] for p in self.present)
        self.uniq = [p for p in self.present if cnt[p["role"]] == 1]
        self.dups = sorted(r for r, c in cnt.items() if c >= 2)
        self.prole = set(cnt)

    def verb(self, w):
        if self.typo and not self.typod and len(w) >= 4:
            i = self.rng.randint(1, len(w) - 3)
            if w[i] != w[i + 1]:
                self.typod = True
                return w[:i] + w[i + 1] + w[i] + w[i + 2:]
        return w

    def deed(self, v, obj):
        v = self.verb(v)
        return f"{v} the hand of {obj}" if v.startswith("ki") and v[-1] in "s" and len(v) == 4 \
            else f"{v} {obj}"

    def role(self, r, bare=False):
        return r if bare else "the " + r

    def nameform(self, p, lower=None):
        n = p["name"]
        s = self.rng.choice([n, n.split()[0]])
        if lower is None:
            lower = self.rng.random() < 0.3
        return s.lower() if lower else s

    def ref(self, p):
        if p.get("name") and self.rng.random() < 0.4:
            return self.nameform(p, False)
        return "the " + p["role"]

    def pick(self, seq):
        return self.rng.choice(seq) if seq else None


def _deed_role(b):
    p = b.pick(b.uniq)
    if not p:
        return None
    obj = b.role(p["role"], b.rng.random() < 0.15)
    return {"line": b.deed(b.rng.choice(DEEDS), obj), "target_ids": [p["id"]]}


def _deed_name(b):
    p = b.pick([q for q in b.present if q.get("name")])
    if not p:
        return None
    return {"line": b.deed(b.rng.choice(DEEDS), b.nameform(p)), "target_ids": [p["id"]]}


def _pronoun(b):
    p = b.pick(b.uniq)
    if not p:
        return None
    v = b.rng.choice([d for d in DEEDS if d != "kiss"])
    return {"prelude": ["talk to the " + p["role"]], "line": f"{b.verb(v)} {PRON.get(p.get('pronoun'), 'them')}",
            "target_ids": [p["id"]]}


def _possessive(b):
    p = b.pick(b.present if b.rng.random() < 0.4 else b.uniq) or b.pick(b.present)
    if not p or (not p.get("name") and p not in b.uniq):
        return None
    if p.get("name") and (p not in b.uniq or b.rng.random() < 0.4):
        owner = b.nameform(p, False)
    else:
        owner = "the " + p["role"]
    owner += "'s" if b.rng.random() < 0.6 else "s"
    v = b.verb(b.rng.choice(POSS_VERBS))
    return {"line": f"{v} {owner} {b.rng.choice(PARTS)}", "target_ids": [p["id"]]}


def _speech(b):
    r = b.rng
    named = [q for q in b.present if q.get("name")]
    if named and r.random() < 0.25:
        p = r.choice(named)
        nm = r.choice([p["name"], p["name"].split()[0]])
        return {"line": f'"{nm}, {r.choice(["can you help me?", "I need a word.", "hello!"])}"',
                "addressee_ids": [p["id"]]}
    p = b.pick(b.uniq) or b.pick(b.present)
    if not p:
        return None
    x = b.ref(p) if p in b.uniq else (b.nameform(p, False) if p.get("name") else None)
    if x is None:
        return None
    q = r.choice(SAYINGS)
    t = r.randrange(8)
    if t == 0:
        line = f'{b.verb("say")} to {x} "{q}"'
    elif t == 1:
        line = f"{b.verb('tell')} {x} {q}"
    elif t == 2:
        line = f"{b.verb('ask')} {x} for a room"
    elif t == 3:
        line = f'{b.verb("whisper")} to {x} "{q}"'
    elif t == 4:
        line = f"{b.verb('shout')} at {x}"
    elif t == 5:
        line = f"{b.verb('thank')} {x}"
    elif t == 6:
        line = f"{b.verb('greet')} {x}"
    else:
        line = f"{b.verb('ask')} {x} where the well is"
    return {"line": line, "addressee_ids": [p["id"]]}


def _about(b):
    r = b.rng
    x = b.pick(b.uniq)
    ys = [q for q in b.present if q is not x] + [a for a in b.absent if a["role"] not in b.prole]
    ys = [y for y in ys if (y in b.uniq or y in b.absent or y.get("name")) and y["id"] != (x or {}).get("id")]
    y = b.pick(ys)
    if not x or not y:
        return None
    yr = b.nameform(y, False) if y.get("name") and (y not in b.uniq and y not in b.absent
                                                        or r.random() < 0.4) else "the " + y["role"]
    xr = "the " + x["role"]
    t = r.randrange(4)
    line = [f"{b.verb('ask')} {xr} about {yr}", f"{b.verb('tell')} {xr} that {yr} is a liar",
            f"{b.verb('ask')} {xr} if {yr} can be trusted", f"{b.verb('ask')} {xr} what {yr} wants"][t]
    return {"line": line, "addressee_ids": [x["id"]], "mentioned_ids": [y["id"]]}


def _narration(b):
    p = b.pick(b.uniq) if b.rng.random() < 0.7 else b.pick([q for q in b.present if q.get("name")])
    if not p:
        return None
    who = "the " + p["role"] if p in b.uniq and (not p.get("name") or b.rng.random() < 0.6) \
        else b.nameform(p, False)
    return {"line": f"{who} {b.rng.choice(GLANCES)}", "actor": "other", "actor_id": p["id"]}


def _absent(b):
    opts = [("n", r) for r in b.nonexist if r not in b.prole]
    opts += [("a", a) for a in b.absent if a["role"] not in b.prole]
    k = b.pick(opts)
    if not k:
        return None
    bare = b.rng.random() < 0.15
    if k[0] == "n":
        obj = b.role(k[1], bare)
    elif k[1].get("name") and b.rng.random() < 0.6:
        obj = b.nameform(k[1])
    else:
        obj = b.role(k[1]["role"], bare)
    return {"line": b.deed(b.rng.choice(DEEDS), obj), "none": True}


def _dup(b):
    if not b.dups:
        return None
    r = b.rng.choice(b.dups)
    ids = [p["id"] for p in b.present if p["role"] == r]
    v = b.verb(b.rng.choice([d for d in DEEDS if d != "kiss"]))
    pl = _plural(r)
    forms = [(f"{v} the {r}", "any"), (f"{v} the {pl}", "all"), (f"{v} all the {pl}", "all")]
    if len(ids) == 2:
        forms.append((f"{v} both {pl}", "all"))
    line, kind = b.rng.choice(forms)
    return {"line": line, ("target_any_of" if kind == "any" else "target_ids"): ids}


def _self_room(b):
    r = b.rng
    if r.random() < 0.5:
        v = r.choice(["hug", "slap", "pinch", "poke", "punch", "kick"])
        return {"line": f"{b.verb(v)} myself", "target_ids": ["PC"]}
    line = r.choice(["Everyone, listen up!", "Hey everyone, listen up", "Attention everybody!",
                     "Everyone, I have an announcement", "Listen up, everyone!",
                     'say to everyone "good evening"'])
    return {"line": line, "addressee_ids": ["room"]}


BUILDERS = [_deed_role, _deed_name, _pronoun, _possessive, _speech, _about, _narration,
            _absent, _dup, _self_room]


def _noisy(line, ops, cat, rng):
    if "clause" in ops and cat not in NO_CLAUSE:
        line = line.rstrip() + " " + rng.choice(CLAUSES)
    if "nopunct" in ops:
        line = line.rstrip(".!?")
    if "lower" in ops:
        line = line.lower()
    if "i" in ops and cat not in NO_I:
        line = "i " + line
    if "double" in ops and " " in line:
        i = rng.choice([k for k, c in enumerate(line) if c == " "])
        line = line[:i] + "  " + line[i + 1:]
    for w in ("lol", "pls"):
        if w in ops:
            line = line.rstrip() + " " + w
    return line


def generate(cast: dict, n: int, seed: int) -> list:
    out = []
    for i in range(n):
        rng = random.Random(f"{seed}/{i}")
        perm = random.Random(f"{seed}/perm{i // 10}").sample(range(10), 10)
        first = perm[i % 10]
        ops = set(rng.sample(NOISE, rng.choice([1, 2]))) if rng.random() < 0.4 else set()
        res, ci = None, first
        for k in range(10):
            ci = (first + k) % 10
            b = _Build(cast, rng, "typo" in ops)
            res = BUILDERS[ci](b)
            if res:
                break
        if not res:
            continue
        case = {"id": f"g_{seed}_{i}", "category": CATS[ci]}
        if res.get("prelude"):
            case["prelude"] = res.pop("prelude")
        res["line"] = _noisy(res["line"], ops, CATS[ci], rng)
        case.update(res)
        out.append(case)
    return out
