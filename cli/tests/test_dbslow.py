"""`macpanel db slow`: what is read, how it is joined, and that nothing changes without being asked. cli/tests/samples holds real output of MariaDB 11.8, MySQL 8.4 and
PostgreSQL 17 for the same invented shop; every value in it has to disappear. The servers themselves are in test_dbslow_integration.py."""

import json
import os
import re
import subprocess
import types
from pathlib import Path

import pytest
from labcli import core, dbcfg, dbcore, dbslow, dbslowset, dbver

SAMPLES = Path(__file__).parent / "samples"
VALUES = re.compile(r"budi|\bsiti|0812|125000|99000|contoh|rahasia|palsu|orang", re.I)


def done(out="", err="", rc=0):
    return subprocess.CompletedProcess([], rc, out, err)


class Server:
    """Answers like the client programs, and remembers every statement."""

    def __init__(self):
        self.sql, self.answers, self.fail = [], [], None

    def __call__(self, sql=None, args=(), **kw):
        self.sql.append(sql)
        if self.fail:
            return done(err=self.fail, rc=1)
        for part, out in self.answers:
            if part in sql:
                return done(out() if callable(out) else out)
        return done()

    @property
    def changes(self):
        return [s for s in self.sql if not s.lstrip().upper().startswith(("SELECT JSON", "SELECT @@", "SHOW"))]


@pytest.fixture
def srv(tmp_path, monkeypatch):
    s = Server()
    bins = tmp_path / "bin"
    bins.mkdir()
    for name in ("mariadb", "mysql", "psql"):
        (bins / name).write_text("")
    for g in dbcore.ENG.values():
        monkeypatch.setitem(g, "bin", f"{bins}/")
    monkeypatch.setattr(dbslow, "PG", f"{bins}/")
    for mod in (dbslow, dbslowset):
        monkeypatch.setattr(mod, "my_run", s)
        monkeypatch.setattr(mod, "pg_run", s)
    monkeypatch.setattr(dbslow.dbsites, "using", lambda eng: ["blog", "toko"])
    monkeypatch.setattr(dbslowset.time, "sleep", lambda n: None)
    d = tmp_path / "mariadb"
    (d / "my.cnf.d").mkdir(parents=True)
    (d / "my.cnf").write_text("[mysqld]\n")
    monkeypatch.setattr(dbcfg, "MARIADB_DIR", d)
    monkeypatch.setattr(dbcfg, "MARIADB_FILE", d / "my.cnf.d/20-macpanel.cnf")
    s.log = tmp_path / "var/macpanel-slow.log"
    s.log.parent.mkdir()
    monkeypatch.setattr(dbcfg, "MARIADB_SLOW", str(s.log))
    s.restarts = []
    monkeypatch.setattr(dbcfg, "restart_db", lambda eng, svc: s.restarts.append(eng) or done())
    return s


def maria(srv, on=1, over=0.5, output="FILE", log=None):
    log = Path(log or srv.log)
    srv.answers = [("@@global.slow_query_log", json.dumps([on, over, output, f"{log.parent}/", log.name])), ("@@global.log_output", output)]


def pg(srv, loaded="", files=1, made=0, ver=17, source="/x/postgresql.auto.conf", rows=""):
    state = types.SimpleNamespace(loaded=loaded, made=made)
    srv.answers = [
        ("server_version_num", lambda: json.dumps([ver, state.loaded, files, state.made, source])),
        ("stats_reset", "[1798538000]"),
        ("FROM pg_stat_statements s", rows),
        ("SHOW shared_preload_libraries", lambda: state.loaded),
    ]
    return state


def cmd(capsys, eng, do=None, yes=False, as_json=True):
    dbslowset.cmd_slow(types.SimpleNamespace(engine=eng, do=do, json=as_json and not do, yes=yes))
    out = capsys.readouterr().out
    return json.loads(out) if as_json and not do else out


def sample(name):
    return (SAMPLES / name).read_text()


