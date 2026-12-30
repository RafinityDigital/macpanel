"""`macpanel db login`: the server decides, only then db.env changes, and the password is nowhere else. The clients are real programs that answer like the ones of
the engines and repeat the password in every error; the servers themselves are in test_dblogin_integration.py."""

import ast
import io
import itertools
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
from labcli import cli, dbcfg, dbcore, dblogin, dbslow, dbslowset, dbswitch, dbusers, restoredb, setup

REPO = Path(__file__).resolve().parents[2]
ENGINES = ["mariadb", "mysql", "pgsql"]
NAME = {"mariadb": "MariaDB", "mysql": "MySQL", "pgsql": "PostgreSQL"}
OLD, NEW = "sandi-lama-lama-lama", "sandi-baru-baru-baru"
OTHERS = "# milik saya, jangan dihapus\n\nREDIS_PASSWORD='lain lain'\nKOSONG=\n"

CLIENT = """#!/bin/sh
D={d}
pw="${{MYSQL_PWD:-$PGPASSWORD}}"
printf '%s\\n' "$0 $*" >> "$D/argv"
[ -f "$D/watch" ] && ps -ww -o command= -p $$ -p $PPID >> "$D/argv"
printf '%s\\n' "$pw" >> "$D/tried"
if [ -f "$D/say" ]; then cat "$D/say" >&2; echo "near '$pw'" >&2; exit 1; fi
if [ "$pw" = "$(cat "$D/server")" ]; then echo 1; exit 0; fi
case "$0" in
*psql) echo 'psql: error: connection to server at "127.0.0.1", port 5432 failed: FATAL:  password authentication failed for user "dev"' >&2;;
*) echo "ERROR 1045 (28000): Access denied for user 'root'@'localhost' (using password: YES)" >&2;;
esac
echo "near '$pw'" >&2
exit 1
"""


@pytest.fixture
def box(tmp_path, monkeypatch, capsys):
    b = types.SimpleNamespace(dir=tmp_path, home=tmp_path / "home", bins=tmp_path / "bin")
    b.cred = b.home / ".config/macminiops"
    b.cred.mkdir(parents=True)
    b.bins.mkdir()
    for name in ("mariadb", "mysql", "psql"):
        (b.bins / name).write_text(CLIENT.format(d=tmp_path))
        (b.bins / name).chmod(0o700)
    b.env = b.cred / "db.env"
    b.env.write_text(OTHERS + "".join(f"{k}={OLD}\n" for k in dbusers.ROOT_KEYS.values()))
    b.env.chmod(0o600)
    for g in dbcore.ENG.values():
        monkeypatch.setitem(g, "bin", f"{b.bins}/")
    for m in (dbcore, dbslow, dbusers):
        monkeypatch.setattr(m, "PG", f"{b.bins}/")
    for m in (dbcore, dbusers, setup):
        monkeypatch.setattr(m, "CRED", b.cred)
    monkeypatch.setattr(dbcfg, "HOME", b.home)

    def server(pw):
        (tmp_path / "server").write_text(pw)

    def run(eng, pw, *flags):
        """(exit code, what was printed). The password must never be in the second one."""
        monkeypatch.setattr(sys, "stdin", io.StringIO(f"{pw}\n"))
        capsys.readouterr()
        try:
            code = cli.HANDLERS["db"](cli.build_parser().parse_args(["db", "login", eng, *(flags or ["--password-stdin"])])) or 0
        except SystemExit as e:
            code = e.code
        said = capsys.readouterr()
        return code, said.out + said.err

    b.server, b.run = server, run
    b.say = lambda text: (tmp_path / "say").write_text(text + "\n")
    b.tried = lambda: (tmp_path / "tried").read_text().splitlines() if (tmp_path / "tried").exists() else []
    b.files = lambda: {p.name: (p.read_bytes(), p.stat().st_mode, p.stat().st_mtime_ns, p.stat().st_ino) for p in b.cred.iterdir()}
    server(NEW)
    return b


