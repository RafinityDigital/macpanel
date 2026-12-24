"""Semua atau tidak sama sekali: pembersihan pekerjaan setengah jadi untuk galat apa pun, Ctrl+C, dan proses yang dihentikan (SIGTERM, SIGHUP)."""

import contextlib
import signal
import sys


@contextlib.contextmanager
def stoppable():
    """Di dalam blok ini SIGTERM dan SIGHUP menjadi SystemExit, jadi `except BaseException`/`finally` pemanggil sempat membereskan. SIGKILL tidak bisa."""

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
    """Panggil di awal pembersihan: sinyal kedua tidak boleh memotongnya. stoppable() mengembalikan penangan semula."""
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, signal.SIG_IGN)


@contextlib.contextmanager
def on_failure(undo, note):
    """Jalankan `undo` lalu cetak `note` bila blok ini berhenti sebelum selesai."""
    with stoppable():
        try:
            yield
        except BaseException as e:
            hold_signals()
            undo()
            with contextlib.suppress(OSError):  # keluaran bisa sudah putus (panel mati)
                print(note, flush=True)
                if not isinstance(e, (SystemExit, KeyboardInterrupt)):
                    print(f"lab: berhenti karena galat tak terduga: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            if isinstance(e, SystemExit):
                raise
            raise SystemExit(130 if isinstance(e, KeyboardInterrupt) else 1) from e