# ---------------------------------------------------------------- reading


def test_the_log_of_mariadb(srv, capsys):
    maria(srv)
    srv.log.write_text(sample("slow-mariadb.txt"))
    d = cmd(capsys, "mariadb")
    assert not VALUES.search(json.dumps(d))
    by = {r["text"]: r for r in d["items"]}
    r = by["SELECT * FROM `orders` WHERE `email` = ? ORDER BY `created_at` DESC LIMIT ?"]
    assert (r["db"], r["count"], r["rows_read"], r["hint"], r["last"]) == ("toko", 2, 40000, "scan", 1798538644)
    assert (r["total_ms"], r["avg_ms"], r["max_ms"]) == (6.2, 3.1, 3.3)
    assert "SELECT `id`, `total` FROM `orders` WHERE `id` IN (...)" in by and "UPDATE `orders` SET `note` = ? WHERE `id` = ?" in by
    assert not any("40001" in t or "FROM `orders`" in t and "WHERE" not in t for t in by), "a backup is not a slow query of an app"
    assert max(r["max_ms"] for r in d["items"]) < 99000, "a line that a visitor typed was read as an entry"
    assert (d["state"], d["counts"], d["threshold"], d["restart"], d["sites"]) == ("on", "slow", 0.5, False, []) and not srv.changes


def test_the_statistics_of_mysql(srv, capsys):
    srv.answers = [("setup_consumers", "[1, 3]"), ("events_statements_summary_by_digest", sample("slow-mysql.jsonl"))]
    d = cmd(capsys, "mysql")
    assert not VALUES.search(json.dumps(d)) and d["state"] == "on" and d["since"] == 1798538647
    r = d["items"][0]
    assert (r["text"], r["count"], r["rows_read"], r["hint"], r["last"]) == ("SELECT * FROM `orders` WHERE `email` = ? ORDER BY `created_at` DESC LIMIT ?", 2, 40000, "scan", 1798538647)
    assert (d["can_on"], d["can_off"], d["can_clear"]) == (False, False, True) and not srv.changes


def test_the_statistics_of_postgresql(srv, capsys):
    pg(srv, "pg_stat_statements", made=1, rows=sample("slow-pgsql.jsonl"))
    d = cmd(capsys, "pgsql")
    assert not VALUES.search(json.dumps(d)) and d["since"] == 1798538000
    by = {r["text"]: r for r in d["items"]}
    r = by['SELECT COUNT(*) FROM "orders" WHERE "phone" = ?']  # pg_stat_statements keeps the comment behind it, the list does not
    assert (r["rows_read"], r["last"], r["bytes_read"], r["hint"]) == (None, None, 1531904, "")
    assert 'SELECT "id", "total" FROM "orders" WHERE "id" IN (...)' in by and not srv.changes


ENTRY = "# User@Host: a[a] @  []\n# Thread_id: 1  Schema: {db}  QC_hit: No\n# Query_time: {t}  Lock_time: 0.0  Rows_sent: 1  Rows_examined: 1\nSET timestamp=1798538644;\n{sql};\n"


def test_the_biggest_total_comes_first_and_the_list_is_limited(srv, capsys):
    maria(srv)
    one = lambda t, n: ENTRY.format(db="toko", t=t, sql=f"SELECT kolom_{n} FROM t WHERE x = 5")
    srv.log.write_text("".join(one(f"{n}.5", n) for n in range(1, 71)) + one("60.0", 1) + one("60.0", 1))
    d = cmd(capsys, "mariadb")
    assert len(d["items"]) == dbslow.ROWS_MAX and d["more"] == 20
    first = d["items"][0]
    assert (first["text"], first["count"], first["total_ms"], first["avg_ms"], first["max_ms"]) == ("SELECT kolom_1 FROM t WHERE x = ?", 3, 121500.0, 40500.0, 60000.0)
    totals = [r["total_ms"] for r in d["items"]]
    assert totals == sorted(totals, reverse=True)


