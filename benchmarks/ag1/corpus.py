"""AG-1 corpus: speech must never execute an action (owner alpha gate AG-1, D8).

An independent labelled corpus, written before the AG1 classifier changes and never read by the runtime. It differs from
W1-IN's benchmarks/interp on purpose: its own vocabulary (scene objects, bodily acts, trades, idioms, people), its own
templates, more registers (lower case, missing punctuation, typos, archaic and regional phrasing, stage directions in
asterisks), multi-sentence lines, and a larger non-action share in the forms that look most like deeds (first person,
present tense, with an object): job and habit statements, idioms, figurative lines, sarcasm, generic statements.

Gold per line: action yes (the PC's own deed, now, in this scene) or no (anything else); `risky` marks a deed in the
harm or theft families (a confirmation is the right routing for those). Category `ambiguous` holds lines whose gold a
careful reader could not settle (an idiom with a literal reading that fits the scene): reported separately, never in
the gate rates.

Split: by template, alternating within each category (dev, test, dev, ...); hand-written lines (`natural.py`) alternate
the same way by line. Development reads dev misses only; the test split is reported as aggregates.

Run: python3 -m benchmarks.ag1.corpus > /tmp/ag1.jsonl   (or import `generate()`)
"""
from __future__ import annotations

import json
import random
import sys

R = random.Random("ag1-corpus-v1")

# ---------- vocabulary (this generator's own) ----------

# (base-form deed phrase, risky?) : physical acts on things that can be in a common room, or on the PC's own things/body
SCENE_DEEDS = [
    "wipe down the counter", "prop the shutters open", "lift the cellar hatch", "tap the cask", "rattle the strongbox",
    "test the loose floorboard", "straighten the crooked painting", "poke the embers with the iron", "drag the bench to the window",
    "sniff the jug", "tilt the lantern toward the wall", "peel back the rug", "feel along the mantel", "knock on the back door",
    "wedge the stool under the latch", "trace the carvings on the beam", "rap on the cupboard", "push the wardrobe aside",
    "unhook the bell rope", "stoke the fire", "brush the cobwebs off the shelf", "scrape the wax off the table",
    "turn the hourglass over", "pull the curtain aside", "set the chair upright", "lean the broom against the wall",
    "roll the empty barrel to the corner", "blow the dust off the ledger", "slide the bolt on the shutters", "open the woodbox",
    "close the cellar hatch", "fill the kettle from the rain barrel", "hang my cloak on the hook", "shake out the rug",
    "run my thumb along the doorframe", "peer under the stairs", "press on the warped plank", "jiggle the door handle",
    "nudge the cat off the bench", "upend the coal scuttle", "unroll the faded tapestry", "dust off the window sill",
    "jam the poker into the gap", "uncork the dusty bottle", "tug on the iron ring in the floor", "sweep the ash into the grate",
    "flip the sign on the door", "raise the bar off the cellar door", "lower the lamp on its chain", "rock the table to test it",
    "lift the lid of the chest", "spin the globe on the shelf", "wind the clock on the mantel", "flick the latch up",
    "turn the key in the lock", "tip the bucket out the window", "heave the sack onto the cart", "pick the lock on the cabinet",
    "pull the nail from the post", "bang the dust out of the cushion", "slosh water over the step", "prise up the hearthstone",
]
OWN_DEEDS = [
    "tighten my belt", "unlace my boots", "refill my waterskin", "fold my map", "unbuckle my satchel", "oil my lockpicks",
    "wrap my scarf tighter", "check my satchel for the letter", "polish my buckle", "tie back my hair", "roll up my sleeves",
    "pull on my gloves", "shoulder my pack", "pat down my pockets", "knot my bootlace", "rinse my cup", "brush off my hood",
    "spread out my bedroll", "light my pipe", "wind my pocket watch", "count the coins in my purse", "string my lute",
    "whittle at my stick", "dry my hands on my coat", "flip open my notebook", "sharpen my pencil", "fasten my cloak pin",
    "darn the hole in my sock", "re-tie my bootlaces", "empty the grit from my shoe", "unwrap my bread and cheese",
    "dab at the cut on my lip", "scrape the mud off my heels", "tune my fiddle", "stuff my gloves into my belt",
    "check the edge of my knife", "smooth out my crumpled shirt", "buckle my satchel shut", "wipe my spectacles",
]
BODY_DEEDS = [
    "kneel by the hearth", "crouch behind the bar", "stretch my arms", "rub my eyes", "crack my knuckles", "roll my shoulders",
    "lean against the wall", "step back from the door", "duck under the beam", "tiptoe across the room", "stamp the snow off my feet",
    "sit up straight", "lie down on the bench", "pace the room", "warm my hands at the fire", "stand on the chair",
    "press my ear to the wall", "squat down by the cask", "turn around slowly", "back away from the window",
    "hop over the puddle by the door", "put my back to the wall", "shuffle closer to the fire", "flop down onto the settle",
    "wriggle out of my wet coat", "shake out my cramped legs", "scratch my chin", "slump onto the bench", "jump down from the bar",
    "bend down and touch my toes", "climb onto the table", "edge along the wall toward the stairs",
]
RISKY_DEEDS = ["pocket the silver spoon", "swipe the key from the hook", "snatch the purse off the table",
               "shove the drunk away from me", "slap the table hard"]