def lines(text, eng):
    return [ln for ln in text.splitlines() if not ln.startswith(dbusers.ROOT_KEYS[eng] + "=")]


# ---------------------------------------------------------------- the server decides


@pytest.mark.parametrize("eng", ENGINES)
def test_what_the_server_accepts_is_stored_and_nothing_else_changes(box, eng):
    before = box.env.read_text()
    code, out = box.run(eng, NEW)
    assert code == 0 and json.loads(out) == {"ok": True, "engine": eng, "saved": True}
    after = box.env.read_text()
    assert dbcore.load_root()[dbusers.ROOT_KEYS[eng]] == NEW and OLD not in "".join(set(after.splitlines()) - set(lines(after, eng)))
    assert lines(after, eng) == lines(before, eng), "another line of db.env changed"
    (bak,) = box.cred.glob("db.env.bak.*")
    assert bak.read_text() == before, "the old file must be kept"
    assert [p.stat().st_mode & 0o777 for p in (box.env, bak)] == [0o600, 0o600] and len(list(box.cred.iterdir())) == 2


@pytest.mark.parametrize("eng", ENGINES)
def test_what_the_server_refuses_leaves_everything_as_it_was(box, eng):
    before = box.files()
    code, out = box.run(eng, "salah-salah-salah")
    assert code == 3 and f"{NAME[eng]} menolak kata sandi ini. Tidak ada yang berubah" in out
    assert box.files() == before and "salah-salah-salah" not in out


@pytest.mark.parametrize("eng", ENGINES)
def test_while_the_stored_password_works_nothing_is_tried(box, eng):
    """Otherwise the command tells anybody who can start it whether a password is right."""
    box.server(OLD)
    before = box.files()
    code, out = box.run(eng, "tebakan-tebakan")
    assert code == 0 and json.loads(out) == {"ok": True, "engine": eng, "saved": False}
    assert box.tried() == [OLD] and box.files() == before


PSQL = 'psql: error: connection to server at "127.0.0.1", port 5432 failed: '
BLOCKED = [
    ("ERROR 1862 (HY000): Your password has expired. To log in you must change it using a client that supports expired passwords.", "masa berlakunya"),
    ("ERROR 1820 (HY000) at line 1: You must SET PASSWORD before executing this statement", "masa berlakunya"),
    ("ERROR 3118 (HY000): Access denied for user 'root'@'localhost'. Account is locked.", "apa pun kata sandinya"),
    ("ERROR 1130 (HY000): Host '127.0.0.1' is not allowed to connect to this MariaDB server", "apa pun kata sandinya"),
    (f'{PSQL}FATAL:  role "dev" does not exist', "apa pun kata sandinya"),
    (f'{PSQL}FATAL:  role "dev" is not permitted to log in', "apa pun kata sandinya"),
    (f'{PSQL}FATAL:  no pg_hba.conf entry for host "127.0.0.1", user "dev", database "postgres", no encryption', "apa pun kata sandinya"),
    ("ERROR 2002 (HY000): Can't connect to server on '127.0.0.1' (61)", "sedang mati"),
    (f"{PSQL}Connection refused", "sedang mati"),
    ("ERROR 9999 (HY000): something new", "tidak menjawab dengan benar"),
]


@pytest.mark.parametrize("err, says", BLOCKED, ids=lambda x: x[:18])
@pytest.mark.parametrize("eng", ENGINES)
def test_a_refusal_that_is_not_about_the_password_says_so(box, eng, err, says):
    """Exit code 3 counts as a wrong guess in the panel, so it is only for a wrong password. The client repeats what was typed; we do not."""
    box.say(err)
    before = box.files()
    code, out = box.run(eng, NEW)
    assert code == 1 and says in out and NAME[eng] in out
    assert NEW not in out and OLD not in out and "near" not in out and box.files() == before


