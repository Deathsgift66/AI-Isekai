"""Priority 1: the held-out who/what/when/where/why/how bank (runtime/tests/interp_heldout.py), scored apart from the
regression bank. Rule reader alone versus rule reader plus the model reader, with a ScriptedProvider stand-in answering
as a contract-following model would (interp_heldout.ORACLE). Not a 99% target: the bank is held out. The test pins that
the model path never makes a line worse than the rules alone, and the floors measured when it was added (2026-12-03:
rules alone 13 correct / 13 partial / 10 wrong of 36; with the stand-in 25 / 8 / 3). benchmarks/interp_model_eval.py
--bank heldout prints the same table for any provider."""
import socket

import pytest

from runtime import interpret as IP, llm
from runtime.tests import interp_heldout as H

RANK = {"wrong": 0, "partial": 1, "correct": 2}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)


@pytest.fixture(scope="module")
def results():
    out = []
    for c in H.CASES:
        sp = llm.ScriptedProvider(H.oracle_script())
        out.append((c, H.run(c), H.run(c, IP.AssistedReader(sp)), len(sp.calls)))
    return out


def test_the_bank_holds_the_owners_probe_and_every_w():
    assert sum(c.source == "probe" for c in H.CASES) == 21
    assert {c.w for c in H.CASES} == set(H.WS)
    assert len({c.line for c in H.CASES}) == len(H.CASES)
    assert all(c.line in H.ORACLE or any(k in c.line for k in H.ORACLE) for c in H.CASES)   # keyed by the line or its part


def test_the_model_path_never_makes_a_line_worse(results):
    worse = [(c.line, b["score"], m["score"]) for c, b, m, _ in results if RANK[m["score"]] < RANK[b["score"]]]
    assert not worse, worse


def test_the_measured_floors_hold(results):
    rule = [b["score"] for _, b, _, _ in results]
    model = [m["score"] for _, _, m, _ in results]
    assert rule.count("correct") <= 13 + 2                         # the rules alone (a rule fix may raise it; it is reported)
    assert model.count("correct") >= 25 and model.count("wrong") <= 3


def test_lines_without_structure_skip_the_model(results):
    """The coordination line and the plain questions have no marker the gate reads: no call."""
    skipped = {c.line for c, _, _, n in results if n == 0}
    assert "I pay Ald two copper and head out to the market" in skipped and "who runs the forge, Ald?" in skipped
