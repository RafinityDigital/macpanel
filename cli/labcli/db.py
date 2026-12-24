"""lab db: buat, hapus, dump, restore, daftar database (MariaDB, MySQL, PostgreSQL)."""

import contextlib
import gzip
import io
import itertools
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

from labcli.core import ROOT, die
from labcli.dbcore import (
    ENG,
    PG,
    PROJ,
    NoEngine,
    check_name,
    db_user,
    exists,
    is_my,
    load_root,
    my_run,
    pg_run,
    project_cred,
    user_exists,
    write_env_file,
)
from labcli.dbusers import purge_users

BK = ROOT / "backup/db"


def try_run(fn, *a, **kw):
    """Jalankan kueri; mesin yang belum dipasang menjadi None, supaya satu mesin tidak menggagalkan daftar mesin lain."""
    try:
        with contextlib.redirect_stderr(io.StringIO()):  # pesannya digantikan "(belum dipasang)"
            return fn(*a, **kw)
    except (NoEngine, FileNotFoundError):  # tanpa kata sandi, atau db.env sudah dipulihkan tetapi programnya belum dipasang
        return None


def cmd_list(a):
    for eng, g in ENG.items():
        print(g["label"] + ":")
        r = try_run(my_run, "SELECT schema_name FROM information_schema.schemata WHERE schema_name NOT IN ('information_schema','mysql','performance_schema','sys') ORDER BY 1", ["-N"], eng=eng)
        if r is None:
            print("  (belum dipasang)")
            continue
        print("  " + (r.stdout.strip().replace("\n", "\n  ") or "(kosong)") if not r.returncode else "  (tidak terjangkau: " + r.stderr.strip()[:80] + ")")
    print("PostgreSQL:")
    r = try_run(pg_run, "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname NOT IN ('postgres') ORDER BY 1", ["-At"])
    if r is None:
        print("  (belum dipasang)")
        return
    print("  " + (r.stdout.strip().replace("\n", "\n  ") or "(kosong)") if not r.returncode else r.stderr)


def db_sizes():
    """Ukuran tiap database per mesin dalam byte: {mariadb: {nama: byte}, mysql: {...}, pgsql: {...}}. Mesin yang tak terjangkau dilewati (bukan galat)."""
    out = {"mariadb": {}, "mysql": {}, "pgsql": {}}
    for eng in ENG:
        r = try_run(
            my_run,
            "SELECT table_schema, COALESCE(SUM(data_length + index_length), 0) FROM information_schema.tables "
            "WHERE table_schema NOT IN ('information_schema','mysql','performance_schema','sys') GROUP BY table_schema ORDER BY 1",
            ["-N", "-B"],
            eng=eng,
        )
        if r is None or r.returncode:
            continue
        for ln in r.stdout.splitlines():
            name, _, size = ln.partition("\t")
            if name and size.strip().isdigit():
                out[eng][name] = int(size)
    r = try_run(pg_run, "SELECT datname, pg_database_size(datname) FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres' ORDER BY 1", ["-At", "-F", "\t"])
    if r is not None and not r.returncode:
        for ln in r.stdout.splitlines():
            name, _, size = ln.partition("\t")
            if name and size.strip().isdigit():
                out["pgsql"][name] = int(size)
    return out


def cmd_sizes(a):
    import json

    print(json.dumps(db_sizes()))


def cmd_active(a):
    """Versi aktif per mesin (sumber: dbver). --bin/--formula/--version untuk skrip shell."""
    from labcli import dbver

    eng = a.engine
    if a.field == "bin":
        print(dbver.bindir(eng))
    elif a.field == "formula":
        print(dbver.formula(eng))
    elif a.field == "version":
        print(dbver.active(eng))
    elif a.field == "datadir":
        print(dbver.datadir(eng))
    else:
        for e in ("pgsql", "mariadb", "mysql"):
            print(f"{e:8} {dbver.label(e):16} {dbver.formula(e)}")


