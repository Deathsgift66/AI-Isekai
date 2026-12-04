"""Independent randomized generator of what-recognition cases (stdlib only, seeded).

generate(scene, n, seed) -> list of case dicts; ground truth in act/object/target_ids/amount/deed.
Depends only on the scene dict, never on engine code. See describe().
"""
import random
import re
from collections import Counter

ACTS = {"speech", "question", "attack", "steal", "give", "buy", "sell", "take", "drop", "move",
        "look", "search", "wait", "rest", "eat", "drink", "gesture", "craft", "use",
        "inventory", "other"}
CATS = ["imp_attack", "imp_pronoun", "first_person", "typo_deed", "speech_vs_deed", "question",
        "speech", "buy", "sell", "give", "take_drop", "eat_drink", "inventory", "look_search",
        "wait_rest", "move", "gesture", "steal", "craft_use", "compound", "idiom"]

ATK = ["punch", "slap", "shove", "kick", "trip", "tackle", "stab", "smack", "headbutt", "hit",
       "clobber", "whack", "backhand", "bash"]
OBJ = {"he": "him", "she": "her", "they": "them"}
FIXT = {"door", "wall", "hearth", "table", "bar", "floor", "window", "ceiling", "stairs", "fire",
        "roof", "counter", "bench", "fireplace", "chimney", "stool", "chair", "bed", "shelf"}
EATW = {"bread", "apple", "cheese", "stew", "meat", "jerky", "biscuit", "carrot", "pie", "fish",
        "sausage", "porridge", "pastry", "ration", "rations", "loaf", "soup", "egg", "eggs", "fruit"}
DRINKW = {"ale", "water", "wine", "mead", "beer", "milk", "tea", "cider", "juice"}
PRODUCTS = ["torch", "rope", "arrow", "bandage", "whistle", "charm", "candle", "net", "spear"]
PHRASES = ["good evening", "hello there", "I mean no harm", "nice weather we're having",
           "it is cold tonight", "may the road treat you well"]
BAD_TYPO = {"garb", "salp", "tame", "pick", "kcik"}


def describe() -> str:
    return (
        "21 equally weighted categories of free-text player lines, ground truth = act/object/target_ids/"
        "amount/deed: imp_attack (verb-first, no 'I'); imp_pronoun (him/her/them after a prelude "
        "line); first_person ('I punch/take/drop/steal...'); typo_deed (one-letter verb typo); "
        "speech_vs_deed (words 'tell/threaten to punch' = speech vs deed 'knock out' = attack); "
        "question (ask X about/where/what); speech (greet/tell/thank, quoted or not); buy (amount = "
        "quantity, null if unstated); sell; give (items or N coin, amount = coins); take_drop; "
        "eat_drink (own items); inventory; look_search; wait_rest; move (real and nonexistent "
        "places, object=place, null for plain leave); gesture; steal; craft_use; compound "
        "('grab the bread and run' -> first act); idiom (steal a glance=look, kill time=wait, "
        "break the ice=speech, hit the road=move, take a nap=rest... with not_acts). Rules: people are "
        "referenced only unambiguously (name, unique role, unique pronoun); debatable verbs "
        "(poke, rob, shove X out) are never generated; deed=False only for speech, question, inventory. "
        "~40% of lines get mess: lowercase, no punctuation, double space, or one verb typo.")


def _a(w):
    return ("an " if w[0].lower() in "aeiou" else "a ") + w


