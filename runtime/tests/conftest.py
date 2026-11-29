import pytest

from runtime import index as I, project
from runtime.tests.fixtures import stream


@pytest.fixture(scope="session")
def stream500():
    """Seeded campaign plus 500 synthetic events: (res, events, final_state)."""
    res = stream.campaign("s500")
    events, final = stream.extend(res, 500, "s500")
    return res, events, final


@pytest.fixture(scope="session")
def indexed(stream500):
    res, events, final = stream500
    db = I.open_db()
    I.rebuild(db, final, events, res["claims"])
    return db


@pytest.fixture(autouse=True)
def _no_risk_confirmation(request, monkeypatch):
    """Suites written before phase 21 play risky actions directly; phase 21 tests the confirmation gate."""
    if "p21" not in request.node.module.__name__:
        from runtime import turn
        monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)


@pytest.fixture(autouse=True, scope="module")
def _no_road_encounters(request):
    """Suites written before road encounters (2026-11-22) travel between towns to test other things; a surprise scene drawn on
    their road would stop them short of where they test. test_e5_encounters tests the road itself. Module-scoped, so a module- or
    session-scoped game built before any test function (test_voy_longrun's adversary pair) is held to the same rule as its tests."""
    if "test_e5_encounters" in request.module.__name__:
        yield
        return
    from runtime import encounters
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(encounters.EN, "chance", {k: 0.0 for k in encounters.EN["chance"]})
        yield


from runtime import security as _SEC
_REAL_RATE_OK = _SEC.rate_ok                               # the limiter as shipped, before any test touches it


@pytest.fixture(autouse=True)
def _no_rate_limit(request, monkeypatch):
    """Tests play far faster than people; phase 30 tests the limit itself. Every test starts with the real limiter:
    a few harnesses (safety_e2e_lib._world, a module fixture in test_narration_claims) replace `security.rate_ok`
    outright, and without this the replacement leaked into every later test in the process (test_rate_limit then saw
    four turns allowed in a minute)."""
    monkeypatch.setattr(_SEC, "rate_ok", _REAL_RATE_OK)
    if "p30" not in request.node.module.__name__:
        monkeypatch.setitem(_SEC.SR, "turns_per_minute", 10 ** 9)


@pytest.fixture(autouse=True)
def _per_test_timeout(request):
    """A hung test fails after ISEKAI_TEST_TIMEOUT seconds (default 120) instead of stalling the suite; no plugin needed."""
    import os, signal, threading
    limit = float(os.environ.get("ISEKAI_TEST_TIMEOUT", "120"))
    if limit <= 0 or not hasattr(signal, "SIGALRM") or threading.current_thread() is not threading.main_thread():
        yield
        return

    def boom(signum, frame):
        raise TimeoutError(f"{request.node.nodeid} exceeded {limit:g}s (set ISEKAI_TEST_TIMEOUT to change)")
    old = signal.signal(signal.SIGALRM, boom)
    signal.setitimer(signal.ITIMER_REAL, limit)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


import os as _os
from runtime import store as _ST

_ST.UNGUARDED_COMMIT_OK = True      # TEST-ONLY switch (store.UNGUARDED_COMMIT_OK, plan step 6): set for the whole session, module-scoped fixtures included
if _os.environ.get("ISEKAI_UNGUARDED_LOG"):
    _real_commit = _ST.Store.commit_turn

    def _watching(self, *a, **k):
        if self.commit_guard is None or k.get("approval") is None:
            with open(_os.environ["ISEKAI_UNGUARDED_LOG"], "a") as f:
                f.write(_os.environ.get("PYTEST_CURRENT_TEST", "?").split("::")[0] + "\n")
        return _real_commit(self, *a, **k)
    _ST.Store.commit_turn = _watching


@pytest.fixture(autouse=True)
def _bare_store_commits(request, monkeypatch):
    """In production a commit with no guard installed or no final approval is refused. Suites that write to a bare `Store`
    (fixtures, the store's own tests) opt out through the one switch above; a test marked `strict_commit` keeps the production
    rule. ISEKAI_UNGUARDED_LOG=<file> lists the test files whose commits really relied on the switch."""
    if request.node.get_closest_marker("strict_commit"):
        monkeypatch.setattr(_ST, "UNGUARDED_COMMIT_OK", False)
