"""Scene craft (phase 50, docs/systems/50_scene_craft.md): film-practice craft for how a scene is staged and told.

PRESENTATION ONLY. Nothing here writes or alters an event, the projector, the seed or the store. Every piece reads canon
(the clock and weather, the place's own features, who is present and their timetable, the chronicle, open obligations)
and shapes what the narrator is SHOWN (a beat's fact and plain sentence, the scene card, the cached campaign block) or
tidies what it WROTE (a sentence split, a sentence that contradicts a fixed look). No piece adds a model call.

Each piece has its own switch in rules/scenecraft.json (`CFG[name]["enabled"]`); off means the engine behaves as it did
before this phase. The file and this module are presentation inputs (narration.PRESENTATION_INPUTS), so a scene records
which craft it was written under. Everything is a pure function of (seed, state, recent scene metadata): replaying the
same turns tells the same scenes.
"""
from __future__ import annotations

import functools
import json
import re
from dataclasses import replace
from pathlib import Path

from . import calendar as cal
from . import prose as P
from . import variety as V

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "rules" / "scenecraft.json").read_text())
STRICT = False                                           # tests set it: a craft bug then fails the turn instead of being swallowed


def enabled(name: str) -> bool:
    return bool((CFG.get(name) or {}).get("enabled"))


def _choose(options: list[str], key: str, used: list) -> str:
    """Deterministic choice among variants: the first from a stable hash start that no recent arrival used; when all were
    used, the least recently used (variety's own hash, so the order is never the alphabet)."""
    start = V._h(key) % len(options)
    order = options[start:] + options[:start]
    for o in order:
        if o not in used:
            return o
    last = {o: max((i for i, u in enumerate(used) if u == o), default=-1) for o in order}
    return min(order, key=lambda o: (last[o], order.index(o)))


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _recent_slots(game, kind: str, n: int) -> list[dict]:
    """The slot choices of the last `n` scenes that recorded `kind` (oldest first), read from scene metadata."""
    out = []
    for r in game.store.recent_scenes(80):
        sc = (r.get("meta") or {}).get("scenecraft") or {}
        if sc.get(kind):
            out.append(sc[kind])
    return out[-n:]


# ---------- idea 2 of the film research: the establishing shot on arrival ----------

def _doing(game, staged: dict, npc: dict, here: dict, now: int, key: str, used: list) -> str:
    """What this present person is doing now, from the timetable (place.scheduled: the routine shaped by role and hour) and
    their role: at the post the routine gives them, a role's own work; off shift, resting; in the inn's hours, at ease;
    anywhere else, passing through. Never invented: the same timetable that moves them decides the line."""
    from . import place as PL
    ac = CFG["establishing"]["activity"]
    part = cal.date(now)["part"]
    tt = PL.PLC["timetable"]
    slot = tt["roles"].get(npc.get("role") or "", tt["default"]).get(part, "post")
    sched = PL.scheduled(npc, now, game.region, staged)
    if PL.bedbound(npc):
        pool = ac["rest"]
    elif sched != here["id"]:
        pool = ac["away"]
    elif slot == "inn" and here.get("kind") == "inn":
        pool = ac["inn"]
    elif slot == "rest":
        pool = ac["rest"]
    else:
        pool = ac["post"].get(npc.get("role") or "", ac["post"]["default"])
    return _choose(pool, key, used)


def _street_has_people(game, staged: dict, here: dict, now: int) -> bool:
    """A settlement's own lanes name the roles at work in sight (place.street_line): then 'nobody is about' would contradict it."""
    from . import place as PL
    line = PL.street_line(staged, game.region, here, now)
    return bool(line) and line != PL.PLC["street"]["quiet"]


def _details(game, staged: dict, here: dict) -> list[str]:
    """The place's own concrete things: its profile features, pinned details and what play has added (place.fixtures)."""
    from . import place as PL
    out = []
    for f in PL.fixtures(game.seed, game.region, staged, here["id"]):
        t = f.split(": ", 1)[-1].strip().rstrip(".")
        if 4 <= len(t) <= 90 and t not in out:
            out.append(t)
    return out


