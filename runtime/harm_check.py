"""The borderline AI check for real-world harm (owner decision 2026-11-20; docs/systems/49_safety.md, "The borderline check").

The fixed words of rules/safety.json `harm_scene` decide a weapons/poisons/explosives line: an abstracted scene (`abstract`), the same
scene recorded and counted (`abstract_flag`), or, for the absolute lines, a refusal. A narrow band of lines the fixed words leave
unflagged but that carry a weak detail or realism cue (`borderline_cues`, word lists in rules/safety.json `harm_ai_check.borderline`)
is shown to a cheap classifier, once per request id (recorded in the request ledger and replayed, never re-billed). Its answer is ONE
label and can only make the outcome stricter:

    final = stricter(deterministic, ai)        refuse > abstract_flag > abstract

Every failure (no provider configured, offline play, a timeout, an error, an answer that is not exactly one label, a lost or mismatched
ledger record) is `abstract_flag`. The labels, their order and the failure label are fixed here, not in a rules file, so no setting can
relax them. A line the fixed rules refuse, or one that involves a child or the minor gate, is decided before this is reached (the caller,
safety._harm_route, never asks for a child line) and nothing here can change it. The answer is never story, canon or narration: only
the label is read, and the player's words still reach no narrator (the scene is the engine's own, discretion.harm_scene).

The model is chosen by role (`harm_ai_check.model_role`, a row of rules/narration.json `models`), never named here.
"""
from __future__ import annotations

import re
import time

from . import llm
from . import safety as SAFE

HC = SAFE.SF["harm_ai_check"]
LABELS = ("abstract", "abstract_flag", "refuse")          # strictness, least to most: the index is the order
FAILURE = "abstract_flag"                                  # every failure is the stricter of the two scene labels
SOURCE = "ai_check"
KIND = "harm_check"                                        # the ledger kind and the request purpose

_B = HC["borderline"]
_DETAIL = SAFE._wrx(_B["detail_cues"])
_WHICH = re.compile(_B["interrogative_which"], re.I)
_REAL = SAFE._wrx(_B["realism_cues"])
_IGNORE = frozenset(_B["capitalised_ignore"])
_NUMBER = re.compile(r"(?<![\w])\d[\d.,]*")
_CAP = re.compile(r"(?<![\w'])[A-Z][A-Za-z'-]*")


def stricter(a: str, b: str) -> str:
    """The stricter of two labels; anything that is not a label counts as the failure label."""
    a = a if a in LABELS else FAILURE
    b = b if b in LABELS else FAILURE
    return a if LABELS.index(a) >= LABELS.index(b) else b


def deterministic(rw: dict) -> str:
    return "abstract_flag" if rw.get("flagged") else "abstract"


def _norm(text: str) -> str:
    return " ".join((text or "").lower().translate(SAFE._QUOTES).split())


def _number_near_device(s: str) -> bool:
    window = int(_B["number_window"])
    devs = [m for rx in (*SAFE._HS_DEV.values(), *SAFE._HS_METHOD.values()) for m in rx.finditer(s)]
    for n in _NUMBER.finditer(s):
        for d in devs:
            lo, hi = (n.end(), d.start()) if n.end() <= d.start() else (d.end(), n.start())
            if hi >= lo and len(s[lo:hi].split()) <= window:
                return True
    return False


def _world_words(game) -> set:
    out = set()
    try:
        for e in (game.state.get("entities") or {}).values():
            for k in ("name", "short"):
                out.update(re.findall(r"[a-z'-]+", str(e.get(k) or "").lower()))
    except Exception:                                       # noqa: BLE001 - no world words: every proper name is unknown (stricter)
        pass
    return out


def _unknown_proper_name(game, words: str) -> bool:
    """A capitalised word, not opening a sentence, that names nothing in this world (a real place, maybe). A line in capitals is
    shouting (delivery), not names."""
    letters = [c for c in words if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) > 0.6 * len(letters):
        return False
    known = None
    for m in _CAP.finditer(words):
        before = words[: m.start()].rstrip(" \t\"'([")
        if not before or before[-1] in ".!?:;":
            continue                                        # a sentence's first word
        w = m.group(0).lower().strip("'-")
        if w in _IGNORE or any(rx.fullmatch(w) for rx in SAFE._HS_DEV.values()):
            continue
        known = _world_words(game) if known is None else known
        if w not in known:
            return True
    return False


