"""The Pertinence Ledger, steps 1 and 2 (docs/working/PERTINENCE_LEDGER_2026-11-22.md): audit, then repair and strip.

For one narration request, a manifest of what must reach the narrator and what must never, built from the contract the
engine made (no model call, no extra database read), checked against the exact request text. Step 1 changes nothing: the
result rides on the request's metadata (`pertinence`) so tests and telemetry can count misses and leaks; later steps
repair and fall back. Step 2 (`repair`, P0-1 2026-11-23): a missing must fact is added as a context line built only from
the manifest's canon anchors, never from anything the engine did not establish; a line carrying a never fact is removed; if the
re-audit still fails, the caller does not call the model and tells the turn from the engine's own template.

Each entry names its class, so a finding says what kind of fact went missing or leaked."""
from __future__ import annotations

import ast
import re

PHYSICAL = {"attempt", "fight", "steal", "climb", "flee", "sneak", "move", "work", "craft", "search"}
WOUND_RE = re.compile(r"\b(?:hurt|wound\w*|injur\w*|bruis\w*|bleed\w*|limp\w*|ache\w*|aching|sore)\b", re.I)


def _lit(v, default):
    """The continuity dict holds some values as their repr (a snapshot for validation): read them back safely."""
    if isinstance(v, str):
        try:
            return ast.literal_eval(v)
        except (ValueError, SyntaxError):
            return default
    return v if v is not None else default


def manifest(c) -> dict:
    """{"must": [(class, anchor)], "never": [(class, pattern)]} for one contract. Anchors are literal words; never-patterns are
    word-bounded regexes."""
    cont = c.continuity or {}
    must, never = [], []
    said = (c.player_text or "").lower()
    for name in _lit(cont.get("held_names"), []):
        head = name.split()[-1].lower() if name else ""
        if head and head != "copper" and re.search(rf"\b{re.escape(head)}\b", said):
            must.append(("held_item", name))              # an item the player named and holds: the narrator must see it
    hurt = (_lit(cont.get("injury"), {}) or {}).get(cont.get("pc"), 0)
    if hurt and (c.intent_verb or "") in PHYSICAL:
        must.append(("wound", WOUND_RE.pattern))          # a hurt PC acting with their body: the hurt must be in view
    ids = _lit(cont.get("unmet_ids"), {})
    introduced = {b.get("speaker") for b in c.beats if (b.get("speech") or {}).get("act") == "introduce"}   # met this very turn
    for name in _lit(cont.get("unmet"), {}):
        if name and name[:1].isupper() and ids.get(name) not in introduced:
            never.append(("unmet_name", rf"\b{re.escape(name)}\b"))
    return {"must": must, "never": never}


def request_text(req, skip_player_input: bool = True) -> str:
    """The words a request carries (system blocks and messages). The player's own line is left out: what the player typed
    is not something the engine handed over."""
    parts = [getattr(b, "text", str(b)) for b in req.system] + [m.get("content", "") for m in req.messages]
    text = "\n".join(parts)
    return re.sub(r"<player_input>.*?</player_input>", " ", text, flags=re.S) if skip_player_input else text


def audit(c, req) -> dict:
    """{"must": n, "missing": [class], "leaks": [class]} for this request (step 1: measure, change nothing)."""
    m = manifest(c)
    text = request_text(req)
    missing = [cls for cls, anchor in m["must"]
               if not (re.search(anchor, text, re.I) if cls == "wound" else anchor.lower() in text.lower())]
    leaks = [cls for cls, pat in m["never"] if re.search(pat, text)]
    return {"must": len(m["must"]), "missing": missing, "leaks": leaks}


_MUST_LINE = {"held_item": "The player character is holding {anchor}.",
              "wound": "The player character is hurt and still carries the injury."}


def _strip(text: str, pats) -> tuple[str, int]:
    keep, cut = [], 0
    for line in text.split("\n"):
        if any(re.search(p, line) for p in pats):
            cut += 1
            continue
        keep.append(line)
    return "\n".join(keep), cut


def repair(c, req):
    """(request, audit) after step 2. The request is changed only by adding canon lines for missing must facts and removing
    lines that carry a never fact. The audit says what was repaired and whether it still fails (`ok`)."""
    from dataclasses import replace
    m = manifest(c)
    first = audit(c, req)
    added, stripped = [], 0
    if first["missing"]:
        lines = []
        for cls, anchor in m["must"]:
            if cls in first["missing"] and cls in _MUST_LINE:
                lines.append(_MUST_LINE[cls].format(anchor=anchor))
                added.append(cls)
        if lines:
            msgs = [dict(x) for x in req.messages]
            msgs[-1]["content"] = msgs[-1]["content"] + "\n<canon_facts>\n" + "\n".join(lines) + "\n</canon_facts>"
            req = replace(req, messages=msgs)
    if first["leaks"]:
        pats = [pat for cls, pat in m["never"] if cls in first["leaks"]]
        system = []
        for b in req.system:
            t, n = _strip(b.text, pats)
            stripped += n
            system.append(replace(b, text=t) if n else b)
        msgs = []
        for x in req.messages:
            t, n = _strip(x.get("content", ""), pats)
            stripped += n
            msgs.append({**x, "content": t})
        req = replace(req, system=system, messages=msgs)
    again = audit(c, req)
    out = {**again, "repaired": added, "stripped": stripped, "first_missing": first["missing"], "first_leaks": first["leaks"],
           "ok": not again["missing"] and not again["leaks"]}
    return req, out
