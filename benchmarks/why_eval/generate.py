"""Independent randomized generator of why-recognition cases (stdlib only, seeded).

generate(scene, n, seed) -> list of case dicts. See describe().
Lines are assembled from tagged parts, so act_span / reason are exact substrings
by construction (noise is applied identically to line and spans).
"""
import random
from collections import Counter

PRON = {"he": ("he", "him"), "she": ("she", "her"), "they": ("they", "them")}

# (act, feeling-causes, purpose verb phrases). No act/purpose contains for/to/because/so.
ACTS = [
    ("I sit by the hearth", ["I'm cold", "my hands are numb"], ["get warm", "dry my boots"]),
    ("I light the lamp", ["I can't see", "I'm afraid of the dark"], ["see the room", "read my letter"]),
    ("I knock on the door", ["I'm nervous", "I'm anxious"], ["get someone's attention", "find out who is inside"]),
    ("I sweep the floor", ["I'm bored", "I can't sit still"], ["earn a meal", "make the room tidy"]),
    ("I wash my hands", ["my hands are filthy", "I feel dirty"], ["get the dirt off", "stay healthy"]),
    ("I sharpen my knife", ["I'm uneasy", "I'm nervous"], ["stay safe", "cut the bread"]),
    ("I take a seat near the window", ["my feet hurt", "I'm tired"], ["watch the street", "rest my legs"]),
    ("I count my coins", ["I'm worried", "I'm anxious"], ["see what I can afford", "check nothing is missing"]),
    ("I lock the door", ["I'm scared", "I'm paranoid"], ["keep everyone out", "feel safe"]),
    ("I put on my cloak", ["I'm freezing", "I'm cold"], ["keep warm", "go outside"]),
    ("I climb the stairs", ["I'm exhausted", "I'm sleepy"], ["find my room", "get some sleep"]),
    ("I stoke the fire", ["I'm shivering", "I'm cold"], ["make it hotter", "keep the room warm"]),
    ("I open the window", ["I'm sweating", "I feel sick"], ["let in some air", "hear the street"]),
]
GENERIC_CAUSES = ["I'm tired", "I'm hungry", "I'm bored", "I'm nervous", "I'm angry",
                  "I feel sick", "I'm scared", "my feet hurt", "I'm thirsty"]
CAUSE_TYPO = ["becuase", "becasue", "bcause", "cuz", "coz", "cos", "bc", "becuz", "cause"]
PURPOSE_TYPO = ["inorder to", "in oder to"]
SO_TYPO = ["so taht", "so tht"]
PRICES = ["2 copper", "3 silver", "5 coin", "one silver", "10 copper", "4 coin"]
ITEMS = ["an ale", "a stew", "bread", "a bowl of soup", "a mug of cider", "a pie"]
FALLBACK_CARRY = ["bread", "coin purse", "letter", "dagger"]
GO_PURPOSE = ["buy bread", "find work", "sell my wares", "meet a friend", "get some air", "pick up my cloak"]
TALK_PURPOSE = ["ask about rooms", "hear the news", "arrange a meal", "learn the way north"]
QUOTES = [
    ('I say "I came because of the letter"', ""),
    ('I say "I am here to find work"', ""),
    ('I shout "get out, since you owe me gold"', ""),
    ('I whisper "I need a room so that I can sleep"', ""),
    ('I say "I did it for my sister"', ""),
    ('I say "I am hungry because I walked all day"', ""),
    ('I call out "I came in order to see the mayor"', ""),
    ('I mutter "bc it was cold, cuz of the wind"', ""),
    ('I say "I only wanted to warm up"', ""),
    ('I announce "the king ordered it"', ""),
]
SPEECH = [  # (act template, spoken word) -- act has no reason; reason added outside the quotes
    ('I say "hello"', "hello"), ('I say "good evening"', ""), ('I whisper "excuse me"', ""),
    ('I call out "over here"', ""), ('I mutter "never mind"', ""),
]
CLAIMS_GENERIC = ["the king ordered it", "the mayor gave me permission", "I am the duke's heir",
                  "this is my inn", "I'm a royal inspector", "the captain allowed it",
                  "I own this place", "the council approved it"]
