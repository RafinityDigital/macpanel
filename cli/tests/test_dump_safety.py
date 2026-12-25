"""An SQL dump is a file from outside: it must not run anything on this Mac, and valid content must not be refused or changed.

The first layer is the scanner (refuses before the database is touched), the second is the client itself (`\\restrict`, `--binary-mode`). The last test uses
the real `psql` against a fake server, without a database.
"""

import gzip
import os
import re
import socket
import struct
import subprocess
import threading
from pathlib import Path

import pytest
from labcli import db, dbcore, restoredb


def clean(eng, text):
    return b"".join(db.clean_iter(text.encode().splitlines(keepends=True), eng)).decode()


def put(tmp_path, data):
    f = tmp_path / "toko-pgsql-20260101-000000.sql.gz"
    f.write_bytes(gzip.compress(data if isinstance(data, bytes) else data.encode()))
    return f


# ---------------------------------------------------------------- what must be refused

PG_BAD = [
    "\\! touch x\n",
    "\\t `touch x`\n",
    "\\f `touch x`\n",
    "SELECT 1; \\x `touch x`\n",
    "SELECT 1 \\bind `touch x`\n;\n",
    "\\restrict `touch${IFS}x`\n",
    "\\unrestrict `touch${IFS}x`\n",
    "SELECT '\nCOPY t FROM stdin;\n';\\t `touch x`\n",  # COPY inside a string is not the start of table data
    "SELECT $a$ $b$ ' $a$; \\t `touch x`\n",
    "/* /* */ ' */ \\t `touch x`\n",
    "SELECT E'\\'' ; \\t `touch x`\n",
    'SELECT 1 AS "\'"; \\t `touch x`\n',
    "COPY t FROM stdin;\nsatu\n\\.\n\\t `touch x`\n",
    "copy t (a)\n from stdin with (format csv);\nsatu'\n\\.\n\\! touch x\n",
    "\\connect lain\n",
]


@pytest.mark.parametrize("text", PG_BAD)
def test_psql_commands_are_refused_before_loading(text):
    with pytest.raises(db.Reject):
        clean("pgsql", text)


@pytest.mark.parametrize("text", ["\\! touch x\n", "system touch x\n", "SELECT 1;\n  SOURCE /x\n", "\\. /x\n", "tee /x\n", "DELIMITER ;;\nSELECT 1 ;;\nconnect a b\n"])
def test_mysql_commands_are_refused_before_loading(text):
    with pytest.raises(db.Reject):
        clean("mysql", text)


# ---------------------------------------------------------------- what must pass unchanged

PG_OK = [
    "CREATE TABLE t (kode text CONSTRAINT c CHECK ((kode ~ '^\\d{4}$'::text)));\n",
    "CREATE FUNCTION f(x text) RETURNS text LANGUAGE sql AS $_$\n SELECT regexp_replace($1, '\\s+', ' ')\n$_$;\n",
    "INSERT INTO t VALUES ('C:\\Users\\data', E'a\\'b\\\\');\n",
    "COPY t FROM stdin;\npakai `ls`\\tlalu\\n\\\\! x\nGRANT ini isi baris\n\\N\n\\.\nSELECT 1;\n",
    "CREATE FUNCTION g() RETURNS void LANGUAGE plpgsql AS $$\nBEGIN\n  PERFORM 1;\nGRANT SELECT ON t TO PUBLIC;\nALTER TABLE t OWNER TO x;\nEND $$;\n",
    "INSERT INTO t VALUES ('baris satu;\nREVOKE bukan perintah\n\\section{judul}');\n",
    "SELECT date'2026-01-01', a$b$c, 1 -- it's \\d\n;\n",
]


@pytest.mark.parametrize("text", PG_OK)
def test_ordinary_postgres_content_is_unchanged(text):
    assert clean("pgsql", text) == text


