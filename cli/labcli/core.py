"""Shared foundation: paths, environment, die/sh/stream/lab, site validators. Does not import domain modules."""

import contextlib
import functools
import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import NoReturn

HOME = Path.home()


ROOT = Path(os.environ.get("MACPANEL_HOME") or (HOME / "MacPanel"))


OPS = ROOT / "server"


def tld():
    """The local domain suffix in effect (file server/tld; default 'lab'). During a migration the old name is included through active_tlds()."""
    try:
        v = (OPS / "tld").read_text().strip().lower()
    except OSError:
        return "lab"
    return v if re.fullmatch(r"[a-z]([a-z0-9-]{0,18}[a-z0-9])?(\.[a-z]([a-z0-9-]{0,18}[a-z0-9])?){0,2}", v) else "lab"


def active_tlds():
    """The suffixes that are served now: the main one and (during a migration) the old one (server/tld-old)."""
    out = [tld()]
    try:
        old = (OPS / "tld-old").read_text().strip().lower()
    except OSError:
        return out
    return out + [old] if old and old != out[0] and re.fullmatch(r"[a-z][a-z0-9.-]{0,39}", old) else out


BREW = "/opt/homebrew/bin/brew"


MISE = "/opt/homebrew/bin/mise"


# Numbers from ps, sysctl and top are read as text, while a German, French or Brazilian locale writes "0,3". Applies to all child processes, also those started
# without ENV. LC_ALL overrides all other LC_*, so its value is moved to LANG and the LC_* that it used to override are dropped.
if os.environ.get("LC_ALL"):
    os.environ["LANG"] = os.environ["LC_ALL"]
    for _k in [k for k in os.environ if k.startswith("LC_")]:
        del os.environ[_k]
os.environ["LC_NUMERIC"] = "C"


ENV = dict(os.environ, PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_CURL_RETRIES="5")


PHP_BASE = ["8.2", "8.3", "8.4", "8.5"]
PHP_MIN = (8, 2)
BREW_OPT = "/opt/homebrew/opt"


def php_series_at(path):
    """Series (major.minor) of a Homebrew keg, e.g. /opt/homebrew/opt/php -> .../Cellar/php/8.6.0 -> '8.6'. None when it is not readable."""
    try:
        name = os.path.realpath(path).rstrip("/").split("/")[-1]
    except OSError:
        return None
    m = re.match(r"^(\d+)\.(\d+)", name)
    return f"{m.group(1)}.{m.group(2)}" if m else None


def latest_php_series(opt=BREW_OPT):
    """The series that the formula `php` holds now (the newest). This formula moves to another series when a new PHP is released."""
    return php_series_at(f"{opt}/php")


def phps(opt=BREW_OPT):
    """All known PHP series: the base list, every installed php@X.Y, and the series of the formula `php`. Sorted by number, 8.2 at the lowest."""
    found = set(PHP_BASE)
    try:
        for n in os.listdir(opt):
            m = re.fullmatch(r"php@(\d+\.\d+)", n)
            if m:
                found.add(m.group(1))
    except OSError:
        pass
    cur = latest_php_series(opt)
    if cur:
        found.add(cur)
    key = lambda v: tuple(int(x) for x in v.split("."))  # noqa: E731
    return sorted((v for v in found if key(v) >= PHP_MIN), key=key)


PHPS = phps()


SITES = OPS / "nginx/sites"


PROTECTED = {"home", "nginx", "db", "kuma", "stats", "hello", "panel"}


def formula(v, opt=BREW_OPT):
    """Name of the Homebrew formula for series v. `php@v` when it exists (installed, or Homebrew has split the series off); `php` only for the newest one."""
    # Homebrew makes an alias php@X.Y -> formula php for the newest series; that is not a real versioned formula.
    try:
        real = os.path.realpath(f"{opt}/php@{v}").split("/")
    except OSError:
        real = []
    if len(real) >= 2 and real[-2] == f"php@{v}":
        return f"php@{v}"
    return "php" if v == latest_php_series(opt) else f"php@{v}"


def du_kb(path, timeout=40):
    try:
        r = subprocess.run(["/usr/bin/du", "-sk", str(path)], capture_output=True, text=True, timeout=timeout)
        return int(r.stdout.split()[0]) if r.stdout.strip() else None
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return None


APPS_DIR = ROOT / "wwwroot"


LABBIN = str(OPS / "scripts/macpanel")
OLDBIN = str(OPS / "scripts/lab")  # the name before 1.10.0. The file stays: older versions call it while they update themselves (oldname.called_by_us)