def establishing(game, c, out, staged: dict, w, here: dict) -> dict | None:
    """Compose the arrival line for this turn, or None. Returns {"form", "old", "new", "slots"}: `new` replaces the arrival
    beat's plain sentence `old`. Three slots, all code-picked from canon: light (clock and weather), one detail of the place,
    one thing a present person is doing (nobody present: a stillness detail)."""
    from . import place as PL
    cf = CFG["establishing"]
    if out.verb == "move" and c.familiarity in cf["forms"]:
        form = cf["forms"][c.familiarity]
    else:
        return None
    arrive = next((i for i, b in enumerate(out.beats) if b.kind == "arrive" and b.refresh and i < len(c.beats)), None)
    if arrive is None:
        return None
    r = out.beats[arrive].refresh
    now = staged["clock"]
    people = [x for x in c.refs if x["id"] in set(c.present)]
    label = lambda x: x["full"] if x.get("known") else x["epithet"]          # noqa: E731
    from . import mechanics as M
    w2 = replace(w, recent_text=[])
    _, old, _a = M.describe_place(w2, w.ent(r["loc"]) | {"id": r["loc"]}, r["first"], [(label(x), x["pronoun"]) for x in people])
    if old not in c.beats[arrive]["plain"]:
        return None
    n = cf["variety_window"]
    prior = _recent_slots(game, "estab", n)
    key = f"{game.seed}:{game.store.last_turn() + 1}:{here['id']}:estab"
    d = cal.date(now)
    part, weather = d["part"], cal.weather(game.seed, d["day"])["state"]
    place = here["name"]
    sl: dict = {}

    def pick(slot: str, options: list[str], tag: str) -> str:
        v = _choose(options, f"{key}:{tag}", [p.get(slot) for p in prior])
        sl[slot] = v
        return v

    doing = None
    if people:
        who = people[0]
        npc = staged["entities"].get(who["id"])
        if npc:
            act = _doing(game, staged, npc, here, now, f"{key}:act", [p.get("act") for p in prior])
            sl["act"] = act
            doing = _cap(pick("c", cf["doing"], "c").format(who=label(who), doing=act))
    elif not _street_has_people(game, staged, here, now):
        sound = cf["sounds"].get(weather, "the quiet")
        doing = _cap(pick("c", cf["still"], "c").format(sound=sound))
    if form == "short":
        if doing is None:
            return None
        familiar = w2.template("arrive_familiar", place=place)
        return {"form": form, "old": old, "new": f"{familiar} {doing}", "slots": sl}
    if PL.open_air(game.region, here["id"]):
        light = pick("a_light", cf["light"][cf["classes"].get(weather, "grey")][part], "l")
        tmpl = pick("a", cf["full" if form == "full" else "mid"], "a")
        head = V.Template(tmpl).format(place=place, part=part, weather=weather, light=light, light_cap=_cap(light))
    else:                                              # under a roof the weather is outside: no sky in the light (ENV-04)
        tmpl = pick("a", cf["indoor"], "a")
        head = V.Template(tmpl).format(place=place, part=part, weather=weather)
    parts = [head]
    if form == "full":
        det = _details(game, staged, here)
        if det:
            dt = _choose(det, f"{key}:d", [p.get("b") for p in prior])
            sl["b"] = dt
            parts.append(_cap(pick("b_t", cf["detail"], "bt").format(detail=dt, detail_cap=_cap(dt))))
    if doing:
        parts.append(doing)
    return {"form": form, "old": old, "new": " ".join(parts), "slots": sl}


def wake(game, c, out, staged: dict, w, here: dict) -> dict | None:
    """The first scene after a long wait or sleep (no move): the new hour's light, outdoors, and what a present person is
    doing, appended to the time-passes beat. Returns {"beat", "add", "slots"} or None."""
    from . import place as PL
    cf = CFG["establishing"]
    if out.verb in ("move",) or not out.beats or out.beats[0].kind != "change" or out.minutes < cf["wake_minutes"] or not c.beats:
        return None
    now = staged["clock"]
    prior = _recent_slots(game, "estab", cf["variety_window"])
    key = f"{game.seed}:{game.store.last_turn() + 1}:{here['id']}:wake"
    d = cal.date(now)
    part, weather = d["part"], cal.weather(game.seed, d["day"])["state"]
    sl: dict = {}
    parts = []
    if PL.open_air(game.region, here["id"]):
        light = _choose(cf["light"][cf["classes"].get(weather, "grey")][part], f"{key}:l", [p.get("a_light") for p in prior])
        sl["a_light"] = light
        tmpl = _choose(cf["wake"], f"{key}:a", [p.get("a") for p in prior])
        sl["a"] = tmpl
        parts.append(V.Template(tmpl).format(part=part, weather=weather, part_cap=_cap(part), light=light))
    people = [x for x in c.refs if x["id"] in set(c.present)]
    if people:
        npc = staged["entities"].get(people[0]["id"])
        if npc:
            act = _doing(game, staged, npc, here, now, f"{key}:act", [p.get("act") for p in prior])
            sl["act"] = act
            tm = _choose(cf["doing"], f"{key}:c", [p.get("c") for p in prior])
            sl["c"] = tm
            who = people[0]["full"] if people[0].get("known") else people[0]["epithet"]
            parts.append(_cap(tm.format(who=who, doing=act)))
    if not parts:
        return None
    return {"beat": 0, "add": " ".join(parts), "slots": sl}


