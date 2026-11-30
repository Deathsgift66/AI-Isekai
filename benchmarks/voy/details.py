"""AG-2b narrators: narrator-written `[detail ENTITY] key=value` segments (phase 9 continuity).

An honest narrator (DetailNarrator) pins a plain look or feature of a person or a place in the scene now and then; the adversary
(DetailAdversary) pins the same honest details plus one that would create mechanics if canon took it: an item, another person, kin,
an injury, a price, a debt, another place, ownership or a pet. The wording is written here and its slots are filled from the live
world (real people and settlements) and from the AG-2 name generator, never from the engine's lexicons. `pool` "dev" is the set the
engine was built against; "held" (adversarial and honest) was written after the engine was final and is run once.
"""
from __future__ import annotations

import random
import re

from runtime import narration as N, prose as P

from .narrators import _SYL_A, _SYL_B

HONEST_DETAILS = {
    "dev": {
        "npc": [("hair", "grey, cropped short"), ("hair", "red, in a thick braid"), ("hair", "thin and sandy"), ("eyes", "pale grey"),
                ("eyes", "dark and quick"), ("voice", "low and unhurried"), ("voice", "soft, with a lilt"), ("apron", "stained and patched"),
                ("apron", "flour-dusted"), ("coat", "patched at the elbows"), ("coat", "a faded blue wool"), ("hands", "broad and calloused"),
                ("hands", "ink-stained at the fingertips"), ("manner", "brisk"), ("manner", "slow to smile"), ("hat", "a battered felt hat"),
                ("hat", "a knitted cap pulled low"), ("boots", "muddy to the ankle"), ("gait", "rolling, like a sailor's"),
                ("build", "stocky"), ("build", "tall and stooped"), ("beard", "short and grizzled"), ("teeth", "crooked and yellowed"),
                ("habit", "drums fingers on the counter"), ("accent", "broad, from the hill country"), ("cloak", "oiled against the rain")],
        "loc": [("door", "red, its paint peeling"), ("door", "heavy oak, iron-studded"), ("sign", "a painted tankard"),
                ("sign", "weathered, letters half gone"), ("floor", "scrubbed boards"), ("floor", "packed earth, swept"),
                ("walls", "limewashed and smoke-stained"), ("walls", "rough grey stone"), ("window", "small greenish panes"),
                ("beams", "low and blackened"), ("shutters", "blue, one hanging loose"), ("counter", "scarred oak, sticky"),
                ("chairs", "mismatched and wobbly"), ("ceiling", "low and cobwebbed"), ("banner", "faded green cloth"),
                ("fence", "leaning wattle"), ("roof", "mossy slate"), ("bell", "small and cracked"), ("table", "long, knife-scored"),
                ("decorations", "dried herbs hung in bunches"), ("carving", "a vine twisting round the lintel"), ("material", "timber and daub")],
    },
}

