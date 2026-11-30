"""Phase 47: a life among many peoples. The life-soak player (test_life_soak) plays three seeds for a hundred turns each in
a mixed-peoples town as a non-human PC (a dwarf, a vampire, a werewolf): no crash, every canon invariant, replay equality."""
import copy
import itertools
import time

import pytest

from runtime import peoples as PEOP
from runtime.tests import test_life_soak as LS
from runtime.tests.test_peoples_npcs import MIXED


@pytest.mark.parametrize("seed,species", [("alpha", "dwarf"), ("beta", "vampire"), ("gamma", "werewolf")])
def test_a_hundred_turns_among_many_peoples_breaks_nothing(monkeypatch, seed, species):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    brief = copy.deepcopy(MIXED)
    brief["protagonist"].update(species=species)
    monkeypatch.setattr(LS, "BRIEF", brief)
    kinds, issues, _clock = LS.run(seed, 100)
    hard = [x for x in issues if x[0] in LS.HARD]
    assert not hard, hard[:5]
    assert kinds["turn"] >= 80, dict(kinds)