# ---------- ideas 7 and 8 of the film research: the style bible and the fixed look ----------

@functools.lru_cache(maxsize=64)
def _bible(tone: str) -> str:
    cf = CFG["style_bible"]
    low = (tone or "").lower()
    hits = {k: sum(1 for kw in v["match"] if re.search(rf"(?<![\w-]){re.escape(kw)}(?![\w-])", low)) for k, v in cf["presets"].items()}
    best = max(hits.items(), key=lambda kv: (kv[1], -list(cf["presets"]).index(kv[0])))
    pre = cf["presets"][best[0] if best[1] else cf["default"]]
    return cf["lead"].format(words=", ".join(pre["words"]), banned=", ".join(pre["banned"]), rhythm=pre["rhythm"])


def style_bible(tone: str) -> str:
    """The locked style block for a campaign, a pure function of its tone text through the preset table: only the table's own
    words reach the prompt (nothing of the player's tone text does), so it is identical on every turn and safe to cache."""
    return _bible(tone or "") if enabled("style_bible") else ""


def _h(*parts) -> int:
    return V._h(":".join(str(p) for p in parts))


def look(seed, ent: dict) -> dict[str, str]:
    """The fixed two-detail look of a person: {slot: shown value}. A pure function of (seed, entity id, role, recorded species):
    the slot pair and each choice come from a hash of those alone, from the species' table when the entity records a known
    one (read tolerantly, a missing or odd value is ignored), else the role's, else the default."""
    cf = CFG["look"]
    eid, role = ent.get("id", ""), ent.get("role") or ""
    sp = ent.get("species") or ent.get("people") or ent.get("race")
    sp = sp if isinstance(sp, str) else ""
    pair = cf["pairs"][_h(seed, "look", eid, "pair") % len(cf["pairs"])]
    out = {}
    for slot in pair:
        a, b = cf["species"].get(sp, {}).get(slot), cf["roles"].get(role, {}).get(slot)
        pool = [x for x in a if x in b] or a if a and b else a or b or cf["default"][slot]
        key = pool[_h(seed, "look", eid, slot) % len(pool)]
        show = cf[slot]["show"][key]
        out[slot] = show[_h(seed, "look", eid, slot, "w") % len(show)] if isinstance(show, list) else show
    return out


def look_text(lk: dict[str, str]) -> str:
    """The look as the sheet says it: 'grey hair, stocky build'."""
    word = {"hair": "{} hair", "eyes": "{} eyes", "build": "{} build", "mark": "{}"}
    return ", ".join(word[k].format(v) for k, v in lk.items())


def place_look(seed, loc: dict) -> str:
    """The fixed two-detail look of a site: a door, shutter or sign colour and one finish, by its kind; '' for a settlement."""
    from . import place as PL
    pl = CFG["look"]["place"]
    if loc.get("kind") in PL.SETTLEMENTS:
        return ""
    kind = loc.get("kind") if loc.get("kind") in pl["accents"] else "default"
    colour = pl["colours"][_h(seed, "look", loc["id"], "c") % len(pl["colours"])]
    acc = pl["accents"][kind][_h(seed, "look", loc["id"], "a") % len(pl["accents"][kind])].format(c=colour)
    fin_pool = pl["finishes"].get(loc.get("kind"), pl["finishes"]["default"])
    return f"{acc} and {fin_pool[_h(seed, 'look', loc['id'], 'f') % len(fin_pool)]}"


def _look_words(slot: str) -> dict[str, str]:
    """word -> group for a slot's detection words."""
    g = CFG["look"][slot]["groups"]
    amb = set(CFG["look"].get("ambiguous", {}).get(slot, []))        # "a slight nod", "a stout door": not about a person
    return {w: k for k, ws in g.items() for w in ws if w not in amb}


def _group(slot: str, value: str) -> str | None:
    """The group a shown value belongs to (ambiguous words included: they are legal values, just not detection words)."""
    return next((k for k, ws in CFG["look"][slot]["groups"].items() if value in ws), None)


