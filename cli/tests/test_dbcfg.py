"""`macpanel dbcfg set`: a valid value must be saved, and a failed one must really be rolled back. Redis and MariaDB are fakes: they read the configuration files
that the code writes, refuse to start when such a file is damaged or its `include` is missing, and answer CONFIG GET like the real ones."""

import json
import os
import subprocess
import types

import pytest
from labcli import dbcfg as G


class Redis:
    """Fake Redis: `up` only when redis.conf and every `include` can be read (the real one: "Fatal error, can't open config file")."""

    def __init__(self, conf, password=None):
        self.conf, self.password, self.up, self.refuse, self.restarts, self.tmp = conf, password, True, None, 0, conf.parent

    def values(self):
        v = {"maxmemory": "0", "maxmemory-policy": "noeviction", "appendonly": "no", "save": "3600 1 300 100 60 10000"}

        def read(p):
            for ln in p.read_text().splitlines():
                k, _, x = ln.strip().partition(" ")
                if k == "include":
                    read(type(p)(x))
                elif k in v:
                    v[k] = x.strip().strip('"')

        read(self.conf)
        return v

    def restart(self):
        self.restarts += 1
        try:
            v = self.values()
        except FileNotFoundError:
            self.up = False
            return
        self.up = not (self.refuse and self.refuse(v))

    def cli(self, cmd, env):
        done = lambda rc, out: subprocess.CompletedProcess(cmd, rc, out, "")
        if not self.up:
            return done(1, "")
        if self.password and env.get("REDISCLI_AUTH") != self.password:
            return done(0, "NOAUTH Authentication required.\n")
        k = cmd[-1]
        return done(0, f"{k}\n{self.values()[k]}\n")


@pytest.fixture
def redis(tmp_path, monkeypatch):
    conf = tmp_path / "redis.conf"
    conf.write_text("bind 127.0.0.1\n")
    r = Redis(conf)

    def sh(cmd, **kw):
        if "redis-cli" in cmd[0]:
            return r.cli(cmd, kw.get("env") or {})
        assert cmd[1:3] == ["services", "restart"], cmd
        r.restart()
        return subprocess.CompletedProcess(cmd, 0, "", "")

    class Sock:
        def close(self):
            pass

    def connect(addr, timeout=None):
        if not r.up:
            raise ConnectionRefusedError
        return Sock()

    monkeypatch.setattr(G, "REDIS_CONF", conf)
    monkeypatch.setattr(G, "REDIS_INC", tmp_path / "redis.d/macpanel.conf")
    monkeypatch.setattr(G, "sh", sh)
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.socket, "create_connection", connect)
    monkeypatch.setattr(G, "switched_off", lambda eng: False)
    monkeypatch.setattr(G, "HOME", tmp_path)
    return r


def put(*pairs, engine="redis"):
    G.dbcfg(types.SimpleNamespace(engine=engine, act="set", pairs=list(pairs)))


def shown(capsys):
    capsys.readouterr()
    G.dbcfg(types.SimpleNamespace(engine="redis", act="get"))
    return {k["key"]: (k["value"], k["live"]) for k in json.loads(capsys.readouterr().out)["keys"]}


def test_turning_redis_snapshots_off_works(redis):
    """CONFIG GET save answers with an EMPTY value when snapshots are off. That used to be read as "did not start", so a valid value was always rolled back."""
    put("save=off")
    assert redis.up and redis.values()["save"] == ""


def test_snapshots_stay_off_when_another_setting_is_saved(redis, capsys):
    put("save=off")
    put("maxmemory=256mb")
    assert redis.values() == {"maxmemory": "256mb", "maxmemory-policy": "noeviction", "appendonly": "no", "save": ""}
    assert shown(capsys)["save"][0] == "off", "the form must show the saved value"


def test_default_snapshots_are_shown_as_default(redis, capsys):
    put("save=default")
    assert shown(capsys)["save"][0] == "default"


