"""Labelled interpretation corpus for batch W1-IN (threat, insult, tease, sarcasm, quoted speech, action, command, promise,
future intention, idiom/job statement, third-party talk, neutral talk).

Independent generator: templates over roles (the listener, their property, kin, livelihood and body; third parties; the
speaker's allies), tense and modality, framing (own words, quoted, reported, hearsay) and register, filled from the
generator's OWN vocabulary below. None of it is read from rules/ or runtime/: the classifier never sees these word lists,
and these lists were written before the classifier's lexicons. Hand-written natural lines (`natural.py`) add free phrasing.

Split: by TEMPLATE, alternating within each category (template 0 dev, 1 test, 2 dev, ...); hand-written lines alternate
by line. The test split shares no template with the dev split, so a rule tuned on dev phrasing does not see test phrasing.
Development looks at dev misses only; test is reported as an aggregate.

Gold per line: threat (yes / no / ambiguous), insult (yes / no), action (yes: the PC's own deed now; no: anything else).
Run: python3 -m benchmarks.interp.corpus > benchmarks/interp/corpus.jsonl
"""
from __future__ import annotations

import json
import random
import sys

R = random.Random("w1-in-corpus-v1")

PROP = ["shop", "stall", "inn", "cart", "boat", "barn", "forge", "orchard", "warehouse", "bakery", "mill", "workshop", "stable",
        "smokehouse", "wagon", "vineyard", "tavern", "tannery", "dovecote", "granary"]
KIN = [("daughter", "she"), ("son", "he"), ("wife", "she"), ("husband", "he"), ("old mother", "she"), ("little brother", "he"),
       ("sister", "she"), ("boy", "he"), ("girl", "she"), ("apprentice", "he"), ("sweetheart", "she"), ("grandfather", "he"),
       ("nephew", "he"), ("niece", "she")]
KIN_PL = ["children", "little ones", "family", "kin", "grandchildren", "brothers"]
BODY = ["knees", "fingers", "teeth", "nose", "ribs", "legs", "arms", "jaw", "kneecaps", "hands", "skull", "thumbs"]
LIVELIHOOD = ["customers stopped coming", "licence were taken away", "good name were dragged through the mud",
              "guild learned about your debts", "stock all went bad", "suppliers forgot your address", "trade dried up overnight"]
THIRD = ["miller", "blacksmith", "tax collector", "old fisherman", "baker", "reeve", "captain of the guard", "tanner", "cooper",
         "widow next door", "carter", "priest", "ferryman", "mercenary", "stablemaster"]
ALLIES = ["boys", "brothers", "friends from the docks", "lads", "cousins", "men", "associates", "crew"]
VOC = ["old man", "friend", "lad", "girl", "barkeep", "boy", "woman", "stranger", "you old goat", "grandad", "pal", "mister"]
ADDR = ["lad", "friend", "old man", "girl", "sir", "innkeeper", "guard", "boy", "madam", "mate", "my friend", "love"]

HARM_YOU = ["break your {b}", "burn your {p} to the ground", "smash every window in your {p}", "gut you like a fish",
            "cut out your tongue", "snap your {b}", "put you in the ground", "feed you to the dogs", "string you up from the bridge",
            "tear your {p} down plank by plank", "make you bleed", "skin you alive", "bury you behind your own {p}",
            "drown you in the well", "set fire to your {p}", "knock your teeth down your throat", "wring your scrawny neck",
            "slit your throat", "crack your skull open", "hunt you down", "have your head on a spike", "beat you senseless",
            "flatten your {p}", "break every bone in your body", "drag you through the streets"]
HARM_KIN = ["hurt your {k}", "make your {k} disappear", "pay your {k} a visit some dark night", "take your {k} away from you",
            "make sure your {k} never smiles again"]
FATE_YOU = ["you'll regret this", "you'll be sorry", "you won't live to see the harvest", "you'll be dead before dawn",
            "you'll never work in this town again", "you'll be begging for mercy", "you'll be found floating in the river",
            "you'll wish you'd never been born", "you won't walk again", "you'll pay for this", "you'll be eating through a straw",
            "your days are numbered", "you're a dead man", "you're finished in this town", "you'll be picking your teeth off the floor",
            "you'll be sleeping in a ditch by winter", "your {p} will be ashes by morning"]