def _contradicts(sentence: str, lk: dict[str, str], given: str) -> str | None:
    """The slot of the fixed look this sentence about one person contradicts, or None."""
    cf = CFG["look"]
    low = sentence.lower()
    if "hair" in lk:
        words = _look_words("hair")
        col, noun = "|".join(map(re.escape, words)), "|".join(map(re.escape, cf["hair"]["nouns"]))
        fixed = _group("hair", lk["hair"])
        for m in re.finditer(rf"\b({col})\b(?:[ -]\w+)?[ -](?:{noun})\b|\b(?:{noun})\b\s+(?:is|was|are|were|looks|turned|gone|going|grown)\s+({col})\b", low):
            w = m.group(1) or m.group(2)
            if words[w] != fixed and w not in given:
                return "hair"
    if "eyes" in lk:
        words = _look_words("eyes")
        col = "|".join(map(re.escape, words))
        fixed = _group("eyes", lk["eyes"])
        for m in re.finditer(rf"\b({col})\b(?:[ -]\w+)?[ -]eyes?\b|\beyes?\s+(?:is|was|are|were)\s+({col})\b", low):
            w = m.group(1) or m.group(2)
            if words[w] != fixed and w not in given:
                return "eyes"
    if "build" in lk:
        words = _look_words("build")
        fixed = _group("build", lk["build"])
        for w in re.findall(r"[a-z-]+", low):
            if w in words and words[w] != fixed and w not in given:
                return "build"
    if "mark" in lk:
        key = next((k for k, v in cf["mark"]["show"].items() if v == lk["mark"]), None)
        if key in ("scar", "freckles", "birthmark"):
            neg = "|".join(map(re.escape, cf["mark"]["negations"]))
            if re.search(rf"\b(?:{neg})\s+(?:\w+\s+)?{key}s?\b|\bun{key}(?:red|ed)\b", low):
                return "mark"
    return None


def _named(c, sentence: str) -> list[dict]:
    """The people on the sheet whom the sentence names (full name, short name or epithet); with none named and exactly one
    person present, a sentence in the third person is about them."""
    low = sentence.lower()
    sheet = [r for r in c.refs if r["id"] in set(c.present) and r.get("look")]
    hit = [r for r in sheet if any(n and re.search(rf"(?<![\w'])({re.escape(n.lower())})(?![\w])", low)
                                   for n in (r.get("full"), r.get("short"), r.get("epithet")))]
    if not hit and len(sheet) == 1 and re.search(r"\b(?:he|she|they|his|her|their|him)\b", low):
        return sheet
    return hit


def _given(c) -> str:
    """The words the contract itself hands the narrator (epithets such as 'with a heavy grey beard', beats, context): a look
    word found there is the contract's, never judged."""
    parts = [r.get("epithet") or "" for r in c.refs] + [b.get("fact", "") + " " + b.get("plain", "") for b in c.beats] + list(c.context) + [c.location]
    return " ".join(parts).lower()


def check_look(c, segs: list) -> tuple[list, list]:
    """Drop the model sentences that contradict the fixed look of the one person they name (hair, eye, build or marking
    words from the same tables). Quotes, speech and sentences naming two people are left alone. A segment that would be left
    empty says its beat's plain sentence instead. Returns (segments, auto notes)."""
    notes, out = [], []
    given = _given(c)
    plain = {b["id"]: b.get("plain") for b in c.beats}
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in ("narrate", "texture", "stop"):
            out.append(s)
            continue
        keep, dropped = [], []
        for sent in P.sentences(s.text):
            who = [] if '"' in sent else _named(c, sent)
            slot = _contradicts(sent, who[0]["look"], given) if len(who) == 1 else None
            (dropped if slot else keep).append((sent, slot))
        if dropped:
            text = " ".join(x for x, _ in keep) or plain.get(s.beat or "") or s.text
            if text != s.text:
                s = P.Segment(s.kind, text, s.beat, s.speaker, s.source)
                notes += [P.Finding("look_contradiction", "auto", i, f"{slot}: {sent[:60]}") for sent, slot in dropped]
        out.append(s)
    return out, notes


# ---------- idea 1 of the film research: one action, one focus per beat ----------

def _verbish(t: str) -> bool:
    """A token that can be a finite verb in a clause: closed-class morphology (prose.IRREGULAR, an -ed or -s form), not a
    phrase list. Over-generating is harmless here: a split needs a verb in BOTH clauses and a different subject."""
    return t in P.IRREGULAR or t in P.PERCEPTION or t in P.COPULAS or (
        len(t) > 3 and (t.endswith("ed") or (t.endswith("s") and not t.endswith(("ss", "us", "is", "'s")))))