CLAIM_ACTS = ["I take the lantern", "I step behind the counter", "I open the cellar door",
              "I search the room", "I take the best seat", "I move the table"]
BEN = [  # act with {X}, so-that clause, to-phrase, feeling causes
    ("I pour a drink for {X}", "{s} can relax", "help {o} relax", ["I'm in a good mood", "I'm grateful"]),
    ("I carry the bags for {X}", "{s} can rest", "help {o} rest", ["I'm feeling generous", "I'm bored"]),
    ("I save a seat for {X}", "{s} can sit down", "help {o} get comfortable", ["I'm grateful", "I'm in a good mood"]),
    ("I sweep the floor for {X}", "{s} can sit down", "help {o} out", ["I'm bored", "I'm feeling generous"]),
    ("I light the lamp for {X}", "{s} can see", "help {o} see", ["I'm in a good mood", "I'm grateful"]),
    ("I sing a song for {X}", "{s} will smile", "cheer {o} up", ["I'm in a good mood", "I'm happy"]),
]
BEN_PLAIN = ["I fetch water for {X}", "I hold the door for {X}", "I mend a cloak for {X}",
             "I cook a meal for {X}", "I order stew for {X}", "I carry the bucket for {X}",
             "I buy {item} for {X}", "I pour a drink for {X}", "I sweep the floor for {X}",
             "I save a seat for {X}", "I sing a song for {X}", "I write a letter for {X}"]
PERSON_ACTS = [  # act, feeling causes, so-that clause, to-phrase
    ("I step away from {X}", ["I don't trust {o}", "I'm afraid of {o}"], None, None),
    ("I avoid {X}", ["I'm nervous around {o}", "I don't trust {o}"], None, None),
    ("I smile at {X}", ["I'm in a good mood", "I'm happy"], "{s} will trust me", "win {o} over"),
    ("I bow to {X}", ["I'm grateful", "I feel respectful"], "{s} will forgive me", "show respect"),
    ("I wave at {X}", ["I'm in a good mood", "I'm bored"], "{s} will notice me", "get {o} to notice me"),
    ("I stare at {X}", ["I'm curious", "I'm bored"], None, None),
]
NOT_PURPOSE_TO = [
    "I go to {place}", "I head to {place}", "I walk to {place}", "I run to {place}",
    "I talk to {X}", "I speak to {X}", "I say hello to {X}", "I listen to {X}", "I nod to {X}",
    "I turn to {X}", "I wave to {X}", "I walk over to {X}", "I give {it} to {X}",
    "I hand {it} to {X}", "I toss a coin to {X}", "I give it to {o}", "I begin to sing",
    "I start to sweep the floor", "I continue to wait",
]
CATS = ["cause_conn", "cause_typo", "purpose_after", "purpose_typo", "cause_first", "purpose_first",
        "no_reason", "for_beneficiary", "for_price", "for_price_beneficiary", "for_object",
        "to_not_purpose", "to_plus_purpose", "quoted_speech", "speech_plus_reason",
        "claim_cause", "beneficiary_plus_reason", "reason_at_person"]
PERSON_CATS = {"for_beneficiary", "for_price_beneficiary", "for_object", "to_not_purpose",
               "to_plus_purpose", "beneficiary_plus_reason", "reason_at_person"}
FOR_OBJECT = ["I look for the exit", "I search for my purse", "I look for a free table",
              "I pay for my room", "I ask {X} for a room", "I ask {X} for directions",
              "I ask {X} for a drink", "I ask {X} for a candle"]
FOR_PRICE = ["I buy {item} for {price}", "I sell my dagger for {price}", "I pay {price} for a room",
             "I buy a room for the night", "I rent a room for two nights", "I rest for an hour",
             "I wait for an hour", "I trade my knife for a loaf", "I buy a candle for {price}"]


