"""All or nothing: cleans up half-finished work on any error, on Ctrl+C, and when the process is stopped (SIGTERM, SIGHUP)."""

import contextlib
import signal
import sys

from labcli.core import PROG


@contextlib.contextmanager
def stoppable():
    """Inside this block SIGTERM and SIGHUP become SystemExit, so the `except BaseException`/`finally` of the caller gets to clean up. Not with SIGKILL."""

    def stop(num, _frame):
        raise SystemExit(128 + num)

    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP)}
    old[signal.SIGINT] = signal.getsignal(signal.SIGINT)
    try:
        yield
    finally:
        for s, h in old.items():
            signal.signal(s, h)


def hold_signals():
    """Call this at the start of the cleanup: a second signal must not cut it short. stoppable() puts the original handlers back."""
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, signal.SIG_IGN)


@contextlib.contextmanager
def uninterrupted():
    """Like hold_signals(), for a cleanup after which the work goes on: afterwards the handlers of before are back."""
    old = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    try:
        yield
    finally:
        for s, h in old.items():
            signal.signal(s, h if h is not None else signal.SIG_DFL)


@contextlib.contextmanager
def on_failure(undo, note=""):
    """Run `undo`, then print `note`, when this block stops before it is finished. Without a note, `undo` tells how it went."""
    with stoppable():
        try:
            yield
        except BaseException as e:
            hold_signals()
            undo()
            with contextlib.suppress(OSError):  # the output may already be gone (the panel is down)
                if note:
                    print(note, flush=True)
                if not isinstance(e, (SystemExit, KeyboardInterrupt)):
                    print(f"{PROG}: berhenti karena galat tak terduga: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            if isinstance(e, SystemExit):
                raise
            raise SystemExit(130 if isinstance(e, KeyboardInterrupt) else 1) from e
