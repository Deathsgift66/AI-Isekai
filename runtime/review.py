"""/review (alias /reinterpret): the player says what they meant by their LAST turn, and that turn is redone that way
(docs/systems/65_review.md).

Canon is never edited. One commit appends a `turn_superseded` event (a new kind, no SEMANTICS bump: it projects to the state
before the superseded batch) followed by the replacement turn, played through the whole turn pipeline (reader, safety doors,
interpretation, mechanics, `outcome.authorise_outcome`, the digest-sealed commit, narration) against the world as it stood
before the superseded turn. The replacement keeps the superseded turn's dice slot (referee.roll(seed, turn)), so a review can
never reroll. The superseded events and scene stay in the log and the hash chain (the audit record); every read that builds a
scene, a conversation, a recollection or a debt leaves them out (store.superseded, index void rows).

Limits: only the most recent committed turn of the player, only while it is the head; a replacement turn cannot itself be
reviewed; a reading that means the same deed as the original is refused ("That is what happened."), free. Quota: one free
reinterpretation per `free_every_turns` turns used (the campaign billing meter, all months it keeps), otherwise one turn.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import cost as COST
from . import project
from . import supersede as SUP

RV = json.loads((Path(__file__).resolve().parents[1] / "rules" / "review.json").read_text())
T = RV["text"]
_CMD = re.compile(r"^/(?:" + "|".join(RV["commands"]) + r")\b\s*", re.I)


def is_review(text: str) -> bool:
    return bool(_CMD.match(text or ""))


# ---------- what the player meant: one plainly stated line ----------

_LEAD = re.compile(r"^(?:(?:no|nope|sorry|oops|whoops|actually|well|ah|oh|sorry\s+no|my\s+bad|my\s+mistake)\b[\s,.!:;—–-]*)+", re.I)
# "what I meant was X", "what I wanted was to X": the frame that says what follows is the meaning
_WHAT = re.compile(r"^what\s+(?:i|we)\s+(?:really\s+)?(?:meant|mean|wanted|intended|was\s+trying|were\s+trying|tried)"
                   r"(?:\s+to\s+(?:do|say))?\s+(?:was|is)\b[\s,:;—–-]*", re.I)
# "I meant X", "I meant to X", "I meant that I X", "I wanted to X", "I was trying to X"
_MEANT = re.compile(r"^(?:i|we)\s+(?:really\s+|actually\s+|only\s+|just\s+)?(?:meant|mean|wanted|intended|was\s+trying|were\s+trying|tried|was\s+going)"
                    r"(?:\s+(?:that|was))?\b[\s,:;—–-]*", re.I)
# a trailing contrast names what was NOT meant: ", not the king", "instead of the king", "rather than the king"
# (a bare "not" is grammatical negation of the statement itself: "I did not steal", "I will not pay you". It names what was not
# meant only after a real boundary, a comma, semicolon or dash, or "but"; "instead of" and "rather than" are contrasts anywhere.
# Never inside quoted speech.)
_CONTRAST = re.compile(r"(?:\s*[,;—–-]\s*(?:but\s+)?|\s+but\s+)not\s+([^,;.!?]+?)\s*[.!]*$"
                       r"|\s*[,;—–-]?\s*(?:but\s+)?(?:instead\s+of|rather\s+than)\s+([^,;.!?]+?)\s*[.!]*$", re.I)
_DET = re.compile(r"^(?:the|a|an|that|this|those|these|my|his|her|their|its)\b", re.I)


def _contrast(x: str) -> tuple[str, str | None]:
    for m in _CONTRAST.finditer(x):
        if len(re.findall(r"[\"“”]", x[:m.start()])) % 2:          # inside quoted speech: the words are the player's own
            continue
        if x[:m.start()].strip():
            return x[:m.start()].strip(), (m.group(1) or m.group(2)).strip()
    return x.strip(), None


def explicit_speech(line: str) -> bool:
    """The line says words on purpose: quoted, or "I say ...", "I ask him ...". A line the reader only took as words because it
    read no deed in it is no plain line for a review."""
    if re.search(r"[\"“”‘’]|(?:^|\s)'\w", line):
        return True
    m = re.match(r"^(?:i|we)\s+(\w+)", line.strip(), re.I)
    return bool(m and m.group(1).lower() in RV["speech_verbs"])


def extract(arg: str, original: str = "") -> str | None:
    """The plainly stated deed or line in an explanation, or None. "I meant I punch the knight, not the king" is "I punch the
    knight"; "what I meant was to give 3 copper" is "I give 3 copper"; "I meant the knight, not the king" puts the knight where
    the original line named the king; a bare restatement ("punch the knight", "I punch the knight") is itself. What follows is
    an ordinary line: the turn pipeline reads it, its own correction tails included ("I punch the king - no, the knight")."""
    x = re.sub(r"\s+", " ", (arg or "")).strip()[:RV["explanation_max_chars"]]
    x = _LEAD.sub("", x).strip()
    framed = False
    for rx in (_WHAT, _MEANT):
        m = rx.match(x)
        if m and x[m.end():].strip():
            x, framed = x[m.end():].strip(), True
            break
    x = _LEAD.sub("", x).strip() if framed else x
    if re.match(r"^to\s+[a-z]", x, re.I):              # "I meant to punch the knight"
        x = "I " + x[3:].lstrip()
    x, not_meant = _contrast(x)
    if not_meant and original and (_DET.match(x) or re.match(r"^\d", x) or re.match(r"^[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?$", x)):
        # only the part that was misread is given: it takes the place of the words it was confused with
        pat = re.compile(r"\b" + re.escape(not_meant) + r"\b", re.I)
        if pat.search(original):
            x = pat.sub(x, original, count=1)
            x = re.sub(r"\b(\w+)\s+\1\b", r"\1", x, flags=re.I)      # "3 copper copper": the unit said twice
            framed = True
    if not re.search(r"[A-Za-z]", x):
        return None
    if _DET.match(x) and not re.search(r"[\"“]", x):
        return None                                      # a thing alone, and nothing to put it in: what was meant is not plain
    if not re.match(r"^(?:i|we)\b", x, re.I) and not re.match(r"^[\"“‘']", x):
        x = "I " + x[0].lower() + x[1:]                  # "punch the knight": the imperative of a restatement
    return x.rstrip()


def meaning(d: dict) -> tuple:
    """The deed of a reading: kind, target(s), amounts (and the words, for speech). Two readings with the same meaning are the
    same turn: a review of one into the other is refused."""
    d = d or {}
    return (d.get("verb"), d.get("family") or "", tuple(sorted(d.get("targets") or [])), d.get("qty"), d.get("itype") or "",
            d.get("minutes"), d.get("until_part") or "", bool(d.get("next_day")), _rest(d),
            re.sub(r"\W+", " ", (d.get("speech") or "").lower()).strip(), _mark(d), _deed(d), _gift(d), _words(d))


_SMALL = {"i", "we", "meant", "the", "a", "an", "my", "our", "your", "his", "her", "their", "its", "some", "this", "that", "these",
          "those", "then", "and", "please", "just", "for"}
_NUM = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
        "ten": "10", "eleven": "11", "twelve": "12", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "hundred": "100"}


def _words(d: dict) -> tuple:
    """The content words of the line: what it names and how much. Some deeds (store, retrieve, a give of one carried thing)
    take their goods and amount from the words alone, so a review naming other goods or another amount is a different turn.
    Articles, possessives, number spelling and a plural -s do not change it. A replay never rerolls (the dice slot is kept),
    so erring toward 'different' costs nothing but the credit the player chose to spend."""
    out = set()
    for t in re.findall(r"[a-z0-9]+", (d.get("text") or "").lower()):
        if t in _SMALL:
            continue
        t = _NUM.get(t, t)
        out.add(t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t)
    return tuple(sorted(out))


def _rest(d: dict) -> str:
    """How a wait is spent, in the words survival reads: asleep or awake ('I wait 8 hours' is not 'I sleep 8 hours')."""
    if d.get("verb") not in ("wait", "rest", "sleep"):
        return ""
    from . import survival as SURV
    text = d.get("text") or ""
    return "awake" if SURV.AWAKE_RE.search(text) else ("asleep" if SURV.SLEEP_RE.search(text) else "")


def _mark(d: dict) -> str:
    """How the words end: a question, an exclamation or a statement. The speech act (and so what the listener comes to hold)
    follows it: 'The bridge is broken.' tells, 'The bridge is broken?' asks."""
    tail = re.sub(r"[\s\"'\u201c\u201d\u2018\u2019)\]]+$", "", (d.get("speech") or ""))
    end = re.search(r"[.!?\u2026]+$", tail)
    end = end.group(0) if end else ""
    return "?" if "?" in end else ("!" if "!" in end else "")


_GIFT_SKIP = {"i", "we", "the", "a", "an", "my", "our", "your", "his", "her", "their", "some", "this", "that", "to", "for", "it", "over"}


def _gift(d: dict):
    """A give with no stated kind and amount hands over a single carried thing, chosen from its words (outcomes.carried_item):
    "give the table leg to Tat" is not "give the bench leg to Tat". The words left once the giving, the recipient and the
    little words are taken out are the thing."""
    if d.get("verb") != "give" or d.get("itype"):
        return None
    toks = re.findall(r"[a-z0-9]+", (d.get("text") or "").lower())
    toks = toks[1:] if toks and toks[0] in ("i", "we") else toks
    toks = toks[1:]                                      # the verb (give, hand, pass, ...)
    who = set(re.findall(r"[a-z0-9]+", (d.get("target_text") or "").lower()))
    return tuple(sorted({t for t in toks if t not in _GIFT_SKIP and t not in who}))


def _deed(d: dict):
    """An attempt with no target (open, or of a named family such as climb) has its deed only in its words: the operation and the things it is
    done to and with ("break a leg off the table" is not "break a leg off the bench"). Anything else has it in its fields."""
    if d.get("verb") != "attempt" or d.get("targets"):
        return None                                      # a named family with no target ("climb") still differs by its words
    text = d.get("text") or ""
    try:
        from . import things as TH
        verb, phrases = TH._phrases(text)
        if verb:
            return (verb, tuple((p, tuple(np)) for p, np in phrases))
    except Exception:                                    # noqa: BLE001 - a reading aid never breaks a review
        pass
    return re.sub(r"\W+", " ", re.sub(r"^\s*i\s+", "", text.lower())).strip()


# ---------- quota (campaign billing meter; docs/systems/65_review.md) ----------

def turns_used(store) -> int:
    """Turns used on the campaign's billing meter, every month it keeps (cost.record). A paid review counts there; a free one
    does not."""
    return sum(int(m.get("turns", 0)) for m in (store.get_meta("billing", {}) or {}).values())


def free_left(store) -> int:
    return max(0, turns_used(store) // RV["free_every_turns"] - int(store.get_meta("free_reviews_used", 0) or 0))


def usage_line(store) -> str:
    return T["left"].format(n=free_left(store))


# ---------- the head turn ----------

def head(game):
    """(scene, first seq, last seq) of the player's most recent committed turn if it is still the head, else the refusal text."""
    st = game.store
    last = st.last_turn()
    sc = st.scene(last) if last >= 1 else None
    if sc is None or last in st.hidden_turns():
        return T["nothing"]
    meta = sc["meta"] or {}
    if not sc.get("request_id") or meta.get("kind") in ("seed", "correction") or "intent" not in meta:
        return T["not_head"] if last >= 1 and game.store.db.execute("SELECT 1 FROM scene WHERE turn < ? AND turn >= 1 AND request_id IS NOT NULL",
                                                                     (last,)).fetchone() else T["nothing"]
    if meta.get("review"):
        return T["twice"]
    lo, hi, n = st.db.execute("SELECT min(seq), max(seq), count(*) FROM event WHERE turn=?", (last,)).fetchone()
    head_seq = st.head()[0]
    if n == 0:
        lo, hi = head_seq + 1, head_seq
    if hi != head_seq or n != hi - lo + 1:
        return T["not_head"]
    return sc, lo, hi