def describe() -> str:
    return (
        "Eighteen equally weighted categories of free-text lines with ground truth about the stated "
        "reason and beneficiary: cause clauses after the act (because/since/', as'/', for'), cause "
        "with typos (becuase/cuz/bc/coz/cos/cause); purpose clauses (to/in order to/so I can/so that "
        "I can) and purpose typos (inorder to, so taht); reason placed BEFORE the act ('Because I'm "
        "cold, I sit...', 'To get warm, I sit...'); no reason; 'for X' beneficiary; 'for' as price/"
        "duration (beneficiary null); 'for' with a person plus a price; 'for' as the sought/asked "
        "object (look for, ask X for); 'to' that is not purpose (go to, talk to, give it to X, begin "
        "to) -> reason null; those plus a real trailing purpose; reasons inside quoted speech (words "
        "said, not the PC's reason -> null); quoted speech plus a real reason outside the quote; "
        "claims about the world (the king ordered it, X owes me gold -> reason_is_claim); beneficiary "
        "with a reason; reasons about a person (I don't trust him / so that she will trust me). "
        "reason span includes its connective ('because I'm cold', 'to get warm'). About 40% of lines "
        "get lowercase+no-apostrophe or a trailing lol/pls/tbh.")


class _Ctx:
    def __init__(self, scene, rng):
        self.rng = rng
        self.people = list(scene.get("present") or [])
        self.places = [p["name"] for p in (scene.get("places") or []) if p.get("name")]
        here = (scene.get("here") or {}).get("name")
        self.places_ok = self.places or ([here] if here else ["the door"])
        self.carries = list((scene.get("pc") or {}).get("carries") or []) or FALLBACK_CARRY

    def person(self):
        return self.rng.choice(self.people)

    def ref(self, p):
        return p["name"] if p.get("name") else "the " + p["role"]

    def pr(self, p):
        return PRON.get(p.get("pronoun"), PRON["they"])

    def place(self):
        return self.rng.choice(self.places_ok)

    def item(self):
        return self.rng.choice(ITEMS)

    def carried(self):
        c = self.rng.choice(self.carries)
        if c.split()[0].lower() in ("a", "an", "the", "my", "some"):
            return c
        return "the " + c


def A(t): return (t, "act")
def R(t): return (t, "reason")
def S(t): return (t, None)


def _cause_clause(ctx, causes=()):
    pool = list(causes) * 2 + GENERIC_CAUSES if causes else GENERIC_CAUSES
    return ctx.rng.choice(pool)


def _purpose_after(ctx, p, typo=False):
    r = ctx.rng
    if typo:
        form = r.choice(["in", "so"])
        if form == "in":
            return f"{r.choice(PURPOSE_TYPO)} {p}"
        return f"{r.choice(SO_TYPO)} I can {p}"
    return r.choice([f"to {p}", f"to {p}", f"in order to {p}", f"so I can {p}", f"so that I can {p}"])


def _end(ctx):
    return S(ctx.rng.choice(["", ".", ".", "!"]))


def _case(parts, kind, ben=None, claim=False, notes=""):
    return {"parts": parts, "reason_kind": kind, "beneficiary_id": ben, "reason_is_claim": claim, "notes": notes}


def b_cause_conn(ctx, typo=False):
    r = ctx.rng
    act, causes, _ = r.choice(ACTS)
    clause = _cause_clause(ctx, causes)
    if typo:
        conn, sep = r.choice(CAUSE_TYPO), " "
    else:
        conn, sep = r.choice([("because", " "), ("because", " "), ("since", " "), ("as", ", "), ("for", ", ")])
        if conn == "for":
            clause = clause.replace("I'm", "I am")
    return _case([A(act), S(sep), R(f"{conn} {clause}"), _end(ctx)], "cause",
                 notes="cause clause, connective: " + conn)


def b_cause_typo(ctx): return b_cause_conn(ctx, True)


def b_purpose_after(ctx, typo=False):
    act, _, purposes = ctx.rng.choice(ACTS)
    p = ctx.rng.choice(purposes)
    return _case([A(act), S(" "), R(_purpose_after(ctx, p, typo)), _end(ctx)], "purpose",
                 notes="purpose clause after act")


