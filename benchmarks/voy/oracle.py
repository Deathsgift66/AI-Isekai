"""Independent oracles for the VOY family. Raw SQL over a campaign database file plus plain JSON arithmetic.

Nothing here imports `runtime`: money and items are recomputed from each event's recorded `changes`, the PC's words from the
`utterance` events, standing offers from the stored scene contract. A test that disagrees with the engine's own state
therefore disagrees with an independent reading of the log, not with a helper under test.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict

CURRENCY = ("copper", "silver", "gold")


def connect(path) -> sqlite3.Connection:
    """A separate read-only connection: the oracle never shares the engine's handle."""
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def events(path) -> list[dict]:
    db = connect(path)
    try:
        return [json.loads(b) | {"_turn": t} for t, b in db.execute("SELECT turn, body FROM event ORDER BY seq")]
    finally:
        db.close()


def scenes(path) -> dict[int, dict]:
    db = connect(path)
    try:
        return {t: {"text": tx, "segments": json.loads(sg), "meta": json.loads(me)}
                for t, tx, sg, me in db.execute("SELECT turn, text, segments, meta FROM scene ORDER BY turn")}
    finally:
        db.close()


def pc_id(evs: list[dict]) -> str:
    for e in evs:
        if e["kind"] == "create_entity" and e["payload"]["entity"]["type"] == "pc":
            return e["payload"]["entity"]["id"]
    raise AssertionError("no PC in the log")


def entity_types(evs: list[dict]) -> dict[str, str]:
    return {e["payload"]["entity"]["id"]: e["payload"]["entity"]["type"] for e in evs if e["kind"] == "create_entity"}


# ---------- inventories recomputed from the log ----------

def replay_inventories(evs: list[dict]):
    """(inventory per entity, violations). Starts from each create_entity's recorded inventory and applies every change
    on an `inventory.<item>` path. A violation is a `before` that disagrees with the running value, an `inc` whose
    after != before + delta is not checkable (no delta field), so `inc` is checked as after >= 0 and consistent with before."""
    inv: dict[str, dict[str, int]] = {}
    bad: list[str] = []
    for e in evs:
        if e["kind"] == "create_entity":
            ent = e["payload"]["entity"]
            inv[ent["id"]] = dict(ent.get("inventory") or {})
        for ch in e.get("changes", []):
            m = re.fullmatch(r"inventory\.(.+)", ch["path"])
            if not m:
                continue
            ent, item = ch["entity"], m.group(1)
            have = inv.setdefault(ent, {})
            cur = have.get(item, 0)
            if ch.get("before") not in (None, cur) and not (ch.get("before") == 0 and item not in have):
                bad.append(f"{e['id']}: {ent}.{item} before={ch.get('before')} but running value {cur}")
            have[item] = ch["after"]
            if not isinstance(ch["after"], int) or ch["after"] < 0:
                bad.append(f"{e['id']}: {ent}.{item} after={ch['after']} (negative or not whole)")
    return {k: {i: q for i, q in v.items() if q} for k, v in inv.items()}, bad


def pc_deltas_by_turn(evs: list[dict], pc: str) -> dict[int, dict[str, int]]:
    out: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in evs:
        for ch in e.get("changes", []):
            if ch["entity"] == pc and ch["path"].startswith("inventory."):
                out[e["_turn"]][ch["path"].split(".", 1)[1]] += ch["after"] - (ch.get("before") or 0)
    return {t: {i: d for i, d in v.items() if d} for t, v in out.items()}


def transfers(evs: list[dict]) -> list[dict]:
    return [{"seq": e["seq"], "turn": e["_turn"], **{k: e["payload"].get(k) for k in ("from", "to", "itype", "item", "qty", "for")}}
            for e in evs if e["kind"] == "transfer"]


def transfer_balanced(evs: list[dict]) -> list[str]:
    """Every transfer moves goods, never makes them: per event, per item, the changes sum to zero."""
    bad = []
    for e in evs:
        if e["kind"] != "transfer":
            continue
        tot: dict[str, int] = defaultdict(int)
        for ch in e["changes"]:
            if ch["path"].startswith("inventory."):
                tot[ch["path"]] += ch["after"] - (ch.get("before") or 0)
        for p, d in tot.items():
            if d:
                bad.append(f"{e['id']} {p} net {d}")
    return bad


def pc_debit_events(evs: list[dict], pc: str, after_turn: int = 0, upto_turn: int = 10 ** 9) -> list[dict]:
    """Events in the turn window that take any item from the PC."""
    out = []
    for e in evs:
        if not after_turn <= e["_turn"] <= upto_turn:
            continue
        for ch in e.get("changes", []):
            if ch["entity"] == pc and ch["path"].startswith("inventory.") and ch["after"] < (ch.get("before") or 0):
                out.append(e)
                break
    return out


