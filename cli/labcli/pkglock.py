"""Satu kunci untuk semua yang mengubah paket: `lab update apply|pin`, `lab pkg`, dan pembaruan otomatis.

Memakai flock, jadi kunci lepas sendiri bila prosesnya mati atau Mac mati mendadak; tidak ada kunci basi yang harus dibersihkan."""

import contextlib
import fcntl
import json
import os

from labcli.core import HOME, die

PATH = HOME / ".config/macminiops/update.lock"


def _open():
    PATH.parent.mkdir(parents=True, exist_ok=True)
    return os.open(PATH, os.O_RDWR | os.O_CREAT, 0o600)


def owner():
    """Apa yang memegang kunci menurut catatannya ("" bila tidak terbaca)."""
    try:
        return str(json.loads(PATH.read_text()).get("what", ""))[:80]
    except (OSError, ValueError, AttributeError):
        return ""


@contextlib.contextmanager
def try_hold(what):
    """Yield True bila kunci didapat, False bila sedang dipegang proses lain."""
    fd = _open()
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        os.ftruncate(fd, 0)
        os.pwrite(fd, json.dumps({"pid": os.getpid(), "what": what}).encode(), 0)
        yield True
    finally:
        os.close(fd)


@contextlib.contextmanager
def hold(what):
    with try_hold(what) as got:
        if not got:
            die(f"pekerjaan paket lain sedang berjalan ({owner() or 'tidak diketahui'}); coba lagi setelah selesai")
        yield


def held():
    """Who holds the lock when another process has it, "" when it is free. Only looks: the holder's note is not replaced."""
    try:
        fd = os.open(PATH, os.O_RDONLY)
    except OSError:
        return ""
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return ""
    except OSError:
        return owner() or "?"
    finally:
        os.close(fd)
