"""Smoke test of all commands: every subcommand (from the parser) is run with dummy arguments in a sandbox.

Fails on a Python crash (unhandled exception), not when the command refuses with a message (die/argparse). The sandbox: sandbox-exec refuses writes outside the
temporary folder, the network, and exec of other programs; subprocess is faked (run_one.py). HOME and MACPANEL_HOME point to a temporary folder. Skipped when
sandbox-exec is missing.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from labcli import cli  # noqa: E402

HERE = Path(__file__).resolve().parent
RUN = HERE / "run_one.py"
SANDBOX = shutil.which("sandbox-exec")

# Dummy value per positional argument name (dest). Unknown ones: "smoketest".
DUMMY = {
    "version": "8.4",
    "ver": "8.4",
    "php": "8.4",
    "n": "5",
    "lines": "5",
    "port": "18080",
    "every": "5m",
    "at": "03:00",
    "mount": "/Volumes/SmokeDisk",
    "path": "/tmp/smoketest",
    "dir": "/tmp/smoketest",
    "file": "/tmp/smoketest.sql",
    "domain": "smoketest.lab",
    "host": "smoketest.lab",
    "value": "on",
    "size": "64M",
    "ttl": "60",
}

# Crashes that only appear because of the fakes (empty subprocess output), not in real conditions. A reason is required.
KNOWN = {
    "appinstall laravel smoketest": "reads the JSON of 'macpanel db creds', and the fake subprocess answers with empty text; need() handles a failing command",
    "php install 8.4": "the fake brew installs nothing, so the FPM folder that Homebrew creates is missing on a Mac without this PHP",
}


def leaves(p, prefix=()):
    subs = [a for a in p._actions if isinstance(a, argparse._SubParsersAction)]
    if not subs:
        yield prefix, p
        return
    for s in subs:
        for name, sp in s.choices.items():
            yield from leaves(sp, (*prefix, name))


def argv_for(prefix, p):
    out = list(prefix)
    for a in p._actions:
        if a.option_strings or isinstance(a, (argparse._SubParsersAction, argparse._HelpAction)):
            continue
        if a.nargs in ("?", "*"):
            continue
        v = list(a.choices)[0] if a.choices else DUMMY.get(a.dest, "smoketest")
        out += [str(v)] * (a.nargs if isinstance(a.nargs, int) else 1)
    for a in p._actions:  # required options
        if a.option_strings and a.required:
            out += [a.option_strings[-1], str(list(a.choices)[0] if a.choices else DUMMY.get(a.dest, "smoketest"))]
    return out


CASES = [argv_for(pre, p) for pre, p in leaves(cli.build_parser()) if pre]


def profile(tmp):
    base = os.path.realpath(sys.base_prefix)
    # The Python of Homebrew and python.org starts itself again as an app inside its framework.
    py = (os.path.realpath(sys.executable), sys.executable, f"{base}/Resources/Python.app/Contents/MacOS/Python")
    return f"""(version 1)
(allow default)
(deny network*)
(deny process-exec)
(allow process-exec {" ".join(f'(literal "{p}")' for p in py)})
(deny file-write*)
(allow file-write* (subpath "{tmp}") (subpath "/private/var/folders") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
"""


@pytest.mark.skipif(not SANDBOX or sys.platform != "darwin", reason="needs sandbox-exec (macOS)")
@pytest.mark.parametrize("seeded", [False, True], ids=["empty", "installed"])
@pytest.mark.parametrize("argv", CASES, ids=[" ".join(c) for c in CASES])
def test_command_does_not_crash(tmp_path, argv, seeded):
    """`empty` = a new machine without configuration; `installed` = the basic files exist (fake DB credentials, TLD), so that deeper paths are tested too."""
    tmp = os.path.realpath(tmp_path)
    home = Path(tmp) / "home"
    (home / "MacPanel/server/scripts").mkdir(parents=True)
    if seeded:
        cfg = home / ".config/macminiops"
        cfg.mkdir(parents=True)
        (cfg / "db.env").write_text("MARIADB_ROOT_PASSWORD=x\nMYSQL_ROOT_PASSWORD=x\nPOSTGRES_PASSWORD=x\n")
        (home / "MacPanel/server/tld").write_text("lab\n")
        for d in ("nginx/sites", "nginx/snippets", "logs"):
            (home / "MacPanel/server" / d).mkdir(parents=True)
        (home / "MacPanel/wwwroot").mkdir(parents=True)
    env = {"HOME": str(home), "MACPANEL_HOME": str(home / "MacPanel"), "PATH": "/usr/bin:/bin", "TMPDIR": tmp, "LANG": "C.UTF-8"}
    r = subprocess.run(
        [SANDBOX, "-p", profile(tmp), sys.executable, str(RUN), *argv],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=tmp,
    )
    key = " ".join(argv)
    if key in KNOWN and r.returncode == 99:
        pytest.xfail(KNOWN[key])
    assert r.returncode != 99, f"macpanel {key} crash:\n{r.stderr[-2500:]}"
    assert r.returncode == 0, f"macpanel {' '.join(argv)}: rc={r.returncode}\n{r.stderr[-1500:]}"