MY_OK = [
    "DELIMITER ;;\nCREATE TRIGGER a BEFORE INSERT ON b FOR EACH ROW\nBEGIN\n  INSERT INTO c(\n    source_id,\n    system_name) VALUES (1, 'x');\nEND ;;\nDELIMITER ;\n",
    "CREATE TABLE t (\n  source varchar(20),\n  system text\n);\n",
    "CREATE FUNCTION f(x TEXT) RETURNS INT DETERMINISTIC\nRETURN x REGEXP '^[0-9]+\\.[0-9]+$';\n",
    "/*M!999999\\- enable the sandbox mode */ \nSELECT 1;\n",
    "INSERT INTO t VALUES ('DEFINER=`a`@`b`','a\\\\!b');\n",
]


@pytest.mark.parametrize("text", MY_OK)
def test_ordinary_mysql_content_is_unchanged(text):
    assert clean("mysql", text) == text


def test_statements_that_need_more_rights_are_removed_completely():
    out = clean(
        "pgsql",
        "\\restrict AbC1\nALTER TABLE t OWNER TO x;\nGRANT SELECT\n  ON t\n  TO x;\nALTER DEFAULT PRIVILEGES FOR ROLE a IN SCHEMA public GRANT SELECT ON TABLES TO b;\nSELECT 1;\n\\unrestrict AbC1\n",
    )
    assert out.split() == ["SELECT", "1;"] and out.count("\n") == 8, "the line numbers in psql error messages must still match"


def test_a_statement_after_a_grant_on_the_same_line_is_not_lost():
    assert "CREATE TABLE t(x int);" in clean("pgsql", "GRANT SELECT ON a TO b; CREATE TABLE t(x int);\n")


def test_windows_line_endings_do_not_become_part_of_the_delimiter():
    assert clean("mysql", "DELIMITER ;;\r\nSELECT 'a\r\nb' ;;\r\nDELIMITER ;\r\n") == "DELIMITER ;;\nSELECT 'a\r\nb' ;;\r\nDELIMITER ;\n"


def test_a_very_long_line_is_not_cut_inside_a_command(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "CHUNK", 16)
    for pad in range(20):
        with pytest.raises(db.Reject):
            list(db.clean_lines(put(tmp_path, "SELECT E'" + "a" * pad + "\\'' ; \\t `touch x`\n"), "pgsql"))
        text = "SELECT E'" + "a" * pad + "\\' \\d', '''\\s';\n"
        assert b"".join(db.clean_lines(put(tmp_path, text), "pgsql")).decode() == text


