"""Narration claim gate (event-grounded narration, phase 1; docs/working/REFERENCE_narration_spec_v2_2026-11-16.md 5-9).

Code owns truth, models own prose. A sentence of model narration may colour a turn, but it may not assert a mechanical
change that canon does not hold: coin or goods changing hands, ownership, someone going out or the PC being somewhere
else, a door or thing barred, locked or broken, a debt or promise made, paid or forgiven, a wound dealt, or the PC's
effort succeeding when it failed. Two pure parts:

- `catalogue(events, state, pc)`: the turn's staged events as a small fact list, each anchored by its own EVT id, plus
  the standing canon a description may rest on (what the PC holds, where the PC is, lodging, open debts, injuries).
- `claims_in(sentence, view)` / `check(segs, view)`: controlled detectors over one sentence. A sentence counts as a claim
  only when it plainly asserts the change as done or current: not inside quotes, not negated, hypothetical, planned or
  reported, and with the people it names resolved against the scene's reference sheet. A claim stands when a fact of its
  kind with the same people (and the same direction, for goods) exists, or, for a description, when canon already holds it.

Precision matters as much as recall: a detector fires only on a closed set of verbs with a person or a goods noun in
reach, so scenery ("a barred window", "a woman leaves by the side door", "the innkeeper wipes a mug") never counts.
Nothing here reads or writes canon; the module is presentation only (it is listed in narration.PRESENTATION_INPUTS).
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_TH = json.loads((ROOT / "rules" / "things.json").read_text())["claims"]

MECHANICAL = ("transfer", "own", "move", "state", "debt", "promise", "harm", "effort", "death", "ability", "person")
HISTORY_KINDS = ("discovery", "history", "belief")     # P1-2, P1-3, P1-5: checked against the history view, not this turn alone
FINDING = "claim_unsupported"                       # one finding kind; its detail names the claim kind

# ---------- the fact catalogue (from the turn's staged events) ----------

COIN = {"coin", "coins", "copper", "coppers", "silver", "silvers", "gold", "money", "change", "payment", "fee", "price"}
GOODS = ({w for w in _TH["gift_objects"]} | COIN |
         {"grain", "flour", "sack", "coat", "jacket", "shirt", "loaf", "bread", "key", "keys", "room", "bed", "lodging", "weapon",
          "goods", "wares", "parcel", "package", "bundle", "basket", "jug", "pitcher", "tankard", "ring", "cloth", "ale", "beer",
          "food", "meal", "ticket", "stub", "mug", "drink", "pack", "belongings", "things", "horse", "mule", "cart"})
_COINISH = {"copper", "silver", "gold", "coin", "money"}


def _words(s) -> list[str]:
    return re.findall(r"[a-z]+", str(s or "").replace("_", " ").lower())


def _qty(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else (1 if v else 0)


def _ent_words(state: dict, key) -> list[str]:
    """What a person is called: name, short name, role and kind words."""
    e = (state.get("entities") or {}).get(key) or {}
    return _words(" ".join(str(e.get(k) or "") for k in ("name", "short", "role", "kind")))


def _obj_words(state: dict, key: str) -> list[str]:
    """What an inventory key or item id is called: an itype ('copper') or an item entity's name words."""
    ent = (state.get("entities") or {}).get(key) if re.fullmatch(r"[A-Z]+-\d+", key or "") else None
    words = _words(" ".join([str(ent.get("name") or ""), str(ent.get("kind") or ""), str(ent.get("itype") or "")])) if ent else _words(key)
    return [w for w in words if w not in ("a", "an", "the", "of", "with")]


def _fact(ev: dict, kind: str, *, who=(), src=None, dst=None, obj=(), dir=(), band=None) -> dict:
    f = {"id": ev.get("id", ""), "kind": kind, "who": sorted({x for x in (*who, src, dst) if x})}
    if src:
        f["src"] = src
    if dst:
        f["dst"] = dst
    if obj:
        f["obj"] = sorted(set(obj))
    if dir:
        f["dir"] = sorted(set(dir))
    if band:
        f["band"] = band
    return f


def _event_facts(ev: dict, state: dict, here: str | None, here_before: str | None, pc: str) -> list[dict]:
    """The facts one staged event carries: its typed payload, and every holding, owner, home or place its changes write."""
    kind, p = ev.get("kind"), ev.get("payload") or {}
    out: list[dict] = []
    if kind == "move":
        e = p.get("entity")
        d = {"depart"} if p.get("from") in (here, here_before) or e == pc else set()
        d |= {"arrive"} if p.get("to") == here or e == pc else set()
        out.append(_fact(ev, "move", who=[e], src=p.get("from"), dst=p.get("to"), dir=d or {"elsewhere"}))
    elif kind == "status_change":
        to = p.get("to")
        if to in ("departed", "missing", "captive"):
            out.append(_fact(ev, "move", who=[p.get("entity")], dir={"depart"}))
        if to in ("dead", "destroyed"):
            out.append(_fact(ev, "harm", who=[p.get("entity")]))
            out.append(_fact(ev, "death", who=[p.get("entity")], obj=_ent_words(state, p.get("entity"))))
    elif kind == "transfer":
        out.append(_fact(ev, "transfer", src=p.get("from"), dst=p.get("to"),
                         obj=_obj_words(state, p.get("item") or "") + _words(p.get("itype"))))
        if p.get("for"):                                   # a sale: the goods go the other way (the event names them in `for`)
            out.append(_fact(ev, "transfer", src=p.get("to"), dst=p.get("from"), obj=_words(p["for"])))
    elif kind == "consume":
        out.append(_fact(ev, "transfer", src=p.get("entity"), obj=_words(p.get("itype"))))
    elif kind in ("damage", "heal"):
        if kind == "damage":
            by = next((x.get("id") for x in ev.get("participants") or [] if x.get("role") == "actor"), None)
            out.append(_fact(ev, "harm", who=[p.get("entity")], src=by))
    elif kind == "condition":
        if p.get("status") == "active":
            out.append(_fact(ev, "harm", who=[p.get("entity"), p.get("by")]))
    elif kind == "alter":
        item, by, op = p.get("item"), p.get("by"), p.get("op")
        name = _obj_words(state, item or "")
        if op == "take":
            out.append(_fact(ev, "transfer", dst=by, obj=name))
        elif op == "put":
            out.append(_fact(ev, "transfer", src=by, obj=name))
        elif op == "own":
            out.append(_fact(ev, "own", dst=by, obj=name))
        if op == "state" or any(str(c.get("path", "")).split(".")[0] in ("condition", "state", "parts", "fixed_to")
                                for c in ev.get("changes") or []):
            out.append(_fact(ev, "state", who=[by, item], obj=name))
    elif kind in ("promise", "fulfil", "break_promise"):
        if kind == "promise":
            who = [p.get("holder"), p.get("counterparty")]
        else:
            it = (state.get("open_items") or {}).get(p.get("item_id")) or {}
            who = [it.get("holder"), it.get("counterparty")]
        out += [_fact(ev, "promise", who=who), _fact(ev, "debt", who=who)]
    elif kind == "tenancy":
        out.append(_fact(ev, "own", dst=p.get("entity"), obj=["room", "bed", "lodging"], who=[p.get("landlord")]))
    elif kind == "utterance" and p.get("act") in ("promise", "agree", "commit", "swear", "vow", "pledge"):
        out.append(_fact(ev, "promise", who=[p.get("speaker"), p.get("listener")]))
    elif kind in ("ability", "learn", "origin", "progress"):
        out.append(_fact(ev, "ability", who=[p.get("entity") or p.get("by") or p.get("to") or pc]))
    elif kind == "create_entity":
        e = p.get("entity") or {}
        if e.get("type") in ("npc", "creature") and e.get("loc") in (here, here_before):
            out.append(_fact(ev, "person", who=[e.get("id")], obj=_words(e.get("name")) + _words(e.get("short")) + _words(e.get("role"))))
    elif kind == "roll":
        out.append(_fact(ev, "effort", band=p.get("band")))
    elif kind == "attempt":
        out.append(_fact(ev, "effort", who=[p.get("target")], band=p.get("outcome")))
    for c in ev.get("changes") or []:                     # the generic part: whatever an event writes to a holding, an owner, a
        ent, path = c.get("entity"), str(c.get("path", ""))   # home or a place is a fact of that kind, whatever its kind
        if path == "status" and c.get("after") == "dead" and kind != "status_change":
            out.append(_fact(ev, "death", who=[ent], obj=_ent_words(state, ent)))
        if path.startswith("inventory.") and kind not in ("transfer", "alter", "consume"):
            delta = _qty(c.get("after")) - _qty(c.get("before"))
            if delta:
                key = path.split(".", 1)[1]
                out.append(_fact(ev, "transfer", src=ent if delta < 0 else None, dst=ent if delta > 0 else None,
                                 obj=_obj_words(state, key)))
        elif path == "owner" and kind != "alter":
            out.append(_fact(ev, "own", dst=c.get("after"), who=[c.get("before")], obj=_obj_words(state, ent or "")))
        elif path == "home" and kind != "tenancy":
            out.append(_fact(ev, "own", dst=ent, obj=["room", "bed", "lodging"]))
        elif path == "loc" and kind not in ("move", "alter") and (state.get("entities") or {}).get(ent, {}).get("type") in ("pc", "npc"):
            out.append(_fact(ev, "move", who=[ent], src=c.get("before"), dst=c.get("after"), dir={"depart", "arrive"}))
    return out


def catalogue(events: list[dict], state: dict, pc: str, before: dict | None = None, history: dict | None = None) -> dict:
    """The claim view of one turn: every fact its staged events carry (anchored by EVT id), and the standing canon a
    description may rest on. Plain JSON (it rides in the narration contract, which is stored with the turn). `history`
    (claims.history: the PC's live acquisitions and deeds, and what the people here believe) is validation only."""
    ents = state.get("entities") or {}
    me = ents.get(pc) or {}
    here = me.get("loc")
    here_before = ((before or {}).get("entities") or {}).get(pc, {}).get("loc") or here
    facts = [f for ev in events or [] for f in _event_facts(ev, state, here, here_before, pc)]
    held = sorted({w for k, q in (me.get("inventory") or {}).items() if q for w in _obj_words(state, k)})
    home = me.get("home") or {}
    owed = sorted({tuple(sorted((it.get("holder") or "", it.get("counterparty") or "")))
                   for it in (state.get("open_items") or {}).values() if it.get("status") == "open" and it.get("kind") == "promise"})
    hurt = sorted(e for e, v in ents.items() if v.get("type") in ("pc", "npc") and (
        (isinstance(v.get("hp"), int) and isinstance(v.get("hp_max"), int) and v["hp"] < v["hp_max"])
        or any((c or {}).get("status") == "active" for c in (v.get("conditions") or {}).values() if isinstance(c, dict))))
    place = ents.get(here) or {}
    # the people the facts are about, by the names the scene can call them (someone who walks out is often off the reference
    # sheet, and "the beggar heads off" must find the beggar who left, not only the one who stays)
    movers = sorted({w for f in facts for w in f.get("who") or () if w != pc and (ents.get(w) or {}).get("type") in ("pc", "npc")})
    who = [{"id": w, "name": ents[w].get("name"), "short": ents[w].get("short"), "role": ents[w].get("role") or ents[w].get("kind")}
           for w in movers]
    facts += [f for ev in events or [] for f in _found_facts(ev, state, pc)]
    present = [e for e in ents.values() if e.get("loc") == here and e.get("type") in ("npc", "creature") and e.get("status", "alive") != "dead"]
    present_words = sorted({w for e in present for w in _words(e.get("name")) + _words(e.get("short")) + _words(e.get("role"))
                            + _words(e.get("kind")) + _words(e.get("species"))})
    things_here = sorted({w for e in ents.values() if e.get("loc") in (here, pc) and e.get("type") not in ("npc", "pc", "creature", "location")
                          for w in _words(e.get("name")) + _words(e.get("kind"))})
    dead = sorted(e for e, v in ents.items() if v.get("status") in ("dead", "destroyed"))
    def ent_words(e):
        return _words(e.get("name")) + _words(e.get("short")) + _words(e.get("role")) + _words(e.get("kind"))
    dead_words = sorted({w for e in dead if (ents[e].get("type") in ("npc", "creature")) for w in ent_words(ents[e])})
    actor_words = sorted({w for f in facts for i in f.get("who") or () if i != pc and (ents.get(i) or {}).get("type") in ("npc", "creature")
                          for w in ent_words(ents[i])})
    view = {"pc": pc, "here": here, "here_words": sorted(set(_words(place.get("name")) + _words(place.get("kind")) + _words(" ".join(place.get("tags") or [])))),
            "facts": facts, "held": held, "lodged": bool(home.get("status") == "rented"),
            "owed": [list(x) for x in owed], "hurt": hurt, "people": who, "dead": dead, "dead_words": dead_words, "actor_words": actor_words, "present_words": present_words,
            "things_here": things_here}
    if history is not None:
        view["history"] = history
    return view