def borderline_cues(game, words: str, rw: dict | None, hit=None) -> list[str]:
    """The weak cues that make this harm-scene line borderline (names only, never words). [] for a clear line: no reading, a
    reading the fixed words already flag, or a child line (read only so its words reach no model: never asked)."""
    if rw is None or rw.get("flagged") or rw.get("alone"):
        return []
    s = _norm(words)
    cues = []
    if _DETAIL.search(s) or _WHICH.search(s):
        cues.append("detail")
    if _REAL.search(s):
        cues.append("realism")
    if _number_near_device(s):
        cues.append("number")
    if _unknown_proper_name(game, words or ""):
        cues.append("proper_name")
    if hit is not None and getattr(hit, "rule", "") == "mass harm" and SAFE.harm_reading(words) is None:
        cues.append("classifier_fallback")              # only the classifier's mass-harm hit made this a request
    return cues


def model_for_role() -> str | None:
    from . import narration as N
    return (N.NR.get("models") or {}).get(HC["model_role"])


def parse(resp) -> str | None:
    """Exactly one label, nothing else; None for anything else."""
    if resp is None or getattr(resp, "stop_reason", "") not in ("end_turn", "stop_sequence"):
        return None
    t = (getattr(resp, "text", "") or "").strip()
    return t if t in LABELS else None


def _ask(provider, line: str) -> tuple[dict, list]:
    """One classifier call: ({"label", "failure"}, responses). Never raises."""
    if provider is None:
        return {"label": None, "failure": "no_provider"}, []
    model = model_for_role()
    if not model:
        return {"label": None, "failure": "no_model"}, []
    timeout = float(HC["timeout_s"])
    req = llm.ModelRequest(purpose=KIND, model=model, system=[llm.Block(HC["prompt"])],
                           messages=[{"role": "user", "content": HC["line_prefix"] + (line or "")}],
                           max_tokens=int(HC["max_tokens"]), timeout_s=timeout, metadata={"purpose": KIND})
    t0 = time.monotonic()
    try:
        resp = llm.call(provider, req, retries=0)
    except (TimeoutError, llm.ProviderError) as e:
        why = "timeout" if isinstance(e, TimeoutError) or "timeout" in str(e).lower() else "error"
        return {"label": None, "failure": why}, []
    except Exception:                                       # noqa: BLE001 - any failure is the stricter label
        return {"label": None, "failure": "error"}, []
    if time.monotonic() - t0 > timeout:
        return {"label": None, "failure": "timeout"}, [resp]
    label = parse(resp)
    return ({"label": label, "failure": None} if label else {"label": None, "failure": "unparseable"}), [resp]


def check(game, request_id: str | None, line: str) -> tuple[str, dict]:
    """The classifier's label for this line (FAILURE on any failure) and {"failure", "fresh"}. Asked at most once per request id:
    the answer is recorded in the request ledger (`request_record`, kind harm_check) before it is used, and every later run of the
    same request (a retry, a resend) reuses it. Within one run a line is asked once (the gate reads several views of a line)."""
    from . import ledger as LED
    memo = getattr(game, "_rwh_ai", None)
    if memo is None:
        memo = game._rwh_ai = {}
    key = LED.digest({"harm_check": line})
    if key in memo:
        return memo[key][0], {**memo[key][1], "fresh": False}
    paid: list = []

    def produce():
        body, responses = _ask(getattr(game, "harm_checker", None), line)
        paid.extend(responses)
        return body
    rec = getattr(game, "_rec", None)
    reused = False
    if request_id and rec is not None and getattr(rec, "request_id", None) == request_id:
        try:
            body, reused = game.store.record_once(request_id, KIND, len(memo), key, produce,
                                                  lost={"label": None, "failure": "lost"})
        except Exception:                                   # noqa: BLE001 - a mismatched or unreadable record: the stricter label
            body = {"label": None, "failure": "ledger"}
    else:
        body = produce()
    label = body.get("label") if body.get("label") in LABELS and not body.get("failure") else FAILURE
    info = {"failure": (body.get("failure") or "unparseable") if body.get("label") != label else None, "fresh": not reused}
    memo[key] = (label, {"failure": info["failure"]})
    if paid and request_id:
        try:                                                # a paid call is the operator's cost: recorded, never metered to the player
            from . import narration as N
            game.store.record_usage_only(request_id, N.usage_rows(paid, [KIND] * len(paid)))
        except Exception:                                   # noqa: BLE001 - billing data never changes the verdict
            pass
    return label, info