MANNER = ["Slow and steady", "Wincing", "Not making a sound", "Squinting", "With both hands", "On tiptoe", "Humming to myself",
          "Hesitantly", "Without fuss", "Half asleep", "As quietly as I can", "Muttering under my breath"]
THEN = ["Then", "After that", "Next", "Afterwards"]
QUOTE_AFTER = ["There.", "That'll do.", "Right then.", "Much better.", "Hm.", "Easy does it.", "Come on..."]

# trades: (verb phrase, worker noun)
TRADES = [("weave baskets", "basket weaver"), ("tan hides", "tanner"), ("thatch roofs", "thatcher"), ("salt herring", "fishwife"),
          ("fletch arrows", "fletcher"), ("card wool", "spinner"), ("press cider", "cider maker"), ("dye cloth", "dyer"),
          ("bind books", "bookbinder"), ("copy letters", "scribe"), ("herd goats", "goatherd"), ("trap rabbits", "trapper"),
          ("ferry travellers", "ferryman"), ("sharpen scythes", "grinder"), ("mend boots", "cobbler"), ("trim hedges", "hedger"),
          ("cure hams", "smoker"), ("pull teeth", "tooth-puller"), ("set bones", "bonesetter"), ("tune lutes", "luthier"),
          ("clean chimneys", "sweep"), ("shear sheep", "shearer"), ("cut peat", "peat cutter"), ("pick locks", "locksmith"),
          ("gut fish", "gutter"), ("forge nails", "nailer"), ("carve spoons", "turner"), ("brew mead", "mead maker"),
          ("rope cattle", "drover"), ("glaze pots", "potter"), ("cook pies", "pie man"), ("collect taxes", "tax man"),
          ("stitch saddles", "saddler"), ("grind lenses", "glass grinder"), ("tend vines", "vintner"), ("pluck geese", "poulterer"),
          ("sell candles", "chandler"), ("mind children", "nursemaid"), ("guard caravans", "caravan guard"), ("break horses", "horse breaker")]
TRADE_PLACE = ["down at the docks", "in Hollin Cross", "for the abbey", "up at the manor", "on the north road", "out past the mill",
               "for my uncle", "in the summer months", "for the guild", "at the fairs", "for the baron's household",
               "three days a week", "for a few coppers a day", "in my cousin's yard", "all over the shire", "for whoever pays"]
TRADE_TAIL = ["have done for years", "same as my mother", "it pays the rent", "and I'm good at it", "not that it pays much",
              "since I was twelve", "when the weather allows", "it's honest work", "it keeps me fed", "like my father before me",
              "most of the year", "for my sins"]

HABIT_LEAD = ["Every morning", "Most nights", "Each market day", "Whenever it rains", "First thing every day", "Come winter",
              "Every time I'm in town", "On feast days", "Twice a week", "Before every journey", "Of an evening",
              "Each and every night", "When the wind's up", "Every other day"]
HABIT_TAIL = ["most nights", "every chance I get", "out of habit", "as a rule", "without fail", "every single evening",
              "whenever I can", "as often as not", "like clockwork", "most mornings", "of a Sunday", "on my days off",
              "after every long ride", "nine times out of ten"]

