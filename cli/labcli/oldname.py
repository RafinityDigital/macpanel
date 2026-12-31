"""From `lab` to `macpanel` on a Mac that had MacPanel before 1.10.0. Since 1.13.0 `lab` runs nothing for a person or for a task of theirs.

- called_by_us(): the exception. Versions before 1.10.0 call server/scripts/lab while they are replaced, with the code of the new version already in place.
- agents(): the LaunchAgents that MacPanel wrote itself. Only the name of the program changes; whatever else is in the file stays. One at a time: written,
  loaded again, and looked at. One that does not run gets its old file back, which works too, because of called_by_us().
- lines(): where a worker or cron job of the user calls `lab`. Those are never changed here, only shown: they fail now.

Not touched: the tunnels of temporary public addresses (public.py). Loading one again would give the site another address, and each start writes a new file."""

import contextlib
import os
import plistlib
import re
import subprocess
from pathlib import Path

from labcli import launchd, publicdomain, publictunnel, regproxy, undo
from labcli.core import LABBIN, OLDBIN, OPS, UID

OURS = "com.macminiops."
LINK = "/opt/homebrew/bin/lab"
STEP = 0.5  # seconds between two looks at launchd
IDLE_TRIES, RUN_TRIES, UP_TRIES = 120, 180, 90
GONE_TRIES = 100  # times 0.25: launchd ends a job that does not stop by itself after 20 seconds
STEADY = 6  # looks in a row at which a service that must stay up is running


def is_ours(path):
    """Homebrew has a `lab` of GitLab: only a file that leads to our own program counts."""
    return os.path.basename(path) == "lab" and os.path.exists(OLDBIN) and os.path.realpath(path) == os.path.realpath(OLDBIN)


# ---------------------------------------------------------------- who calls `lab`