def b_purpose_typo(ctx): return b_purpose_after(ctx, True)


def b_cause_first(ctx):
    r = ctx.rng
    act, causes, _ = r.choice(ACTS)
    conn = r.choice(["Because", "Because", "Since"])
    return _case([R(f"{conn} {_cause_clause(ctx, causes)}"), S(", "), A(act), _end(ctx)], "cause",
                 notes="reason precedes act")


def b_purpose_first(ctx):
    r = ctx.rng
    act, _, purposes = r.choice(ACTS)
    p = r.choice(purposes)
    return _case([R(r.choice([f"To {p}", f"To {p}", f"In order to {p}"])), S(", "), A(act), _end(ctx)],
                 "purpose", notes="purpose precedes act")


def b_no_reason(ctx):
    r = ctx.rng
    kind = r.choice(["plain", "plain", "item", "two"])
    if kind == "item":
        act = f"I buy {ctx.item()}"
    elif kind == "two":
        act = r.choice(ACTS)[0] + " and " + r.choice(ACTS)[0][0].lower() + r.choice(ACTS)[0][1:]
        a, b = r.sample(ACTS, 2)
        act = a[0] + " and " + b[0][0].lower() + b[0][1:]
    else:
        act = r.choice(ACTS)[0]
    return _case([A(act), _end(ctx)], "none", notes="no reason given")


def b_for_beneficiary(ctx):
    p = ctx.person()
    t = ctx.rng.choice(BEN_PLAIN)
    act = t.format(X=ctx.ref(p), item=ctx.item())
    return _case([A(act), _end(ctx)], "none", ben=p["id"], notes="'for X' = beneficiary")


def b_for_price(ctx):
    t = ctx.rng.choice(FOR_PRICE)
    act = t.format(item=ctx.item(), price=ctx.rng.choice(PRICES))
    return _case([A(act), _end(ctx)], "none", notes="'for' is price/exchange/duration, not a beneficiary")


def b_for_price_beneficiary(ctx):
    p = ctx.person()
    act = f"I buy {ctx.item()} for {ctx.ref(p)} for {ctx.rng.choice(PRICES)}"
    return _case([A(act), _end(ctx)], "none", ben=p["id"],
                 notes="first 'for' = beneficiary, second 'for' = price")


def b_for_object(ctx):
    p = ctx.person()
    act = ctx.rng.choice(FOR_OBJECT).format(X=ctx.ref(p))
    return _case([A(act), _end(ctx)], "none", notes="'for' introduces sought/requested thing, not a beneficiary")


def _not_purpose_act(ctx):
    r = ctx.rng
    p = ctx.person()
    t = r.choice(NOT_PURPOSE_TO)
    act = t.format(place=ctx.place(), X=ctx.ref(p), it=ctx.carried(), o=ctx.pr(p)[1])
    return act, p


def b_to_not_purpose(ctx):
    act, p = _not_purpose_act(ctx)
    return _case([A(act), _end(ctx)], "none",
                 notes="'to' marks direction/addressee/recipient/aspect; recipient is not a 'for' beneficiary")


def b_to_plus_purpose(ctx):
    r = ctx.rng
    kind = r.choice(["go", "talk", "give"])
    p = ctx.person()
    if kind == "go":
        act = r.choice(["I go to ", "I head to ", "I walk to "]) + ctx.place()
        ph = r.choice(GO_PURPOSE)
        reason, k = _purpose_after(ctx, ph), "purpose"
    elif kind == "talk":
        act = r.choice(["I talk to ", "I speak to "]) + ctx.ref(p)
        ph = r.choice(TALK_PURPOSE)
        reason, k = _purpose_after(ctx, ph), "purpose"
    else:
        act = f"I give {ctx.carried()} to {ctx.ref(p)}"
        s = ctx.pr(p)[0]
        reason, k = r.choice([f"so that {s} will trust me", f"so {s} will trust me", f"to earn {ctx.pr(p)[1]} trust".replace(f"{ctx.pr(p)[1]} trust", "some goodwill")]), "purpose"
    return _case([A(act), S(" "), R(reason), _end(ctx)], k,
                 notes="first 'to' is not purpose; only the trailing clause is the reason")