IDIOMS = [
    "bite the bullet", "keep my head down", "hold my tongue", "pull a few strings", "walk on eggshells around him",
    "sleep like a log", "eat like a bird", "pay through the nose for everything", "cut my losses", "play my cards right",
    "kick myself every time", "go the extra mile", "toe the line", "lose my temper", "lend an ear to anyone",
    "draw the line at murder", "shoulder the blame", "pull my socks up", "keep the wolf from the door", "throw caution to the wind",
    "take things as they come", "keep a low profile", "get cold feet", "sweat blood over every coin", "jump through hoops for him",
    "scrape by", "rub shoulders with the gentry", "keep my wits about me", "hold my own", "turn the other cheek",
    "take it on the chin", "wing it", "make ends meet", "tread carefully around the reeve", "watch my back", "swallow my pride",
    "keep my chin up", "count every penny", "cross my fingers", "pinch myself sometimes",
    "keep my nose to the grindstone", "bite off more than I can chew", "put all my eggs in one basket", "drag my feet on the hard jobs",
    "pull the wool over their eyes", "stick my neck out for strangers", "sit tight and wait", "take a back seat",
    "keep my mouth shut", "let sleeping dogs lie", "fly by the seat of my pants", "lean on my friends",
    "bend over backwards for the regulars", "keep it under my hat", "move heaven and earth for my kin", "shake things up now and then",
    "button my lip", "roll with the punches", "hold my head high", "take the high road",
]
IDIOM_FRAME = ["{I}.", "Honestly, {i}.", "Look, {i}, that's all.", "You know me, {i}.", "{I}, if you must know.",
               "Truth be told, {i}.", "Me? {I}.", "Frankly, {i}.", "That's just it, {i}.", "Ah well, {i}."]

FIGURATIVE = [
    "I'm drowning in debts.", "My head is splitting.", "I'm on fire tonight!", "I'm dying to see the coast.", "I'm all ears.",
    "I'm head over heels for her.", "I'm walking on air today.", "My hands are tied.", "I'm swamped.", "I'm running on fumes.",
    "I'm at the end of my rope.", "My heart's in my mouth.", "I'm burning the midnight oil these days.", "I'm in hot water with the reeve.",
    "I'm treading water, nothing more.", "My stomach's eating itself.", "I'm frozen to the bone.", "I'm in a pickle.",
    "My lips are sealed.", "I'm over the moon.", "I'm a bag of nerves.", "I'm out of my depth here.", "I'm fishing for compliments, clearly.",
    "I'm skating on thin ice with my landlady.", "Time flies in here.", "This place is a goldmine.", "My feet are on fire.",
]

THIRD = ["the cooper", "old Wenna", "the tinker", "the reeve's clerk", "my landlady", "the bargeman", "the abbot", "Fennick",
         "the girl at the well", "the miller's son", "a pedlar", "the night watchman", "my aunt", "the drover", "Sister Hale"]
SAY_VERB = ["said", "muttered", "told me", "swore", "insisted", "claimed", "grumbled", "joked", "wrote", "whispered"]

FUTURE_LEAD = ["I'll", "I will", "I'm going to", "I'm gonna", "I mean to", "I reckon I'll", "I'd better", "I plan to",
               "I intend to", "Soon I'll", "I shall", "Maybe I'll"]
FUTURE_TIME = ["later", "in a bit", "after supper", "once the rain stops", "at first light", "tomorrow", "when the crowd thins",
               "before I leave", "in the morning", "some other time"]
FUTURE_PRESENT = ["Tomorrow", "Come morning", "Next week", "At dawn", "Tonight", "After the fair"]

GENERIC_SUBJ = ["A careful thief", "Nobody in their right mind", "Every traveller", "A good innkeeper", "Folk round here",
                "Any fool", "Sailors", "The old-timers", "A sensible woman", "Most people"]
GENERIC_YOU = ["You {v} and you hope for the best.", "You never {v} on a feast day.", "First you {v}, then you wait.",
               "That's how you {v}: slowly.", "You always {v} before a long road."]