def test_settings_can_be_saved_when_redis_has_a_password(redis, monkeypatch):
    from labcli import redis as R

    redis.password = "sandi"
    monkeypatch.setattr(R, "REDIS_ENV", redis.tmp / "redis.env")
    (redis.tmp / "redis.env").write_text("REDIS_PASSWORD=sandi\n")
    put("maxmemory=256mb")
    assert redis.up and redis.values()["maxmemory"] == "256mb"


def test_a_failed_first_change_brings_redis_back(redis, capsys):
    """First time: the panel's file does not exist yet. The rollback used to delete the file but leave the include line, so Redis could not start again."""
    redis.refuse = lambda v: v["maxmemory"] != "0"
    before = redis.conf.read_text()
    with pytest.raises(SystemExit):
        put("maxmemory=1mb")
    assert redis.up, "Redis is down after the setting was rolled back"
    assert redis.conf.read_text() == before and "dikembalikan" in capsys.readouterr().err


def test_a_failed_later_change_brings_the_previous_values_back(redis):
    put("maxmemory=256mb")
    redis.refuse = lambda v: v["maxmemory"] == "1mb"
    with pytest.raises(SystemExit):
        put("maxmemory=1mb")
    assert redis.up and redis.values()["maxmemory"] == "256mb"


def test_it_says_so_when_the_service_stays_down_after_the_rollback(redis, capsys):
    redis.refuse = lambda v: True
    with pytest.raises(SystemExit):
        put("maxmemory=256mb")
    err = capsys.readouterr().err
    assert "masih mati" in err, f"layanan mati, tetapi pesannya: {err!r}"


def test_a_restart_that_times_out_still_rolls_back(redis, monkeypatch):
    real, n = G.restart_db, []

    def flaky(eng, svc):
        n.append(1)
        if len(n) == 1:
            raise subprocess.TimeoutExpired("brew", 100)
        return real(eng, svc)

    monkeypatch.setattr(G, "restart_db", flaky)
    before = redis.conf.read_text()
    with pytest.raises(SystemExit):
        put("maxmemory=256mb")
    assert redis.conf.read_text() == before and len(n) == 2


@pytest.mark.parametrize("victim", ["macpanel.conf", "redis.conf"])
def test_a_full_disk_changes_nothing(redis, monkeypatch, capsys, victim):
    """The include line must not be there without its file: the running Redis would refuse to start at the next restart."""
    from pathlib import Path

    before, real = redis.conf.read_text(), Path.write_text

    def write(self, data, *a, **kw):
        if victim in self.name:
            real(self, data[:5])
            raise OSError(28, "No space left on device")
        return real(self, data, *a, **kw)

    monkeypatch.setattr(Path, "write_text", write)
    with pytest.raises(SystemExit):
        put("maxmemory=256mb")
    assert redis.conf.read_text() == before and not (redis.tmp / "redis.d/macpanel.conf").exists() and redis.restarts == 0
    assert "No space left" in capsys.readouterr().err


def test_a_refused_restart_is_not_success(redis, monkeypatch, capsys):
    """brew refuses the restart, the old server keeps answering with the old value: that is not "OK"."""
    monkeypatch.setattr(G, "restart_db", lambda eng, svc: subprocess.CompletedProcess([], 1, "", "Error: brew sedang dipakai proses lain"))
    before = redis.conf.read_text()
    with pytest.raises(SystemExit):
        put("maxmemory=256mb")
    err = capsys.readouterr().err
    assert redis.conf.read_text() == before and not (redis.tmp / "redis.d/macpanel.conf").exists() and "sedang dipakai" in err