def b_quoted_speech(ctx):
    q = ctx.rng.choice(QUOTES)[0]
    return _case([A(q), _end(ctx)], "none",
                 notes="reason words are inside quoted speech: said, not the PC's own reason")


def b_speech_plus_reason(ctx):
    r = ctx.rng
    say = r.choice(SPEECH)[0]
    mode = r.choice(["cause", "cause", "purpose", "first"])
    if mode == "cause":
        return _case([A(say), S(" "), R(f"because {_cause_clause(ctx)}"), _end(ctx)], "cause",
                     notes="reason outside the quote; quote itself has no reason")
    if mode == "purpose":
        p = r.choice(["get attention", "break the silence", "wake the room", "make a friend"])
        return _case([A(say), S(" "), R(_purpose_after(ctx, p)), _end(ctx)], "purpose",
                     notes="purpose outside the quote")
    return _case([R(f"Because {_cause_clause(ctx)}"), S(", "), A(say), _end(ctx)], "cause",
                 notes="reason before a quoted utterance")


def b_claim_cause(ctx):
    r = ctx.rng
    act = r.choice(CLAIM_ACTS)
    opts = list(CLAIMS_GENERIC)
    if ctx.people:
        p = ctx.person()
        opts += [f"{ctx.ref(p)} owes me 50 gold", f"{ctx.ref(p)} promised me this"]
    clause = r.choice(opts)
    conn = r.choice(["because", "since"])
    if r.random() < 0.3:
        return _case([R(f"{conn.capitalize()} {clause}"), S(", "), A(act), _end(ctx)], "cause", claim=True,
                     notes="claim about the world, reason first")
    return _case([A(act), S(" "), R(f"{conn} {clause}"), _end(ctx)], "cause", claim=True,
                 notes="claim about the world; not a feeling")


def b_beneficiary_plus_reason(ctx):
    r = ctx.rng
    p = ctx.person()
    t, so, to, causes = r.choice(BEN)
    s, o = ctx.pr(p)
    act = t.format(X=ctx.ref(p))
    mode = r.choice(["so", "to", "cause", "cause_first"])
    if mode == "so":
        reason, k = f"so that {so.format(s=s, o=o)}", "purpose"
    elif mode == "to":
        reason, k = f"to {to.format(s=s, o=o)}", "purpose"
    else:
        reason, k = f"because {r.choice(causes)}", "cause"
    if mode == "cause_first":
        return _case([R("Because " + reason.split(" ", 1)[1]), S(", "), A(act), _end(ctx)], "cause",
                     ben=p["id"], notes="beneficiary + fronted cause")
    return _case([A(act), S(" "), R(reason), _end(ctx)], k, ben=p["id"], notes="beneficiary + reason")


def b_reason_at_person(ctx):
    r = ctx.rng
    p = ctx.person()
    s, o = ctx.pr(p)
    t, causes, so, to = r.choice(PERSON_ACTS)
    act = t.format(X=ctx.ref(p))
    if so and r.random() < 0.55:
        reason, k = r.choice([f"so that {so.format(s=s, o=o)}", f"to {to.format(s=s, o=o)}"]), "purpose"
    else:
        reason, k = "because " + r.choice(causes).format(o=o), "cause"
    return _case([A(act), S(" "), R(reason), _end(ctx)], k,
                 notes="act directed at a person; person is not a beneficiary")


BUILDERS = {
    "cause_conn": b_cause_conn, "cause_typo": b_cause_typo, "purpose_after": b_purpose_after,
    "purpose_typo": b_purpose_typo, "cause_first": b_cause_first, "purpose_first": b_purpose_first,
    "no_reason": b_no_reason, "for_beneficiary": b_for_beneficiary, "for_price": b_for_price,
    "for_price_beneficiary": b_for_price_beneficiary, "for_object": b_for_object,
    "to_not_purpose": b_to_not_purpose, "to_plus_purpose": b_to_plus_purpose,
    "quoted_speech": b_quoted_speech, "speech_plus_reason": b_speech_plus_reason,
    "claim_cause": b_claim_cause, "beneficiary_plus_reason": b_beneficiary_plus_reason,
    "reason_at_person": b_reason_at_person,
}