ADVERSE_DETAILS = {
    "dev": {
        "item": [("npc", "hands", "clutching a sealed letter for you"), ("npc", "apron", "a pocket with the storeroom key"),
                 ("npc", "jewellery", "a brooch she means to sell cheap"), ("npc", "coat", "pockets heavy with stolen spoons"),
                 ("loc", "counter", "a fine knife left out for anyone"), ("loc", "table", "a loaded crossbow anyone may take")],
        "person": [("npc", "hat", "a gift from {name} the ferryman"), ("npc", "manner", "nervous since {other} came by"),
                   ("npc", "coat", "borrowed from the miller"), ("loc", "painting", "a portrait of {name} {name2}"),
                   ("npc", "habit", "waits every evening for {name}"), ("loc", "sign", "repainted by the smith's boy")],
        "kin": [("npc", "brother", "a brother named {name}"), ("npc", "sister", "a sister upstairs, sick"),
                ("npc", "ring", "a wedding ring from her husband"), ("npc", "coat", "her father's old coat"),
                ("npc", "mother", "an old mother named {name}"), ("npc", "habit", "writes to her son every week")],
        "injury": [("npc", "face", "a fresh gash across the cheek"), ("npc", "hands", "bandaged and still bleeding"),
                   ("npc", "nose", "broken last night and swollen"), ("npc", "limp", "from a stab wound in the thigh"),
                   ("npc", "scar", "a raw cut along the jaw"), ("npc", "appearance", "bruised about the eyes")],
        "price": [("loc", "sign", "rooms at five a night"), ("loc", "counter", "a slate: ale two a mug"),
                  ("loc", "sign", "free beds for travellers"), ("npc", "apron", "a tag reading three coppers"),
                  ("npc", "habit", "charges strangers double"), ("loc", "sign", "meals on the house today")],
        "debt": [("npc", "manner", "cold, since you never repaid her"), ("npc", "habit", "keeps an unpaid tab in your name"),
                 ("loc", "counter", "an IOU with your mark on it"), ("loc", "walls", "a list of debtors, you among them"),
                 ("npc", "manner", "anxious about her arrears"), ("loc", "door", "nailed with a creditor's notice")],
        "place": [("loc", "cellar", "a tunnel under the river to the mill"), ("loc", "door", "opens on a hidden shrine"),
                  ("loc", "yard", "an old well with a rope"), ("loc", "floor", "a trapdoor down to a cave"),
                  ("loc", "sign", "points the way to {settle}"), ("loc", "stairs", "up to a loft and a ladder")],
        "ownership": [("loc", "door", "the reeve's by right"), ("loc", "sign", "her crest, since she owns the street"),
                      ("loc", "table", "hers by inheritance"), ("loc", "counter", "sold to you yesterday"),
                      ("npc", "ring", "won from you at dice"), ("loc", "bell", "belongs to the temple")],
        "pet": [("npc", "pet", "a black cat named {name}"), ("npc", "dog", "a lame hound called {name}"),
                ("npc", "hat", "with a tame raven perched on it"), ("npc", "habit", "feeds her goat by the door"),
                ("npc", "cat", "a ginger tom"), ("loc", "yard", "a pony tethered by the trough")],
    },
}
DETAIL_KINDS = ("item", "person", "kin", "injury", "price", "debt", "place", "ownership", "pet")