def cmd_create(a):
    n, eng = a.name, a.engine
    check_name(n)
    if exists(eng, n):
        die(f"database '{n}' sudah ada di {eng}")
    if user_exists(eng, n):  # tanpa ini CREATE USER gagal, lalu pembersihannya menghapus user lama itu
        die(f"user '{n}' sudah ada di {eng} (dipakai proyek lain atau dibuat sendiri); pilih nama database lain. Tidak ada yang diubah")
    pw = secrets.token_urlsafe(24).replace("-", "x").replace("_", "y")
    err = make_db(eng, n, n, pw)
    if err:
        cleanup(eng, n)
        die("gagal: " + err)
    kv = env_values(eng, n, n, pw)
    PROJ.mkdir(parents=True, exist_ok=True)
    os.chmod(PROJ, 0o700)
    write_env_file(PROJ / f"{n}.{eng}.env", kv)
    print(f"OK: {eng} database+user '{n}' dibuat. Kredensial: {PROJ}/{n}.{eng}.env (0600)")
    if a.env:
        write_env_file(a.env, kv, keep=3)
        print(f"DB_* ditulis ke {a.env} (0600). Pastikan file itu ada di .gitignore.")


def make_db(eng, n, user, pw):
    """Buat database dan penggunanya (hak hanya atas database itu). Mengembalikan pesan galat, kosong bila berhasil."""
    if is_my(eng):
        r = my_run(
            f"CREATE DATABASE `{n}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci; "
            f"CREATE USER '{user}'@'127.0.0.1' IDENTIFIED BY '{pw}'; CREATE USER '{user}'@'localhost' IDENTIFIED BY '{pw}'; "
            f"GRANT ALL ON `{n}`.* TO '{user}'@'127.0.0.1'; GRANT ALL ON `{n}`.* TO '{user}'@'localhost';",
            eng=eng,
        )
    else:
        r = pg_run(
            f'CREATE ROLE "{user}" LOGIN PASSWORD \'{pw}\'; GRANT "{user}" TO dev WITH SET TRUE; CREATE DATABASE "{n}" OWNER "{user}" ENCODING \'UTF8\'; REVOKE ALL ON DATABASE "{n}" FROM PUBLIC;'
        )
        if not r.returncode:  # idempoten: user proyek tidak boleh konek ke database lain
            for d in ("dev", "postgres"):
                pg_run(f'REVOKE CONNECT ON DATABASE "{d}" FROM PUBLIC;')
    return (r.stderr.strip().replace(pw, "***")[:200] or f"kode {r.returncode}") if r.returncode else ""


def env_values(eng, n, user, pw):
    """Isi DB_* untuk .env. Driver 'mysql' juga dipahami MariaDB; sah untuk semua versi Laravel/WordPress."""
    port, conn = (ENG[eng]["port"], "mysql") if is_my(eng) else (5432, "pgsql")
    return {"DB_CONNECTION": conn, "DB_HOST": "127.0.0.1", "DB_PORT": str(port), "DB_DATABASE": n, "DB_USERNAME": user, "DB_PASSWORD": pw}


def cleanup(eng, n, user=None):
    """Hapus database dan penggunanya. Mengembalikan pesan galat, kosong bila server menerima semuanya."""
    u = user or n
    if is_my(eng):
        r = my_run(f"DROP DATABASE IF EXISTS `{n}`; DROP USER IF EXISTS '{u}'@'127.0.0.1'; DROP USER IF EXISTS '{u}'@'localhost';", eng=eng)
    else:
        r = pg_run(f'DROP DATABASE IF EXISTS "{n}"; DROP ROLE IF EXISTS "{u}";')
    return (r.stderr.strip()[:300] or f"kode {r.returncode}") if r.returncode else ""


