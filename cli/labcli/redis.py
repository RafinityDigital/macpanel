"""lab redis: penelusur kunci Redis (argumen berupa list, tanpa shell)."""

import contextlib
import json
import os
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

from labcli.core import ENV, die

RCLI = "/opt/homebrew/bin/redis-cli"
PORT = 6379
REDIS_CONF = Path("/opt/homebrew/etc/redis.conf")
REDIS_ENV = Path.home() / ".config/macminiops/redis.env"
MARK_BEGIN = "# >>> macpanel requirepass (managed by: lab redis password) >>>"
MARK_END = "# <<< macpanel requirepass <<<"
BLOCK = re.compile(r"# >>> macpanel requirepass \([^)\n]*\) >>>\n.*?" + re.escape(MARK_END) + r"\n?", re.S)  # any wording: it used to be Indonesian


KEY_OK = re.compile(r"^(?!-)[\x21-\x7e]{1,200}\Z")  # sama dengan redisKeyRE di internal/redis


PAT_OK = re.compile(r"^[A-Za-z0-9:_.*?\-]{1,100}\Z")


MAX_KEYS = 200  # baris yang ditampilkan
SCAN_SECS = 20  # batas memindai; panel menunggu 40 detik


def read_password(path=None):
    """Kata sandi Redis dari berkas env (KEY=VALUE, 0600), atau None bila tidak ada."""
    p = Path(path) if path else REDIS_ENV
    try:
        for line in p.read_text().splitlines():
            m = re.match(r"^\s*REDIS_PASSWORD\s*=\s*(\S+)\s*$", line)
            if m:
                return m.group(1)
    except OSError:
        return None
    return None


def _env(pw=None):
    env = dict(os.environ)
    pw = pw if pw is not None else read_password()
    if pw:
        env["REDISCLI_AUTH"] = pw
    else:
        env.pop("REDISCLI_AUTH", None)
    return env


def _fail(r):
    msg = (r.stderr or r.stdout).decode("utf-8", "replace").strip()
    if "NOAUTH" in msg or "WRONGPASS" in msg:
        die("Redis meminta kata sandi tetapi ~/.config/macminiops/redis.env tidak ada atau salah. Periksa: lab redis password status")
    die(f"redis-cli gagal: {msg[-200:]}")


def _redis_cli(args, inp=None, timeout=10):
    """Keluaran mentah (byte) redis-cli. -e: tanpa ini ia keluar 0 walau servernya menolak (MISCONF saat disk penuh, LOADING setelah start)."""
    try:
        r = subprocess.run([RCLI, "-h", "127.0.0.1", "-p", str(PORT), *args], input=inp, capture_output=True, timeout=timeout, env=_env())
    except FileNotFoundError:
        die("redis-cli tidak ada di Mac ini. Pasang Redis dulu: brew install redis")
    except subprocess.TimeoutExpired:
        die(f"Redis tidak menjawab dalam {timeout} detik")
    if r.returncode:
        _fail(r)
    return r.stdout


def _parse(raw):
    """Jawaban --json. Isinya byte mentah, jadi yang bukan UTF-8 disimpan sebagai surrogate (bolak-balik tanpa kehilangan isi)."""
    try:
        return json.loads(raw.decode("utf-8", "surrogateescape"))
    except ValueError:
        die("jawaban Redis tidak terbaca: " + (raw[:80].decode("utf-8", "backslashreplace").strip() or "kosong"))


def call(db, *args, timeout=10):
    """Satu perintah; jawabannya str, int, list, atau None."""
    return _parse(_redis_cli(["-n", str(db), "-2", "--json", "-e", *args], timeout=timeout))


def _quote(b):
    return b'"' + b"".join(bytes([c]) if 32 <= c < 127 and c not in b'"\\' else b"\\x%02x" % c for c in b) + b'"'


def batch(db, cmds):
    """Banyak perintah lewat SATU proses (stdin), satu jawaban per baris. Argumennya byte apa saja, juga nama kunci biner."""
    if not cmds:
        return []
    out = _redis_cli(["-n", str(db), "-2", "--json"], inp=b"\n".join(b" ".join(map(_quote, c)) for c in cmds) + b"\n", timeout=20)
    rows = out.splitlines()
    if len(rows) != len(cmds) or any(r.startswith(b"error:") for r in rows):
        die("redis-cli gagal: " + (rows[-1].decode("utf-8", "replace") if rows else "tanpa jawaban")[-200:])
    return [_parse(r) for r in rows]


def raw(s):
    return s.encode("utf-8", "surrogateescape")


def shown(s):
    """Teks untuk ditampilkan: byte yang bukan UTF-8 menjadi \\xNN."""
    return raw(str(s)).decode("utf-8", "backslashreplace")


def info(db, section):
    """INFO <section> sebagai kamus. redis-cli mencetaknya apa adanya, juga dengan --json."""
    lines = _redis_cli(["-n", str(db), "-2", "-e", "INFO", section]).decode("utf-8", "replace").splitlines()
    return dict(ln.split(":", 1) for ln in lines if ":" in ln and not ln.startswith("#"))