def pending_question(game, request_id: str) -> bool:
    """The player's last line was answered with a question (a clarification or a confirmation), after their last turn: a
    /review then answers that question, as any line would; nothing committed is redone."""
    if game._pending() is not None:
        return True
    last = game.store.last_turn()
    row = game.store.db.execute("SELECT created_at FROM scene WHERE turn=?", (last,)).fetchone()
    q = game.store.db.execute("SELECT response, finished_at, turn FROM request WHERE state='committed' AND request_id != ? "
                              "AND finished_at IS NOT NULL ORDER BY finished_at DESC LIMIT 1", (request_id,)).fetchone()
    if not q or not q[0] or q[2] is not None:
        return False
    kind = json.loads(q[0]).get("kind")
    return kind in ("clarify", "confirm") and (row is None or q[1] >= row[0])


# ---------- the command ----------

def command(game, text: str, request_id: str, t_play: float, on_echo=None):
    """`/review <explanation>` (from Game._play, after admission, the rate limit and the input safety door)."""
    from .turn import READ_ONLY_TEXT, TurnResult
    arg = _CMD.sub("", text, count=1).strip()
    if game.read_only():
        return game._free(request_id, TurnResult("error", READ_ONLY_TEXT))
    pend = game.store.get_meta("pending_confirm")
    if isinstance(pend, dict) and pend.get("kind") == "review":    # a new /review replaces a question an earlier one asked
        game._drop_pending()
    elif pending_question(game, request_id):                      # a question is open: the explanation answers it
        line = extract(arg)
        if line is None:
            return game._free(request_id, TurnResult("command", T["how"]))
        return game._play_line(line, request_id, on_echo, t_play)
    return run(game, arg, request_id, t_play, on_echo)