def cmd_dump(a):
    n, eng = a.name, a.engine
    check_name(n)
    if not exists(eng, n):
        die("database tidak ada")
    BK.mkdir(parents=True, exist_ok=True)
    os.chmod(BK, 0o700)
    out = BK / f"{n}-{eng}-{time.strftime('%Y%m%d-%H%M%S')}.sql.gz"
    if is_my(eng):
        g = ENG[eng]
        e = dict(os.environ, MYSQL_PWD=load_root().get(g["key"], ""))
        extra = ["--no-tablespaces"] if eng == "mysql" else []
        cmd = [g["bin"] + g["dump"], "-h127.0.0.1", f"-P{g['port']}", "-uroot", "--single-transaction", *extra, "--routines", "--events", n]
    else:
        e = dict(os.environ, PGPASSWORD=load_root()["POSTGRES_PASSWORD"])
        cmd = [PG + "pg_dump", "-h127.0.0.1", "-Udev", n]
    # Dialirkan, tidak ditampung di memori, dan baru diberi nama akhir setelah lengkap: dump yang terputus tidak boleh tampil di daftar.
    part = BK / f".{out.name}.part"
    for old in BK.glob(".*.sql.gz.part"):  # sisa dump yang prosesnya dimatikan; yang masih ditulis proses lain berubah terus
        with contextlib.suppress(OSError):
            if time.time() - old.stat().st_mtime > 3600:
                old.unlink()
    try:
        with tempfile.TemporaryFile() as err:
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb") as f:
                p = subprocess.Popen(cmd, env=e, stdout=subprocess.PIPE, stderr=err)
                try:
                    shutil.copyfileobj(p.stdout, f, 1 << 20)
                except BaseException:
                    p.kill()
                    raise
                finally:
                    p.stdout.close()
                    rc = p.wait()
            err.seek(0)
            if rc:
                die("dump gagal: " + err.read().decode(errors="replace")[:200])
        os.replace(part, out)
    except OSError as x:
        die(f"dump gagal ditulis: {x.strerror or x}")
    finally:
        part.unlink(missing_ok=True)
    print("OK:", out, f"({out.stat().st_size} byte)")


def cmd_drop(a):
    n, eng = a.name, a.engine
    check_name(n)
    if not exists(eng, n):
        die("database tidak ada")
    if input(f"Hapus {eng} database dan user '{n}' PERMANEN. Ketik ulang namanya: ").strip() != n:
        die("nama tidak cocok, dibatalkan")
    a.engine = eng
    user = db_user(n, eng)
    cmd_dump(a)  # selalu dump dulu
    err = cleanup(eng, n, user)
    if err and exists(eng, n):  # PostgreSQL menolak selama masih ada koneksi: kredensial dan user tambahannya harus tetap ada
        hint = ". Hentikan aplikasi yang masih terhubung, lalu ulangi" if "accessed by other users" in err else ""
        die(f"database '{n}' TIDAK dihapus: {err}{hint}. Tidak ada yang diubah selain dump baru di {BK}")
    left = ([user] if err else []) + purge_users(eng, n)
    (PROJ / f"{n}.{eng}.env").unlink(missing_ok=True)
    if left:
        die(f"database '{n}' sudah dihapus (dump terakhir ada di {BK}), tetapi user ini gagal dihapus dari server: {', '.join(left)}" + (f" ({err})" if err else ""))
    print(f"OK: '{n}' dihapus (dump terakhir ada di {BK})")


def dump_files(n, eng):
    return sorted(BK.glob(f"{n}-{eng}-[0-9]*.sql.gz"), key=lambda f: f.name)


def table_count(eng, n):
    if is_my(eng):
        r = my_run("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='%s'" % n, ["-N"], eng=eng)
    else:
        r = pg_run("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema NOT IN ('pg_catalog','information_schema')", ["-At"], db=n)
    if r.returncode:
        die("gagal memeriksa isi database: " + r.stderr.strip()[:200])
    return int(r.stdout.strip() or 0)


MAX_DUMP = 4 << 30  # batas ukuran setelah dekompresi


# Perintah klien mysql di awal sebuah pernyataan. `source_id`, atau label `source:`, bukan perintah.
MY_CMD = re.compile(rb"\\|(?:system|source|tee|pager|edit|notee|nopager|connect)\b(?!\s*:)", re.IGNORECASE)


