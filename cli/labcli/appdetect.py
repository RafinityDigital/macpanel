"""How to set up an app that runs as a process of its own (Go, Python, Next.js, other Node): the commands to build and start it, the version of the runtime, and what
it asks for in .env. `macpanel site app-check`. Every answer is a guess that the owner can change; appsetup.py does the work.

Only reads files, through detect.read: nothing of the project is run, and mise is asked from outside its folder.
"""

import json
import os
import re
import shlex
from pathlib import Path

from labcli import appenv, detect, install, previewenv, previewrec, projects, servicekeys, siteroots, worker
from labcli.core import APPS_DIR, MISE
from labcli.projects import PORT

MAX_SOURCES, HEAD = 1500, 64 << 10  # source files that are looked at, and how much of each
SAMPLES = (*install.SAMPLES, ".env.template", ".env.local.example", "env.example")
SKIP_DIRS = {"node_modules", "vendor", "testdata", "test", "tests", "docs", "example", "examples", "dist", "build", "public", "static", "migrations"}
OTHERS = ("Gemfile", "Cargo.toml", "mix.exs", "pom.xml", "build.gradle", "build.gradle.kts", "deno.json")
LABEL = {"go": "Go", "python": "Python", "node": "Node.js"}
LOCAL = "127.0.0.1"
LTS = {"hydrogen": "18", "iron": "20", "jod": "22", "krypton": "24"}  # what .nvmrc can say instead of a number
# Secrets of the app itself: any value will do, as long as nobody knows it. A key of an outside service is never one of these.
MAKE = {"APP_SECRET", "SESSION_SECRET", "SECRET_KEY", "JWT_SECRET", "NEXTAUTH_SECRET", "AUTH_SECRET", "BETTER_AUTH_SECRET", "COOKIE_SECRET", "DJANGO_SECRET_KEY"}
GIVEN = ("PORT", "HOST")  # by the panel, to every app


class No(Exception):
    """This folder cannot be set up as it is. why: one of the reasons that `macpanel site app-check` gives."""

    def __init__(self, text, why):
        super().__init__(text)
        self.why = why


def sources(d, ends):
    """{path in the project: the start of its text} of the source files. Links are not followed."""
    out = {}
    for base, dirs, files in os.walk(d):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith((".", "_")))
        for f in sorted(files):
            if f.endswith(ends) and len(out) < MAX_SOURCES:
                rel = os.path.relpath(os.path.join(base, f), d)
                out[rel] = detect.read(d, rel, HEAD)
    return out


# ---------------------------------------------------------------- Go

GO_OPEN = re.compile(r'ListenAndServe(?:TLS)?\(\s*(?:":|fmt\.Sprintf\(":)|\.(?:Run|Start|Listen)\(\s*(?:\)|":|fmt\.Sprintf\(":)|\bAddr:\s*(?:":|fmt\.Sprintf\(":)')
GO_SERVES = re.compile(r"ListenAndServe|\.(?:Run|Start|Listen)\(|http\.Serve\(")


def go_app(d):
    mod, texts, mains = detect.read(d, "go.mod"), {}, set()
    for f, t in sources(d, ".go").items():
        if not f.endswith("_test.go") and not re.search(r"^//go:build ignore\b", t, re.M):
            where = os.path.dirname(f) or "."
            texts[where] = texts.get(where, "") + t
            mains |= {where} if re.search(r"^package main\b", t, re.M) else set()
    if not mains:
        raise No("proyek Go ini tidak punya package main, jadi tidak ada yang bisa dijalankan", "not_app")
    named = re.search(r"^module\s+(\S+)", mod, re.M)
    usual = {d.name.lower(), named.group(1).split("/")[-1].lower() if named else "", ".", "server", "api", "web", "app"}
    order = sorted(mains, key=lambda x: (not GO_SERVES.search(texts[x]), x.split("/")[-1].lower() not in usual, x.count("/"), x))
    targets = ["." if x == "." else f"./{x}" for x in order]
    need = re.search(r"^go\s+(\d+(?:\.\d+)*)", mod, re.M)
    return dict(
        framework="gin" if "github.com/gin-gonic/gin " in mod else "",
        build=projects.go_build(targets[0]),
        run="bin/app",
        targets=targets if len(targets) > 1 else [],
        need=f">={need.group(1)}" if need else "",
        open=any(GO_OPEN.search(t) for t in texts.values()),
        deps={x for line in mod.splitlines() for x in re.findall(r"^\s*(?:require\s+)?([\w.-]+\.[a-z]+/\S+)\s+v", line)},
    )


