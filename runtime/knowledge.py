"""Knowledge separation: nobody knows what they never learned (docs/systems/12_knowledge_separation.md).

Holding a claim requires a route (witnessed, told, read, inferred, rumor): `learn` and `tell` events write
beliefs; rumors and group knowledge arrive through the layered `knows()` query over the index. This module is
the firewall around the models: it lists what a viewer holds, finds secret content in any text by distinctive
words, sanitises referee beats before the narrator sees them, and flags narration or NPC lines that reveal a
secret the viewer does not hold. It also guards names: an NPC may address the player by name only after the
player has introduced themself.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import knows as K
from . import prose as P

MIN_LEN = json.loads((Path(__file__).resolve().parents[1] / "rules" / "speech.json").read_text())["distinctive_word_min_len"]
COMMON = set("about above after again against because before being below between could doing during every further having "
             "might other ought should their there these those through under until where which while would years since".split())


def distinctive(statement: str) -> set[str]:
    return {w for w in P.content_words(statement) if len(w) >= MIN_LEN and w not in COMMON}


# ---------- concepts: one key per word family (priority 3, docs/systems/12_knowledge_separation.md section 16a) ----------

LC = P.NR["leak_concepts"]
_GROUP = {w: g[0] for g in LC["groups"] for w in g}
FUNCTION = frozenset(LC["function"]) | COMMON | P.STOP


def _stem(w: str) -> str:
    w = re.sub(r"'s?$", "", w.lower())
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4 and not w.endswith("ss"):
            return w[:-len(suf)]
    return w


def concept(w: str) -> str:
    """A word's family key: the word, or its light stem, looked up in rules leak_concepts.groups ('hocked' -> 'pawn',
    'pendant' -> 'locket', 'owes' -> 'debt'). Idempotent: a key maps to itself."""
    w = w.lower().strip("'")
    if w in _GROUP:
        return _GROUP[w]
    s = _stem(w)
    return _GROUP.get(s, s)


def concepts(text: str, drop: set[str] = frozenset()) -> set[str]:
    """Every word of `text` as its concept, leaving out the words in `drop` (lower-case names)."""
    return {concept(w) for w in P.words(text) if w not in drop}


def signature(statement: str) -> set[str]:
    """What a claim says: its content words (length >= min_len, or any word of a concept group, so 'debt', 'owes' and
    'pawn' count), never a function word. Words, not concepts: a matcher maps both sides to concepts. Names stay in (a
    name is stripped where it is matched, as `leaks` does)."""
    return {w for w in P.words(statement)
            if (len(w) >= LC["min_len"] or w in _GROUP) and w not in FUNCTION and concept(w) not in FUNCTION}


def secret_words(state: dict) -> dict[str, set[str]]:
    return {cid: signature(c["statement"]) for cid, c in state.get("claims", {}).items() if c.get("sensitivity") == "secret"}


def holds(db, holder: str, claim: str, t: int) -> bool:
    return K.knows(db, holder, claim, t).layer < 4


def known_secrets(db, state: dict, holder: str, t: int) -> set[str]:
    return {cid for cid in secret_words(state) if holds(db, holder, cid, t)}


RARITY = P.NR["leak_rarity"]
EVERYDAY = frozenset(RARITY["everyday"])


_COMMON_CACHE: dict = {}


def _common(everyday) -> set[str]:
    key = frozenset(everyday)
    got = _COMMON_CACHE.get(key)
    if got is None:
        got = {concept(w) for w in EVERYDAY | key}
        if len(_COMMON_CACHE) > 64:
            _COMMON_CACHE.clear()
        _COMMON_CACHE[key] = got
    return got


def _name_words(names) -> set[str]:
    return {w for n in names for w in P.words(n)}


def leaks(text: str, secrets: dict[str, set[str]], known: set[str], names: set[str] = frozenset(),
          everyday: set[str] = frozenset()) -> list[str]:
    """Secret claims whose content appears in `text` and that the viewer does not hold: two or more of the secret's
    words, compared as concepts (stem and word family: 'hocked' is 'pawned'), ignoring names of people and places (not
    secret by themselves), weighted by rarity (VAL-08). An everyday word ("night", "nothing", "market"), or one the scene
    itself supplies (`everyday`), weighs a fraction of a rare one, so ordinary scenery that shares two common words with
    a secret is no leak; two rare words still are, and so is every word of the secret at once (with one rare word
    among them: a secret whose only rare word is 'pawned' is told by 'pawned something')."""
    low_names = _name_words(names)
    ws = concepts(text, low_names)                        # a name is dropped as the word it is ("Stolen" in a thread's name),
    common = _common(everyday)                            # never as a concept ("stole" in the text still counts)
    out = []
    for cid, words in secrets.items():
        if cid in known:
            continue
        sig = {concept(w) for w in words if w not in low_names}
        hit = sig & ws
        if len(hit) < 2:
            continue
        weight = sum(RARITY["everyday_weight"] if w in common else 1.0 for w in hit)
        if weight >= RARITY["threshold"] or (hit == sig and any(w not in common for w in hit)):
            out.append(cid)
    return out


def matched_words(text: str, words, names=frozenset()) -> set[str]:
    """The words of `text` whose concept is one of `words` (names left out): what a finding says was shared."""
    low_names = _name_words(names)
    sig = {concept(w) for w in words if w not in low_names}
    return {w for w in P.words(text) if w not in low_names and concept(w) in sig}


def sanitize_beats(beats: list, secrets: dict, pc_known: set, names: set, gate=None) -> int:
    """Referee beats are written by a truth-seeing model; any beat that would hand the narrator a secret the PC
    does not hold (or, with `gate`, any claim the PC may not be shown) is replaced by what is visible. Returns the
    number of beats changed."""
    n = 0
    for b in beats:
        if leaks(b.fact, secrets, pc_known, names) or (gate is not None and gate.blocks(b.fact)):
            b.fact = "show only what the PC can see happen; nothing more is known"
            b.plain = "Whatever else is going on, you cannot tell from here."
            n += 1
    return n


def check_segments(segs: list, ctx: dict, everyday: set[str] = frozenset()) -> list:
    """Narration may not reveal secrets the PC lacks; an NPC line may not reveal secrets that NPC lacks, and may
    not use the PC's name before the PC has introduced themself to that NPC. `everyday`: the scene's own words
    (see leaks). Findings say which words matched (never an id) so a repair knows what to change."""
    out = []
    if not ctx:
        return out
    secrets = {k: set(v) for k, v in ctx.get("secrets", {}).items()}
    names = set(ctx.get("names", []))

    def why(text, cids):
        return "shares " + ", ".join(sorted({w for c in cids for w in matched_words(text, secrets[c], names)})[:4])

    flagged = set()                                       # (segment, claim) already found by the segment on its own
    viewer = {}                                           # segment -> the secrets its viewer holds (model segments only)
    for i, s in enumerate(segs):
        if s.source != "model":
            continue
        if s.kind == "detail":                             # `[detail ENTITY key=value]`: key and value are canon-bound text
            viewer[i] = set(ctx.get("pc_known", []))
            hit = leaks(s.text, secrets, viewer[i], names, everyday)
            if hit:
                out.append(P.Finding("secret_leak", "block", i, why(s.text, hit)))
                flagged.update((i, c) for c in hit)
            continue
        if s.kind == "speech" and s.speaker:
            viewer[i] = set(ctx.get("npc_known", {}).get(s.speaker, []))
            hit = leaks(s.text, secrets, viewer[i], names, everyday)
            if hit:
                out.append(P.Finding("npc_knowledge_leak", "block", i, why(s.text, hit)))
                flagged.update((i, c) for c in hit)
            pcn = ctx.get("pc_names", [])
            if any(n and n.lower() in P.words(s.text) for n in pcn) and s.speaker not in ctx.get("knows_pc_name", []):
                out.append(P.Finding("name_not_known", "block", i, "uses your name before you gave it"))
        else:
            viewer[i] = set(ctx.get("pc_known", []))
            hit = leaks(s.text, secrets, viewer[i], names, everyday)
            if hit:
                out.append(P.Finding("secret_leak", "block", i, why(s.text, hit)))
                flagged.update((i, c) for c in hit)
    # What the player reads is the whole scene, not one segment: a secret told in pieces (a line broken off and taken up
    # again, a fragment another speaker interrupts, narration that completes what was half said, one beat after another)
    # is a secret told. For each secret, the words of every model segment whose viewer does not hold it are read together;
    # a line by someone who does hold it is theirs to say and adds nothing. A piece that is a spoken line is an
    # npc_knowledge_leak (never repaired: the turn fails as for a line that tells it whole); a piece of narration is a
    # secret_leak (that sentence goes).
    for cid, words in secrets.items():
        parts = [i for i in viewer if cid not in viewer[i]]
        if len(parts) < 2:
            continue
        joined = " ".join(segs[i].text for i in parts)
        if cid not in leaks(joined, {cid: words}, set(), names, everyday):
            continue
        for i in parts:
            mine = matched_words(segs[i].text, words, names)
            if not mine or (i, cid) in flagged:
                continue
            sg = segs[i]
            kind = "npc_knowledge_leak" if sg.kind == "speech" and sg.speaker else "secret_leak"
            span = next((x.strip() for x in P.sentences(sg.text) if mine & set(P.words(x))), None) if kind == "secret_leak" else None
            out.append(P.Finding(kind, "block", i, "shares, with the rest of the scene, " + ", ".join(sorted(mine)[:4]), span=span))
    return out


# ---------- the prompt gate: what a viewer may be shown (priority 3, section 16a of the knowledge doc) ----------
#
# Prevention, not detection: before any model context is assembled, every piece of canon that carries a claim the viewer
# does not hold is left out. A piece that names its claim (a memory line's event or belief, a plan's claims, a history
# line's event) is judged by that id (structural); a piece of free text is judged by the claim's own words (verbatim or
# near-verbatim: the engine writes its lines from claim statements, so a paraphrase only ever comes from a model, which
# the post-hoc check above reads). The narrator's viewer is the PC; a speaker's plan is read by the narrator too, so it
# may carry only what the PC may be shown AND what that speaker holds; the referee sees the PC's side of what is known.

GATED_SENSITIVITY = ("secret", "private")
SCREENED_FACT = "show only what you can see happen; nothing more is known"
SCREENED_PLAIN = "Whatever else is going on, you cannot tell from here."
SCREENED_SAY = "says nothing of substance on that"
REPLACE = {"fact": SCREENED_FACT, "plain": SCREENED_PLAIN, "say": SCREENED_SAY}
KEEP_KEYS = frozenset({"id", "kind", "speaker", "act", "claims", "topic_id", "mandatory", "stop", "voice", "term", "max_words",
                       "pronoun", "full", "short", "epithet", "known", "denied", "leave_reason", "habit"})


def restricted(state: dict) -> dict[str, dict]:
    """Claims nobody holds without a route: secrets, private matters, and the clues and truth of a mystery that is not
    yet public. Public and local talk (news, a reputation) is not gated here: it reaches a town through the place layer."""
    out = {}
    for cid, c in (state.get("claims") or {}).items():
        sens = c.get("sensitivity")
        if sens in GATED_SENSITIVITY or (sens != "public" and ((c.get("reveal") or {}).get("mystery") or c.get("kind") in ("clue", "mystery_truth"))):
            out[cid] = c
    return out


def staged_holds(state: dict, holder: str, cid: str) -> bool:
    """An open belief in this (possibly staged, not yet indexed) state."""
    return any(b["claim_id"] == cid and b.get("valid_to") is None for b in K.held(state, holder))


def taught(events, listener: str) -> set[str]:
    """The claims a list of (staged) events teaches `listener`: a tell to them, a learn of theirs."""
    out = set()
    for e in events or ():
        p = e.get("payload") or {}
        if p.get("claim_id") and ((e.get("kind") == "tell" and p.get("listener") == listener)
                                  or (e.get("kind") == "learn" and p.get("entity") == listener)):
            out.add(p["claim_id"])
    return out


def gate_data(state: dict, holds_fn, viewers, told: dict | None = None) -> dict:
    """The gate's data for one turn (validation-only, never sent): each restricted claim's words, the words of every
    claim that is not restricted (talk anyone may repeat weighs as everyday), and which restricted claims each viewer
    holds. `holds_fn(holder, cid)` is the one holding rule (staged beliefs, then the knows() layers); `told` adds what a
    viewer is told this very turn (a tell staged for them, the claims a speech plan carries to the PC)."""
    rs = restricted(state)
    sigs = {cid: sorted(signature(c.get("statement", ""))) for cid, c in sorted(rs.items())}
    wanted = {concept(w) for ws in sigs.values() for w in ws}   # only a withheld claim's own words can weigh (kept small in meta)
    public = sorted({w for cid, c in (state.get("claims") or {}).items() if cid not in rs
                     for w in signature(c.get("statement", "")) if concept(w) in wanted})
    told = told or {}
    held = {v: sorted(cid for cid in rs if cid in told.get(v, ()) or holds_fn(v, cid)) for v in dict.fromkeys(viewers) if v}
    return {"restricted": sigs, "public": public, "held": held}


class Gate:
    """What one viewer (or several at once: a speaker's plan is read by the narrator) may be shown."""

    def __init__(self, data: dict | None, names=(), viewers=()):
        data = data or {}
        self.names = set(names)
        self.public = set(data.get("public", ()))
        sigs = data.get("restricted", {})
        held = data.get("held", {})
        self.blocked: dict[str, set[str]] = {}
        for v in viewers:
            mine = set(held.get(v, ()))
            self.blocked.update({cid: set(w) for cid, w in sigs.items() if cid not in mine})

    def claims(self, cids) -> list[str]:
        """Structural: the claims of `cids` this viewer may not be shown."""
        return [c for c in (cids or ()) if c in self.blocked]

    def blocks(self, text: str) -> list[str]:
        """The withheld claims `text` carries: their rare words (as the post-hoc check reads them, with words of public
        talk weighing as everyday), or every one of their words, names included."""
        if not text or not self.blocked or not isinstance(text, str):
            return []
        hit = leaks(text, self.blocked, set(), self.names, self.public)
        ws = concepts(text)
        hit += [cid for cid, sig in self.blocked.items() if cid not in hit and len(sig) >= 2 and {concept(w) for w in sig} <= ws]
        return hit

    def screen(self, obj, key: str | None = None):
        """(obj without what this viewer may not be shown, number of pieces left out). In a list a blocked string is
        dropped; in a dict it is replaced (a beat's fact by what is visible, a planned line by saying nothing of
        substance, anything else by nothing). Ids and engine codes are never read as text."""
        if isinstance(obj, str):
            return (None, 1) if self.blocks(obj) else (obj, 0)
        if isinstance(obj, list):
            out, n = [], 0
            for x in obj:
                y, k = self.screen(x)
                n += k
                if y is not None:
                    out.append(y)
            return out, n
        if isinstance(obj, dict):
            out, n = {}, 0
            for k, v in obj.items():
                if k in KEEP_KEYS:
                    out[k] = v
                    continue
                y, m = self.screen(v, k)
                n += m
                out[k] = REPLACE.get(k, "") if y is None else y
            return out, n
        return obj, 0