@pytest.fixture
def maria(tmp_path, monkeypatch):
    d = tmp_path / "mariadb"
    (d / "my.cnf.d").mkdir(parents=True)
    (d / "my.cnf").write_text("[mysqld]\nport = 3306\n")
    s = types.SimpleNamespace(up=True, dir=d, restarts=0, bad=lambda text: False)
    f = d / "my.cnf.d/20-macpanel.cnf"

    def restart(eng, svc):
        s.restarts += 1
        s.up = not s.bad(f.read_text() if f.exists() else "")
        return subprocess.CompletedProcess([], 0, "", "")

    def connect(addr, timeout=None):
        if not s.up:
            raise ConnectionRefusedError
        return types.SimpleNamespace(close=lambda: None)

    monkeypatch.setattr(G, "MARIADB_DIR", d)
    monkeypatch.setattr(G, "MARIADB_FILE", f)
    monkeypatch.setattr(G, "restart_db", restart)
    monkeypatch.setattr(G, "switched_off", lambda eng: False)
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G.socket, "create_connection", connect)
    monkeypatch.setattr(G, "my_live", lambda eng, k: "1" if s.up else None)
    s.file = f
    return s


def test_mariadb_goes_back_when_a_value_stops_it_from_starting(maria, capsys):
    put("max_connections=200", engine="mariadb")
    before = maria.file.read_text()
    maria.bad = lambda t: "8192M" in t
    with pytest.raises(SystemExit):
        put("innodb_buffer_pool_size=8192M", engine="mariadb")
    assert maria.up and maria.file.read_text() == before and "dikembalikan" in capsys.readouterr().err


@pytest.mark.parametrize("pair", ["max_connections=9", "max_connections=200\n", "innodb_buffer_pool_size=1T", "innodb_buffer_pool_size=64M\n", "port=1", "max_connections"])
def test_bad_values_change_nothing(maria, pair):
    with pytest.raises(SystemExit):
        put(pair, engine="mariadb")
    assert not maria.file.exists() and maria.restarts == 0


def test_backups_of_the_settings_file_do_not_pile_up(redis):
    for i in range(12):
        put(f"maxmemory={i + 1}mb")
        for f in redis.tmp.glob("redis.d/*.bak.*"):  # backup names go down to the second; give unique names so that they do not overwrite each other
            if len(f.name.split(".")[-1]) == 15:
                os.rename(f, f"{f}{i:02d}")
    assert len(list(redis.tmp.glob("redis.d/*.bak.*"))) <= 5


# ---------------------------------------------------------------- the slow query log of MySQL


@pytest.fixture
def mysql(tmp_path, monkeypatch):
    """MySQL that reads its settings file at every start, with 10 seconds as its own limit."""
    s = types.SimpleNamespace(file=tmp_path / "my.cnf.d/20-macpanel.cnf", log=tmp_path / "var/macpanel-slow.log", modes=[], live={})

    def start(*a):
        kv = dict(ln.split(" = ", 1) for ln in s.file.read_text().splitlines() if " = " in ln) if s.file.exists() else {}
        s.live = {"slow_query_log": "0", "long_query_time": "10", "slow_query_log_file": "/lain/mac-slow.log", **kv}
        s.modes.append(oct(s.log.stat().st_mode & 0o777) if s.log.exists() else None)
        return subprocess.CompletedProcess([], 0, "", "")

    start()
    s.modes.clear()
    monkeypatch.setattr(G, "MYSQL_FILE", s.file)
    monkeypatch.setattr(G, "MYSQL_SLOW", str(s.log))
    monkeypatch.setattr(G, "restart_db", lambda eng, svc: start())
    monkeypatch.setattr(G, "switched_off", lambda eng: False)
    monkeypatch.setattr(G, "_answers", lambda port: True)
    monkeypatch.setattr(G, "my_live", lambda eng, k: s.live.get(k, "1"))
    return s


def settings(capsys, engine):
    capsys.readouterr()
    G.dbcfg(types.SimpleNamespace(engine=engine, act="get"))
    return {k["key"]: k for k in json.loads(capsys.readouterr().out)["keys"]}


def test_the_log_of_mysql_starts_with_a_limit_that_is_said(mysql, capsys):
    """MySQL itself waits for 10 seconds, which records nearly nothing. The log is there before MySQL opens it, closed to everybody else."""
    put("slow_query_log=1", engine="mysql")
    text = mysql.file.read_text()
    assert "slow_query_log = 1" in text and "long_query_time = 0.5" in text and f"slow_query_log_file = {mysql.log}" in text
    assert "long_query_time=0.5" in capsys.readouterr().out and mysql.modes == ["0o600"]


