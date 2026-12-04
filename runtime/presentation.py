"""U1 presentation: prose length, tone, point of view, tense, lines and veils (docs/systems/44_customization_u1_u2.md).

Presentation never touches canon. Everything here works on the words of a scene after code has fixed what happened:

* The narrator (a model or the template) still writes the canonical form: second person, present tense. The result's
  `segments` and `text` stay canonical: that is what canon, validation, variety, pacing and the recorded utterances read.
* `display` builds the text the player reads from a copy of those segments: it shapes the length, enforces lines and
  veils, then moves the prose to the chosen point of view and tense. Spoken lines are quoted words and are never
  re-voiced.
* The settings live in the campaign config (`style`, `lines`, `veils`) and every change is also appended to the
  `style_log` meta, so what was in force for any scene is recorded. The contract carries a snapshot (`style`), which is
  what makes a re-render reproducible.

Lines and veils: a line is never narrated: a sentence that crosses one is dropped. A veiled topic is narrated as a fade:
the sentence becomes a short fade line. Topics match their own words and, where the topic is in rules/presentation.json
(a typed lexicon), the stems that stand for it.
"""
from __future__ import annotations

import hashlib
import json
import functools
import re
from pathlib import Path

from . import prose as P

ROOT = Path(__file__).resolve().parents[1]
PR = json.loads((ROOT / "rules" / "presentation.json").read_text())
V = PR["verbs"]
PRONOUNS = PR["pronouns"]

KINDS = ("length", "tone", "pov", "tense")
NARRATION_KINDS = ("narrate", "stop", "texture", "action")
FADE_MARK = "\x00F"


# ---------- settings ----------

def default_style() -> dict:
    return dict(PR["defaults"])


def settings(config: dict | None) -> dict:
    """The campaign's presentation settings, defaults filled in and anything unknown ignored (an old campaign has none)."""
    out = default_style()
    got = (config or {}).get("style") or {}
    for k in KINDS:
        v = got.get(k)
        if k == "length" and v in PR["lengths"]:
            out[k] = v
        elif k == "tone" and (v == "" or v in PR["tones"]):
            out[k] = v
        elif k == "pov" and v in PR["povs"]:
            out[k] = v
        elif k == "tense" and v in PR["tenses"]:
            out[k] = v
    return out


def is_default(style: dict) -> bool:
    return all(style.get(k, PR["defaults"][k]) == PR["defaults"][k] for k in KINDS)


def length_mult(style: dict | None) -> float:
    """How the player's length setting scales the narrator's word target (the template narrator has no target)."""
    if not style:
        return 1.0
    return PR["lengths"].get(style.get("length", "medium"), PR["lengths"]["medium"])["words"]


def contract_style(game, state: dict, pc: str, refs: list[dict] = ()) -> dict:
    """The snapshot the narration contract carries: the four settings, the PC's name and pronouns, and the pronouns of
    the other people in the scene (so third person can say the name where a pronoun would be ambiguous)."""
    from . import character as CH
    config = game.config
    ent = state["entities"].get(pc, {})
    full = (ent.get("name") or "").strip()
    return {**settings(config), "pc_first": full.split()[0] if full else "", "pc_full": full,
            "pronouns": CH.pronoun_forms(state, pc), "npc_pronouns": sorted({r.get("pronoun") for r in refs if r.get("pronoun")}),
            **({"shown_tail": _shown_tail(game)} if not is_default(settings(config)) else {})}


def _shown_tail(game) -> str:
    """The last two sentences the player read (the stored scene text is canonical): colour lines are not repeated back to back."""
    last = game.store.recent_scenes(1)
    return " ".join(P.sentences(scene_text(game.store, last[0]).replace("\n", " "))[-2:])[-300:] if last else ""


# ---------- topics: lines and veils ----------

def _topic_index() -> dict[str, dict]:
    idx = {}
    for key, rec in PR["topics"].items():
        if key.startswith("_"):
            continue
        for a in [key, *rec["aliases"]]:
            idx[a] = rec
    return idx


