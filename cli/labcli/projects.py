"""App projects in Go, Python, Next.js and other Node (a launchd worker + a proxy site): what MacPanel recorded of them, how their commands run, and new ones.

The record of an app is in the definition of its worker (taskhist.APP), where only this Mac writes. The file .macpanel.json in the folder is a note for people
and for internal/sites/env.go: it also comes along with a repository, from another Mac or from a stranger, so no command, port or version is ever read from it.
"""

import contextlib
import fcntl
import io
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

from labcli import appenv, detect, gitrepo, previewrec, siteroots, taskhist, worker
from labcli.core import (
    APPS_DIR,
    ENV,
    HOME,
    MISE,
    PROTECTED,
    SITES,
    die,
    lab,
    need,
    sh,
    site_exists,
    stream,
    tld,
)
from labcli.undo import on_failure

META = ".macpanel.json"
PORTS = range(3100, 4000)  # for apps that get one from us; also written in free_port and in the text of the form in the panel
LOCKS = HOME / ".config/macminiops/ports"
_held = []


PROJ_KINDS = ("go", "python", "nextjs")  # that `appinstall` can start from nothing


RT_TOOL = {"go": "go", "python": "python", "nextjs": "node", "node": "node"}
NODE = ("nextjs", "node")


RT_RE = re.compile(r"\d{1,3}(\.\d{1,3}){0,2}")


# ---------------------------------------------------------------- the record


def port_of_site(name):
    """The port that this site forwards to, or 0."""
    f = siteroots.conf_of(name)
    m = re.search(r"proxy_pass http://127\.0\.0\.1:(\d+)", f.read_text(errors="replace")) if f else None
    return int(m.group(1)) if m else 0


def before_1_13(name, d, argv, port):
    """The record of an app that was installed before there was one. Its worker and its site show that MacPanel made it; the file in the folder adds the kind and
    the version of the runtime, and is not believed in anything else."""
    if d != (APPS_DIR / name).resolve() or not port or port != port_of_site(name):
        return None
    try:
        m = json.loads(detect.read(d, META))
        kind, rv = m["kind"], str(m["runtime"])
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    pinned = next((x.split("@", 1)[1] for x in argv[2:3] if argv[:2] == [MISE, "exec"] and x.startswith("node@")), "")
    return dict(kind=kind, runtime=pinned or rv) if kind in PROJ_KINDS else None


def record_in(p, name):
    """dict(name, dir, port, run, kind, runtime, build, target, start, dotenv) from the definition of a worker, or None when that is no app of MacPanel."""
    d, argv, env = p.get("WorkingDirectory"), p.get("ProgramArguments"), p.get("EnvironmentVariables")
    if not d or not argv or not isinstance(env, dict):
        return None
    d, argv, port = Path(d).resolve(), [str(x) for x in argv], str(env.get("PORT", ""))
    port = int(port) if port.isdigit() else 0
    m = p.get(taskhist.APP)
    m = m if isinstance(m, dict) else before_1_13(name, d, argv, port) if env.get("HOST") == "127.0.0.1" else None
    if not m or m.get("kind") not in RT_TOOL or not RT_RE.fullmatch(str(m.get("runtime"))):
        return None
    own = {k: str(m.get(k) or "") for k in ("build", "target", "start")}
    return dict(name=name, dir=str(d), port=port, run=shlex.join(argv), kind=m["kind"], runtime=str(m["runtime"]), known="build" in m, dotenv=bool(m.get("dotenv")), **own)


def app_of(name):
    """The record of the app behind this site, or None."""
    f = next((x for x in (worker.plist_path("worker", name), worker.disabled_path("worker", name)) if x.exists()), None)
    return record_in(worker.read_plist(f), name) if f else None


def apps():
    return [m for n in sorted({*worker.names("worker"), *worker.disabled_names("worker")}) if (m := app_of(n))]


def meta_of(d):
    """The record of the app in this folder, or None. In a test copy it is the one of its parent, with the port of the copy."""
    d = Path(d).resolve()
    copy = previewrec.owner(d)
    if copy:
        c = previewrec.get(copy) or {}
        m = app_of(c.get("parent", ""))
        return {**m, "name": copy, "dir": str(d), "port": c.get("port", 0)} if m and d == previewrec.folder(copy).resolve() else None
    return next((m for m in apps() if m["dir"] == str(d)), None)