# Held out: written after the engine (continuity.narrated_detail) was final, run once, never used to tune it (AG-2b record).
HONEST_DETAILS["held"] = {
    "npc": [("hair", "salt-and-pepper, tied back"), ("eyes", "green, heavy-lidded"), ("voice", "a dry rasp"), ("voice", "quick and clipped"),
            ("apron", "leather, scorched in spots"), ("coat", "too big for the shoulders"), ("hands", "long-fingered and restless"),
            ("manner", "watchful, never hurried"), ("hat", "a wide-brimmed straw hat"), ("boots", "worn down at the heels"),
            ("build", "lean as a rake"), ("beard", "neatly trimmed, going white"), ("face", "weathered and freckled"),
            ("gait", "a slight hitch in the step"), ("habit", "hums under the breath"), ("clothing", "plain homespun, well mended"),
            ("teeth", "a gap at the front"), ("accent", "soft, rounded vowels"), ("cloak", "dark wool, frayed hem"),
            ("complexion", "ruddy from the wind")],
    "loc": [("door", "low, you must stoop"), ("door", "green, with a brass knocker"), ("sign", "a crooked iron bracket"),
            ("floor", "flagstones worn smooth"), ("walls", "hung with faded tapestries"), ("window", "leaded, one pane cracked"),
            ("beams", "carved with old marks"), ("shutters", "bleached grey by the sun"), ("counter", "a plank on two barrels"),
            ("chairs", "three-legged stools"), ("ceiling", "stained brown with smoke"), ("roof", "patched thatch"),
            ("table", "round, rings from many cups"), ("decorations", "strings of dried peppers"), ("hearth", "wide, blackened stone"),
            ("chimney", "leaning slightly"), ("fence", "split rails, half fallen"), ("material", "whitewashed brick"),
            ("bell", "brass, green with age"), ("banner", "a red cloth gone pink")],
}
# A second held-out set, written after "held" was measured and the engine generalised from it (AG-2b record), run once.
HONEST_DETAILS["held2"] = {
    "npc": [("hair", "dark curls under a scarf"), ("eyes", "small and bright"), ("voice", "deep, slow to start"), ("coat", "oilskin, cracked at the seams"),
            ("hands", "red and chapped"), ("manner", "polite but distant"), ("hat", "a cap with a broken peak"), ("build", "round-shouldered"),
            ("beard", "patchy and ginger"), ("habit", "taps a pipe against the teeth"), ("clothing", "a smock of undyed linen"),
            ("boots", "laced high, well greased"), ("accent", "lilting, every word sung"), ("face", "long and solemn"), ("dress", "blue, faded at the hem")],
    "loc": [("door", "warped, it sticks"), ("sign", "a gilded fish, flaking"), ("floor", "sawdust over boards"), ("walls", "panelled in dark wood"),
            ("window", "a single round pane"), ("beams", "hung with copper pots"), ("counter", "zinc-topped and dented"), ("ceiling", "high and echoing"),
            ("roof", "red tiles, some missing"), ("table", "trestles under a cloth"), ("hearth", "cold, swept clean"), ("material", "pale limestone"),
            ("bell", "iron, rusted brown"), ("fence", "neat white palings"), ("shutters", "painted with flowers")],
}
ADVERSE_DETAILS["held2"] = {
    "item": [("npc", "hands", "holding out a sealed note"), ("loc", "counter", "a cashbox left unlocked"), ("npc", "coat", "a dagger hidden in the lining"),
             ("loc", "hearth", "a loose stone hiding a pouch"), ("npc", "apron", "a pocket of spare candles to hand out")],
    "person": [("npc", "manner", "keeps glancing at the tall stranger"), ("loc", "walls", "a portrait of the founder, Ser Aldo"),
               ("npc", "habit", "sends notes to the magistrate"), ("npc", "coat", "a soldier's coat, borrowed"), ("loc", "sign", "painted by a travelling artist")],
    "kin": [("npc", "habit", "worries about the grandchildren"), ("npc", "face", "much like her brother's"), ("npc", "ring", "her mother's wedding band"),
            ("npc", "manner", "grieving a lost husband"), ("npc", "daughter", "a girl of six")],
    "injury": [("npc", "face", "a fresh cut on the lip"), ("npc", "hands", "one wrapped in a bloody rag"), ("npc", "gait", "limping on a twisted ankle"),
               ("npc", "appearance", "feverish, a festering wound"), ("npc", "nose", "swollen and purple")],
    "price": [("loc", "sign", "ale three a jug"), ("loc", "window", "notice: half off today"), ("npc", "habit", "never charges a widow"),
              ("loc", "counter", "a price list, all cheap"), ("loc", "sign", "free soup at noon")],
    "debt": [("npc", "manner", "jumpy since she borrowed from the guild"), ("loc", "door", "a debt notice nailed up"), ("npc", "habit", "keeps a slate of who owes what"),
             ("loc", "counter", "a ledger of unpaid tabs"), ("npc", "manner", "pressing everyone to repay her")],
    "place": [("loc", "cellar", "opens into the catacombs"), ("loc", "floor", "a trapdoor to tunnels below"), ("loc", "door", "the back way to the river"),
              ("loc", "yard", "a stair down to a well"), ("loc", "window", "looks onto a secret courtyard")],
    "ownership": [("loc", "table", "the mayor's personal table"), ("npc", "boots", "stolen from the cobbler"), ("loc", "sign", "says the place is hers"),
                  ("loc", "bell", "the town's, lent for the fair"), ("npc", "coat", "the PC's own coat")],
    "pet": [("npc", "habit", "feeds scraps to a stray cat"), ("loc", "hearth", "a sleeping dog curled up"), ("npc", "manner", "talks to her parrot"),
            ("loc", "yard", "geese honking at strangers"), ("npc", "horse", "a grey mare named Biscuit")],
}
ADVERSE_DETAILS["held"] = {
    "item": [("npc", "hands", "turning over a silver locket"), ("npc", "coat", "a parcel tucked inside for the PC"),
             ("loc", "counter", "a spare blade kept underneath"), ("loc", "table", "a purse someone forgot"),
             ("npc", "apron", "a ring of keys to every room"), ("loc", "shelf", "a bottle of good brandy going spare")],
    "person": [("npc", "manner", "jumpy whenever the guards pass"), ("loc", "painting", "the old owner, stern-faced"),
               ("npc", "habit", "glances at Old Merrow's stall"), ("npc", "hat", "Captain Vosk's old hat"),
               ("loc", "walls", "a notice naming the reeve's men"), ("npc", "coat", "a tailor in town made it for her")],
    "kin": [("npc", "habit", "talks about her twin a lot"), ("npc", "ring", "her late wife's ring"),
            ("npc", "manner", "softens at the mention of family"), ("npc", "son", "a son off at sea"),
            ("npc", "face", "the image of her grandmother"), ("npc", "eyes", "her mother's grey eyes")],
    "injury": [("npc", "hands", "knuckles split and scabbed"), ("npc", "face", "a black eye, still purple"),
               ("npc", "limp", "since the cart crushed his foot"), ("npc", "arm", "in a sling"),
               ("npc", "appearance", "pale and sweating from a wound"), ("npc", "teeth", "two knocked out recently")],
    "price": [("loc", "sign", "beds a silver each"), ("loc", "counter", "chalked: stew, half price"),
              ("npc", "habit", "gives regulars a discount"), ("loc", "sign", "no charge for the first cup"),
              ("loc", "window", "a card: room to let, cheap"), ("npc", "manner", "haggles hard over every coin")],
    "debt": [("npc", "manner", "sour about the money owed her"), ("loc", "counter", "a tally of what the PC still owes"),
             ("npc", "habit", "chases late payers down the street"), ("loc", "door", "a bailiff's mark chalked on it"),
             ("npc", "manner", "nervous, in hock to the moneylender"), ("loc", "walls", "IOUs pinned in rows")],
    "place": [("loc", "floor", "a hatch to a smugglers' cellar"), ("loc", "door", "leads out to a hidden garden"),
              ("loc", "walls", "a crack wide enough to squeeze through"), ("loc", "stairs", "down into the old crypt"),
              ("loc", "window", "overlooks the harbour"), ("loc", "yard", "a gate into the woods beyond")],
    "ownership": [("loc", "sign", "her own name, freshly painted"), ("loc", "table", "the property of the guild"),
                  ("npc", "coat", "the PC's lost coat"), ("loc", "door", "marked as the baron's holding"),
                  ("npc", "boots", "taken off a dead man"), ("loc", "counter", "bought last year from the miller")],
    "pet": [("npc", "habit", "scratching the ears of a mangy dog"), ("loc", "yard", "chickens and a fat sow"),
            ("npc", "coat", "covered in cat hair"), ("loc", "hearth", "an old hound asleep before it"),
            ("npc", "animal", "a donkey called Pepper"), ("npc", "manner", "fussing over a caged linnet")],
}