def _parent():
    """The command line of the process that started this one, as words. None = it cannot be read."""
    try:
        r = subprocess.run(["/bin/ps", "-ww", "-o", "command=", "-p", str(os.getppid())], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.split()


def _script(words):
    """What an interpreter runs: the first word that is not an option. "" after -c, because then the words are code that somebody wrote."""
    for w in words[1:]:
        if not w.startswith("-"):
            return w
        if "c" in w and not w.startswith("--"):
            break
    return ""


def _is_part(words):
    """The panel itself, or one of our programs (cli/): `/x/server/panel/panel serve`, `/bin/bash /x/server/scripts/backup.sh`, `python3 /x/server/scripts/lab deploy`."""
    real = lambda p: os.path.realpath(p) if p.startswith("/") else ""
    cli = os.path.dirname(os.path.realpath(OLDBIN))
    return real(words[0]) == os.path.realpath(OPS / "panel/panel") or os.path.dirname(real(_script(words))) == cli


def called_by_us():
    """Whether a part of MacPanel calls `lab`, so that it has to work. There are two kinds, and neither can be asked to call another name:
    - a LaunchAgent of ours. launchd puts the label in its environment, also for the job that replaces the panel. macOS takes it out again in every process that
      is forked from there, so what an agent starts is the second kind.
    - a child of our own programs. The panel from before 1.10.0 runs until install.sh starts the new one, which can take half an hour when a job is busy, and it
      hands on an environment that says nothing. backup.sh and `lab deploy` of that version can also still be running.
    When the parent cannot be read, the command runs: a `lab` that works once too often harms nobody, an update that stops halfway does."""
    if os.environ.get("XPC_SERVICE_NAME", "").startswith(OURS):
        return True
    words = _parent()
    return words is None or (bool(words) and _is_part(words))


# ---------------------------------------------------------------- the agents of MacPanel


def _served():
    """Whether the tunnel of the permanent addresses is connected. Without internet it is not, and that says nothing about its new file."""
    return bool(publictunnel.state()["connected"])


SERVES = {regproxy.LABEL: regproxy.healthy, publictunnel.LABEL: _served}


def _until(tries, look):
    """The first answer that is not None."""
    for i in range(tries):
        got = look()
        if got is not None:
            return got
        if i + 1 < tries:
            launchd._pause(None, STEP)
    return None


def _put(path, raw):
    at = Path(os.path.realpath(path))
    tmp = at.with_name(f".{at.name}.tmp")
    tmp.write_bytes(raw)
    tmp.chmod(at.stat().st_mode & 0o777)
    os.replace(tmp, at)


class Agents:
    """lc: launchctl; off(label): turned off by the user; t(id, en): the text in the language of the output."""

    def __init__(self, lc, off, t):
        self.lc, self.off, self.t = lc, off, t

    def state(self, target):
        return launchd.field(self.lc("print", target).stdout, "state")

    def load(self, label, path):
        """ "" or why launchd refused it."""
        target = f"gui/{UID}/{label}"
        self.lc("bootout", target)
        launchd.wait_gone(self.lc, target, tries=GONE_TRIES)
        r = launchd.bootstrap(self.lc, f"gui/{UID}", path)
        return ((r.stderr or r.stdout).strip()[-200:] or f"launchctl: {r.returncode}") if r.returncode else ""

    def trouble(self, target, path, data, served, before):
        """ "" when the job runs with its new file, or else what is wrong."""
        seen = 0

        def look():
            nonlocal seen
            r = self.lc("print", target)
            if r.returncode:  # a guard that has nothing to guard anymore removes itself
                return self.t("launchd tidak memuatnya", "launchd has not loaded it") if path.exists() else ""
            code = launchd.field(r.stdout, "last exit code")
            if code not in ("-", "0", before):  # one that failed before for a reason of its own (no connection) is not worse off now
                return self.t(f"berhenti dengan kode {code}", f"it stopped with code {code}")
            if not data.get("KeepAlive"):
                return "" if code != "-" or not data.get("RunAtLoad") else None
            seen = seen + 1 if launchd.field(r.stdout, "state") == "running" else 0
            return "" if seen >= STEADY else None

        why = _until(RUN_TRIES, look)
        if why is None and self.state(target) != "running":  # a job that is still busy with its first run is fine
            why = self.t("tidak berjalan", "it does not run")
        if not why and served and not _until(UP_TRIES, lambda: served() or None):
            why = self.t("berjalan, tetapi tidak menjawab", "it runs but does not answer")
        return why or ""

    def replace(self, path, old, data, before):
        """Load the new definition and look whether it runs. "" or the reason; then the old file is loaded again, also when this process is stopped halfway."""
        label = data["Label"]
        serves = SERVES.get(label)
        served = serves if serves and serves() else None

        def back():
            _put(path, old)
            return self.load(label, path)

        with undo.on_failure(back, self.t(f"{label}: dihentikan sebelum selesai; berkas lamanya dikembalikan", f"{label}: stopped before it was finished; its old file is back")):
            _put(path, plistlib.dumps(data))
            why = self.load(label, path) or self.trouble(f"gui/{UID}/{label}", path, data, served, before)
            if why and (worse := back()):
                why += self.t("; berkas lamanya sudah kembali, tetapi launchd belum memuatnya: ", "; its old file is back, but launchd has not loaded it: ") + worse
        return why

    def one(self, path):
        """None when there is nothing to do, "" when it was changed, or else why not."""
        try:
            old = path.read_bytes()
            data = plistlib.loads(old)
            label, args = data["Label"], data["ProgramArguments"]
        except Exception:  # noqa: BLE001 - see launchd.read_plist
            return None
        new = [LABBIN if isinstance(a, str) and is_ours(a) else a for a in args]
        if LABBIN not in new:
            return None
        target = f"gui/{UID}/{label}"
        now = self.lc("print", target)
        stale = not now.returncode and OLDBIN in map(str.strip, now.stdout.splitlines())  # the file was changed earlier, but that process was killed before launchd had read it
        if new == args and not stale:
            return None
        data["ProgramArguments"] = new
        if now.returncode or self.off(label):  # turned off: it stays off, with the right name for the day it is turned on
            if new == args:
                return None
            _put(path, plistlib.dumps(data))
            return ""
        # In the middle of a run: that one is not cut off.
        if not data.get("KeepAlive") and not _until(IDLE_TRIES, lambda: self.state(target) != "running" or None):
            return self.t("sedang berjalan", "it is still running")
        return self.replace(path, old, data, launchd.field(now.stdout, "last exit code")) if path.exists() else None

    def all(self, folder):
        """([changed], [(label, why not)])"""
        if not os.access(LABBIN, os.X_OK) or os.path.realpath(LABBIN) != os.path.realpath(OLDBIN):
            return [], [(LABBIN, self.t("bukan program MacPanel; jalankan ./install.sh lagi", "is not the program of MacPanel; run ./install.sh again"))]
        done, failed = [], []
        for path in sorted(folder.glob(f"{OURS}*.plist")):
            label = path.name.removesuffix(".plist")
            try:
                # The panel opens the permanent addresses again by itself every few minutes, and writes the same file.
                with publicdomain.busy() if label == publictunnel.LABEL else contextlib.nullcontext():
                    why = self.one(path)
            except (OSError, publicdomain.Problem) as e:
                why = str(e)
            if why:
                failed.append((label, why))
            elif why is not None:
                done.append(label)
        return done, failed


# ---------------------------------------------------------------- the tasks of the user

# Without one of our commands after it, the word can be another program or a folder. A test keeps this equal to the parser.
COMMANDS = (
    "apache|app|appinstall|audit|backup|clean|composer|db|dbcfg|deploy|dns|docker|doh|domain|egress|ext|firewall|help|ini|isolate|job|laravel|logs|mem|nginx|open|pages|php|pkg|"
    "preview|proxy|public|redis|repos|restart|restore|runtime|service|setup|site|siteclone|status|support|sys|tailscale|tun|uninstall|update|version|waf|warp|webrtc|worker"
)
END = r"(?![\w./-])"
NAME = re.compile(rf"(?:(?<![\w./$~-])|/bin/)lab[\"']?\s+(?:{COMMANDS})(?![\w-])|\b(?:command -v|which|type)\s+lab{END}")
FILE = re.compile(rf"/server/(?:scripts|panel/cli)/lab{END}")


def lines(text):
    """The numbers of the lines in which a script calls `lab`. Comments do not count."""
    link = re.compile(re.escape(LINK) + END)
    foreign = os.path.lexists(LINK) and not is_ours(LINK)  # then that link, and the bare name, run a program of somebody else
    calls = lambda ln: FILE.search(ln) or (not foreign and (link.search(ln) or NAME.search(ln)))
    return [i for i, ln in enumerate(text.splitlines(), 1) if not ln.lstrip().startswith("#") and calls(ln)]


def in_task(data):
    """The same for the definition of a worker or cron job: the lines of its script, or [0] for its command."""
    if data.get("LabScript"):
        text = data.get("_script_text")
        if not isinstance(text, str):
            text = ""
            with contextlib.suppress(OSError):
                text = Path(data["LabScript"]).read_text(errors="replace")
        return lines(text)
    return [0] if lines(" ".join(map(str, data.get("ProgramArguments") or []))) else []