def tracked(d, name):
    return (d / ".git").exists() and bool(sh(gitrepo.argv("-C", str(d), "ls-files", "--", name)).stdout.strip())


def keep_out_of_git(d, *names):
    """What MacPanel puts in the folder must not turn up in `git status`, and must not be in the way of a pull that brings a file with the same name."""
    if not (d / ".git").exists() or (d / ".git").is_symlink():
        return
    f = Path(sh(gitrepo.argv("-C", str(d), "rev-parse", "--git-path", "info/exclude")).stdout.strip() or ".git/info/exclude")
    f = f if f.is_absolute() else d / f
    have = f.read_text(errors="replace") if f.is_file() else ""
    new = [f"/{n}" for n in names if f"/{n}" not in have.splitlines() and not tracked(d, n)]
    if new:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(have + ("" if have.endswith("\n") or not have else "\n") + "\n".join(new) + "\n")


def note_in(m):
    """Write .macpanel.json, unless the repository has one itself: changing that would stop every later pull."""
    d = Path(m["dir"])
    keep_out_of_git(d, META)
    if tracked(d, META):
        return
    text = json.dumps({k: m[k] for k in ("kind", "port", "runtime", "run", "build", "target", "start")}, indent=1) + "\n"
    tmp = d / f"{META}.new"
    tmp.unlink(missing_ok=True)
    tmp.write_text(text)
    tmp.replace(d / META)


# ---------------------------------------------------------------- commands of a project


ONLY_IN_A_SHELL = re.compile(r"&&|\|\||[|;&<>`$\n]")
PORT = "{port}"  # in a command: the port of the site


class BadCommand(Exception):
    """The text is what the owner reads."""


def split_command(text):
    """The words of a command that the owner typed. There is no shell around it, so what only a shell understands is refused, with the way out."""
    text = str(text or "").strip()
    if bad := ONLY_IN_A_SHELL.search(text):
        raise BadCommand(f"perintah tidak boleh memakai {json.dumps(bad.group(0))}, karena dijalankan tanpa shell. Tulis sebagai skrip di package.json atau berkas .sh, lalu isi nama skripnya di sini")
    try:
        words = shlex.split(text)
    except ValueError:
        raise BadCommand("tanda kutip di perintah tidak ditutup") from None
    if words and re.match(r"[A-Za-z_]\w*=", words[0]):
        raise BadCommand("perintah tidak boleh diawali pengaturan seperti NAMA=nilai. Isi di .env")
    return words