def link_command():
    """The code can be newer than the links next to it: for a moment during an update from 1.9.x, and after a `git pull` without install.sh. What is started
    from here would then not find its own command."""
    if not os.path.lexists(LABBIN) and os.path.exists(OLDBIN):
        with contextlib.suppress(OSError):  # somebody else made it just now, or the folder cannot be written
            os.symlink(os.readlink(OLDBIN) if os.path.islink(OLDBIN) else "lab", LABBIN)


CHILD_GRACE = 15  # seconds; shorter than StopGrace in internal/core/runner.go, after which the panel ends the whole group


class _HeldSignals:
    """Keeps a signal that would raise in Python until release(), which puts the handlers back and then lets it raise."""

    def __init__(self):
        self.old, self.got = {}, []
        if threading.current_thread() is not threading.main_thread():  # Python handles signals in the main thread only
            return
        for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            h = signal.getsignal(s)
            if callable(h):  # SIG_DFL and SIG_IGN stay: nothing raises there, and the child inherits an ignored signal
                self.old[s] = h
                signal.signal(s, lambda num, frame: self.got.append((num, frame)))

    def release(self):
        old, self.old = self.old, {}
        for s, h in old.items():
            signal.signal(s, h)
        for num, frame in self.got:
            old[num](num, frame)


def run_child(cmd, inp=None, timeout=None, **kw):
    """subprocess.run, except when we are told to stop (Ctrl+C, a job that ran out of time). The child got the same signal and may be undoing
    its own work, so it gets time to finish. subprocess.run would SIGKILL it at once and leave half a site behind."""
    held = _HeldSignals()  # a stop while the child is being started would leave a child that nobody waits for
    try:
        p = subprocess.Popen(cmd, **kw)
    except BaseException:
        held.release()
        raise
    with p:
        try:
            held.release()
            out, err = p.communicate(inp, timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            raise
        except BaseException:
            try:
                p.communicate(timeout=CHILD_GRACE)
            except subprocess.TimeoutExpired:
                p.kill()
            raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def lab(*args, inp=None, timeout=900):
    pipe = subprocess.PIPE
    return run_child([LABBIN, *args], inp, timeout, env=ENV, text=True, stdin=None if inp is None else pipe, stdout=pipe, stderr=pipe)


def need(r, what):
    if r.returncode:
        die(f"{what} gagal: " + ((r.stderr or r.stdout).strip()[-300:] or "tanpa pesan"))
    return r.stdout


def site_exists(n):
    return (OPS / "nginx/sites" / f"{n}.conf").exists() or (OPS / "nginx/sites" / f"{n}.conf.disabled").exists()


UID = os.getuid()


def tail_file(path, n, limit=1 << 20):
    """The last n lines of a log as text. Only its tail is read (at most `limit` bytes): a log that has grown to gigabytes must not be loaded into memory
    just to show 60 lines."""
    with open(path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        fh.seek(max(0, size - limit))
        lines = fh.read().decode(errors="replace").splitlines()
    if size > limit and len(lines) > 1:
        lines = lines[1:]  # piece of a line at the start of the window
    return "\n".join(lines[-max(1, n) :])


def called(argv0):
    """The name for help and error texts: `lab` when a part of an older version still calls it by that name. Every panel knows its own name in front of a refusal
    (internal/core/cliname.go)."""
    return "lab" if os.path.basename(argv0) == "lab" else "macpanel"


PROG = called(sys.argv[0])


@functools.cache
def lang():
    """Language of the commands that have both: MACPANEL_LANG, or else the first language of macOS."""
    v = os.environ.get("MACPANEL_LANG")
    if v in ("id", "en"):
        return v
    try:
        first = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return "en"
    return "id" if re.match(r'\(\s*"?id\b', first) else "en"


def both(id_, en):
    return id_ if lang() == "id" else en


def die(m, code=1) -> NoReturn:
    print(f"{PROG}:", m, file=sys.stderr)
    sys.exit(code)


def sh(cmd, check=False, **kw):
    """Run a command (a list, no shell). Returns a CompletedProcess; check=True ends the program when it fails."""
    env = kw.pop("env", ENV)
    capture = kw.pop("capture", True)
    r = subprocess.run(cmd, env=env, text=True, capture_output=capture, **kw)
    if check and r.returncode:
        die(f"{' '.join(cmd[:3])} gagal: {(r.stderr or r.stdout).strip()[-300:]}")
    return r


def stream(cmd, cwd=None, env=None, stdin=None):
    """Run a command with its output going straight to the terminal; returns the exit code."""
    sys.stdout.flush()  # in a job of the panel stdout is a pipe: without this, text printed here appears AFTER the output of the command
    return run_child(cmd, env=env or ENV, cwd=cwd, stdin=stdin).returncode