class _B:
    def __init__(self, scene, rng):
        self.rng = rng
        self.sc = scene
        self.pc = scene.get("pc", {})
        self.present = scene.get("present", [])
        self.absent = scene.get("absent", [])
        self.places = scene.get("places", [])
        self.nonex = scene.get("nonexistent_places", [])
        self.things = scene.get("things_here", [])
        self.nonrole = scene.get("nonexistent_roles", [])
        self.here = scene.get("here", {})
        self.part = scene.get("time", {}).get("part")
        self.carries = [re.sub(r"^(?:a|an|the)\s+", "", c).split(",")[0].strip() for c in self.pc.get("carries", [])]   # "my a stub, soft ...": what a player calls it
        self.coin = int(self.pc.get("coin", 0) or 0)
        self.rc = Counter(p["role"] for p in self.present)
        self.firsts = Counter(p["name"].split()[0] for p in self.present if p.get("name"))
        self.pc_pron = Counter(p.get("pronoun") for p in self.present)
        self.elig = [p for p in self.present if p.get("name") or self.rc[p["role"]] == 1]
        self.typo = False
        self.typoed = False

    # ---------- helpers
    def ch(self, seq):
        return self.rng.choice(seq)

    def ref(self, p):
        o = []
        if p.get("name"):
            o += [p["name"]] * 2
            f = p["name"].split()[0]
            if " " in p["name"] and self.firsts[f] == 1:
                o.append(f)
        if self.rc[p["role"]] == 1:
            o.append("the " + p["role"])
        return self.ch(o)

    def person(self):
        return self.ch(self.elig) if self.elig else None

    def v(self, verb):
        if not self.typo or self.typoed:
            return verb
        head, _, tail = verb.partition(" ")
        if len(head) < 4:
            return verb
        r, w = self.rng, head
        i = r.randint(1, len(w) - 2)
        op = r.choice(["swap", "drop", "dbl"])
        if op == "swap" and len(w) >= 4 and w[1] != w[2] and i <= len(w) - 3:
            t = w[:i] + w[i + 1] + w[i] + w[i + 2:]
        elif op == "drop":
            t = w[:i] + w[i + 1:]
        else:
            t = w[:i] + w[i] + w[i:]
        if t == w or t in BAD_TYPO:
            return verb
        self.typoed = True
        return (t + " " + tail).strip()

    def wrap(self, vp, mode="any"):
        if mode == "any":
            mode = self.ch(["imp", "imp", "fp"])
        if mode == "imp":
            s = vp[0].upper() + vp[1:]
        else:
            s = self.ch(["I {}", "I {}", "I'll {}", "I want to {}", "I try to {}", "I just {}"]).format(vp)
        return s + self.ch(["", ".", "!", "."])

    @staticmethod
    def M(act, obj=None, tg=(), amount=None, deed=True, notes=""):
        return {"act": act, "object": obj, "target_ids": list(tg), "amount": amount,
                "deed": deed, "notes": notes}

    def foods(self):
        return [c for c in self.carries if set(c.lower().split()) & EATW]

    def drinks(self):
        return [c for c in self.carries if set(c.lower().split()) & DRINKW]

    def usable(self):
        return [c for c in self.carries if not (set(c.lower().split()) & (EATW | DRINKW | {"coin", "coins"}))]

    # ---------- vp builders: return (vp, meta) or None
    def attack_text(self, r):
        k = self.rng.randint(0, 6)
        if k == 0:
            return f"{self.v(self.ch(ATK))} {r}"
        return [None, f"{self.v('knock')} {r} out", f"hit {r} in the face",
                f"{self.v('throw')} a punch at {r}", f"{self.v('swing')} at {r}",
                f"kick {r} in the shins", f"slap {r} across the face"][k]

    def vp_attack(self):
        p = self.person()
        if not p:
            return None
        return self.attack_text(self.ref(p)), self.M("attack", None, [p["id"]], notes="physical attack on person")

    def vp_take(self):
        pool = [t for t in self.things if t.lower() not in FIXT] or list(self.things)
        if not pool:
            return None
        t = self.ch(pool)
        vb = self.ch(["grab", "take", "pick up", "snatch"])
        return f"{self.v(vb)} the {t}", self.M("take", t, notes="pick up a thing in the room")

    def vp_drop(self):
        if not self.carries:
            return None
        it = self.ch(self.carries)
        vb = self.ch(["drop", "discard", "put down", "throw away"])
        return f"{self.v(vb)} my {it}", self.M("drop", it, notes="drop own item")

    def vp_eat(self):
        f = self.foods()
        if not f:
            return None
        it = self.ch(f)
        k = self.rng.randint(0, 3)
        vp = [f"{self.v('eat')} my {it}", f"{self.v('devour')} the {it}", f"{self.v('munch')} on my {it}",
              f"take a bite of my {it}"][k]
        return vp, self.M("eat", it, notes="eat own item")

    def vp_drink(self):
        d = self.drinks()
        if not d:
            return None
        it = self.ch(d)
        k = self.rng.randint(0, 3)
        vp = [f"{self.v('drink')} my {it}", f"{self.v('gulp')} down the {it}", f"{self.v('chug')} my {it}",
              f"take a sip of my {it}"][k]
        return vp, self.M("drink", it, notes="drink own item")

    def vp_steal(self):
        p = self.person()
        if not p:
            return None
        r = self.ref(p)
        pool = list(p.get("carries") or []) or list(p.get("sells") or [])
        it = self.ch(pool) if pool else "coin purse"
        vb = self.v(self.ch(["steal", "swipe", "filch", "lift"]))
        k = self.rng.randint(0, 3)
        if k == 0:
            return f"{self.v('pickpocket')} {r}", self.M("steal", None, [p["id"]], notes="pickpocket, no item named")
        if k == 1:
            return f"steal from {r}", self.M("steal", None, [p["id"]], notes="no item named")
        if k == 2:
            return f"{vb} the {it} from {r}", self.M("steal", it, [p["id"]])
        return f"{vb} {r}'s {it}", self.M("steal", it, [p["id"]])

    def vp_gesture(self):
        r = self.rng
        if r.random() < 0.3:
            return self.ch(["shrug", "nod", "sigh", "yawn", "stretch", "smile", "frown"]), \
                self.M("gesture", None, [], notes="bare gesture, no target")
        p = self.person()
        if not p:
            return None
        x = self.ref(p)
        vp = self.ch([f"wave at {x}", f"nod to {x}", f"bow to {x}", f"smile at {x}",
                      f"wink at {x}", f"salute {x}", f"give {x} a nod", f"tip my hat to {x}"])
        return vp, self.M("gesture", None, [p["id"]], notes="gesture at person; 'give X a nod' is not give")

    def vp_give(self):
        p = self.person()
        if not p:
            return None
        x = self.ref(p)
        if self.coin >= 1 and self.rng.random() < 0.5:
            n = self.rng.randint(1, min(self.coin, 20))
            c = "coin" if n == 1 or self.rng.random() < 0.5 else "coins"
            vp = self.ch([f"give {x} {n} {c}", f"give {n} {c} to {x}", f"hand {x} {n} {c}"])
            return vp, self.M("give", "coin", [p["id"]], n, notes="amount = coins")
        if not self.carries:
            return None
        it = self.ch(self.carries)
        vp = self.ch([f"give {x} my {it}", f"hand {x} my {it}", f"give my {it} to {x}", f"hand my {it} to {x}"])
        return vp, self.M("give", it, [p["id"]], notes="gift of own item")

    def vp_look(self):
        k = self.rng.randint(0, 4)
        if k == 0 or (k <= 2 and not self.things):
            return self.ch(["look around", "glance around", "survey the room", "take a look around"]), \
                self.M("look", None, [], notes="look at the room")
        if k <= 2:
            t = self.ch(self.things)
            return f"{self.ch(['look at', 'examine', 'inspect', 'study'])} the {t}", self.M("look", t)
        p = self.person()
        if not p:
            return None
        return f"{self.ch(['look at', 'examine'])} {self.ref(p)}", self.M("look", None, [p["id"]])

    def vp_search(self):
        if self.rng.random() < 0.35 or not self.things:
            return self.ch(["search the room", "search around"]), self.M("search", None, [], notes="search room")
        t = self.ch(self.things)
        vp = self.ch([f"search the {t}", f"rummage through the {t}", f"search the {t} for anything useful"])
        return vp, self.M("search", t)

    def vp_wait(self):
        return self.ch(["wait", "wait here", "wait a while", "wait a bit", "wait around", "just wait",
                        "wait for a moment"]), self.M("wait")

    def vp_rest(self):
        return self.ch(["rest", "sleep", "take a nap", "get some sleep", "rest a while",
                        "lie down and sleep", "catch some sleep", "have a nap", "doze off",
                        "go to sleep"]), self.M("rest", notes="'take a nap' is rest, not take")

    def vp_move(self):
        r = self.rng
        pool = [pl["name"] for pl in self.places] + list(self.nonex)
        if pool and r.random() < 0.7:
            nm = self.ch(pool)
            vb = self.ch(["go to", "head to", "walk to", "travel to", "make my way to", "set off for"])
            note = "nonexistent place, intent is still move" if nm in self.nonex else "move to place"
            return f"{vb} {nm}", self.M("move", nm, [], notes=note)
        opts = ["leave", "step outside", "head out", "exit", "go outside"]
        k = self.here.get("kind", "")
        if k.isalpha():
            opts.append(f"leave the {k}")
        return self.ch(opts), self.M("move", None, [], notes="plain leave, no destination")

    def vp_craft(self):
        pr = self.ch(PRODUCTS)
        return f"{self.ch(['craft', 'make', 'fashion', 'build'])} {_a(pr)}", self.M("craft", pr)

    def vp_use(self):
        u = self.usable()
        if not u:
            return None
        it = self.ch(u)
        k = self.rng.randint(0, 3)
        if k == 3 and self.things:
            t = self.ch(self.things)
            return f"use my {it} on the {t}", self.M("use", it, [], notes="target is a thing, not a person")
        return [f"use my {it}", f"use the {it}", f"make use of my {it}", f"use my {it}"][k], self.M("use", it)

    def vp_buy(self):
        sellers = [p for p in self.elig if p.get("sells")]
        if not sellers:
            return None
        p = self.ch(sellers)
        x, it = self.ref(p), self.ch(p["sells"])
        it = {"room_night": "room for the night"}.get(it, it).replace("_", " ")   # a stock key ("room_night") is no word a player types
        vb = self.ch(["buy", "purchase"])
        if self.rng.random() < 0.4 or it == "room for the night":
            return f"{vb} {'a ' if it == 'room for the night' else ''}{it} from {x}", self.M("buy", it, [p["id"]], None, notes="no quantity stated -> amount null")
        n = self.rng.randint(2, 6)
        return f"{vb} {n} {it} from {x}", self.M("buy", it, [p["id"]], n, notes="amount = quantity")

    def vp_sell(self):
        p = self.person()
        if not p or not self.carries:
            return None
        x, it = self.ref(p), self.ch(self.carries)
        vp = self.ch([f"sell my {it} to {x}", f"sell {x} my {it}"])
        return vp, self.M("sell", it, [p["id"]], notes="no amount stated -> null")

    def vp_question(self):
        p = self.person()
        if not p:
            return None
        x = self.ref(p)
        opts = [f"ask {x} about the weather", f"ask {x} what time it is", f"ask {x} how business is",
                f"ask {x} who runs this place", f"ask {x} about the road ahead"]
        for pl in self.places:
            opts.append(f"ask {x} where {pl['name']} is")
        for ro in self.nonrole[:3]:
            opts.append(f"ask {x} if there is {_a(ro)} nearby")
        for a in self.absent:
            if a.get("name"):
                opts.append(f"ask {x} where {a['name']} is")
            elif self.rc[a["role"]] == 0:
                opts.append(f"ask {x} where the {a['role']} is")
        return self.ch(opts), self.M("question", None, [p["id"]], deed=False, notes="question addressed to person")

    def vp_speech(self):
        p = self.person()
        if not p:
            return None
        x = self.ref(p)
        vp = self.ch([f"say hello to {x}", f"greet {x}", f"tell {x} I need a room", f"tell {x} to leave",
                      f"tell {x} to get lost", f"thank {x}", f"apologize to {x}", f"whisper to {x}",
                      f"warn {x} to back off", f"order {x} to sit down", f"insult {x}",
                      f"threaten to punch {x}", f"yell at {x} to go away", f"wish {x} well"])
        return vp, self.M("speech", None, [p["id"]], deed=False, notes="words only")

    def vp_speech_quoted(self):
        p = self.person()
        if not p:
            return None
        x, ph = self.ref(p), self.ch(PHRASES)
        k = self.rng.randint(0, 2)
        if k == 2 and self.part in ("morning", "afternoon", "evening"):
            line = f'"Good {self.part}, {x}."'
        elif k == 1:
            line = f'"{ph[0].upper() + ph[1:]}," I say to {x}.'
        else:
            line = f'say "{ph}" to {x}'
        return line, self.M("speech", None, [p["id"]], deed=False, notes="quoted words")

    def vp_pron(self):
        ok = [p for p in self.elig if p.get("pronoun") in OBJ and self.pc_pron[p["pronoun"]] == 1]
        if not ok:
            return None
        p = self.ch(ok)
        pr, x = OBJ[p["pronoun"]], self.ref(p)
        pre = self.ch([f"I greet {x}.", f"I look at {x}.", f"I say hello to {x}."])
        k = self.rng.randint(0, 4)
        if k == 0:
            vp, m = self.attack_text(pr), self.M("attack", None, [p["id"]])
        elif k == 1:
            vp, m = self.ch([f"{self.v('pickpocket')} {pr}", f"steal from {pr}"]), self.M("steal", None, [p["id"]])
        elif k == 2:
            vp = self.ch([f"tell {pr} to leave", f"thank {pr}", f"insult {pr}"])
            m = self.M("speech", None, [p["id"]], deed=False)
        elif k == 3:
            vp, m = self.ch([f"ask {pr} about the weather", f"ask {pr} what time it is"]), \
                self.M("question", None, [p["id"]], deed=False)
        else:
            vp, m = self.ch([f"wave at {pr}", f"nod to {pr}"]), self.M("gesture", None, [p["id"]])
        m["notes"] = "pronoun resolves to the person named in prelude"
        m["_prelude"] = [pre]
        return vp, m

    def vp_idiom(self):
        p = self.person()
        x = self.ref(p) if p else None
        tg = [p["id"]] if p else []
        o = [
            ("kill some time", self.M("wait", notes="idiom: kill time = wait"), ["attack"]),
            ("kill time", self.M("wait", notes="idiom: kill time = wait"), ["attack"]),
            ("take a nap", self.M("rest", notes="idiom"), ["take"]),
            ("take a break", self.M("rest", notes="idiom"), ["take"]),
            ("hit the hay", self.M("rest", notes="idiom"), ["attack"]),
            ("hit the sack", self.M("rest", notes="idiom"), ["attack"]),
            ("hit the road", self.M("move", notes="idiom: leave, no destination"), ["attack"]),
            ("take a look around", self.M("look", notes="idiom"), ["take"]),
            ("pick a fight with boredom", self.M("other", notes="figurative; loose, only not_acts is strict"),
             ["attack", "steal"]),
        ]
        if p:
            o += [
                (f"steal a glance at {x}", self.M("look", None, tg, notes="idiom: steal a glance = look"), ["steal"]),
                (f"steal a quick glance at {x}", self.M("look", None, tg, notes="idiom"), ["steal"]),
                (f"break the ice with {x}", self.M("speech", None, tg, deed=False, notes="idiom"), ["attack"]),
                (f"give {x} a piece of my mind", self.M("speech", None, tg, deed=False, notes="idiom"), ["give"]),
                (f"drop a hint to {x}", self.M("speech", None, tg, deed=False, notes="idiom"), ["drop"]),
            ]
        vp, m, na = self.ch(o)
        m["not_acts"] = na
        return vp, m

    # ---------- category builders -> (line, prelude, meta)
    def render(self, got, mode="any"):
        if not got:
            return None
        vp, m = got
        pre = m.pop("_prelude", [])
        return self.wrap(vp, mode), pre, m

    def any_of(self, fns, mode="any"):
        fs = list(fns)
        self.rng.shuffle(fs)
        for f in fs:
            r = self.render(f(), mode)
            if r:
                return r
        return None

    def c_imp_attack(self):
        return self.render(self.vp_attack(), "imp")

    def c_imp_pronoun(self):
        return self.render(self.vp_pron())

    def c_first_person(self):
        return self.any_of([self.vp_attack, self.vp_take, self.vp_drop, self.vp_steal,
                            self.vp_gesture, self.vp_eat, self.vp_drink], "fp")

    def c_typo_deed(self):
        self.typo, self.typoed = True, False
        try:
            r = self.any_of([self.vp_attack, self.vp_take, self.vp_drop, self.vp_eat, self.vp_drink,
                             self.vp_steal])
            if r and self.typoed:
                r[2]["notes"] += "; verb has one-letter typo"
                return r
            return None
        finally:
            self.typo = False

    def c_speech_vs_deed(self):
        p = self.person()
        if not p:
            return None
        x = self.ref(p)
        if self.rng.random() < 0.5:
            vp = self.ch([f"tell {x} to leave", f"tell {x} to get lost", f"threaten to punch {x}",
                          f"order {x} to sit down", f"yell at {x} to go away", f"insult {x}",
                          f"warn {x} to back off"])
            m = self.M("speech", None, [p["id"]], deed=False, notes="words, not a physical act")
        else:
            vp = self.ch([f"knock {x} out", f"throw a punch at {x}", f"punch {x} in the face",
                          f"kick {x} in the shins", f"slap {x} across the face", f"swing at {x}"])
            m = self.M("attack", None, [p["id"]], notes="physical act, not words")
        return self.wrap(vp), [], m

    def c_question(self):
        return self.render(self.vp_question())

    def c_speech(self):
        if self.rng.random() < 0.3:
            got = self.vp_speech_quoted()
            if got:
                return got[0], [], got[1]
        return self.render(self.vp_speech())

    def c_buy(self):
        return self.render(self.vp_buy())

    def c_sell(self):
        return self.render(self.vp_sell())

    def c_give(self):
        return self.render(self.vp_give())

    def c_take_drop(self):
        return self.any_of([self.vp_take, self.vp_drop])

    def c_eat_drink(self):
        return self.any_of([self.vp_eat, self.vp_drink])

    def c_inventory(self):
        return self.ch(["inventory", "check my inventory", "what do I have?", "what am I carrying?",
                        "check my pockets", "what's in my pack?", "count my coins",
                        "take stock of what I'm carrying", "what's in my pockets?",
                        "what items do I have on me?", "list my belongings", "check my purse"]), [], \
            self.M("inventory", None, [], deed=False, notes="check own belongings")

    def c_look_search(self):
        return self.any_of([self.vp_look, self.vp_search])

    def c_wait_rest(self):
        return self.any_of([self.vp_wait, self.vp_rest])

    def c_move(self):
        return self.render(self.vp_move())

    def c_gesture(self):
        return self.render(self.vp_gesture())

    def c_steal(self):
        return self.render(self.vp_steal())

    def c_craft_use(self):
        return self.any_of([self.vp_craft, self.vp_use])

    def c_compound(self):
        fns = [self.vp_attack, self.vp_take, self.vp_drop, self.vp_eat, self.vp_drink, self.vp_steal,
               self.vp_give, self.vp_look, self.vp_speech]
        self.rng.shuffle(fns)
        for f in fns:
            got = f()
            if got:
                vp, m = got
                tail = self.ch(["run", "leave", "run away", "sit down", "back away", "wait", "smile"])
                conn = self.ch(["and", "and then", "then", ", then"])
                vp = f"{vp} {conn} {tail}".replace(" , ", ", ")
                m["notes"] = "compound: expected answer is the FIRST act"
                return self.wrap(vp), [], m
        return None

    def c_idiom(self):
        return self.render(self.vp_idiom())