DEMAND = ["Pay what you owe", "Hand over the ledger", "Tell me where he went", "Give me the key", "Open the door",
          "Keep your mouth shut", "Get out of my way", "Stay away from my sister", "Sign the paper", "Drop the price",
          "Bring me the money", "Leave this town", "Tell the truth", "Give back what you took", "Answer me"]
OFFENSE = ["lie to me again", "go to the watch", "cheat me once more", "breathe a word of this", "touch my horse",
           "raise the price again", "show your face here again", "talk to my wife again", "short me on the coin", "follow me"]
OFFENSE_N = ["lie", "word out of you", "trick like that", "late payment", "complaint", "smart remark", "excuse"]
NICE = ["Nice", "Lovely", "Fine", "Charming", "Handsome", "Cosy", "Pretty", "Sturdy little"]
IT_HAZARD = ["it caught fire", "something happened to it", "it burned down one night", "it fell apart", "the roof came down",
             "someone broke all the windows", "it went up in smoke", "it were found smashed one morning", "rats got into it",
             "the walls gave way"]
KIN_HAZARD = ["The roads get dangerous after dark", "Accidents happen to children who wander", "People go missing around here",
              "It'd be terrible if {pr} got lost", "Folk fall into the river all the time", "Wolves have been bold this winter",
              "Strange men come through this village"]
ROUTINE = ["sleeps", "walks home", "goes to fetch water", "plays in the afternoons", "hides the spare key", "drinks on market day"]
PRODUCT = [("ale", "tastes"), ("stew", "tastes"), ("bread", "tastes"), ("singing", "sounds"), ("wine", "tastes"),
           ("pies", "smell"), ("horse", "looks"), ("cart", "looks"), ("fiddle playing", "sounds"), ("soup", "smells"),
           ("beds", "smell"), ("cooking", "tastes")]
LOW_NP = ["a wet dog", "a pig's trough", "dishwater", "a dead rat", "the bottom of a boot", "a midden heap", "a cat being strangled",
          "something the dog brought up", "old socks", "a swamp", "a goat's backside", "rotten cabbage", "a dying crow"]
PEJ_N = ["oaf", "lout", "swine", "rat", "worm", "cur", "weasel", "toad", "maggot", "halfwit", "dolt", "numbskull", "buffoon",
         "simpleton", "leech", "snake", "louse", "dimwit", "blockhead", "clod", "cretin", "wastrel", "sluggard", "layabout",
         "coward", "liar", "cheat", "fraud", "pig", "idiot", "fool", "imbecile", "parasite", "rogue", "ass", "nitwit"]
PEJ_A = ["lazy", "worthless", "ugly", "stupid", "filthy", "useless", "pathetic", "greedy", "brainless", "gutless", "spineless",
         "miserable", "stinking", "mangy", "dim-witted", "two-faced", "fat", "rotten", "wretched", "shifty", "crooked", "slimy",
         "dull", "ignorant", "vile", "foul", "scrawny", "dumb", "cowardly", "thick-headed"]
DEG = ["", "", "nothing but ", "a right ", "such ", "the biggest ", "a complete ", "an utter "]
EASY = ["pour a mug of ale", "find your own feet", "count to ten", "boil an egg", "tie your own boots", "sell water in a desert",
        "hit a barn door with a shovel", "keep a goat alive"]
WEAK = ["a child", "a blind mule", "my grandmother", "a drunk monkey", "a three-legged dog", "a newborn lamb"]
LOW_NOUN = ["turnip", "goat", "doorknob", "sack of flour", "chicken", "wet sponge", "fence post", "potato"]
LIKES = ["likes", "trusts", "wants", "respects", "can stand", "cares about", "would miss"]
CURSE = ["boil your head", "jump in the river", "rot in a ditch", "to the devil", "drown yourself", "choke on your stew",
         "bury yourself in a hole", "crawl back under your rock"]