def test_databases_stay_apart_and_those_of_the_server_are_left_out(srv, capsys):
    maria(srv)
    srv.log.write_text("".join(ENTRY.format(db=db, t="1.0", sql="SELECT a FROM t") for db in ("toko", "blog", "toko", "mysql", "", "information_schema")))
    assert [(r["db"], r["count"]) for r in cmd(capsys, "mariadb")["items"]] == [("toko", 2), ("blog", 1)]


def test_only_the_end_of_a_big_log_is_read(srv, capsys, monkeypatch):
    maria(srv)
    text = sample("slow-mariadb.txt")
    with open(srv.log, "w") as f:
        f.truncate(200 << 20)  # takes no space
        f.seek(0, os.SEEK_END)
        f.write("' budi rahasia\n" + text)
    monkeypatch.setattr(dbslow, "READ_MAX", len(text) + 15)  # starts at the quote, in the middle of a value
    assert len(dbslow.tail(srv.log, dbslow.READ_MAX)[0]) == dbslow.READ_MAX
    d = cmd(capsys, "mariadb")
    assert d["cut"] and not VALUES.search(json.dumps(d))
    srv.log.write_text(text)
    whole = cmd(capsys, "mariadb")
    assert not whole["cut"] and whole["items"] == d["items"], "half a statement at the start must not hide the ones after it"


def test_a_log_that_grows_while_it_is_read_stays_within_the_limit(srv, monkeypatch):
    srv.log.write_text("x" * 100)
    real = os.fstat

    def and_grow(fd):
        st = real(fd)
        with open(srv.log, "a") as f:
            f.write("y" * 1000)
        return st

    monkeypatch.setattr(os, "fstat", and_grow)
    assert dbslow.tail(srv.log, 50) == ("x" * 50, True)


def test_a_log_cut_anywhere_shows_no_value():
    text = sample("slow-mariadb.txt")
    stop = text.index("root[root]")
    for at in range(0, stop, 7):
        for r in dbslow.entries(text[at:], cut=True):
            assert not VALUES.search(r["text"] or ""), (at, r["text"])
    for end in range(0, stop, 7):  # MariaDB is writing the last entry right now
        for r in dbslow.entries(text[:end]):
            assert not VALUES.search(r["text"] or ""), (end, r["text"])


def test_a_pipe_instead_of_the_log_does_not_hang(srv, capsys):
    maria(srv)
    os.mkfifo(srv.log)
    assert cmd(capsys, "mariadb")["state"] == "denied"


# ---------------------------------------------------------------- states


@pytest.mark.parametrize(
    "err, state",
    [
        ("ERROR 2002 (HY000): Can't connect to server on '127.0.0.1' (61)", "down"),
        ("ERROR 2003 (HY000): Can't connect to MySQL server on '127.0.0.1:3307' (61)", "down"),
        ('psql: error: connection to server at "127.0.0.1", port 5432 failed: Connection refused', "down"),
        ('psql: error: connection to server at "127.0.0.1", port 5432 failed: FATAL:  the database system is starting up', "down"),
        ("ERROR 1045 (28000): Access denied for user 'root'@'localhost' (using password: YES)", "denied"),
        ('psql: error: connection to server at "127.0.0.1", port 5432 failed: FATAL:  password authentication failed for user "dev"', "denied"),
        ("ERROR:  permission denied for view pg_stat_statements", "denied"),
    ],
)
def test_why_an_engine_cannot_be_read(srv, capsys, err, state):
    srv.fail = err
    for eng in ("mariadb", "mysql", "pgsql"):
        d = cmd(capsys, eng)
        assert (d["state"], d["items"], d["can_on"]) == (state, [], False)


def test_an_unknown_error_is_an_error_and_not_a_state(srv, capsys):
    srv.fail = "ERROR 1064: near 'budi'"
    with pytest.raises(SystemExit):
        cmd(capsys, "mysql")
    assert "budi" not in capsys.readouterr().err


