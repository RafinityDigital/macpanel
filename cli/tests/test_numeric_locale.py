"""Terminal berbahasa Jerman, Prancis, atau Brasil: ps dan sysctl menulis "0,3". `lab sys procs` dulu berhenti dengan traceback, dan swap tampil kosong."""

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
        assert d["LANG"] == (env.get("LC_ALL") or env.get("LANG")), "huruf non-ASCII tetap memakai locale Anda"


def test_an_overridden_ctype_does_not_come_back():
    """LC_ALL menang atas LC_CTYPE. Setelah LC_ALL dilepas, LC_CTYPE=C tidak boleh tiba-tiba berlaku: nama berhuruf non-ASCII jadi rusak."""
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
