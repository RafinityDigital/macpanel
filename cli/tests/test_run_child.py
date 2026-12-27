"""core.run_child when we are told to stop: the child is always waited for, or the cleanup of the caller runs while the child is still writing."""

import os
import signal
import subprocess

import pytest
from labcli import core, undo


@pytest.fixture
def ctrl_c():
    """A pytest that runs in the background ignores SIGINT; here it raises KeyboardInterrupt, as in Terminal and in the panel."""
    old = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, old)


def stop_while_starting(monkeypatch, sig):
    """The signal arrives when the child already runs and the caller does not have the Popen object yet."""

    class Popen(subprocess.Popen):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            os.kill(os.getpid(), sig)

    monkeypatch.setattr(core.subprocess, "Popen", Popen)


@pytest.mark.parametrize(("sig", "stops"), [(signal.SIGINT, KeyboardInterrupt), (signal.SIGTERM, SystemExit), (signal.SIGHUP, SystemExit)], ids=["INT", "TERM", "HUP"])
def test_a_stop_while_the_child_is_being_started_still_waits_for_it(tmp_path, monkeypatch, ctrl_c, sig, stops):
    stop_while_starting(monkeypatch, sig)
    with undo.stoppable():
        before = [signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)]
        with pytest.raises(stops):
            core.run_child(["/bin/sh", "-c", "sleep 0.5; echo x > made"], cwd=tmp_path)
        assert (tmp_path / "made").exists(), "run_child returned while the child was still at work"
        assert [signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)] == before