def _subject(words: list[str], raw: list[str]) -> list[str] | None:
    """The subject words of a clause (up to its first verb-like word, at most four), or None when it has no subject-verb start:
    a determiner, a name or `you`, then the verb."""
    if not words:
        return None
    if words[0] in ("you",):
        return ["you"] if len(words) > 1 and words[1] not in P.GRAMMAR else None          # "you drink", "you notice", "you can"
    if words[0] in ("a", "an"):                           # "and a steep stair cut ...": a new thing in a list, not a new actor
        return None
    named = words[0] not in P.DETERMINERS
    if named and not raw[0][:1].isupper():
        return None
    for k in range(1 if named else 2, min(4, len(words))):  # a determiner and a noun come before the verb ("the smith nods")
        if words[k] in P.PREPS or words[k] in ("and", "or"):   # a noun phrase of a list or a "of" phrase has no verb yet
            return None
        if _verbish(words[k]):
            return words[:k]
    return None


def split_cram(text: str) -> str:
    """Split each sentence that joins two actions by DIFFERENT subjects into two sentences at the join ('The smith nods and the
    child runs off.' -> 'The smith nods. The child runs off.'). One subject doing two steps, a list, a pronoun (the same person
    as likely), and anything inside quotation marks are left alone. Pure; the order and the words are unchanged."""
    cf = CFG["one_action"]
    joins = sorted(cf["joins"], key=len, reverse=True)
    pat = re.compile("|".join(re.escape(j) for j in joins))
    out = []
    for sent in P.sentences(text):
        if '"' in sent or "\u201c" in sent:
            out.append(sent)
            continue
        end = sent[-1] if sent[-1] in ".!?" else ""
        body = sent[:-1] if end else sent
        done = False
        for m in pat.finditer(body):
            c1, c2 = body[:m.start()], body[m.end():]
            r1, r2 = re.findall(r"[A-Za-z']+", c1), re.findall(r"[A-Za-z']+", c2)
            if len(r1) < cf["min_clause_words"] or len(r2) < cf["min_clause_words"]:
                continue
            s1 = _subject([w.lower() for w in r1], r1)
            s2 = _subject([w.lower() for w in r2], r2)
            seeing = s1 == ["you"] and r1[1].lower() in P.SEEING | {"can", "could"}      # "you can see the smith work and ...": a list of sights
            if s1 and s2 and not seeing and set(s1) != set(s2):
                out.append(c1.rstrip() + ".")
                out.append(_cap(c2.lstrip()) + (end or "."))
                done = True
                break
        if not done:
            out.append(sent)
    return " ".join(out)


def lint_beats(beats: list[dict]) -> int:
    """The engine-side lint: split an engine sentence (a beat's `plain` and its `fact`) that carries two actions by different
    subjects. The fact is split inside each of its ';' pieces, so field lists are not touched. Returns how many fields changed."""
    n = 0
    for d in beats:
        for key in ("plain", "fact"):
            v = d.get(key) or ""
            new = "; ".join(_fact_piece(part) for part in v.split("; ")) if key == "fact" else split_cram(v)
            if new != v:
                d[key] = new
                n += 1
    return n


def _fact_piece(part: str) -> str:
    """A fact piece is a clause, usually without its final stop: split it as a sentence and take a stop it did not have off again."""
    if not part or part.rstrip()[-1] in ".!?":
        return split_cram(part)
    done = split_cram(part + ".")
    return done[:-1] if done.endswith(".") else done


def cap_beats(c) -> int:
    """Past `max_beats` beats in one call, the scenery beats (kinds in `optional_kinds`) from the front become optional, the
    first to go being the oldest; a beat with a speaker and the stop beat never do. Returns how many were made optional."""
    cf = CFG["one_action"]
    over = len(c.beats) - cf["max_beats"]
    n = 0
    for d in c.beats:
        if over <= 0:
            break
        if d["kind"] in cf["optional_kinds"] and not d.get("speaker") and d["id"] != c.stop and d.get("mandatory", True):
            d["mandatory"] = False
            over -= 1
            n += 1
    return n


def tidy(c, segs: list) -> tuple[list, list]:
    """The output-side hook (narration._attempt): code-only repairs of model text, never a call. Returns (segments, notes)
    where each note is an `auto` finding."""
    notes: list = []
    if enabled("one_action"):
        out = []
        for i, s in enumerate(segs):
            if s.source == "model" and s.kind in ("narrate", "texture", "stop"):
                new = split_cram(s.text)
                if new != s.text:
                    s = P.Segment(s.kind, new, s.beat, s.speaker, s.source)
                    notes.append(P.Finding("two_actions", "auto", i, "split in code"))
            out.append(s)
        segs = out
    if enabled("look"):
        segs, more = check_look(c, segs)
        notes += more
    return segs, notes