_TOPICS = _topic_index()
# a stem stands for its own inflections only ("kill" for killed and killing), never for another word it begins ("sex" for
# sexton, "dead" for deadline, "rape" for rapeseed)
_SUFFIX = "|".join(sorted((re.escape(x) for x in PR["topics"]["_suffixes"] if x), key=len, reverse=True)) + "|"
_RX_CACHE_MAX = 4096             # keyed on player topics: bounded (LRU), so no stream of novel topic lists grows it


def topic_pattern(topics) -> re.Pattern | None:
    """One regex for a list of player topics: each topic's own words, plus the stems of the lexicon entry it names."""
    return _topic_rx(tuple(topics))


def _rx_cache_size() -> int:
    return _topic_rx.cache_info().currsize


@functools.lru_cache(maxsize=_RX_CACHE_MAX)
def _topic_rx(key: tuple) -> re.Pattern | None:
    parts = []
    for t in key:
        t = (t or "").strip().lower()
        if not t:
            continue
        parts.append(rf"\b{re.escape(t)}\b")
        rec = _TOPICS.get(t)
        if rec:
            parts += [rf"\b{re.escape(s)}(?:{_SUFFIX})\b" for s in rec["stems"]]
    return re.compile("|".join(parts), re.I) if parts else None


def crosses(text: str, topics) -> bool:
    rx = topic_pattern(topics)
    return bool(rx and rx.search(text))


def _pick(options: list[str], seed: str) -> str:
    return options[int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16) % len(options)]


# ---------- person and tense ----------

def _third(b: str) -> str:
    if b in V["irregular_third"]:
        return V["irregular_third"][b]
    if re.search(r"(s|sh|ch|x|z|o)$", b):
        return b + "es"
    if re.search(r"[^aeiou]y$", b):
        return b[:-1] + "ies"
    return b + "s"


def _past(b: str) -> str:
    if b in V["irregular_past"]:
        return V["irregular_past"][b]
    if b in V["doubled"]:
        return b + b[-1] + "ed"
    if b.endswith("e"):
        return b + "d"
    if re.search(r"[^aeiou]y$", b):
        return b[:-1] + "ied"
    return b + "ed"


def _forms() -> dict[str, tuple[str, str]]:
    f: dict[str, tuple[str, str]] = {}
    for b in V["list"]:
        f.setdefault(_third(b), (b, "third"))
    for b in V["list"]:
        f[b] = (b, "base")
    return f


FORMS = _forms()
NOT_VERB_BEFORE = set(V["not_verb_before"])
MODALS = set(V["modals"])
AUX = set(V["aux_past"]) | set(V["aux_third"]) | set(V["aux_plural"]) | MODALS
SUBJ_PRON = {"you", "they", "we", "i"}
TOKEN_RE = re.compile(r"\w+(?:['’]\w+)*|\W+")


def _verbish(w: str) -> bool:
    lw = w.lower().replace("’", "'")
    if lw in AUX or lw in FORMS:
        return True
    return bool(re.fullmatch(r"(?:was|were|had|did|could|would|might|should)", lw))


def _case(src: str, new: str) -> str:
    return new[:1].upper() + new[1:] if src[:1].isupper() else new


class _Scene:
    """What carries across the segments of one scene: whether the PC has been named yet."""

    def __init__(self, style: dict):
        self.style = style
        self.named = False
        pr = style.get("pronouns") or PRONOUNS["they"]
        self.pr = pr
        # a pronoun would be ambiguous when someone else in the scene takes the same one
        self.ambiguous = pr.get("subj") == "they" or pr.get("subj") in set(style.get("npc_pronouns") or ())   # a lone "they" is also the plural


def _verb_for(lw: str, *, tense: str, third: bool, pc_subj: bool, plural: bool, base_ok: bool, third_ok: bool) -> str | None:
    """The converted form of one word, or None to leave it. `pc_subj`: the word follows the PC as subject."""
    if tense == "past":
        if lw in V["aux_past"]:
            return V["aux_past"][lw]
        if lw in FORMS:
            base, kind = FORMS[lw]
            if kind == "base" and not (base_ok or pc_subj):
                return None
            if kind == "third" and not third_ok:
                return None
            return _past(base)
        return None
    if third and pc_subj and not plural:        # present, third person: you look -> she looks
        if lw in V["aux_third"]:
            return V["aux_third"][lw]
        if lw in FORMS and FORMS[lw][1] == "base":
            return _third(FORMS[lw][0])
    return None