def runs_reinterpretation(game, request_id: str) -> bool:
    """Whether a /review sent now redoes the last turn (a reinterpretation the free credit can pay for), rather than answer
    an ordinary open question with a plain turn: `command`'s routing, read without running it."""
    pend = game.store.get_meta("pending_confirm")
    if isinstance(pend, dict) and pend.get("kind") == "review":
        return True
    return not pending_question(game, request_id)


def answers_pending(pending, reply: str) -> bool:
    """Whether `reply` answers the question a review asked (a yes, or the amount or journey it asked for), and so plays
    that review: the one test the turn and the account gate share. Any other line cancels the question instead."""
    from . import agency as AGN
    return isinstance(pending, dict) and pending.get("kind") == "review" and (
        AGN.is_confirmation(reply) or pending.get("inner") in ("amount", "journey"))


def answer(game, pending: dict, reply: str, request_id: str, t_play: float, on_echo=None):
    """The reply to a question a review asked (its risk, an amount, a journey): the same review again, with that answer."""
    asked = {"text": pending["text"], "kind": pending.get("inner"), "family": pending.get("family"),
             "seq": pending.get("seq"), "loc": pending.get("loc"), "clock": pending.get("clock")}
    r = run(game, pending.get("arg", ""), request_id, t_play, on_echo, asked=asked, reply=reply)
    left = game.store.get_meta("pending_confirm")
    if game.store.request_state(request_id) != "failed" and isinstance(left, dict) and left.get("kind") == "review" \
            and left.get("arg") == pending.get("arg") and left.get("text") == pending.get("text"):
        game._drop_pending()                             # answered: the question is spent, whatever came of it
    return r