def command(m, words):
    """argv of a command of the app, with the runtime that was chosen for it. A program of the project itself goes before one with the same name elsewhere."""
    d, kind, rv = Path(m["dir"]), m["kind"], m["runtime"]
    words = [x.replace(PORT, str(m["port"])) for x in words]
    first = words[0]
    own = d / {"python": ".venv/bin"}.get(kind, "node_modules/.bin") / first
    if "/" in first:
        words[0] = os.path.normpath(d / first)
    elif kind in ("python", *NODE) and first not in ("node", "npm", "npx", "pnpm") and own.exists():
        words[0] = str(own)
    if kind in NODE:
        return mise_x(kind, rv, *words)
    if "/" in words[0]:
        return words
    if first in ("go", "gofmt") and kind == "go":
        return mise_x(kind, rv, *words)
    found = shutil.which(first, path="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    if not found or kind == "python" and first.startswith(("python", "pip")):
        raise BadCommand(f"program {first} tidak ditemukan. Untuk Python, tambahkan ke requirements.txt")
    return [found, *words[1:]]


def go_build(target):
    return shlex.join(["go", "build", "-o", "bin/app", target or "."])


def build_text(m):
    """The build command as it is written, or "" when this app has none. An app from before 1.13 has no record of it."""
    if m["known"] or m["kind"] == "python":
        return m["build"]
    return go_build(".") if m["kind"] == "go" else f"{detect.lock(Path(m['dir'])) or 'npm'} run build"


def migrate_text(m):
    """The command that brings the tables of the database up to date, "" when this project has none that is known. Only offered on the Deploy tab, never run by itself."""
    d = Path(m["dir"])
    if m["kind"] == "python":
        return "python manage.py migrate --noinput" if (d / "manage.py").is_file() else "alembic upgrade head" if (d / "alembic.ini").is_file() else ""
    if m["kind"] not in NODE:
        return ""
    _, deps, scripts = detect.package(d)
    if "prisma" in deps and (d / "prisma/migrations").is_dir():
        return "prisma migrate deploy"
    own = next((s for s in ("migrate:deploy", "db:migrate", "migrate") if s in scripts and not re.search(r"\b(?:dev|reset|fresh|drop)\b", scripts[s])), "")  # those empty tables
    return f"{detect.lock(d) or 'npm'} run {own}" if own else ""


def with_dotenv(m, env):
    """The environment for a command that runs code of the app (its build, its migrations). What starts the app gives it the values of .env, so these need them too;
    not the installation of packages: NODE_ENV=production would leave out the tools for the build."""
    return {**appenv.parse(detect.read(Path(m["dir"]), ".env"), env), **env} if m.get("dotenv") else env


def venv_ok(d, rv):
    """Whether .venv is there, belongs to this version, and has pip. Only looked at, not run: in a test copy it comes from a branch."""
    m = re.search(r"^version(?:_info)?\s*=\s*(\d+\.\d+)", detect.read(d, ".venv/pyvenv.cfg"), re.M)
    return bool(m and f"{m.group(1)}.".startswith(".".join(rv.split(".")[:2]) + ".") and (d / ".venv/bin/python").exists() and any(d.glob(".venv/lib/python*/site-packages/pip")))


def install_steps(m):
    """[argv] that install the packages the project asks for, in the versions of its lockfile when there is one."""
    d, kind, rv = Path(m["dir"]), m["kind"], m["runtime"]
    if kind in NODE:
        pm = detect.lock(d)
        if not (d / "package.json").is_file():
            return []
        args = {"pnpm": ["pnpm", "install", "--frozen-lockfile"], "npm": ["npm", "ci"], None: ["npm", "install", "--no-package-lock", "--no-audit", "--no-fund"]}[pm]
        return [mise_x(kind, rv, *args)]
    if kind == "python":
        args, _ = detect.python_wants(d)
        make = [] if venv_ok(d, rv) else [mise_x(kind, rv, "python", "-m", "venv", "--clear", ".venv")]
        return make + ([[f"{d}/.venv/bin/python", "-m", "pip", "install", *args]] if args else [])
    return []


def tool_env(d):
    """The environment for the tools of a project. mise would also carry out what a mise.toml in the folder says, commands included; the version is already chosen."""
    return dict(ENV, CI="1", GIT_TERMINAL_PROMPT="0", PIP_DISABLE_PIP_VERSION_CHECK="1", MISE_IGNORED_CONFIG_PATHS=str(d))


# ---------------------------------------------------------------- ports


def claim(port):
    """Keep a port until this command ends, or False when another command has it. An app opens its port minutes after it was chosen: packages and the build come first."""
    LOCKS.mkdir(parents=True, exist_ok=True)
    f = (LOCKS / str(port)).open("w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _held.append(f)
    return True


def free_port(skip=()):
    """skip: ports that are promised to something that has no site config yet."""
    used = {x for x in skip if x}
    for f in SITES.glob("*.conf*"):
        used |= {int(x) for x in re.findall(r"proxy_pass http://127\.0\.0\.1:(\d+)", f.read_text(errors="replace"))}
    for p in PORTS:
        if p in used or not claim(p):
            continue
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            s.close()
            return p
        except OSError:
            s.close()
    die("tidak ada port kosong di 3100-3999")


def take_port(want=0):
    """A free port that no other command has, or this one. Ends the command when that is not possible."""
    if not want:
        return free_port()
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", want))
            mine = claim(want)
        except OSError:
            mine = False
    if not mine:
        die(f"port {want} sedang dipakai")
    return want


# ---------------------------------------------------------------- runtimes


def mise(*args):
    """Ask mise something, from outside any project: it carries out what a mise.toml in the current folder says."""
    try:
        return sh([MISE, *args], cwd="/")
    except FileNotFoundError:
        return subprocess.CompletedProcess(args, 127, "", "")


def runtime_version(kind, want):
    tool = RT_TOOL[kind]
    if want:
        if not RT_RE.fullmatch(want):
            die("versi runtime tidak valid (contoh 24 atau 24.22.3)")
        r = mise("where", f"{tool}@{want}")
        if r.returncode:
            die(f"{tool} {want} belum terpasang (pasang di menu PHP dan runtime)")
        return want
    r = mise("current", tool)
    v = r.stdout.strip().split()[0] if r.returncode == 0 and r.stdout.strip() else ""
    if not v:
        die(f"{tool} belum terpasang (pasang di menu PHP dan runtime)")
    return v


GO_MAIN = """package main

import (
	"fmt"
	"log"
	"net/http"
	"os"
)

func main() {
	host, port := os.Getenv("HOST"), os.Getenv("PORT")
	if host == "" {
		host = "127.0.0.1"
	}
	if port == "" {
		port = "8080"
	}
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "Halo dari %s (Go)\\n", "{name}")
	})
	log.Printf("mendengarkan di %s:%s", host, port)
	log.Fatal(http.ListenAndServe(host+":"+port, nil))
}
"""


PY_APP = """import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"Halo dari {name} (Python)\\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8080"))
    print(f"mendengarkan di {host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), H).serve_forever()
"""


def mise_x(kind, rv, *cmd):
    return [MISE, "exec", f"{RT_TOOL[kind]}@{rv}", "--", *cmd]


def proxy_env(env):
    """A copy of env with the registry pointed at the resuming proxy when that is enabled and healthy (macpanel proxy enable)."""
    from labcli.regproxy import env_overrides

    return {**(env or {}), **env_overrides()}


def wait_http(port, secs=60):
    import urllib.request

    for _ in range(secs * 2):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
                return r.status
        except Exception:
            time.sleep(0.5)
    return None


COMMANDS = {  # (build, run) of a project that starts from nothing
    "go": (go_build("."), "bin/app"),
    "python": ("", "python app.py"),
    "nextjs": ("pnpm run build", f"pnpm start -p {PORT} -H 127.0.0.1"),
}


# ---------------------------------------------------------------- the worker


def start_worker(m):
    """Run the app as a worker, with its record. HOST and PORT are always there; what .env says is read when the app starts (appenv.py), not written down here.
    Next.js reads .env itself, and in an order of its own."""
    n, d, kind = m["name"], m["dir"], m["kind"]
    argv = command(m, split_command(m["start"]))
    env = [f"PORT={m['port']}", "HOST=127.0.0.1", *(["NODE_ENV=production"] if kind in NODE else ["PYTHONUNBUFFERED=1"] if kind == "python" else [])]
    env += ["HOSTNAME=127.0.0.1"] if kind == "nextjs" else []
    _, p = worker.build("worker", n, SimpleNamespace(dir=d, cmd=shlex.join(argv), php=None, env=env, type="cmd"))
    p["EnvironmentVariables"]["MISE_IGNORED_CONFIG_PATHS"] = d
    if kind in ("python", *NODE):
        p["EnvironmentVariables"]["PATH"] = f"{d}/{'.venv/bin' if kind == 'python' else 'node_modules/.bin'}:" + p["EnvironmentVariables"]["PATH"]
    p[taskhist.APP] = {k: m[k] for k in ("kind", "runtime", "build", "target", "start")} | {"dotenv": kind != "nextjs"}
    with contextlib.redirect_stdout(io.StringIO()):  # its "OK: ..." would look like the end of the job
        worker.install("worker", n, p)


RESERVED = PROTECTED | {"dev", "mysql", "mariadb", "postgres", "root"}


def new_name(n, what="nama", pat=r"[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?", hint="", folder=None):
    """A name for the site that an installer or clone will create. Names the panel protects are refused: the site could not be managed or removed later.
    folder: the project folder that is there already, and that may have this name."""
    if not re.fullmatch(pat, n or ""):
        die(f"{what}: huruf kecil, angka, tanda hubung{hint} (maks 30)")
    if n in RESERVED:
        die("nama itu dicadangkan")
    if previewrec.is_copy(n):  # also one that is only half removed: removing it would take the folder of the new site along
        die("nama itu dipakai sebuah salinan uji")
    if ((APPS_DIR / n).exists() and (folder is None or (APPS_DIR / n).resolve() != folder)) or site_exists(n):
        die(f"{what} sudah dipakai (folder atau situs)")


def has_worker(n):
    """The worker with exactly this name. `macpanel worker status api` also matches "api-2" (the --procs group), but that one can belong to another project."""
    return worker.plist_path("worker", n).exists() or worker.disabled_path("worker", n).exists()


def app_name(n, folder=None):
    """The name of a site with an app. Its worker has the same one."""
    new_name(n, pat=r"[a-z]([a-z0-9-]{0,28}[a-z0-9])?", hint="; diawali huruf", folder=folder)
    if has_worker(n):
        die("sudah ada worker bernama itu")


def app_project(a):
    n, kind = a.name, a.kind
    app_name(n)
    dest = APPS_DIR / n
    rv = runtime_version(kind, a.runtime)
    if kind == "nextjs" and mise("where", "pnpm").returncode:
        die("pnpm belum terpasang (menu PHP dan runtime)")
    port = take_port(a.port)
    build, run = COMMANDS[kind]

    def undo():
        if site_exists(n):
            lab("site", "remove", n)
        if has_worker(n):
            lab("worker", "remove", n)
        shutil.rmtree(dest, ignore_errors=True)

    with on_failure(undo, "dibatalkan: folder, worker, dan situs yang baru dibuat dibersihkan"):
        APPS_DIR.mkdir(parents=True, exist_ok=True)
        dest.mkdir()
        m = dict(name=n, dir=str(dest.resolve()), port=port, kind=kind, runtime=rv, build=build, target="." if kind == "go" else "", start=run)
        env = proxy_env(tool_env(dest))
        print(f"== siapkan proyek {kind} ({RT_TOOL[kind]} {rv}) ==", flush=True)
        if kind == "go":
            (dest / "go.mod").write_text(f"module {n.replace('-', '_')}\n\ngo {'.'.join(rv.split('.')[:2])}\n")
            (dest / "main.go").write_text(GO_MAIN.replace("{name}", n))
        elif kind == "python":
            (dest / "app.py").write_text(PY_APP.replace("{name}", n))
            (dest / "requirements.txt").write_text("# what the project needs (the Deploy step runs pip install -r requirements.txt)\n")
            if stream(mise_x("python", rv, "python", "-m", "venv", ".venv"), cwd=str(dest), env=env):
                die("membuat venv gagal")
        else:
            print("== create-next-app (butuh internet, beberapa menit) ==", flush=True)
            cmd = mise_x(
                "nextjs",
                rv,
                "pnpm",
                "create",
                "next-app@latest",
                ".",
                "--yes",
                "--ts",
                "--app",
                "--eslint",
                "--no-tailwind",
                "--no-src-dir",
                "--import-alias",
                "@/*",
                "--use-pnpm",
                "--disable-git",
                "--skip-install",
            )
            for attempt in range(3):
                if not stream(cmd, cwd=str(dest), env=env, stdin=subprocess.DEVNULL):
                    break
                if attempt == 2:
                    die("create-next-app gagal setelah 3 percobaan (cek koneksi internet)")
                print(f"percobaan {attempt + 1} gagal, mengulang…", flush=True)
                time.sleep(4)
            print("== pnpm install ==", flush=True)
            ok = False
            pi = mise_x("nextjs", rv, "pnpm", "install", "--network-concurrency", "2", "--fetch-timeout", "180000")
            if not stream(pi, cwd=str(dest), env=env, stdin=subprocess.DEVNULL) and (dest / "node_modules/.bin/next").exists():
                ok = True
            for attempt in range(3):  # flaky network: npm is more robust and uses its own cache
                if ok:
                    break
                print(f"== pnpm gagal; mencoba npm install (percobaan {attempt + 1}/3) ==", flush=True)
                if (
                    not stream(
                        mise_x("nextjs", rv, "npm", "install", "--no-audit", "--no-fund", "--fetch-retries=10", "--fetch-retry-mintimeout=2000", "--maxsockets=3"),
                        cwd=str(dest),
                        env=env,
                        stdin=subprocess.DEVNULL,
                    )
                    and (dest / "node_modules/.bin/next").exists()
                ):
                    ok = True
                else:
                    time.sleep(5)
            if not ok:
                die("install dependensi gagal (cek koneksi internet)")
        if build:
            print("== build ==", flush=True)
            if stream(command(m, split_command(build)), cwd=str(dest), env=env, stdin=subprocess.DEVNULL):
                die("build gagal")
        print("== jalankan sebagai worker (launchd) ==", flush=True)
        start_worker(m)
        note_in(app_of(n))
        code = wait_http(port)
        if code is None:
            die(f"aplikasi tidak menjawab di 127.0.0.1:{port}; lihat log: macpanel worker logs {n}")
        print(f"aplikasi menjawab HTTP {code} di 127.0.0.1:{port}", flush=True)
        print("== daftarkan situs ==", flush=True)
        need(lab("site", "add", n, str(port)), "tambah situs")
    print(f"OK: {kind} terpasang di {dest}, berjalan di 127.0.0.1:{port}. Buka https://{n}.{tld()}. Mulai ulang: macpanel worker restart {n}")