# ---------- idea 3 of the film research: the cold open ("previously") ----------

def _salience(game, seq: int) -> int:
    row = game.memory.db.execute("SELECT salience FROM event WHERE seq=?", (seq,)).fetchone()
    return (row[0] or 0) if row else 0


def _unmade_promise(game, seq: int) -> bool:
    """A promise the PC did not make: one the world wrote for them (a debt that passed to a dead lender's heir, D1). The
    chronicle words every promise as 'You promised ...'; the bridge does not tell it as the PC's deed (the debt itself
    stays in the threads line)."""
    row = game.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
    ev = json.loads(row[0]) if row else {}
    return ev.get("kind") == "promise" and (ev.get("payload") or {}).get("holder") == game.pc and not any(p.get("id") == game.pc and p.get("role") == "actor" for p in ev.get("participants") or [])


def _events(game, d0: int, d1: int, k: int, span: tuple[int, int] | None = None) -> list[str]:
    """The PC's own most salient perceived events of days d0..d1 (only those inside `span`, (from_t, to_t), when given: a skip
    tells what happened while time passed, never what came before it the same day), as the chronicle words them (so nothing
    the PC did not witness or learn can appear): highest salience first, the last ones breaking ties, then told in the
    order they happened."""
    from . import chronicle as CH
    cf = CFG["bridge"]
    every = [e for e in CH.entries(game, max(1, d0), d1) if not _unmade_promise(game, e["seq"])
             and (span is None or span[0] <= e["t"] <= span[1])]
    rows = [e for e in every if not any(e["text"].startswith(p) for p in cf["event_skip_prefixes"])] or every   # arriving is told only if nothing else is
    top = sorted(rows, key=lambda e: (-_salience(game, e["seq"]), -e["seq"]))[:k]
    return [e["text"] for e in sorted(top, key=lambda e: e["seq"])]


def _threads(game, k: int) -> list[str]:
    """Threads the PC knows of: open promises and debts they are party to (due soonest first), then the clue of an open
    mystery that they hold. Names the PC has not learned are masked; another person's business never appears."""
    from . import mystery as MYS
    from .codex import masker
    st, pc = game.state, game.pc
    mask = masker(st, game.met, pc)
    lab = CFG["bridge"]["labels"]
    items = sorted((i for i in st["open_items"].values() if i["status"] == "open" and pc in (i.get("holder"), i.get("counterparty"))),
                   key=lambda i: (i.get("due_t") is None, i.get("due_t") or 0, i["id"]))
    out = [mask(lab["item"].format(wording=i["wording"].rstrip(".")))
           + (lab["due"].format(when=cal.fmt(i["due_t"])) if i.get("due_t") is not None else "") for i in items]
    for tid in MYS.open_mysteries(st):
        held = [st["claims"][cid]["statement"] for _r, cid in sorted(MYS.clues(st, tid).items()) if MYS._holds(st, pc, cid)]
        if held:
            out.append(mask(lab["clue"].format(clue=held[-1].rstrip("."))))
    return out[:k]


def bridge_lines(game, *, skip: dict | None = None, where: bool = True) -> list[str]:
    """The bridge: where you are, what just happened, what is still hanging (2-4 lines). `skip` ({from_t, to_t}) bridges a
    time skip: what happened in those days instead of the last few. Empty before anything has been played."""
    from . import calendar as c_
    from .codex import day
    cf = CFG["bridge"]
    lab = cf["labels"]
    st, pc = game.state, game.pc
    if game.store.last_turn() == 0:
        return []
    now = st["clock"]
    lines = []
    if where:
        here = st["entities"][st["entities"][pc]["loc"]]
        from . import place as PL
        d = c_.date(now)
        wx = c_.weather(game.seed, d["day"])["state"]
        outside = cf["outdoor_outside" if PL.open_air(game.region, here["id"]) else "indoor_outside"]
        lines.append(V.Template(lab["where"].replace("{outside}", outside)).format(place=here["name"], part=d["part"], weather=wx))
    d1 = day(skip["to_t"] if skip else now)
    d0 = day(skip["from_t"]) if skip else d1 - cf["window_days"] + 1
    ev = _events(game, d0, d1, cf["max_events"], (skip["from_t"], skip["to_t"]) if skip else None)
    if ev:
        lines.append(lab["skip_events" if skip else "events"].format(events=" ".join(ev)))
    else:
        lines.append(lab["skip_quiet" if skip else "quiet"])
    th = _threads(game, cf["max_threads"])
    if th:
        lines.append(lab["threads"].format(threads="; ".join(th) + "."))
    return lines[:cf["max_lines"]]


