"""Repair of a model's JSON object that strict parsing refused (a code fence, a trailing comma, single quotes, an unquoted
key, a comment, Python's True/False). Used only after `json.loads` has failed, and only on an answer that is whole:

- longer than `MAX_LEN` characters: refused (the repairer slows sharply on long junk);
- cut off by the token limit, or ending inside an open string, object or array: refused, because a repaired fragment can
  pass a schema with a field silently lost (`{"type": "pc_hurt", "am` -> `{"type": "pc_hurt"}`);
- mismatched brackets: refused (also the repairer's slow case).

What is repaired is the first balanced `{...}` in the text; the result must be a dict, and the caller still validates it
against its own schema. Callers record the parsed result, never the raw text (ledger: referee proposals and interpreter
readings), so a replay never re-runs the repairer and a newer json-repair cannot change history."""
from __future__ import annotations

MAX_LEN = 8000
_CLOSE = {"{": "}", "[": "]"}


def _balanced_object(text: str) -> str | None:
    """The first `{...}` span whose brackets close in order outside double-quoted strings, or None."""
    start = text.find("{")
    if start < 0:
        return None
    stack: list[str] = []
    in_str = esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in _CLOSE:
            stack.append(_CLOSE[c])
        elif c in "}]":
            if not stack or stack.pop() != c:
                return None
            if not stack:
                return text[start:i + 1]
    return None                                          # ended inside a string or an open bracket: cut off


def repair_object(text: str, stop_reason: str | None = None) -> dict | None:
    """The repaired object, or None when the text is not safe to repair (see the module notes)."""
    if not isinstance(text, str) or len(text) > MAX_LEN or stop_reason == "max_tokens":
        return None
    span = _balanced_object(text)
    if span is None:
        return None
    try:
        import json_repair
        obj = json_repair.loads(span)
    except Exception:                                    # noqa: BLE001 - not installed, too deep, or a repairer fault: unrepaired
        return None
    return obj if isinstance(obj, dict) and obj else None