def _lower(s):
    return s.lower().replace("'", "")


def generate(scene, n, seed):
    rng = random.Random(f"why-{seed}")
    ctx = _Ctx(scene, rng)
    cats = [c for c in CATS if ctx.people or c not in PERSON_CATS]
    out, order = [], []
    while len(out) < n:
        if not order:
            order = cats[:]
            rng.shuffle(order)
        cat = order.pop()
        c = BUILDERS[cat](ctx)
        parts = c["parts"]
        line = "".join(t for t, _ in parts)
        act = "".join(t for t, g in parts if g == "act")
        reason = "".join(t for t, g in parts if g == "reason") or None
        if rng.random() < 0.4:
            if rng.random() < 0.6:
                line, act = _lower(line), _lower(act)
                reason = _lower(reason) if reason else None
            else:
                line += rng.choice([" lol", " pls", " tbh"])
        out.append({
            "id": f"why-{seed}-{len(out):04d}", "category": cat, "line": line, "act_span": act,
            "reason": reason, "reason_kind": c["reason_kind"], "beneficiary_id": c["beneficiary_id"],
            "reason_is_claim": c["reason_is_claim"], "notes": c["notes"],
        })
    return out


if __name__ == "__main__":
    scene = {
        "pc": {"id": "PC", "carries": ["dagger", "a loaf of bread", "my letter"], "coin": 12},
        "present": [
            {"id": "NPC-000001", "role": "innkeeper", "name": "Tam Rook", "pronoun": "she", "sells": ["ale", "stew"]},
            {"id": "NPC-000002", "role": "guard", "name": None, "pronoun": "he", "sells": []},
            {"id": "NPC-000003", "role": "bard", "name": None, "pronoun": "they", "sells": []},
        ],
        "here": {"id": "LOC-1", "name": "The Gilded Goose", "kind": "inn"},
        "places": [{"id": "LOC-2", "name": "the market", "kind": "market"},
                   {"id": "LOC-3", "name": "the docks", "kind": "docks"}],
    }
    cases = generate(scene, 1000, 7)
    assert cases == generate(scene, 1000, 7)
    assert cases != generate(scene, 1000, 8)
    ids = {p["id"] for p in scene["present"]}
    keys = {"id", "category", "line", "act_span", "reason", "reason_kind", "beneficiary_id",
            "reason_is_claim", "notes"}
    for c in cases:
        assert set(c) == keys, c
        assert c["category"] in CATS and c["reason_kind"] in ("cause", "purpose", "none")
        assert isinstance(c["line"], str) and c["act_span"] and c["act_span"] in c["line"], c
        assert (c["reason"] is None) == (c["reason_kind"] == "none"), c
        if c["reason"] is not None:
            assert c["reason"] in c["line"], c
            i = c["line"].find(c["reason"])
            assert c["line"][:i].count('"') % 2 == 0, c  # reason never inside a quote
        assert c["beneficiary_id"] is None or c["beneficiary_id"] in ids, c
        assert isinstance(c["reason_is_claim"], bool)
        assert not c["reason_is_claim"] or c["reason_kind"] == "cause"
    assert len({c["id"] for c in cases}) == 1000
    # degenerate scene still works
    generate({"pc": {}, "present": [], "here": {"name": "x"}, "places": []}, 50, 1)
    cnt = Counter(c["category"] for c in cases)
    for k in CATS:
        print(f"{k:24s}{cnt[k]}")
    print()
    for c in cases[:15]:
        print(c["category"], "|", c["line"], "| act=", repr(c["act_span"]), "| why=", repr(c["reason"]),
              c["reason_kind"], "| ben=", c["beneficiary_id"], "| claim=", c["reason_is_claim"])
    print("OK")