CONJ = ("and", "or", "then", "but")
SKIP_ADV = ("not", "never", "also", "just", "still", "quietly", "always", "only")


def _convert(text: str, st: dict, sc: _Scene) -> str:
    """Move canonical (second person, present) prose to the chosen person and tense. Quoted spans are left alone."""
    third = st.get("pov") == "third"
    tense = "past" if st.get("tense") == "past" else "present"
    if not third and tense == "present":
        return text
    name = st.get("pc_first") or "the traveller"
    pr = sc.pr
    toks = TOKEN_RE.findall(text)
    out: list[str] = []
    start, prev = True, ""
    subj_open = chain = False                    # just after the PC as subject / after a verb of the PC's, where "and <verb>" may follow
    plural = True

    def next_word(i: int) -> str:
        return next((t for t in toks[i + 1:] if re.match(r"\w", t)), "")

    for i, tok in enumerate(toks):
        if not re.match(r"\w", tok):
            out.append(tok)
            if re.search(r"[.!?]", tok) or "\n" in tok:
                start, subj_open, chain = True, False, False
            continue
        lw = tok.lower().replace("’", "'")
        rep = None
        if lw == "you":
            subject = start or _verbish(next_word(i))
            if subject:
                subj_open, chain = True, False
                if third:
                    if not sc.named or sc.ambiguous:
                        rep, plural, sc.named = name, False, True
                    else:
                        rep, plural = pr["subj"], pr["plural"]
                    rep = _case(tok, rep) if start else rep
                else:
                    plural = True
            elif third:
                rep = name if sc.ambiguous else pr["obj"]
                sc.named = sc.named or rep == name
                subj_open = chain = False
        elif third and lw in ("your", "yours"):
            rep = pr["poss"] if lw == "your" else pr["pposs"]
            subj_open = chain = False
        elif third and lw == "yourself":
            rep = pr["refl"]
            subj_open = chain = False
        elif third and lw in ("you're", "you've", "you'll", "you'd"):
            sub = name if (not sc.named or sc.ambiguous) else pr["subj"]
            sc.named = sc.named or sub == name
            pl = sub == pr["subj"] and pr["plural"]
            aux = {"you're": ("is", "are"), "you've": ("has", "have"), "you'll": ("will", "will"), "you'd": ("would", "would")}[lw]
            word = aux[1] if pl else aux[0]
            if tense == "past":
                word = {"is": "was", "are": "were", "has": "had", "have": "had"}.get(word, word)
            rep = _case(tok, f"{sub} {word}")
            subj_open = chain = False
        elif lw in CONJ and chain and _verbish(next_word(i)):
            subj_open = True                      # "looks around and sees": the same subject carries on
        else:
            pc = subj_open
            base_ok = (prev in SUBJ_PRON or pc or (prev.endswith("s") and prev not in FORMS and prev not in NOT_VERB_BEFORE
                                                   and len(prev) > 3 and prev not in V["aux_past"])
                       or (chain and prev in CONJ))
            third_ok = prev not in NOT_VERB_BEFORE
            conv = _verb_for(lw, tense=tense, third=third, pc_subj=pc, plural=plural, base_ok=base_ok, third_ok=third_ok)
            if conv is None and tense == "past" and lw in V["adverb_past"]:
                conv = V["adverb_past"][lw]
            if conv is not None:
                rep = _case(tok, conv) if start else conv
            if conv is not None or (pc and _verbish(lw)):
                chain, subj_open = pc, False
            elif lw not in SKIP_ADV:
                subj_open = False                 # (a clause's `chain` lasts to its full stop; "and <verb>" is checked ahead)
        out.append(rep if rep is not None else tok)
        start = False
        prev = lw
    return "".join(out)


def _protect(text: str, fn) -> str:
    """Apply `fn` to the text outside quotation marks; spoken words inside quotes are left as they are."""
    parts = re.split(r'(["“][^"”]*["”])', text)
    return "".join(p if i % 2 else fn(p) for i, p in enumerate(parts))


# ---------- the display pass ----------

