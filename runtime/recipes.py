"""What a craft needs (economy steps 2 and 3; rules/recipes.json). One reading of a craft line, shared by the referee's craft
proposal (refused before any roll when the maker lacks the goods or the place) and the craft router (the needs become the
make's inputs, used up): never a thing from nothing. The difficulty the player chose scales the needs and whether a
workplace is required. Pure reads of canon; nothing here is replayed."""
from __future__ import annotations

import json
import re
import math
from pathlib import Path

RC = json.loads((Path(__file__).resolve().parents[1] / "rules" / "recipes.json").read_text())
PRODUCTS = frozenset(n.split()[-1] for r in RC["recipes"] for n in r["names"])    # the head nouns a recipe can make


def bare_product(text: str, verb: str) -> str | None:
    """The product a craft line names with no article ("I bake bread", "brew tea"), when a recipe makes it."""
    m = re.search(rf"\b{re.escape(verb)}\w*\s+(?:(?:myself|me)\s+)?([a-z'-]+)\b", text.lower())
    return m.group(1) if m and m.group(1) in PRODUCTS else None


def _profile(w) -> dict:
    lvl = getattr(w, "level", None)
    return RC["by_difficulty"].get(lvl if lvl in RC["by_difficulty"] and not str(lvl).startswith("_") else "unset", RC["by_difficulty"]["unset"])


def _scaled(needs: dict, scale: float) -> dict:
    return {k: max(1, math.ceil(q * scale)) for k, q in needs.items()}


def _recipe(verb: str, noun: str | None) -> dict | None:
    if not noun:
        return None
    low = noun.lower()
    words = low.split()
    for r in RC["recipes"]:
        if verb not in r["verbs"] and "make" not in r["verbs"]:
            continue
        if any(n == low or (" " not in n and words and words[-1] == n) or (" " in n and low.endswith(n)) for n in r["names"]):
            return r
    return None


def _say(items: list[str]) -> str:
    items = [i.replace("_", " ") for i in items]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]


REPAIR_VERBS = frozenset({"repair", "mend", "fix", "patch"})


def repair_target(w, noun: str | None) -> tuple[dict | None, dict | None]:
    """(the damaged thing here or in hand the words name, an intact one they name instead). Repair works on the same thing,
    never a new one made in its place (owner notes, 2026-11-22)."""
    from . import things as T
    import re as _re
    if not noun:
        return None, None
    head = _re.findall(r"[a-z]+", noun.lower())
    head = head[-1] if head else None
    if not head:
        return None, None
    inv = w.ent(w.pc).get("inventory") or {}
    here = [e for e in T.at(w.state, w.here()["id"])]
    held = [w.state["entities"][k] for k, q in inv.items() if q and isinstance(k, str) and k.startswith("ITM-")
            and (T.is_thing(w.state["entities"].get(k)) or (w.state["entities"].get(k) or {}).get("kind") == "part")]
    named = [e for e in held + here if head in _re.findall(r"[a-z]+", e.get("name", "").lower())]
    hurt = [e for e in named if e.get("condition", "intact") != "intact"]
    return (hurt[0] if hurt else None), (named[0] if named and not hurt else None)


def plan(w, text: str) -> dict:
    """{"verb", "recipe", "needs" (goods to use up, or None when lacking), "why" (a plain reason when it cannot be done),
    "kind", "value_max", "place_tags"} for a craft line, against what the PC holds and where they stand."""
    from . import outcomes as OUT
    verb = OUT._verb(text, "craft") or "craft"
    obj = OUT.object_phrase(text, verb)
    noun = OUT._WORN.sub("", obj[1]) if obj and obj[1] else None
    noun = noun or bare_product(text, verb)             # "I bake bread", "brew tea": a bare product, no article
    r = _recipe(verb, noun)
    prof = _profile(w)
    spec = RC["verbs"].get(verb, RC["verbs"]["craft"])
    held = w.ent(w.pc).get("inventory") or {}
    has = lambda need: all((held.get(k) or 0) >= q for k, q in need.items())   # noqa: E731
    out = {"verb": verb, "recipe": r["names"][0] if r else None, "needs": None, "why": None,
           "kind": r["kind"] if r else None, "value_max": r["value_max"] if r else None,
           "place_tags": (r.get("place_tags") if r else spec.get("place_tags")) or []}
    if spec.get("cannot") and r is None:                # a verb the economy has no material for ("bake"): said plainly, never rolled
        out["why"] = spec["cannot"]
        return out
    if verb in REPAIR_VERBS:                            # mending works on the thing itself, or not at all
        hurt, whole = repair_target(w, noun)
        out["repair"] = hurt["id"] if hurt else None
        if hurt is None:
            out["why"] = f"{whole['name']} needs no mending" if whole else "there is nothing damaged like that here to mend"
            return out
        options = [_scaled(n, prof["scale"]) for n in spec["needs"]]
        out["needs"] = next((n for n in options if has(n)), None)
        if out["needs"] is None:
            out["why"] = RC["missing"].format(what=_say([k for n in options for k in n]))
        return out
    if r is not None:
        need = _scaled(r["needs"], prof["scale"]) if r["needs"] else {}
        out["needs"] = need if has(need) else None
        lacking = [k for k, q in need.items() if (held.get(k) or 0) < q]
        if out["needs"] is None:
            out["why"] = RC["missing"].format(what=" and ".join(f"{need[k]} {k}" if need[k] > 1 else k for k in lacking))
    elif spec.get("ambient"):
        out["needs"] = {}
    else:
        options = [_scaled(n, prof["scale"]) for n in spec["needs"]]
        out["needs"] = next((n for n in options if has(n)), None)
        if out["needs"] is None:
            out["why"] = RC["missing"].format(what=_say([k for n in options for k in n]))
    if out["why"] is None and prof["workplace"] and out["place_tags"]:
        tags = set(w.here().get("tags") or [])
        if not tags & set(out["place_tags"]):
            place = (r or {}).get("workplace") or ("workshop" if "craft" in out["place_tags"] else out["place_tags"][0])
            out["why"] = RC["elsewhere"].format(place=("an " if place[:1] in "aeiou" else "a ") + place)
    return out