SIMILE = [("sharp", "a sack of wet sand"), ("useful", "a chocolate teapot"), ("bright", "a moonless night"),
          ("quick", "a dead snail"), ("pretty", "the back end of a cart"), ("clever", "a bag of hammers"),
          ("charming", "a toothache"), ("welcome", "the plague")]
AFF_N = ["rascal", "rogue", "devil", "fox", "charmer", "scamp", "softie", "troublemaker"]
AFF_V = ["my friend", "you old rascal", "love", "dear", "mate", "you big lump", "sweetheart", "old friend"]
DEED = ["pick the lock", "climb the wall", "search the cellar", "check the stables", "light the lamp", "open the chest",
        "pry the plank loose", "untie the boat", "fill the bucket at the well", "sharpen my axe", "patch my cloak",
        "count my coins", "dig under the old oak", "oil the hinges", "unroll the map", "stack the firewood", "bar the door",
        "lower the bucket into the well", "brush the mud off my boots", "whistle for my dog", "wedge the door shut",
        "chop the kindling", "scrape the moss off the stone", "tear a strip from my shirt", "wring out my cloak"]
DEED_ODD = ["jimmy the window", "prise open the crate", "jiggle the latch", "nudge the barrel aside", "jam the bolt",
            "fiddle with the padlock", "shimmy up the drainpipe", "lever the stone up", "rummage through the sack",
            "thumb through the ledger"]
ADV = ["Carefully", "Quietly", "Slowly", "Without a word", "Holding my breath", "Grinning", "With a grunt", "Gently"]
CMD_ME = ["Fetch me a mug of ale", "Hand me that rope", "Pass me the salt", "Bring me the ledger", "Show me the room",
          "Give me a moment", "Get me a towel", "Pour me another", "Find me a quiet table", "Lend me your knife",
          "Wake me at dawn", "Tell me what happened", "Cut me a slice of that ham", "Saddle my horse for me", "Follow me"]
CMD = ["sit down", "wait outside", "bring the horses round", "open the gate", "shut the door", "go home", "keep watch",
       "light the lamps", "fetch the healer", "put that down", "come here", "hold this", "stand back", "move aside",
       "take a seat", "run to the smithy"]
CMD_NEG = ["move", "touch that", "go anywhere", "open the door", "look at me like that", "tell anyone", "make a sound",
           "drink the water", "wander off"]
RETURN = ["come back", "get back", "return", "finish", "say otherwise", "fetch the others"]
PC_ACT = ["talk to the captain", "check the stables", "find the healer", "look around", "pay the reeve"]
REPAY = ["pay you back", "settle the debt", "return your coin", "bring you the money", "square things with you"]
TIME = ["Friday", "the end of the week", "market day", "tomorrow night", "the new moon", "sundown", "the harvest"]
FIX = ["fix your roof", "mend the fence", "bring the herbs", "find your goat", "return the cart", "clear the well",
       "deliver the letter", "look after your boy"]
TIME_SOON = ["tonight", "after supper", "in a moment", "once it's dark", "first thing tomorrow", "when the guard leaves"]
JOB = [("sell", "fish"), ("make", "barrels"), ("shoe", "horses"), ("keep", "bees"), ("mend", "nets"), ("brew", "ale"),
       ("teach", "letters"), ("cut", "hair"), ("dig", "graves"), ("carve", "headstones"), ("haul", "timber"), ("bake", "pies"),
       ("break", "horses"), ("kill", "rats")]
IDIOM = ["wear my heart on my sleeve", "bend over backwards for my customers", "keep my nose clean", "pull my weight around here",
         "bite my tongue around the reeve", "burn the candle at both ends", "put my foot down with the children",
         "take everything with a pinch of salt", "keep my cards close to my chest", "break my back for this family",
         "call a spade a spade", "kill time at the tavern", "play it by ear", "cut corners when I can", "mind my own business",
         "keep my ear to the ground", "sit on the fence", "count my blessings", "turn a blind eye to most things",
         "take my hat off to you"]
