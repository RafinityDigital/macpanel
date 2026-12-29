"""Redis key browser (`macpanel redis info|scan|get|del`): binary values, odd key names, large databases, and a server that refuses.

`Cli` imitates redis-cli at the subprocess level; its behavior was recorded from redis-cli 8.12: without -e, a refusal by the server exits with code 0 and
goes to stdout; --raw separates elements with newlines without quoting; --json gives one JSON value with raw bytes. The tests marked live confirm this with
a real redis-server on a sandbox port.
"""

import fnmatch
import json
import re
import subprocess
import types

import pytest
from labcli import redis as R
from test_redis_password import live, sb  # noqa: F401 - fixture


def words(line):
    return [re.sub(rb"\\x([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), a or b) for a, b in re.findall(rb'"([^"]*)"|(\S+)', line)]


def dump(v):
    if isinstance(v, bytes):
        esc = {0x22: b'\\"', 0x5C: b"\\\\", 0x0A: b"\\n", 0x0D: b"\\r"}
        return b'"' + b"".join(esc.get(c) or (b"\\u%04x" % c if c < 32 else bytes([c])) for c in v) + b'"'
    if isinstance(v, list):
        return b"[" + b",".join(map(dump, v)) + b"]"
    return b"null" if v is None else str(v).encode()


def flat(v):
    if isinstance(v, list):
        return b"\n".join(map(flat, v))
    return b"" if v is None else v if isinstance(v, bytes) else str(v).encode()


class Cli:
    def __init__(self):
        self.data, self.refuse, self.calls, self.TimeoutExpired, self.scanned = {}, {}, 0, subprocess.TimeoutExpired, 0
        self.hang = self.missing = False

    def run(self, cmd, capture_output=True, text=False, timeout=None, env=None, input=None):
        self.calls += 1
        if self.missing:
            raise FileNotFoundError(2, "No such file or directory", cmd[0])
        if self.hang:
            raise subprocess.TimeoutExpired(cmd, timeout)
        i, js, e = 1, "--json" in cmd, "-e" in cmd
        while i < len(cmd) and cmd[i].startswith("-"):
            i += 2 if cmd[i] in ("-h", "-p", "-n") else 1
        todo = [[c if isinstance(c, bytes) else c.encode() for c in cmd[i:]]] if cmd[i:] else [words(ln) for ln in input.splitlines()]
        out, err, rc = b"", b"", 0
        for args in todo:
            bad = self.refuse.get(args[0].upper())
            if bad and e:
                err, rc = err + bad + b"\n", 1
            elif bad:
                out += bad + b"\n\n"
            else:
                v = self.reply(*args)
                out += (v if args[0].upper() == b"INFO" or not js else dump(v)) + b"\n" if isinstance(v, bytes) else (dump(v) if js else flat(v)) + b"\n"
        if text:
            out, err = out.decode("utf-8"), err.decode("utf-8")  # strict, like subprocess
        return subprocess.CompletedProcess(cmd, rc, out, err)

    def reply(self, name, *a):
        name = name.upper().decode()
        d = self.data
        if name == "DBSIZE":
            return len(d)
        if name == "INFO":
            return b"# Memory\r\nused_memory_human:1.12M\r\nmaxmemory_human:0B\r\n" if a[0] == b"memory" else b"# Keyspace\r\ndb0:keys=2,expires=0\r\n"
        if name == "SCAN":
            keys, cur, count = list(d), int(a[0]), int(a[a.index(b"COUNT") + 1])
            pat = a[a.index(b"MATCH") + 1].decode()
            part = keys[cur : cur + count]
            self.scanned += len(part)
            return [str(cur + count if cur + count < len(keys) else 0).encode(), [k for k in part if fnmatch.fnmatchcase(k.decode("latin-1"), pat)]]
        if name == "DEL":
            return int(d.pop(a[0], None) is not None)
        kind, v = d.get(a[0], (b"none", None))
        if name == "TYPE":
            return kind
        if name == "TTL":
            return -1 if a[0] in d else -2
        return {
            "STRLEN": lambda: len(v),
            "GETRANGE": lambda: v[int(a[1]) : int(a[2]) + 1],
            "LRANGE": lambda: v[:100],
            "LLEN": lambda: len(v),
            "SRANDMEMBER": lambda: v[:100],
            "SCARD": lambda: len(v),
            "ZRANGE": lambda: v[:200],
            "ZCARD": lambda: len(v) // 2,
            "HGETALL": lambda: v,
            "HSCAN": lambda: [b"0", v[: 2 * int(a[a.index(b"COUNT") + 1])]],
            "HLEN": lambda: len(v) // 2,
        }[name]()


@pytest.fixture
def cli(monkeypatch, tmp_path):
    c = Cli()
    monkeypatch.setattr(R, "subprocess", c)
    monkeypatch.setattr(R, "REDIS_ENV", tmp_path / "tidak-ada.env")
    return c


def run(capsys, act, arg=None, db=0):
    R.redis_cmd(types.SimpleNamespace(act=act, arg=arg, db=db))
    out = capsys.readouterr().out
    return json.loads(out) if act != "del" else out


# ---------------------------------------------------------------- the server refuses


def test_a_refused_delete_is_not_reported_as_done(cli, capsys):
    """Disk full: Redis refuses all writes (MISCONF). Before: "OK: MISCONF Redis is configured ... keys deleted", exit 0."""
    cli.data[b"a"] = (b"string", b"1")
    cli.refuse[b"DEL"] = b"MISCONF Redis is configured to save RDB snapshots, but it's currently unable to persist to disk."
    with pytest.raises(SystemExit) as e:
        run(capsys, "del", "a")
    out = capsys.readouterr()
    assert e.value.code and "OK" not in out.out and "MISCONF" in out.err and b"a" in cli.data


@pytest.mark.parametrize("act", ["info", "scan", "get"])
def test_a_redis_that_is_still_loading_gives_a_message(cli, capsys, act):
    for c in (b"DBSIZE", b"SCAN", b"TYPE"):
        cli.refuse[c] = b"LOADING Redis is loading the dataset in memory"
    with pytest.raises(SystemExit):
        run(capsys, act, "a")
    assert "LOADING" in capsys.readouterr().err


@pytest.mark.parametrize(("state", "want"), [("hang", "tidak menjawab"), ("missing", "brew install redis")])
@pytest.mark.parametrize("act", ["info", "scan", "get", "del"])
def test_no_answer_and_no_redis_are_messages_not_tracebacks(cli, capsys, act, state, want):
    setattr(cli, state, True)
    with pytest.raises(SystemExit):
        run(capsys, act, "a")
    assert want in capsys.readouterr().err


# ---------------------------------------------------------------- contents and names


def test_binary_values_can_be_viewed(cli, capsys):
    """Binary values are normal in Redis (igbinary, msgpack, gzip). One non-UTF-8 byte used to make the page answer "the key does not exist"."""
    cli.data[b"b"] = (b"string", b"\xff\xd8\x00a")
    v = run(capsys, "get", "b")
    assert v["size"] == 4 and v["value"].startswith("\\xff\\xd8") and v["truncated"] is False


def test_a_long_text_is_not_cut_inside_a_character(cli, capsys):
    cli.data[b"t"] = (b"string", ("a" + "é" * 3000).encode())
    v = run(capsys, "get", "t")
    assert v["truncated"] is True and v["value"] == "a" + "é" * 2047


def test_only_a_value_that_is_cut_is_called_partial(cli, capsys):
    cli.data[b"s"] = (b"string", b"x" * 150)
    cli.data[b"l"] = (b"list", [b"y"] * 101)
    assert run(capsys, "get", "s")["truncated"] is False, "150 bytes are shown in full; used to be called partial every time"
    assert run(capsys, "get", "l")["truncated"] is True


def test_one_odd_key_does_not_hide_the_others(cli, capsys):
    cli.data = {b"a": (b"string", b"1"), b"bin\xff\x00": (b"string", b"1"), b"dua\nbaris": (b"hash", [b"f", b"v"]), b"z": (b"list", [])}
    got = run(capsys, "scan")
    assert [(k["key"], k["type"]) for k in got["keys"]] == [("a", "string"), ("bin\\xff\x00", "string"), ("dua\nbaris", "hash"), ("z", "list")]
    assert [k["ok"] for k in got["keys"]] == [True, False, False, True], "names that cannot be sent back should be marked"


def test_a_huge_hash_is_not_read_whole(cli, capsys):
    cli.data[b"h"] = (b"hash", [x for i in range(50_000) for x in (b"f%d" % i, b"v")])
    real = cli.reply
    cli.reply = lambda name, *a: pytest.fail("HGETALL reads everything") if name.upper() == b"HGETALL" else real(name, *a)
    v = run(capsys, "get", "h")
    assert v["size"] == 50_000 and v["truncated"] is True and v["value"].splitlines()[:2] == ["f0", "v"]


# ---------------------------------------------------------------- large databases


def test_more_than_200_keys_says_there_are_more(cli, capsys):
    """350 keys used to show as 200 without any notice, because the scan itself was already complete."""
    cli.data = {b"k%d" % i: (b"string", b"") for i in range(350)}
    got = run(capsys, "scan")
    assert len(got["keys"]) == 200 and got["more"] is True
    cli.data = {b"k%d" % i: (b"string", b"") for i in range(200)}
    assert run(capsys, "scan")["more"] is False


def test_an_empty_result_has_no_rows(cli, capsys):
    """redis-cli --raw prints an empty array as one empty line: it used to show as one key without a name."""
    assert run(capsys, "scan") == dict(keys=[], more=False)
    cli.data = {b"a": (b"string", b"")}
    assert run(capsys, "scan", "zz*") == dict(keys=[], more=False)


def test_a_key_deep_in_a_large_database_is_found(cli, capsys):
    """The scan used to stop after 30 thousand keys: the result was empty although the key existed."""
    cli.data = {b"cache:%d" % i: (b"string", b"") for i in range(100_000)}
    cli.data[b"user:7"] = (b"string", b"x")
    got = run(capsys, "scan", "user:*")
    assert [k["key"] for k in got["keys"]] == ["user:7"] and got["more"] is False


def test_details_of_200_keys_do_not_need_400_processes(cli, capsys):
    cli.data = {b"k%d" % i: (b"string", b"") for i in range(200)}
    run(capsys, "scan")
    assert cli.calls <= 5, cli.calls


def test_ordinary_use_still_works(cli, capsys):
    cli.data = {b"s": (b"string", b"isi"), b"z": (b"zset", [b"a", b"1", b"b", b"2"]), b"e": (b"string", b"")}
    assert run(capsys, "info") == dict(dbsize=3, used_memory="1.12M", maxmemory="0B", keyspace={"db0": "keys=2,expires=0"})
    assert run(capsys, "get", "z")["value"] == "a\n1\nb\n2" and run(capsys, "get", "e")["value"] == ""
    assert run(capsys, "del", "s") == "OK: 1 kunci dihapus\n" and b"s" not in cli.data
    with pytest.raises(SystemExit):
        run(capsys, "get", "s")
    assert "kunci tidak ada" in capsys.readouterr().err


@live
def test_the_same_against_a_real_redis(sb, capsys):  # noqa: F811
    put = lambda *a: R.call(0, *a)
    put("SET", "teks", "é" * 10)
    put("SET", "penting", "1", "EX", "100")
    R.batch(0, [[b"SET", b"bin\xff\n", b"\xff\xd8\x00"], [b"SET", b"biner", b"\xff\x00a"], [b"HSET", b"h", b"f", b"baris\nbaru"]])
    got = {k["key"]: k for k in run(capsys, "scan")["keys"]}
    assert set(got) == {"teks", "penting", "bin\\xff\n", "biner", "h"} and 90 < got["penting"]["ttl"] <= 100 and got["h"]["type"] == "hash"
    assert run(capsys, "get", "teks")["value"] == "é" * 10 and run(capsys, "get", "biner")["value"] == "\\xff\x00a"
    assert run(capsys, "get", "h")["value"] == "f\nbaris\nbaru" and run(capsys, "info")["dbsize"] == 5 and run(capsys, "info")["used_memory"]
    assert run(capsys, "del", "teks") == "OK: 1 kunci dihapus\n"
    with pytest.raises(SystemExit):
        R.call(0, "PERINTAHNGAWUR")
    assert "ERR unknown command" in capsys.readouterr().err


# ---------------------------------------------------------------- password: full disk and broken files


@pytest.fixture
def conf(tmp_path, monkeypatch):
    c, e = tmp_path / "redis.conf", tmp_path / "redis.env"
    c.write_text("port 6379\n")
    c.chmod(0o644)
    monkeypatch.setattr(R, "wait_for", lambda state, pw=None, secs=20: True)
    monkeypatch.setattr(R, "ping", lambda pw=None, timeout=3: "ok" if pw else "noauth")
    return types.SimpleNamespace(conf=c, env=e)


@pytest.mark.parametrize("act", ["enable", "disable"])
def test_a_full_disk_never_truncates_redis_conf(conf, monkeypatch, act):
    from pathlib import Path

    if act == "disable":
        conf.conf.write_text("port 6379\n" + R.conf_block("lama"))
        conf.env.write_text("REDIS_PASSWORD=lama\n")
    before, real = conf.conf.read_text(), Path.write_text

    def full(self, data, *a, **k):
        if self.name.startswith("redis.conf"):
            real(self, data[:4])
            raise OSError(28, "No space left on device")
        return real(self, data, *a, **k)

    monkeypatch.setattr(Path, "write_text", full)
    monkeypatch.setattr(R.shutil, "copy2", lambda s, d: (_ for _ in ()).throw(OSError(28, "No space left on device")) if Path(d) == conf.conf else Path(d).write_bytes(Path(s).read_bytes()))
    with pytest.raises((SystemExit, OSError)):
        getattr(R, f"password_{act}")(conf.conf, conf.env, lambda: None)
    monkeypatch.undo()
    assert conf.conf.read_text() == before, "redis.conf was cut off: Redis cannot start again"
    assert conf.env.exists() == (act == "disable")


def test_a_damaged_env_file_does_not_stop_the_rollback(conf, monkeypatch, capsys):
    conf.env.write_text("rusak tanpa tanda sama dengan")
    before, restarts = conf.conf.read_text(), []

    def restart():
        restarts.append(1)
        if len(restarts) == 1:
            raise RuntimeError("brew menolak")

    with pytest.raises(SystemExit):
        R.password_enable(conf.conf, conf.env, restart)
    assert conf.conf.read_text() == before and len(restarts) == 2, "Redis must be started again with the old configuration"
    assert conf.env.read_text() == "rusak tanpa tanda sama dengan"


def test_it_says_so_when_redis_stays_down(conf, monkeypatch, capsys):
    monkeypatch.setattr(R, "wait_for", lambda *a, **k: False)
    with pytest.raises(SystemExit):
        R.password_enable(conf.conf, conf.env, lambda: None)
    assert "BELUM menjawab" in capsys.readouterr().err


def test_settings_keep_their_mode_and_link(conf, tmp_path):
    real = tmp_path / "asli/redis.conf"
    real.parent.mkdir()
    conf.conf.rename(real)
    conf.conf.symlink_to(real)
    R.password_enable(conf.conf, conf.env, lambda: None)
    assert conf.conf.is_symlink() and "requirepass" in real.read_text() and real.stat().st_mode & 0o777 == 0o644
