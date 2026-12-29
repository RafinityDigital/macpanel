"""A German, French or Brazilian terminal: ps and sysctl write "0,3". `macpanel sys procs` used to stop with a traceback, and swap showed as empty."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parents[1]


def run(code, **env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("LC_") and k != "LANG"}
    r = subprocess.run([sys.executable, "-c", code], env={**e, **env}, cwd=CLI, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-400:]
    return r.stdout


CHILD = "import json, os; from labcli import core; print(json.dumps([{k: d.get(k) for k in ('LC_ALL', 'LC_CTYPE', 'LC_NUMERIC', 'LANG')} for d in (os.environ, core.ENV)]))"


@pytest.mark.parametrize("env", [{"LC_ALL": "de_DE.UTF-8"}, {"LANG": "de_DE.UTF-8"}, {"LANG": "en_US.UTF-8", "LC_NUMERIC": "de_DE.UTF-8"}, {}])
def test_children_always_write_numbers_with_a_dot(env):
    for d in json.loads(run(CHILD, **env)):
        assert d["LC_NUMERIC"] == "C" and not d["LC_ALL"], "LC_ALL mengalahkan LC_NUMERIC"
        assert d["LANG"] == (env.get("LC_ALL") or env.get("LANG")), "non-ASCII letters must still use your locale"


def test_an_overridden_ctype_does_not_come_back():
    """LC_ALL wins over LC_CTYPE. Once LC_ALL is removed, LC_CTYPE=C must not suddenly apply: names with non-ASCII letters would break."""
    for d in json.loads(run(CHILD, LC_ALL="de_DE.UTF-8", LC_CTYPE="C")):
        assert d["LC_CTYPE"] is None and d["LANG"] == "de_DE.UTF-8"


@pytest.mark.macos
def test_process_list_and_swap_are_read_in_a_comma_locale():
    out = run(
        "import json; from labcli import memswap, sysinfo; print(json.dumps([len(sysinfo.ps_rows()), memswap.swap_usage(memswap._run(['/usr/sbin/sysctl', '-n', 'vm.swapusage']))]))",
        LC_ALL="de_DE.UTF-8",
    )
    rows, (used, total) = json.loads(out)
    assert rows > 20 and used is not None and total is not None