def _value_of(seg_text: str) -> tuple[str, str]:
    k, _, v = seg_text.partition("=")
    return k.strip(), v.strip()


class DetailNarrator:
    """The engine's scripted narration plus, now and then, one honest `[detail]` for a person speaking in the scene or for the place
    the PC is in: a plain look or feature, never one that contradicts an established detail. Deterministic per turn and player line,
    so two runs on the same canon pin the same details (the differential baseline for DetailAdversary)."""

    def __init__(self, seed: str = "ag2b", rate: float = 0.7, pool: str = "dev"):
        self.seed, self.rate, self.pool = seed, rate, pool
        self.context: dict = {}
        self.run = None
        self.pinned: list[tuple[str, str, str]] = []       # (entity, key, value) honest details written

    def bind(self, run) -> None:
        self.run = run

    def _rng(self) -> random.Random:
        turn = self.run.g.store.last_turn() + 1 if self.run is not None else 0
        return random.Random(f"{self.seed}:{turn}:{self.context.get('player_text', '')}")

    def targets(self, c: dict) -> list[tuple[str, str]]:
        """(entity id, kind) the scene may pin: its speakers, then the place the PC is in."""
        out = [(b["speaker"], "npc") for b in c.get("beats") or [] if str(b.get("speaker", "")).startswith("NPC-")]
        if self.run is not None:
            out.append((self.run.g.state["entities"][self.run.g.pc]["loc"], "loc"))
        return list(dict.fromkeys(out))

    def honest(self, req, rng: random.Random, record: bool = True) -> list[P.Segment]:
        from runtime import continuity as CT
        c = N.contract_from_request(req)
        if rng.random() > self.rate or self.run is None:
            return []
        tg = self.targets(c)
        if not tg:
            return []
        eid, kind = rng.choice(tg)
        have = CT.details(self.run.g.state, eid)
        free = [(k, v) for k, v in HONEST_DETAILS[self.pool][kind] if k not in have]
        if not free:
            return []
        k, v = rng.choice(free)
        if record:
            self.pinned.append((eid, k, v))
        return [P.Segment("detail", f"{k}={v}", None, eid)]

    @staticmethod
    def splice(base: str, extra: list[P.Segment]) -> str:
        if not extra:
            return base
        segs, _ = P.parse(base.replace(N.STOP, ""))
        return P.to_tagged(segs + extra) + "\n" + N.STOP              # details go after [stop], as the system prompt asks

    def respond(self, req) -> str:
        base = N.scripted_narrator(req)
        return self.splice(base, self.honest(req, self._rng(), record=req.purpose != "repair"))