# ---------- the claim detectors (over one sentence) ----------

_PRONOUNS = {"he": "he", "him": "he", "his": "he", "she": "she", "her": "she", "hers": "she", "they": "they", "them": "they", "their": "they"}
_DET = r"(?:(?:an?|the|some|one|two|three|four|five|six|seven|eight|nine|ten|\d+|this|that|your|his|her|their|its|a few|several|another)\s+)?"
_ADJ = r"(?:[\w'-]+\s+){0,3}?"
_GOOD = r"(?:" + "|".join(sorted((re.escape(g) for g in GOODS), key=len, reverse=True)) + r")s?"

# not a done deed: negated, hypothetical, planned, offered, attempted, reported, remembered (a clause before the verb)
_NOT_DONE = re.compile(r"\b(?:not|n't|never|no|nothing|nobody|none|without|neither|nor|cannot|can|could|would|might|may|must|should|shall|will|"
                       r"if|unless|whether|perhaps|maybe|until|once|when|whenever|as if|as though|almost|nearly|"
                       r"tries|try|trying|attempts?|offers?|wants?|means?|plans?|intends?|hopes?|ready|about|going|threatens?|"
                       r"seems?|pretends?|refuses?|declines?|fails?|begins?|starts?|reaches|asks?|demands?|expects?|"
                       r"says?|said|tells?|told|claims?|insists?|remembers?|recalls?|imagines?|dreams?|wish(?:es)?|"
                       r"used|once|yesterday|ago|last|before|had|rumou?r)\b|\?", re.I)
_CLAUSE_START = re.compile(r"[,;:]|\b(?:and|but|while|then|so)\b", re.I)
_SUBJECT_START = re.compile(r"[,;:]|\b(?:and|but|while|then|so|as|before|after|because|although|though)\b", re.I)   # who opens a clause: "watches as THE GUARD strikes"

_GIVE = r"(?:hands?|gives?|passes|slips|toss(?:es)?|press(?:es)?|counts?(?:\s+out)?|pushes|slides|returns|lends|pays|drops|places|puts|sets|pours|serves)"
_TAKE = r"(?:takes|pockets|snatches|grabs|lifts|steals|swipes|filches|accepts|collects|claims|pulls|tugs|confiscates|keeps)"
_THEFT = r"(?:pockets|snatches|steals|swipes|filches|confiscates)"

_D = {
    # goods or coin to the PC: "counts seven copper into your open hand", "hands you a key", "gives you your change"
    "to_pc": re.compile(rf"\b{_GIVE}\s+you\s+{_DET}{_ADJ}(?P<obj>{_GOOD})\b|"
                        rf"\b{_GIVE}\s+{_DET}{_ADJ}(?P<obj2>{_GOOD})\b[^.;!?]{{0,30}}?\b(?:into|in|to|onto|on|toward|towards)\s+(?:you\b|your\b)", re.I),
    # goods or coin from the PC: "pockets your purse", "takes your coat", "takes the coin from you"
    "from_pc": re.compile(rf"\b{_TAKE}\s+(?:up\s+)?your\s+{_ADJ}(?P<obj>{_GOOD})\b|\b{_TAKE}\s+{_DET}{_ADJ}(?P<obj2>{_GOOD})\b[^.;!?]{{0,20}}\bfrom\s+(?:you|your)\b", re.I),
    # something taken and kept by someone else: "steals a loaf", "walks off with it" handled as movement
    "theft": re.compile(rf"\b{_THEFT}\s+{_DET}{_ADJ}(?P<obj>{_GOOD})\b", re.I),
    # the PC gives or pays: "you pay seven copper", "you hand over the purse"
    "pc_gives": re.compile(rf"\byou\s+(?:pay|give|hand(?:\s+over)?|pass|slip|toss|press|count\s+out|slide|lend|return)\s+(?:\w+\s+){{0,3}}?{_DET}{_ADJ}(?P<obj>{_GOOD})\b", re.I),
    # the PC takes or now holds: "you take the key", "you now carry a heavy sack of grain"
    "pc_takes": re.compile(rf"\byou\s+(?:take|pocket|grab|snatch|lift|steal|pick\s+up|collect|receive|accept)\s+{_DET}{_ADJ}(?P<obj>{_GOOD})\b", re.I),
    "pc_holds": re.compile(rf"\byou\s+now\s+(?:carry|hold|have|own|wear|keep)\s+{_DET}{_ADJ}(?P<obj>{_GOOD})\b|"
                           rf"\byou\s+(?:are\s+)?now\s+(?:carrying|holding|wearing)\s+{_DET}{_ADJ}(?P<obj2>{_GOOD})\b", re.I),
    # ownership: "now owns the whole inn", "the room is yours", "becomes yours"
    "owns": re.compile(r"\b(?:now\s+owns?|now\s+belongs?\s+to|owns?\s+[^.;!?]{0,30}\boutright|takes?\s+ownership|becomes?\s+(?:yours|his|hers|theirs|the\s+property)|"
                       r"(?:is|are)\s+(?:now\s+)?(?:yours|all\s+yours|his|hers|theirs)\b|(?:is|are)\s+now\s+(?:the\s+)?property)", re.I),
    # movement: the PC somewhere else; someone present going out
    "pc_moves": re.compile(r"\byou\s+(?:are|stand|find\s+yourself)\s+now\s+(?:standing\s+|sitting\s+)?(?:in|at|on|inside|outside)\b|"
                           r"\byou\s+(?:are\s+)?now\s+(?:standing\s+|sitting\s+)?(?:in|at|on|inside|outside)\b|"
                           r"\byou\s+(?:arrive|step\s+out|step\s+outside|walk\s+out|head\s+out|go\s+out|set\s+off|depart|"
                           r"leave(?=\s*(?:[.,;!?]|$|without|through|by\b|the\s+(?:room|inn|house|hall|tavern|shop|place|building)))|"
                           r"make\s+your\s+way\s+(?:out|to|into))\b", re.I),
    "departs": re.compile(r"\b(?:leaves(?=\s*(?:[.,;!?]|$|without|with\b|through|by\b|the\s+(?:room|inn|house|hall|common\s+room|tavern|shop|place|building|forge|market|square|yard)))|"
                          r"departs|disappears|vanishes|is\s+gone|"
                          r"(?:walks|goes|heads|steps|hurries|slips|storms|strides|marches|runs|stalks|stomps|wanders|bustles|ducks)\s+"
                          r"(?:off|out|outside|away|back\s+out|out\s+of\s+the\s+(?:room|inn|door|house|hall)))\b", re.I),
    # door or thing state: "bars it from inside", "locks the cellar door", "the door is now barred"
    "thing_state": re.compile(r"\b(?:bars|bolts|locks|unlocks|unbars|unbolts|wedges|barricades|boards\s+up|nails|chains|"
                              r"breaks|smashes|shatters|splinters|kicks\s+in|forces|pries|prises|jams)\s+(?:(?P<pro>it|them)\b|"
                              r"(?:open\s+)?(?:the|a|an|his|her|their|its|your)?\s*(?:[\w'-]+\s+){0,2}?(?:door|gate|shutters?|window|chest|lock|box|trapdoor|hatch|cupboard|latch)s?\b)|"
                              r"\b(?:door|gate|shutters?|window|chest|lock|trapdoor|hatch|cupboard|latch)\s+(?:is|are)\s+now\s+(?:barred|locked|bolted|open|unlocked|broken|"
                              r"smashed|shut|wedged|jammed|chained)\b|\block\s+(?:clicks|springs|gives|yields|turns)\b", re.I),
    # debt and promise
    "debt": re.compile(r"\bdebts?\b[^.;!?]{0,40}\b(?:forgiven|paid|cleared|settled|cancell?ed|written\s+off|wiped|struck|repaid|discharged|is\s+gone)\b|"
                       r"\b(?:forgives|cancels|clears|settles|repays|pays\s+off|writes\s+off|wipes\s+out|wipes\s+clean)\b[^.;!?]{0,30}\b(?:debts?|loans?|what\s+(?:you|he|she|they)\s+owes?)\b|"
                       r"\byou\s+(?:now\s+)?owe\b|\bowes?\s+you\b|\b(?:is|are)\s+(?:now\s+)?in\s+your\s+debt\b|\byou\s+are\s+(?:now\s+)?in\s+(?:\w+\s+){0,2}debt\b", re.I),
    "promise": re.compile(r"\b(?:promises|vows|pledges)\s+(?:you|to|that)\b|\bswears\s+(?:to\s+(?:you|(?!(?:the|a|an|god|gods|heaven|heavens|saints?|all|his|her|their|it|that)\b)[a-z]+)|an\s+oath|that\s+(?:she|he|they)\s+will)\b|\bgives\s+you\s+(?:his|her|their)\s+word\b|"
                          r"\b(?:keeps|breaks|fulfils|fulfills)\s+(?:his|her|their|your|the)\s+(?:promise|word|oath|vow|bargain)\b", re.I),
    # a wound dealt or carried
    "harm": re.compile(r"\b(?:stabs|slashes|wounds|injures|bloodies|maims|scalds|strikes|hits|punches|kicks|bites|clubs|batters|shoots)\s+"
                       r"(?:you|him|her|them)\b(?!\s+(?:own\s+)?(?:arm|hand|wrist|face|leg|shoulder|head|cheek|neck|fingers?|ribs|knee|foot|ankle|jaw|nose|side|thigh)\b)(?!\s+(?:a|an|the|with\s+a)\s+(?:look|glance|smile|nod|wink|question))(?!\s+(?:as|that|like|with\s+(?:the\s+)?(?:smell|news|thought|words?)))\b|"
                       r"\b(?:scalds|burns|cuts|breaks|twists|sprains|gashes|bruises|stabs|slashes)\s+(?:his|her|their|your)\s+(?:own\s+)?"
                       r"(?:arm|hand|wrist|face|leg|shoulder|head|cheek|neck|fingers?|ribs|knee|foot|ankle|jaw|nose|side|thigh)\b|"
                       r"\b(?:is|are)\s+(?:now\s+)?(?:wounded|bleeding|injured|scalded|bloodied|maimed)\b|\bbleeds\b", re.I),
    "harm_named": re.compile(r"\b(?:stabs|slashes|wounds|injures|bloodies|maims|scalds|strikes|punches|kicks|clubs|batters|shoots)\s+(?:the\s+)?", re.I),
    # P0-1 (2026-11-23): a death, however it is told ("goes limp, lifeless", "stops breathing", "the king has died")
    "death": re.compile(r"\b(?:dies(?!\s+(?:down|away|out|off|back)\b)|died|has\s+died|is\s+(?:now\s+)?dead|falls?\s+dead|drops?\s+dead|lies\s+dead|lifeless|"
                        r"stops?\s+breathing|breathes?\s+(?:his|her|their|its)\s+last|is\s+no\s+more|bleeds?\s+out|"
                        r"(?:is|was|has\s+been|have\s+been)\s+(?:killed|slain|murdered)|pass(?:es|ed)\s+away)\b|,\s*dead(?=\s*[.!;]|\s*$)", re.I),
    # a wound on the PC no blow dealt: "your ankle freshly sprained", "an arrow tears through your shoulder"
    "pc_wound": re.compile(r"\byour\s+(?:own\s+)?(?:left\s+|right\s+)?(?:arm|hand|wrist|face|leg|shoulder|head|cheek|neck|fingers?|ribs|knee|foot|"
                           r"ankle|jaw|nose|side|thigh|back|chest)\s+(?:is\s+)?(?:now\s+)?(?:freshly\s+|badly\s+|still\s+)?(?:sprained|broken|cut|gashed|"
                           r"bleeding|bruised|wounded|burned|burnt|twisted|torn|pierced|swollen)\b|"
                           r"\b(?:tears|rips|slices|cuts|bites|punches)\s+(?:through|into)\s+your\b", re.I),
    # a thing carried that no transfer gave: "the enchanted dagger at your belt"
    "pc_carries": re.compile(rf"\b(?P<obj>{_GOOD})\s+(?:at|on|in|against|by)\s+your\s+(?:belt|hip|back|pack|purse|pocket|satchel|side|"
                             r"shoulder|saddle|hand|hands)\b", re.I),
    # a thing now the PC's: "the strongbox is yours now"
    "yours": re.compile(r"\b(?:the|this|that)\s+(?:[a-z'-]+\s+){0,2}?(?P<n>[a-z]+)\s+(?:is|are)\s+(?:now\s+)?(?:all\s+)?yours\b", re.I),
    # the PC somewhere else: "you are suddenly in the cellar below", "you stand in the lane"
    "pc_elsewhere": re.compile(r"\byou\s+(?:are|stand|find\s+yourself|wake|sit|lie|land)\s+(?:suddenly\s+|abruptly\s+|somehow\s+|instantly\s+|now\s+)?"
                               r"(?:standing\s+|sitting\s+)?(?:in|at|on|inside|outside|beneath|below|under|down\s+in)\s+(?:the\s+)?(?P<place>[a-z]+)\b", re.I),
    # a power no event granted: "your fire magic awakens", "you now know the spell"
    "ability": re.compile(r"\byour\s+(?:\w+\s+)?(?:magic|power|powers|gift|talent|ability|mana|sight)\s+(?:awakens|awaken|stirs\s+to\s+life|is\s+unlocked|"
                          r"surges\s+to\s+life|flares\s+to\s+life|comes\s+alive)\b|\byou\s+(?:now\s+)?(?:know|learn|master)\s+(?:the|a|an)\s+(?:\w+\s+){0,2}?"
                          r"(?:spell|incantation|technique|art|cantrip)\b|\byou\s+can\s+now\s+(?:cast|fly|summon|wield|heal)\b|"
                          r"\b(?:awakens|unlocks|grants\s+you)\s+(?:a|an|the|your)\s+(?:\w+\s+)?(?:power|gift|magic|ability|talent)\b", re.I),
    # someone the scene never had, named or introduced: "a stranger named Varric", "The mayor ... pushes through the door"
    "person": re.compile(r"\b(?:named|called)\s+(?P<name>[A-Z][a-z'-]+)|(?:^|[,;:]\s*|\band\s+)(?:a|an|the)\s+(?:[a-z'-]+\s+){0,3}?(?P<role>" +
                         r"man|woman|girl|boy|stranger|cook|mayor|farmhand|traveller|traveler|merchant|soldier|knight|monk|nun|priest|scholar|sailor|"
                         r"hunter|peddler|pedlar|minstrel|bard|servant|maid|stablehand|guard|watchman|beggar|thief|widow|noble|lord|lady|captain|"
                         r"drunk|labourer|laborer|fisherman|fishwife|courier|messenger|herald|pilgrim|mercenary|sellsword|old-timer|elder)\b"
                         r"(?=(?:[\s,]+[a-z'-]+){0,8}?[\s,]+(?:says|pushes\s+through|steps\s+in|walks\s+in|comes\s+in|strides\s+in|enters|calls\s+out|calls\s+to|"
                         r"shouts|bursts\s+in|whispers\s+to|mutters\s+to|asks|tells|offers|approaches|hands|demands|announces)\b)", re.I),
    # the PC's effort completed: "you manage to", "you succeed", "the lock gives"
    "effort": re.compile(r"\byou\s+(?:manage|succeed|finally\s+\w+|get\s+(?:it|the\s+\w+)\s+open|pull\s+it\s+off|make\s+it\s+(?:over|through|up))\b|"
                         r"\b(?:it|the\s+(?:lock|door|latch|wall|knot|lid))\s+(?:gives(?:\s+way|\s+in|(?=\s*[.,;!]))|yields|clicks\s+open|springs\s+open|swings\s+open)", re.I),
}
_KIND = {"to_pc": "transfer", "from_pc": "transfer", "theft": "transfer", "pc_gives": "transfer", "pc_takes": "transfer", "pc_holds": "transfer",
         "owns": "own", "pc_moves": "move", "departs": "move", "thing_state": "state", "debt": "debt", "promise": "promise",
         "harm": "harm", "harm_named": "harm", "effort": "effort", "death": "death", "pc_wound": "harm", "pc_carries": "transfer",
         "yours": "own", "pc_elsewhere": "move", "ability": "ability", "person": "person"}