def test_an_engine_that_stops_in_between(box, monkeypatch):
    monkeypatch.setattr(dblogin, "stored", lambda eng: False)
    box.say(f"{PSQL}Connection refused")
    code, out = box.run("pgsql", NEW)
    assert code == 1 and "sedang mati" in out and NEW not in out


@pytest.mark.parametrize("eng", ENGINES)
def test_without_the_program_or_without_a_stored_password(box, monkeypatch, eng):
    key = dbusers.ROOT_KEYS[eng]
    for text in (OTHERS, f"{OTHERS}# {key}={OLD}\n", None):
        box.env.unlink() if text is None else box.env.write_text(text)
        before = box.files()
        code, out = box.run(eng, NEW)
        assert code == 1 and f"tidak menyimpan kata sandi {NAME[eng]}" in out and box.files() == before and not box.tried()
        assert dbslow.read(eng)["why"] == "none", "the panel shows no field that would not help"
    for p in box.bins.iterdir():
        p.unlink()
    code, out = box.run(eng, NEW)
    assert code == 1 and f"{NAME[eng]} belum dipasang" in out


def test_an_empty_password_is_not_tried(box):
    before = box.files()
    for pw in ("", "\0", "a\0b"):
        code, out = box.run("mysql", pw)
        assert code == 1 and "belum diisi" in out
    assert box.files() == before and set(box.tried()) == {OLD}


# ---------------------------------------------------------------- what db.env can hold

FINE = [
    *("sandi-contoh-1", "x", "=sama=", "#pagar", "-strip", "dengan spasi", " spasi di ujung ", "titik;koma&dan|pipa<>", "!seru*tanya?[a]{b,c}~", "%s%d\\n"),
    *("$HOME", "`id`", "$(id)", "a\\b\\\\c\\", 'kutip"ganda', '$campur"ganda\\', "kutip'tunggal", "it's (satu) ! *", "é ü 漢字 🙂"),
]
NOT_FINE = ["'awal", 'akhir"', "'", "tunggal'$x", "tunggal'`x`", "tunggal'\"ganda", "tunggal'\\", "tab\tdi tengah", "a\x7fb", "a\x0bb", "a\x85b", "a\u2028b"]


def from_shell(home, key):
    """The line of backup.sh itself, in the shell of backup.sh with its options."""
    text = (REPO / "cli/backup.sh").read_text()
    (line,) = [ln for ln in text.splitlines() if '. "$HOME/.config/macminiops/db.env"' in ln]
    code = "\n".join([*re.findall(r"^set -\w+ pipefail$", text, re.M), line, f'printf "%s" "${{{key}:-}}"'])
    r = subprocess.run([text.splitlines()[0].removeprefix("#!"), "-c", code], env={"HOME": str(home)}, capture_output=True, text=True)
    assert not r.returncode and not r.stderr, r.stderr
    return r.stdout


def from_settings(monkeypatch):
    """dbcfg reads the file by itself and gives the password to the client."""
    got = []
    with monkeypatch.context() as m:
        m.setattr(dbcfg.subprocess, "run", lambda cmd, env, **kw: got.append(env["MYSQL_PWD"]) or subprocess.CompletedProcess(cmd, 0, "1\n", ""))
        dbcfg.my_live("mysql", "max_connections")
    return got[0]


@pytest.mark.parametrize("pw", FINE)
def test_every_reader_of_db_env_gets_the_same_password(box, monkeypatch, pw):
    box.server(pw)
    code, out = box.run("mysql", pw)
    assert code == 0 and json.loads(out)["saved"]
    key = "MYSQL_ROOT_PASSWORD"
    read = {
        "dbcore": dbcore.load_root()[key],
        "dbcfg": from_settings(monkeypatch),
        "dbswitch": dbswitch.live_inst("mysql", box.env).rootpw,
        "setup": setup.root_keys()[key],
        "backup.sh": from_shell(box.home, key),
    }
    assert read == dict.fromkeys(read, pw)
    assert from_shell(box.home, "REDIS_PASSWORD") == "lain lain" and from_shell(box.home, "POSTGRES_PASSWORD") == OLD
    assert box.run("mysql", "apa saja")[1] == json.dumps(dict(ok=True, engine="mysql", saved=False)) + "\n", "the panel signs in with it"


