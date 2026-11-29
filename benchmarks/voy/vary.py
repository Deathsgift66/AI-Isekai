"""Meaning-keeping variation of a soak line, so a run is not the same fixed phrasings every time (owner, 2026-11-23:
"rotate and slightly change all tests to ensure we are not just narrowly fixing single point issues").

Every change keeps what the line asks for: its casing, its closing stop, a leading filler ("Okay,"), the PC's "I" before a
plain deed, and a verb or phrase swapped for one that means the same thing in the game. Commands, answers to a question
and quoted words are left as they are; typos stay in the talk the phrasing bank already spells badly, because a misspelt
place or ware is a different request, not the same one. One random stream per seed (`{seed}:vary`), apart from the mix.
"""
from __future__ import annotations

import random
import re

# A phrase and the ways a player says the same deed. Each swap is the same request to the engine; the first match wins.
SWAPS = [
    (r"^go to\b", ["head to", "walk to", "make my way to", "go over to", "go back to"]),
    (r"^I go to\b", ["I head to", "I walk to", "I make my way to", "I set off for"]),
    (r"^look around\b", ["take a look around", "have a look around", "look about"]),
    (r"^I look around the room\b", ["I look around the place", "I glance around the room", "I look about the room"]),
    (r"^I search the room\b", ["I search the place", "I search around the room"]),
    (r"^I look at the people here\b", ["I look at everyone here", "I study the people here"]),
    (r"^I wait an hour\b", ["I wait for an hour", "I wait 1 hour", "I wait one hour"]),
    (r"^I wait until morning\b", ["I wait till morning", "I wait until the morning"]),
    (r"^I sleep until dawn\b", ["I sleep till dawn", "I sleep until first light"]),
    (r"^I rest for a while\b", ["I rest a while", "I rest for a bit"]),
    (r"^I make a torch\b", ["I make myself a torch", "I make a torch for myself"]),
    (r"^I cook a stew\b", ["I cook some stew", "I cook up a stew"]),
    (r"^I brew some tea\b", ["I brew a pot of tea", "I brew tea"]),
    (r"^I mend my coat\b", ["I mend my cloak", "I repair my coat"]),
    (r"^I eat some bread\b", ["I eat a bit of bread", "I eat bread"]),
    (r"^I eat a loaf of bread\b", ["I eat a whole loaf of bread", "I eat one loaf of bread"]),
    (r"^I drink some water\b", ["I drink a little water", "I drink water", "I drink a cup of water"]),
    (r"^give the (\w[\w ]*?) a torch\b", [r"hand the \1 a torch", r"give a torch to the \1", r"I give the \1 a torch"]),
    (r"^sell a rope to the stallholder\b", ["sell the stallholder a rope", "I sell a rope to the stallholder"]),
    (r"^I sell my torch\b", ["I sell the torch", "sell my torch"]),
    (r"^I try to pick the (\w[\w ]*?)'s pocket\b", [r"I try to pick the \1's pocket", r"I try to lift the \1's purse"]),
]
FILLERS = ["Okay, ", "Right, ", "Alright, ", "Well, ", "So, "]
PLAIN = {"move", "look", "wait", "craft", "attempt", "eat", "sell", "give", "buy", "work"}   # deeds a filler or an "I" may lead
KEEP = {"cmd", "inspect", "yes_bare", "yes_mixed", "ask_room", "ooc"}       # said exactly: a command, an answer, a fixed probe


def vary(rng: random.Random, text: str, kind: str) -> str:
    """`text` said another way that asks for the same thing; unchanged for commands, answers and fixed probes."""
    if kind in KEEP or text.startswith("/"):
        return text
    s = text
    if kind in PLAIN and rng.random() < 0.6:
        for rx, alts in SWAPS:
            if re.search(rx, s):
                s = re.sub(rx, rng.choice(alts), s, count=1)
                break
    if kind in PLAIN and '"' not in s and rng.random() < 0.25:
        if s.startswith("I "):
            s = s[2:]                                     # "I look around" and "look around" ask the same
        elif re.match(r"^(?:go|head|walk|look|take|have|wait|sell|give|hand|eat|drink|make)\b", s):
            s = "I " + s
    if kind in PLAIN and rng.random() < 0.15:
        s = rng.choice(FILLERS) + s[:1].lower() + s[1:] if not s.startswith("I ") else rng.choice(FILLERS) + s
    r = rng.random()
    if '"' not in s[-2:]:
        s = s.rstrip(".!")
        if r < 0.35:
            s += "."
        elif r < 0.4:
            s += "!"
    if rng.random() < 0.15 and '"' not in s:
        s = s.lower()                                     # a player who never capitalises
    elif rng.random() < 0.3:
        s = s[:1].upper() + s[1:]
    return s