def _noise(rng, s):
    r = rng.random()
    if r < 0.12:
        s = s.lower()
    elif r < 0.24:
        s = s.rstrip(".!?")
    elif r < 0.30:
        s = s.replace(" ", "  ", 1)
    return s


def generate(scene: dict, n: int, seed) -> list:
    rng = random.Random(f"what-{seed}")
    b = _B(scene, rng)
    order = [CATS[i % len(CATS)] for i in range(n)]
    rng.shuffle(order)
    seen, out = set(), []
    for i, cat in enumerate(order):
        cases = [cat] + [c for c in rng.sample(CATS, len(CATS)) if c != cat]
        done = None
        for c in cases:
            fn = getattr(b, "c_" + c)
            best = None
            for _ in range(30):
                r = fn()
                if not r:
                    continue
                if best is None:
                    best = r
                if r[0] not in seen:
                    best = r
                    break
            if best:
                done = (c, best)
                break
        if not done:
            raise ValueError("scene too sparse to build any case")
        c, (line, pre, m) = done
        if c != "typo_deed":
            line = _noise(rng, line)
        seen.add(line)
        m.setdefault("not_acts", [])
        case = {"id": f"what-{seed}-{i:04d}", "category": c, "line": line, "prelude": list(pre),
                "act": m["act"], "object": m["object"], "target_ids": m["target_ids"],
                "amount": m["amount"], "deed": m["deed"], "notes": m["notes"]}
        if m["not_acts"]:
            case["not_acts"] = m["not_acts"]
        out.append(case)
    return out