# ---------------- kata sandi Redis ----------------


def conf_block(pw):
    return f"{MARK_BEGIN}\nrequirepass {pw}\n{MARK_END}\n"


def patch_conf(text, pw):
    """Kembalikan teks konfigurasi dengan blok requirepass kita dipasang (pw) atau dibuang (pw=None). Idempoten.
    Menolak bila ada `requirepass` aktif yang bukan milik kita: itu pengaturan manual pemilik, tidak boleh ditimpa diam-diam."""
    stripped = BLOCK.sub("", text)
    if re.search(r"(?m)^\s*requirepass\s+\S", stripped):
        raise ValueError("redis.conf sudah memuat requirepass yang diatur manual; hapus atau atur sendiri dulu")
    if not stripped.endswith("\n"):
        stripped += "\n"
    return stripped if pw is None else stripped + conf_block(pw)


def conf_managed(text):
    return bool(BLOCK.search(text))


def ping(pw=None, timeout=3):
    """'ok' bila PONG, 'noauth' bila Redis meminta kata sandi, 'down' bila tidak menjawab, 'wrong' bila sandi ditolak."""
    env = dict(os.environ)
    env.pop("REDISCLI_AUTH", None)
    if pw:
        env["REDISCLI_AUTH"] = pw
    try:
        r = subprocess.run([RCLI, "-h", "127.0.0.1", "-p", str(PORT), "ping"], capture_output=True, text=True, timeout=timeout, env=env)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return "down"
    out = (r.stdout + r.stderr).strip()
    if out.startswith("PONG"):
        return "ok"
    if "WRONGPASS" in out or "invalid password" in out.lower() or "AUTH failed" in out:
        return "wrong"
    if "NOAUTH" in out:
        return "noauth"
    return "down"


def restart_redis():
    r = subprocess.run(["/opt/homebrew/bin/brew", "services", "restart", "redis"], capture_output=True, text=True, env=ENV, timeout=60)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:])


def wait_for(state, pw=None, secs=20):
    end = time.time() + secs
    while time.time() < end:
        if ping(pw) == state:
            return True
        time.sleep(0.5)
    return False