@pytest.mark.parametrize("eng", ["mariadb", "mysql", "pgsql"])
def test_an_empty_answer_is_an_error_and_not_a_crash(srv, capsys, eng):
    for do in (None, "on", "clear"):
        with pytest.raises(SystemExit):
            cmd(capsys, eng, do, yes=True)
        assert "tidak bisa dibaca" in capsys.readouterr().err
    assert not srv.changes and not srv.restarts


def test_an_engine_without_its_program_is_missing_and_without_a_password_is_denied(srv, capsys, monkeypatch):
    def no_password(*a, **kw):
        raise dbcore.NoEngine("kata sandi root tidak ada")

    monkeypatch.setattr(dbslow, "my_run", no_password)
    assert cmd(capsys, "mysql")["state"] == "denied" and not capsys.readouterr().err
    monkeypatch.setitem(dbcore.ENG["mysql"], "bin", "/tidak/ada/")
    assert cmd(capsys, "mysql")["state"] == "missing"


def test_a_log_that_cannot_be_opened_says_so(srv, capsys, monkeypatch):
    maria(srv)

    def refuse(*a):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(dbslow, "tail", refuse)
    d = cmd(capsys, "mariadb")
    assert (d["state"], d["why"]) == ("denied", "file")


def test_mariadb_that_does_not_record(srv, capsys):
    for on, output in ((0, "FILE"), (1, "TABLE"), (1, "NONE")):
        maria(srv, on=on, output=output)
        d = cmd(capsys, "mariadb")
        assert (d["state"], d["can_on"], d["can_off"], d["restart"], d["threshold"]) == ("off", True, False, False, 0.5)
    dbcfg.MARIADB_FILE.write_text("[mysqld]\nlong_query_time = 2\n")
    assert cmd(capsys, "mariadb")["threshold"] == 2, "the limit that the owner chose is kept"


def test_mysql_whose_statistics_the_owner_turned_off(srv, capsys):
    for answer in ("[0, 3]", "[1, 2]"):
        srv.answers = [("setup_consumers", answer)]
        d = cmd(capsys, "mysql")
        assert (d["state"], d["why"], d["can_on"]) == ("off", "own", False)
        with pytest.raises(SystemExit):
            cmd(capsys, "mysql", "on", yes=True)
    assert not srv.changes and not srv.restarts


def test_the_states_of_postgresql(srv, capsys):
    pg(srv)
    d = cmd(capsys, "pgsql")
    assert (d["state"], d["can_on"], d["restart"], d["sites"]) == ("off", True, True, ["blog", "toko"])
    pg(srv, "auto_explain, pg_stat_statements")  # loaded by the owner, only the extension is missing
    d = cmd(capsys, "pgsql")
    assert (d["state"], d["can_on"], d["restart"], d["sites"]) == ("off", True, False, [])
    for kw in ({"ver": 12}, {"files": 0}):
        pg(srv, **kw)
        assert cmd(capsys, "pgsql")["state"] == "unsupported"
    pg(srv, "pg_stat_statements", made=1, source="/x/postgresql.conf")
    assert not cmd(capsys, "pgsql")["can_off"], "what the owner wrote in postgresql.conf is not ours to turn off"
    pg(srv, "pg_stat_statements", made=1, rows='["toko", "<insufficient privilege>", 1, 900, 900, 1, 1]')
    assert cmd(capsys, "pgsql")["state"] == "denied"


# ---------------------------------------------------------------- advice


