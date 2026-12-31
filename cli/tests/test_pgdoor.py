"""The door of PostgreSQL that `macpanel isolate` closes: replication from this Mac without a password (pgdoor.py). Two servers of the test itself show that the door is
real, and that it is closed; the rest asks a stand-in."""

import os
import subprocess
from types import SimpleNamespace

import pytest
from labcli import dbswitch as sw
from labcli import dbver, isolate, pgdoor

HOMEBREW = """# TYPE  DATABASE        USER            ADDRESS                 METHOD
# "local" is for Unix domain socket connections only
local   all             all                                     trust
host    all             all             127.0.0.1/32            scram-sha-256
host    all             all             ::1/128                 scram-sha-256
# Allow replication connections from localhost, by a user with the replication privilege.
local   replication     all                                     trust
host    replication     all             127.0.0.1/32            trust
host    replication     all             ::1/128                 trust
"""
CLOSED = HOMEBREW.replace("127.0.0.1/32            trust", "127.0.0.1/32            scram-sha-256").replace("::1/128                 trust", "::1/128                 scram-sha-256")


@pytest.fixture
def server(tmp_path, monkeypatch):
    f = tmp_path / "pg_hba.conf"
    f.write_text(HOMEBREW)
    f.chmod(0o640)
    s = SimpleNamespace(file=f, asked=[], still="0", anybody="0", down=False)

    def run(sql, args=()):
        s.asked.append(sql)
        out = {"SHOW hba_file": str(f), pgdoor.STILL: s.still, pgdoor.ANYBODY: s.anybody}.get(sql, "t")
        return subprocess.CompletedProcess([], 2 if s.down else 0, "" if s.down else out + "\n", "")

    monkeypatch.setattr(pgdoor, "pg_run", run)
    return s


def kept(s):
    return [p for p in s.file.parent.iterdir() if p != s.file]


def test_only_replication_over_the_network_asks_for_a_password_now(server):
    assert pgdoor.close() is True
    assert server.file.read_text() == CLOSED and server.file.stat().st_mode & 0o777 == 0o640
    (old,) = kept(server)
    assert old.name.startswith("pg_hba.conf.bak.") and old.read_text() == HOMEBREW and old.stat().st_mode & 0o777 == 0o600
    assert "SELECT pg_reload_conf()" in server.asked
    assert pgdoor.close() is False and len(kept(server)) == 1, "done once"


@pytest.mark.parametrize(
    "line",
    ["hostssl replication all 0.0.0.0/0 trust", "host\treplication\trepl\t127.0.0.1\t255.255.255.255\ttrust", "  hostnossl  replication  all  samehost  trust  # sementara"],
)
def test_other_ways_of_writing_it(server, line):
    server.file.write_text(line + "\n")
    assert pgdoor.close() and server.file.read_text() == line.replace("trust", "scram-sha-256", 1) + "\n"


@pytest.mark.parametrize(
    "line",
    [
        "host all all 127.0.0.1/32 trust",
        "local replication all trust",
        "# host replication all 127.0.0.1/32 trust",
        "host replication trust 127.0.0.1/32 md5",
        "host replication all 127.0.0.1/32 reject",
    ],
)
def test_what_is_not_this_door_stays(server, line):
    server.file.write_text(line + "\n")
    assert pgdoor.close() is False and server.file.read_text() == line + "\n" and not kept(server)


def test_a_door_that_does_not_close_leaves_the_file_as_it_was(server):
    server.still = "1"  # a rule in a file that this one includes, or a mistake that was there already
    with pytest.raises(pgdoor.Failed):
        pgdoor.close()
    assert server.file.read_text() == HOMEBREW and server.asked[-1] == "SELECT pg_reload_conf()"


def test_a_server_that_does_not_answer_is_no_proof(server):
    server.down = True
    with pytest.raises(pgdoor.Failed):
        pgdoor.close()
    assert server.file.read_text() == HOMEBREW and not kept(server)


def test_only_a_site_that_may_use_postgresql_closes_it(server, tmp_path, capsys):
    site = lambda allow=(): {"ports": isolate.local_ports(tmp_path)[0], "allow": [{"kind": "port", "what": x} for x in allow]}
    (tmp_path / ".env").write_text("DB_CONNECTION=mysql\nDB_HOST=127.0.0.1\nDB_PORT=3306\nDB_DATABASE=toko\n")
    isolate.close_doors(site())
    assert server.asked == [] and server.file.read_text() == HOMEBREW
    isolate.close_doors(site(["5432"]))
    assert server.file.read_text() == CLOSED, "the owner allowed the port afterwards"
    server.file.write_text(HOMEBREW)
    (tmp_path / ".env").write_text("DB_CONNECTION=pgsql\nDB_HOST=127.0.0.1\nDB_PORT=5432\nDB_DATABASE=toko\n")
    isolate.close_doors(site())
    assert server.file.read_text() == CLOSED and "meminta kata sandi untuk replikasi" in capsys.readouterr().out
    server.anybody = "1"
    isolate.close_doors(site())
    assert "PERINGATAN: PostgreSQL di Mac ini menerima sambungan tanpa kata sandi" in capsys.readouterr().out
    server.down = True
    with pytest.raises(isolate.Unproven):
        isolate.close_doors(site())


# ---------------------------------------------------------------- a real server


@pytest.mark.macos
@pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="starts a PostgreSQL of its own: MACPANEL_DB_INTEGRATION=1")
def test_a_whole_server_cannot_be_copied_without_a_password_anymore(tmp_path, monkeypatch):
    i = sw.new_temp("pgsql", dbver.active("pgsql"))
    assert i.port != 5432
    try:
        sw.init_start(i)
        ask = lambda sql, args=(): subprocess.run(
            [f"{i.bin}psql", "-h", "127.0.0.1", "-p", str(i.port), "-U", "dev", "-d", "postgres", *args], input=sql, env={"PGPASSWORD": i.rootpw}, capture_output=True, text=True
        )
        monkeypatch.setattr(pgdoor, "pg_run", ask)
        f = next(iter(ask("SHOW hba_file", ["-At", "-X"]).stdout.split()))
        with open(f, "w") as fh:
            fh.write(HOMEBREW)
        ask("SELECT pg_reload_conf()", ["-At", "-X"])
        steal = lambda name, **env: subprocess.run(
            [f"{i.bin}pg_basebackup", "-h", "127.0.0.1", "-p", str(i.port), "-U", "dev", "-w", "-c", "fast", "-D", str(tmp_path / name)], env=env, capture_output=True, text=True, timeout=120
        )
        assert steal("sebelum").returncode == 0, "the door that Homebrew leaves open"
        assert pgdoor.close() is True
        r = steal("sesudah")
        assert r.returncode and "password" in r.stderr
        assert steal("dengan", PGPASSWORD=i.rootpw).returncode == 0, "with the password it works as before"
        assert ask("SELECT 1", ["-At", "-X"]).stdout.strip() == "1" and not pgdoor.lets_anybody_in()
    finally:
        sw.destroy_temp(i)