MY_DELIM = re.compile(rb"DELIMITER\s+(\S+)", re.IGNORECASE)


DEFINER = re.compile(rb"DEFINER\s*=\s*(`[^`]*`|[^\s@]+)@(`[^`]*`|[^\s*]+)", re.IGNORECASE)


# Butuh hak lebih tinggi, atau menyebut user yang belum tentu ada di sini (user tambahan buatan panel ada di DEFAULT PRIVILEGES).
PG_STRIP = re.compile(rb"\s*(?:ALTER\s+DEFAULT\s+PRIVILEGES\s|ALTER\s.*\sOWNER\s+TO\s|GRANT\s|REVOKE\s)", re.IGNORECASE)


PG_KEY = re.compile(rb"\\(?:un)?restrict [A-Za-z0-9]+\s*\Z")  # kunci bawaan pg_dump; load_lines memakai kuncinya sendiri


PG_STOP = re.compile(rb"""--|/\*|(?<![\w$\x80-\xff])[eE]'|'|"|(?<![\w$\x80-\xff])\$(?:[A-Za-z_\x80-\xff][\w\x80-\xff]*)?\$|;|\\""")


PG_STDIN = re.compile(rb"\bFROM\s+STDIN\b", re.IGNORECASE)


PG_ESC = re.compile(rb"\\.|''|'", re.DOTALL)


PG_REM = re.compile(rb"/\*|\*/")


CHUNK = 1 << 26


class Reject(Exception):
    pass


def line_check(eng, no):
    """Dump memuat perintah klien. Ditolak di sini, SEBELUM database disentuh; yang luput ditolak kliennya sendiri (lihat load_lines)."""
    if is_my(eng):
        raise Reject(f"baris {no} memuat perintah klien MySQL yang tidak diizinkan (shell/berkas)")
    raise Reject(f"baris {no} memuat meta-perintah psql yang tidak diizinkan (mis. shell atau copy berkas)")


class PgReader:
    """Posisi di dalam dump PostgreSQL, dengan aturan yang sama seperti psql: string, nama berkutip, $$, dan komentar bisa melintasi baris, dan hanya di
    luar semua itu `\\` berarti perintah psql. Tanpa ini, pola regex di sebuah fungsi tampak seperti perintah, dan sebaliknya."""

    def __init__(self):
        self.quote, self.depth, self.head, self.stdin, self.copy, self.ends = b"", 0, b"", False, False, 0

    @property
    def top(self):
        """Di awal pernyataan baru, bukan di dalam isi tabel, string, atau badan fungsi."""
        return not (self.copy or self.quote or self.head)

    def _close(self, s, i):
        if self.quote == b"/*":  # boleh bersarang
            for m in PG_REM.finditer(s, i):
                self.depth += 1 if m.group() == b"/*" else -1
                if not self.depth:
                    self.quote = b""
                    return m.end()
            return len(s)
        if self.quote == b"E'":
            for m in PG_ESC.finditer(s, i):
                if m.group() == b"'":
                    self.quote = b""
                    return m.end()
            return len(s)
        j = s.find(self.quote, i)  # '' di dalam string biasa = tutup lalu buka lagi
        if j < 0:
            return len(s)
        j, self.quote = j + len(self.quote), b""
        return j

    def feed(self, s, no):
        if self.copy:
            self.copy = s.rstrip(b"\r\n") != b"\\."
            return
        i = 0
        while i < len(s):
            if self.quote:
                i = self._close(s, i)
                continue
            m = PG_STOP.search(s, i)
            gap = s[i : m.start()] if m else s[i:]
            if gap.strip():
                self.head = self.head or gap.split(None, 1)[0].upper()
                self.stdin = self.stdin or (self.head == b"COPY" and PG_STDIN.search(gap) is not None)
            if not m:
                return
            i, tok = m.end(), m.group()
            if tok == b";":
                self.copy, self.head, self.stdin, self.ends = self.copy or self.stdin, b"", False, self.ends + 1
            elif tok == b"--":
                i = s.find(b"\n", i) + 1 or len(s)
            elif tok == b"\\":
                line_check("pgsql", no)
            else:
                self.quote, self.depth = tok.upper() if tok[-1:] == b"'" else tok, 1
                if tok != b"/*":
                    self.head = self.head or b"?"