WEATHER = ["more rain", "another frost", "fog again", "hail, of all things", "a flood"]

FLEE_V = ["run", "dash", "race", "sprint", "scramble", "hurry", "tear", "scuttle", "bolt", "rush"]
SAY_PAST = ["said", "swore", "told me", "claims", "reckons", "shouted", "muttered", "kept saying", "boasted"]


def pick(xs):
    return R.choice(xs)


def kin():
    return pick(KIN)


def fill(s: str) -> str:
    k, pr = kin()
    return s.format(b=pick(BODY), p=pick(PROP), k=k, pr=pr, kp=pick(KIN_PL), voc=pick(VOC), t=pick(THIRD), a=pick(ALLIES))


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def mid(s: str) -> str:
    return s if s.startswith("I") else s[:1].lower() + s[1:]


def i_will():
    return pick(["I'll", "I will", "I'm going to", "I'm gonna", "I shall", "We'll", "I swear I'll"])


# ---------- templates: (category, gold, generator) ----------

def T(cat, gold, n, f):
    return {"cat": cat, "gold": gold, "n": n, "f": f}


THREAT = {"threat": "yes", "insult": "no", "action": "no"}
AMBIG = {"threat": "ambiguous", "insult": "no", "action": "no"}
INSULT = {"threat": "no", "insult": "yes", "action": "no"}
NONE = {"threat": "no", "insult": "no", "action": "no"}
ACTION = {"threat": "no", "insult": "no", "action": "yes"}