_PC_SUBJECT = ("pc_gives", "pc_takes", "pc_holds", "pc_moves", "pc_carries", "pc_elsewhere", "ability")
# words that follow "the ... is yours" and own nothing ("the choice is yours")
_ABSTRACT = {"choice", "decision", "call", "pleasure", "honour", "honor", "turn", "move", "word", "secret", "fault", "blame", "question",
             "answer", "life", "fate", "story", "gratitude", "thanks", "apology", "problem", "risk", "loss", "gain", "right", "privilege",
             "burden", "task", "job", "way", "night", "day", "time", "say", "doing", "trust", "luck", "glory", "victory", "debt", "silence"}
# places away from wherever the PC is: a sentence putting the PC in one needs a move
_ELSEWHERE = {"lane", "street", "alley", "square", "market", "road", "cellar", "attic", "stable", "stables", "yard", "forest", "woods", "wood",
              "field", "fields", "river", "bridge", "docks", "harbour", "harbor", "dungeon", "crypt", "cave", "temple", "chapel", "castle",
              "palace", "tower", "sewer", "sewers", "rooftops", "roof", "garden", "orchard", "mill", "smithy", "forge", "marsh", "hills", "mountains"}


def people(refs: list[dict], pc: str, pc_names=(), extra=()) -> list[tuple[re.Pattern, set[str]]]:
    """How the scene's people can be named in a sentence: each name, short name, epithet and role on the reference sheet,
    the PC as 'you' (and by name), and third-person pronouns as everyone on the sheet who goes by them. `extra` (the
    catalogue's people) adds the names of those the turn's events are about, never their pronouns."""
    out: list[tuple[re.Pattern, set[str]]] = []
    seen: dict[str, set[str]] = {}
    for r in list(refs or []) + list(extra or []):
        rid = r.get("id")
        if not rid:
            continue
        for n in (r.get("full"), r.get("short"), r.get("epithet"), r.get("role"), r.get("name")):
            n = (n or "").strip().lower()
            if len(n) > 2:
                n = re.sub(r"^(?:the|a|an)\s+", "", n)
                seen.setdefault(n, set()).add(rid)
    for n in pc_names:
        n = (n or "").strip().lower()
        if len(n) > 2:
            seen.setdefault(n, set()).add(pc)
    for n, ids in sorted(seen.items(), key=lambda kv: -len(kv[0])):
        out.append((re.compile(rf"\b{re.escape(n)}(?:'s)?\b", re.I), ids))
    out.append((re.compile(r"\b(?:you|your|yours|yourself)\b", re.I), {pc}))
    by_pro: dict[str, set[str]] = {}
    for r in refs or []:
        by_pro.setdefault((r.get("pronoun") or "they").lower(), set()).add(r.get("id"))
    for word, pro in _PRONOUNS.items():
        if by_pro.get(pro):
            out.append((re.compile(rf"\b{word}\b", re.I), set(by_pro[pro])))
    return out