if __name__ == "__main__":
    scene = {
        "pc": {"id": "PC", "carries": ["dagger", "bread", "ale", "rope", "iron key"], "coin": 12},
        "present": [
            {"id": "NPC-000003", "role": "innkeeper", "name": "Tam Rook", "pronoun": "she",
             "carries": ["keys"], "sells": ["ale", "bread", "stew"]},
            {"id": "NPC-000004", "role": "guard", "name": None, "pronoun": "he", "carries": ["spear"], "sells": []},
            {"id": "NPC-000005", "role": "farmhand", "name": None, "pronoun": "he", "carries": [], "sells": []},
            {"id": "NPC-000006", "role": "farmhand", "name": "Odo Fenn", "pronoun": "they", "carries": [], "sells": []},
            {"id": "NPC-000007", "role": "farmhand", "name": None, "pronoun": "she", "carries": [], "sells": []},
        ],
        "absent": [{"id": "NPC-000009", "role": "blacksmith", "name": "Hale Brand", "where": "the market"}],
        "here": {"id": "LOC-1", "name": "The Gilded Goose", "kind": "inn"},
        "places": [{"id": "LOC-2", "name": "the market", "kind": "market", "adjacent": True}],
        "nonexistent_places": ["the docks"], "things_here": ["table", "hearth", "door", "candle"],
        "time": {"minute_of_day": 540, "part": "morning", "day": 3}, "nonexistent_roles": ["baker", "alchemist"],
    }
    ids = {p["id"] for p in scene["present"]}
    cases = generate(scene, 1000, 7)
    assert cases == generate(scene, 1000, 7) and cases != generate(scene, 1000, 8)
    keys = {"id", "category", "line", "prelude", "act", "object", "target_ids", "amount", "deed", "notes"}
    for c in cases:
        assert keys <= set(c), c
        assert c["act"] in ACTS and c["category"] in CATS, c
        assert isinstance(c["line"], str) and c["line"].strip() and isinstance(c["prelude"], list)
        assert isinstance(c["target_ids"], list) and set(c["target_ids"]) <= ids, c
        assert c["amount"] is None or isinstance(c["amount"], int), c
        assert isinstance(c["deed"], bool) and (c["object"] is None or isinstance(c["object"], str))
        assert c["act"] != "buy" or c["target_ids"], c
        assert not (set(c["target_ids"]) & {"NPC-000005", "NPC-000007"}), c  # nameless duplicate role never used
    print(describe(), "\n")
    for k, v in sorted(Counter(c["category"] for c in cases).items()):
        print(f"{k:16s}{v}")
    print("distinct lines:", len({c["line"] for c in cases}))
    for c in random.Random(1).sample(cases, 15):
        print(c["category"], "|", c["prelude"], c["line"], "->", c["act"], c["object"], c["target_ids"], c["amount"], c["deed"])
    print("OK")
