"""Language, comprehension and customs (docs/systems/42_language_and_customs.md).

The PC woke up speaking the common tongue of the starting city; nobody knows why. Settlements two or more roads
away speak a regional tongue generated from the seed. Innkeepers, traders and others who deal with travellers
also speak the common tongue (owner decision).

Comprehension is filtered on the structured speech plan, in code, before the narrator sees anything:
* rank 0: the kind of reply, its tone, and at most two words the PC knows (with their meaning); nothing is learned;
* rank 1 (gist): the topic, numbers and names; claims arrive at half confidence, and some are misheard;
* rank 2 (working): the content; rank 3 (fluent): everything.
The narrator is given only what the PC understood, so it cannot leak the rest. Foreign words come only from the
seed's lexicon. Mishearing is deterministic and fair: it needs a confusable word in the claim, and never touches a
word the PC knows. The result is a derived, false claim (as with rumour drift, phase 35).

Learning has four routes: conversation practice, immersion, lessons from a bilingual person, and words learned by
hearing them used. Customs are typed norms detected from intent and events. The first breach of a norm in a town is
forgiven with an explanation (foreigner's grace). Customs are learned by being told, by asking, and by watching
people. An apology right after a breach repairs half the damage.
"""
from __future__ import annotations

import json
import random
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LG = json.loads((ROOT / "rules" / "language.json").read_text())
REFUSE_RE, HAGGLE_RE, CUSTOM_RE, SORRY_RE = (re.compile(LG[k], re.I) for k in ("refuse_words", "haggle_words", "custom_ask", "apology_words"))
COMMON = "common"


# ---------- tongues and who speaks them ----------

@lru_cache(maxsize=32)
def _areas(seed: str, region_json: str) -> tuple[str, dict]:
    from . import names as NM
    from . import region as R
    region = json.loads(region_json)
    start = R.starting_city(region)["id"]
    hops, frontier = {start: 0}, [start]
    while frontier:
        s = frontier.pop(0)
        for nb, _ in R.neighbors(region, s):
            if nb not in hops:
                hops[nb] = hops[s] + 1
                frontier.append(nb)
    far = [s for s, h in hops.items() if h >= LG["foreign_from_hops"]]
    if not far and len(hops) > 1:
        top = max(hops.values())
        far = [s for s, h in hops.items() if h == top]
    cult = NM.derive_culture(seed, "tongue:far")
    name = NM.place_name(random.Random(f"{seed}:tongue-name"), cult)
    return name, {s: ("far" if s in far else COMMON) for s in hops}


def tongue_info(region: dict, seed) -> tuple[str, dict]:
    return _areas(str(seed), json.dumps(region, sort_keys=True))


def tongue_name(region: dict, seed, lang: str) -> str:
    return LG["common"] if lang == COMMON else tongue_info(region, seed)[0]


def area_of(region: dict, seed, loc: str | None) -> str:
    from .world import _settlement
    s = _settlement(region, loc or "")
    return tongue_info(region, seed)[1].get(s, COMMON) if s else COMMON


def speaks(npc: dict, region: dict, seed) -> set[str]:
    native = area_of(region, seed, npc.get("home_loc") or npc.get("loc"))
    out = {native}
    if (npc.get("role") or "") in LG["bilingual_roles"]:
        out.add(COMMON)
    return out


def used_with_pc(state: dict, region: dict, seed, npc_id: str) -> str:
    """The tongue someone uses with the PC: the common tongue if they have it, else their own."""
    s = speaks(state["entities"][npc_id], region, seed)
    return COMMON if COMMON in s else sorted(s)[0]


# ---------- the PC's skill ----------

def points(pc: dict, lang: str) -> int:
    return 10 ** 6 if lang == COMMON else (pc.get("languages") or {}).get(lang, 0)


def rank(pc: dict, lang: str) -> int:
    p = points(pc, lang)
    return max(i for i, need in enumerate(LG["rank_points"]) if p >= need)