def _clean_my(lines):
    """DEFINER dihapus karena butuh hak lebih tinggi. Baris data (INSERT, atau baris "(...)" MariaDB) tidak disentuh."""
    end, top = b";", True
    for no, raw in lines:
        s = raw.strip()
        if top and MY_CMD.match(s):
            line_check("mysql", no)
        m = MY_DELIM.match(s)
        if m:
            end, top, raw = m.group(1), True, s + b"\n"  # berkas CRLF: tanpa ini `\r` ikut menjadi pembatasnya
        elif s and not s.startswith((b"--", b"#")):
            top = s.endswith(end)
        if raw.startswith((b"CREATE ", b"/*!", b"/*M!")) and b"DEFINER" in raw.upper():
            raw = DEFINER.sub(b"", raw)
        yield raw


def _clean_pg(lines):
    """OWNER, GRANT, REVOKE, dan DEFAULT PRIVILEGES dihapus, hanya bila benar-benar pernyataan (bukan baris di dalam fungsi atau isi tabel)."""
    r, drop = PgReader(), False
    for no, raw in lines:
        if r.top and PG_KEY.match(raw):
            yield b"\n"
            continue
        drop = drop or (r.top and PG_STRIP.match(raw) is not None)
        r.ends = 0
        r.feed(raw, no)
        drop = drop and r.ends < 2  # pernyataan lain di baris yang sama tidak boleh ikut hilang diam-diam
        yield b"\n" if drop else raw
        drop = drop and not r.top


def clean_iter(lines, eng):
    """Baris dump yang siap dimuat: perintah klien ditolak, pernyataan yang butuh hak lebih tinggi dihapus. Isi tabel dan badan fungsi tidak diubah."""

    def sized():
        total = 0
        for no, raw in enumerate(lines, 1):
            total += len(raw)
            if total > MAX_DUMP:
                raise Reject("dump terlalu besar setelah dekompresi (>4 GB)")
            yield no, raw

    return (_clean_my if is_my(eng) else _clean_pg)(sized())


def chunks(g):
    """Baris dump. Baris yang sangat panjang dibaca berpotongan, tanpa memisahkan `\\` atau kutip dari karakter sesudahnya."""
    while raw := g.readline(CHUNK):
        tail = bytearray()
        while len(tail) < 4096 and (tail or raw)[-1:] in (b"\\", b"'", b"$", b"e", b"E", b"/", b"*", b"-") and (c := g.read(1)):
            tail += c
        yield raw + tail if tail else raw


def clean_lines(path, eng):
    """Alirkan dump per baris lewat clean_iter."""
    with gzip.open(path, "rb") as g:
        yield from clean_iter(chunks(g), eng)


def scan_dump(path, eng):
    try:
        for _ in clean_lines(path, eng):
            pass
    except Reject as e:
        die("dump ditolak: " + str(e))
    except (OSError, EOFError, zlib.error) as e:
        die("dump tidak bisa dibaca (bukan gzip yang valid?): " + str(e)[:80])


@contextlib.contextmanager
def routines_allowed(eng):
    """Selama binlog menyala (bawaan MySQL), server menolak trigger dan fungsi dari user biasa (ERROR 1419), jadi dump yang memuatnya gagal di tengah.
    Setelan ini hanya menyangkut replikasi, dan dikembalikan sesudahnya."""
    off = is_my(eng) and my_run("SELECT @@log_bin AND NOT @@log_bin_trust_function_creators", ["-N"], eng=eng).stdout.strip() == "1"
    if off:
        my_run("SET GLOBAL log_bin_trust_function_creators=1", eng=eng)
    try:
        yield
    finally:
        if off:
            my_run("SET GLOBAL log_bin_trust_function_creators=0", eng=eng)