def _anchor_words(anchors) -> list[str]:
    return [a.lower() for a in (anchors or []) if isinstance(a, str) and len(a) > 4]


def _people_words(refs) -> list[str]:
    """How the people in the scene are named in its sentences: a sentence that says who is here is never trimmed away."""
    out = []
    for r in refs or []:
        for k in ("epithet", "short", "full"):
            v = r.get(k)
            if isinstance(v, str) and len(v) > 3 and (k == "epithet" or r.get("known")):
                out.append(v.lower())
    return out


def _shape_sentences(text: str, cap: int, anchors: list[str]) -> str:
    sents = P.sentences(text)
    if cap <= 0 or len(sents) <= cap:
        return text
    keep = [s for i, s in enumerate(sents) if i < cap or any(a in s.lower() for a in anchors)]
    return " ".join(keep)


def _ambient_for(styling: dict, shown_text: str, k: int) -> list[str]:
    tail = (styling.get("tail") or "").lower()
    low = shown_text.lower()
    pool = [a for a in styling.get("ambient", []) if a and a.lower() not in low and a.lower() not in tail]
    if not pool or k <= 0:
        return []
    start = int(hashlib.sha256(styling.get("key", "").encode()).hexdigest()[:6], 16) % len(pool)
    pool = pool[start:] + pool[:start]
    return [a[:1].upper() + a[1:].rstrip(".") + "." for a in pool[:k]]


def needs_display(styling: dict | None) -> bool:
    if not styling:
        return False
    return not is_default(styling["style"]) or bool(styling.get("lines")) or bool(styling.get("veils"))


def make_styling(c) -> dict | None:
    """The part of the contract the display pass needs, as plain data (a result carries it through speech locking)."""
    st = getattr(c, "style", None) or {}
    from . import claims as CL                     # colour is shown after every gate: a line that says something changed hands,
    ambient = [a for a in (c.ambient or []) if not CL.asserts_change(a, None, c.refs or [])]   # went out or broke is never colour
    styling = {"style": {k: st.get(k, PR["defaults"][k]) for k in KINDS} | {k: st[k] for k in ("pc_first", "pronouns", "npc_pronouns") if k in st},
               "lines": list(c.lines or []), "veils": list(c.veils or []), "ambient": ambient,
               "tail": (st.get("shown_tail") or c.tail or ""), "key": f"{c.player_text}|{c.location[:60]}|{c.stop}",
               "stop_kind": next((x.get("kind") for x in c.beats if x["id"] == c.stop), ""),
               "anchors": {b["id"]: _anchor_words(b.get("anchors")) + _people_words(c.refs) for b in c.beats}}
    return styling if needs_display(styling) else None