def previously(game) -> list[str]:
    """What the CLI prints before the prompt when a campaign is reopened (and records that it did, so a skip bridge that
    would say the same thing is not said again). Empty when the switch is off or nothing has been played."""
    if not enabled("bridge"):
        return []
    try:
        game._sc_resumed = game.store.last_turn()
        return bridge_lines(game)
    except Exception:                                      # noqa: BLE001 - a recap is garnish: never fail a reopen over it
        if STRICT:
            raise
        return []


def _skip_lead(game, c, out, staged: dict) -> None:
    """After a turn that passed more than `skip_minutes`, the NEXT scene opens with the bridge as its lead beat."""
    cf = CFG["bridge"]
    span = staged["clock"] - game.state["clock"]
    if span > cf["skip_minutes"]:
        game._scenecraft["skip"] = {"minutes": span, "from_t": game.state["clock"], "to_t": staged["clock"]}
    last = next(iter(reversed([r for r in game.store.recent_scenes(3) if (r.get("meta") or {}).get("lane")])), None)
    skip = ((last or {}).get("meta", {}).get("scenecraft") or {}).get("skip")
    if not skip or getattr(game, "_sc_resumed", None) == last["turn"] or not c.beats:
        return
    lines = bridge_lines(game, skip=skip, where=out.verb != "move")
    if lines:
        text = " ".join(lines)
        d = c.beats[0]
        d["plain"] = f"{text} {d['plain']}"
        d["fact"] = f"first bridge what has passed in a few plain sentences, keeping these facts: {text}; then: {d['fact']}"
        game._scenecraft["bridge"] = {"lines": lines, "from_turn": last["turn"]}


FACT_NOTE = "; open with this picture, keeping its three facts: "


def shape(game, c, out, staged: dict, w, here: dict) -> None:
    """The one hook from Game.contract(): stage the scene. Records what it did in `game._scenecraft` (committed with the
    scene's metadata, never as an event)."""
    game._scenecraft = dict(getattr(game, "_sc_pre", None) or {})
    if enabled("establishing"):
        try:
            e = establishing(game, c, out, staged, w, here)
            if e:
                i = next(i for i, b in enumerate(out.beats) if b.kind == "arrive" and b.refresh)
                d = c.beats[i]
                d["plain"] = d["plain"].replace(e["old"], e["new"], 1)
                if e["form"] != "short":
                    d["fact"] = d["fact"] + FACT_NOTE + e["new"]
                game._scenecraft["estab"] = {**e["slots"], "form": e["form"], "line": e["new"]}
            else:
                k = wake(game, c, out, staged, w, here)
                if k:
                    d = c.beats[k["beat"]]
                    d["plain"] = f"{d['plain']} {k['add']}"
                    d["fact"] = d["fact"] + FACT_NOTE + k["add"]
                    game._scenecraft["estab"] = {**k["slots"], "form": "wake", "line": k["add"]}
        except Exception:                                  # noqa: BLE001 - craft is garnish: never fail a turn over it
            if STRICT:
                raise
            game._scenecraft.pop("estab", None)
    if enabled("look"):
        for r in c.refs:
            ent = staged["entities"].get(r["id"])
            if ent:
                r["look"] = look(game.seed, ent)
                r["manner"] = ", ".join(x for x in (look_text(r["look"]), r.get("manner", "")) if x)
        pl = place_look(game.seed, here)
        if pl:
            c.location = f"{c.location} Look: {pl}."
    if enabled("one_action"):
        for k, n in (("lint", lint_beats(c.beats)), ("capped", cap_beats(c))):
            if n:
                game._scenecraft[k] = n
    if enabled("bridge"):
        try:
            _skip_lead(game, c, out, staged)
        except Exception:                                  # noqa: BLE001
            if STRICT:
                raise
            game._scenecraft.pop("bridge", None)


# ---------- idea 4 of the film research: cut rhythm ----------