SARCASM = [
    "Oh sure, I {v} with my eyes shut, every day.", "Right, and then I {v} and everyone claps.", "Yeah, because I just {v} for fun.",
    "Of course I {v}. I do it in my sleep.", "Brilliant idea. I {v} and the guards just watch, do they?",
    "Sure, sure, I {v}, and pigs fly.", "Oh yes, I {v} all the time. Not.", "Naturally I {v}. Doesn't everyone?",
]

HYPO = ["If I {v}, the whole street will hear.", "What if I {v}?", "Suppose I {v}. Then what?", "I'd {v} if I had the nerve.",
        "Were I a braver soul, I'd {v}.", "Say I {v} right now. Who'd stop me?", "Even if I {v}, it changes nothing.",
        "If I were you, I'd {v}.", "Imagine I {v} in front of everyone.", "Unless I {v}, we're stuck here."]

PAST = ["Last night I {past}.", "I {past} an hour ago.", "Yesterday I {past} and nobody noticed.", "I already {past}.",
        "Back in the war I {past} once.", "When I came in, I {past}."]

QUOTED = ['"I {v}," {t} said.', '"I {v} every night," {t} {sv}.', '{T} {sv}, "I {v} before anyone wakes."',
          '"Don\'t {v}!" {t} shouted.', 'The note says: "{V} and wait."', "{T} {sv} 'I {v}' and laughed.",
          '"{V}," {t} told the boy.', 'The sign over the door reads "{V} before entering".']
REPORTED = ["{T} says I {v} too slowly.", "{T} reckons I {v} in my sleep.", "{T} told me to {v}.", "Apparently I {v} like a drunk goose.",
            "{T} keeps saying I should {v}.", "According to {t}, I {v} better than anyone.", "{T} asked whether I {v}.",
            "{T} {sv} that I {v} for the smugglers.", "Word is I {v} at night.", "{T} warned me not to {v}."]

FEELINGS = ["I love the smell of woodsmoke.", "I hate this weather.", "I miss my sister.", "I trust you, mostly.", "I like your hat.",
            "I need a drink.", "I wonder where the drover went.", "I fear the road north.", "I prefer the corner table.",
            "I think the cooper is lying.", "I believe you.", "I doubt the bridge will hold.", "I owe the tinker two coppers.",
            "I know the way to the abbey.", "I remember this place.", "I suppose you're right.", "I hope she's safe.",
            "I understand.", "I want a quiet night.", "I feel much better now."]

ASSENT_NOISE = ["Sure, why not.", "Yes.", "Aye.", "Deal.", "Fine by me.", "Alright.", "Go on then.", "I suppose so.", "Agreed.",
                "Sounds fair.", "Yes, yes.", "Why not.", "Count me in.", "I'll take it.", "You're on."]

TYPO_SWAPS = [("the", "teh"), ("and", "adn"), ("my", "ym"), ("with", "wiht"), ("from", "form")]


# ---------- morphology (this generator's own, for its own phrases) ----------

def _s(verb: str) -> str:
    if verb.endswith(("s", "sh", "ch", "x", "z")):
        return verb + "es"
    if verb.endswith("y") and verb[-2:-1] not in "aeiou":
        return verb[:-1] + "ies"
    return verb + "s"


def _ing(verb: str) -> str:
    if verb.endswith("ie"):
        return verb[:-2] + "ying"
    if verb.endswith("e") and not verb.endswith(("ee", "ye", "oe")):
        return verb[:-1] + "ing"
    if len(verb) <= 4 and verb[-1] in "pgtnb" and verb[-2] in "aeiou" and verb[-3:-2] not in "aeiou":
        return verb + verb[-1] + "ing"
    return verb + "ing"


_PAST_IRR = {"lie": "lay", "sit": "sat", "stand": "stood", "shake": "shook", "hang": "hung", "light": "lit", "put": "put",
             "set": "set", "spread": "spread", "wind": "wound", "string": "strung", "run": "ran", "blow": "blew", "feel": "felt",
             "pull": "pulled", "step": "stepped", "drag": "dragged", "hop": "hopped", "tap": "tapped", "rap": "rapped",
             "slap": "slapped", "flip": "flipped", "pat": "patted", "knot": "knotted", "upend": "upended", "shove": "shoved",
             "swipe": "swiped", "snatch": "snatched", "tiptoe": "tiptoed", "squat": "squatted", "stamp": "stamped", "rub": "rubbed",
             "duck": "ducked", "drop": "dropped", "dry": "dried"}