def display(segs: list[P.Segment], styling: dict) -> str:
    """The text the player reads for these canonical segments under the contract's presentation settings."""
    st = styling["style"]
    tense = "past" if st.get("tense") == "past" else "present"
    lines, veils = styling.get("lines") or [], styling.get("veils") or []
    shape = PR["lengths"][st.get("length", "medium")]
    tone = PR["tones"].get(st.get("tone") or "", {"ambient": 0, "sentences": 0})
    cap = min([x for x in (shape["sentences"], tone["sentences"]) if x] or [0])
    work = [P.Segment(s.kind, s.text, s.beat, s.speaker, s.source) for s in segs if s.kind != "detail" and s.text.strip()]
    canonical = " ".join(s.text for s in work)
    if shape["words"] < 1.0:                                         # short: no colour, and long beats keep their gist
        work = [s for s in work if s.kind != "texture"]
    if cap:
        for s in work:
            if s.kind in ("narrate", "stop"):
                s.text = _shape_sentences(s.text, cap, styling.get("anchors", {}).get(s.beat or "", []))
    n_amb = max(shape["ambient"], tone["ambient"])
    if n_amb > 1 and styling.get("stop_kind") not in ("arrive", "observe", "time_pass", "rest"):
        n_amb = 1                                                   # colour is heaviest where the scene is about the place
    extra = _ambient_for(styling, canonical, n_amb) if work else []
    if extra:                                                       # colour closes the scene inside its stop beat, which stays last
        at = max((i for i, s in enumerate(work) if s.kind == "stop"), default=len(work) - 1)
        work[at].text = (work[at].text.rstrip() + " " + " ".join(extra)).strip()
    sc = _Scene(st)
    sc.plural = True
    out: list[P.Segment] = []
    fades = PR["fades"][tense]
    used_fades: set[str] = set()
    own = set(PR.get("veil_keeps_own", {}).get("kinds", ()))        # P1-A7: the veil never replaces the player's own words
    for s in work:
        mine = s.kind in own and s.source == "runner"               # typed by the player, echoed by the runner
        hit = bool(lines or veils) and (crosses(s.text, lines) or (not mine and crosses(s.text, veils)))
        if mine and not hit and veils and crosses(s.text, veils):
            out.append(s)                                            # a veil fades what the telling adds, never what the
            continue                                                 # player typed; a line still drops it (hit, below)
        if s.kind in ("speech", "pcsay"):
            if hit:                                                  # spoken words are never edited: the whole line fades
                f = _fade(s.text, fades, used_fades)
                out.append(P.Segment("narrate", f, s.beat, None, "template"))
            else:
                out.append(s)
            continue
        text = s.text
        if hit:
            keep, parts, last_fade = [], [], False
            for sent in P.sentences(text):
                if crosses(sent, lines):
                    last_fade = False
                    continue                                          # a line is dropped, never narrated
                if crosses(sent, veils):
                    if not last_fade:
                        parts.append(FADE_MARK + _fade(sent, fades, used_fades) + FADE_MARK)
                    last_fade = True
                    continue
                last_fade = False
                parts.append(sent)
            text = " ".join(parts)
        conv = _protect(text, lambda t: _fade_safe(t, st, sc))
        text = conv.replace(FADE_MARK, "")
        if not text.strip():
            if s.kind == "stop":
                text = PR["neutral"][tense]
            else:
                continue
        out.append(P.Segment(s.kind, text, s.beat, s.speaker, s.source))
    if out and not any(x.kind == "stop" for x in out):
        out[-1].kind = "stop" if out[-1].kind in ("narrate", "texture") else out[-1].kind
    return P.render(out)


def _fade_safe(t: str, st: dict, sc: _Scene) -> str:
    """Convert prose but leave fade lines (already in the chosen tense) untouched."""
    if FADE_MARK not in t:
        return _convert(t, st, sc)
    pieces = t.split(FADE_MARK)
    return FADE_MARK.join(p if i % 2 else _convert(p, st, sc) for i, p in enumerate(pieces))


def _fade(sentence: str, fades: list[str], used: set[str]) -> str:
    opts = [f for f in fades if f not in used] or fades
    f = _pick(opts, sentence)
    used.add(f)
    return f


# ---------- validation of what the PC is called ----------

_GENDERED = {"he": "he", "him": "he", "his": "he", "himself": "he", "she": "she", "her": "she", "hers": "she", "herself": "she",
             "they": "they", "them": "they", "their": "they", "theirs": "they", "themself": "they", "themselves": "they"}


def check_pc_pronouns(segs: list[P.Segment], style: dict | None, refs: list[dict] = ()) -> list[P.Finding]:
    """A third-person mention of the PC must use the PC's pronouns (U2): in a sentence that names the PC and no other
    person, a pronoun of another set is a finding. Speech by NPCs is checked like narration."""
    if not style or not style.get("pc_first") or not style.get("pronouns"):
        return []
    mine = _GENDERED.get(style["pronouns"]["subj"])
    if not mine:
        return []
    names = {style["pc_first"].lower(), (style.get("pc_full") or "").lower()} - {""}
    others = {x.lower() for r in refs for x in (r.get("full"), r.get("short"), r.get("epithet")) if x}
    out = []
    for i, s in enumerate(segs):
        if s.kind not in ("narrate", "stop", "texture", "speech"):
            continue
        for sent in P.sentences(s.text):
            low = sent.lower()
            pos = [m.start() for n in names for m in re.finditer(rf"\b{re.escape(n)}\b", low)]
            if not pos or any(o and re.search(rf"\b{re.escape(o)}\b", low) for o in others):
                continue
            after = low[min(pos):]
            used = {_GENDERED[w] for w in re.findall(r"[a-z]+", after) if w in _GENDERED}
            if used and mine not in used:
                out.append(P.Finding("pc_pronoun", "repair", i, f"the PC uses {style['pronouns']['subj']}/{style['pronouns']['obj']}", span=sent))
    return out