# ---------------------------------------------------------------- Python


def python_object(files, cls):
    """(module, folder that holds it when that is src, name) of what a server has to be given: `app = FastAPI()`, or a function that makes it. The one that is
    highest up, in a file with a usual name."""
    usual, hits = ("main", "app", "server", "wsgi", "asgi", "api", "__init__"), []
    for f, t in files.items():
        m = re.search(rf"^(\w+)\s*(?::[^=\n]+)?=\s*(?:\w+\.)?{cls}\(", t, re.M)
        made = re.search(r"^def ((?:create|make)_app)\(", t, re.M) if not m and f"{cls}(" in t else None
        if m or made:
            stem = Path(f).stem
            hits.append((f.count("/"), usual.index(stem) if stem in usual else len(usual), f, m.group(1) if m else made.group(1), bool(made)))
    if not hits:
        return None
    _, _, f, name, made = min(hits)
    parts = list(Path(f).with_suffix("").parts)
    base = parts.pop(0) if parts[0] == "src" and len(parts) > 1 else ""
    if parts[-1] == "__init__" and len(parts) > 1:
        parts.pop()
    return ".".join(parts), base, name, made


def django_run(d, gunicorn, uvicorn):
    m = re.search(r"DJANGO_SETTINGS_MODULE[\"']\s*,\s*[\"']([\w.]+)", detect.read(d, "manage.py"))
    parts = m.group(1).split(".")[:-1] if m else []
    pkg = next((p for p in (parts[:i] for i in range(len(parts), 0, -1)) if (d.joinpath(*p) / "wsgi.py").is_file()), None)  # config.settings.local -> config
    if pkg and gunicorn:
        return f"gunicorn {'.'.join(pkg)}.wsgi:application --bind {LOCAL}:{PORT}"
    if pkg and uvicorn and (d.joinpath(*pkg) / "asgi.py").is_file():
        return f"uvicorn {'.'.join(pkg)}.asgi:application --host {LOCAL} --port {PORT}"
    return ""


def python_run(d, framework, names, files):
    """(command or "", whether that is a server meant for development)."""
    gunicorn, uvicorn = "gunicorn" in names, bool(names & {"uvicorn", "fastapi[standard]", "fastapi[all]"})
    if framework == "django":
        good = django_run(d, gunicorn, uvicorn)
        return good or f"python manage.py runserver --noreload {LOCAL}:{PORT}", not good
    found = python_object(files, {"fastapi": "FastAPI", "flask": "Flask"}[framework]) if framework else None
    if found:
        mod, base, name, made = found
        if framework == "fastapi" and uvicorn:
            return f"uvicorn {mod}:{name}{' --factory' if made else ''}{f' --app-dir {base}' if base else ''} --host {LOCAL} --port {PORT}", False
        if framework == "flask" and gunicorn:
            return f"gunicorn {shlex.quote(f'{mod}:{name}()') if made else f'{mod}:{name}'}{f' --chdir {base}' if base else ''} --bind {LOCAL}:{PORT}", False
        if framework == "flask" and not base:
            return f"flask --app {mod} run --host {LOCAL} --port {PORT}", True
    script = next((f for f in ("app.py", "main.py", "server.py", "run.py") if re.search(r"__main__|\.serve_forever\(", files.get(f, ""))), "")
    return f"python {script}" if script else "", False