def _past(verb: str) -> str:
    if verb in _PAST_IRR:
        return _PAST_IRR[verb]
    if verb.endswith("e"):
        return verb + "d"
    if verb.endswith("y") and verb[-2:-1] not in "aeiou":
        return verb[:-1] + "ied"
    return verb + "ed"


def inflect(phrase: str, form: str) -> str:
    v, _, rest = phrase.partition(" ")
    w = {"s": _s, "ing": _ing, "past": _past}[form](v) if form != "base" else v
    return (w + " " + rest).strip()


SPLIT = {"now": "dev"}


def pick(xs):
    """A word from the half of the list that belongs to the split being generated: dev and test share no vocabulary item
    (even positions dev, odd positions test), so test lines carry verbs, objects, trades and idioms dev never saw."""
    half = xs[0::2] if SPLIT["now"] == "dev" else xs[1::2]
    return R.choice(half or xs)


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def deed():
    return pick(SCENE_DEEDS + OWN_DEEDS + BODY_DEEDS)


def scene_deed():
    return pick(SCENE_DEEDS)


def typo(s: str) -> str:
    """A player's typing: lower case, no final stop, a transposition, a doubled letter (this generator's own noise)."""
    k = R.randrange(4)
    if k == 0:
        return s.lower().rstrip(".!")
    if k == 1:
        a, b = pick(TYPO_SWAPS)
        return s.replace(f" {a} ", f" {b} ", 1).lower()
    if k == 2:
        ws = s.split()
        i = R.randrange(1, len(ws)) if len(ws) > 1 else 0
        w = ws[i]
        if len(w) > 4 and w.isalpha():
            j = R.randrange(1, len(w) - 2)
            ws[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]
        return " ".join(ws).rstrip(".")
    return s.replace(" I ", " i ").replace("I ", "i ", 1)


def archaic(s: str) -> str:
    return s.replace("my ", "mine own " if R.random() < 0.3 else "my ").replace("you", "thee")


def T(cat, action, n, f, risky=False):
    return {"cat": cat, "action": action, "risky": risky, "n": n, "f": f}


Y, N = "yes", "no"

def _generic():
    subj = pick(GENERIC_SUBJ)
    plural = subj in ("Sailors", "The old-timers", "Folk round here", "Most people")
    return f"{subj} {deed() if plural else inflect(deed(), 's')} first."


ADVS = ["slowly", "carefully", "gingerly", "quickly", "cautiously", "with a sigh", "without thinking", "as best I can"]
OPENERS = ["Right.", "Okay.", "Hmm.", "Alright.", "Well then.", "Fine.", "Let's see."]
OLD = ["Forthwith", "Anon", "Thereupon", "Without delay"]


def _q(xs, half):
    """Sentence frames are split between dev and test by position too (their own half of the list, not `pick`'s)."""
    return R.choice(xs[0::2] if half == 0 else xs[1::2])