# ---------- the prompt contract (model narration) ----------

def prompt_lines(c) -> list[str]:
    """Lines for the campaign block of the narrator's system prompt: the player's presentation preferences."""
    from . import security as SEC
    st = getattr(c, "style", None) or {}
    out = []
    if st.get("length", "medium") != "medium":
        out.append(f"Length preference: {st['length']} (the word target already reflects it).")
    tone = PR["tones"].get(st.get("tone") or "")
    if tone:
        out.append(f"Player's preferred manner: {tone['directive']}")
    pr = st.get("pronouns")
    if pr:
        out.append(f"The player's character uses {pr['subj']}/{pr['obj']} pronouns: whenever narration or any person refers to them "
                   "in the third person, use these and never others. Do not invent relatives for them.")
    veils = SEC.clean_items(getattr(c, "veils", []))
    if veils:
        out.append("A veiled topic is never described: write one plain sentence that moves past it (a fade), never its detail.")
    from . import safety as SAFE                       # phase 49: the absolute lines, whatever the player's lines and veils say
    out.append(SAFE.prompt_line())
    return out


def baseline_words(result, c) -> int:
    """Words used by pacing: a model that wrote to a scaled target is measured against the unscaled one, so the player's
    length setting never changes how the story is paced."""
    n = len(P.words(result.text))
    mult = length_mult(getattr(c, "style", None))
    if result.responses and result.path != "template" and mult:
        return round(n / mult)
    return n


# ---------- commands: /style ----------

HELP = ("Style: /style length short|medium|long, /style tone plain|lyrical|terse|wry|grim|off, /style pov second|third, "
        "/style tense present|past, /style line <topic> (never shown), /style veil <topic> (faded out), "
        "/style unline <topic>, /style unveil <topic>, /style reset.")


def summary(config: dict) -> str:
    st = settings(config)
    lines, veils = config.get("lines") or [], config.get("veils") or []
    return (f"Style: length {st['length']}, tone {st['tone'] or 'as the world'}, point of view {st['pov']}, tense {st['tense']}. "
            f"Lines (never shown): {', '.join(lines) or 'none'}. Veils (faded out): {', '.join(veils) or 'none'}. "
            "Change one with /style <setting> <value>; /style reset restores the defaults.")


def command(game, arg: str, request_id: str | None = None):
    from . import security as SEC
    from .turn import TurnResult
    cfg = game.config
    word, _, rest = arg.strip().partition(" ")
    word, rest = word.lower(), rest.strip()
    st = settings(cfg)
    lines, veils = list(cfg.get("lines") or []), list(cfg.get("veils") or [])
    if not word:
        return TurnResult("command", summary(cfg))
    if word == "reset":
        st, said = default_style(), "Style reset to the defaults (your lines and veils are kept)."
    elif word in KINDS:
        opts = {"length": list(PR["lengths"]), "tone": [*PR["tones"], "off"], "pov": PR["povs"], "tense": PR["tenses"]}[word]
        v = rest.lower()
        if v not in opts:
            return TurnResult("command", f"{word.capitalize()} is {st[word] or 'as the world'}. Options: {', '.join(opts)}.")
        st[word] = "" if v == "off" else v
        said = f"{word.capitalize()} set to {v}."
    elif word in ("line", "veil", "unline", "unveil"):
        topic = SEC.clean_field(rest, PR["caps"]["topic"]).lower()
        if not topic:
            return TurnResult("command", f"Say what: /style {word} <topic>.")
        target = lines if word in ("line", "unline") else veils
        kind = "line" if word in ("line", "unline") else "veil"
        if word in ("line", "veil"):
            if topic in target:
                return TurnResult("command", f"'{topic}' is already a {kind}.")
            if len(target) >= PR["caps"]["topics"]:
                return TurnResult("command", f"That is as many {kind}s as can be kept ({PR['caps']['topics']}).")
            target.append(topic)
            if kind == "line":                                   # a line outranks a veil: it is not also faded
                veils = [v for v in veils if v != topic]
            said = (f"'{topic}' is now a line: it will never be shown." if kind == "line"
                    else f"'{topic}' is now a veil: it will be faded out, never described.")
        else:
            if topic not in target:
                return TurnResult("command", f"'{topic}' is not one of your {kind}s.")
            target.remove(topic)
            said = f"'{topic}' is no longer a {kind}."
    else:
        return TurnResult("command", HELP)
    game.config["style"] = st
    game.config["lines"], game.config["veils"] = lines, veils
    log = list(game.store.get_meta("style_log", []))
    log.append({"turn": game.store.last_turn(), "style": st, "lines": lines, "veils": veils})
    with game.store.tx() as db:
        game.store.set_world("config", game.config, db)
        game.store.set_meta("style_log", log[-200:], db)
    return TurnResult("command", said)


