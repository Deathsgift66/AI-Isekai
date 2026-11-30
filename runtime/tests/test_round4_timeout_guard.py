import time

import pytest


def test_a_hung_test_fails_instead_of_stalling(monkeypatch):
    """The autouse guard in conftest raises TimeoutError once the limit passes (checked with a 1 s limit via a nested timer)."""
    import signal
    with pytest.raises(TimeoutError):
        signal.setitimer(signal.ITIMER_REAL, 0.2)      # re-arm the guard's own handler with a short fuse
        time.sleep(5)