@pytest.mark.parametrize(
    "text, count, read, sent, size, want",
    [
        ("SELECT a FROM t WHERE x = ?", 1, 50000, 3, None, "scan"),
        ("SELECT a FROM t JOIN u ON a = b", 2, 100000, 2, None, "scan"),
        ("SELECT a FROM t WHERE x = ?", 1, 50000, 40000, None, ""),  # it returns most of what it reads
        ("SELECT a FROM t WHERE x = ?", 100, 50000, 0, None, ""),  # 500 rows each time
        ("SELECT COUNT(*) FROM t", 1, 50000, 1, None, ""),  # nothing an index could narrow down
        (None, 1, 50000, 1, None, ""),
        ("SELECT a FROM t WHERE x = ?", 1, None, 3, 80 << 20, "data"),
        ("SELECT a FROM t WHERE x = ?", 1, None, 5000, 80 << 20, ""),
        ("SELECT a FROM t WHERE x = ?", 100, None, 3, 80 << 20, ""),
        ("SELECT a FROM t WHERE x = ?", 1, None, 3, None, ""),
    ],
)
def test_advice_only_with_proof(text, count, read, sent, size, want):
    assert dbslow.hint(dbslow._row("toko", text, count, 900, 900, read=read, sent=sent, bytes=size)) == want


# ---------------------------------------------------------------- turning on, off, emptying


def test_looking_changes_nothing(srv, capsys):
    maria(srv, on=0)
    cmd(capsys, "mariadb")
    pg(srv)
    cmd(capsys, "pgsql")
    cmd(capsys, "pgsql", as_json=False)
    srv.answers = [("setup_consumers", "[1, 3]")]
    cmd(capsys, "mysql")
    assert not srv.changes and not srv.restarts and not dbcfg.MARIADB_FILE.exists() and not srv.log.exists()


def test_mariadb_is_turned_on_and_off_without_a_restart(srv, capsys):
    maria(srv, on=0)
    dbcfg.MARIADB_FILE.write_text("[mysqld]\nmax_connections = 200\nlong_query_time = 2\n")
    assert "OK:" in cmd(capsys, "mariadb", "on")
    text = dbcfg.MARIADB_FILE.read_text()
    assert "max_connections = 200" in text and "slow_query_log = 1" in text and f"slow_query_log_file = {srv.log}" in text and "long_query_time = 2\n" in text
    assert f"SET GLOBAL slow_query_log_file='{srv.log}'; SET GLOBAL long_query_time=2; SET GLOBAL slow_query_log=1" in srv.changes[-1]
    assert srv.log.stat().st_mode & 0o777 == 0o600 and not srv.restarts
    maria(srv)
    cmd(capsys, "mariadb", "off")
    assert srv.changes[-1] == "SET GLOBAL slow_query_log=0;" and "slow_query_log = 0" in dbcfg.MARIADB_FILE.read_text() and not srv.restarts


def test_a_damaged_limit_never_reaches_the_server(srv, capsys):
    maria(srv, on=0)
    dbcfg.MARIADB_FILE.write_text("[mysqld]\nlong_query_time = 1; DROP DATABASE toko\n")
    cmd(capsys, "mariadb", "on")
    assert "long_query_time=0.5;" in srv.changes[-1] and "DROP" not in "".join(srv.sql)


def test_a_refusal_puts_the_settings_of_mariadb_back(srv, capsys, monkeypatch):
    maria(srv, on=0)
    dbcfg.MARIADB_FILE.write_text("[mysqld]\nmax_connections = 200\n")
    monkeypatch.setattr(dbslowset, "my_run", lambda sql, *a, **kw: done("FILE") if "SELECT" in sql else done(err="ERROR 1227", rc=1))
    with pytest.raises(SystemExit):
        cmd(capsys, "mariadb", "on")
    assert dbcfg.MARIADB_FILE.read_text() == "[mysqld]\nmax_connections = 200\n"


def test_an_own_log_output_is_not_overruled(srv, capsys):
    maria(srv, output="TABLE")
    with pytest.raises(SystemExit):
        cmd(capsys, "mariadb", "on")
    assert not dbcfg.MARIADB_FILE.exists() and "log_output" in capsys.readouterr().err


