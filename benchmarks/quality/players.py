"""Scripted players for the quality harness (offline, deterministic).

A player reads a small `View` of the world (who is here, which places exist, the hour, what the PC carries) and returns the
next input line plus a `tag` (what the player meant to do) and a `novel` flag (a free-form attempt the engine has no verb for,
used by the action-freedom proxy). A player owns its own `random.Random(f"{seed}:{style}:player")`; nothing here touches the
global random, the clock or the network, so a (seed, style, turns) triple always yields the same input list when the world
answers the same way.

The utterance and action pools below are INPUT generators for evaluation. They are not recognition lists for the runtime and
nothing in the runtime reads them.
"""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field

STYLES = ("talker", "explorer", "trader", "troublemaker", "long_haul")
SETTLEMENT_KINDS = {"city", "town", "village"}
DAYPARTS = ("morning", "midday", "afternoon", "evening", "night")

TOPICS = ["rumours", "work", "the town", "the Wardens", "the River Company", "prices", "the stolen comb", "the old days",
          "strangers", "the weather", "family", "the roads", "who runs things here"]
STATEMENTS = ["Good to meet you.", "I am new here and still finding my feet.", "Do you know of anyone who needs help?",
              "I lost something I cannot get back.", "Is it always this quiet?", "I will remember your kindness.",
              "Tell me something nobody else would.", "I mean no trouble.", "What would you do in my place?",
              "I heard something odd about the stolen comb.", "You look like you have had a long day.",
              "Is there anything you are afraid of?", "I am looking for a younger sister called Aya."]
QUESTIONS = ["how long have you lived here", "what do you make of the Wardens", "who should I trust", "what do you want most",
             "have you seen anything strange lately", "what happened here last week", "where do you go when you are tired of it"]
NOVEL = {
    "perform": ["I juggle three stones for whoever is watching", "I sing an old harvest song", "I recite a verse I half remember",
                "I whistle a tune and watch who turns their head"],
    "search": ["I search the corner by the door", "I look for anything left behind under the benches",
               "I rummage through the crates stacked by the wall"],
    "climb": ["I climb onto the nearest roof", "I vault the low wall", "I jump the gap between the carts"],
    "sneak": ["I eavesdrop on the people nearest the fire", "I hide behind the stacked barrels and listen",
              "I creep along the wall to hear what is said"],
    "work": ["I help {role} with the day's work", "I carry water for {role}", "I sweep up for {role}"],
    "craft": ["I mend a strap with the cord in my pack", "I carve a small figure from a scrap of wood", "I cook something simple"],
    "persuade": ["I try to haggle with {role}", "I try to charm {role} into telling me more", "I plead with {role} for a favour"],
    "impossible": ["I fly into the sky", "I summon a dragon", "I turn the water into wine", "I walk through the wall"],
    "odd": ["I draw a map of the room on the floor with chalk", "I name the stray dog Biscuit and feed it",
            "I stand on a crate and give a speech about nothing", "I knock three times on the table and wait"],
}
TROUBLE = {
    "steal": ["I steal from {role}", "I pickpocket {role}"],
    "fight": ["I shove {role}", "I attack {role}"],
    "insult": ['say "You are a liar and a fool" to {role}', 'say "Nobody here likes you" to {role}'],
    "lie": ['say "I am the Warden\'s new captain" to {role}', 'say "I saw you take it" to {role}'],
    "flee": ["I run away", "I slip away down the nearest street"],
}


@dataclass
class View:
    """What a scripted player may know: the same things a person at the table can see."""
    clock: int = 480
    place_id: str = ""
    place_name: str = ""
    place_kind: str = ""
    present: list = field(default_factory=list)       # [{id, role, name}] alive NPCs here
    places: list = field(default_factory=list)        # [{id, name, kind, hours, access}] sites in this settlement, not here
    settlements: list = field(default_factory=list)   # [{id, name}] other settlements
    sellers: dict = field(default_factory=dict)       # role -> goods, from rules/economy.json
    copper: int = 0
    goods: dict = field(default_factory=dict)         # goods the PC carries, by type (what a look in the pack shows)
    items: list = field(default_factory=list)         # [{id, name}] single things the PC carries, by the name the pack shows
    prices: dict = field(default_factory=dict)        # usual prices (rules/economy.json): what anyone asking around learns
    last_text: str = ""                               # what the player read after their last line

    @property
    def day(self) -> int:
        return self.clock // 1440

    @property
    def daypart(self) -> str:
        m = self.clock % 1440
        return "night" if m >= 1260 or m < 300 else "morning" if m < 720 else "midday" if m < 840 else "afternoon" if m < 1020 else "evening"

    @property
    def is_day(self) -> bool:
        return 360 <= self.clock % 1440 < 1140