@lru_cache(maxsize=16)
def lexicon(seed: str, lang: str) -> dict[str, str]:
    """concept -> word, deterministic per seed and tongue, all distinct."""
    from . import names as NM
    cult = NM.derive_culture(seed, f"tongue:{lang}")
    out, used = {}, set()
    lo, hi = LG["lexicon_syllables"]
    for c in LG["concepts"]:
        rng = random.Random(f"{seed}:lex:{lang}:{c}")
        for _ in range(20):
            w = NM.word(rng, cult, rng.randint(lo, hi)).lower()
            if w not in used and len(w) >= 2:
                break
        used.add(w)
        out[c] = w
    return out


def known_words(pc: dict, lang: str) -> list[str]:
    return list((pc.get("words") or {}).get(lang, []))


def concepts_in(text: str) -> list[str]:
    low = re.findall(r"[a-z]+", (text or "").lower())
    have = set(LG["concepts"])
    return [w for w in dict.fromkeys(low) if w in have]


# ---------- the comprehension filter ----------

def filtered(plan: dict, r: int, lang: str, name: str, seed, pc: dict) -> dict:
    """What the narrator may be told of a plan spoken in `lang` to a PC of rank r."""
    if r >= 3:
        return plan
    out = {k: plan[k] for k in ("speaker", "act", "mood", "stance", "voice") if k in plan}
    out |= {"foreign": name, "rank": LG["rank_names"][r]}
    lex = lexicon(str(seed), lang)
    if r == 0:
        known = [c for c in concepts_in(plan.get("say", "")) if c in known_words(pc, lang)][:LG["rank0_words"]]
        out["act"] = "foreign_" + plan.get("act", "speech")
        out["say"] = (f"speaks in {name}, which the PC does not understand; render only tone and gesture"
                      f" ({LG['act_families'].get(plan.get('act', ''), 'a reply')})" +
                      (f"; the PC catches the words {', '.join(repr(lex[c]) + ' (' + c + ')' for c in known)}" if known else ""))
        out["words"] = [lex[c] for c in known]
        out["max_words"] = 4
        return out
    if r == 1:
        nums = re.findall(r"\b\d+\b", plan.get("say", ""))
        topic = plan.get("topic", "")
        out["say"] = (f"speaks in {name}; only the gist reaches the PC: {LG['act_families'].get(plan.get('act', ''), 'a reply')}"
                      + (f" about {topic}" if topic else "") + (f"; numbers heard: {', '.join(nums)}" if nums else ""))
        out["max_words"] = min(10, plan.get("max_words", 10))
        return out
    out |= {k: plan[k] for k in ("say", "topic", "max_words", "introduce", "name", "term", "claims", "decision", "offer") if k in plan}
    return out


def misheard(state: dict, cid: str, seed, pc: dict, lang: str) -> str | None:
    """The statement as misheard at gist level, or None. Deterministic per (seed, claim); needs a confusable word the
    PC does not know in the tongue."""
    from .world import _rand
    c = state["claims"][cid]
    if _rand(seed, "misgloss", cid) >= LG["misgloss_chance"]:
        return None
    text = c["statement"]
    known = set(known_words(pc, lang))
    for a, b in LG["confusables"]:
        for x, y in ((a, b), (b, a)):
            if x in known or y in known:
                continue
            m = re.search(rf"\b{re.escape(x)}\b", text, re.I)
            if m:
                return text[:m.start()] + y + text[m.end():]
    return None


def understands_request(said_act: str, r: int) -> bool:
    return r >= 1 or said_act in LG["understands_at_rank0"]


# ---------- customs ----------

def customs_for(area: str) -> list[dict]:
    return [c for c in LG["customs"] if c["area"] == "all" or (c["area"] == "foreign" and area != COMMON)]


def custom_claim(state: dict, norm: str, area: str) -> str | None:
    return next((k for k, c in sorted(state.get("claims", {}).items()) if c.get("kind") == "custom" and c.get("custom") == norm
                 and c.get("area") == area), None)


def knows_custom(state: dict, pc: str, norm: str, area: str) -> bool:
    cid = custom_claim(state, norm, area)
    return bool(cid) and any(b["holder_id"] == pc and b["claim_id"] == cid and b["valid_to"] is None for b in state.get("beliefs", []))


def known_customs(state: dict, pc: str, area: str | None = None) -> list[dict]:
    held = {b["claim_id"] for b in state.get("beliefs", []) if b["holder_id"] == pc and b["valid_to"] is None}
    return [c for k, c in sorted(state.get("claims", {}).items()) if k in held and c.get("kind") == "custom"
            and (area is None or c.get("area") == area)]


