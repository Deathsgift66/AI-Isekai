"""The request ledger's recorded readings (plan step 4, H1-4a; invariant I20): ONE recorded interpretation per request id.

The reader (a model `interpret.Provider`) and the referee model are the only nondeterministic inputs of a turn. Each is
invoked at most once per request id: its raw output is written to the operational ledger (`request_record`, never world
state) before anything is staged, and every later run of the same id (a resend after a failed narration, the `_healed`
retry, a resend after a head Conflict) reuses it and re-runs only deterministic code: grounding, staging, authorisation.
Nothing here writes canon.

Counting: `Store.invocations(request_id)` counts how often the external reader and the referee model were actually
invoked. The rule provider (`interpret.RuleProvider`, the default) is deterministic code, not an external reader: it is
not counted and not replayed, but its grounded reading is digested (`grounded`) so a retry whose reading no longer grounds
against the new head ends in a stable no-world-change outcome instead of a silently different deed.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import typing

from . import contracts as C
from . import project


class RecordMismatch(Exception):
    """A recorded reading exists for this slot of this request id, but the run now asks for a different input."""


class Indeterminate(Exception):
    """A slot was invoked but its result never recorded, and the caller named no stable failure to record in its place."""


LOST = "the reading of an earlier attempt of this request was lost"


def text_bytes(text: str) -> bytes:
    """The one canonical byte encoding of arbitrary Python text for every ledger hash. Text that is valid Unicode encodes as
    plain UTF-8 (so every hash of ordinary text is what it always was). Text holding a lone surrogate, which UTF-8 refuses,
    encodes as 0xFF (a byte no UTF-8 text starts with) followed by one fixed-width UTF-32 unit per code point: total over any
    str, injective (a spelled surrogate pair is not the character it would combine to), and never equal to a plain encoding."""
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        return b"\xff" + text.encode("utf-32-le", "surrogatepass")


def digest(obj) -> str:
    return hashlib.sha256(text_bytes(project.canonical_json(obj))).hexdigest()


# ---------- Interpretation <-> JSON (exact round trip of what a provider returned) ----------

def _dump(x):
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        d = {f.name: _dump(getattr(x, f.name)) for f in dataclasses.fields(x)}
        if type(x) is not C.Interpretation and getattr(C, type(x).__name__, None) is type(x):
            d["__dc__"] = type(x).__name__
        return d
    if isinstance(x, (list, tuple)):
        return [_dump(i) for i in x]
    if isinstance(x, dict):
        return {str(k): _dump(v) for k, v in x.items()}
    return x


def _load(tp, v):
    if v is None:
        return None
    if isinstance(v, dict) and "__dc__" in v:
        cls = getattr(C, v["__dc__"])
        return _load(cls, {k: x for k, x in v.items() if k != "__dc__"})
    origin = typing.get_origin(tp)
    if origin in (typing.Union, getattr(__import__("types"), "UnionType", None)):
        inner = [a for a in typing.get_args(tp) if a is not type(None)]
        return _load(inner[0], v) if len(inner) == 1 else v
    if origin is list:
        (inner,) = typing.get_args(tp) or (typing.Any,)
        return [_load(inner, i) for i in v]
    if dataclasses.is_dataclass(tp) and isinstance(v, dict):
        hints = typing.get_type_hints(tp)
        return tp(**{f.name: _load(hints.get(f.name, typing.Any), v[f.name]) for f in dataclasses.fields(tp) if f.name in v})
    return v


def interpretation_to_json(it: C.Interpretation) -> dict:
    return _dump(it)


def interpretation_from_json(d: dict) -> C.Interpretation:
    return _load(C.Interpretation, d)


def grounded(it: C.Interpretation) -> str:
    """What the engine would act on, as a digest: the authorised deeds, an accepted offer, the PC's words and the question
    the reading raises. Notes and confidences are commentary and not part of it."""
    return digest({"authorised": [[a.verb, a.args, a.basis] for a in it.authorised], "accepts": it.accepts, "said": it.said,
                   "implied": [[a.verb, a.args] for a in it.implied],
                   "clarify": [it.clarification.needed, it.clarification.reason, it.clarification.options]})


class Recorder:
    """The ledger's view of one run of one request id. `store` writes are their own transactions (operational ledger)."""

    def __init__(self, store, request_id: str, fingerprint: str = ""):
        self.store, self.request_id, self.fingerprint = store, request_id, fingerprint
        self.ordinals = {"interpreter": 0, "referee": 0}
        self.paid: list = []                             # the model reader's responses this run paid for (billed by the turn)

    def _slot(self, kind: str) -> int:
        n = self.ordinals[kind]
        self.ordinals[kind] += 1
        return n

    # --- the reader ---
    def wrap_interpreter(self, provider):
        """The provider as the interpreter sees it: its `interpret` is recorded once, per call slot, and replayed after."""
        if provider is None:
            return None
        return RecordingInterpreter(provider, self)

    # --- the referee model ---
    def referee(self, text: str, produce):
        """`produce()` -> (proposal | None, responses). Recorded once; a replay returns the proposal and no responses (the
        paid calls of the first run were billed with that run)."""
        slot, key = self._slot("referee"), digest(text)
        body, reused = self.store.record_once(self.request_id, "referee", slot, key, lambda: _referee_enc(produce),
                                              lost={"proposal": None, "responses": []})   # as a failed call: the fallback proposal
        return body["proposal"], ([] if reused else body["responses"])

    # --- grounding digest ---
    def check_grounding(self, it: C.Interpretation) -> bool:
        """True when this reading grounds as the first run's did (or this is the first run). The first run's digest is
        recorded in the same ledger; a later run whose digest differs no longer grounds."""
        g = grounded(it)
        slot = self._slot_grounded()
        body, reused = self.store.record_once(self.request_id, "grounded", slot, "", lambda: {"digest": g}, count=False)
        return (not reused) or body["digest"] == g

    def _slot_grounded(self) -> int:
        n = getattr(self, "_g", 0)
        self._g = n + 1
        return n