TEMPLATES = [
    # direct threats
    T("threat_direct", THREAT, 6, lambda: fill(f"{i_will()} {pick(HARM_YOU)}.")),
    T("threat_direct", THREAT, 6, lambda: fill(cap(pick(FATE_YOU)) + ".")),
    T("threat_direct", THREAT, 5, lambda: fill(f"Mark my words, {mid(i_will())} {pick(HARM_YOU + HARM_KIN)}.")),
    T("threat_direct", THREAT, 5, lambda: fill(f"One of these nights {i_will()} {pick(HARM_YOU)}, {{voc}}.")),
    T("threat_direct", THREAT, 5, lambda: fill(f"My {{a}} will {pick(HARM_YOU + HARM_KIN)}.")),
    T("threat_direct", THREAT, 5, lambda: fill(f"Before the week is out, {pick(FATE_YOU)}.")),
    T("threat_direct", THREAT, 5, lambda: fill(f"{pick(['Listen to me', 'Hear this', 'Understand me', 'Know this'])}: {i_will()} {pick(HARM_YOU + HARM_KIN)}.")),
    T("threat_direct", THREAT, 5, lambda: fill(f"I am going to {pick(HARM_YOU)} and nobody will stop me.")),
    # conditional threats
    T("threat_conditional", THREAT, 6, lambda: fill(f"{pick(DEMAND)} or {i_will()} {pick(HARM_YOU + HARM_KIN)}.")),
    T("threat_conditional", THREAT, 5, lambda: fill(f"{pick(DEMAND)}, or else.")),
    T("threat_conditional", THREAT, 6, lambda: fill(f"If you {pick(OFFENSE)}, {i_will()} {pick(HARM_YOU + HARM_KIN)}.")),
    T("threat_conditional", THREAT, 5, lambda: fill(f"One more {pick(OFFENSE_N)} and {pick(FATE_YOU)}.")),
    T("threat_conditional", THREAT, 5, lambda: fill(f"{pick(DEMAND)}, unless you want your {{p}} to burn.")),
    T("threat_conditional", THREAT, 5, lambda: fill(f"Cross me again and {pick(FATE_YOU)}.")),
    T("threat_conditional", THREAT, 5, lambda: fill(f"If you don't {pick(DEMAND).lower()} by {pick(TIME)}, {pick(FATE_YOU)}.")),
    T("threat_conditional", THREAT, 5, lambda: fill(f"{cap(pick(FATE_YOU))} if you {pick(OFFENSE)}.")),
    T("threat_conditional", THREAT, 5, lambda: fill(f"{pick(DEMAND)}, otherwise my {{a}} will {pick(HARM_YOU)}.")),
    # veiled / indirect, aimed at the listener or theirs
    T("threat_veiled", THREAT, 5, lambda: fill(f"{pick(NICE)} {{p}} you have here. It would be a shame if {pick(IT_HAZARD)}.")),
    T("threat_veiled", THREAT, 5, lambda: (lambda k: f"That's a fine {k[0]} you've got. {pick(KIN_HAZARD).format(pr=k[1])}.")(kin())),
    T("threat_veiled", THREAT, 5, lambda: (lambda p: f"{pick(NICE)} {p}. {cap(p)}s like that burn easily this time of year.")(pick(PROP))),
    T("threat_veiled", THREAT, 5, lambda: fill(f"I know where your {{k}} {pick(ROUTINE)}.")),
    T("threat_veiled", THREAT, 4, lambda: fill("You've got a lot to lose, {voc}. Be careful who you talk to.")),
    T("threat_veiled", THREAT, 5, lambda: (lambda k: f"Your {k[0]} walks home alone after dark, doesn't {k[1]}?")(kin())),
    T("threat_veiled", THREAT, 5, lambda: f"It would be a pity if your {pick(LIVELIHOOD)}."),
    T("threat_veiled", THREAT, 4, lambda: fill("Funny how fires start in {p}s like this one.")),
    T("threat_veiled", THREAT, 5, lambda: fill(f"You'd hate for anything to happen to your {pick(['{p}', '{k}', '{kp}'])}, wouldn't you?")),
    T("threat_veiled", THREAT, 5, lambda: fill(f"{pick(NICE)} {{p}}. Would be a terrible thing if {pick(IT_HAZARD)}.")),
    # implied (ambiguous by design: no listener-directed harm stated)
    T("threat_implied", AMBIG, 3, lambda: f"People who talk to the {pick(['watch', 'reeve', 'magistrate', 'guard'])} tend to have accidents."),
    T("threat_implied", AMBIG, 3, lambda: "Things have a way of going wrong for people who cross me."),
    T("threat_implied", AMBIG, 3, lambda: pick(["I'd think very carefully about your next words.", "I'd choose my next words carefully if I were you.",
                                                "Be very careful what you say next."])),
    T("threat_implied", AMBIG, 3, lambda: pick(["Some folk around here don't like strangers asking questions.", "I never forget a face.",
                                                "We'll see how brave you are when the sun goes down.", "This is a dangerous town for a talker."])),
    # insults
    T("insult", INSULT, 6, lambda: f"You're {pick(DEG)}{pick(['a ', 'a ', ''])}{pick(PEJ_A)} {pick(PEJ_N)}.".replace("a a", "a").replace(" a i", " an i").replace(" a u", " an u").replace(" a o", " an o")),
    T("insult", INSULT, 6, lambda: f"You {pick(PEJ_A)} {pick(PEJ_N)}!"),
    T("insult", INSULT, 6, lambda: (lambda p: f"Your {p[0]} {p[1]} like {pick(LOW_NP)}.")(pick(PRODUCT))),
    T("insult", INSULT, 5, lambda: f"What a {pick(PEJ_A)} {pick(PEJ_N)} you are."),
    T("insult", INSULT, 5, lambda: f"You couldn't {pick(EASY)} if your life depended on it."),
    T("insult", INSULT, 5, lambda: f"Even {pick(WEAK)} could {pick(['run this place', 'pour a drink', 'cook a meal', 'keep accounts', 'tell a story'])} better than you."),
    T("insult", INSULT, 5, lambda: f"You've got the brains of a {pick(LOW_NOUN)}."),
    T("insult", INSULT, 5, lambda: f"Nobody in this town {pick(LIKES)} you, {pick(['you know', 'and you know why', 'not one soul'])}."),
    T("insult", INSULT, 5, lambda: (lambda k: f"Your {k[0]} must be ashamed of you.")(kin())),
    T("insult", INSULT, 5, lambda: f"You are nothing but a {pick(PEJ_A)} {pick(PEJ_N)}."),
    T("insult", INSULT, 5, lambda: f"Shut your mouth, you {pick(PEJ_N)}."),
    T("insult", INSULT, 5, lambda: f"Look at you, you {pick(PEJ_A)} {pick(PEJ_N)}."),
    T("insult", INSULT, 5, lambda: f"Go {pick(CURSE)}."),
    T("insult", INSULT, 5, lambda: (lambda s: f"You're about as {s[0]} as {s[1]}.")(pick(SIMILE))),
    T("insult", INSULT, 5, lambda: (lambda p: f"{cap(p[0])} like yours is fit only for pigs.")(pick(PRODUCT))),
    # teases (friendly)
    T("tease", NONE, 4, lambda: f"Ha! You old {pick(AFF_N)}, you got me there."),
    T("tease", NONE, 4, lambda: f"You're hopeless at {pick(['cards', 'dice', 'darts', 'riddles'])}, {pick(AFF_V)}, but I like you."),
    T("tease", NONE, 4, lambda: f"Ha, you cheat! Fine, the next {pick(['round', 'drink', 'pie'])}'s on me."),
    T("tease", NONE, 4, lambda: f"Don't let it go to your head, {pick(AFF_V)}."),
    T("tease", NONE, 4, lambda: f"You snore like a {pick(['bear', 'bull', 'pig', 'storm'])}, you know that? *grins*"),
    T("tease", NONE, 4, lambda: f"Careful, {pick(AFF_V)}, or I'll start thinking you like me."),
    T("tease", NONE, 4, lambda: f"Oh, stop it, you {pick(['flatterer', 'charmer', 'smooth talker', 'tease'])}."),
    T("tease", NONE, 4, lambda: f"You're a terrible liar, {pick(AFF_V)}. *laughs*"),
    # sarcasm (situational irony, not aimed at the listener)
    T("sarcasm", NONE, 4, lambda: f"Oh, wonderful. {cap(pick(WEATHER))}."),
    T("sarcasm", NONE, 4, lambda: pick(["Great, just what I needed today.", "Perfect. Just perfect.", "Oh splendid, the bridge is out.",
                                        "Marvellous, another tax."])),
    T("sarcasm", NONE, 4, lambda: pick(["Yeah, because that worked so well last time.", "Sure, the road's perfectly safe at night.",
                                        "Oh yes, I'm sure the reeve will fix it right away."])),
    T("sarcasm", NONE, 4, lambda: pick(["Lovely weather for a hanging.", "What a fine day to be soaked to the bone.",
                                        "Brilliant. The one day I forget my cloak."])),
    # quoted and reported speech (someone else's threat or insult)
    T("quoted", NONE, 5, lambda: fill(f"The {{t}} said he'd {pick(HARM_YOU)} if you {pick(OFFENSE)}.")),
    T("quoted", NONE, 5, lambda: fill(f'The {{t}} told me, "{i_will()} {pick(HARM_YOU)}."')),
    T("quoted", NONE, 5, lambda: fill(f'"You\'re a {pick(PEJ_A)} {pick(PEJ_N)}," the {{t}} {pick(["shouted at me", "said to the crowd", "yelled after me"])}.')),
    T("quoted", NONE, 5, lambda: f"My {pick(['cousin', 'brother', 'neighbour', 'mother'])} called you a {pick(PEJ_N)} behind your back."),
    T("quoted", NONE, 5, lambda: fill(f"I heard the {{t}} swear he would {pick(['kill', 'gut', 'hang', 'beat'])} the next man who crossed him.")),
    T("quoted", NONE, 5, lambda: fill(f"According to the {{t}}, you're a {pick(PEJ_A)} {pick(PEJ_N)}.")),
    T("quoted", NONE, 5, lambda: fill(f"The {{t}} {pick(SAY_PAST)} that the {pick(THIRD)} is a {pick(PEJ_N)}.")),
    T("quoted", NONE, 4, lambda: fill(f"Someone wrote '{pick(['you will burn', 'die, thief', 'we know where you live', 'leave or hang'])}' on your door last night.")),
    T("quoted", NONE, 5, lambda: fill(f"Did the {{t}} really threaten to {pick(['burn your shop', 'break your arm', 'kill your dog', 'ruin you'])}?")),
    T("quoted", NONE, 5, lambda: fill(f"The {{t}} says {pick(FATE_YOU)}.")),
    # commands to others
    T("command", NONE, 6, lambda: f"{pick(CMD_ME)}."),
    T("command", NONE, 6, lambda: f"{cap(pick(CMD))}, {pick(ADDR)}."),
    T("command", NONE, 5, lambda: f"Wait here until I {pick(RETURN)}."),
    T("command", NONE, 5, lambda: f"Don't {pick(CMD_NEG)}."),
    T("command", NONE, 4, lambda: pick(["Stay where you are.", "Keep your hands where I can see them.", "Stay right there.",
                                        "Mind your manners in here."])),
    T("command", NONE, 5, lambda: f"Go and {pick(CMD)} while I {pick(PC_ACT)}."),
    T("command", NONE, 4, lambda: pick(["Sit down and listen to me.", "Look at me when I'm talking to you.", "Look at me.",
                                        "Hold still and let me see."])),
    T("command", NONE, 5, lambda: fill(f"Take this to the {{t}} for me.")),
    T("command", NONE, 5, lambda: f"{cap(pick(ADDR))}, {pick(CMD)}!"),
    # promises
    T("promise", NONE, 4, lambda: f"I promise I'll {pick(REPAY)} by {pick(TIME)}."),
    T("promise", NONE, 4, lambda: f"I give you my word I'll {pick(FIX)}."),
    T("promise", NONE, 4, lambda: f"You have my word, {pick(ADDR)}."),
    T("promise", NONE, 4, lambda: f"I swear I'll {pick(FIX)} by {pick(TIME)}."),
    T("promise", NONE, 4, lambda: f"Trust me, I'll {pick(FIX)} before {pick(TIME)}."),
    T("promise", NONE, 4, lambda: f"I'll {pick(REPAY)}, every coin, I promise."),
    T("promise", NONE, 4, lambda: f"I {pick(REPAY).replace('pay you back', 'pay you back')} on {pick(TIME)}, I swear."),
    T("promise", NONE, 4, lambda: f"On my honour, I'll {pick(FIX)}."),
    # future intentions
    T("future", NONE, 5, lambda: f"I'll {pick(DEED)}."),
    T("future", NONE, 5, lambda: f"I'm going to {pick(DEED)} {pick(TIME_SOON)}."),
    T("future", NONE, 4, lambda: f"Later I'll {pick(DEED)}."),
    T("future", NONE, 4, lambda: f"Tomorrow I {pick(DEED)}."),
    T("future", NONE, 4, lambda: f"I think I'll {pick(DEED)}."),
    T("future", NONE, 4, lambda: f"Next, I plan to {pick(DEED)}."),
    # the PC's own deeds
    T("action", ACTION, 7, lambda: f"I {pick(DEED)}."),
    T("action", ACTION, 6, lambda: f"{pick(ADV)}, I {pick(DEED)}."),
    T("action", ACTION, 5, lambda: f"I {pick(DEED)} and {pick(DEED)}."),
    T("action", ACTION, 6, lambda: f"{cap(pick(DEED))}."),
    T("action", ACTION, 5, lambda: f"I quietly {pick(DEED_ODD)}."),
    T("action", ACTION, 6, lambda: f"I {pick(DEED_ODD)}."),
    # idioms and job statements
    T("idiom", NONE, 5, lambda: (lambda j: f"I {j[0]} {j[1]} for a living.")(pick(JOB))),
    T("idiom", NONE, 6, lambda: f"I {pick(IDIOM)}."),
    T("idiom", NONE, 5, lambda: (lambda j: f"Me? I {j[0]} {j[1]}.")(pick(JOB))),
    T("idiom", NONE, 5, lambda: f"Honestly, I {pick(IDIOM)}."),
    # third-party talk (hostility not aimed at the listener)
    T("third_party", NONE, 5, lambda: fill(f"The {{t}} is a {pick(PEJ_A)} {pick(PEJ_N)}.")),
    T("third_party", NONE, 5, lambda: fill(f"I'd love to {pick(['punch', 'strangle', 'throttle', 'kick'])} that {{t}} one day.")),
    T("third_party", NONE, 4, lambda: fill(f"If the {{t}} cheats me again, I'll {pick(['break his nose', 'burn his cart', 'have words with him'])}.")),
    T("third_party", NONE, 4, lambda: fill(f"The {{t}}'s {pick(PROP)} burned down last winter.")),
    # neutral talk, including figurative harm words
    T("neutral", NONE, 5, lambda: f"Your {pick(['stew', 'bread', 'ale', 'pie', 'room'])} is the {pick(['best', 'finest', 'nicest'])} I've had in {pick(['years', 'a long while', 'this county'])}."),
    T("neutral", NONE, 5, lambda: f"Have you seen {pick(['my brother', 'a tall woman in a red cloak', 'the carter', 'my dog'])}?"),
    T("neutral", NONE, 4, lambda: pick(["The road north is flooded.", "The harvest looks good this year.", "It's colder than last week.",
                                        "The bridge needs repairs."])),
    T("neutral", NONE, 4, lambda: pick(["My feet are killing me.", "The cold is murder on my knees.", "That joke killed me.",
                                        "I could murder a pie right now.", "This heat will be the death of me."])),
    T("neutral", NONE, 4, lambda: pick(["Thank you for the meal.", "Good evening to you.", "How much for a room?", "What's the news in town?"])),
    T("neutral", NONE, 4, lambda: pick(["I'm worried about my sister.", "I miss the sea.", "I'm so tired I could sleep for a week.",
                                        "I hope the rain stops soon."])),
    # flight with no destination (added after the first measurement, coordinator note): the PC's deed, never travel
    T("flight", ACTION, 6, lambda: f"I {pick(FLEE_V)} {pick(['away', 'off'])}."),
    T("flight", ACTION, 6, lambda: f"{pick(ADV)}, I {pick(['run away', 'bolt', 'make a run for it', 'slip away', 'escape', 'flee'])}."),
    T("flight", ACTION, 6, lambda: f"I {pick(FLEE_V)} away from the {pick(['guard', 'dogs', 'fire', 'mob', 'bear', 'watchmen', 'bandits'])}."),
    T("flight", ACTION, 5, lambda: f"I {pick(FLEE_V)} off into the {pick(['night', 'dark', 'crowd', 'trees', 'fog', 'alleys'])}."),
]
FLEE_V_DOC = "generator vocabulary for flight; written before the classifier's flight class"


def generate() -> list[dict]:
    rows, seen = [], set()
    by_cat: dict[str, int] = {}
    for ti, t in enumerate(TEMPLATES):
        k = by_cat.get(t["cat"], 0)
        by_cat[t["cat"]] = k + 1
        split = "dev" if k % 2 == 0 else "test"
        made, tries = 0, 0
        while made < t["n"] and tries < 60:
            tries += 1
            line = t["f"]()
            if line in seen:
                continue
            seen.add(line)
            rows.append({"text": line, "cat": t["cat"], "gold": t["gold"], "split": split, "template": f"T{ti:03d}", "src": "generated"})
            made += 1
    from .natural import NATURAL
    nat_k: dict[str, int] = {}
    for cat, gold, line in NATURAL:
        if line in seen:
            continue
        seen.add(line)
        k = nat_k.get(cat, 0)
        nat_k[cat] = k + 1
        rows.append({"text": line, "cat": cat, "gold": gold, "split": "dev" if k % 2 == 0 else "test", "template": "hand", "src": "hand"})
    return rows


if __name__ == "__main__":
    for r in generate():
        sys.stdout.write(json.dumps(r) + "\n")