def python_app(d):
    _, names = detect.python_wants(d)
    files = {f: t for f, t in sources(d, ".py").items() if f.count("/") <= 3}
    framework = "django" if (d / "manage.py").is_file() else next((x for x in ("fastapi", "flask") if x in names), "")
    run, dev = python_run(d, framework, names, files)
    pin = re.match(r"\s*(?:cpython-|python-)?(\d+\.\d+)", detect.read(d, ".python-version") or detect.read(d, "runtime.txt"))
    need = pin.group(1) if pin else re.sub(r"~=\s*(\d+\.\d+)(?=\s*(?:,|$))", r"^\1", detect.python_version(d)).replace("~=", "~")
    text = "proyek ini tidak meminta uvicorn, jadi belum ada yang bisa menjalankan FastAPI. Tambahkan uvicorn ke requirements.txt, atau isi sendiri perintahnya" if framework == "fastapi" else ""
    return dict(framework=framework, build="", run=run, targets=[], need=need, dev=dev, text=text, open=any(re.search(r"""["']0\.0\.0\.0["']""", t) for t in files.values()), deps=names)


# ---------------------------------------------------------------- Node

NODE_DEV = re.compile(r"\bnodemon\b|\bts-node-dev\b|--watch\b|\b(?:next|nuxt|nuxi|vite) dev\b")


def arguments(text, at):
    """The arguments of a call as text, from just behind its opening bracket."""
    out, depth, quote = [""], 0, ""
    for c in text[at : at + 400]:
        if quote:
            quote = "" if c == quote else quote
        elif c in "\"'`":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if not depth:
                break
            depth -= 1
        elif c == "," and not depth:
            out.append("")
            continue
        out[-1] += c
    return [x.strip() for x in out]


def node_open(text):
    """Whether this code listens without saying where, which for Node means on every network."""
    for m in re.finditer(r"\.listen\(", text):
        first, *rest = arguments(text, m.end())
        if not re.search(r"port|^\+?\d|process\.env", first, re.I):
            continue  # a socket, or something else that has listeners
        host = first if first.startswith("{") else rest[0] if rest and not re.match(r"(?:async\s*)?(?:\(|function\b|\w+\s*=>)", rest[0]) else ""
        if "0.0.0.0" in host or not re.search(r"host|addr|127\.0\.0\.1|localhost|^[\w.]+$", host, re.I):
            return True
    return False


def package_manager(d, pkg):
    """npm or pnpm by the lockfile, "" when there is none."""
    pm = detect.lock(d)
    if pm:
        return pm
    named = str(pkg.get("packageManager") or "").split("@")[0]
    other = next((n for f, n in (("yarn.lock", "yarn"), ("bun.lock", "bun"), ("bun.lockb", "bun")) if (d / f).exists()), named if named in ("yarn", "bun") else "")
    if other:
        raise No(f"proyek ini memakai {other}, sedangkan panel memakai npm atau pnpm. Jalankan npm install sekali di foldernya, simpan package-lock.json di repositorinya, lalu coba lagi", "pm")
    return ""


def node_need(d, pkg):
    """The versions of Node that fit. A file that names one version means its series: what runs on 20.11.0 runs on 20.19 as well."""
    pin = (detect.read(d, ".nvmrc") or detect.read(d, ".node-version")).strip().lower()
    if m := re.match(r"v?(\d+)", pin):
        return m.group(1)
    if m := re.match(r"lts/([a-z]+)", pin):
        return LTS.get(m.group(1), "")
    engines = pkg.get("engines")
    need = engines.get("node") if isinstance(engines, dict) else ""
    need = need.strip() if isinstance(need, str) and len(need) <= 60 else ""
    return need.split(".")[0] if re.fullmatch(r"v?\d+\.\d+\.\d+", need) else need


