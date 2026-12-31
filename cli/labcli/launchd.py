"""Reload a LaunchAgent safely: bootout finishes in the background, so a bootstrap right after it can fail with "Bootstrap failed: 5: Input/output error"
(it happened on 2026-12-16 with encrypted DNS; a retry between ten and twenty seconds later worked).
Wait until the old job is gone (`launchctl print` fails), then try the bootstrap a few times.

`lc(*args)` is the calling module's own launchctl runner (a subprocess wrapper, or a fake in tests). It takes the launchctl arguments without the program name
and returns an object with `returncode`, `stdout`, `stderr`.
This helper raises no errors: the caller checks the `returncode` of the final result and uses its own error type and message.
Standard library only; it imports no other labcli module."""

import os
import plistlib
import re
import time

BOOTSTRAP_TRIES = 4
GONE_TRIES = 20
GONE_INTERVAL = 0.25
RETRY_DELAY = 1.0
_sleep = time.sleep  # replaced in tests (conftest)


RUNNER = "taskrun.sh"  # cli/labcli/taskrun.sh, put in front of the command of a worker or cron job
LOADER = "appenv.py"  # cli/labcli/appenv.py, behind it for the worker of an app that does not read .env itself
ISOLATED = "com.lab.isolate."  # the LaunchAgent with the PHP of an isolated site
BOX = ("isolate", "_exec")  # `macpanel isolate _exec <site>`, between the two for a task of an isolated site (isolate.py)


def unwrapped(d):
    """The definition as it was asked for: without the script in front of the command that records each run, and without the box of an isolated site."""
    args = d.get("ProgramArguments")
    if isinstance(args, list) and len(args) > 4 and args[0] == "/bin/bash" and str(args[1]).endswith("/" + RUNNER):
        args = args[4:]
        return {**d, "ProgramArguments": args[6:] if len(args) > 6 and args[0] == "/usr/bin/env" and tuple(args[3:5]) == BOX else args}
    return d


def plain(d):
    """The definition as it was asked for: also without the program that reads .env."""
    d = unwrapped(d)
    args = d.get("ProgramArguments")
    if isinstance(args, list) and len(args) > 4 and str(args[2]).endswith("/" + LOADER):
        return {**d, "ProgramArguments": args[4:]}
    return d


def read_plist(path):
    """Contents of a plist as a dict; {} when it is missing or broken. plistlib raises many kinds of errors, and ExpatError (XML truncated by a power cut) is
    not a ValueError: one broken file must not stop the command or hide the other tasks."""
    try:
        with open(path, "rb") as fh:
            d = plistlib.load(fh)
    except Exception:
        return {}
    return plain(d) if isinstance(d, dict) else {}


def field(out, key):
    """One value from `launchctl print`: "running", "0", "78" (it writes "78: EX_CONFIG"); "-" when it is not there, or for a job that never ended."""
    m = re.search(rf"^\s*{key} = ([^\n(]\S*|\(never exited\))", out or "", re.M)
    return "-" if not m or m[1] == "(never exited)" else m[1].rstrip(":")


def _pause(sleep, s):
    (sleep or _sleep)(s)


def wait_gone(lc, target, tries=GONE_TRIES, interval=GONE_INTERVAL, sleep=None):
    """Wait until `launchctl print <target>` fails (the job is unloaded). True when it is gone within the time limit."""
    for _ in range(tries):
        if lc("print", target).returncode:
            return True
        _pause(sleep, interval)
    return False


def bootstrap(lc, domain, plist, tries=BOOTSTRAP_TRIES, sleep=None):
    """`launchctl bootstrap <domain> <plist>`, repeated on failure (RETRY_DELAY apart). Returns the result of the last attempt."""
    r = None
    for attempt in range(tries):
        r = lc("bootstrap", domain, str(plist))
        if not r.returncode:
            return r
        if attempt + 1 < tries:
            _pause(sleep, RETRY_DELAY)
    return r


def reload_job(lc, domain, label, plist, sleep=None):
    """bootout <domain>/<label>, wait until the old job is gone, then bootstrap again (with retries)."""
    target = f"{domain}/{label}"
    lc("bootout", target)
    wait_gone(lc, target, sleep=sleep)
    return bootstrap(lc, domain, plist, sleep=sleep)


def panel_bin():
    from labcli.core import OPS

    return OPS / "panel/panel"


def via_panel(job, argv):
    """argv of a LaunchAgent for a job that touches the backup location. macOS denies bash and python from launchd access to an external disk without a prompt;
    the user has already allowed the panel binary, so the job runs as its child (`panel job`, cmd/panel/job.go)."""
    panel = panel_bin()
    return [str(panel), "job", job] if os.access(panel, os.X_OK) else argv