@pytest.mark.parametrize("pw", NOT_FINE)
def test_a_password_that_a_reader_would_get_wrong_is_refused(box, pw):
    box.server(pw)
    before = box.files()
    code, out = box.run("mysql", pw)
    assert code == 1 and "tidak bisa disimpan dengan aman" in out and box.files() == before
    assert len(pw) < 4 or pw not in out


def test_every_file_that_reads_db_env_is_known_here():
    """A new reader has to understand the quotes too: add it to `read` above."""
    found = {p.name for p in (REPO / "cli").rglob("*") if p.suffix in (".py", ".sh") and "tests" not in p.parts and re.search(r"""(?:/|["'])db\.env["']""", p.read_text())}
    assert found == {"backup.sh", "dbcfg.py", "dbcore.py", "dbswitch.py", "dbusers.py", "restore.py", "setup.py", "uninstall.py"}
    assert not [p for p in (REPO / "internal").rglob("*.go") if not p.name.endswith("_test.go") and "db.env" in p.read_text()], "Go does not read it"


def test_the_other_lines_keep_every_byte(box):
    odd = b"A='satu\x0cdua'\r\nB=\xff\xfe\n  MYSQL_ROOT_PASSWORD=" + OLD.encode() + b"\nC='tiga\xe2\x80\xa8empat'"  # no newline at the end
    box.env.write_bytes(odd)
    dbusers.write_root_env("MYSQL_ROOT_PASSWORD", NEW)
    assert box.env.read_bytes() == b"A='satu\x0cdua'\r\nB=\xff\xfe\nC='tiga\xe2\x80\xa8empat'\nMYSQL_ROOT_PASSWORD=" + NEW.encode() + b"\n"


@pytest.mark.parametrize("fails_at", [1, 2], ids=["copy", "file"])
def test_a_full_disk_changes_nothing(box, monkeypatch, fails_at):
    before, real, n = box.files(), Path.write_text, []

    def write(self, data, *a, **kw):
        n.append(self.name)
        if len(n) == fails_at:
            real(self, data[:5], *a, **kw)
            raise OSError(28, "No space left on device")
        return real(self, data, *a, **kw)

    monkeypatch.setattr(Path, "write_text", write)
    code, out = box.run("mysql", NEW)
    assert code == 1 and "db.env tidak bisa ditulis (No space left on device). Tidak ada yang berubah" in out and len(n) == fails_at
    left = box.files()
    assert left.pop("db.env") == before["db.env"] and all(k.startswith("db.env.bak.") for k in left)


# ---------------------------------------------------------------- where the password goes

DRIVER = """
import sys
from labcli import cli, dbcore, dbslow, dbusers
for g in dbcore.ENG.values(): g["bin"] = {bins!r}
for m in (dbcore, dbslow, dbusers): m.PG = {bins!r}
cli.main()
"""


@pytest.mark.parametrize("eng", ENGINES)
def test_no_process_has_the_password_in_its_arguments(box, eng):
    """The whole command as its own process. The client writes down its arguments and those of its parent, as `ps` shows them."""
    (box.dir / "watch").touch()
    (box.dir / "driver.py").write_text(DRIVER.format(bins=f"{box.bins}/"))
    env = {"PATH": "/usr/bin:/bin", "HOME": str(box.home), "MACPANEL_HOME": str(box.dir / "mp"), "PYTHONPATH": str(REPO / "cli"), "MACPANEL_LANG": "id"}
    for pw, code in (("salah-salah-salah", 3), (NEW, 0)):
        r = subprocess.run([sys.executable, str(box.dir / "driver.py"), "db", "login", eng, "--password-stdin"], input=f"{pw}\n", env=env, capture_output=True, text=True)
        assert r.returncode == code and pw not in r.stdout + r.stderr, r.stderr
        assert box.tried()[-1] == pw, "the client did get it"
    seen = (box.dir / "argv").read_text()
    assert seen.count(f"driver.py db login {eng} --password-stdin") == 4 and not re.search("salah|baru|lama", seen)
    assert dbcore.load_root()[dbusers.ROOT_KEYS[eng]] == NEW