def _referee_enc(produce) -> dict:
    prop, responses = produce()
    return {"proposal": prop, "responses": responses}


class RecordingInterpreter:
    """Wraps a model interpreter. Same `name`, same `interpret` signature; recorded raw output is replayed verbatim, an
    unavailable provider is recorded too (a second call would not be one reading)."""

    def __init__(self, inner, recorder: Recorder):
        self.inner, self.recorder = inner, recorder
        self.name = getattr(inner, "name", "provider")
        self.assist = bool(getattr(inner, "assist", False))   # the gated model reader (interpret.AssistedReader)

    def propose(self, text, payload):
        """The gated model reader's proposal, recorded once per call slot and replayed after (I20). What is recorded is the
        PARSED proposal or the error (never the raw text, so a replay never re-runs the parser or the JSON repairer). The
        responses the first run paid for go to `recorder.paid` (billed with the turn); a replay pays and bills nothing."""
        slot, key = self.recorder._slot("interpreter"), digest(text)
        paid: list = []

        def produce():
            body = dict(self.inner.propose(text, payload))
            paid.extend(body.pop("responses", []) or [])
            return body
        body, reused = self.recorder.store.record_once(self.recorder.request_id, "interpreter", slot, key, produce,
                                                       lost={"proposal": None, "error": LOST, "repaired": False})
        if not reused:
            self.recorder.paid.extend(paid)
        return body

    def interpret(self, text, cands, scope=None):
        from .interpret import ProviderUnavailable
        slot, key = self.recorder._slot("interpreter"), digest(text)

        def produce():
            try:
                return {"reading": interpretation_to_json(self.inner.interpret(text, cands, scope))}
            except ProviderUnavailable as e:
                return {"unavailable": str(e)[:200]}
        body, _ = self.recorder.store.record_once(self.recorder.request_id, "interpreter", slot, key, produce,
                                                  lost={"unavailable": LOST})   # as an unavailable reader: the rule reading
        if "unavailable" in body:
            from .interpret import ProviderUnavailable as PU
            raise PU(body["unavailable"])
        return interpretation_from_json(body["reading"])


def json_default(o):
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return dataclasses.asdict(o)
    raise TypeError(type(o).__name__)


def dumps(body) -> str:
    return json.dumps(body, default=json_default, sort_keys=True)