def cut_rhythm(pace, recent: list[dict], lane: str, key: str) -> int:
    """The pacing word target for this turn, nudged out of a run of same-length scenes (see rules/scenecraft.json "rhythm").
    Pure: the same history and key give the same target. Returns the target unchanged when there is no run."""
    from . import pacing as PC
    cf = CFG["rhythm"]
    target = pace.word_target
    if not enabled("rhythm") or lane == "reflex" or pace.mode in cf["free_modes"]:
        return target
    seq = [m.get("words") or m.get("word_target") for m in recent[-cf["window"]:]
           if m.get("lane") not in (None, "reflex") and (m.get("words") or m.get("word_target"))]
    tail = seq[-cf["run"]:]
    if len(tail) < cf["run"]:
        return target
    mean = sum(tail) / len(tail)
    if any(abs(x - mean) / mean > cf["same_band"] for x in tail):
        return target
    if abs(target - mean) / mean > cf["same_band"]:
        return target                                     # this scene's own length already breaks the run (a long scene after short ones)
    floor, ceiling = PC.NR["word_target"]["floor_words"], PC.NR["lanes"][lane]["ceiling_words"]
    mid = (floor + ceiling) / 2
    longer = mean < mid                                   # a run in the short half lengthens, in the long half shortens
    if pace.mode == "linger":
        longer = True                                     # a moment that matters is given room, never cut
    elif pace.mode == "aftermath":
        longer = False                                    # the quiet after something hard is not stretched
    mag = cf["same_band"] + 0.05 + (cf["jitter"] - cf["same_band"] - 0.05) * (V._h(key) % 1000) / 1000
    new = mean * (1 + mag if longer else 1 - mag)
    return int(min(ceiling, max(floor, round(new))))


# ---------- idea 3 (OpenArt): a deliberate ending, tagged, and not the same one run after run ----------

def _types(recent: list[dict]) -> list[str]:
    return [m["scenecraft"]["end_type"] for m in recent if (m.get("scenecraft") or {}).get("end_type")]


def _run(types: list[str]) -> tuple[str | None, int]:
    if not types:
        return None, 0
    n = 0
    for t in reversed(types):
        if t != types[-1]:
            break
        n += 1
    return types[-1], n


def end_on(game, pace, recent: list[dict], key: str, *, acts=(), speech_stop: bool = False) -> tuple[str, str]:
    """variety.end_on, with the run rule: when the last `max_run` model-written scenes all had one ending type, the closing
    kinds that would make that type again are set aside (unless pacing wants it: just after something hard, or a compressed
    stretch). Records the kind chosen for the scene's metadata."""
    kind, ask = V.end_on(recent, key, acts=acts, speech_stop=speech_stop)
    cf = CFG["ending"]
    if enabled("ending") and pace.mode not in cf["free_modes"]:
        typ, n = _run(_types(recent))
        if typ and n >= cf["max_run"]:
            same = tuple(k for k, t in cf["kinds"].items() if t == typ)
            if kind in same:
                kind, ask = V.end_on(recent, key, acts=acts, speech_stop=speech_stop, exclude=same)
                game.__dict__.setdefault("_scenecraft", {})["end_rule"] = typ
    (game._scenecraft if hasattr(game, "_scenecraft") else game.__dict__.setdefault("_scenecraft", {}))["end_kind"] = kind
    return kind, ask


def after_plan(game, pace, recent: list[dict], out, turn: int) -> None:
    """Right after pacing has planned the turn: the same ending type does not run on through hooks either, so a run of
    `max_run` hook scenes closes the hook door for this turn (pacing's own budget still applies on top)."""
    cf = CFG["ending"]
    game._sc_pre = {}
    if enabled("ending") and pace.hook_allowed and pace.mode not in cf["free_modes"]:
        typ, n = _run(_types(recent))
        if typ == "hook" and n >= cf["max_run"]:
            pace.hook_allowed = False
    new = cut_rhythm(pace, recent, out.lane, f"{game.seed}:{turn}:rhythm")
    if new != pace.word_target:
        game._sc_pre["rhythm"] = {"from": pace.word_target, "to": new}
        pace.word_target = new


def end_type(meta_: dict, kind: str | None) -> str:
    """The ending type of a committed scene: a hook when one was woven in and shown; last words, a question left
    hanging; a payoff when the scene mattered (pacing weight at linger) or closed on someone's small deed; else quiet."""
    from . import pacing as PC
    if meta_.get("hooks"):
        return "hook"
    closing = (meta_.get("fp") or {}).get("closing")
    if closing == "last_words":
        return "last-words"
    if closing == "question":
        return "cliffhanger-question"
    if meta_.get("weight", 0) >= PC.SG["linger_at"] or CFG["ending"]["kinds"].get(kind or "") == "payoff":
        return "payoff"
    return "quiet"


def finish(game, meta_: dict) -> None:
    """The hook at commit: record this phase's part of the scene metadata (a model-written scene gets its ending type)."""
    sc = dict(getattr(game, "_scenecraft", None) or {})
    if enabled("ending") and meta_.get("lane") not in (None, "reflex"):
        sc["end_type"] = end_type(meta_, sc.pop("end_kind", None))
    sc.pop("end_kind", None)
    if sc:
        meta_["scenecraft"] = sc