def _write_env(path, pw):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(f"REDIS_PASSWORD={pw}\n")
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def _backup(conf):
    bak = conf.with_name(f"{conf.name}.bak.{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(conf, bak)
    os.chmod(bak, 0o600)
    return bak


def _put(path, text):
    """Ganti isi konfigurasi lewat berkas sementara; izin dan tautannya tetap. Disk penuh tidak boleh memotong redis.conf: Redis tidak naik lagi."""
    p = path.resolve()
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.write_text(text)
        os.chmod(tmp, p.stat().st_mode & 0o777)
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _rollback(conf, text, envp, env_raw, pw, restart):
    """Kembalikan konfigurasi dan berkas env, lalu nyalakan lagi. Mengembalikan kalimat untuk pesan galat."""
    if conf.read_text() != text:
        _put(conf, text)
    if env_raw is None:
        envp.unlink(missing_ok=True)
    elif envp.read_text() != env_raw:
        envp.write_text(env_raw)
    with contextlib.suppress(Exception):
        restart()
    if wait_for("ok", pw, 15):
        return "konfigurasi dikembalikan"
    return "konfigurasi dikembalikan, tetapi Redis BELUM menjawab (periksa: lab service list)"


def password_status(conf=None, envp=None):
    conf, envp = Path(conf or REDIS_CONF), Path(envp or REDIS_ENV)
    managed = conf_managed(conf.read_text()) if conf.exists() else False
    pw = read_password(envp)
    return {
        "managed": managed,
        "env_file": envp.exists(),
        "env_mode": oct(envp.stat().st_mode & 0o777) if envp.exists() else None,
        "with_password": ping(pw) if pw else None,
        "without_password": ping(None),
    }


def password_enable(conf=None, envp=None, restart=None):
    conf, envp, restart = Path(conf or REDIS_CONF), Path(envp or REDIS_ENV), restart or restart_redis
    old_text = conf.read_text()
    cur = read_password(envp)
    if conf_managed(old_text) and cur and ping(cur) == "ok" and ping(None) == "noauth":
        return "sudah aktif"
    pw = secrets.token_urlsafe(24)  # hanya A-Za-z0-9_-: aman di redis.conf tanpa tanda kutip
    new_text = patch_conf(old_text, pw)  # bisa ValueError bila ada requirepass manual: berhenti sebelum mengubah apa pun
    bak = _backup(conf)
    old_env = envp.read_text() if envp.exists() else None
    try:
        _write_env(envp, pw)
        _put(conf, new_text)
        restart()
        if not wait_for("ok", pw):
            raise RuntimeError("Redis tidak menjawab dengan kata sandi baru setelah restart")
        if ping(None) != "noauth":
            raise RuntimeError("Redis masih menerima koneksi tanpa kata sandi")
    except Exception as e:  # noqa: BLE001 - full rollback, whatever the cause
        back = _rollback(conf, old_text, envp, old_env, cur if conf_managed(old_text) else None, restart)
        die(f"gagal mengaktifkan kata sandi Redis, {back} (cadangan {bak.name}): {e}")
    return f"aktif (cadangan konfigurasi: {bak.name})"


def password_disable(conf=None, envp=None, restart=None):
    conf, envp, restart = Path(conf or REDIS_CONF), Path(envp or REDIS_ENV), restart or restart_redis
    old_text = conf.read_text()
    if not conf_managed(old_text):
        return "tidak aktif (tidak ada blok yang dikelola lab)"
    pw = read_password(envp)
    bak = _backup(conf)
    old_env = envp.read_text() if envp.exists() else None
    try:
        _put(conf, patch_conf(old_text, None))
        restart()
        if not wait_for("ok", None):
            raise RuntimeError("Redis tidak menjawab tanpa kata sandi setelah restart")
    except Exception as e:  # noqa: BLE001
        die(f"gagal menonaktifkan kata sandi Redis, {_rollback(conf, old_text, envp, old_env, pw, restart)}: {e}")
    envp.unlink(missing_ok=True)
    return f"nonaktif (cadangan konfigurasi: {bak.name})"


def password_cmd(a):
    from labcli import services

    if a.mode == "status":
        print(json.dumps(password_status(), indent=2))
        return
    if not REDIS_CONF.exists():
        die("Redis belum terpasang di Mac ini: brew install redis")
    if services.switched_off(services.BY_ID["redis"]):  # kata sandinya diuji pada Redis yang berjalan, dan yang di-Stop tidak dinyalakan dari sini
        die("Redis sedang dimatikan; nyalakan dulu: lab service start redis")
    try:
        msg = password_enable() if a.mode == "enable" else password_disable()
    except (ValueError, OSError) as e:
        die(str(e))
    print("OK:", msg)


def redis_cmd(a):
    if a.act == "password":
        return password_cmd(a)
    if not (0 <= a.db <= 15):
        die("db 0-15")
    if a.act == "info":
        n, m = call(a.db, "DBSIZE"), info(a.db, "memory")
        print(json.dumps(dict(dbsize=n, used_memory=m.get("used_memory_human", ""), maxmemory=m.get("maxmemory_human", ""), keyspace=info(a.db, "keyspace"))))
        return
    if a.act == "scan":
        return scan(a.db, a.arg or "*")
    if not KEY_OK.match(a.arg or ""):
        die("nama kunci tidak valid (ASCII tampak, maks 200)")
    if a.act == "del":
        print(f"OK: {call(a.db, 'DEL', a.arg)} kunci dihapus")
        return
    show(a.db, a.arg)


def scan(db, pat):
    if not PAT_OK.match(pat):
        die("pola: huruf, angka, : _ . - * ?")
    keys, cur, end = {}, "0", time.monotonic() + SCAN_SECS
    while True:
        cur, got = call(db, "SCAN", cur, "MATCH", pat, "COUNT", "5000")
        keys.update(dict.fromkeys(got))  # SCAN boleh menyebut kunci yang sama dua kali
        if cur == "0" or len(keys) > MAX_KEYS or time.monotonic() > end:
            break
    names = list(keys)[:MAX_KEYS]
    facts = batch(db, [[c, raw(k)] for k in names for c in (b"TYPE", b"TTL")])
    rows = [dict(key=shown(k), type=facts[2 * i], ttl=facts[2 * i + 1], ok=bool(KEY_OK.match(k))) for i, k in enumerate(names)]
    print(json.dumps(dict(keys=rows, more=cur != "0" or len(keys) > MAX_KEYS)))


def head(val, size, limit):
    """Awal sebuah nilai string. Potongannya tidak boleh jatuh di tengah satu huruf."""
    b = raw(val)
    if size > limit:
        for n in range(4):
            try:
                return b[: len(b) - n].decode("utf-8")
            except UnicodeDecodeError:
                continue
    return shown(val)


def show(db, key):
    kind, limit = call(db, "TYPE", key), 4096
    if kind == "none":
        die("kunci tidak ada")
    ttl, size, got = call(db, "TTL", key), 0, []
    if kind == "string":
        size = call(db, "STRLEN", key)
        got = [head(call(db, "GETRANGE", key, "0", str(limit - 1)), size, limit)]
    elif kind == "list":
        size, got = call(db, "LLEN", key), call(db, "LRANGE", key, "0", "99")
    elif kind == "set":
        size, got = call(db, "SCARD", key), call(db, "SRANDMEMBER", key, "100")
    elif kind == "zset":
        size, got = call(db, "ZCARD", key), call(db, "ZRANGE", key, "0", "99", "WITHSCORES")
    elif kind == "hash":  # HSCAN, bukan HGETALL: hash bisa berisi jutaan isian
        size, got = call(db, "HLEN", key), call(db, "HSCAN", key, "0", "COUNT", "100")[1][:200]
    else:
        got = [f"(tipe {kind} tidak ditampilkan)"]
    body = "\n".join(got if kind == "string" else map(shown, got))
    print(json.dumps(dict(key=key, type=kind, ttl=ttl, size=size, value=body[:8192], truncated=len(body) > 8192 or size > (limit if kind == "string" else 100))))