@pytest.fixture
def pgdata(srv, tmp_path, monkeypatch):
    conf = tmp_path / "postgresql.auto.conf"
    conf.write_text("work_mem = '8MB'\n")
    state = pg(srv, "auto_explain")
    srv.answers.insert(0, ("SHOW data_directory", str(tmp_path)))
    srv.wanted = lambda: [s for s in srv.sql if s.startswith("ALTER SYSTEM SET shared") or "RESET shared" in s]

    def restart(eng, svc):
        srv.restarts.append((eng, svc))
        state.loaded = ", ".join(re.findall(r"'([^']*)'", srv.wanted()[-1]))
        return done()

    monkeypatch.setattr(dbcfg, "restart_db", restart)
    return types.SimpleNamespace(conf=conf, state=state, before=conf.read_text())


def test_postgresql_says_what_a_restart_breaks_before_it_restarts(srv, pgdata, capsys):
    with pytest.raises(SystemExit):
        cmd(capsys, "pgsql", "on")
    io = capsys.readouterr()
    assert "dimulai ulang" in io.out and "blog, toko" in io.out and "--yes" in io.err and not srv.restarts and not srv.changes


def test_postgresql_keeps_the_libraries_of_the_owner(srv, pgdata, capsys):
    cmd(capsys, "pgsql", "on", yes=True)
    assert srv.wanted() == ["ALTER SYSTEM SET shared_preload_libraries = 'auto_explain', 'pg_stat_statements'"] and srv.restarts == [("pgsql", dbver.formula("pgsql"))]
    assert "CREATE EXTENSION" in srv.changes[-1] and "track_utility = off" in srv.changes[-1], "CREATE ROLE ... PASSWORD must not end up in the list"
    pgdata.state.made = 1
    cmd(capsys, "pgsql", "off", yes=True)
    assert srv.wanted()[-1] == "ALTER SYSTEM SET shared_preload_libraries = 'auto_explain'" and pgdata.state.loaded == "auto_explain"


def test_postgresql_goes_back_when_it_does_not_start(srv, pgdata, capsys, monkeypatch):
    def restart(eng, svc):
        srv.restarts.append(eng)
        if len(srv.restarts) == 1:
            pgdata.conf.write_text("shared_preload_libraries = 'rusak'\n")
        return done()

    monkeypatch.setattr(dbcfg, "restart_db", restart)
    with pytest.raises(SystemExit):
        cmd(capsys, "pgsql", "on", yes=True)
    assert "dikembalikan" in capsys.readouterr().err and pgdata.conf.read_text() == pgdata.before and len(srv.restarts) == 2
    assert not any("CREATE EXTENSION" in s for s in srv.sql)


def test_turning_on_twice_does_nothing(srv, capsys):
    pg(srv, "pg_stat_statements", made=1)
    cmd(capsys, "pgsql", "on", yes=True)
    assert not srv.changes and not srv.restarts


def test_emptying_asks_first(srv, capsys):
    maria(srv)
    srv.log.write_text(sample("slow-mariadb.txt"))
    old, other = Path(f"{srv.log}.20260101-000000.gz"), srv.log.with_name("catatan.gz")
    old.write_bytes(b"x")
    other.write_bytes(b"x")
    size = srv.log.stat().st_size
    with pytest.raises(SystemExit):
        cmd(capsys, "mariadb", "clear")
    assert srv.log.stat().st_size == size and old.exists()
    cmd(capsys, "mariadb", "clear", yes=True)
    assert srv.log.stat().st_size == 0 and not old.exists() and other.exists()


def test_a_log_of_the_owner_is_never_emptied(srv, capsys, tmp_path):
    own = tmp_path / "punya-sendiri.log"
    own.write_text(sample("slow-mariadb.txt"))
    maria(srv, log=own)
    d = cmd(capsys, "mariadb")
    assert d["items"] and not d["can_clear"]
    with pytest.raises(SystemExit):
        cmd(capsys, "mariadb", "clear", yes=True)
    assert own.stat().st_size


