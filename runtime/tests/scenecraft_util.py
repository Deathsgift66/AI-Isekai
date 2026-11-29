"""Shared helpers for the phase 50 (scene craft) tests and measurements: a scripted game, a seeded soak that plays the
life-soak's ordinary lines, a digest of the event log (to prove canon is untouched), and switches."""
import contextlib
import hashlib
import itertools
import json
import random
import time

from runtime import llm, narration as N, scenecraft as SC, turn
from runtime.tests.test_life_soak import line
from runtime.tests.test_p01_narration import BRIEF, NOW


def new_game(seed="sc", brief=None, provider=None):
    return turn.Game.create(":memory:", brief or BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@contextlib.contextmanager
def switches(**kw):
    """Set scenecraft pieces on or off for a block: switches(establishing=False). Restores on exit."""
    old = {k: SC.CFG[k]["enabled"] for k in kw}
    for k, v in kw.items():
        SC.CFG[k]["enabled"] = v
    try:
        yield
    finally:
        for k, v in old.items():
            SC.CFG[k]["enabled"] = v


@contextlib.contextmanager
def fast_clock():
    """Play faster than people (the life soak's own patch), restoring the real clock."""
    real = time.time
    time.time = lambda c=itertools.count(), r=real: r() + 30 * next(c)
    try:
        yield
    finally:
        time.time = real


def event_digest(g) -> str:
    """One hash of the whole event log: identical logs, identical canon."""
    h = hashlib.sha256()
    for e in g.store.events():
        h.update(json.dumps(e, sort_keys=True, default=str).encode())
    return h.hexdigest()


def soak(seed: str, n: int = 100, on_turn=None, **sw):
    """Play n ordinary turns (the life soak's lines) with the given switches; returns (game, [(line, result)])."""
    rng = random.Random(f"life:{seed}")
    out = []
    with fast_clock(), switches(**sw):
        g = new_game(seed)
        for i in range(n):
            ln = line(g, rng, i)
            r = g.play(ln)
            if r.kind == "confirm":
                r = g.play("yes")
            out.append((ln, r))
            if on_turn:
                on_turn(g, i, ln, r)
    return g, out


def scenes(g):
    """[(turn, text, meta)] of every committed scene, oldest first."""
    return [(s["turn"], s["text"], s["meta"]) for s in g.store.recent_scenes(10 ** 4)]