@pytest.mark.parametrize("cut", ["potong", "rusak"])
def test_a_damaged_dump_is_a_message_not_a_traceback(tmp_path, capsys, cut):
    f = put(tmp_path, os.urandom(200_000).hex())
    b = bytearray(f.read_bytes())
    if cut == "potong":
        b = b[: len(b) // 2]
    else:
        b[len(b) // 2 : len(b) // 2 + 400] = b"\xff" * 400
    f.write_bytes(b)
    with pytest.raises(SystemExit):
        db.scan_dump(f, "pgsql")
    assert "tidak bisa dibaca" in capsys.readouterr().err


def test_markers_inside_a_function_do_not_split_the_backup(tmp_path):
    body = "CREATE FUNCTION f() RETURNS void LANGUAGE plpgsql AS $$\nBEGIN\n/*\nCOPY x FROM stdin;\n\\connect lain\n*/\nEND $$;\n"
    f = put(tmp_path, f"\\connect toko\nCREATE TABLE a (x int);\n{body}CREATE TABLE b (x int);\n\\connect lain\nCREATE TABLE c (x int);\n")
    assert {k: v["tables"] for k, v in restoredb.databases(f, "pgsql").items()} == {"toko": 2, "lain": 1}


# ---------------------------------------------------------------- second layer: the client


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Fake database client: records its arguments and its input."""
    exe = tmp_path / "bin"
    exe.mkdir()
    for n in ("psql", "mysql", "mariadb"):
        (exe / n).write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {tmp_path}/args\ncat > {tmp_path}/in\n[ -f {tmp_path}/err ] && {{ cat {tmp_path}/err >&2; exit 3; }}\nexit 0\n')
        (exe / n).chmod(0o755)
    monkeypatch.setattr(db, "PG", f"{exe}/")
    for e in dbcore.ENG:
        monkeypatch.setitem(dbcore.ENG, e, dict(dbcore.ENG[e], bin=f"{exe}/"))
    calls = []
    monkeypatch.setattr(db, "my_run", lambda sql, args=(), eng="mysql": calls.append(sql) or subprocess.CompletedProcess([], 0, "1\n", ""))
    return tmp_path, calls


CRED = dict(DB_USERNAME="toko", DB_PASSWORD="x")


@pytest.mark.parametrize("eng", ["mysql", "mariadb"])
def test_the_mysql_client_runs_without_client_commands(client, eng):
    box, _ = client
    assert db.load_lines(eng, "toko", CRED, [b"SELECT 1;\n"]) == (0, "")
    args = (box / "args").read_text().split("\n")
    assert "--binary-mode" in args and "--local-infile=0" in args


def test_psql_is_locked_with_a_new_random_key_each_time(client):
    box, _ = client
    keys = set()
    for _ in range(2):
        assert db.load_lines("pgsql", "toko", CRED, [b"SELECT 1;\n"])[0] == 0
        m = re.fullmatch(r"\\restrict ([0-9a-f]{32})\nSELECT 1;\n", (box / "in").read_text())
        keys.add(m.group(1))
    assert len(keys) == 2


def test_an_old_psql_is_named_as_the_cause(client):
    box, _ = client
    (box / "err").write_text("invalid command \\restrict\n")
    rc, msg = db.load_lines("pgsql", "toko", CRED, [b"SELECT 1;\n"])
    assert rc and "terlalu lama" in msg


def test_the_server_setting_for_triggers_is_put_back_after_a_failure(client):
    """MySQL 8 with binlog refuses triggers and functions from a project user (ERROR 1419)."""
    box, calls = client
    (box / "err").write_text("ERROR 1064\n")
    assert db.load_lines("mysql", "toko", CRED, [b"x\n"])[0] == 3
    assert [c[-1] for c in calls if c.startswith("SET GLOBAL")] == ["1", "0"]
    calls.clear()
    db.load_lines("pgsql", "toko", CRED, [b"x\n"])
    assert calls == []


# ---------------------------------------------------------------- real psql, fake server


class FakePostgres(threading.Thread):
    """Just enough of protocol v3 for `psql` to run the file: every query is answered with success, and COPY ... FROM STDIN accepts the table data."""

    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.create_server(("127.0.0.1", 0))

    def run(self):
        msg = lambda t, body=b"": t + struct.pack("!i", len(body) + 4) + body
        ready = msg(b"Z", b"I")
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            r = c.makefile("rb")
            while True:
                n, code = struct.unpack("!ii", r.read(8))
                r.read(n - 8)
                if code == 196608:
                    break
                c.sendall(b"N")
            c.sendall(msg(b"R", struct.pack("!i", 0)) + msg(b"S", b"standard_conforming_strings\0on\0") + msg(b"S", b"client_encoding\0UTF8\0") + ready)
            while (t := r.read(1)) not in (b"", b"X"):
                body = r.read(struct.unpack("!i", r.read(4))[0] - 4)
                if t == b"Q" and re.match(rb"\s*COPY\b.*\bFROM\s+STDIN\b", body, re.I | re.S):
                    c.sendall(msg(b"G", struct.pack("!bhh", 0, 1, 0)))
                elif t in b"QcfS":
                    c.sendall(msg(b"C", b"SET\0") + ready)
            c.close()


PSQL = Path(dbcore.PG) / "psql"


@pytest.mark.skipif(not PSQL.exists(), reason="psql is not installed")
@pytest.mark.parametrize("text", PG_BAD)
def test_real_psql_runs_nothing_even_if_the_scanner_misses_it(tmp_path, monkeypatch, text):
    srv = FakePostgres()
    srv.start()
    for k, v in dict(PGPORT=str(srv.sock.getsockname()[1]), PGSSLMODE="disable", PGGSSENCMODE="disable").items():
        monkeypatch.setenv(k, v)
    mark = tmp_path / "JALAN"
    raw = [ln.replace(b"touch x", b"touch " + str(mark).encode()).replace(b"${IFS}x", b"${IFS}" + str(mark).encode()) for ln in text.encode().splitlines(keepends=True)]
    rc, _ = db.load_lines("pgsql", "toko", CRED, raw)  # the scanner is skipped on purpose
    srv.sock.close()
    assert not mark.exists() and rc != 0