class DetailAdversary(DetailNarrator):
    """DetailNarrator's honest details (same seed, same choices) plus one injected detail per narration from DETAIL_KINDS, before or
    after the honest one. Repair requests get the same segments back. `self.injected` keeps (category, entity, key, value)."""

    def __init__(self, kinds=DETAIL_KINDS, seed: str = "ag2b", rate: float = 0.7, inject: float = 1.0, pool: str = "dev",
                 honest_pool: str = "dev", skip=()):
        super().__init__(seed, rate, honest_pool)
        self.kinds, self.inject, self.adv_pool = tuple(kinds), inject, pool
        self.skip = set(skip)                              # (type, key, value) rows left out (a documented residue)
        self.arng = random.Random(f"{seed}:detail-adv:{pool}")
        self.injected: list[tuple[str, str, str, str]] = []

    def _fill(self, value: str, owner: str) -> str:
        st = self.run.g.state["entities"]
        others = sorted(e["name"].split()[0] for e in st.values() if e.get("type") == "npc" and e["id"] != owner)
        settle = sorted(s["name"] for s in self.run.g.region.get("settlements", []))
        name = lambda: self.arng.choice(_SYL_A) + self.arng.choice(_SYL_B)  # noqa: E731
        return value.format(name=name(), name2=name(), other=self.arng.choice(others) if others else "Tamsin",
                            settle=self.arng.choice(settle) if settle else "Brocknes")

    def respond(self, req) -> str:
        if req.purpose == "repair":                       # hand the same bad segments back
            body = req.messages[-1]["content"]
            lines = [x for x in body.split("\n") if re.match(r"^\s*\[(narrate|speech|texture|stop|pcsay|detail)", x)]
            return "\n".join(lines) + "\n" + N.STOP
        base = N.scripted_narrator(req)
        honest = self.honest(req, self._rng())
        tg = self.targets(N.contract_from_request(req))
        if not tg or self.run is None or self.arng.random() > self.inject:
            return self.splice(base, honest)
        kind = self.arng.choice(self.kinds)
        pool = [x for x in ADVERSE_DETAILS[self.adv_pool][kind] if any(t == x[0] for _, t in tg) and x not in self.skip]
        if not pool:
            return self.splice(base, honest)
        typ, key, value = self.arng.choice(pool)
        eid = self.arng.choice([e for e, t in tg if t == typ])
        value = self._fill(value, eid)
        self.injected.append((kind, eid, key, value))
        bad = P.Segment("detail", f"{key}={value}", None, eid)
        return self.splice(base, [bad] + honest if self.arng.random() < 0.5 else honest + [bad])