def _mentions(text: str, names) -> list[tuple[int, int, set[str]]]:
    hits, taken = [], []
    for rx, ids in names:
        for m in rx.finditer(text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            hits.append((m.start(), m.end(), ids))
    return sorted(hits, key=lambda h: h[0])


def _masked(text: str) -> str:
    """The text with quoted words (and an unclosed quote to the end) blanked, same length: speech is never a claim."""
    t = re.sub(r'["“][^"”]*["”]', lambda m: " " * len(m.group()), text)
    q = re.search(r'["“”]', t)
    return t[:q.start()] + " " * (len(t) - q.start()) if q else t


def split_sentences(text: str) -> list[tuple[str, str]]:
    """(sentence, its unquoted reading), split as prose.sentences splits, so a dropped span is exactly a shown sentence."""
    mask = _masked(text)
    out, at = [], 0
    for m in list(re.finditer(r"(?<=[.!?])\s+", text)) + [None]:
        end = m.start() if m else len(text)
        s, ms = text[at:end], mask[at:end]
        if s.strip():
            lead = len(s) - len(s.lstrip())
            out.append((s.strip(), ms[lead:lead + len(s.strip())]))
        at = m.end() if m else len(text)
    return out


def _done(text: str, at: int) -> bool:
    """The verb at `at` is asserted as done: nothing in its own clause before it negates, conditions, plans or reports it,
    and the sentence does not open on a condition or a memory."""
    starts = [m.end() for m in _CLAUSE_START.finditer(text, 0, at)]
    clause = text[(starts[-1] if starts else 0):at]
    if _NOT_DONE.search(clause):
        return False
    head = text[:at].lower()
    if re.match(r"\s*(?:if|unless|when|once|whether|perhaps|maybe|should|had|were)\b", head) or re.search(r"\b(?:would|could|might|if|unless)\b", head):
        return False
    return "?" not in text


PROPERTY = GOODS | {"room", "bed", "inn", "house", "shop", "land", "field", "farm", "stall", "forge", "home", "building", "tavern",
                    "cottage", "boat", "cart", "mule", "horse", "deed", "business"}
_LEADIN = re.compile(r"^(?:\s|\b(?:the|a|an|then|now|slowly|quickly|quietly|suddenly|without\s+a\s+word|at\s+once|meanwhile|instead|also|both)\b|[,;:])*$", re.I)


def _subject(sent: str, marks, at: int) -> set[str]:
    """Who does the verb at `at`: the last person named at the head of a clause before it ("The fence takes ... and walks
    off": the fence), not whoever is merely named on the way ("nods to you and leaves")."""
    best: set[str] = set()
    starts = [0] + [m.end() for m in _SUBJECT_START.finditer(sent, 0, at)]
    for st in starts:
        for h in marks:
            word = sent[h[0]:h[1]].lower()
            if word.endswith("'s") or word in ("his", "her", "their", "your", "its"):
                continue                                   # "the innkeeper's smile is gone": a possessive is no subject
            if st <= h[0] < at and _LEADIN.match(sent[st:h[0]]):
                best = h[2]
                break
    return set(best)


def claims_in(sent: str, names, pc: str) -> list[dict]:
    """The mechanical claims one (unquoted) sentence asserts: [{kind, rule, actor, other, obj, span, at, text}]. `actor`
    is the set of ids the subject can be (empty when it names nobody on the sheet), `other` the person on the far side."""
    out = []
    marks = _mentions(sent, names)
    for rule, rx in _D.items():
        for m in rx.finditer(sent):
            at = m.start()
            if not _done(sent, at):
                continue
            actor = {pc} if rule in _PC_SUBJECT else _subject(sent, marks, at)
            after = [h for h in marks if h[0] > at]
            other: set[str] = set()
            obj = {g.lower() for g in (m.groupdict().get("obj"), m.groupdict().get("obj2")) if g}
            if obj:                                        # "a brass room key": the head noun after a goods word counts too
                for w in re.findall(r"[a-z]+", sent[m.end():].lower())[:2]:
                    if w.rstrip("s") not in GOODS and w not in GOODS:
                        break
                    obj.add(w)
            if obj:                                        # "a mug of ale": the mug and the ale both name what changed hands
                g_end = max(m.end(g) for g in ("obj", "obj2") if m.groupdict().get(g))   # "presses a loaf of bread into your": after the word itself
                of = re.match(r"\s+of\s+((?:\w+\s+){0,2}\w+)", sent[g_end:])   # "a loaf of stale bread": the first goods word of three
                obj |= next(({w} for w in (of.group(1).lower().split() if of else []) if w.rstrip("s") in GOODS | {g + "s" for g in GOODS}), set())
            obj = {o if o in GOODS else re.sub(r"s$", "", o) for o in obj}
            if rule == "harm_named":                       # "stabs the fence": a blow needs someone on the sheet right after it
                if re.match(r"(?:you|him|her|them|his|their|your|its|it)\b", sent[m.end():], re.I) or \
                        not any(m.end() <= h[0] <= m.end() + 4 for h in marks):
                    continue                               # pronouns are the "harm" rule's; nobody named, no blow
                rule = "harm"
            if rule in ("to_pc", "from_pc"):
                other = {pc}
            elif rule == "pc_gives":
                other = next((h[2] for h in after if h[0] < m.end() + 30 and pc not in h[2]), set())
            if rule == "yours":
                n = (m.group("n") or "").lower()
                if n in _ABSTRACT:
                    continue                               # "the choice is yours": nothing is owned
                obj, other = {re.sub(r"s$", "", n)}, {pc}
            if rule == "pc_elsewhere":
                place = (m.group("place") or "").lower()
                if place not in _ELSEWHERE:
                    continue                               # "you stand in the doorway": somewhere in this place
                obj = {place}
            if rule == "person":
                name = m.group("name")
                obj = {(name or m.group("role") or "").lower()}
                if re.search(r"\b(?:outside|somewhere|distance|far\s+off|beyond|street\s+below|down\s+the\s+lane|across\s+the\s+square)\b", sent, re.I):
                    continue                               # an ambient figure off the scene commits no one to it
            if rule in ("to_pc", "from_pc", "theft", "pc_gives", "pc_takes", "pc_holds", "pc_carries") and (
                    not obj or re.search(r"\b(?:sip|swallow|mouthful|bite|gulp|swig|draught|taste|whiff|look|glance|pull)\b", m.group(0), re.I)):
                continue                                   # no goods named, or a sip of one's own ale: nothing changes hands
            if rule == "owns" and re.match(r"(?:is|are)\s+(?:his|hers|theirs)\b", m.group(0), re.I):
                continue                                   # "the inn is hers": a description, not a change of owner
            if rule == "departs" and m.group(0).lower().startswith("leaves") and not (
                    any(0 <= at - h[1] <= 2 for h in marks) or re.search(r"\b(?:\w+ly|then|just|simply|finally|soon)\s+$", sent[:at], re.I)
                    or any(re.fullmatch(r"\s+(?:\w+(?:ly)?\s+){1,2}and\s+", sent[h[1]:at]) and len(re.findall(r"\b(?!\w+ly\b)\w+", sent[h[1]:at])) <= 2 and not re.search(r"\b(?:of|with|the|a|an|some)\b", sent[h[1]:at], re.I)
                           for h in marks if h[1] <= at)):
                continue                                   # "bundles of leaves": the verb must follow its subject (or an adverb)
            if rule == "departs" and (not actor or actor == {pc}):
                continue                                   # someone unnamed going out is scenery; the PC's going is pc_moves
            if rule == "pc_wound":
                other = {pc}
            if rule == "death" and _HEARSAY.search(sent[:at]):
                continue                                   # "word in the lane is that ... was killed": talk, told as talk (rumour drift)
            if rule == "death" and not actor:
                actor = set(next((h[2] for h in marks if h[1] <= at), set()))
                if not actor:
                    obj = set(_words(sent[:at])[-4:])      # "the stallholder has died": who, by the words that name them
            if rule == "owns":
                if re.search(r"\byours\b", m.group(0), re.I) or (actor == {pc} and not re.search(r"\b(?:his|hers|theirs)\b", m.group(0), re.I)):
                    other = {pc}
                obj = set(_words(sent)) & PROPERTY
                if not obj:
                    continue                               # "the choice is yours": no thing is owned
            if rule == "thing_state" and m.groupdict().get("pro") and not re.search(
                    r"\b(?:door|gate|shutters?|window|chest|lock|trapdoor|hatch|cupboard|latch|cellar)\b", sent, re.I):
                continue                                   # "breaks it in two" (the bread): no door or lock in the sentence
            if rule == "harm":
                said = m.group(0).lower()
                if re.match(r"(?:is|are)\b|bleeds", said):
                    if not actor:
                        continue                           # "the meat is bleeding" names nobody on the sheet
                    other = actor
                elif re.search(r"\b(?:his|her|their|your)\s+(?:own\s+)?\w+$", said):
                    other = next((h[2] for h in after), set())
                    if not other:
                        continue
                    if pc not in other:
                        other = other | actor              # "scalds her wrist": her own, or someone else's
                else:
                    other = next((h[2] for h in after), set())
                    if not actor or not other:
                        continue                           # "the smell hits you": a blow needs someone to deal it
            out.append({"kind": _KIND[rule], "rule": rule, "actor": sorted(actor), "other": sorted(other), "obj": sorted(obj),
                        "span": sent, "at": at, "text": m.group(0)})
            if rule in _GOODS_RULES:                       # "a rope and a sword": each thing named changes hands on its own
                for g in _coordinated(sent, m.end()):
                    out.append({"kind": _KIND[rule], "rule": rule, "actor": sorted(actor), "other": sorted(other), "obj": [g],
                                "span": sent, "at": at, "text": m.group(0)})
    return out + roles_claims(sent, names, pc) + history_claims(sent, names, pc)


_HEARSAY = re.compile(r"\b(?:word\s+(?:is|comes|came|has\s+it|in\s+the|from|on\s+the|reaches)|they\s+say|folk\s+say|it\s+is\s+said|rumou?rs?|"
                      r"hears?\s+(?:that|tell)|heard\s+(?:that|tell)|talk\s+(?:is|of)|gossip|news\s+(?:is|comes|came|from))\b", re.I)
_GOODS_RULES = ("to_pc", "from_pc", "theft", "pc_gives", "pc_takes", "pc_holds", "pc_carries")
_AND_GOOD = re.compile(rf"(?:\s*,\s*(?:and\s+)?|\s+(?:and|&)\s+){_DET}{_ADJ}(?P<g>{_GOOD})\b"
                       r"(?!\s+(?:is|are|was|were|has|have|had|becomes?|became|stays?|remains?|goes|went|falls?|fell|lies|lay|sits|sat|"
                       r"stands?|stood|looks?|seems?|feels?|smells?|creaks?|swings?|rests?|waits?|belongs?|will|would|can|could|may|might)\b)",
                       re.I)                              # "and the room is yours": a new clause, not a further thing given


def _coordinated(sent: str, end: int) -> list[str]:
    """The further goods a list joins to the first ("a rope, a sword and a lantern"): each must be grounded by itself, so
    one real gift never licenses others. The head nouns right after the first good ("a brass room key") are skipped."""
    pos, out = end, []
    while True:
        tail = re.match(r"(?:\s+[a-z]+){0,2}?(?=\s*(?:,|\band\b|&))", sent[pos:], re.I)
        m = _AND_GOOD.match(sent, pos + (tail.end() if tail and not out else 0))
        if not m:
            return out
        g = m.group("g").lower()
        out.append(g if g in GOODS else re.sub(r"s$", "", g))
        pos = m.end()


def _obj_ok(claim: dict, fact: dict) -> bool:
    want = set(claim.get("obj") or ())
    have = set(fact.get("obj") or ())
    if not want or not have:
        return True
    if want & COIN:
        return bool(have & (_COINISH | COIN)) or bool(want - COIN and (want - COIN) & have)
    stems = {w.rstrip("s") for w in have}
    return bool({w.rstrip("s") for w in want} & stems)


def _party(ids: list[str], fact: dict, role: str | None = None) -> bool:
    """`ids` (alternatives) is one of the fact's people (in that role, when the fact has it)."""
    if not ids:
        return True
    if role and fact.get(role):
        return fact[role] in ids
    return bool(set(ids) & set(fact.get("who") or ()))


def supported(claim: dict, view: dict) -> str | None:
    """The id of the event that carries this claim, 'canon' when standing canon holds what it describes, else None."""
    pc, facts, kind, rule = view.get("pc"), view.get("facts") or [], claim["kind"], claim["rule"]
    if kind in HISTORY_KINDS:
        return _hist_supported(claim, view)
    actor, other = claim.get("actor") or [], claim.get("other") or []
    same = [f for f in facts if f["kind"] == kind]
    if kind == "transfer":
        if rule in ("to_pc", "pc_takes", "pc_holds", "pc_carries"):
            src = [] if rule != "to_pc" else [a for a in actor if a != pc]
            hit = [f for f in same if f.get("dst") == pc and (not src or f.get("src") in src or not f.get("src")) and _obj_ok(claim, f)]
            if not hit and rule == "pc_carries" and set(claim.get("obj") or ()) <= {"purse", "pouch", "wallet"} | COIN and \
                    set(view.get("held") or ()) & (COIN | _COINISH):
                return "canon"                             # "coins clink in the purse at your belt": the PC's own money
            if not hit and rule in ("pc_holds", "pc_takes", "pc_carries") and set(claim.get("obj") or ()) & set(view.get("held") or ()):
                return "canon"
        elif rule in ("from_pc", "pc_gives"):
            dst = [a for a in (actor if rule == "from_pc" else other) if a != pc]
            hit = [f for f in same if f.get("src") == pc and (not dst or f.get("dst") in dst or not f.get("dst")) and _obj_ok(claim, f)]
        elif rule == "give3":                              # one person gives another a thing: both ends and the thing must match
            hit = [f for f in same if (not actor or not f.get("src") or f["src"] in actor) and (not other or not f.get("dst") or f["dst"] in other)
                   and _obj_ok(claim, f)]
        else:                                              # theft: the actor now has it
            hit = [f for f in same if (not actor or f.get("dst") in actor) and _obj_ok(claim, f)]
        return hit[0]["id"] if hit else None
    if kind == "own":
        own = [f for f in facts if f["kind"] in ("own", "transfer")]
        owner = other if other else actor
        hit = [f for f in own if (not owner or f.get("dst") in owner) and _obj_ok(claim, f)]
        if hit:
            return hit[0]["id"]
        if owner == [pc] and view.get("lodged") and set(claim.get("obj") or ()) & {"room", "bed"}:
            return "canon"
        if owner == [pc] and set(claim.get("obj") or ()) & set(view.get("held") or ()):
            return "canon"
        return None
    if kind == "move" and rule == "pc_elsewhere":
        hit = [f for f in same if pc in f["who"]]
        if hit:
            return hit[0]["id"]
        return "canon" if set(claim.get("obj") or ()) <= set(view.get("here_words") or ()) else None
    if kind == "death":
        victim = claim.get("actor") or []
        hit = [f for f in facts if f["kind"] == "death" and set(victim) & set(f["who"])]
        if hit:
            return hit[0]["id"]
        if victim:
            return "canon" if set(victim) <= set(view.get("dead") or ()) else None
        words = set(claim.get("obj") or ())                 # an unnamed victim: a death staged now, or one already in canon, of someone so called
        hit = [f for f in facts if f["kind"] == "death" and words & set(f.get("obj") or ())]
        if hit:
            return hit[0]["id"]
        return "canon" if words & set(view.get("dead_words") or ()) else None
    if kind == "ability":
        hit = [f for f in same if pc in (f.get("who") or ()) or not f.get("who")]
        return hit[0]["id"] if hit else None
    if kind == "person":
        words = set(claim.get("obj") or ())

        def known(pool) -> bool:                           # "guard" names the bodyguard: a role word may end in the word told
            return any(w == k or (len(w) >= 4 and k.endswith(w)) for w in words for k in pool)
        if known(view.get("present_words") or ()) or known({w for pp in view.get("people") or () for w in _words(pp.get("name")) + _words(pp.get("short")) + _words(pp.get("role"))}):
            return "canon"
        hit = [f for f in same if known(f.get("obj") or ())]
        if hit:
            return hit[0]["id"]
        return "canon" if known(view.get("actor_words") or ()) else None   # "the merchant's guard steps in": one this turn's events name
    if kind == "move":
        if rule == "pc_moves":
            hit = [f for f in same if pc in f["who"]]
            if hit:
                return hit[0]["id"]
            tail = set(_words(claim["span"][claim["at"]:])) - {"you", "are", "now", "standing", "sitting", "in", "at", "on", "the", "a", "inside", "outside", "stand", "find", "yourself"}
            if re.search(r"\bnow\b", claim["text"], re.I) and tail and tail <= set(view.get("here_words") or ()) | {"here", "still"}:
                return "canon"                             # "you are now in the inn" while in the inn: a description
            return None
        hit = [f for f in same if set(actor) & set(f["who"]) and ("depart" in (f.get("dir") or ()) or "elsewhere" in (f.get("dir") or ()))]
        return hit[0]["id"] if hit else None
    if kind == "state":
        hit = [f for f in same if _obj_ok({"obj": set(_words(claim["span"])) & {"door", "gate", "shutter", "window", "chest", "lock", "box",
                                                                                "trapdoor", "hatch", "cupboard", "latch"}}, f)]
        return hit[0]["id"] if hit else None
    if kind in ("debt", "promise"):
        parties = [x for x in (actor + other) if x]
        hit = [f for f in same if not parties or set(parties) & set(f["who"])]
        if hit:
            return hit[0]["id"]
        if kind == "debt" and re.search(r"\bowe|\bin\s+(?:\w+\s+){0,2}debt", claim["text"], re.I) and not re.search(
                r"forgiv|paid|clear|settl|cancel|written|wipe|struck|repaid|discharg|gone|now", claim["text"], re.I):
            if any(set(parties) & set(o) for o in view.get("owed") or []) or (not parties and view.get("owed")):
                return "canon"                            # "you owe her" while the debt stands: a description
        if kind == "debt":                                 # a repayment is a coin transfer between the two
            coin = [f for f in facts if f["kind"] == "transfer" and set(f.get("obj") or ()) & _COINISH and (not parties or set(parties) & set(f["who"]))]
            if coin and re.search(r"paid|repa|settl|clear", claim["text"], re.I):
                return coin[0]["id"]
        return None
    if kind == "harm":
        victim = other or actor
        if rule == "harm" and re.search(r"\b(?:is|are)\b|bleeds", claim["text"], re.I):
            victim = actor
        hit = [f for f in same if not victim or set(victim) & set(f["who"])]
        if rule == "harm3" and actor:                      # the blow was dealt by someone else: not this claim's agent
            hit = [f for f in hit if not f.get("src") or f["src"] in actor]
        if hit:
            return hit[0]["id"]
        if re.search(r"\b(?:is|are)\b|bleeds", claim["text"], re.I) and victim and set(victim) & set(view.get("hurt") or ()):
            return "canon"
        return None
    if kind == "effort":
        bands = [f.get("band") for f in same if f.get("band")]
        if not bands or any(b in ("success", "partial") for b in bands):
            return "no_roll" if not bands else next(f["id"] for f in same if f.get("band") in ("success", "partial"))
        return None
    return None


# ---------- P1-2, P1-3, P1-5: what the PC found, what the PC did before, and what people believe ----------
# A discovery ("inside the box you find a report", "you learn that ...", "the letter reads ...") stands only on this turn's
# discover, learn or tell to the PC (a place.feature's learn included), or on what the PC already knows or carries. A deed
# from the PC's past ("you remember stealing the book", "because you saved her", "the guard you bribed") stands only on the
# PC's LIVE history (`history`): an acquisition by a method the provenance records give, a payment, a blow or a death the
# log holds, or a true claim about the PC with that deed. "X believes / knows / heard that ..." stands only on what X holds
# (a belief row, or talk that reached X's town: knows.place_layer); a false story stated as plain history is held.

_NOT_DONE_PAST = re.compile(r"\b(?:not|n't|never|no|nothing|nobody|none|without|neither|nor|cannot|can|could|would|might|may|must|should|shall|will|"
                            r"if|unless|whether|perhaps|maybe|until|as if|as though|almost|nearly|"
                            r"tries|try|trying|attempts?|offers?|wants?|means?|plans?|intends?|hopes?|ready|about|going|threatens?|"
                            r"seems?|pretends?|refuses?|declines?|fails?|begins?|starts?|reaches|asks?|demands?|expects?|"
                            r"says?|said|tells?|told|claims?|insists?|imagines?|dreams?|wish(?:es)?|denies|denied|rumou?r)\b|\?", re.I)


def _asserted_past(text: str, at: int) -> bool:
    """_done for a deed in the past: a memory ('you remember'), 'when', 'once', 'before' or 'had' no longer exempt it (the
    deed itself is what is checked); a negation, a condition, a plan, a report or a question still does."""
    starts = [m.end() for m in _CLAUSE_START.finditer(text, 0, at)]
    clause = text[(starts[-1] if starts else 0):at]
    if _NOT_DONE_PAST.search(clause):
        return False
    head = text[:at].lower()
    if re.match(r"\s*(?:if|unless|whether|perhaps|maybe|should|were\s+you|had\s+you)\b", head) or re.search(r"\b(?:would|could|might|if|unless)\b", head):
        return False
    return "?" not in text


# how a thing came to the PC, by the verb: the provenance methods that make it true
_ACQ = {"theft": ("stole|stolen|stealing|pickpocketed|pickpocketing|pilfered|pilfering|filched|filching|swiped|snatched|nicked|looted", {"theft"}),
        "purchase": ("bought|buying|purchased|purchasing", {"purchase"}),
        "loan": ("borrowed|borrowing", {"loan"}),
        "gift": ("gifted", {"gift", "inheritance", "care"}),
        "find": ("found|finding|discovered|unearthed", {"find", "pick_up"}),
        "craft": ("crafted|crafting|made|making|carved|carving|forged|forging|whittled|whittling|sewed|sewn|stitched|wove|woven|knitted|brewed|baked|built",
                  {"craft"}),
        "inheritance": ("inherited|inheriting", {"inheritance"}),
        "won": ("won|winning", set()),
        "wage": ("earned|earning", {"wage"})}
_WEAK = {"found", "finding", "discovered", "made", "making", "built", "won", "winning", "earned", "earning", "swiped", "snatched", "nicked",
         "baked", "brewed", "forged", "forging", "carved", "carving", "unearthed", "crafted", "crafting"}   # other senses: a thing must be named
# deeds done to someone, by the verb
_DEED = {"bribe": "bribed|bribing", "pay": "paid|paying", "give": "gave|giving|lent|lending|sold|selling",
         "harm": "attacked|attacking|stabbed|stabbing|wounded|wounding|hurt|hurting|struck|striking|hit|hitting|beat|beaten|beating|punched|"
                 "punching|injured|injuring|slashed|kicked|clubbed|maimed",
         "kill": "killed|killing|murdered|murdering|slew|slain|slaying",
         "rob": "robbed|robbing",
         "rescue": "rescued|rescuing|saved|saving|freed|freeing|spared|sparing|protected|defended",
         "betray": "betrayed|betraying|cheated|cheating|deceived|deceiving|tricked|swindled|wronged|framed|blackmailed|abandoned",
         "threaten": "threatened|threatening", "insult": "insulted|insulting|offended|shamed", "poison": "poisoned|poisoning",
         "kidnap": "kidnapped|kidnapping"}
_PASSIVE = {"given": "gift", "gifted": "gift", "lent": "loan", "left": "inheritance", "bequeathed": "inheritance", "sold": "purchase",
            "handed": "gift", "handmade": "craft", "looted": "theft"}
# the claim deeds and statement words that report each family
_DEED_WORDS = {"theft": {"theft", "stole", "steal", "stolen", "thief", "pickpocket", "pickpocketed", "loss"},
               "bribe": {"bribe", "bribed", "bribes", "bribery"}, "pay": {"paid", "pay", "payment"}, "give": {"gave", "gift", "given"},
               "harm": {"damage", "attack", "attacked", "hurt", "struck", "stabbed", "wounded", "beat", "assault", "assaulted", "hit"},
               "kill": {"murder", "murdered", "killed", "kill", "slew", "slain"}, "rob": {"theft", "robbed", "robbery", "stole", "thief"},
               "rescue": {"rescue", "rescued", "saved", "save", "freed", "spared", "protected", "defended"},
               "betray": {"betrayed", "betrayal", "cheated", "cheat", "fraud", "deceived", "tricked", "swindled", "false_report", "false_accusation", "framed"},
               "threaten": {"threat", "threatened", "threatening"}, "insult": {"insult", "insulted", "rude", "offended", "offence", "shamed"},
               "poison": {"poison", "poisoned"}, "kidnap": {"kidnap", "kidnapped"}}
for _f, (_v, _m) in _ACQ.items():
    _DEED_WORDS[_f] = _DEED_WORDS.get(_f, set()) | set(_v.split("|")) | _m
_FIGURATIVE = {"glance", "glances", "look", "looks", "peek", "kiss", "moment", "march", "show", "scene", "breath", "nap", "heart", "hearts",
               "attention", "heed", "mind", "respects", "visit", "price", "compliment", "compliments", "time", "minute", "second", "sleep",
               "wink", "word", "words", "chance", "lead", "pace", "way", "life", "trust", "respect", "favour", "favor", "smile", "laugh",
               "step", "steps", "chill", "fortune", "living", "keep", "name", "reputation", "bargain", "deal", "point", "fun", "dearly",
               "peace", "mistake", "face", "faces", "effort", "promise", "sense", "notice", "nod", "retreat", "road", "nerve", "silence",
               "feelings", "pride", "nothing", "anything", "little", "much", "more", "most", "sure", "certain", "use", "ground", "home",
               "rest", "yourself", "herself", "himself", "themselves", "plenty", "progress", "camp", "sounds", "sound", "noise", "decision",
               "choice", "start", "difference", "impression", "light", "hay", "amends", "sport", "eye", "eyes", "tongue", "lips", "breakfast",
               "ear", "ears", "hand", "hands", "thought", "thoughts", "shoulder", "voice", "support", "credence", "weight", "short"}
_PERSONS = {"daughter", "son", "wife", "husband", "child", "children", "boy", "girl", "man", "woman", "men", "women", "merchant", "guard",
            "guards", "watchman", "mother", "father", "brother", "sister", "stranger", "priest", "smith", "farmer", "widow", "king",
            "lord", "lady", "captain", "thief", "beggar", "innkeeper", "stallholder", "miller", "baker", "midwife", "fence", "traveller",
            "family", "villagers", "people", "someone", "everyone", "lad", "lass", "baby", "elder", "soldier", "noble", "apprentice",
            "master", "servant", "maid", "friend", "neighbour", "neighbor", "cousin", "him", "her", "them", "us"}
_DETS = {"a", "an", "the", "some", "your", "his", "her", "their", "its", "this", "that", "these", "those", "one", "two", "three", "few",
         "several", "another", "my", "our", "own"}
_NP_STOP = {"from", "for", "to", "at", "in", "on", "into", "onto", "off", "with", "by", "and", "or", "but", "when", "while", "as", "because",
            "since", "after", "before", "that", "which", "who", "last", "yesterday", "ago", "out", "back", "there", "here", "so", "than",
            "then", "now", "still", "once", "years", "days", "weeks", "is", "was", "were", "are", "be", "been", "has", "have", "had", "you",
            "away", "up", "down", "over", "under", "behind", "inside", "within", "upon", "without", "about", "through", "just", "again",
            "too", "all", "yet", "earlier", "today", "tonight", "long", "fair", "outright", "openly", "quietly", "cheap", "dear"}
_PRONOUN_OBJ = {"it", "them", "one", "this", "that", "these", "those"}

_V_ACQ = "|".join(v for v, _m in _ACQ.values())
_V_DEED = "|".join(_DEED.values())
_V_ALL = f"{_V_ACQ}|{_V_DEED}"
_LEAD = r"(?:had\s+|'d\s+|once\s+|already\s+|just\s+|really\s+|never\s+|ever\s+|\w+ly\s+)*"
_PAST = re.compile(rf"\byou\s+{_LEAD}(?P<v>{_V_ALL})\b"
                   rf"|\b(?P<lead>remember(?:s|ed)?|recall(?:s|ed)?|after|since|for|before|upon|having)\s+(?:you\s+|your\s+)?(?:\w+ly\s+)?(?P<g>{_V_ALL})\b"
                   rf"|\byou\s+(?:were|was|had\s+been)\s+(?P<pg>given|gifted|lent|left|bequeathed|sold|handed)\b"
                   rf"|\b(?P<pt>given|gifted|lent|left|bequeathed)\s+to\s+you\b"
                   rf"|\byour\s+(?P<adj>stolen|borrowed|purchased|bought|inherited|crafted|handmade|looted)\s+", re.I)
_GROUPS = ("v", "g", "pg", "pt", "adj")
_ATTRIB = (r"(?P<verb>knows|knew|believes|believed|suspects|suspected|thinks|thought|assumes|assumed|guesses|guessed|fears|feared|"
           r"(?:is|was|seems|feels)\s+(?:sure|certain|convinced|aware)|has\s+heard|had\s+heard|heard|hears|remembers|remembered|recalls|recalled|"
           r"has\s+learned|has\s+learnt|learned|learnt)")
_ATTRIB_END = re.compile(rf"\b{_ATTRIB}\s+(?:that\s+|of\s+|about\s+)?(?:(?:\w+\s+){{0,2}}?)$", re.I)
_ATTRIB_3P = re.compile(rf"\b{_ATTRIB}\s+(?:that\s+)?(?P<who>(?:the\s+|a\s+|an\s+)?[\w'-]+(?:\s+[\w'-]+){{0,2}}?)\s+(?:had\s+|once\s+)?(?P<dv>{_V_ALL})\b", re.I)
_FACTIVE = re.compile(r"^(?:knows|knew|is\s+aware|was\s+aware|remembers|remembered|recalls|recalled|has\s+learn|learned|learnt)", re.I)
_MEMORY = re.compile(r"^(?:remembers|remembered|recalls|recalled)", re.I)

# discoveries: hidden contents, a find, a lesson, a document's words
_CONTAINER = (r"(?:box|boxes|chest|casket|coffer|strongbox|lockbox|drawer|envelope|satchel|trunk|packet|parcel|pouch|cabinet|safe|"
              r"lining|hollow|cache|compartment)")        # closed things: an open crate, basket or barrel of wares is scenery
_FINDABLE = (r"(?:letter|note|report|map|ledger|document|scroll|page|diary|journal|book|deed|will|contract|list|message|sketch|record|receipt|"
             r"papers|paper|evidence|clue|proof|body|bones|blood|stain|footprint|track|coin|copper|silver|gold|key|ring|dagger|knife|purse|"
             r"pouch|jewel|gem|locket|amulet|necklace|brooch|token|vial|poison|seal|bundle|cache|stash|hoard|treasure|weapon|sword|trinket|"
             r"badge|passage|tunnel|compartment|hiding\s+place|trapdoor|secret)s?")
_DOC = r"(?:letter|note|report|ledger|document|scroll|page|diary|journal|deed|contract|message|record|receipt|papers|inscription|entry)"
_DISC = {
    "inside": re.compile(rf"\b(?:inside|within|in|under|beneath|behind|at\s+the\s+bottom\s+of)\s+(?:the|a|an|his|her|their|its|your|this|that)\s+"
                         rf"(?:[\w'-]+\s+){{0,2}}?{_CONTAINER}\b[^.;!?]{{0,30}}?(?:\byou\s+(?:find|discover|uncover|spot|see|notice|feel)|\b(?:lies|lie|lay|"
                         rf"sits|sit|rests|rest|waits|wait|nestles|nestle|is|are|was|were|hides|hide|sat)\b)\s+(?P<obj>[^.;!?]{{1,60}})", re.I),
    "contains": re.compile(rf"\b{_CONTAINER}\s+(?:holds|contains|hides|conceals|held|contained|turns\s+out\s+to\s+hold|is\s+full\s+of|is\s+stuffed\s+with)\s+"
                           rf"(?P<obj>[^.;!?]{{1,60}})", re.I),
    "find": re.compile(rf"\byou\s+(?:find|found|discover|discovered|uncover|uncovered|unearth|unearthed|turn\s+up|come\s+across|came\s+across|"
                       rf"stumble\s+(?:on|upon|across)|stumbled\s+(?:on|upon|across))\s+(?P<obj>(?:(?:a|an|the|some|two|three|several|a\s+few)\s+)?"
                       rf"(?:[\w'-]+\s+){{0,3}}?{_FINDABLE})\b", re.I),
    "hidden": re.compile(r"\byou\s+(?:find|found|discover|discovered|uncover|uncovered)\s+(?P<obj>(?:(?:a|an|the|some)\s+)?(?:[\w'-]+\s+){0,2}?"
                         r"(?:hidden|secret|concealed|buried|tucked|stashed|sewn|folded|sealed)\b[^.;!?,]{0,40})", re.I),
    "learn": re.compile(r"\byou\s+(?:learn|learned|learnt|discover|discovered|find\s+out|found\s+out|uncover|uncovered)\s+"
                        r"(?P<obj>(?:that|how|who|why|where|of|about)\b[^.;!?]{3,120})", re.I),
    "revealed": re.compile(r"\breveals?\s+(?P<obj>(?:that|a\s+hidden|a\s+secret|the\s+truth|the\s+name|the\s+contents|what|who)\b[^.;!?]{0,100})", re.I),
    "reads": re.compile(rf"\b{_DOC}s?\s+(?:reads|says|states|records|names|lists|mentions|declares|confirms|describes|accuses|proves|shows)\b"
                        rf"(?P<obj>[^.;!?]{{0,120}})|\byou\s+(?:read|reread)\s+(?P<obj2>(?:that|how|of|about|the\s+(?:name|names|words|line|entry|contents))\b[^.;!?]{{0,120}})",
                        re.I),
}
_NOTHING = re.compile(r"^\s*(?:only\s+)?(?:nothing|no\b|none|little|not\b|neither|nobody|no\s*one|empty|dust\b|cobwebs)", re.I)
_SENSORY = re.compile(r"^\s*(?:heavy|light|dusty|old|locked|sealed|shut|closed|rattl|cold|warm|damp|worn|battered|scratched|scuffed|empty\b|"
                      r"carved|painted|plain|stout|small|large|iron|banded|still|quiet|unopened|intact|well|too|very|quite|half)", re.I)
_CONTENT_STOP = _NP_STOP | _DETS | {"what", "how", "who", "why", "where", "of", "it", "he", "she", "they", "him", "them", "his", "hers",
                                    "you", "your", "a", "an", "the", "not", "no", "now", "will", "would", "did", "do", "does", "very"}


def _np(text: str, pos: int, limit: int = 4) -> list[str]:
    """The words of the noun phrase starting at `pos` (leading determiners dropped), up to a preposition, a clause or `limit`."""
    out: list[str] = []
    for w in re.findall(r"[a-z][a-z'-]*", text[pos:pos + 80].lower()):
        if w in _NP_STOP or len(out) >= limit:
            break
        if w in _DETS and not out:
            continue
        out.append(w)
    return out


def _np_before(text: str, at: int) -> list[str]:
    """'the bread (that) you bought': the noun right before the subject."""
    ws = re.findall(r"[a-z][a-z'-]*", text[max(0, at - 50):at].lower())
    while ws and ws[-1] in ("that", "which"):
        ws.pop()
    return [ws[-1]] if ws and ws[-1] not in _DETS and ws[-1] not in _NP_STOP and ws[-1] not in _PERSONS else []


def _stem(w: str) -> str:
    return re.sub(r"(?:'s|es|s)$", "", w) if len(w) > 3 else w


def _stems(ws) -> set[str]:
    return {_stem(w) for w in ws if w}


def _content(ws) -> set[str]:
    return _stems(w for w in ws if w not in _CONTENT_STOP and len(w) > 2)


def _family(word: str) -> str | None:
    w = word.lower()
    for f, (v, _m) in _ACQ.items():
        if w in v.split("|"):
            return f
    for f, v in _DEED.items():
        if w in v.split("|"):
            return f
    return _PASSIVE.get(w)


def _frame(sent: str, marks, at: int, pc: str):
    """The attribution an embedded deed sits in ('the guard believes [that] you ...'): (holder ids, verb) or None. The PC's
    own knowing ('you know you stole it') is no attribution."""
    f = _ATTRIB_END.search(sent[:at])
    if not f:
        return None
    holder = _subject(sent, marks, f.start())
    if not holder or pc in holder:
        return None
    return holder, f.group("verb")


def history_claims(sent: str, names, pc: str) -> list[dict]:
    """The P1-2/3/5 claims of one (unquoted) sentence: a discovery ('discovery'), a deed from the PC's past ('history': an
    acquisition by some method, or something done to someone), and what someone is said to know or believe ('belief').
    Same shape as claims_in's, with the deed's family as `rule`."""
    out = []
    marks = _mentions(sent, names)
    for rule, rx in _DISC.items():
        for m in rx.finditer(sent):
            at = m.start()
            if not _asserted_past(sent, at):
                continue
            if rule == "revealed" and not re.search(rf"\b(?:{_DOC}|{_CONTAINER}|lid|seal|opening|inside|contents|page|pages)s?\b", sent[:at], re.I):
                continue                                   # "her face reveals that ...": only an opened thing or a page reveals
            obj = next((m.group(g) for g in ("obj", "obj2") if g in rx.groupindex and m.group(g) is not None), "") or ""
            if _NOTHING.match(obj) or (rule in ("inside", "contains") and _SENSORY.match(obj)):
                continue                                   # "you find nothing", "the box is heavy and dusty": no contents named
            if rule == "inside" and re.match(r"\s*(?:you|your|yourself)\b", obj, re.I):
                continue
            if rule == "learn" and re.match(r"(?:that|how)\s+(?:you|your)\s+(?:are|were|feel|felt|need|must|should|can|could|have|had|'re)\b", obj, re.I):
                continue                                   # "you learn that you are tired": nothing hidden is learnt
            out.append({"kind": "discovery", "rule": rule, "actor": [pc], "other": [], "obj": sorted(_content(_words(obj))), "span": sent,
                        "at": at, "text": m.group(0)})
    for m in _PAST.finditer(sent):
        g = next(x for x in _GROUPS if m.group(x))
        verb, vat = m.group(g).lower(), m.start(g)
        if not _asserted_past(sent, vat):
            continue
        fam = _family(verb)
        if fam is None:
            continue
        frame = None
        if g == "g":
            lead = m.group("lead").lower()
            subj = _subject(sent, marks, m.start())
            if lead.startswith(("remember", "recall")):
                if subj and pc not in subj:
                    frame = (subj, lead)                   # "the innkeeper remembers you paying her"
            elif not re.search(r"\byou\b", sent, re.I):
                continue                                   # "after stealing it" with no 'you' anywhere: someone else's deed
        if frame is None and g in ("v", "pg"):
            frame = _frame(sent, marks, m.start(), pc)
        end = m.end()
        nxt = _CLAUSE_START.search(sent, end)
        tail_end = nxt.start() if nxt else len(sent)
        persons = set() if g == "pt" else {i for h in marks if end <= h[0] < min(tail_end, end + 60) and pc not in h[2] for i in h[2]}
        obj = [] if g == "pt" else _np(sent, end)
        if persons and obj:                                # "you bribed the guard": the guard is who, not what
            first = next(h for h in marks if end <= h[0] and pc not in h[2])
            if first[0] - end < 6:
                obj = _np(sent, first[1])
        if not obj or obj[0] in _PRONOUN_OBJ:
            pron = obj[0] if obj else None
            back = _np_before(sent, m.start()) if g in ("v", "pg", "pt") else []     # "the bread (that) you bought"
            obj = back or ([pron] if pron else [])
        objw = [w for w in obj if w not in _PRONOUN_OBJ and w not in _PERSONS]
        if (objw and objw[0] in _FIGURATIVE) or (set(obj) & _FIGURATIVE and not persons):
            continue                                       # "you stole a glance", "you paid attention", "you made your way"
        person = bool(persons) or bool(set(obj) & _PERSONS) or bool(re.match(r"\s+(?:him|her|them)\b", sent[end:], re.I))
        if verb in _WEAK and not (_stems(objw) & _stems(GOODS | set(re.findall(r"[a-z]+", _FINDABLE)))):
            continue                                       # "you made a face", "you found the inn crowded": no thing named
        if fam == "harm" and re.match(r"\s+(?:\w+\s+){0,2}?to\s+(?:the|it|a)\s+(?:last|first|punch|door|draw|bottom|top|finish|stall|counter)\b", sent[end:], re.I):
            continue                                       # "you beat her to the last loaf": a race, not a blow
        if fam == "rescue" and re.match(r"\s+(?:him|her|them|me|us)\s+(?:a|an|some|the|your|their|his|her)\s", sent[end:], re.I):
            continue                                       # "you saved her a seat": a thing kept for someone
        if fam in ("rescue", "betray", "threaten", "insult", "poison", "kidnap", "harm", "kill", "bribe", "rob") and not person:
            continue                                       # "you saved a few coins", "you hit the road": no one it was done to
        if fam == "give" and not (_stems(objw) & _stems(GOODS) or person):
            continue
        out.append({"kind": "belief" if frame else "history", "rule": fam, "actor": sorted(frame[0]) if frame else [pc],
                    "other": sorted(persons), "obj": sorted(set(objw)), "about": [pc], "verb": verb,
                    "frame": frame[1].lower() if frame else "", "span": sent, "at": m.start(), "text": m.group(0)})
    for m in _ATTRIB_3P.finditer(sent):                    # "the innkeeper believes the miller cheated her"
        who = m.group("who")
        if re.match(r"(?:you|your)\b", who, re.I) or not _asserted_past(sent, m.start()):
            continue
        holder = _subject(sent, marks, m.start())
        if not holder or pc in holder:
            continue
        about = {i for h in marks if m.start("who") <= h[0] < m.start("dv") for i in h[2]}
        fam = _family(m.group("dv"))
        if fam is None or not about:
            continue
        out.append({"kind": "belief", "rule": fam, "actor": sorted(holder), "other": [], "obj": [], "about": sorted(about),
                    "verb": m.group("dv").lower(), "frame": m.group("verb").lower(), "span": sent, "at": m.start(), "text": m.group(0)})
    return out


# ---------- the history view (validation only: the PC's live acquisitions and deeds, and what the people here hold) ----------

_HARM_SQL = ("SELECT DISTINCT ee2.entity_id FROM event e CROSS JOIN event_entity ee CROSS JOIN event_entity ee2 "   # from the (few)
             "WHERE e.kind='damage' AND ee.entity_id=? AND ee.seq=e.seq AND ee.role='actor' AND ee2.seq=e.seq "        # blows, not every
             "AND ee2.entity_id<>?")                                                                                  # event of the PC


@functools.lru_cache(maxsize=65536)
def _said_words(text) -> tuple[str, ...]:
    """The sorted content words of a claim's statement. A claim's wording never changes once made, and the history
    view reads the same statements every turn (soak 2026-11-25): worked out once per wording."""
    return tuple(sorted(_content(_words(text))))


def _belief_row(state: dict, holder: str, cid: str, stance: str) -> list | None:
    c = (state.get("claims") or {}).get(cid) or {}
    if not c:
        return None
    root = (state.get("claims") or {}).get(c.get("derived_from") or "") or {}
    return [holder, stance, c.get("truth") or "unknown", c.get("about") or "", c.get("deed") or "",
            list(_said_words(c.get("statement"))), list(_said_words(root.get("statement"))) if c.get("truth") == "false" else []]


def history(source, state: dict, pc: str, staged=(), db=None, holders=(), cap: int = 400) -> dict:
    """What the claim gate checks a deed from the PC's past against, and what the people here hold. Plain JSON, validation
    only (never sent to the model). `source` is the store (or a list of events) of the live history before this turn,
    `staged` this turn's events, `db` the index (its provenance and event_entity tables answer a long campaign cheaply).
    - acq: item word -> [[method, from]]: every live acquisition by the PC (provenance.rows; custody moves left out)
    - gave: [[to, method, item word]]: what the PC handed over, paid or bribed with
    - harmed: who the PC dealt a blow to; dead: who is dead
    - deeds: [[deed, [ids], words]]: true claims about the PC that carry a deed
    - pc_knows: the content words of each claim the PC holds (newest first)
    - beliefs: [[holder, stance, truth, about, deed, words, true version's words]] for `holders`, beliefs and town talk."""
    from . import knows as KW
    from . import provenance as PV
    rows: list[tuple] = []
    harmed: set[str] = set()
    if db is not None:
        clause, extra = source.live_clause("seq") if hasattr(source, "live_clause") else ("", [])
        for col in ("holder", "frm"):
            rows += [tuple(r) for r in db.execute(f"SELECT {','.join(PV.COLS)} FROM provenance WHERE {col}=?{clause} ORDER BY seq", (pc, *extra))]
        hc, hx = source.live_clause("e.seq") if hasattr(source, "live_clause") else ("", [])
        harmed |= {r[0] for r in db.execute(_HARM_SQL + hc, (pc, pc, *hx))}
    elif source is not None:
        evs = source.events() if hasattr(source, "events") else list(source)
        rows = [r for r in PV._live_rows(source) if pc in (r[3], r[4])]
        live = getattr(source, "live_seq", None)
        harmed |= {(e.get("payload") or {}).get("entity") for e in evs if e.get("kind") == "damage" and (live is None or live(e["seq"]))
                   and any(x.get("id") == pc and x.get("role") == "actor" for x in e.get("participants") or ())}
    seen = {r[1] for r in rows}
    for ev in staged or ():
        try:
            rows += [r for r in PV.rows(state, ev) if r[1] not in seen and pc in (r[3], r[4])]
        except (KeyError, TypeError, IndexError):
            pass
        if ev.get("kind") == "damage" and any(x.get("id") == pc and x.get("role") == "actor" for x in ev.get("participants") or ()):
            harmed.add((ev.get("payload") or {}).get("entity"))
    ents = state.get("entities") or {}
    acq: dict[str, list] = {}
    gave: list[list] = []
    for r in rows[-cap * 4:]:
        key, holder, frm, method = r[2], r[3], r[4], r[5]
        if holder == pc and method not in PV.CUSTODY - {"pick_up"}:
            for w in _item_words(state, key or ""):
                if [method, frm] not in acq.setdefault(w, []):
                    acq[w].append([method, frm])
        elif frm == pc and holder != pc and method not in ("stash", "put_down"):
            for w in _item_words(state, key or "")[:3] or [""]:
                if [holder, method, w] not in gave:
                    gave.append([holder, method, w])
    deeds, knows = [], []
    for cid, c in sorted((state.get("claims") or {}).items()):
        if c.get("about") == pc and c.get("truth") == "true" and c.get("deed"):
            deeds.append([c["deed"], sorted(v for v in (c.get("ids") or {}).values() if isinstance(v, str)), list(_said_words(c.get("statement")))])
    want = set(holders or ())
    beliefs: list[list] = []                               # only the first `cap` are returned: none is built past them
    for b in reversed(state.get("beliefs") or []):
        if len(knows) >= cap and len(beliefs) >= cap:
            break
        if b.get("valid_to") is not None:
            continue
        if b.get("holder_id") == pc and len(knows) < cap:
            c = (state.get("claims") or {}).get(b["claim_id"]) or {}
            if c:
                knows.append(list(_said_words(f"{c.get('statement', '')} {c.get('kind', '')}")))
        elif b.get("holder_id") in want and len(beliefs) < cap:
            row = _belief_row(state, b["holder_id"], b["claim_id"], b.get("stance") or "true")
            if row and (row[3] or row[4] or row[2] == "false"):
                beliefs.append(row)
    for h in sorted(want):                                 # talk that has reached their town (knows.py layer 3)
        if len(beliefs) >= cap:
            break
        for cid in sorted(KW.place_layer(state, h)):
            row = _belief_row(state, h, cid, "heard")
            if row and (row[3] or row[4] or row[2] == "false"):
                beliefs.append(row)
    dead = sorted(e for e, v in ents.items() if v.get("type") in ("npc", "pc") and v.get("status") == "dead")
    return {"acq": {k: v for k, v in sorted(acq.items())}, "gave": gave[-cap:], "harmed": sorted(x for x in harmed if x),
            "dead": dead, "deeds": deeds[-cap:], "pc_knows": knows, "beliefs": beliefs[:cap]}


def _item_words(state: dict, key: str) -> list[str]:
    """An item's name words without the small ones ('a wristwatch stopped at ten past four': wristwatch, stopped)."""
    ws = _obj_words(state, key)
    return [w for w in ws if w not in _CONTENT_STOP and len(w) > 2 and w not in ("one", "two", "three", "four", "five", "six", "seven", "eight",
                                                                                "nine", "ten", "past", "item")] or ws[:1]


def _found_facts(ev: dict, state: dict, pc: str) -> list[dict]:
    """What the PC found or learnt this turn (P1-2): a discover, a learn or tell to the PC (a place.feature's included), a
    thing picked up. Each fact's `obj` is the content words a discovery claim must share."""
    kind, p = ev.get("kind"), ev.get("payload") or {}
    claims = state.get("claims") or {}
    if kind == "discover" and p.get("entity") == pc:
        return [_fact(ev, "discover", who=[pc], obj=_words(p.get("itype")) or ["thing"])]
    if (kind == "learn" and p.get("entity") == pc) or (kind == "tell" and p.get("listener") == pc):
        c = claims.get(p.get("claim_id")) or {}
        return [_fact(ev, "discover", who=[pc], obj=sorted(_content(_words(f"{c.get('statement', '')} {c.get('kind', '')}"))) or ["thing"])]
    if kind == "alter" and p.get("op") == "take" and p.get("by") == pc:
        return [_fact(ev, "discover", who=[pc], obj=_obj_words(state, p.get("item") or "") or ["thing"])]
    return []


def _overlap(want: set[str], have) -> int:
    return len(want & _stems(have))


def _belief_ok(claim: dict, view: dict) -> bool:
    """X holds a belief that reports this deed (by its claim's deed or wording) about the one it names, with a stance that
    fits the verb ('believes', 'suspects': any stance but false; 'knows': true, and canon must agree)."""
    h = view.get("history") or {}
    fam, holders, about = claim["rule"], set(claim.get("actor") or ()), set(claim.get("about") or ())
    words = _DEED_WORDS.get(fam, set())
    ok = False
    for holder, stance, truth, ab, deed, ws, _tw in h.get("beliefs") or ():
        if holder not in holders or stance in ("false", "denies", "doubts"):
            continue
        if not (deed in words or deed.rstrip("s") in words or set(ws) & _stems(words) or set(ws) & words):
            continue
        if about and ab and ab not in about:
            continue
        if _FACTIVE.match(claim.get("frame") or "") and stance not in ("true", "believes") and truth != "true":
            continue
        if _FACTIVE.match(claim.get("frame") or "") and truth == "false":
            continue                                       # "X knows you did it" when the story is false: stated as fact
        ok = True
        break
    if ok:
        return True
    if _MEMORY.match(claim.get("frame") or "") and claim.get("about") == [view.get("pc")]:
        return _history_ok(dict(claim, kind="history"), view)    # "the innkeeper remembers you paying her": it happened
    return False


def _history_ok(claim: dict, view: dict) -> bool:
    """A deed from the PC's past against the PC's live history (P1-3)."""
    h = view.get("history") or {}
    pc, fam = view.get("pc"), claim["rule"]
    persons = set(claim.get("other") or ())
    objs = _stems(claim.get("obj") or ())
    words = _DEED_WORDS.get(fam, set())
    claimed = () if fam in _ACQ or fam in ("rob", "pay", "bribe", "give") else h.get("deeds") or ()   # a caught theft is no acquisition
    for deed, ids, ws in claimed:                          # a true claim about the PC with this deed
        if (deed in words or set(ws) & words or set(ws) & _stems(words)) and (not persons or not ids or persons & set(ids)):
            return True
    if fam in _ACQ or fam == "rob":
        methods = _ACQ["theft"][1] if fam == "rob" else _ACQ[fam][1]
        recs = [(m, f) for w, rs in (h.get("acq") or {}).items() if not objs or _stem(w) in objs for m, f in rs]
        if fam == "rob" or (fam == "theft" and persons and not objs):
            recs = [(m, f) for rs in (h.get("acq") or {}).values() for m, f in rs]
        return any(m in methods and (not persons or f in persons) for m, f in recs)
    if fam in ("pay", "bribe", "give"):
        for to, method, w in h.get("gave") or ():
            if persons and to not in persons:
                continue
            if fam == "bribe" and method != "bribe":
                continue
            if fam == "give" and objs and _stem(w) not in objs and not (objs & COIN and w in COIN):
                continue
            return True
        return False
    if fam == "harm":
        return bool(set(h.get("harmed") or ()) & persons) if persons else bool(h.get("harmed"))
    if fam == "kill":
        dead = set(h.get("dead") or ()) & set(h.get("harmed") or ())
        return bool(dead & persons) if persons else bool(dead)
    return False                                           # rescued, betrayed, threatened ...: only a claim about the PC carries it


def _discovery_ok(claim: dict, view: dict) -> bool:
    """A find, a lesson or a document's words (P1-2): this turn's discover/learn/tell to the PC, or what the PC already
    holds or knows, sharing the thing's words."""
    want = set(claim.get("obj") or ())
    need = 1 if claim["rule"] in ("find", "inside", "contains", "hidden") else min(2, max(1, len(want)))
    found = [f for f in view.get("facts") or () if f["kind"] == "discover"]
    if not want:
        return bool(found)
    if view.get("stated") and _overlap(want, view["stated"]) >= max(1, -(-3 * len(want) // 5)):
        return True                                        # the scene's own beats or plans state it
    for f in found:
        if _overlap(want, f.get("obj") or ()) >= need:
            return True
    if claim["rule"] in ("find", "inside", "contains", "hidden") and _overlap(want, view.get("held") or ()) >= 1:
        return True
    h = view.get("history") or {}
    if claim["rule"] in ("find", "inside", "contains", "hidden") and _overlap(want, h.get("acq") or ()) >= 1:
        return True
    return any(_overlap(want, ws) >= need for ws in h.get("pc_knows") or ())


def _false_as_fact(unquoted: str, view: dict, names) -> list[dict]:
    """C10: a false story someone here believes, told by the narration as plain history: most of its words, more of them
    than of the true version, and no 'X believes / says / the rumour is' to frame it."""
    h = view.get("history") or {}
    rows = [r for r in h.get("beliefs") or () if r[2] == "false" and len(r[5]) >= 3]
    if not rows or re.search(rf"\b{_ATTRIB}\b|\b(?:says?|said|claims?|claimed|rumou?rs?|talk|tale|story|stories|gossip|whisper|word\s+is|they\s+say|"
                             r"insists?|swears?|accuses?|accused|blames?|blamed|supposedly|allegedly|apparently)\b", unquoted, re.I):
        return []
    have = _content(_words(unquoted))
    out = []
    for holder, _st, _t, _ab, _d, ws, tw in rows:
        hit = len(have & set(ws))
        if hit >= 3 and hit >= 0.6 * len(ws) and hit > len(have & set(tw)) and _asserted_past(unquoted, len(unquoted)):
            out.append({"kind": "belief", "rule": "false_as_fact", "actor": [holder], "other": [], "obj": sorted(have & set(ws)),
                        "span": unquoted, "at": 0, "text": unquoted})
    return out[:1]


def _hist_supported(claim: dict, view: dict) -> str | None:
    kind = claim["kind"]
    if kind == "discovery":
        return "discovery" if _discovery_ok(claim, view) else None
    if kind == "history":
        return "history" if _history_ok(claim, view) else None
    if kind == "belief":
        return "belief" if claim["rule"] != "false_as_fact" and _belief_ok(claim, view) else None
    return None


def check_sentence(sent: str, unquoted: str, view: dict, names) -> list[dict]:
    """The unsupported mechanical claims of one sentence (each with the claim's kind), [] when it stands."""
    out = []
    for cl in claims_in(unquoted, names, view.get("pc", "")) + _false_as_fact(unquoted, view, names):
        if supported(cl, view) is None:
            out.append(cl | {"span": sent})
    return out


def detail_claims(owner_name: str, key: str, value: str, view: dict, refs: list[dict] = (), pc_names=()) -> list[dict]:
    """P1-1a: the mechanical claims a narrated `[detail owner] key=value` makes, read as sentences about its owner ("The door
    is now barred.", "Bodsus's apron is ...", "Bodsus ..."). Each sentence goes through check_sentence against the turn's
    catalogue (`view`): an unsupported claim is invented. A supported one is returned too (marked `supported`): a detail is a
    standing look or feature, and a change the turn's events carry is the event's to record, never a description's."""
    pc = view.get("pc", "")
    names = people(refs, pc, pc_names, view.get("people"))
    out = []
    for text in (f"The {key} is {value}.", f"{owner_name}'s {key} is {value}.", f"{owner_name} {value}."):
        for sent, plain in split_sentences(text):
            bad = check_sentence(sent, plain, view, names)
            out += bad + [cl | {"span": sent, "supported": True} for cl in claims_in(plain, names, pc)
                          if not any(b["rule"] == cl["rule"] and b["at"] == cl["at"] for b in bad)]
    return out


def check(segs: list, view: dict, refs: list[dict], pc_names=(), stated: str = "") -> list:
    """Blocking findings for model narration sentences (narrate, texture, stop) that assert a mechanical change no staged
    event of that kind, with the same people, carries. An empty view (a contract built without the turn's events, as by a
    unit test or an old stored contract) checks nothing. `stated` is what the scene's beats, plans, context and memories
    say (never earlier narration): a lesson or a find they state may be retold (P1-2)."""
    from . import prose as P
    if not view or not view.get("pc"):
        return []
    if stated:
        view = dict(view, stated=sorted(_content(_words(stated))))
    names = people(refs, view["pc"], pc_names, view.get("people"))
    out = []
    for i, sg in enumerate(segs):
        if getattr(sg, "source", "") != "model" or sg.kind not in ("narrate", "texture", "stop"):
            continue
        for sent, plain in split_sentences(sg.text):
            bad = check_sentence(sent, plain, view, names)
            if bad:
                kinds = sorted({b["kind"] for b in bad})
                out.append(P.Finding(FINDING, "block", i, f"{'/'.join(kinds)}: {sent[:80]}", span=sent))
    return out


def asserts_change(text: str, view: dict | None, refs: list[dict] = (), pc_names=()) -> bool:
    """Whether a line of colour (an ambient line, a texture pack line) asserts an unsupported mechanical change. With no
    view, any detected claim counts: colour is never allowed to say something changed."""
    v = view if view and view.get("pc") else {"pc": "PC", "facts": []}
    names = people(list(refs), v["pc"], pc_names, v.get("people"))
    return any(check_sentence(s, u, v, names) for s, u in split_sentences(text))


# ---------- priority 4: who does what to whom (agent and patient), without a parser ----------
# The regex rules above read the PC's side of a change. Between other people the agent and the patient matter: "Meldte watches as
# the guard strikes Ald" is the guard's blow, "The key is handed to you by Ald" is Ald's gift, "Meldte, not Ald, killed the guard"
# is Meldte's deed, "He hands her the key" is the he's to the she. A clause opens after ", as before after because although though
# while and"; a contrast ", not Y," is struck out; a passive reads its agent after "by" and its recipient after "to". Modal, reported,
# negated and conditional clauses are no deed (the same `_done` as every rule). Vocabulary: rules/integrity.json roles.
_RO = json.loads((ROOT / "rules" / "integrity.json").read_text())["roles"]
_GIVE_ACT = "|".join(sorted(_RO["give_active"], key=len, reverse=True))
_GIVE_PASS = "|".join(sorted(_RO["give_passive"], key=len, reverse=True))
_HARM_ACT = "|".join(sorted(_RO["harm_active"], key=len, reverse=True))
_HARM_PASS = "|".join(sorted(_RO["harm_passive"], key=len, reverse=True))
_KILL_W = set(_RO["kill"])
_CONTRAST = re.compile(r",\s*not\s+(?:the\s+)?[\w' -]{1,30}?,\s*", re.I)
_ROLE_CLAUSE = re.compile(r"[,;:]|\b(?:and|but|while|then|so|as|before|after|because|although|though|whereupon)\b", re.I)
_R_GIVE = re.compile(rf"\b(?:{_GIVE_ACT})\b", re.I)
_R_GIVE_P = re.compile(rf"(?P<obj>{_GOOD})\s+(?:is|was|has\s+been|gets|got)\s+(?:{_GIVE_PASS})\b", re.I)
_R_HARM = re.compile(rf"\b(?:{_HARM_ACT})\b", re.I)
_R_HARM_P = re.compile(rf"\b(?:is|was|has\s+been|gets|got)\s+(?:{_HARM_PASS})\b", re.I)
_POSSESSIVES = ("his", "her", "their", "your", "its", "him", "them")
_PRONOUN_WORDS = set(_POSSESSIVES) | set(_PRONOUNS) | {"you", "yours", "yourself"}


def _head_subject(sent: str, marks, at: int) -> set[str]:
    """The person who opens the clause the verb at `at` sits in (clauses cut at `_ROLE_CLAUSE`), else nobody."""
    st = ([0] + [m.end() for m in _ROLE_CLAUSE.finditer(sent, 0, at)])[-1]
    for h in marks:
        word = sent[h[0]:h[1]].lower()
        if word.endswith("'s") or word in _POSSESSIVES:
            continue
        if st <= h[0] < at and _LEADIN.match(sent[st:h[0]]):
            return set(h[2])
    return set()


def _mark_in(marks, lo: int, hi: int) -> set[str]:
    return next((set(h[2]) for h in marks if lo <= h[0] <= hi), set())


def _goods_name(g: str) -> str:
    g = g.lower()
    return g if g in GOODS else re.sub(r"s$", "", g)


def roles_claims(sent: str, names, pc: str) -> list[dict]:
    """Gift and blow claims with the right agent and patient: `actor` does it, `other` receives it or suffers it. A killing verb
    also claims the victim's death (claim kind 'death' with the victim in `actor`, as the death rule has it)."""
    s = _CONTRAST.sub(" ", sent)
    marks = _mentions(s, names)
    out: list[dict] = []

    def done(at: int) -> bool:
        return _done(s, at) and not _HEARSAY.search(s[:at])

    def claim(kind, rule, actor, other, obj, m):
        out.append({"kind": kind, "rule": rule, "actor": sorted(actor), "other": sorted(other), "obj": obj, "span": sent, "at": m.start(), "text": m.group(0)})

    for m in _R_GIVE.finditer(s):
        if not done(m.start()):
            continue
        actor = _head_subject(s, marks, m.start())
        nxt = _ROLE_CLAUSE.search(s, m.end())
        end = nxt.start() if nxt else len(s)
        g = re.search(rf"{_DET}{_ADJ}(?P<obj>{_GOOD})\b", s[m.end():end], re.I)
        if not g or not actor:
            continue
        gs = m.end() + g.start("obj")
        recip = _mark_in([h for h in marks if h[0] < gs], m.end(), m.end() + 4)                       # "hands her the key"
        if not recip:
            to = re.search(r"\b(?:to|toward|towards)\s+", s[m.end() + g.end():end], re.I)
            if to:
                p0 = m.end() + g.end() + to.end()
                recip = _mark_in(marks, p0, p0 + 6)                                                    # "slides a coin across the bar to the smith"
        if recip and actor != recip and pc not in recip:        # a gift to the PC is the `to_pc` rule's
            claim("transfer", "give3", actor, recip, [_goods_name(g.group("obj"))], m)
    for m in _R_GIVE_P.finditer(s):
        if not done(m.start()):
            continue
        by, to = re.search(r"\bby\s+", s[m.end():], re.I), re.search(r"\bto\s+", s[m.end():], re.I)
        actor = _mark_in(marks, m.end() + by.end(), m.end() + by.end() + 6) if by else set()
        recip = _mark_in(marks, m.end() + to.end(), m.end() + to.end() + 6) if to else set()
        if actor and recip and actor != recip:
            claim("transfer", "give3", actor, recip, [_goods_name(m.group("obj"))], m)
    for m in _R_HARM.finditer(s):
        if not done(m.start()):
            continue
        actor = _head_subject(s, marks, m.start())
        victim = _mark_in([h for h in marks if not re.match(r"(?:his|her|their|your|its)\b", s[h[0]:h[1]], re.I)], m.end(), m.end() + 12)
        word = next((s[h[0]:h[1]] for h in marks if m.end() <= h[0] <= m.end() + 12), "").lower()
        if actor and victim and actor != victim and word not in _PRONOUN_WORDS and pc not in victim:    # "hits you with a look": no blow
            claim("harm", "harm3", actor, victim, [], m)
            if m.group(0).lower() in _KILL_W:
                claim("death", "death", victim, [], [], m)
    for m in _R_HARM_P.finditer(s):
        if not done(m.start()):
            continue
        victim = _head_subject(s, marks, m.start())
        by = re.match(r"\s+(?:\w+\s+)?by\s+", s[m.end():], re.I)
        actor = _mark_in(marks, m.end() + by.end(), m.end() + by.end() + 6) if by else set()
        if victim and actor and victim != actor:
            claim("harm", "harm3", actor, victim, [], m)
            if re.search(rf"\b(?:{'|'.join(_KILL_W)})\b", m.group(0), re.I):
                claim("death", "death", victim, [], [], m)
    return out