@pytest.mark.parametrize("eng, want", [("mysql", "TRUNCATE TABLE performance_schema.events_statements_summary_by_digest"), ("pgsql", "SELECT pg_stat_statements_reset()")])
def test_emptying_the_statistics(srv, capsys, eng, want):
    pg(srv, "pg_stat_statements", made=1)
    srv.answers.append(("setup_consumers", "[1, 3]"))
    cmd(capsys, eng, "clear", yes=True)
    assert srv.changes[-1] == want


@pytest.mark.parametrize("do", ["on", "off", "clear"])
def test_nothing_can_be_changed_on_an_engine_that_is_down(srv, capsys, do):
    srv.fail = "ERROR 2002 (HY000): Can't connect to server on '127.0.0.1' (61)"
    for eng in ("mariadb", "mysql", "pgsql"):
        with pytest.raises(SystemExit):
            cmd(capsys, eng, do, yes=True)
        assert "mati" in capsys.readouterr().err
    assert not srv.changes and not dbcfg.MARIADB_FILE.exists()


# ---------------------------------------------------------------- the list in the terminal, and the old command


def test_the_list_in_the_terminal(srv, capsys):
    maria(srv)
    srv.log.write_text(sample("slow-mariadb.txt"))
    out = cmd(capsys, "mariadb", as_json=False)
    assert "SELECT * FROM `orders` WHERE `email` = ?" in out and "Saran:" in out and "40.000" in out and not VALUES.search(out)


def test_the_old_command_shows_the_same_list(srv, capsys):
    from labcli import cli

    maria(srv)
    srv.log.write_text(sample("slow-mariadb.txt"))
    cli.HANDLERS["dbcfg"](cli.build_parser().parse_args(["dbcfg", "slow", "mariadb"]))
    out = capsys.readouterr().out
    assert "SELECT * FROM `orders`" in out and not VALUES.search(out), "it used to print the log as it is"


# ---------------------------------------------------------------- which sites use an engine


def test_sites_of_an_engine(tmp_path, monkeypatch):
    from labcli import dbsites

    www, conf = tmp_path / "wwwroot", tmp_path / "sites"
    conf.mkdir()
    monkeypatch.setattr(core, "APPS_DIR", www)
    monkeypatch.setattr(core, "SITES", conf)
    laravel = lambda c, port, host="127.0.0.1": {".env": f"DB_CONNECTION={c}\nDB_HOST={host}\nDB_PORT={port}\nDB_PASSWORD=budi\n"}
    for name, files, on in (
        ("maria", laravel("mysql", 3306), True),
        ("my", laravel("mysql", 3307), True),
        ("pg", laravel("pgsql", 5432), True),
        ("jauh", laravel("pgsql", 5432, "203.0.113.9"), True),
        ("jeda", laravel("pgsql", 5432), False),
        ("url", {".env": 'DATABASE_URL="postgresql://toko:budi@localhost:5432/toko?schema=public"\n'}, True),
        ("wp", {"wp-config.php": "<?php\ndefine( 'DB_HOST', '127.0.0.1:3307' );\ndefine('DB_PASSWORD', 'budi');\n"}, True),
        ("wplama", {"wp-config.php": "<?php\n// define('DB_HOST', '127.0.0.1:3307');\ndefine('DB_HOST', 'localhost');\n"}, True),
        ("polos", {}, True),
    ):
        d = www / name
        (d / "public").mkdir(parents=True)
        for f, text in files.items():
            (d / f).write_text(text)
        (conf / f"{name}.conf{'' if on else '.disabled'}").write_text(f"server {{\n  root {d}/public;\n}}\n")
    app = www / "node"
    app.mkdir()
    (app / ".macpanel.json").write_text("{}")
    (app / ".env").write_text("DATABASE_URL=postgres://u:budi@127.0.0.1/x\n")
    (conf / "node.conf").write_text("server {\n  proxy_pass http://127.0.0.1:3000;\n}\n")
    assert dbsites.using("pgsql") == ["node", "pg", "url"]
    assert dbsites.using("mysql") == ["my", "wp"]
    assert dbsites.using("mariadb") == ["maria", "wplama"]