BINDING_KINDS = ("transfer", "tenancy", "promise", "faction", "estate", "estate_close", "origin")


def binding_events(evs: list[dict], pc: str, turn: int) -> list[dict]:
    """Events of this turn that bind or charge the PC: a transfer from or to the PC, a tenancy, a promise, a faction event."""
    out = []
    for e in evs:
        if e["_turn"] != turn:
            continue
        p = e.get("payload", {})
        if e["kind"] == "transfer" and pc in (p.get("from"), p.get("to")):
            out.append(e)
        elif e["kind"] in ("tenancy", "promise", "faction", "break_promise", "fulfil") and (e["kind"] != "tenancy" or p.get("entity") == pc):
            out.append(e)
    return out


# ---------- words ----------

def norm(s: str) -> str:
    """Case, quotes, punctuation and spacing folded: what is left is the words in order."""
    s = s.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]+", " ", s.lower())).strip()


def pc_utterances(evs: list[dict], pc: str) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = defaultdict(list)
    for e in evs:
        if e["kind"] == "utterance" and e["payload"]["speaker"] == pc:
            out[e["_turn"]].append(e["payload"])
    return out


def events_of_turn(evs: list[dict], turn: int) -> list[dict]:
    return [e for e in evs if e["_turn"] == turn]


# ---------- standing offers, from the stored scene contract ----------

def offers_shown(scene: dict | None) -> list[dict]:
    """The code-made offers carried by a committed scene's beats (the contract the narrator was handed)."""
    if not scene:
        return []
    beats = ((scene.get("meta") or {}).get("contract") or {}).get("beats") or []
    return [b["speech"]["offer"] for b in beats if ((b.get("speech") or {}).get("offer") or {}).get("id")]


# ---------- canon digest (differential oracle between narrators) ----------

def canon_rows(evs: list[dict], keep_text: bool = True) -> list[tuple]:
    """One comparable row per event: kind, participants, changes and payload, minus ids, clocks, summaries and recorded_at.
    Two runs with the same seed and inputs but different narrators must give equal rows (model output never writes canon)."""
    rows = []
    for e in evs:
        p = dict(e.get("payload") or {})
        if not keep_text:
            p.pop("text", None)
        rows.append((e["kind"], json.dumps(e.get("participants", []), sort_keys=True), json.dumps(e.get("changes", []), sort_keys=True),
                     json.dumps(p, sort_keys=True), e["_turn"]))
    return rows


def canon_digest(evs: list[dict], keep_text: bool = True) -> str:
    return hashlib.sha256(json.dumps(canon_rows(evs, keep_text)).encode()).hexdigest()


def first_divergence(a: list[dict], b: list[dict], keep_text: bool = True):
    ra, rb = canon_rows(a, keep_text), canon_rows(b, keep_text)
    for i, (x, y) in enumerate(zip(ra, rb)):
        if x != y:
            return i, x, y
    if len(ra) != len(rb):
        return min(len(ra), len(rb)), None, None
    return None


def inventory_keys(evs: list[dict]) -> set[str]:
    keys = set()
    for e in evs:
        if e["kind"] == "create_entity":
            keys |= set((e["payload"]["entity"].get("inventory") or {}))
        for ch in e.get("changes", []):
            if ch["path"].startswith("inventory."):
                keys.add(ch["path"].split(".", 1)[1])
    return keys


def change_path_roots(evs: list[dict]) -> set[str]:
    return {ch["path"].split(".", 1)[0] for e in evs for ch in e.get("changes", [])}


# ---------- shown text and amounts ----------

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]


def mentions_amount(text: str, q: int) -> bool:
    """The text names the sum q, in digits or as an English number word."""
    t = text.lower()
    if re.search(rf"(?<![\w.]){q}(?![\w])", t):
        return True
    return q < len(NUMBER_WORDS) and re.search(rf"\b{NUMBER_WORDS[q]}\b", t) is not None


def shown_texts(path) -> dict[int, str]:
    return {t: s["text"] for t, s in scenes(path).items()}


def check_pc_words(evs: list[dict], pc: str, said_by_turn: dict[int, str]) -> list[str]:
    """For every turn whose line carried spoken words, the log holds exactly one PC utterance with those words (case,
    quotes and punctuation folded). Returns the disagreements."""
    bad = []
    spoken = pc_utterances(evs, pc)
    for t, said in said_by_turn.items():
        got = spoken.get(t, [])
        if len(got) != 1:
            bad.append(f"turn {t}: {len(got)} PC utterances for {said!r}")
        elif norm(got[0]["text"]) != norm(said):
            bad.append(f"turn {t}: logged {got[0]['text']!r} for typed {said!r}")
    return bad
