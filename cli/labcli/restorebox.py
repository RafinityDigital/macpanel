"""Membaca backup dengan aman untuk `lab restore`: keutuhan, isi arsip, rahasia terenkripsi, dan ekstrak satu folder situs.

Arsip dianggap tidak tepercaya. Aturannya ada di satu tempat ini:
  - setiap berkas yang dibaca harus terdaftar dan cocok dengan SHA256SUMS;
  - anggota arsip dengan jalur absolut, '..', perangkat, atau di luar folder yang diharapkan membuat SELURUH backup ditolak;
  - ekstrak menulis berkas sendiri (bukan tarfile.extract), dan tautan dibuat paling akhir, jadi tidak ada berkas yang bisa menembus tautan;
  - tautan yang menunjuk ke luar folder situs tidak dibuat, dan disebut.
Kunci privat age hanya lewat stdin proses `age`; isi rahasia hanya di memori, tidak pernah ditulis sementara ke disk.
"""

import hashlib
import json
import os
import re
import subprocess
import tarfile
import threading
from pathlib import Path

from labcli import setup
from labcli.setup import SetupError, t

CHUNK = 1 << 20
SMALL = 300_000
MAX_SECRET = 1 << 20
MAX_SECRETS = 50 << 20
DUMPS = {"pgsql": "postgres-all.sql.gz", "mysql": "mysql-all.sql.gz", "mariadb": "mariadb-all.sql.gz"}
KEY_LINE = re.compile(r"^AGE-SECRET-KEY-(PQ-)?1[0-9A-Z]{40,1000}$")
SUM_LINE = re.compile(r"^([0-9a-f]{64}) [ *]([A-Za-z0-9._@+-]{1,120})$")
PREFIX_RE = re.compile(r"^[A-Za-z0-9._@+-]+(/[A-Za-z0-9._@+-]+){0,12}$")
TASK_FILE = re.compile(r"(?:^|/)(?:Library/LaunchAgents|\.config/macminiops/disabled-tasks)/(com\.lab\.(?:worker|job)\.[a-z][a-z0-9-]{0,45})\.plist$")
MARKERS = {"composer.json", "composer.lock", "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb", "uv.lock", "requirements.txt"}
MARKERS |= {"artisan", "go.mod", ".macpanel.json", ".macpanel-app.json", "docker-compose.yml", "wp-config.php", ".nvmrc", ".node-version", "autoload.php", ".env.example"}
READ = {"package.json", ".macpanel.json", "wp-config.php", ".nvmrc", ".node-version"}
WP_DEFINE = re.compile(r"""define\(\s*['"](DB_NAME|DB_HOST|DB_USER)['"]\s*,\s*['"]([^'"\n]{1,120})['"]""")


class Unsafe(SetupError):
    """Isi arsip yang tidak boleh dipercaya."""


# ---------------------------------------------------------------- keutuhan


def sums(folder):
    f = folder / "SHA256SUMS"
    try:
        lines = f.read_text().splitlines()
    except (OSError, ValueError) as e:
        raise SetupError(
            t("backup tidak lengkap: SHA256SUMS tidak ada. Backup ini mungkin terhenti sebelum selesai", "incomplete backup: SHA256SUMS is missing. This backup may have stopped before it finished")
        ) from e
    out = {m.group(2): m.group(1) for m in map(SUM_LINE.match, lines) if m}
    if len(out) != len([ln for ln in lines if ln.strip()]) or not out:
        raise SetupError(t("backup rusak: SHA256SUMS tidak terbaca", "damaged backup: SHA256SUMS cannot be read"))
    return out


def backup_id(folder):
    return hashlib.sha256((folder / "SHA256SUMS").read_bytes()).hexdigest()[:16]