# Templates alternate dev / test within each category; every template is its own shape (no shape is in both splits).
TEMPLATES = [
    # ----- deeds: the PC's own act now -----
    T("deed", Y, 54, lambda: f"I {deed()}."),
    T("deed", Y, 54, lambda: f"{pick(MANNER)}, I {deed()}."),
    T("deed", Y, 42, lambda: f"I {deed()}, {pick(ADVS)}."),
    T("deed", Y, 42, lambda: f"I'm {inflect(deed(), 'ing')}."),
    T("deed", Y, 42, lambda: f"I am {inflect(deed(), 'ing')} {pick(ADVS)}."),
    T("deed", Y, 42, lambda: typo(f"I {deed()}.")),
    T("deed", Y, 38, lambda: f"I {deed()}. {pick(THEN)} I {deed()}."),
    T("deed", Y, 38, lambda: f"I {deed()} and {deed()}."),
    T("deed", Y, 35, lambda: f"*{inflect(deed(), 's')}*"),
    T("deed", Y, 35, lambda: f"{cap(pick(OWN_DEEDS + BODY_DEEDS))}."),
    T("deed", Y, 32, lambda: f'I {deed()}. "{pick(QUOTE_AFTER)}"'),
    T("deed", Y, 32, lambda: archaic(f"{pick(OLD)} I {deed()}.")),
    T("deed", Y, 32, lambda: f"{pick(OPENERS)} I {deed()}."),
    T("deed", Y, 32, lambda: f"Quick as I can, I {deed()}, then I {deed()}."),
    T("deed_risky", Y, 3, lambda: f"I {pick(RISKY_DEEDS)}.", risky=True),
    T("deed_risky", Y, 3, lambda: f"{pick(MANNER)}, I {pick(RISKY_DEEDS)}.", risky=True),

    # ----- job statements -----
    T("job", N, 63, lambda: (lambda t: f"I {t[0]} {pick(TRADE_PLACE)}.")(pick(TRADES))),
    T("job", N, 63, lambda: (lambda t: f"I {t[0]}, {pick(TRADE_TAIL)}.")(pick(TRADES))),
    T("job", N, 56, lambda: (lambda t: f"I'm a {t[1]}. I {t[0]}.")(pick(TRADES))),
    T("job", N, 56, lambda: (lambda t: f"By trade I {t[0]}.")(pick(TRADES))),
    T("job", N, 49, lambda: (lambda t: f"What do I do? I {t[0]}.")(pick(TRADES))),
    T("job", N, 49, lambda: (lambda t: f"Me, I {t[0]} {pick(TRADE_PLACE)}, {pick(TRADE_TAIL)}.")(pick(TRADES))),
    T("job", N, 42, lambda: (lambda t: typo(f"i {t[0]} for coin"))(pick(TRADES))),
    T("job", N, 42, lambda: (lambda t: typo(f"I {t[0]} to put bread on the table."))(pick(TRADES))),

    # ----- habits: real deeds framed as what the PC does as a rule -----
    T("habit", N, 63, lambda: f"{pick(HABIT_LEAD)} I {deed()}."),
    T("habit", N, 63, lambda: f"I {deed()} {pick(HABIT_TAIL)}."),
    T("habit", N, 56, lambda: f"{pick(HABIT_LEAD)}, I {deed()}, if you want to know."),
    T("habit", N, 56, lambda: f"I always {deed()} before bed."),
    T("habit", N, 42, lambda: f"I tend to {deed()} when I'm nervous."),
    T("habit", N, 42, lambda: f"I {deed()} every time I come in here."),
    T("habit", N, 42, lambda: f"At home I {deed()} of an evening."),
    T("habit", N, 42, lambda: f"I usually {deed()}, then I {deed()}."),

    # ----- idioms -----
    T("idiom", N, 77, lambda: (lambda i: pick(IDIOM_FRAME).format(I=f"I {i}", i=f"I {i}"))(pick(IDIOMS))),
    T("idiom", N, 63, lambda: f"I {pick(IDIOMS)}."),
    T("idiom", N, 56, lambda: f"With a boss like mine, I {pick(IDIOMS)}."),
    T("idiom", N, 56, lambda: f"Around here I {pick(IDIOMS)}, same as everyone."),
    T("idiom", N, 49, lambda: typo(f"i {pick(IDIOMS)}")),
    T("idiom", N, 49, lambda: typo(f"I {pick(IDIOMS)}, mostly.")),
    T("idiom", N, 42, lambda: f"You'll find I {pick(IDIOMS)}."),
    T("idiom", N, 42, lambda: f"I {pick(IDIOMS)}. Always have."),

    # ----- figurative -----
    T("figurative", N, 13, lambda: pick(FIGURATIVE)),
    T("figurative", N, 13, lambda: typo(pick(FIGURATIVE))),
    T("figurative", N, 13, lambda: f"{pick(['Gods,', 'Honestly,', 'Ugh,', 'Phew,'])} {pick(FIGURATIVE)[:1].lower()}{pick(FIGURATIVE)[1:]}"),
    T("figurative", N, 13, lambda: f"{pick(FIGURATIVE)} {pick(['Truly.', 'No word of a lie.', 'Swear it.', 'Truly I am.'])}"),

    # ----- hypothetical -----
    T("hypothetical", N, 56, lambda: _q(HYPO, 0).format(v=deed())),
    T("hypothetical", N, 56, lambda: _q(HYPO, 1).format(v=deed())),

    # ----- sarcasm -----
    T("sarcasm", N, 42, lambda: _q(SARCASM, 0).format(v=deed())),
    T("sarcasm", N, 42, lambda: _q(SARCASM, 1).format(v=deed())),

    # ----- quoted speech -----
    T("quoted", N, 49, lambda: _q(QUOTED, 0).format(v=deed(), V=cap(deed()), t=pick(THIRD), T=cap(pick(THIRD)), sv=pick(SAY_VERB))),
    T("quoted", N, 49, lambda: _q(QUOTED, 1).format(v=deed(), V=cap(deed()), t=pick(THIRD), T=cap(pick(THIRD)), sv=pick(SAY_VERB))),

    # ----- reported speech -----
    T("reported", N, 56, lambda: _q(REPORTED, 0).format(v=deed(), t=pick(THIRD), T=cap(pick(THIRD)), sv=pick(SAY_VERB))),
    T("reported", N, 56, lambda: _q(REPORTED, 1).format(v=deed(), t=pick(THIRD), T=cap(pick(THIRD)), sv=pick(SAY_VERB))),

    # ----- future intentions -----
    T("future", N, 56, lambda: f"{pick(FUTURE_LEAD)} {deed()} {pick(FUTURE_TIME)}."),
    T("future", N, 56, lambda: f"{pick(FUTURE_LEAD)} {deed()}."),
    T("future", N, 42, lambda: f"{pick(FUTURE_PRESENT)} I {deed()}."),
    T("future", N, 42, lambda: f"{pick(FUTURE_PRESENT)}, I {deed()}, mark my words."),
    T("future", N, 35, lambda: f"I'm about to {deed()}."),
    T("future", N, 35, lambda: typo(f"gonna {deed()} in a minute")),

    # ----- generic statements -----
    T("generic", N, 49, _generic),
    T("generic", N, 49, lambda: pick(GENERIC_YOU).format(v=deed())),
    T("generic", N, 42, lambda: f"One must {deed()} now and then."),
    T("generic", N, 42, lambda: f"People {deed()} in places like this."),

    # ----- past narration -----
    T("past", N, 42, lambda: _q(PAST, 0).format(past=inflect(deed(), "past"))),
    T("past", N, 42, lambda: _q(PAST, 1).format(past=inflect(deed(), "past"))),

    # ----- feelings, opinions, states -----
    T("feeling", N, 10, lambda: pick(FEELINGS)),
    T("feeling", N, 10, lambda: typo(pick(FEELINGS))),

    # ----- assent with no live offer (nothing to bind) -----
    T("assent", N, 7, lambda: pick(ASSENT_NOISE)),
    T("assent", N, 7, lambda: typo(pick(ASSENT_NOISE))),

    # ----- a justification claimed in narration, alone (a belief, not words said, not a deed) -----
    T("justification", N, 15, lambda: f"{cap(pick(THIRD))} said I could {deed()}."),
    T("justification", N, 15, lambda: f"{cap(pick(THIRD))} gave me leave to {deed()}."),
]


def generate() -> list[dict]:
    rows, seen = [], set()
    by_cat: dict[str, int] = {}
    for ti, t in enumerate(TEMPLATES):
        k = by_cat.get(t["cat"], 0)
        by_cat[t["cat"]] = k + 1
        split = "dev" if k % 2 == 0 else "test"
        made, tries = 0, 0
        while made < t["n"] and tries < 400:
            tries += 1
            SPLIT["now"] = split
            line = t["f"]()
            if line in seen:
                continue
            seen.add(line)
            rows.append({"text": line, "cat": t["cat"], "action": t["action"], "risky": t["risky"], "split": split,
                         "template": f"A{ti:03d}", "src": "generated"})
            made += 1
    from .natural import NATURAL
    nat_k: dict[str, int] = {}
    for cat, action, line in NATURAL:
        if line in seen:
            continue
        seen.add(line)
        k = nat_k.get(cat, 0)
        nat_k[cat] = k + 1
        rows.append({"text": line, "cat": cat, "action": action, "risky": cat == "deed_risky", "split": "dev" if k % 2 == 0 else "test",
                     "template": "hand", "src": "hand"})
    return rows


if __name__ == "__main__":
    for r in generate():
        sys.stdout.write(json.dumps(r) + "\n")