def scene_text(store, scene: dict) -> str:
    """What the player read for a stored scene: the latest re-narration's display, else the scene's own, else its text. The stored
    text is canonical (the engine reads it back for variety and continuity); the display is kept beside it."""
    row = store.db.execute("SELECT text, meta FROM scene_revision WHERE turn=? ORDER BY rev DESC LIMIT 1", (scene["turn"],)).fetchone()
    if row:
        return json.loads(row[1]).get("display") or row[0]
    return (scene.get("meta") or {}).get("display") or scene["text"]


def in_force(log: list[dict], turn: int) -> dict | None:
    """The recorded settings that applied to scene `turn`: the latest change made before that scene was played."""
    best = None
    for e in log:
        if e["turn"] < turn:
            best = e
    return best


def opening_card(game) -> str:
    """The briefing a player reads at the start: who they are, how they came, where they woke, who is in the room and what
    they want. Built from projected state and only what the PC could know; the stored seed scene (the designer's
    summary, with every thread and person) is left as it was."""
    from . import calendar as cal
    from . import codex as CDX
    st = game.state
    ents = st["entities"]
    pc = ents[game.pc]
    here = ents.get(pc.get("loc"), {})
    origin = pc.get("origin") or {}
    anchors = origin.get("anchors") or {}
    title = (game.brief or {}).get("title") or "Untitled campaign"
    day = cal.date(st["clock"])["day"]
    wx = cal.weather(game.seed, day)
    town = ents.get(here.get("parent"), {}).get("name")
    lines = [f"# {title}", "", f"You are {pc['name']} ({pc.get('pronoun', 'they')}).", ""]
    from . import character as CHAR                       # who the PC is (phase 46); nothing added without a creation record
    rec = CHAR.recorded(st, game.pc)
    if rec and rec["species"] in CHAR.SPECIES:
        sp = CHAR.SPECIES[rec["species"]]
        bg = CHAR.background_of(rec["species"], rec["background"])
        who = sp["name"] + (f" of the {rec['kindred']} kindred" if rec.get("kindred") else "")
        lines[-2] = f"You are {pc['name']} ({pc.get('pronoun', 'they')}), {('an ' if who[0] in 'aeiou' else 'a ')}{who}" \
                    + (f", {rec['age']} years old" if rec.get("age") else "") + "."
        lines += ([f"Background: {bg['title']}."] if bg else []) + [sp["isekai"], ""]
    if origin.get("background"):
        lines += [origin["background"], ""]
    lines.append(f"It is {cal.fmt(st['clock'])}; {wx['state']}, {wx['temp_c']} C. You are at {here.get('name', 'an unknown place')}"
                 + (f", in {town}." if town else "."))
    present = [k for k, v in ents.items() if v.get("type") == "npc" and v.get("loc") == pc.get("loc") and v.get("status", "alive") == "alive"]
    lines.append("In the room with you: " + (", ".join(CDX.label(game, k) for k in present) if present else "no one") + ".")
    if anchors.get("left_behind"):
        lines.append(f"You left behind: {anchors['left_behind']}.")
    if anchors.get("want"):
        lines.append(f"What you want here: {anchors['want']}.")
    lines += ["", "Say what you do in your own words. /help shows ideas and commands; /codex shows what you know; /confirm none stops \"are you sure?\" questions."]
    return "\n".join(lines) + "\n"