def test_a_log_that_was_open_to_the_group_is_closed(mysql):
    mysql.log.parent.mkdir()
    mysql.log.write_text("")
    mysql.log.chmod(0o640)
    put("slow_query_log=1", engine="mysql")
    assert mysql.modes == ["0o600"]


@pytest.mark.parametrize("saved, want", [("2", "2"), ("0", "0.5"), ("0.0", "0.5"), ("99", "0.5")])
def test_the_limit_of_the_owner_is_kept_unless_it_records_everything(mysql, capsys, saved, want):
    mysql.file.parent.mkdir()
    mysql.file.write_text(f"[mysqld]\nlong_query_time = {saved}\n")
    assert settings(capsys, "mysql")["long_query_time"]["default"] == want, "the form shows it before it is saved"
    put("slow_query_log=1", engine="mysql")
    assert f"long_query_time = {want}\n" in mysql.file.read_text()


@pytest.mark.parametrize("engine", ["mysql", "mariadb"])
@pytest.mark.parametrize("value", ["0", "0.0", "00", "0.05", "-1", "61", "60.1", "1e1", "0,5", "\u0661", "1\n", ""])
def test_a_limit_that_fills_the_disk_or_means_nothing_is_refused(mysql, maria, engine, value):
    with pytest.raises(SystemExit):
        put(f"long_query_time={value}", engine=engine)
    assert not mysql.file.exists() and not maria.file.exists() and not mysql.modes and not maria.restarts


def test_another_setting_leaves_the_recording_as_it_is(mysql):
    put("max_connections=200", engine="mysql")
    assert "slow_query_log" not in mysql.file.read_text() and "long_query_time" not in mysql.file.read_text() and not mysql.log.exists()
    put("slow_query_log=1", "long_query_time=3", engine="mysql")
    put("max_connections=300", engine="mysql")
    assert "slow_query_log = 1" in mysql.file.read_text() and "long_query_time = 3" in mysql.file.read_text()
    put("slow_query_log=0", engine="mysql")
    text = mysql.file.read_text()
    assert "slow_query_log = 0" in text and "slow_query_log_file" not in text and "long_query_time = 3" in text


def test_the_form_knows_which_file_mysql_writes(mysql, capsys):
    assert settings(capsys, "mysql")["slow_query_log"]["file"] == str(mysql.log)
    mysql.live["slow_query_log"] = "1"  # turned on in a file of the owner
    assert settings(capsys, "mysql")["slow_query_log"]["file"] == "/lain/mac-slow.log"


def test_a_log_that_cannot_be_made_changes_nothing(mysql, capsys):
    mysql.log.parent.write_text("")  # a file where its folder should be
    with pytest.raises(SystemExit):
        put("slow_query_log=1", engine="mysql")
    assert not mysql.file.exists() and not mysql.modes and "Tidak ada yang diubah" in capsys.readouterr().err


def test_the_recording_of_mariadb_has_one_place(maria, capsys):
    """`db slow` turns it on without a restart; a second way in would restart MariaDB for it."""
    for v in "01":
        with pytest.raises(SystemExit):
            put(f"slow_query_log={v}", "max_connections=200", engine="mariadb")
        assert "macpanel db slow mariadb" in capsys.readouterr().err
    assert not maria.file.exists() and not maria.restarts


def test_other_settings_of_mariadb_keep_its_recording(maria, monkeypatch, tmp_path):
    monkeypatch.setattr(G, "MARIADB_SLOW", str(tmp_path / "var/macpanel-slow.log"))
    maria.file.write_text("[mysqld]\nslow_query_log = 1\nlong_query_time = 2\n")
    put("max_connections=200", engine="mariadb")
    text = maria.file.read_text()
    assert "slow_query_log = 1" in text and "long_query_time = 2" in text and "slow_query_log_file = " in text