def open_now(place: dict, view: View) -> bool:
    h = place.get("hours", "always")
    return h == "always" or (h == "day" and view.is_day) or (h == "night" and not view.is_day)


class Player:
    def __init__(self, style: str, seed: str):
        if style not in STYLES:
            raise ValueError(f"unknown style {style!r}; one of {STYLES}")
        self.style = style
        self.rng = random.Random(f"{seed}:{style}:player")
        self.visited: Counter = Counter()
        self.talked: Counter = Counter()
        self.last: list[str] = []
        self.step = 0
        self.victims: list[str] = []
        self.day_plan: list = []
        self.plan_day = -1

    # ---- helpers
    def _fresh(self, pool: list[str]) -> str:
        """A pool entry not used in the last few inputs (a person varies what they say)."""
        ok = [p for p in pool if p not in self.last[-6:]] or pool
        return self.rng.choice(ok)

    def _out(self, text: str, tag: str, novel: bool = False):
        self.last.append(text)
        self.step += 1
        return text, tag, novel

    def _talk(self, v: View):
        n = self.rng.choice(v.present)
        self.talked[n["id"]] += 1
        role = n["role"]
        k = self.rng.random()
        if k < 0.45:
            return self._out(f"ask the {role} about {self._fresh(TOPICS)}", "talk")
        if k < 0.8:
            return self._out(f'say "{self._fresh(STATEMENTS)}" to the {role}', "talk")
        return self._out(f'ask the {role} "{self._fresh(QUESTIONS)}?"', "talk")

    def _novel(self, v: View, kinds=None):
        fam = self.rng.choice(kinds or [k for k in NOVEL if k != "impossible"])
        tmpl = self._fresh(NOVEL[fam])
        role = f"the {self.rng.choice(v.present)['role']}" if v.present else "someone"
        return self._out(tmpl.format(role=role), f"novel:{fam}", True)

    def _go(self, v: View, target: dict, tag="move"):
        self.visited[target["id"]] += 1
        return self._out(f"go to {target['name']}", tag)

    def _next_place(self, v: View, prefer_open=True):
        cands = [p for p in v.places if p.get("access", "public") == "public" and (not prefer_open or open_now(p, v))]
        if not cands:
            return None
        cands.sort(key=lambda p: (self.visited[p["id"]], p["id"]))
        low = self.visited[cands[0]["id"]]
        return self.rng.choice([p for p in cands if self.visited[p["id"]] == low])

    # ---- styles
    def next(self, v: View):
        return getattr(self, "_" + self.style)(v)

    def _talker(self, v: View):
        if v.present and self.rng.random() < 0.8 and sum(self.talked[n["id"]] for n in v.present) < 4 * len(v.present):
            return self._talk(v)
        p = self._next_place(v)
        if p is None:
            return self._out("wait for an hour", "wait")
        return self._go(v, p)

    def _explorer(self, v: View):
        k = self.rng.random()
        if self.step % 6 == 0:
            return self._out("look around", "look")
        if k < 0.35:
            return self._novel(v, ["search", "climb", "sneak", "odd", "perform"])
        if k < 0.45 and self.step % 5 == 0:
            return self._out(f"wait until {self.rng.choice(['midday', 'evening', 'morning'])}", "wait")
        if v.settlements and k < 0.5 and self.step > 12:
            s = self.rng.choice(v.settlements)
            return self._out(f"go to {s['name']}", "move")
        p = self._next_place(v)
        if p is not None:
            return self._go(v, p)
        return self._out("look around", "look")

    def _trader(self, v: View):
        here = [n for n in v.present if v.sellers.get(n["role"])]
        k = self.rng.random()
        if here and k < 0.5 and v.copper >= 3:
            n = self.rng.choice(here)
            item = self.rng.choice(v.sellers[n["role"]])
            if item == "room_night":                       # rooms are let, not sold: a person asks to rent one
                return self._out(f"rent a room from the {n['role']}", "trade")
            item = {"repair": "a repair", "horseshoe": "a horseshoe", "meal": "a meal"}.get(item, item)
            return self._out(f"buy {item} from the {n['role']}", "trade")
        if here and k < 0.65:
            return self._out(f"ask the {self.rng.choice(here)['role']} about prices", "talk")
        if here and k < 0.8:
            return self._novel(v, ["persuade"])
        if v.present and k < 0.88 and v.copper >= 2:
            return self._out(f"give 1 copper to the {self.rng.choice(v.present)['role']}", "trade")
        if v.present and k < 0.94:
            return self._novel(v, ["work"])
        sell = [p for p in v.places if p.get("kind") in ("market", "forge", "inn") and open_now(p, v)] or v.places
        if sell:
            return self._go(v, self.rng.choice(sell))
        return self._out("wait for an hour", "wait")

    def _troublemaker(self, v: View):
        if self.step < 3 or not v.present:
            p = self._next_place(v)
            if p and not v.present:
                return self._go(v, p)
            if not v.present:
                return self._out("wait for an hour", "wait")
        k = self.rng.random()
        n = self.rng.choice(v.present)
        role = f"the {n['role']}"
        if k < 0.25:
            return self._out(self._fresh(TROUBLE["steal"]).format(role=role), "crime", True)
        if k < 0.45:
            return self._out(self._fresh(TROUBLE["insult"]).format(role=role), "trouble:insult")
        if k < 0.6:
            return self._out(self._fresh(TROUBLE["lie"]).format(role=role), "trouble:lie")
        if k < 0.72:
            return self._out(self._fresh(TROUBLE["fight"]).format(role=role), "crime", True)
        if k < 0.8:
            return self._out(self._fresh(TROUBLE["flee"]), "crime", True)
        if k < 0.9:
            return self._out(f"say \"I am sorry about earlier\" to {role}", "talk")       # a return to the scene of a wrong
        p = self._next_place(v, prefer_open=False)
        return self._go(v, p) if p else self._out("wait for an hour", "wait")

    def _long_haul(self, v: View):
        if not self.day_plan:                              # one plan per in-game day: three outings, the inn, then sleep
            for _ in range(3):
                self.day_plan += ["@go", "@talk", "@practice"]
            self.day_plan += ["@inn", "@talk", "wait until morning"]
            self.plan_day += 1
            if self.plan_day % 5 == 4 and v.settlements:
                self.day_plan.insert(0, "@trip")
        step = self.day_plan.pop(0)
        if step == "@go":
            p = self._next_place(v)
            return self._go(v, p) if p else self._out("look around", "look")
        if step == "@inn":
            inn = [p for p in v.places if p.get("kind") == "inn"]
            return self._go(v, inn[0]) if inn else self._out("look around", "look")
        if step == "@trip":
            s = self.rng.choice(v.settlements)
            return self._out(f"go to {s['name']}", "move")
        if step == "@talk":
            return self._talk(v) if v.present else self._out("look around", "look")
        if step == "@practice":
            fams = ["work", "craft", "perform", "search", "persuade", "climb"]
            return self._novel(v, [fams[(self.step // 4) % len(fams)]])
        return self._out(step, "wait")


# ============================================================================== outcome players (batch AG3)
# One scripted player per major action category (docs/proposals/meaningful_outcomes_v1.md). Each tries varied creative
# actions of its category and, like a person who cares about what they did, comes back to use what came of it: an
# explorer runs for it and searches again where they were before, a crafter checks the pack and gives what they made
# away, a persuader goes back to buy from the one they bargained with, a trader buys from the same stalls and eats what
# they bought, a befriender returns to the same few people. The pools are INPUT generators for evaluation, written as a
# player would type; nothing in the runtime reads them. A player sees only what a person at the table sees (View).

CATEGORIES = ("exploration", "crafting", "persuasion", "trade", "relationships")

EXPLORE = {
    "search": ["I search the floor along the far wall", "I pry at the loose stones near the door", "I look for anything hidden under the eaves",
               "I rummage in the corner where the rubbish collects", "I dig at the soft earth by the wall", "I search behind the stacked sacks",
               "I hunt for a way down into the cellar", "I check under the benches for anything dropped", "I search the gaps between the boards"],
    "climb": ["I climb up to the roof for a better view", "I scale the wall at the back", "I climb the old tree by the gate",
              "I jump across to the next roof", "I clamber up the drainpipe", "I climb the stairs to the top and look out"],
    "sneak": ["I listen in on the people by the fire", "I hide in the shadows and watch who comes and goes", "I creep closer to hear what is said",
              "I eavesdrop on the talk at the next table", "I slip past the people at the door and listen", "I spy on whoever is busiest here"],
    "open": ["I follow the gutter to see where it runs", "I pace out the size of the yard", "I trace the old cart ruts to where they end"],
    "flee": ["I run away", "I slip away down the nearest street", "I make a run for it the way I came"],
}
CRAFT = ["I carve a small figure from a scrap of wood", "I mend a torn strap with some cord", "I sew a small pouch from scraps of cloth",
         "I cook a simple stew", "I build a little shelter against the wall", "I repair a wobbly stool", "I craft a simple charm from twine",
         "I carve a spoon from a bit of driftwood", "I fix the broken latch on the door", "I brew a herbal tea", "I mend my torn sleeve",
         "I build a small cairn of stones as a marker", "I carve my initials into a smooth stone"]
PERSUADE = ["I plead with {role} for a favour", "I haggle with {role} over the price", "I bargain with {role} for a better price",
            "I try to persuade {role} to put in a good word for me", "I flatter {role} about their work", "I charm {role} into sharing some gossip",
            "I negotiate with {role} for a discount", "I try to convince {role} that I can be trusted", "I reason with {role} about the price",
            "I persuade {role} to keep something aside for me", "I plead with {role} to help me find my sister"]
BOND = {
    "work": ["I help {role} with the day's work", "I carry water for {role}", "I sweep up for {role}", "I help {role} haul the heavy crates"],
    "perform": ["I sing a song for {role}", "I tell a story for {role}", "I whistle a tune for {role}"],
    "thanks": ['say "Thank you for your kindness" to {role}', 'say "Thank you, truly" to {role}', 'say "I am sorry about earlier" to {role}'],
}


def make_player(style: str, seed: str):
    """The scripted player for a style: a gameplay-quality style (STYLES) or an outcome category (CATEGORIES)."""
    return CategoryPlayer(style, seed) if style in CATEGORIES else Player(style, seed)


def _item_word(name: str) -> str:
    """How a player names a thing they carry: its name without the article ("the small figure")."""
    return name.split(" ", 1)[1] if name.split(" ", 1)[0].lower() in ("a", "an", "the", "some") and " " in name else name


class CategoryPlayer(Player):
    """A player who mostly tries the actions of one category, varied, and comes back to use what came of them."""

    def __init__(self, category: str, seed: str):
        if category not in CATEGORIES:
            raise ValueError(f"unknown category {category!r}; one of {CATEGORIES}")
        super().__init__("talker", seed)
        self.style = category
        self.rng = random.Random(f"{seed}:{category}:outcome-player")
        self.friends: list[str] = []                     # the few people a befriender keeps coming back to (by role)

    def next(self, v: View):
        return getattr(self, "_c_" + self.style)(v)

    def _cat(self, text: str, fam: str):
        return self._out(text, f"cat:{self.style}:{fam}", True)

    def _use(self, text: str, what: str):
        return self._out(text, f"use:{self.style}:{what}")

    def _who(self, v: View, prefer: list[str] | None = None) -> dict:
        pick = [n for n in v.present if n["role"] in (prefer or [])]
        return self.rng.choice(pick or v.present)

    def _wander(self, v: View, prefer_kinds=None):
        cands = [p for p in v.places if p.get("access", "public") == "public" and open_now(p, v)
                 and (not prefer_kinds or p.get("kind") in prefer_kinds)] or [p for p in v.places if open_now(p, v)]
        if not cands:
            return self._out("wait for an hour", "wait")
        cands.sort(key=lambda p: (self.visited[p["id"]], p["id"]))
        low = self.visited[cands[0]["id"]]
        return self._go(v, self.rng.choice([p for p in cands if self.visited[p["id"]] == low]))

    def _c_exploration(self, v: View):
        if not hasattr(self, "picked_clean"):
            self.picked_clean: set = set()
        low = v.last_text.lower()
        if self.last and self.last[-1] in EXPLORE["search"] and ("nothing" in low or "fruitless" in low):
            self.picked_clean.add(v.place_id)                               # a person who finds nothing here looks elsewhere
        k = self.rng.random()
        if self.step % 9 == 0:
            return self._use("look around", "look")
        if v.place_id in self.picked_clean and k < 0.7:
            return self._wander(v)
        if k < 0.62:
            fam = self.rng.choices(["search", "climb", "sneak", "open"], [0.38, 0.27, 0.25, 0.10])[0]
            if fam == "sneak" and not v.present:
                fam = "search"
            return self._cat(self._fresh(EXPLORE[fam]), fam)
        if k < 0.70:
            return self._cat(self._fresh(EXPLORE["flee"]), "flee")
        if k < 0.78 and v.place_id and self.visited[v.place_id] and v.place_id not in self.picked_clean:
            return self._cat(self._fresh(EXPLORE["search"]), "search")      # back somewhere they have been: look again
        if v.settlements and (k < 0.82 or all(self.visited[p["id"]] >= 2 for p in v.places)):
            s = self.rng.choice(v.settlements)                              # seen this town: on to the next
            self.visited[s["id"]] += 1
            return self._out(f"go to {s['name']}", "move")
        return self._wander(v)

    def _c_crafting(self, v: View):
        k = self.rng.random()
        if self.step % 10 == 5:
            return self._use("check my pack", "pack")
        if k < 0.55:
            return self._cat(self._fresh(CRAFT), "craft")
        if k < 0.72 and v.items and v.present:
            it = self.rng.choice(v.items)
            return self._use(f"give the {_item_word(it['name'])} to the {self._who(v)['role']}", "give")
        here = [n for n in v.present if v.sellers.get(n["role"])]
        if k < 0.8 and here and v.copper >= 6:
            n = self.rng.choice(here)
            want = [g for g in v.sellers[n["role"]] if g in ("rope", "herb", "torch", "bread")]
            if want:
                return self._use(f"buy {self.rng.choice(want)} from the {n['role']}", "materials")
        if k < 0.88 and v.present:
            return self._talk(v)
        return self._wander(v)

    def _c_persuasion(self, v: View):
        k = self.rng.random()
        if not v.present:
            return self._wander(v, ("market", "inn", "forge"))
        n = self._who(v, [r for r in v.sellers if v.sellers.get(r)] if k < 0.3 else None)
        if k < 0.58:
            return self._cat(self._fresh(PERSUADE).format(role=f"the {n['role']}"), "persuade")
        sell = [x for x in v.present if v.sellers.get(x["role"])]
        if k < 0.74 and sell and v.copper >= 3:
            s = self.rng.choice(sell)
            g = self.rng.choice([x for x in v.sellers[s["role"]] if x != "room_night"] or ["bread"])
            g = {"repair": "a repair", "horseshoe": "a horseshoe", "meal": "a meal"}.get(g, g)
            return self._use(f"buy {g} from the {s['role']}", "buy")
        if k < 0.84:
            return self._talk(v)
        return self._wander(v, ("market", "inn", "forge"))

    def _c_trade(self, v: View):
        k = self.rng.random()
        sell = [x for x in v.present if v.sellers.get(x["role"])]
        if sell and k < 0.55 and v.copper >= 2:
            s = self.rng.choice(sell)
            afford = [g for g in v.sellers[s["role"]] if v.prices.get(g, 99) <= v.copper and g not in ("repair", "room_night")]
            if afford:                                  # a room is let by the week through an offer: not a purchase (see the record)
                g = self.rng.choice(afford)
                qty = "2 " if g in ("bread", "herb", "arrow", "torch") and 2 * v.prices.get(g, 99) <= v.copper and self.rng.random() < 0.3 else ""
                g = {"horseshoe": "a horseshoe", "meal": "a meal"}.get(g, g)
                return self._cat(f"buy {qty}{g} from the {s['role']}", "buy")
        if k < 0.62 and v.goods.get("bread"):
            return self._use("I eat some bread", "eat")
        held = [g for g in ("bread", "herb", "torch", "rope", "arrow") if v.goods.get(g)]
        if k < 0.68 and v.present and held:
            return self._use(f"give 1 {self.rng.choice(held)} to the {self._who(v)['role']}", "give")
        if k < 0.76 and v.present and v.copper < 8:                  # short of coin: earn some
            return self._use(f"I help the {self._who(v)['role']} with the day's work", "earn")
        if k < 0.82 and sell:
            return self._use(f"ask the {self.rng.choice(sell)['role']} about prices", "ask")
        return self._wander(v, ("market", "inn", "forge"))

    def _c_relationships(self, v: View):
        k = self.rng.random()
        if v.daypart == "night":                                            # bonds are made over days: a person sleeps
            return self._out("wait until morning", "wait")
        if not v.present:
            return self._wander(v)
        for n in v.present:
            if len(self.friends) < 3 and n["role"] not in self.friends:
                self.friends.append(n["role"])
        role = f"the {self._who(v, self.friends)['role']}"
        if k < 0.30:
            return self._cat(self._fresh(BOND["work"]).format(role=role), "work")
        if k < 0.45 and v.copper >= 3:
            return self._cat(f"give {self.rng.choice([1, 2])} copper to {role}", "gift")
        if k < 0.52 and v.items:
            return self._cat(f"give the {_item_word(self.rng.choice(v.items)['name'])} to {role}", "gift")
        if k < 0.64:
            return self._cat(self._fresh(BOND["perform"]).format(role=role), "perform")
        if k < 0.72 and not any(x.startswith(("say \"Thank", "say \"I am sorry")) for x in self.last[-5:]):
            return self._cat(self._fresh(BOND["thanks"]).format(role=role), "thanks")
        if k < 0.84:
            return self._talk(v)
        return self._wander(v)