def run(game, arg: str, request_id: str, t_play: float, on_echo=None, asked: dict | None = None, reply: str | None = None):
    from .turn import TurnResult
    got = head(game)
    if isinstance(got, str):
        return game._free(request_id, TurnResult("command", got))
    sc, first, last = got
    line = extract(arg, (sc["meta"].get("intent") or {}).get("text") or "")
    if line is None:
        return game._free(request_id, TurnResult("command", T["how"]))
    from . import safety as SAFE
    if (refused := SAFE.recheck(game, line, request_id)) is not None:
        return refused                                   # the line a review would play passes the input door itself, as typed
    free = free_left(game.store) > 0
    month = COST.ledger(game.store, game.now_fn())
    refused = COST.admit(game.config, month)
    if refused == "turns" and not free and not getattr(game, "account_admitted", False):
        # an account-managed game was admitted against the account's allowance (Account.play); the token cap is still
        # checked on its own in _play_line
        return game._refuse(request_id, TurnResult("limit", T["no_turns"]))
    ctx = enter(game, sc, first, last, line, arg, request_id, free)
    try:
        return game._play_line(reply if asked is not None else line, request_id, on_echo, t_play, asked=asked)
    finally:
        leave(game, ctx)


def enter(game, sc: dict, first: int, last: int, line: str, arg: str, request_id: str, free: bool) -> dict:
    """Review mode: the game stands on the world before the superseded turn, with the marker applied, its index rewound, the
    superseded scene and events out of every read, and the superseded turn's dice slot."""
    store, head_state = game.store, game.state
    base = store.state_at(first - 1)
    turn = store.last_turn() + 1
    seq = head_state["seq"] + 1
    marker = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": base["clock"], "t_end": base["clock"],
              "kind": SUP.SUPERSEDED_KIND, "participants": [], "changes": [], "visibility": "private",
              **project.stamp(), "recorded_at": game.now_fn(), "summary": "", "salience": 0,
              "payload": {"turn": sc["turn"], "first_seq": first, "last_seq": last,
                          "event_ids": [r[0] for r in store.db.execute("SELECT id FROM event WHERE seq BETWEEN ? AND ? ORDER BY seq", (first, last))],
                          "request_id": sc.get("request_id"), "reason": "player_reinterpretation",
                          "explanation": arg[:RV["explanation_max_chars"]], "replacement_request_id": request_id}}
    restored = SUP.apply(head_state, marker, base=base)
    pc0 = game.pc
    while pc0 not in restored["entities"] and head_state["entities"].get(pc0, {}).get("heir_of"):
        pc0 = head_state["entities"][pc0]["heir_of"]        # a death the superseded turn ended in is undone with it
    orig = dict(sc["meta"].get("intent") or {})
    if sc["meta"].get("intent2"):
        orig["intent2"] = sc["meta"]["intent2"]
    ref = sc["meta"].get("referee") or {}
    if not orig.get("targets") and isinstance(ref.get("target"), str):
        orig["targets"] = [ref["target"]]                # a confirmed attempt names its target in the referee's resolution
    ctx = {"turn": sc["turn"], "first": first, "last": last, "marker": marker, "base_seq": head_state["seq"], "free": free,
           "line": line, "arg": arg, "orig": orig, "orig_request": sc.get("request_id"),
           "head_state": head_state, "head_pc": game.pc, "pc0": pc0, "restored": restored, "done": False,
           "range": {"turn": sc["turn"], "first": first, "last": last, "marker": seq, "by": turn, "request_id": sc.get("request_id")},
           "head_loc": head_state["entities"][game.pc]["loc"], "head_clock": head_state["clock"]}
    store.hiding = [ctx["range"]]
    game._review, game._dice_turn = ctx, sc["turn"]
    game.state, game.pc = restored, pc0
    game.memory.rewind(first - 1, base)
    game._codex_mentions = None                          # derived from scenes: rebuilt without the superseded one (codex.py)
    return ctx


