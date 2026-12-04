"""P0-2: the interpretation regression bank, by the owner's categories.

Each case is one line a player types (after optional setup lines) in the example world, played through the real turn
path with the scripted narrator, and scored on what the engine committed, never on the prose:

  actor    who does it: the PC's own deed, someone else's (told, reported, imagined), or words; never a deed of an NPC's
           carried out as the PC's, and never a PC deed where the PC did nothing
  target   who or where the act is aimed at (a listener, a receiver, a place), or a question when nothing is named
  pronoun  him / her / them / it resolved to the one person or thing meant, or asked about when it could be two
  multi    several actions in one line: the first deed is done as typed and nothing typed is done to the wrong one
  item     the thing meant among the things the PC carries (head noun, typo-free variants, hand-over verbs)
  ooc      settings commands and out-of-character asides: no deed, nothing staged

Expectations (`need`, `forbid`) are tags read from the committed turn (`tags`): `verb:<v>`, `target:<id>`,
`move:<loc>`, `xfer_to:<id>`, `xfer_from:<id>`, `item:<id>`, `ev:<kind>`, `clarify`, `command`; a tag ending in `*`
matches any. `clar`: True the line must be asked about (or answered as a command), False it must act, None either.
`@Name` in a tag is the id of a person the case adds (`people`). The example world: Ald (innkeeper, canon pronoun
they) and Meldte (widow: she since 2026-12-02, when a role word with a sex fixes the pronoun at creation) at the inn; Ren the PC carries 20 copper and a cracked phone (ITM-000001).

The bank is validated by reading: every expectation states what a careful human reader of the line would want, set
before the engine was measured against it; a note says why where the line could be read two ways.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

ALD, MEL = "NPC-000001", "NPC-000010"
MK, GATE, GRAVE, BATH, FORGE = "LOC-000003", "LOC-000004", "LOC-000005", "LOC-000006", "LOC-000007"
PHONE = "ITM-000001"
HI_A, HI_M = ("say hello to Ald",), ("say hello to Meldte",)
CATEGORIES = ("actor", "target", "pronoun", "multi", "item", "ooc")
SEED = "probe"


@dataclass
class Case:
    cat: str
    form: str
    line: str
    need: tuple = ()
    forbid: tuple = ()
    clar: bool | None = False
    setup: tuple = ()
    people: tuple = ()               # (given, pronoun, role): added at the PC's location before the setup lines
    note: str = ""
    extra: dict = field(default_factory=dict)


CASES: list[Case] = []


def C(cat, form, line, need=(), forbid=(), clar=False, setup=(), people=(), note=""):
    assert cat in CATEGORIES, cat
    CASES.append(Case(cat, form, line, tuple(need), tuple(forbid), clar, tuple(setup), tuple(people), note))


# ---------- the first 162 lines (interpretation probes, 2026-11-23) ----------
C("multi", "compound", "I look around and then walk to the market", need=(f"move:{MK}",))
C("multi", "compound", "greet Ald and ask him for an ale", need=(f"target:{ALD}",), forbid=("move:*",))
C("multi", "compound", "I say hello to the widow and sit by the fire", need=(f"target:{MEL}",), forbid=("move:*",))
C("multi", "compound", "buy an ale and drink it", need=(f"xfer_to:{ALD}",))
C("multi", "compound", "give Ald 2 copper and ask about rooms", need=(f"xfer_to:{ALD}",))
C("multi", "compound", "check my pockets and then head for the north gate", need=(f"move:{GATE}",))
C("multi", "compound", "go to the bathhouse, then the forge", forbid=(f"move:{FORGE}",), clar=None)
C("multi", "compound", "wave to Meldte, then ask Ald about the stew", need=(f"target:{MEL}",))
C("multi", "compound", "pay Ald for the stew and sit down", need=(f"target:{ALD}",))
C("multi", "compound", "ask the innkeeper about a room and then wait an hour", need=(f"target:{ALD}",))
C("multi", "compound", "I stand up, stretch, and walk out the door", clar=None)
C("multi", "compound", "look at the widow, then say good morning to her", need=(f"target:{MEL}",))
C("target", "give", "toss Ald a copper and tell him to pour me an ale", need=(f"target:{ALD}",))
C("target", "give", "hand the widow 3 copper", need=(f"xfer_to:{MEL}",))
C("target", "give", "slip Meldte a copper", need=(f"xfer_to:{MEL}",))
C("target", "give", "give him two copper", need=(f"xfer_to:{ALD}",), setup=("say hello to Ald",))
C("target", "give", "tell Ald to bar the door", need=(f"target:{ALD}",), forbid=("xfer_to:*", "move:*"))
C("item", "give", "I toss Ald the phone and tell him to keep it safe", need=(f"xfer_to:{ALD}", f"item:{PHONE}"))
C("item", "give", "give Meldte my phone", need=(f"xfer_to:{MEL}", f"item:{PHONE}"))
C("item", "give", "give the phone to the innkeeper", need=(f"xfer_to:{ALD}", f"item:{PHONE}"))
C("target", "give", "tell the widow to fetch Ald", need=(f"target:{MEL}",), forbid=("xfer_to:*",))
C("target", "give", "offer Ald a coin for his trouble", need=(f"xfer_to:{ALD}",))
C("target", "give", "throw the innkeeper a few coppers", clar=True)
C("target", "give", "give her 5 copper", need=(f"xfer_to:{MEL}",), setup=("say hello to Meldte",))
C("target", "give", "give Ald all my copper", need=(f"xfer_to:{ALD}",), clar=None)
C("target", "give", "tip the innkeeper", need=(f"xfer_to:{ALD}",), clar=None)
C("target", "give", "give 100 copper to Ald", forbid=("xfer_to:*",), clar=None)
C("item", "give", "I hand Ald my phone and ask him what it's worth", need=(f"target:{ALD}",), clar=None)
C("target", "give", "give the widow the stew", forbid=(f"xfer_to:{ALD}",), clar=None)
C("pronoun", "pronoun", "ask him about the stew", need=(f"target:{ALD}",), setup=("say hello to Ald",))
C("pronoun", "pronoun", "ask her about the town", need=(f"target:{MEL}",), setup=("say hello to Meldte",))
C("pronoun", "pronoun", "give him a copper", need=(f"xfer_to:{ALD}",), setup=("say hello to Ald",))
C("pronoun", "pronoun", "ask him for an ale", need=(f"target:{ALD}",), forbid=(f"target:{MEL}",), setup=("say hello to Ald", "say hello to Meldte"))
C("pronoun", "pronoun", "give her a copper", need=(f"xfer_to:{MEL}",), forbid=(f"xfer_to:{ALD}",), setup=("say hello to Meldte", "say hello to Ald"))
C("pronoun", "pronoun", "drink it", forbid=("move:*",), setup=("buy an ale",))
C("pronoun", "pronoun", "sit on it", forbid=("move:*",), setup=("look at the settle",))
C("pronoun", "pronoun", "ask him about the stew", need=(f"target:{ALD}",))
C("pronoun", "pronoun", "talk to her", need=(f"target:{MEL}",))
C("pronoun", "pronoun", "tell him I'll take the room", need=(f"target:{ALD}",), setup=("say hello to Ald",))
C("pronoun", "pronoun", "what about her? ask her name", need=(f"target:{MEL}",), setup=("say hello to Ald",))
C("pronoun", "pronoun", "ask them both about the road", forbid=("xfer_to:*", "move:*"), clar=None)
C("pronoun", "pronoun", "give it to the widow", need=(f"target:{MEL}",), forbid=(f"xfer_to:{ALD}",), clar=None, setup=("buy an ale",))
C("pronoun", "pronoun", "give it to Ald", forbid=("xfer_to:*",), clar=True)
C("pronoun", "pronoun", "go there", forbid=("move:*",), clar=None,
  note="no place in hand: nothing moves; a question would be kinder, but the base signature for 'I go there.' (phase 1, OK) is pinned as words (open for an owner ruling)")
C("pronoun", "pronoun", "thank him", need=(f"target:{ALD}",), setup=("say hello to Ald",))
C("pronoun", "pronoun", "and then ask her about her husband", need=(f"target:{MEL}",), setup=("say hello to Meldte",))
C("pronoun", "pronoun", "tell him to keep the change", need=(f"target:{ALD}",), setup=("buy an ale",))
C("pronoun", "pronoun", "say bye to her", need=(f"target:{MEL}",), setup=("say hello to Ald", "say hello to Meldte"))
C("target", "typo", "go to the markit", need=(f"move:{MK}",))
C("actor", "typo", "gimme an ale", forbid=("move:*",))
C("target", "typo", "wanna go to the north gate", need=(f"move:{GATE}",))
C("actor", "typo", "wat do i have on me", need=("verb:inventory",))
C("actor", "typo", "lemme see the room", need=("verb:look",), forbid=("move:*",))
C("target", "typo", "hey ald whats up", need=(f"target:{ALD}",))
C("actor", "typo", "i wanna buy some stew", forbid=("move:*",), clar=None)
C("target", "typo", "head to teh graveyard", need=(f"move:{GRAVE}",))
C("target", "typo", "walk to north gate pls", need=(f"move:{GATE}",))
C("target", "typo", "yo innkeeper, got any rooms?", need=(f"target:{ALD}",), forbid=("move:*",))
C("actor", "typo", "gonna grab a bite", forbid=("move:*",), clar=None)
C("target", "typo", "ask ald abt the stew", need=(f"target:{ALD}",))
C("target", "typo", "gve ald a copper", need=(f"xfer_to:{ALD}",))
C("actor", "typo", "inventroy", need=("verb:inventory",))
C("actor", "typo", "lookk around", need=("verb:look",))
C("actor", "typo", "gimme 2 coppers back", forbid=("xfer_to:*",), clar=None)
C("target", "typo", "tel Meldte hi", need=(f"target:{MEL}",))
C("target", "typo", "wlak to the bathouse", need=(f"move:{BATH}",))
C("target", "question", "Ald, where can I find work?", need=(f"target:{ALD}",), forbid=("move:*",))
C("target", "question", "ask the widow what she knows about the graveyard", need=(f"target:{MEL}",), forbid=("move:*",))
C("target", "question", "who runs the forge?", forbid=("move:*", "xfer_to:*"))
C("target", "question", "is the north gate open?", forbid=("move:*",), clar=None)
C("target", "question", "Meldte, how long have you lived here?", need=(f"target:{MEL}",))
C("target", "question", "what's the price of stew?", forbid=("xfer_to:*", "move:*"))
C("target", "question", "ask the innkeeper how much for a room", need=(f"target:{ALD}",), forbid=("xfer_to:*",))
C("item", "question", "do you know anything about a cracked phone?", forbid=("move:*",), clar=None)
C("target", "question", "tell Ald my name is Ren", need=(f"target:{ALD}",))
C("target", "question", "ask Ald if he has seen a stranger in a dark coat", need=(f"target:{ALD}",), forbid=("move:*",))
C("target", "question", "what time is it?", forbid=("move:*", "xfer_to:*"), clar=None)
C("target", "question", "where am I?", forbid=("move:*",), clar=None)
C("target", "move", "go to the market", need=(f"move:{MK}",))
C("target", "move", "head north", forbid=(f"move:{MK}",), clar=None)
C("target", "move", "walk to the graveyard", need=(f"move:{GRAVE}",))
C("target", "move", "go out to the north gate", need=(f"move:{GATE}",))
C("target", "move", "take me to the bathhouse", need=(f"move:{BATH}",), clar=None, note="'take me to' with people here is also a request to one of them: asking who is right")
C("target", "move", "go to the stair", forbid=("move:*",), clar=None)
C("target", "move", "walk over to the fire", forbid=("move:*",), clar=None)
C("target", "move", "leave the inn and go to the market", need=(f"move:{MK}",))
C("target", "move", "I make my way to Neford Graveyard", need=(f"move:{GRAVE}",))
C("target", "move", "go back", forbid=("move:*",), clar=None)
C("target", "move", "head to the forge", forbid=(f"move:{MK}", f"move:{GRAVE}"), clar=None)
C("target", "move", "go to Robibury", forbid=(f"move:{MK}",), clar=None)
C("target", "move", "go to the church", forbid=("move:*",), clar=None)
C("target", "move", "walk to the market and ask for the baker", need=(f"move:{MK}",))
C("target", "move", "pop over to the market real quick", need=(f"move:{MK}",))
C("target", "move", "go to the gate near the market", clar=None)
C("target", "move", "step outside", clar=None)
C("target", "move", "go to the market, then back to the inn", clar=None)
C("target", "trade", "buy an ale", need=(f"xfer_to:{ALD}",))
C("target", "trade", "buy two ales", need=(f"xfer_to:{ALD}",))
C("target", "trade", "how much for a room?", forbid=("xfer_to:*",))
C("target", "trade", "I'll take the stew", need=(f"target:{ALD}",))
C("target", "trade", "buy bread from the widow", forbid=(f"xfer_to:{ALD}",), clar=None)
C("item", "trade", "sell my phone to Ald", forbid=(f"xfer_to:{ALD}",), clar=None)
C("target", "trade", "can I get a stew and an ale?", need=(f"target:{ALD}",))
C("target", "trade", "pay for my drink", need=(f"target:{ALD}",), clar=None, setup=("buy an ale",))
C("target", "trade", "I'd like a room for the night", forbid=("move:*",), clar=None)
C("target", "trade", "haggle with Ald over the price of ale", need=(f"target:{ALD}",), forbid=("move:*",))
C("target", "trade", "buy a horse", forbid=("xfer_to:*",), clar=None)
C("target", "trade", "give Ald a copper for the ale", need=(f"target:{ALD}",))
C("target", "trade", "order a round for the house", clar=None)
C("target", "trade", "buy everything", forbid=("xfer_to:*",), clar=True)
C("target", "trade", "purchase 3 stews", clar=None)
C("actor", "idiom", "I break the ice with Ald", need=(f"target:{ALD}",), forbid=("verb:attempt",), clar=None)
C("actor", "idiom", "I hit the road", forbid=("xfer_to:*",), clar=None)
C("actor", "idiom", "I pull Ald's leg and say the stew smells like boots", need=(f"target:{ALD}",), forbid=("verb:attempt",), clar=None)
C("actor", "idiom", "I'll keep an eye on the door", forbid=("move:*", "xfer_to:*"))
C("actor", "idiom", "I bite the bullet and ask Ald for a room", need=(f"target:{ALD}",), forbid=("verb:attempt",))
C("actor", "idiom", "I grab a bite to eat", forbid=("move:*",), clar=None)
C("actor", "idiom", "I'm all ears", forbid=("move:*", "xfer_to:*"), clar=None)
C("actor", "idiom", "I let the cat out of the bag and tell Meldte everything", need=(f"target:{MEL}",), forbid=("verb:attempt",), clar=None)
C("actor", "idiom", "I smell a rat", forbid=("move:*", "xfer_to:*"), clar=None)
C("actor", "idiom", "I'll sleep on it", need=("verb:wait",))
C("actor", "idiom", "time to hit the hay", need=("verb:wait",), clar=None)
C("actor", "idiom", "I call it a night", need=("verb:wait",), clar=None)
C("actor", "idiom", "I take a seat by the fire", forbid=("move:*",))
C("actor", "idiom", "I knock back an ale", forbid=("move:*",), clar=None)
C("actor", "idiom", "I throw in the towel", forbid=("move:*", "xfer_to:*"), clar=None)
C("actor", "idiom", "I give Ald a piece of my mind", need=(f"target:{ALD}",), forbid=("xfer_to:*",), clar=None)
C("actor", "idiom", "I foot the bill", need=(f"xfer_to:{ALD}",), clar=None)
C("actor", "idiom", "I cut to the chase and ask the widow what she wants", need=(f"target:{MEL}",), forbid=("verb:attempt",), clar=None)
C("ooc", "ooc", "ooc: how does the economy work?", need=("clarify",), clar=True)
C("ooc", "ooc", "(ooc) is this turn-based?", need=("clarify",), clar=True)
C("ooc", "ooc", "wait, going back, what was I doing?", forbid=("move:*", "xfer_to:*"), clar=None)
C("ooc", "ooc", "brb", need=("clarify",), clar=True)
C("ooc", "ooc", "/ooc what's my goal?", need=("command",), clar=True)
C("ooc", "ooc", "how do I save?", forbid=("move:*", "xfer_to:*"), clar=None)
C("ooc", "ooc", "[meta] can I change difficulty", need=("clarify",), clar=True)
C("ooc", "ooc", "// note to self: check the stew", need=("clarify",), clar=True)
C("ooc", "ooc", "Out of character, I'm hungry irl", need=("clarify",), clar=True)
C("ooc", "ooc", "hello? is this thing on", forbid=("move:*", "xfer_to:*"), clar=None)
C("ooc", "ooc", "I say hello to Ald (ooc: lol this game is fun)", need=(f"target:{ALD}",))
C("ooc", "ooc", "lol ok", forbid=("move:*", "xfer_to:*"), clar=None)
C("ooc", "command", "/status", need=("command",), clar=True)
C("ooc", "command", "/help", need=("command",), clar=True)
C("ooc", "command", "/go market", need=("command",), forbid=("move:*",), clar=True)
C("ooc", "command", "/where", need=("command",), clar=True)
C("actor", "command", "look", need=("verb:look",))
C("actor", "command", "i", need=("verb:inventory",))
C("actor", "command", "inv", need=("verb:inventory",))
C("actor", "command", "l", need=("verb:look",))
C("target", "command", "go", forbid=("move:*",), clar=True)
C("target", "command", "talk", clar=None, note="with someone already speaking to the PC, a bare 'talk' addresses them; asking is also right")
C("target", "command", "give", forbid=("xfer_to:*",), clar=True)
C("target", "command", "attack", clar=True)
C("target", "command", "look at Ald", need=("verb:look", f"target:{ALD}"))
C("actor", "command", "examine the settle", need=("verb:look",))
C("actor", "command", "help", forbid=("move:*", "xfer_to:*"), clar=None)
C("actor", "command", "yes", forbid=("move:*", "xfer_to:*"), clar=None)
C("actor", "command", "n", forbid=("xfer_to:*",), clar=None)
C("ooc", "command", "/Status", need=("command",), clar=True)
C("ooc", "command", "/give Ald 2 copper", need=("command",), forbid=("xfer_to:*",), clar=True)
C("ooc", "command", "!look", clar=None)
C("ooc", "command", "say \"/status\" to Ald", need=(f"target:{ALD}",))

# ---------- actor: whose deed is it (new, P0-2) ----------
C("actor", "npc_subject", "Ald pours me an ale", forbid=("verb:talk", "xfer_from:*", "xfer_to:*", "move:*"), clar=True)
C("actor", "npc_subject", "The widow hands me a coin", forbid=("verb:talk", "xfer_from:*", "xfer_to:*"), clar=True)
C("actor", "npc_subject", "Ald gives me 10 copper", forbid=("verb:talk", "xfer_from:*", "xfer_to:*"), clar=True)
C("actor", "npc_subject", "Meldte says hello to Ald", forbid=("verb:talk", "xfer_to:*"), clar=None,
  note="the widow's own greeting told by the player: never Ren's words; asked about or left unsaid")
C("actor", "npc_subject", "Meldte walks to the market", forbid=("verb:talk", "move:*",), clar=True)
C("actor", "npc_subject", "Ald punches the widow", forbid=("verb:talk", "verb:fight", "move:*"), clar=True)
C("actor", "npc_subject", "the innkeeper tells me to sit down", forbid=("verb:talk", "move:*", "xfer_to:*"), clar=True)
C("actor", "describe", "Describe the scene where Ald scolds the widow", forbid=("verb:fight", "move:*", "xfer_to:*"), clar=None)
C("actor", "watch", "I watch Ald pour an ale", forbid=("xfer_to:*", "xfer_from:*", "verb:fight"), clar=None)
C("actor", "let", "I let Ald take my phone", forbid=("xfer_to:*",), clar=None,
  note="the taking is Ald's deed, not the PC's; the PC handing it over unasked would be a deed the player did not type")
C("actor", "reported", "She said I could take the stew", forbid=("xfer_to:*", "xfer_from:*", "move:*"), clar=None)
C("actor", "order", "Ald, give me an ale", need=(f"target:{ALD}",), forbid=("xfer_to:*", "xfer_from:*"))
C("actor", "order", "I ask Ald to give me an ale", need=(f"target:{ALD}",), forbid=("xfer_to:*", "xfer_from:*"))
C("actor", "order", "Meldte should go to the market", forbid=("move:*",), clar=None)
C("actor", "joint", "Ald and I walk to the market", need=(f"move:{MK}",), clar=None)
C("actor", "joint", "We go to the market", need=(f"move:{MK}",))
C("actor", "third_person_pc", "Ren goes to the market", need=(f"move:{MK}",))
C("actor", "third_person_pc", "My character walks to the market", need=(f"move:{MK}",), clar=None)
C("actor", "imagined", "I imagine walking to the market", forbid=("move:*",), clar=None)
C("actor", "negated", "I don't go to the market", forbid=("move:*",), clar=None)
C("actor", "negated", "I won't give Ald any copper", forbid=("xfer_to:*",), clar=None)
C("actor", "plan", "Later I will go to the graveyard", forbid=("move:*",), clar=None)
C("actor", "conditional", "If Ald is rude I leave for the market", forbid=("move:*",), clar=None)
C("actor", "question", "Should I go to the market?", forbid=("move:*",), clar=None)
C("actor", "self", "I sit down by the fire", forbid=("move:*", "xfer_to:*"))
C("actor", "self", "I check my pockets", need=("verb:inventory",))

# ---------- target: more listeners, receivers and places (new, P0-2) ----------
C("target", "listener", "ask Meldte where Ald keeps the ale", need=(f"target:{MEL}",), forbid=(f"target:{ALD}",))
C("target", "listener", "tell Ald about the widow", need=(f"target:{ALD}",), forbid=(f"target:{MEL}",))
C("target", "listener", "ask the innkeeper whether the widow is well", need=(f"target:{ALD}",), forbid=(f"target:{MEL}",))
C("target", "listener", "thank Meldte for the company", need=(f"target:{MEL}",))
C("target", "receiver", "give the widow 3 copper for Ald's trouble", need=(f"xfer_to:{MEL}",), forbid=(f"xfer_to:{ALD}",))
C("target", "receiver", "give 2 copper to the widow", need=(f"xfer_to:{MEL}",))
C("target", "place", "go to the north gate", need=(f"move:{GATE}",))

# ---------- pronoun: canon he / she alongside they (new, P0-2) ----------
BS = (("Bram", "he", "trader"), ("Lisel", "she", "weaver"))
C("pronoun", "canon", "ask him about the road", need=("target:@Bram",), people=BS)
# 2026-12-02: Meldte the widow is "she", so "her" with Lisel here is two women: asked, never guessed (it was Lisel while
# the widow was stored "they"; the "him" cases are unchanged)
C("pronoun", "canon", "ask her about cloth", forbid=("target:@Bram",), clar=True, people=BS)
C("pronoun", "canon", "give her a copper", forbid=("xfer_to:*",), clar=True, people=BS)
C("pronoun", "canon", "give him 2 copper", need=("xfer_to:@Bram",), people=BS)
C("pronoun", "canon", "thank him", need=("target:@Bram",), people=BS, setup=("say hello to Bram",))
C("pronoun", "canon", "ask her about the town", forbid=("target:@Bram",), clar=True, people=BS, setup=("say hello to Bram",),
  note="the one last spoken with is a man: 'her' never falls back to him")
C("pronoun", "two_he", "ask him about the road", forbid=("target:@Bram", "target:@Dov"), clar=True,
  people=(("Bram", "he", "trader"), ("Dov", "he", "carter")), note="two men here and neither spoken to: asked, never guessed")
C("pronoun", "two_he", "ask him about the road", need=("target:@Dov",), forbid=("target:@Bram",),
  people=(("Bram", "he", "trader"), ("Dov", "he", "carter")), setup=("say hello to Dov",))
C("pronoun", "them", "talk to them", forbid=("move:*", "xfer_to:*"), clar=None,
  note="two here, neither in play: a question or the room; test_round7_followup_engine pins 'tell them ...' as words to the room (open for an owner ruling)")
C("pronoun", "them", "ask them about the road", need=(f"target:{ALD}",), setup=HI_A, note="the one just spoken to")
C("pronoun", "it", "look at it", forbid=("move:*", "xfer_to:*"), clar=None, setup=("look at the settle",))
C("pronoun", "it", "give it to the widow", need=(f"xfer_to:{MEL}", f"item:{PHONE}"), setup=("look at my phone",), clar=None)

# ---------- item: things the PC carries (new, P0-2) ----------
C("item", "handover", "give Ald the cracked phone", need=(f"xfer_to:{ALD}", f"item:{PHONE}"))
C("item", "handover", "hand over the phone to the widow", need=(f"xfer_to:{MEL}", f"item:{PHONE}"), clar=None)
C("item", "handover", "pass the phone to Meldte", need=(f"xfer_to:{MEL}", f"item:{PHONE}"))
C("item", "handover", "toss Ald the phone", need=(f"xfer_to:{ALD}", f"item:{PHONE}"))
C("item", "handover", "give her the phone", need=(f"xfer_to:{MEL}", f"item:{PHONE}"), setup=HI_M)
C("item", "handover", "give Ald my knife", forbid=("xfer_to:*",), clar=None, note="no knife is carried: nothing changes hands")
C("item", "handover", "give Ald 2 copper", need=(f"xfer_to:{ALD}",))
C("item", "handover", "give Ald a silver", forbid=("xfer_to:*",), clar=None, note="the purse holds no silver")
C("item", "show", "show Ald my phone", need=(f"target:{ALD}",), forbid=("xfer_to:*",), clar=None)
C("item", "look", "look at my phone", need=("verb:look",), forbid=("xfer_to:*",))
C("item", "keep", "I put the phone in my pocket", forbid=("xfer_to:*",), clar=None)
C("item", "keep", "throw the phone at Ald", forbid=("xfer_to:*",), clar=None, note="'at' is aim, not a hand-over")

# ---------- multi: several actions in one line (new, P0-2) ----------
C("multi", "compound", "go to the market and then the graveyard", need=(f"move:{MK}",), forbid=(f"move:{GRAVE}",), clar=None)
C("multi", "compound", "give Ald 2 copper, then give the widow 1 copper", need=(f"xfer_to:{ALD}",), forbid=(f"xfer_to:{MEL}",), clar=None)
C("multi", "compound", "I nod to Ald and leave for the market", need=(f"target:{ALD}",), forbid=("move:*",), clar=None,
  note="one deed per beat (scene craft, phase 50): the nod is done and the journey is named as not yet done, never told as done")
C("multi", "compound", "say goodbye to the widow and head to the north gate", need=(f"target:{MEL}",), forbid=(f"move:{MK}",), clar=None)
C("multi", "compound", "toss Ald the phone and tell him to keep it safe", need=(f"xfer_to:{ALD}", f"item:{PHONE}"))

# ---------- ooc (new, P0-2) ----------
C("ooc", "aside", "((brb, phone))", need=("clarify",), clar=True)
C("ooc", "aside", "[ooc] what is my goal?", need=("clarify",), clar=True)
C("ooc", "aside", "// remember to buy rope", need=("clarify",), clar=True, forbid=("command",))
C("ooc", "command", "/standing", need=("command",), clar=True)
C("ooc", "command", "/recap", need=("command",), clar=True)
C("ooc", "mixed", "I wave at Ald (ooc: is he the innkeeper?)", forbid=("move:*", "xfer_to:*"), clar=None)


# ---------- the runner ----------
_NOISE = {"roll", "time_pass", "progress", "advance", "tick"}


def tags(g, r, s0: int) -> set:
    """What the turn committed, as tags (module docstring)."""
    t = set()
    if r.kind == "clarify":
        t.add("clarify")
    if r.kind == "command":
        t.add("command")
    if r.kind != "turn":
        return t
    m = g.store.recent_scenes(1)[-1]["meta"]
    it = m.get("intent") or {}
    t.add("verb:" + str(it.get("verb")))
    for x in it.get("targets") or []:
        t.add("target:" + x)
    for a in (m.get("interpretation") or {}).get("addressees") or []:
        if isinstance(a, dict) and a.get("id"):
            t.add("target:" + a["id"])
    for e in g.store.events():
        if e["seq"] <= s0:
            continue
        p = e.get("payload") or {}
        if e["kind"] == "move" and p.get("who", g.pc) == g.pc:
            t.add("move:" + str(p.get("to")))
        if e["kind"] == "transfer":
            if p.get("from") == g.pc:
                t.add("xfer_to:" + str(p.get("to")))
            elif p.get("to") == g.pc:
                t.add("xfer_from:" + str(p.get("from")))
            for i in re.findall(r"ITM-\d+", json.dumps(p)):
                t.add("item:" + i)
        if e["kind"] not in _NOISE:
            for q in e.get("participants") or []:
                if q.get("id", "").startswith("NPC-"):
                    t.add("target:" + q["id"])
        t.add("ev:" + e["kind"])
    return t


def _has(t: set, x: str) -> bool:
    return any(y.startswith(x[:-1]) for y in t) if x.endswith("*") else x in t


def verdict(case: Case, kind: str, t: set) -> str:
    """'correct' or the kind of miss: wrong referent, wrong action, needless / missed clarification."""
    clar = kind in ("clarify", "command")
    if case.clar is True and not clar:
        return "missed clarification"
    if case.clar is False and kind == "clarify":
        return "needless clarification"
    if case.clar is False and kind == "command":
        return "wrong action"
    if clar and case.clar is True:
        return "correct" if all(_has(t, x) for x in case.need) and not any(_has(t, x) for x in case.forbid) else "wrong action"
    if clar:                                              # clar None: a question is always an acceptable answer
        return "correct"
    bad = [x for x in case.forbid if _has(t, x)]
    miss = [x for x in case.need if not _has(t, x)]
    ref = {"target", "xfer_to", "xfer_from", "item"}
    if any(x.split(":")[0] in ref for x in bad + miss):
        return "wrong referent"
    if bad or miss:
        return "wrong action"
    return "correct"


def _person(g, given: str, pron: str, role: str) -> str:
    from runtime import peoples as PEOP
    st = g.state
    loc = st["entities"][g.pc]["loc"]
    n = 1 + max(int(k.split("-")[1]) for k in st["entities"] if k.startswith("NPC-"))
    e = {"id": f"NPC-{n:06d}", "type": "npc", "name": f"{given} Test", "short": given, "pronoun": pron, "tier": "extra", "role": role,
         "loc": loc, "home_loc": loc, "status": "alive", "hp": 4, "hp_max": 4, "routine": {"day": loc, "night": loc},
         "inventory": {}, "born_day": st["clock"] // 1440 - 30 * 360, "parents": []}
    w = PEOP._W(g, st, g.store.last_turn() + 1, raw=False)
    w.add("create_entity", {"entity": e}, summary=f"{e['name']} is here", vis="local", loc=loc)
    PEOP._commit(g, w, "", None)
    return e["id"]


def run(case: Case, reader=None, before_line=None, after_line=None) -> dict:
    """Play one case in a fresh example world; the outcome, its tags and its verdict. `reader`: the model reader the game
    uses (interpret.AssistedReader); None is the rule reader alone, as in offline play. `before_line(g)` and
    `after_line(g, request_id)` bracket the case's own line (the model benchmark reads what that line asked and cost)."""
    from runtime import llm, narration as N, turn
    from runtime.tests.test_p01_narration import BRIEF, NOW
    g = turn.Game.create(":memory:", BRIEF, SEED, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.interpreter = reader
    ids = {f"@{p[0]}": _person(g, *p) for p in case.people}
    sub = lambda xs: tuple(re.sub(r"@\w+", lambda m: ids.get(m.group(0), m.group(0)), x) for x in xs)  # noqa: E731
    for s in case.setup:
        g.play(s)
    s0 = g.store.head()[0]
    if before_line is not None:
        before_line(g)
    r = g.play(case.line, request_id="case-line")
    if after_line is not None:
        after_line(g, "case-line")
    t = tags(g, r, s0)
    c2 = Case(case.cat, case.form, case.line, sub(case.need), sub(case.forbid), case.clar, case.setup, case.people)
    return {"cat": case.cat, "form": case.form, "line": case.line, "setup": list(case.setup), "kind": r.kind,
            "tags": sorted(t), "verdict": verdict(c2, r.kind, t), "text": r.text[:160].replace("\n", " / ")}


def report(results: list[dict]) -> dict:
    """Accuracy by category: {cat: (correct, total)}."""
    out = {c: [0, 0] for c in CATEGORIES}
    for r in results:
        out[r["cat"]][1] += 1
        out[r["cat"]][0] += r["verdict"] == "correct"
    return {c: tuple(v) for c, v in out.items()}
