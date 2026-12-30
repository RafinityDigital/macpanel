"""`macpanel site app`: take the code of an app in wwwroot to a site that answers. Packages, build, a worker, and then the address.

What is made here goes away again when a step fails: the site, the worker, and a new database that is still empty. The code and .env stay, so that the same
folder can be tried again. What the owner typed comes through stdin and is never printed: it can hold passwords.
"""

import http.client
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

from labcli import appdetect, appenv, core, db, dbcore, deploy, detect, install, laravelsetup, previewenv, projects, servicekeys, worker
from labcli.core import UID, die, lab, need, sh, tail_file, tld
from labcli.preview import first_answer
from labcli.undo import on_failure

MAX_INPUT = 512 << 10
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,99}")
FIELDS = {"kind": str, "runtime": str, "build": str, "run": str, "target": str, "port": int, "env": dict, "db": str}
START_SECS = 60  # until an app has to listen
OTHER_SECS = 8  # how long it may listen somewhere else before that counts as its answer
STARTS = 3  # launchd starts an app that ended again; one that is at its third start does not get there
WARM_SECS = 10  # how long it may answer with an error: some do while they are starting
LOG_LINES = 20
# Its own address, in an example that was written for the computer of a developer
OWN_URL = re.compile(r"(?:(?:NEXT|NUXT)_PUBLIC_)?(?:APP|SITE|BASE|PUBLIC|NEXTAUTH|AUTH|BETTER_AUTH)_URL")
HERE = re.compile(r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?/?")


class Failed(Exception):
    """A step did not work. The text is what the owner reads."""


def misuse(text):
    die(text, 2)


# ---------------------------------------------------------------- what was asked


def asked():
    """What the panel or a script sends through stdin. In Terminal nothing is sent, and then every guess of app-check counts."""
    text = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read(MAX_INPUT + 1)
    try:
        d = json.loads(text) if text.strip() else {}
    except (ValueError, RecursionError):
        d = None
    if len(text) > MAX_INPUT or not isinstance(d, dict):
        misuse("isian harus berupa JSON lewat stdin, paling besar 512 KB")
    for k, v in d.items():
        if k not in FIELDS or not isinstance(v, FIELDS[k]) or isinstance(v, bool):
            misuse(f"isian '{k[:40]}' tidak dikenal atau jenisnya salah")
    env = d.get("env", {})
    for k, v in env.items():
        if not KEY.fullmatch(k) or not isinstance(v, str) or re.search(r"[\0-\x08\x0b\x0c\x0e-\x1f]", v):
            misuse(f"isian .env '{k[:40]}' tidak valid")
    if d.get("db", "") not in ("", *dbcore.ENGINES):
        misuse("db: kosong, mariadb, mysql, atau pgsql")
    if d.get("port") and not 1024 <= d["port"] <= 65535:
        misuse("port: 1024-65535")
    return d | {"env": {k: v.replace("\r\n", "\n").replace("\r", "\n") for k, v in env.items()}}


def plan(name, folder, want):
    """The record of the new app, from what was asked and otherwise from the guesses. Stops before anything is touched."""
    seen = appdetect.look(folder)
    if seen["why"] in ("not_app", "unsupported", "outside", "taken", "pm"):
        die(seen["text"])
    kind = want.get("kind") or seen["kind"]
    if kind not in projects.RT_TOOL:
        misuse("jenis: go, python, nextjs, atau node")
    if kind != seen["kind"]:
        seen = appdetect.look(folder, kind)
        if not seen["kind"]:
            die(seen["text"])
    if not want.get("runtime") and seen["why"] == "no_runtime":
        die(seen["text"])
    d = appdetect.place(folder)
    projects.app_name(name, folder=d)
    if want.get("db") and (filled := appdetect.db_filled(d)):
        die(f"database sudah diisi di .env ({', '.join(filled)}), jadi tidak dibuat yang baru. Pasang tanpa database baru, atau kosongkan dulu isian itu")
    build, target = want.get("build", seen["build"]).strip(), ""
    if kind == "go":
        usual = re.fullmatch(r"(?:go build -o bin/app(?: (\S+))?)?", build)  # with the folder that was chosen; a build of one's own stays as it is
        target = go_target(d, want.get("target") or (usual and usual[1]) or (seen["targets"] or ["."])[0])
        build = projects.go_build(target) if usual else build
    m = dict(name=name, dir=str(d), port=0, kind=kind, runtime=projects.runtime_version(kind, want.get("runtime") or seen["runtime"]), build=build, target=target)
    m["start"] = want.get("run", "").strip() or seen["run"]
    try:
        if not projects.split_command(m["start"]):
            die("perintah untuk menjalankan aplikasi ini belum diisi")
        projects.split_command(build)
    except projects.BadCommand as e:
        die(str(e))
    if detect.lock(d) == "pnpm" and projects.mise("where", "pnpm").returncode:
        die("pnpm belum terpasang; pasang di halaman Runtime")
    return m


def go_target(d, target):
    """A folder with a main package, as `go build` wants to have it: ./cmd/api."""
    p = d / target
    if target.startswith("-") or not p.is_dir() or not detect.inside(d, p):
        misuse("target bukan folder di proyek ini")
    rel = os.path.relpath(p.resolve(), d)
    return "." if rel == "." else f"./{rel}"


# ---------------------------------------------------------------- .env


class Env:
    """The .env of the project, and the way back of what a new database wrote in it."""

    def __init__(self, m, given):
        self.d, self.kind, self.host = Path(m["dir"]), m["kind"], f"https://{m['name']}.{tld()}"
        self.file, self.given, self.port = self.d / ".env", given, m["port"]
        self.new = not (self.file.exists() or self.file.is_symlink())
        self.before = self.after = None  # the text without, and with, the settings of the new database
        self.kept = self.new  # whether the file of the owner has a copy, or needs none

    def text(self):
        return "" if self.new and not self.file.exists() else install.read_env(self.file)

    def put(self, text, kv):
        """The text with these values, each in the quotes that this kind of app reads back the same."""
        for name, start, end in reversed(appenv.spans(text)):
            if name in kv and "\n" in text[start:end]:  # set_env_kv replaces one line
                text = f"{text[:start]}{name}={text[end:]}"
        try:
            return install.set_env_kv(text, kv, lambda v: appenv.quoted(v, self.kind))
        except appenv.Unwritable:
            raise Failed("sebuah nilai .env memakai ketiga jenis tanda kutip sekaligus, dan itu tidak bisa ditulis untuk Node. Isi sendiri di berkas .env") from None

    def write(self, text):
        install.write_secret(self.file, text)

    def change(self, text):
        """Write the file, after a copy of the one that the owner had."""
        if not self.kept:
            install.write_secret(self.d / f".env.bak.{time.strftime('%Y%m%d-%H%M%S')}", self.text())
            self.kept = True
        self.write(text)

    def fill(self):
        """A new .env from the example with what was typed, or the keys that the existing one lacks. A value that is there stays."""
        f = appdetect.sample(self.d)
        example = detect.read(self.d, f) if f else ""
        shown = appenv.parse(example)
        if self.new and not example and not self.given:
            return
        base = example if self.new else self.text()
        have = appenv.parse(base)
        kv = {k: v for k, v in self.given.items() if (v != have.get(k) if self.new else not have.get(k) and (v or k not in have))}
        made = [k for k in sorted(appdetect.MAKE & set(shown if self.new else kv)) if kv.get(k, have.get(k, "")) in ("", shown.get(k, ""))]
        kv |= {k: secrets.token_urlsafe(36) for k in made}  # an empty secret is none, and everybody can read what the example says
        if self.new:
            kv |= {k: self.host for k, v in {**have, **kv}.items() if OWN_URL.fullmatch(k) and HERE.fullmatch(v)}
            kv |= {k: v for k, v in (("PORT", str(self.port)), ("HOST", appdetect.LOCAL)) if k in have}
        left = sorted(k for k in self.given if not self.new and have.get(k) and self.given[k] != have[k])
        if left:
            print(f"catatan: sudah terisi di .env, jadi tidak diubah: {', '.join(left)}", flush=True)
        if kv or self.new:
            self.change(self.put(base, kv))
        if self.new:
            print(f"-- .env dibuat dari {f}" if f else "-- .env dibuat", flush=True)
        if made:
            print(f"-- dibuatkan nilai acak: {', '.join(made)}", flush=True)

    def database(self, eng, name, cred, deps):
        """Point the settings of the main database to the new one. Without any such settings the project gets the usual names."""
        text, self.before = self.text(), self.text()
        kv = dict(user=cred["DB_USERNAME"], password=cred["DB_PASSWORD"], port=str(cred.get("DB_PORT") or previewenv.PORTS[eng]), name=name)
        have, new = appenv.parse(text), {}
        for k in appdetect.db_keys(text):
            role = previewenv.role(k)
            if appdetect.CHOICE.fullmatch(servicekeys.words(k)):
                if appdetect.engine_of(have[k], (), ()) != ("pgsql" if eng == "pgsql" else "mariadb"):
                    django = have[k].startswith("django.")
                    new[k] = ("django.db.backends." if django else "") + ("mysql" if eng != "pgsql" else "postgresql" if django else "postgres")
            elif role == "socket":
                new[k] = ""
            elif role == "url" or not role:
                new[k] = self.url(have[k], eng, kv, deps)
            else:
                new[k] = {"host": appdetect.LOCAL, **kv}[role]
        if not new:
            new = dict(DATABASE_URL=self.url("", eng, kv, deps), DB_HOST=appdetect.LOCAL, DB_PORT=kv["port"], DB_DATABASE=name, DB_USERNAME=kv["user"], DB_PASSWORD=kv["password"])
        self.after = self.put(text, new)
        self.change(self.after)

    def url(self, old, eng, kv, deps):
        """In the form of the example when that is one for this engine, otherwise in the form that the driver of the project wants."""
        seen = previewenv.location(old) if old else None
        safe = {k: quote(v, safe="") for k, v in kv.items()}
        if seen and (seen[0] == "pgsql") == (eng == "pgsql") and seen[0] != "sqlite":
            return previewenv.address(old, safe if "://" in old else kv)
        if eng != "pgsql" and self.kind == "go":
            return "{user}:{password}@tcp(127.0.0.1:{port})/{name}?parseTime=true".format(**kv)
        scheme = "postgresql" if eng == "pgsql" else "mysql"
        if self.kind == "python":
            scheme += next(
                (f"+{x}" for x in (("asyncpg",) if eng == "pgsql" else ("pymysql", "aiomysql", "asyncmy")) if x in deps and any(re.search("sqlalchemy|sqlmodel|alembic", y) for y in deps)), ""
            )
        return "{scheme}://{user}:{password}@127.0.0.1:{port}/{name}".format(scheme=scheme, **safe)

    def forget_database(self):
        """The lines of .env as they were before the new database. When something else has changed the file since, nothing is touched."""
        if self.after is None or self.text() != self.after:
            return
        if self.new and not self.before.strip():
            self.file.unlink()  # made for the database only
        else:
            self.write(self.before)


# ---------------------------------------------------------------- the database


def empty(eng, n):
    """Whether this database holds nothing at all. Not certain counts as no."""
    try:
        return db.try_run(db.table_count, eng, n) == 0
    except SystemExit:
        return False


# ---------------------------------------------------------------- is it running, and is it this app


def family(root):
    """The process with this number and everything it started."""
    kids = {}
    for x in sh(["/bin/ps", "-axo", "pid=,ppid="]).stdout.splitlines():
        pid, parent = map(int, x.split())
        kids.setdefault(parent, []).append(pid)
    out, todo = set(), [root]
    while todo:
        p = todo.pop()
        if p not in out:
            out.add(p)
            todo += kids.get(p, [])
    return out


def listeners():
    """[(pid, program, address, port)] of what listens on this Mac as this user."""
    out, pid, cmd = [], 0, ""
    for x in sh(["/usr/sbin/lsof", "-nP", "-a", "-u", str(UID), "-iTCP", "-sTCP:LISTEN", "-Fpcn"]).stdout.splitlines():
        if x[:1] == "p":
            pid = int(x[1:])
        elif x[:1] == "c":
            cmd = x[1:]
        elif x[:1] == "n":
            host, _, port = x[1:].rpartition(":")
            out.append((pid, cmd, host, int(port) if port.isdigit() else 0))
    return out


def ask(port, host):
    """HTTP status of the front page, asked like nginx does; None when nothing that speaks HTTP answers."""
    c = http.client.HTTPConnection(appdetect.LOCAL, port, timeout=15)
    try:
        c.request("GET", "/", headers={"Host": host, "X-Forwarded-Proto": "https", "User-Agent": "panel-probe", "Accept": "text/html,*/*"})
        return c.getresponse().status
    except (OSError, http.client.HTTPException):
        return None
    finally:
        c.close()


def wait_for(m):
    """(HTTP status, whether it listens on every network) once this app answers on its port. The port has to be opened by the worker itself or by something it
    started: another program that got there first would look just like it."""
    port, host = m["port"], f"{m['name']}.{tld()}"
    start, elsewhere, wrong, strangers = time.monotonic(), 0.0, 0.0, 0
    while True:
        now, rows = time.monotonic(), listeners()  # first: what listens now was started before the processes are looked at
        _, pid, ended, runs = worker.info("worker", m["name"])
        mine = family(int(pid)) if pid.isdigit() else set()
        here = [r for r in rows if r[3] == port]
        own = [r for r in here if r[0] in mine]
        strangers = strangers + 1 if here and mine and not own else 0
        if strangers > 1:  # twice: the app can have been started again in between
            raise Failed(f"port {port} dijawab program lain ({here[0][1]}), bukan aplikasi ini. Kalau aplikasinya memakai pm2 atau mode daemon, jalankan programnya langsung")
        if own and all(r[2] == "[::1]" for r in own):
            raise Failed("aplikasi ini hanya mendengar di [::1] (localhost), sedangkan nginx menghubungi 127.0.0.1. Pakai alamat dari HOST di kodenya")
        if own:
            code = ask(port, host)
            if code and code < 500:
                return code, any(r[2] not in (appdetect.LOCAL, "[::1]") for r in own)
            wrong = wrong or now
            if now - wrong > WARM_SECS:
                raise Failed(f"aplikasi ini menjawab HTTP {code}" if code else f"aplikasi ini membuka port {port}, tetapi tidak menjawab HTTP")
        others = sorted({r[3] for r in rows if r[0] in mine and r[3] != port})
        elsewhere = (elsewhere or now) if others and not own else 0.0
        if elsewhere and now - elsewhere > OTHER_SECS:
            raise Failed(
                f"aplikasi ini mendengar di port {', '.join(map(str, others))}, bukan di port yang diberikan ({port}). Pakai PORT di kodenya, tulis {{port}} di perintah menjalankan, atau isi port {others[0]} sebagai portnya"
            )
        if not own and runs.isdigit() and int(runs) >= STARTS:
            raise Failed(f"aplikasi ini berhenti sendiri setiap kali dijalankan (kode {ended})")
        if now - start > START_SECS:
            raise Failed(f"aplikasi ini tidak membuka port {port} dalam {START_SECS} detik")
        time.sleep(0.5)


def secrets_of(d):
    """Everything in .env that must not be printed, in the forms that a program writes it. The longest first: one can be a part of another."""
    values = [v for k, v in appenv.parse(detect.read(d, ".env")).items() if len(v) > 3 and (appdetect.secret(k, v) or previewenv.role(k) in ("password", "url"))]
    values += [p for v in values if (u := previewenv.location(v)) and len(p := u[4]) > 3]
    forms = {x for v in values for x in (v, quote(v, safe=""), json.dumps(v)[1:-1], *v.splitlines()) if len(x) > 3}
    return sorted(forms, key=len, reverse=True)


def masked(text, hide):
    for x in hide:
        text = text.replace(x, "***")
    return text


def quiet_stream(hide):
    """core.stream without the secrets: a build can print its settings, and the output of a job is kept."""

    def show(fd):
        with os.fdopen(fd, encoding="utf-8", errors="replace", newline="\n") as f:
            for line in f:
                print(masked(line, hide), end="", flush=True)

    def run(cmd, cwd=None, env=None, stdin=None):
        r, w = os.pipe()
        t = threading.Thread(target=show, args=(r,), daemon=True)
        t.start()
        try:
            return core.run_child(cmd, cwd=cwd, env=env, stdin=stdin, stdout=w, stderr=w).returncode
        finally:
            os.close(w)
            t.join(5)  # not for ever: something that the build left running can still hold it

    return run


def say_log(m, since):
    """The last lines that the app wrote since it was started."""
    f = worker.LOGS / f"{m['name']}.log"
    try:
        size = f.stat().st_size
        lines = tail_file(f, LOG_LINES, max(1, size - since if size > since else size)).splitlines()
    except OSError:
        return
    if lines:
        print(f"== {LOG_LINES} baris terakhir log aplikasi ==")
        print("\n".join(x[:500] for x in masked("\n".join(lines), secrets_of(Path(m["dir"]))).splitlines()), flush=True)


# ---------------------------------------------------------------- the work


def run_step(title, cmds, m, env):
    print(f"== {title} ==", flush=True)
    d = Path(m["dir"])
    if rc := deploy.run_all(cmds, d, env, quiet_stream(secrets_of(d))):
        raise Failed(f"langkah {title} gagal (kode {rc}); sebabnya ada di atas")


def setup(a):
    """`macpanel site app <name> --folder <folder>`."""
    want = asked()
    try:
        m = plan(a.name, a.folder, want)
    except appdetect.No as e:
        die(str(e))
    d = Path(m["dir"])
    with deploy.only_one(a.name):
        projects.app_name(a.name, folder=d)
        if appdetect.used_by(d):  # by a command that had the lock of another name
            die("folder itu sudah dipakai situs lain")
        m["port"] = projects.take_port(want.get("port", 0))
        return work(m, want)


def work(m, want):
    n, d = m["name"], Path(m["dir"])
    env, made, log = Env(m, want["env"]), {}, worker.LOGS / f"{m['name']}.log"

    def undo():
        if core.site_exists(n):
            lab("site", "remove", n)
        if projects.has_worker(n):
            lab("worker", "remove", n)
        if made.get("db") and empty(want["db"], made["db"]):
            laravelsetup.drop_new(made["db"], want["db"])
            env.forget_database()
        elif made.get("db"):
            print(f"catatan: database {made['db']} sudah berisi tabel, jadi tidak dihapus dan tetap tertulis di .env", flush=True)

    with on_failure(undo, "dibatalkan: situs dan worker yang baru dibuat dibersihkan. Kode dan .env tetap ada, jadi bisa dicoba lagi dari Folder yang ada"):
        try:
            env.fill()
            if want.get("db"):
                name, cred, fresh = laravelsetup.new_db(n, want["db"])
                made["db"] = name if fresh else ""
                env.database(want["db"], name, cred, detect.python_wants(d)[1])
                print(f"-- database {name} ({want['db']}) {'dibuat' if fresh else 'yang masih kosong dipakai'} dan ditulis ke .env", flush=True)
            elif env.file.is_file() and not env.file.is_symlink():
                env.file.chmod(0o600)
            tools = projects.proxy_env(projects.tool_env(d))
            run_step("paket", projects.install_steps(m), m, tools)
            if m["build"]:
                run_step("build", [projects.command(m, projects.split_command(m["build"]))], m, projects.with_dotenv(m | {"dotenv": m["kind"] != "nextjs"}, tools))
            print("== jalankan ==", flush=True)
            since = log.stat().st_size if log.exists() else 0
            projects.start_worker(m)
            try:
                code, wide = wait_for(m)
            except Failed:
                say_log(m, since)
                raise
            print(f"aplikasi menjawab HTTP {code} di 127.0.0.1:{m['port']}", flush=True)
            print("== daftarkan situs ==", flush=True)
            need(lab("site", "add", n, str(m["port"])), "tambah situs")
        except (Failed, projects.BadCommand) as e:
            die(str(e))
        projects.note_in(projects.app_of(n))
        projects.keep_out_of_git(d, ".env", ".env.bak.*", *{"python": [".venv"], "go": ["bin/app"]}.get(m["kind"], []))
    if wide:
        print(
            "PERINGATAN: aplikasi ini mendengar di semua jaringan, jadi bisa dibuka langsung dari jaringan rumah tanpa lewat situs ini. Pakai alamat dari HOST (127.0.0.1) di kodenya, lalu deploy ulang"
        )
    if code == 400 and (d / "manage.py").is_file():
        print(f"PERINGATAN: Django menolak alamat ini. Tambahkan {n}.{tld()} ke ALLOWED_HOSTS, lalu mulai ulang aplikasinya")
    if not 100 <= first_answer(n) < 500:
        print(f"PERINGATAN: aplikasinya berjalan, tetapi https://{n}.{tld()} belum menjawab. Periksa apakah nginx menyala")
    print(f"OK: {n} berjalan. Buka https://{n}.{tld()}")
    return 0