def leave(game, ctx: dict) -> None:
    """Out of review mode. Committed: the game already stands on the new head. Not committed: back on the head as it is."""
    store = game.store
    store.hiding = []
    game._review, game._dice_turn = None, None
    if ctx["done"]:
        return
    if store.head()[0] == ctx["head_state"]["seq"]:
        game.state, game.pc = ctx["head_state"], ctx["head_pc"]
    else:                                                # something else committed meanwhile: whatever the head is now
        game.state = store.state_at()
        game.pc = store.get_meta("pc_id", ctx["head_pc"])
        game._follow_lineage()
    try:
        game.memory.catch_up()                           # the rewound index replays the (unchanged) tail from canon
    except Exception as e:                               # noqa: BLE001 - derived data: rebuilt on the next read
        game.memory.stale = True
        game._incident("review", e)


# ---------- inside the turn pipeline (turn.Game._play_line, review mode) ----------

def check_reading(game, parsed, asked, second=None) -> str | None:
    """The refusal text when the replacement reading cannot be played as a review, else None: words the reader only took as
    words (no plain line), or the same deed as the original turn's committed reading."""
    ctx = game._review
    if asked is not None and asked.get("kind") != "amount":
        return None                                      # a yes to the very line this review checked when it asked
    d = parsed.to_dict()
    if asked is None and d.get("verb") == "talk" and not explicit_speech(ctx["line"]):
        return T["how"]
    d2 = second.to_dict() if hasattr(second, "to_dict") else None      # a compound turn's second action is part of its meaning
    if meaning(d) == meaning(ctx["orig"]) and (meaning(d2) if d2 else None) == (meaning(ctx["orig"].get("intent2")) if ctx["orig"].get("intent2") else None):
        return T["same"]
    return None