def node_app(d):
    pkg, deps, scripts = detect.package(d)
    pm = package_manager(d, pkg)
    npm = pm or "npm"
    framework = next((name for dep, name in (("next", "next"), ("nuxt", "nuxt"), ("@nestjs/core", "nest"), ("express", "express")) if dep in deps), "")
    build, start = f"{npm} run build" if "build" in scripts else "", "start:prod" if framework == "nest" and "start:prod" in scripts else "start"
    run = f"{npm} {'start' if start == 'start' else f'run {start}'}" if start in scripts else ""
    if framework == "next":
        own, where = scripts.get("start", ""), f"-H {LOCAL} -p {PORT}"
        build = build or "next build"
        if re.fullmatch(r"\s*next start\s*", own):
            run += f" {'-- ' if npm == 'npm' else ''}{where}"
        elif not own or "next start" in own or "next dev" in own:  # with a port of its own, or not meant for this
            run = f"next start {where}"
    elif framework == "nuxt":
        build, run = build or "nuxt build", "node .output/server/index.mjs"
    elif not run:
        entry = next((f for f in (str(pkg.get("main") or ""), "server.js", "index.js", "app.js") if f.endswith((".js", ".mjs", ".cjs")) and detect.read(d, f)), "")
        run = "node build" if "@sveltejs/adapter-node" in deps else f"node {shlex.quote(entry)}" if entry else ""
    code = {} if framework in ("next", "nuxt") else sources(d, (".js", ".mjs", ".cjs", ".ts"))
    dev = "start" in run and bool(NODE_DEV.search(scripts.get(start, ""))) and framework != "next"
    return dict(framework=framework, build=build, run=run, targets=[], need=node_need(d, pkg), dev=dev, open=any(node_open(t) for t in code.values()), deps=set(deps), lock=pm)


# ---------------------------------------------------------------- which kind


def kind_of(d):
    kind = detect.app_kind(d)
    seen = detect.detect(d)
    if kind and seen["kind"] == "app":
        return kind
    if seen["mode"]:
        raise No("folder ini bisa langsung dilayani sebagai situs PHP atau statis, jadi tidak dipasang sebagai aplikasi", "not_app")
    pkg, _, scripts = detect.package(d)
    if "start" in scripts:
        return "node"
    if any((d / f).is_file() for f in ("requirements.txt", "pyproject.toml", "app.py", "main.py")):
        return "python"
    if pkg and any((d / f).is_file() for f in ("server.js", "index.js", "app.js")):
        return "node"
    if any((d / f).exists() for f in OTHERS):
        raise No("bahasa proyek ini belum bisa dipasang dari panel. Yang bisa: Go, Next.js, Node lain, dan Python", "unsupported")
    raise No("tidak ada aplikasi yang dikenali di folder ini", "not_app")


GUESS = {"go": go_app, "python": python_app, "nextjs": node_app, "node": node_app}


# ---------------------------------------------------------------- the version of the runtime


def installed(tool):
    """The versions of a runtime on this Mac, oldest first."""
    r = projects.mise("ls", "--installed", "--json", tool)
    try:
        found = {x["version"] for x in json.loads(r.stdout)} if not r.returncode else set()
    except (ValueError, TypeError, KeyError):
        return []
    return sorted((v for v in found if projects.RT_RE.fullmatch(v)), key=lambda v: [int(x) for x in v.split(".")])


def pick_runtime(kind, need):
    """(version, all versions). The default of this Mac when it fits, otherwise the newest that does. 24 and 3.13 rather than 24.22.3: small updates come along."""
    tool = projects.RT_TOOL[kind]
    if not Path(MISE).exists():
        raise No("mise belum terpasang; pasang di halaman Runtime, atau jalankan macpanel setup mise", "no_runtime")
    have, now = installed(tool), projects.mise("current", tool).stdout.split()
    if not have:
        raise No(f"{LABEL[tool]} belum terpasang; pasang di halaman Runtime", "no_runtime")
    v = detect.pick_version(need, have, now[0] if now else "")
    if not v:
        raise No(f"proyek ini butuh {LABEL[tool]} {need}, dan versi itu belum terpasang; pasang di halaman Runtime", "no_runtime")
    return ".".join(v.split(".")[: 1 if tool == "node" else 2]), have


# ---------------------------------------------------------------- .env and the database


def sample(d):
    """The example of .env that this project comes with, or ""."""
    return next((f for f in SAMPLES if detect.read(d, f)), "")