def file_sum(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def verify(folder, only=None):
    """Semua berkas (atau `only`) cocok dengan SHA256SUMS. Galat menyebut berkasnya."""
    want = sums(folder)
    bad = []
    for name in only or sorted(want):
        p = folder / name
        if name not in want or p.is_symlink() or not p.is_file() or file_sum(p) != want[name]:
            bad.append(name)
    if bad:
        raise SetupError(t(f"backup rusak atau tidak lengkap: {', '.join(bad)}", f"damaged or incomplete backup: {', '.join(bad)}"))
    return want


# ---------------------------------------------------------------- nama di dalam arsip


def clean_name(name):
    """Jalur relatif yang sudah dirapikan. Jalur absolut dan '..' menolak seluruh arsip."""
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if name.startswith("/") or ".." in parts or "\0" in name:
        raise Unsafe(t(f"backup ditolak: arsip memuat jalur berbahaya ({name[:80]!r})", f"backup refused: the archive contains an unsafe path ({name[:80]!r})"))
    return "/".join(parts)


def members(tf, roots=None):
    """(anggota, jalur rapi) dengan pemeriksaan yang sama untuk semua pembaca arsip."""
    for m in tf:
        name = clean_name(m.name)
        if m.ischr() or m.isblk():
            raise Unsafe(t(f"backup ditolak: arsip memuat berkas perangkat ({name[:80]!r})", f"backup refused: the archive contains a device file ({name[:80]!r})"))
        if name and roots is not None and not any(name == r or name.startswith(r + "/") or r.startswith(name + "/") for r in roots(name)):
            raise Unsafe(t(f"backup ditolak: arsip memuat berkas di luar folder MacPanel ({name[:80]!r})", f"backup refused: the archive contains files outside the MacPanel folder ({name[:80]!r})"))
        if name:
            yield m, name


def opened(path, fileobj=None):
    return tarfile.open(path, "r|gz") if fileobj is None else tarfile.open(fileobj=fileobj, mode="r|gz")


def damaged(name, e):
    return SetupError(t(f"backup rusak: {name} tidak bisa dibaca", f"damaged backup: {name} cannot be read"))


# ---------------------------------------------------------------- isi developer.tar.gz


def root_check():
    """Folder yang diharapkan di developer.tar.gz: akar MacPanel (anggota pertama, mis. MacPanel) dan Developer.

    bsdtar menaruh metadata macOS (`._MacPanel`) tepat sebelum berkasnya, jadi nama itu dibaca sebagai nama aslinya.
    """
    seen = []

    def plain(name):
        up, sep, base = name.rpartition("/")
        return up + sep + base.removeprefix("._")

    def roots(name):
        real = plain(name)
        if not seen and real != "Developer" and not real.startswith("Developer/"):
            if not PREFIX_RE.match(real):
                raise Unsafe(t("backup ditolak: nama folder MacPanel di arsip tidak dikenali", "backup refused: the MacPanel folder name in the archive is not recognised"))
            seen.append(real)
        return [name] if real in (*seen, "Developer") else [*seen, "Developer"]

    return roots, seen


def scan(folder):
    """Satu kali baca developer.tar.gz: konfigurasi situs, folder di wwwroot beserta ukuran dan penandanya, skrip tugas. Tidak menulis apa pun."""
    out = dict(prefix="MacPanel", confs={}, apache={}, auth={}, tld="", scripts={}, plists={}, folders={})
    f = folder / "developer.tar.gz"
    if not f.is_file():
        return out
    roots, seen = root_check()
    try:
        with opened(f) as tf:
            for m, name in members(tf, roots):
                _scan_one(out, tf, m, name, seen)
    except (tarfile.TarError, OSError, EOFError) as e:
        raise damaged(f.name, e) from e
    if seen:
        out["prefix"] = seen[0]
    return out


def _text(tf, m, limit=SMALL):
    return tf.extractfile(m).read(limit).decode("utf-8", "replace") if m.isfile() and m.size <= limit else None


def _scan_one(out, tf, m, name, seen):
    if not seen or not name.startswith(seen[0] + "/"):
        return
    rel = name[len(seen[0]) + 1 :]
    parts = rel.split("/")
    base = parts[-1]
    if parts[0] == "wwwroot" and len(parts) > 1:
        top = out["folders"].setdefault(parts[1], dict(size=0, files=0, dir=False, link=False, marks=[], texts={}, dirs=[]))
        if len(parts) == 2:
            top["dir"], top["link"] = m.isdir(), m.issym()
        else:
            top["dir"] = True
        inner = "/".join(parts[2:])
        if m.isdir() and len(parts) <= 6:
            top["dirs"].append(inner)
        if not m.isfile() or base.startswith("._"):
            return
        top["size"] += m.size
        top["files"] += 1
        if base in MARKERS and len(parts) <= 6 and "node_modules" not in parts and ("vendor" not in parts or inner.endswith("vendor/autoload.php")):
            top["marks"].append(inner)
            if base in READ and m.size <= SMALL and len(top["texts"]) < 60:
                s = _text(tf, m)
                # wp-config.php memuat kata sandi: hanya nama database, alamat, dan pengguna yang disimpan
                top["texts"][inner] = json.dumps(dict(WP_DEFINE.findall(s))) if base == "wp-config.php" else s
        return
    if parts[0] != "server" or not m.isfile() or base.startswith("._"):
        return
    if parts[1:3] == ["nginx", "sites"] and len(parts) == 4 and re.fullmatch(r"[a-z0-9-]{1,40}\.conf(\.disabled)?", base):
        out["confs"][base] = _text(tf, m, 64 << 10)
    elif parts[1:3] == ["apache", "sites"] and len(parts) == 4 and base.endswith(".conf"):
        out["apache"][base[:-5]] = _text(tf, m, 64 << 10)
    elif parts[1:3] == ["nginx", "auth"] and len(parts) == 4 and base.endswith(".htpasswd"):
        out["auth"][base[: -len(".htpasswd")]] = _text(tf, m, 64 << 10)
    elif rel == "server/tld":
        out["tld"] = (_text(tf, m, 100) or "").strip().lower()
    elif parts[1] == "tasks" and len(parts) == 3 and base.endswith(".sh"):
        out["scripts"][base[:-3]] = _text(tf, m, 20_001)
    elif parts[1] == "saved-agents" and len(parts) == 3 and re.fullmatch(r"com\.lab\.(worker|job)\.[a-z][a-z0-9-]{0,45}\.plist", base) and m.size <= SMALL:
        out["plists"][base[: -len(".plist")]] = tf.extractfile(m).read().hex()


def config_tasks(folder):
    """{label: isi plist (hex)} worker dan cron di config.tar.gz. Backup lama tidak memilikinya."""
    f, out = folder / "config.tar.gz", {}
    if not f.is_file():
        return out
    try:
        with opened(f) as tf:
            for m, name in members(tf):
                hit = TASK_FILE.search(name)
                if hit and m.isfile() and m.size <= SMALL:
                    out[hit.group(1)] = tf.extractfile(m).read().hex()
    except (tarfile.TarError, OSError, EOFError) as e:
        raise damaged(f.name, e) from e
    return out


# ---------------------------------------------------------------- rahasia


def check_key(text):
    """Baris kunci privat dari teks yang ditempel (isi berkas age-keygen boleh utuh). Galat tidak pernah memuat isinya."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines or len(text) > 40_000 or len(lines) > 10 or not all(KEY_LINE.match(ln) for ln in lines):
        raise SetupError(t("kunci tidak dikenali: kunci privat age diawali AGE-SECRET-KEY-", "key not recognised: an age private key starts with AGE-SECRET-KEY-"))
    return "\n".join(lines) + "\n"


def age_bin():
    p = setup.PREFIX / "bin/age"
    if not p.exists():
        raise SetupError(t("program age belum terpasang di Mac ini: brew install age", "the age program is not installed on this Mac: brew install age"))
    return str(p)


def secrets(folder, key, prefix):
    """{jalur relatif HOME: isi} dari arsip terenkripsi: .env situs, kredensial database proyek, dan worker yang env-nya memuat rahasia. Semuanya di memori."""
    f = folder / "secrets.tar.gz.age"
    if not f.is_file():
        raise SetupError(t("backup ini tidak memuat arsip rahasia, jadi kunci tidak diperlukan", "this backup has no encrypted secrets, so no key is needed"))
    want = re.compile(rf"^({re.escape(prefix)}/wwwroot/[^/]+/(?:.*/)?\.env(\.[^/]+)?|\.config/macminiops/projects/[a-z0-9_.-]+\.env)$")
    lines = check_key(key).encode()  # sebelum `age` dijalankan, supaya kunci yang salah bentuk tidak meninggalkan prosesnya menunggu
    p = subprocess.Popen([age_bin(), "-d", "-i", "-", str(f)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    errs = []
    reader = threading.Thread(target=lambda: errs.append(p.stderr.read(4000)), daemon=True)
    reader.start()
    try:
        p.stdin.write(lines)
        p.stdin.close()
    except BrokenPipeError:
        pass
    out, broken, total = {}, None, 0
    try:
        with opened(None, p.stdout) as tf:
            for m, name in members(tf):
                if m.isfile() and (want.match(name) or TASK_FILE.search(name)) and m.size <= MAX_SECRET:
                    total += m.size
                    if total > MAX_SECRETS:
                        raise Unsafe(t("backup ditolak: arsip rahasia terlalu besar", "backup refused: the encrypted archive is too large"))
                    out[name] = tf.extractfile(m).read()
        while p.stdout.read(CHUNK):
            pass
    except Unsafe:
        p.kill()
        raise
    except (tarfile.TarError, OSError, EOFError) as e:
        broken = e
    finally:
        p.stdout.close()
        rc = p.wait()
        reader.join(5)
    err = (errs[0] if errs else b"").decode("utf-8", "replace")
    if "no identity matched" in err:
        raise SetupError(
            t(
                "kunci ini bukan pasangan backup ini. Pakai kunci privat yang dibuat bersama kunci publik di Mac lama",
                "this key does not belong to this backup. Use the private key created together with the public key on the old Mac",
            )
        )
    if rc or broken:
        raise SetupError(t("arsip rahasia tidak bisa dibuka: berkasnya rusak atau kuncinya salah", "the encrypted archive could not be opened: the file is damaged or the key is wrong"))
    return out


# ---------------------------------------------------------------- ekstrak folder situs


def _inside(rel, target):
    """Tujuan tautan `target` pada jalur `rel`, relatif terhadap folder situs; None bila keluar."""
    if target.startswith("/"):
        return None
    out = []
    for p in [*rel.split("/")[:-1], *target.split("/")]:
        if p == "..":
            if not out:
                return None
            out.pop()
        elif p not in ("", "."):
            out.append(p)
    return "/".join(out)


def extract(folder, prefix, jobs, old_root):
    """Ekstrak beberapa folder wwwroot sekaligus (satu kali baca). jobs: {nama folder: folder tujuan yang sudah dibuat}.

    Mengembalikan {nama: dict(files, skipped, error)}. Kegagalan menulis satu folder tidak menghentikan yang lain.
    """
    res = {n: dict(files=0, skipped=[], error=None) for n in jobs}
    links = {n: [] for n in jobs}
    roots, _ = root_check()
    head = f"{prefix}/wwwroot/"
    try:
        with opened(folder / "developer.tar.gz") as tf:
            for m, name in members(tf, roots):
                if not name.startswith(head):
                    continue
                top, _, rel = name[len(head) :].partition("/")
                if top not in jobs or res[top]["error"]:
                    continue
                try:
                    _put(tf, m, rel, Path(jobs[top]), links[top], res[top], f"{head}{top}/")
                except OSError as e:
                    res[top]["error"] = e.strerror or str(e)
    except (tarfile.TarError, EOFError, OSError) as e:
        raise damaged("developer.tar.gz", e) from e
    for n, dest in jobs.items():
        if not res[n]["error"]:
            _links(Path(dest), links[n], res[n], f"{old_root}/wwwroot/{n}")
    return res


def _put(tf, m, rel, dest, links, res, head):
    base = rel.rsplit("/", 1)[-1]
    if not rel:
        if not m.isdir():
            raise OSError(0, t("isinya bukan folder", "it is not a folder"))
        return
    p = dest / rel
    if m.issym():
        links.append((rel, m.linkname))
        return
    if m.isdir():
        p.mkdir(parents=True, exist_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    if m.islnk():  # tautan keras: salin isi berkas yang sudah diekstrak dari folder yang sama
        src = clean_name(m.linkname)
        s = dest / src[len(head) :] if src.startswith(head) else None
        if s is None or not s.is_file():
            res["skipped"].append(rel)
            return
        data = [s.read_bytes()]
    elif m.isfile():
        f = tf.extractfile(m)
        first = f.read(CHUNK)
        if base.startswith("._") and first[:4] == b"\x00\x05\x16\x07":
            return  # metadata macOS yang ditambahkan bsdtar, bukan berkas proyek
        data = _chunks(first, f)
    else:
        return  # fifo dan sejenisnya
    p.unlink(missing_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as w:
        for b in data:
            w.write(b)
    os.chmod(p, (m.mode & 0o755) | 0o600)
    os.utime(p, (m.mtime, m.mtime))
    res["files"] += 1


def _chunks(first, f):
    yield first
    yield from iter(lambda: f.read(CHUNK), b"")


def _links(dest, links, res, old_dir):
    """Tautan dibuat terakhir. Tautan absolut ke dalam folder situs yang sama (mis. public/storage Laravel) dijadikan relatif."""
    top, made = os.path.realpath(dest), []
    inside = lambda p: (os.path.realpath(p) + os.sep).startswith(top + os.sep)
    for rel, target in links:
        if target.startswith(old_dir + "/"):
            target = os.path.relpath(target[len(old_dir) + 1 :], os.path.dirname(rel) or ".")
        p = dest / rel
        if _inside(rel, target) is None or os.path.lexists(p) or not inside(p.parent):
            res["skipped"].append(rel)
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, p)
        made.append((rel, p))
    # Tautan berantai bisa keluar walau tiap tautannya tampak aman: hasil akhirnya diperiksa sesudah semuanya ada.
    for rel, p in made:
        if not inside(p):
            p.unlink()
            res["skipped"].append(rel)