def question(game, text: str, kind: str, family, db) -> None:
    """A question the replacement raises (a risk to confirm, an amount, a journey) is bound to the REAL head, with the review
    it belongs to: a yes (or the amount) plays the review again with that answer (`answer`)."""
    ctx = game._review
    game.store.set_meta("pending_confirm", {"text": text, "kind": "review", "inner": kind, "family": family, "arg": ctx["arg"],
                                            "seq": ctx["base_seq"], "loc": ctx["head_loc"], "clock": ctx["head_clock"]}, db)


def decorate(game, r):
    """A clarification or confirmation inside a review says what it is about. A clarification is the review command's own
    answer (kind `command`): it is no question pending on a line, so the next /review is a review again."""
    from dataclasses import replace
    if r.kind == "confirm":
        return replace(r, text=T["ask"] + r.text[:1].lower() + r.text[1:])
    if r.kind == "clarify":
        return replace(r, kind="command", text=r.text if r.text == T["how"] else r.text + T["not_done"])
    return r


def commit_meta(game) -> dict:
    """Meta written in the review's own commit (sealed with it): the superseded range, the free count, the PC before a death
    that the superseded turn ended in, and the bookkeeping of that turn's steps."""
    ctx, st = game._review, game.store
    out = {"superseded": list(st.get_meta("superseded", []) or []) + [ctx["range"]]}
    if ctx["free"]:
        out["free_reviews_used"] = int(st.get_meta("free_reviews_used", 0) or 0) + 1
    if ctx["pc0"] != st.get_meta("pc_id"):
        out["pc_id"] = ctx["pc0"]
    for k in ("last_breach", "discretion_proposal"):
        v = st.get_meta(k)
        if isinstance(v, dict) and v.get("turn") == ctx["turn"]:
            out[k] = None
    if st.get_meta("turn_limit_notice") == ctx["turn"]:
        out["turn_limit_notice"] = None
    return out


def scene_meta(game) -> dict:
    ctx = game._review
    return {"superseded_turn": ctx["turn"], "superseded_request_id": ctx["orig_request"], "free": ctx["free"],
            "explanation": ctx["arg"][:RV["explanation_max_chars"]], "line": ctx["line"]}


def response_text(game, shown: str) -> str:
    ctx = game._review
    used = turns_used(game.store) + (0 if ctx["free"] else 1)
    left = max(0, used // RV["free_every_turns"] - int(game.store.get_meta("free_reviews_used", 0) or 0) - (1 if ctx["free"] else 0))
    tail = ("" if ctx["free"] else T["paid"] + " ") + T["left"].format(n=left)
    line = ctx["line"] if re.search(r"[.!?\"\u201d']$", ctx["line"]) else ctx["line"] + "."
    return T["redone"].format(line=line) + "\n\n" + shown + f"\n\n({tail})"


def void_triples(game) -> list:
    """Index triples of the superseded seqs and the marker: void rows only (index._update), over the rewound index."""
    ctx = game._review
    r = ctx["restored"]
    evs = game.store.events(ctx["first"], ctx["last"]) + [ctx["marker"]]
    return [(r, r, e) for e in evs]


def finish(game, response_text_: str) -> None:
    """After the commit: the safety log, append-only, is annotated when the superseded turn's moment holds an incident."""
    ctx = game._review
    ctx["done"] = True
    game._codex_mentions = None                          # the superseded scene's mentions were never heard (codex.py)
    try:
        from . import safety as SAFE
        if SAFE._has(game.store.db) and game.store.db.execute("SELECT 1 FROM safety_incident WHERE turn=? LIMIT 1", (ctx["turn"],)).fetchone():
            SAFE.log_action(game.store, "system", "reinterpreted", reason="player reinterpretation (/review); the record stands",
                            detail={"superseded_turn": ctx["turn"], "replacement_turn": ctx["marker"]["turn"],
                                    "replacement_result": response_text_[:200], "at": round(time.time(), 3)})
    except Exception as e:                               # noqa: BLE001 - an annotation never fails the committed turn
        game._incident("review", e)

