"""How a value of .env is written and read (appenv.py), and the program that starts an app with them. What the real libraries of Node and Python make of the same
file is in the notes of the function `quoted`; here the loader, and node when it is there, read it back."""

import json
import os
import shutil
import subprocess
import sys

import pytest
from labcli import appenv, install

VALUES = [
    "polos",
    "",
    "dua kata",
    " tepi ",
    "a#b",
    "a #b",
    "it's",
    'kata "kutip"',
    "$HOME",
    "${HOME}",
    "pa$$word",
    r"C:\new\table",
    "baris\nkedua\n",
    "`x`",
    '{"a": "b c"}',
    "é ü 漢",
    "=a=b",
    "ab" * 6 + "==",
    "'",
    '"',
    r"\\",
]
KINDS = ["go", "python", "node"]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("value", VALUES)
def test_a_value_is_read_back_the_same(kind, value):
    text = install.set_env_kv("LAIN=1\n", {"A": value}, lambda v: appenv.quoted(v, kind))
    assert appenv.parse(text, {"HOME": "/x"}) == {"LAIN": "1", "A": value}


def test_all_quotes_at_once_cannot_be_written_for_node():
    v = "a'b\"c`d"
    assert appenv.parse(f"A={appenv.quoted(v, 'go')}")["A"] == v
    with pytest.raises(appenv.Unwritable):
        appenv.quoted(v, "node")


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_node_itself_reads_the_same(tmp_path):
    kv = {f"K{i}": v for i, v in enumerate(VALUES) if "\\" not in v}
    (tmp_path / ".env").write_text("".join(f"{k}={appenv.quoted(v, 'node')}\n" for k, v in kv.items()))
    r = subprocess.run(["node", f"--env-file={tmp_path}/.env", "-p", "JSON.stringify(process.env)"], env={"PATH": os.environ["PATH"]}, capture_output=True, text=True, check=True)
    assert {k: v for k, v in json.loads(r.stdout).items() if k in kv} == kv


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("A=1\nA=2\n", {"A": "2"}),
        ("export A = 'x y'  # catatan\n", {"A": "x y"}),
        ("A=x # catatan\nB=x#y\n", {"A": "x", "B": "x#y"}),
        ("# A=1\n\nbukan pengaturan\nB=2", {"B": "2"}),
        ("A=1\nB=${A}/${HOME}/${TIDAK_ADA}\nC='${A}'\n", {"A": "1", "B": "1//x/${TIDAK_ADA}", "C": "${A}"}),
        ('A="satu\ndua"\nB=3\n', {"A": "satu\ndua", "B": "3"}),
        ("\ufeffA=1\r\nB=2\r\n", {"A": "1", "B": "2"}),
        ("A='tidak ditutup\nB=2\n", {"A": "'tidak ditutup", "B": "2"}),
    ],
)
def test_files_as_people_write_them(text, want):
    assert appenv.parse(text, {"HOME": "/x"}) == want


SHOW = "import json, os; print(json.dumps(dict(os.environ)))"


def load(file, *cmd, **env):
    return subprocess.run(["/usr/bin/python3", "-I", appenv.__file__, str(file), *cmd], env={"PATH": "/usr/bin:/bin", **env}, capture_output=True, text=True)


def test_the_worker_wins_and_nothing_of_the_loader_is_left(tmp_path):
    f = tmp_path / ".env"
    f.write_text("PORT=3000\nPATH=/jahat\nGREETING='halo dunia'\n")
    got = json.loads(load(f, sys.executable, "-c", SHOW, PORT="3107").stdout)
    assert (got["PORT"], got["PATH"], got["GREETING"]) == ("3107", "/usr/bin:/bin", "halo dunia")
    assert not {"SDKROOT", "CPATH", "LIBRARY_PATH", "MANPATH", "__PYVENV_LAUNCHER__"} & set(got)


def test_the_app_starts_without_the_file_and_a_missing_program_is_named(tmp_path):
    assert load(tmp_path / "tidak-ada", "/bin/echo", "jalan").stdout == "jalan\n"
    r = load(tmp_path / "tidak-ada", str(tmp_path / "bin/app"))
    assert r.returncode == 127 and "bin/app tidak bisa dijalankan" in r.stdout


def test_a_file_that_is_no_text_does_not_stop_the_app(tmp_path):
    (tmp_path / ".env").write_bytes(b"A=\xff\xfe\nB=2\n")
    assert load(tmp_path / ".env", "/bin/sh", "-c", "echo $B").stdout == "2\n"