def env_of(d):
    """What the example asks for. Of a .env that is there already only the names are read, and only the keys that it lacks are asked for."""
    f = sample(d)
    asked = {k: v for k, v in appenv.parse(detect.read(d, f)).items() if k not in GIVEN} if f else {}
    there = (d / ".env").exists() or (d / ".env").is_symlink()
    have = {n for n, *_ in appenv.spans(detect.read(d, ".env"))}
    missing = [k for k in asked if k not in have] if there else []
    keys = [dict(key=k, value=v, secret=secret(k, v), make=k in MAKE) for k, v in asked.items() if not there or k in missing]
    return dict(exists=there, example=f, keys=keys, missing=missing)


def secret(name, value=""):
    n = servicekeys.words(name)
    return bool(servicekeys.STRONG.search(n) and not servicekeys.DETAIL.search(n)) or servicekeys.LOGIN.match(value) is not None


DRIVERS = {
    "pgsql": re.compile(r"(?:pg|pg-promise|postgres|psycopg2?(?:-binary)?|asyncpg|pg8000|@prisma/adapter-pg|github\.com/(?:lib/pq|jackc/pgx.*)|gorm\.io/driver/postgres)$"),
    "mariadb": re.compile(r"(?:mysql2?|mariadb|pymysql|mysqlclient|mysql-connector-python|aiomysql|asyncmy|@prisma/adapter-mariadb|github\.com/go-sql-driver/mysql|gorm\.io/driver/mysql)$"),
}
CHOICE = re.compile(r"(?:DB|DATABASE)_(?:CONNECTION|DIALECT|TYPE|DRIVER|CLIENT|ENGINE)$")  # names the kind of database


def db_keys(text):
    """The keys of .env that say how to reach the main database."""
    v = appenv.parse(text)
    url = lambda k: "://" in v[k] and not previewenv.role(k) and (u := previewenv.location(v[k])) and u[0] != "sqlite"  # DIRECT_URL next to DATABASE_URL
    return [k for k in v if previewenv.role(k) not in ("", "other") or CHOICE.fullmatch(servicekeys.words(k)) or url(k)]


def engine_of(words, keys, deps):
    """The engine that these settings and packages speak of."""
    if re.search(r"\bsqlite", words, re.I):
        return ""
    if re.search(r"postgres|pgsql|\b5432\b", words, re.I) or any(k.startswith(("PG", "POSTGRES")) for k in keys):
        return "pgsql"
    if re.search(r"mysql|mariadb|\b330[67]\b", words, re.I):
        return "mariadb"
    return next((e for e, rx in DRIVERS.items() if any(rx.match(x) for x in deps)), "mariadb" if keys else "")


def db_filled(d):
    """The database settings that the owner filled in himself in .env: those are not replaced."""
    have, asked = appenv.parse(detect.read(d, ".env")), appenv.parse(detect.read(d, sample(d)) if sample(d) else "")
    known = lambda k: (r := previewenv.role(k)) == "port" or (r == "host" and have[k] in previewenv.LOCAL) or CHOICE.fullmatch(servicekeys.words(k))
    return [k for k in db_keys(detect.read(d, ".env")) if have[k] not in ("", asked.get(k)) and not known(k)]


def db_of(d, deps):
    """The engine that this project probably wants, and which keys the panel fills in for a new database."""
    mine, example = detect.read(d, ".env"), detect.read(d, sample(d)) if sample(d) else ""
    keys, asked = list(dict.fromkeys([*db_keys(mine), *db_keys(example)])), appenv.parse(example)
    if db_filled(d):
        return dict(suggest="", keys=keys)
    prisma = re.search(r"provider\s*=\s*\"(postgresql|mysql|sqlite)\"", detect.read(d, "prisma/schema.prisma"))
    return dict(suggest=engine_of(" ".join([*(asked.get(k, "") for k in keys), prisma.group(1) if prisma else ""]), keys, deps), keys=keys)


# ---------------------------------------------------------------- the whole answer


def place(folder):
    """The folder in wwwroot that is meant, as a real path."""
    www, rel = APPS_DIR.resolve(), Path(str(folder or ""))
    if rel == Path() or rel.is_absolute() or ".." in rel.parts or not (www / rel).is_dir():
        raise No("folder itu tidak ada di wwwroot", "not_app")
    d = (www / rel).resolve()
    if www not in d.parents:
        raise No("folder itu tautan ke luar wwwroot", "outside")
    if siteroots.SPECIAL.search(str(d)):
        raise No("jalur folder memuat spasi atau karakter khusus, ganti nama foldernya dulu", "not_app")
    return d


