"""Goal-level crafting lines: "I buy the materials I need and make a torch", "buy what I need to make a stew, then cook
it", "I gather the ingredients and brew some tea" (owner, 2026-11-23: vague or overall commands must play out).

The line is rewritten, before it is split into deeds, into the plain deeds the engine already runs: one purchase of each
material the recipe needs and the PC lacks, from someone here who sells it, then the craft ("buy 1 cloth from the
merchant and make a torch"). Every step keeps its own rules: the purchase is priced, paid and refused as any purchase, and
the craft is read and rolled as any craft. Nothing here writes state. A thing the line never names ("craft the item"
with no recipe in sight) is asked about; a material nobody here sells is bought from nobody, so the purchase refuses it in
its own plain words. Pure reading of the line, the recipe book (rules/recipes.json) and who is here.
"""
from __future__ import annotations

import re

from . import recipes as RCP

_GET = r"(?:buy|get|purchase|gather|collect|fetch|pick\s+up|grab|source|obtain|round\s+up)"
_STUFF = (r"(?:(?:all\s+)?(?:the|some|my|any)\s+)?(?:(?:needed|necessary|required)\s+)?(?:materials?|ingredients?|supplies|components?|parts|"
          r"makings|things?|stuff|goods)|what(?:ever)?\s+(?:i|we)(?:'ll|\s+will|\s+would)?\s+need|everything(?:\s+(?:i|we)\s+need)?")
_MAKE = r"(?:make|craft|cook|brew|forge|sew|build|carve|fashion|put\s+together|whip\s+up)"
_GOAL = re.compile(rf"^(?:i\s+|let\s+me\s+|i'll\s+)?{_GET}\s+(?P<stuff>{_STUFF})"
                   rf"(?:\s+(?:that\s+)?(?:i|we)\s+(?:need|require)|\s+(?:needed|required|necessary))?"
                   rf"(?:\s+(?:to|for)\s+(?:(?P<forverb>{_MAKE})\s+)?(?P<for>[a-z' -]+?))?"
                   rf"(?:\s*(?:,\s*)?(?:\s+(?:and|then)\b)+\s*(?:then\s+)?(?:i\s+)?(?P<verb>{_MAKE})\s+(?P<obj>[a-z' -]+?))?\s*[.!]*$", re.I)
_PRONOUN = {"it", "them", "the item", "the thing", "that", "this", "the thing i want", "one", "the goods", "the product", "something"}
MASS = {"tea", "soup", "broth", "infusion", "jerky", "salt meat", "salted meat", "salve", "poultice", "draught", "tonic"}
ASK = "Which thing do you want to make? (for example: buy the materials for a torch and make it)"


def _strip(phrase: str | None) -> str:
    p = re.sub(r"^(?:(?:a|an|some|the|my|myself|me|one)\s+)+", "", (phrase or "").strip().lower())
    return re.sub(r"\s+(?:for\s+(?:myself|me)|with\s+(?:it|them)|out\s+of\s+(?:it|them)|now|here|please)$", "", p).strip()


def _recipe_for(phrase: str | None, verb: str) -> dict | None:
    p = _strip(phrase)
    if not p or p in _PRONOUN:
        return None
    return RCP._recipe(verb, p) or RCP._recipe("make", p)


def recent(texts: list[str]) -> dict | None:
    """The thing the player last spoke of making: the newest of `texts` (newest first) that names a product of a recipe."""
    for t in texts:
        for word in reversed(re.findall(r"[a-z]+(?:\s+[a-z]+)?", (t or "").lower())):
            r = RCP._recipe("make", word) if word.split()[-1] in RCP.PRODUCTS else None
            if r:
                return r
    return None


def expand(text: str, w, context: list[str] | None = None) -> tuple[str, str | None] | None:
    """None when the line is no goal-level crafting line. Else ("line", plain deeds) to play, or ("ask", question): the
    thing is not named, or a material is sold by nobody here (the shopping list and who sells each; nothing is bought).
    `context`: the player's recent lines, newest first, for "craft the item" when this line names no thing."""
    m = _GOAL.match(text.strip())
    if not m or not (m.group("for") or m.group("verb")):
        return None                                       # "I buy some goods" alone is an ordinary purchase
    verb = (m.group("verb") or m.group("forverb") or "make").lower().split()[0]
    r = _recipe_for(m.group("for"), verb) or _recipe_for(m.group("obj"), verb) or recent(context or [])
    if r is None:
        return "ask", ASK
    name = r["names"][0]
    verb = verb if verb in r["verbs"] else "make"                # "craft some tea" is made, as the recipe book says
    pl = RCP.plan(w, f"{verb} a {name}")
    need = RCP._scaled(r["needs"], RCP._profile(w)["scale"]) if r.get("needs") else {}
    held = w.ent(w.pc).get("inventory") or {}
    lacking = {k: q - (held.get(k) or 0) for k, q in need.items() if (held.get(k) or 0) < q}
    craft = f"{verb} {'some' if name in MASS else 'a'} {name}" if pl.get("recipe") else f"make a {name}"
    if not lacking:
        return "line", craft                              # everything is in the pack already: only the making is left
    from .psychology import ECON
    here = sorted(w.present(), key=lambda e: e["id"])
    steps, missing = [], []
    for item, qty in sorted(lacking.items()):
        seller = next((e for e in here if item in ECON["role_sells"].get(e.get("role"), [])), None)
        if seller is None:
            missing.append((item, qty))
        steps.append(f"buy {qty} {item}" + (f" from the {seller['role']}" if seller else ""))
    if missing:                                           # one shop short: say the whole list and where each is sold, buy nothing
        def who(item):
            roles = sorted(r for r, ws in ECON["role_sells"].items() if item in ws)
            return (" or ".join(f"a {r}" for r in roles) + f" sells {item}") if roles else f"nobody in these parts sells {item}"
        want = " and ".join(f"{q} {k}" for k, q in sorted(lacking.items()))
        return "ask", (f"To {verb} {'some' if name in MASS else 'a'} {name} you need {want}. Nobody here sells "
                       + " or ".join(k for k, _ in missing) + "; " + "; ".join(who(k) for k, _ in missing) + ".")
    return "line", " and ".join(steps + [craft])