def test_in_a_terminal_it_is_asked_without_showing_it(box, monkeypatch):
    asked = []
    monkeypatch.setattr(dblogin.getpass, "getpass", lambda prompt: asked.append(prompt) or NEW)
    code, _ = box.run("pgsql", "dari stdin", "--password-stdin")
    assert code == 3 and not asked
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(isatty=lambda: True))
    dblogin.cmd_login(cli.build_parser().parse_args(["db", "login", "pgsql"]))
    assert len(asked) == 1 and "dev" in asked[0] and "PostgreSQL" in asked[0] and dbcore.load_root()["POSTGRES_PASSWORD"] == NEW


# ---------------------------------------------------------------- everything around it


def test_the_other_commands_point_to_it(box, capsys):
    for eng in ENGINES:
        dbslowset.cmd_slow(types.SimpleNamespace(engine=eng, do=None, json=False, yes=False))
        assert f"macpanel db login {eng}" in capsys.readouterr().out
        with pytest.raises(SystemExit):
            dbslowset.turn(eng, True)
        assert f"macpanel db login {eng}" in capsys.readouterr().err
        with pytest.raises(SystemExit):
            dbusers.cmd_root_passwd(types.SimpleNamespace(engine=eng, password_stdin=False))
        assert f"macpanel db login {eng}" in capsys.readouterr().err


@pytest.mark.parametrize("eng", ["mariadb", "mysql"])
def test_a_password_with_a_quote_survives_a_change_of_version_and_a_restore(monkeypatch, tmp_path, eng):
    """Both set the stored password again on a new server, in SQL."""
    pw, safe = "it's a\\b", "'it''s a\\\\b'"
    assert restoredb.root_again(pw).count(f"IDENTIFIED BY {safe};") == 4
    ran = []
    monkeypatch.setattr(dbswitch, "sh", lambda cmd, *a, **kw: ran.append((" ".join(cmd), kw.get("inp"))))
    monkeypatch.setattr(dbswitch.subprocess, "Popen", lambda *a, **kw: None)
    monkeypatch.setattr(dbswitch.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "1\n", ""))
    dbswitch.init_start(dbswitch.Inst(eng, "1.0", str(tmp_path / "data"), 1, pw, run=str(tmp_path), log=str(tmp_path / "log")))
    assert ran[-1][1].count(f"IDENTIFIED BY {safe};") == 3 and "BY 'it's" not in ran[-1][1] and "it's" not in ran[-1][0]


def test_no_sql_that_is_put_together_goes_into_the_arguments_of_a_client():
    """Every program on this Mac can read the arguments of all processes, so SQL that may hold a password goes through stdin. Fixed text is fine."""
    bad, looked = [], 0
    for f in sorted(p for n in ("db*.py", "restore*.py", "setup.py") for p in Path(dbusers.__file__).parent.glob(n)):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.List) and "verify-cert" in ast.unparse(node):  # its -c is a file
                continue
            for flag, value in itertools.pairwise(node.elts) if isinstance(node, ast.List) else ():
                if isinstance(flag, ast.Constant) and flag.value in ("-e", "-c", "-Ne", "-Atc"):
                    looked += 1
                    if not isinstance(value, ast.Constant) and not ast.unparse(value).startswith(("f'SELECT @@", 'f"SELECT @@')):
                        bad.append(f"{f.name}:{value.lineno}")
    assert looked and bad == []