def breaches(w, it, out, area: str, utterances=lambda a, b: []) -> list[tuple[dict, str]]:
    """(norm, npc) for each custom the PC's action broke, judged from intent and outcome, never from prose.
    `utterances(a, b)` gives recent words between two people (the store's utterance index)."""
    st, pc = w.state, w.pc
    found = []
    target = it.targets[0] if it.targets else None
    npc = st["entities"].get(target or "", {})
    if npc.get("type") != "npc" and out.verb != "buy":
        return []
    from .lifecourse import LC, age
    from .world import _settlement
    for c in customs_for(area):
        d = c["detector"]
        if d == "no_greeting" and out.verb == "talk" and it.speech and npc and area_of(w.region, w.seed, npc.get("home_loc") or npc.get("loc")) == area:
            greeted = re.search(r"\b(?:hello|hi|good (?:morning|day|evening)|greetings|well met)\b", it.speech, re.I) or \
                any(word in it.speech.lower().split() for word in [lexicon(str(w.seed), area).get(g) for g in ("hello",)] if word)
            spoke_today = any(u.get("speaker") == pc and u["t"] // 1440 == w.now // 1440 for u in utterances(pc, target))
            if not greeted and not spoke_today:
                found.append((c, target))
        elif d == "no_haggle" and out.verb == "buy" and out.success:
            seller = next((p["id"] for e in out.events if e["kind"] == "transfer" for p in e["participants"] if p["role"] != "actor"), None)
            haggled = seller and any(u.get("speaker") == pc and HAGGLE_RE.search(u.get("text", "")) and w.now - u["t"] < 120
                                     for u in utterances(pc, seller))
            if seller and not haggled and area_of(w.region, w.seed, st["entities"][seller].get("home_loc")) == area:
                found.append((c, seller))
        elif d == "elder_first_name" and out.verb == "talk" and it.speech and npc.get("short") and \
                age(npc, w.seed, w.now // 1440) >= LC["elder_at"] and re.search(rf"\b{re.escape(npc['short'])}\b", it.speech):
            found.append((c, target))
        elif d == "gift_taboo" and out.verb == "give" and it.itype in c.get("taboo", []) and out.success is not False:
            found.append((c, target))
        elif d == "refuse_host" and out.verb == "talk" and it.speech and REFUSE_RE.search(it.speech) and \
                (npc.get("role") or "") in ("innkeeper",) and _settlement(w.region, npc.get("loc") or "") == _settlement(w.region, st["entities"][pc]["loc"]):
            found.append((c, target))
    return found


# ---------- learning ----------

def _ev(kind, payload, changes, pc, summary):
    from . import mechanics as M
    return M.ev(kind, payload, changes=changes, participants=[(pc, "actor")], summary=summary, visibility="private")


def _pts_change(pc: dict, pid: str, lang: str, n: int, cap: int | None = None):
    have = (pc.get("languages") or {}).get(lang)
    new = (have or 0) + n if cap is None else min(cap, (have or 0) + n)
    return (pid, f"languages.{lang}", "set", have, new) if new != (have or 0) else None


def anchored() -> set[str]:
    """Words whose meaning code knows when they are used: goods, greetings, numbers."""
    from .world import ECON
    nums = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen",
            "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty", "hundred"}
    return {c for c in LG["concepts"] if c in set(ECON["prices_copper"]) | set(LG["greetings"]) | nums | {"coin", "copper", "price"}}


def practice_events(w, lang: str, plan: dict) -> list[dict]:
    """A conversation in the tongue: a practice point (capped per day) and words heard where their meaning is plain."""
    pc = w.ent(w.pc)
    day = w.now // 1440
    ch = []
    pd = (pc.get("practice_day") or {}).get(lang)
    n = pd[1] if pd and pd[0] == day else 0
    if n < LG["practice_daily_cap"]:
        c = _pts_change(pc, w.pc, lang, LG["practice_points"])
        if c:
            ch += [c, (w.pc, f"practice_day.{lang}", "set", pd, [day, n + 1])]
    act_words = {"greet": ["hello"], "introduce": ["hello"], "farewell": ["goodbye"], "acknowledge": ["thanks"]}.get(plan.get("act", ""), [])
    heard = [x for x in concepts_in(plan.get("say", "")) + act_words if x in anchored()]
    counts = dict(((pc.get("heard") or {}).get(lang) or {}))
    words = known_words(pc, lang)
    new_words = list(words)
    for x in dict.fromkeys(heard):
        if x in new_words:
            continue
        counts[x] = counts.get(x, 0) + 1
        if counts[x] >= LG["exposure_to_learn"]:
            new_words.append(x)
    if heard and counts != ((pc.get("heard") or {}).get(lang) or {}):
        ch.append((w.pc, f"heard.{lang}", "set", (pc.get("heard") or {}).get(lang), counts))
    if new_words != words:
        ch.append((w.pc, f"words.{lang}", "set", (pc.get("words") or {}).get(lang), new_words))
    return [_ev("language", {"entity": w.pc, "lang": lang, "route": "practice"}, ch, w.pc, "the PC practises a tongue")] if ch else []


def lesson(w, npc_id: str, said: str):
    """'Teach me <tongue>': a bilingual person gives a paid lesson, up to working knowledge."""
    from . import mechanics as M
    st, pc = w.state, w.pc
    if not re.search(r"\bteach me\b.*\b(?:tongue|language|words|speak|" + "|".join(
            re.escape(n.lower()) for n in {tongue_info(w.region, w.seed)[0]}) + r")\b", said.lower()):
        return None
    npc = st["entities"][npc_id]
    tongues = speaks(npc, w.region, w.seed)
    lang = next((x for x in sorted(tongues) if x != COMMON), None)
    if not lang or COMMON not in tongues:
        return "refuse", "has no common tongue to teach through", []
    me = st["entities"][pc]
    cap = LG["rank_points"][LG["lesson_max_rank"]]
    if points(me, lang) >= cap:
        return "refuse", "says the PC needs living practice now, not lessons", []
    price = LG["lesson_price"]
    copper = me.get("inventory", {}).get("copper", 0)
    if copper < price:
        return "refuse", f"would teach for {price} copper, which the PC does not have", []
    theirs = npc.get("inventory", {}).get("copper")
    return "teach_language", f"gives a short lesson in {tongue_name(w.region, w.seed, lang)} for {price} copper", [
        M.ev("transfer", {"itype": "copper", "qty": price, "from": pc, "to": npc_id, "for": "lesson", "method": "sale"}, minutes=1,   # a lesson sold
             changes=[(pc, "inventory.copper", "inc", copper, copper - price), (npc_id, "inventory.copper", "inc", theirs, (theirs or 0) + price)],
             participants=[(pc, "actor"), (npc_id, "target")], summary="the PC pays for a lesson", loc=me["loc"]),
        _ev("language", {"entity": pc, "lang": lang, "route": "lesson"}, [_pts_change(me, pc, lang, LG["lesson_points"], cap)], pc, "a lesson")]


def explain_custom(w, npc_id: str, said: str):
    """Asking about the ways here: the person explains one custom the PC does not know yet."""
    from . import mechanics as M
    if not CUSTOM_RE.search(said or ""):
        return None
    st = w.state
    area = area_of(w.region, w.seed, st["entities"][w.pc]["loc"])
    todo = [c for c in customs_for(area) if not knows_custom(st, w.pc, c["id"], area)]
    if not todo:
        return "answer", "has nothing to add about local ways; the PC seems to know them", [], []
    c = todo[0]
    cid = custom_claim(st, c["id"], area)
    events = []
    if not cid:
        cid = f"CLM-{1 + max([int(k.split('-')[1]) for k in st.get('claims', {})] or [0]):06d}"
        events.append(M.ev("claim", {"id": cid, "statement": c["statement"], "truth": "true", "sensitivity": "public", "kind": "custom",
                                     "custom": c["id"], "area": area}, summary="a custom", visibility="private"))
    if not any(b["holder_id"] == npc_id and b["claim_id"] == cid and b["valid_to"] is None for b in st.get("beliefs", [])):
        events.append(M.ev("learn", {"entity": npc_id, "claim_id": cid, "route": "innate"}, participants=[(npc_id, "actor")],
                           summary="local ways", visibility="private"))
    return "explain_custom", f"explains a local custom: {c['statement']}", events, [cid]