def used_by(d):
    """The site that this folder belongs to already, or ""."""
    copy, m = previewrec.owner(d), projects.meta_of(d)
    if copy or m:
        return copy or m["name"]
    served = next((s["name"] for s in siteroots.every() if s["dir"] == d or s["root"] == d or d in s["root"].parents), "")
    # Started by hand, the way the guide told before 1.13: a worker in this folder, and a site that forwards to its port.
    ports = {str(p): n for n in siteroots.names() if (p := projects.port_of_site(n))}
    return served or next((ports[x] for _, wd, cmd in worker.folders("worker") if wd == d for x in re.findall(r"\d{4,5}", cmd) if x in ports), "")


def link_out(d):
    """A file or folder that setting up reads or writes, and that is a link to somewhere else."""
    names = ("package.json", "go.mod", "requirements.txt", "pyproject.toml", ".env", ".venv", "node_modules", "bin", "bin/app", projects.META, *SAMPLES)
    return next((f for f in names if (d / f).is_symlink() and not detect.inside(d, d / f)), "")


def fits(d, kind):
    """The kind that the owner chose instead of the guess: a Django project can also have a server in Node."""
    marks = {"go": ("go.mod",), "python": ("requirements.txt", "pyproject.toml", "manage.py", "app.py", "main.py"), "nextjs": ("package.json",), "node": ("package.json",)}[kind]
    if not any((d / f).is_file() for f in marks):
        raise No(f"folder itu tidak berisi proyek {kind}", "not_app")
    return kind


def look(folder, kind=""):
    """The answer of `app-check`. kind: what the owner chose, otherwise it is recognised."""
    out = dict(ok=False, why="", text="", kind="", framework="", runtime="", versions=[], build="", run="", targets=[], lock="")
    out |= dict(env=dict(exists=False, example="", keys=[], missing=[]), db=dict(suggest="", keys=[]), warn=[])
    try:
        d = place(folder)
        if used := used_by(d):
            raise No(f"folder itu sudah dipakai situs {used}", "taken")
        if bad := link_out(d):
            raise No(f"{bad} di folder itu tautan ke luar foldernya, jadi tidak dipasang", "outside")
        out["kind"] = kind = fits(d, kind) if kind else kind_of(d)
        a = GUESS[kind](d)
        out |= {k: a[k] for k in ("framework", "build", "run", "targets")} | dict(lock=a.get("lock", ""), env=env_of(d), db=db_of(d, a["deps"]))
        out["warn"] = [w for w, on in (("binds_all", a["open"] and LOCAL not in a["run"]), ("dev_server", a.get("dev")), ("no_lock", "lock" in a and not a["lock"])) if on]
        out["runtime"], out["versions"] = pick_runtime(kind, a["need"])
        if out["lock"] == "pnpm" and projects.mise("where", "pnpm").returncode:
            raise No("pnpm belum terpasang; pasang di halaman Runtime", "no_runtime")
        if not a["run"]:
            out |= dict(why="no_start", text=a.get("text") or "perintah untuk menjalankan aplikasi ini tidak ditemukan. Isi sendiri")
    except No as e:
        return out | dict(why=e.why, text=str(e))
    return out | dict(ok=True)


def check(a):
    """`macpanel site app-check`."""
    out = look(a.folder)
    if a.json:
        print(json.dumps(out))
        return 0
    if not out["ok"]:
        print(out["text"])
        return 1
    rows = (("jenis", " ".join(x for x in (LABEL[projects.RT_TOOL[out["kind"]]], out["runtime"], out["framework"]) if x)), ("build", out["build"]), ("run", out["run"] or out["text"]))
    rows += ((".env", ", ".join(k["key"] for k in out["env"]["keys"])), ("database", out["db"]["suggest"]))
    print("\n".join(f"{k:10}{v or '-'}" for k, v in rows))
    return 0
