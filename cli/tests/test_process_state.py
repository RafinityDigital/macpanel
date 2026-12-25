"""A test must not leave traces in its process. Once, a test caused SIGTERM to be ignored, and the 38 tests after it failed because the processes they
started could not be stopped. It only shows when all tests run in one process, so parallel runs did not reveal it."""

import os
import signal

import pytest
from labcli import undo


@pytest.mark.parametrize("putaran", [1, 2])
def test_signals_and_folder_are_put_back_for_the_next_test(putaran, tmp_path):
    """The second round sees what the first round left behind."""
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL and signal.getsignal(signal.SIGHUP) is not signal.SIG_IGN
    assert "test_signals_and_folder" not in os.getcwd()
    undo.hold_signals()
    os.chdir(tmp_path)