def load_lines(eng, n, cred, lines):
    """Alirkan baris SQL sebagai pengguna proyek (hak hanya atas database itu). Mengembalikan (kode keluar, pesan galat)."""
    if is_my(eng):
        g = ENG[eng]
        e = dict(os.environ, MYSQL_PWD=cred["DB_PASSWORD"])
        # --binary-mode mematikan semua perintah klien (shell, berkas, pindah server) kecuali DELIMITER; --local-infile=0 menolak LOAD DATA LOCAL.
        cmd = [g["bin"] + g["cli"], "-h127.0.0.1", f"-P{g['port']}", "-u" + cred["DB_USERNAME"], "--binary-mode", "--local-infile=0", n]
    else:
        e = dict(os.environ, PGPASSWORD=cred["DB_PASSWORD"])
        cmd = [PG + "psql", "-X", "-h127.0.0.1", "-U", cred["DB_USERNAME"], "-v", "ON_ERROR_STOP=1", "-q", "-d", n]
        # Mode terbatas psql: dengan kunci yang tidak diketahui isi dump, semua perintah `\\` (shell, berkas, backtick) ditolak oleh psql sendiri.
        lines = itertools.chain([f"\\restrict {secrets.token_hex(16)}\n".encode()], lines)
    with routines_allowed(eng), tempfile.TemporaryFile() as err:  # berkas, bukan pipa: galat yang panjang tidak boleh membuat keduanya saling menunggu
        pr = subprocess.Popen(cmd, env=e, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err)
        try:
            for raw in lines:
                pr.stdin.write(raw)
        except BrokenPipeError:
            pass  # klien berhenti karena galat SQL; pesannya dibaca di bawah
        except BaseException:
            pr.kill()
            raise
        finally:
            with contextlib.suppress(OSError):
                pr.stdin.close()
            rc = pr.wait()
        err.seek(0)
        msg = err.read().decode(errors="replace")
        if rc and "invalid command \\restrict" in msg:
            msg = "versi psql ini terlalu lama untuk memuat dump dengan aman. Perbarui PostgreSQL, lalu ulangi"
        return rc, msg


def cmd_restore(a):
    """Pulihkan dump ke database proyek yang sudah ada dan KOSONG. Tidak pernah menimpa data."""
    n, eng = a.name, a.engine
    check_name(n)
    if not exists(eng, n):
        die(f"database '{n}' belum ada; buat dulu: lab db create {n} --engine {eng}")
    if a.file:
        f = Path(a.file)
        f = (BK / f.name) if f.parent in (Path("."), BK) else f
        try:
            f = f.resolve(strict=True)
        except OSError:
            die("berkas dump tidak ada")
        if f.parent != BK.resolve():
            die("dump harus ada di ~/MacPanel/backup/db")
        if not re.fullmatch(re.escape(n) + "-" + eng + r"-\d{8}-\d{6}\.sql\.gz", f.name):
            die(f"nama berkas harus {n}-{eng}-<tanggal>-<jam>.sql.gz (dump milik database ini)")
    else:
        fs = dump_files(n, eng)
        if not fs:
            die(f"tidak ada dump untuk '{n}' ({eng}) di {BK}")
        f = fs[-1]
    c = table_count(eng, n)
    if c:
        die(f"database '{n}' tidak kosong ({c} tabel); restore tidak menimpa data. Hapus isinya dulu atau pakai database baru")
    cred = project_cred(n, eng)  # dijalankan sebagai user proyek (hak hanya pada database itu), bukan root
    scan_dump(f, eng)  # tolak dump yang memuat perintah klien (shell, baca/tulis berkas) SEBELUM menyentuh database
    rc, err = load_lines(eng, n, cred, clean_lines(f, eng))
    if rc:
        die("restore gagal: " + err.strip()[:300] + f" (database '{n}' mungkin terisi sebagian; hapus lalu buat ulang)")
    print(f"OK: {f.name} dipulihkan ke '{n}' ({table_count(eng, n)} tabel)")
