"""macpanel public check: what is worth knowing before a site is opened to the internet. It warns, and stops nothing.

Read-only. Settings are read as text and never by running the project; links that lead out of its folder are not followed; a script is judged by the
configuration, because opening it would run it. What cannot be looked at is left out of the answer: it must not pass for safe."""

import contextlib
import itertools
import json
import os
import re
from collections import deque
from pathlib import Path
from urllib.parse import quote, unquote

from labcli import apache, appenv, core, dbcore, detect, isolate, isolaterec, previewenv, previewrec, projects, siteroots, waf, worker
from labcli.core import UID, sh
from labcli.public import statements

MAX_NAMES = 5
MAX_ASKED = 50  # files that nginx is asked for
MAX_ENTRIES = 50_000
LEFT = re.compile(r"(?:.+\.(?:sql|sql\.gz|zip|bak|tgz|tar|tar\.[a-z0-9]+)|phpinfo\.php|info\.php|adminer.*\.php|\.env.*)", re.I)
# An archive can belong to the site: a download, or a model that a page loads. Then one of its own pages or scripts names it. The rest of LEFT is told in any case.
ARCHIVE = re.compile(r"(?!\.env)(?!.*\.(?:sql|bak)(?:\.|$)).+\.(?:zip|tgz|tar|tar\.[a-z0-9]+)", re.I)
NAMED = re.compile(r"\.(?:zip|tgz|tar(?:\.[a-z0-9]+)?)(?![\w-]|\.\w)", re.I)
IN_PATH = re.compile(r"[\w.%~+@/-]*")
MAX_PATH = 300
TEXTS = (".html", ".js", ".mjs", ".css")
MAX_TEXTS, MAX_TEXT, MAX_READ = 500, 8 << 20, 64 << 20  # files, bytes of one, bytes of all together
SKIP = {"node_modules", "vendor", ".git"}
DEV = {"local", "dev", "development"}
ON = {"1", "true", "yes", "on", "y", "t"}
PHP_OFF = {"", "0", "false", "(false)", "null", "(null)", "empty", "(empty)"}  # for Laravel every other text is true, also "off"
CACHE = "bootstrap/cache/config.php"
CACHED = re.compile(r"'env' => '([^']*)',\s*'debug' => (true|false)")
MODULE = re.compile(r"""DJANGO_SETTINGS_MODULE["']\s*,\s*["']([\w.]+)["']""")
DEBUG = re.compile(r"^DEBUG[ \t]*(?::[^=\n]+)?=[ \t]*(\S.*)$", re.M)
LOCATION = re.compile(r"""\blocation\s+(?:(=|~\*|~|\^~)\s*)?("[^"]*"|[^\s{]+)""")


# ---------------------------------------------------------------- the project


def project(name, text):
    """(project folder, served folder, record of its app); None for what is not known."""
    root, _ = siteroots.read(name, text)
    if root:
        return siteroots.project_dir(root), root, None
    app = projects.meta_of(core.APPS_DIR / name) if previewrec.is_copy(name) else projects.app_of(name)
    if not app:
        return None, None, None
    d = Path(app["dir"])
    return d, d / "public" if app["kind"] in projects.NODE and (d / "public").is_dir() else None, app


def settings(name, d, app):
    """What the site gets as its environment; None when .env is a link that leads out of the project. What the worker of an app sets itself wins."""
    p = d / ".env"
    if p.is_symlink() and not detect.inside(d, p):
        return None
    f = next((x for x in (worker.plist_path("worker", name), worker.disabled_path("worker", name)) if x.exists()), None) if app else None
    given = worker.read_plist(f).get("EnvironmentVariables") if f else None
    return {**appenv.parse(detect.read(d, ".env")), **({k: str(v) for k, v in given.items()} if isinstance(given, dict) else {})}


def node_env(port):
    """NODE_ENV of the program that listens on this port; "" when it has none, None when nobody listens or it cannot be seen. Nothing else of its environment
    leaves this function."""
    try:
        pids = sh(["/usr/sbin/lsof", "-nP", "-a", "-u", str(UID), f"-iTCP:{port}", "-sTCP:LISTEN", "-t"]).stdout.split() if port else []
        text = sh(["/bin/ps", "-E", "-ww", "-o", "command=", "-p", pids[0]]).stdout if pids else ""
    except (OSError, ValueError):  # ValueError: an environment that is no text
        return None
    if not re.search(r"\s\w+=", text):
        return None
    found = re.findall(r"(?:^|\s)NODE_ENV=(\S*)", text)
    return found[-1] if found else ""


def truth(expr, env):
    """Whether `DEBUG = <expr>` is on, for the ways in which this is usually written; None for any other."""
    expr = re.sub(r"\s+#.*$", "", expr).strip()
    if expr in ("True", "False"):
        return expr == "True"
    m = re.search(r"""["']([A-Za-z_]\w*)["'](?:\s*,\s*(?:default\s*=\s*)?["']?(\w*))?""", expr)
    if not m or env is None or re.search(r"!=|\b(?:not|and|or|if)\b", expr):
        return None
    got = env.get(m[1], m[2] or "").strip().lower()
    asked = re.search(r"(?:==|\bin\b)(.*)$", expr)
    return got in ({w.lower() for w in re.findall(r"\w+", asked[1])} if asked else ON)


def django(d, env):
    """DEBUG as the settings module has it. Importing that module would run the project."""
    m = MODULE.search(detect.read(d, "manage.py"))
    module = (env or {}).get("DJANGO_SETTINGS_MODULE") or (m[1] if m else "")
    if not re.fullmatch(r"\w+(?:\.\w+)*", module):
        return None
    rel = module.replace(".", "/")
    text = detect.read(d, f"{rel}.py") or detect.read(d, f"{rel}/__init__.py")
    found = DEBUG.findall(text)
    if not found:  # off, unless another file sets it
        return "" if text and "import *" not in text else None
    on = truth(found[-1], env)
    return None if on is None else "DEBUG" if on else ""


def debug(d, app, env, cached):
    """The setting that shows visitors the inside of the site when something goes wrong; "" when it is off, None when that is not known."""
    kind = app["kind"] if app else ""
    if kind in projects.NODE:
        now = node_env(app["port"])
        now = (env or {}).get("NODE_ENV") if now is None else now
        return None if now is None else "NODE_ENV" if now == "development" else ""
    if kind == "python" and (d / "manage.py").is_file():
        return django(d, env)
    if env is None and not cached:
        return None
    if kind == "python":
        return next((k for k in ("DEBUG", "FLASK_DEBUG") if env.get(k, "").strip().lower() in ON), "")
    # .env first, also when Laravel has stored other settings: the next deploy stores them again.
    if env and env.get("APP_DEBUG", "").strip().lower() not in PHP_OFF:
        return "APP_DEBUG"
    return CACHE if cached and cached[2] == "true" else ""


def environment(env, cached):
    if env is None and not cached:
        return None
    now = (env or {}).get("APP_ENV", "").strip()
    if now.lower() in DEV:
        return now
    return CACHE if cached and cached[1].lower() in DEV else ""


# ---------------------------------------------------------------- the served folder


def left_behind(root, d):
    """(names relative to the served folder that do not belong there, the nearest first; its own pages and scripts; whether everything was looked at)."""
    base = os.path.realpath(root)
    todo, been, out, texts, n = deque([(str(root), "")]), {base}, [], [], 0
    while todo:
        folder, rel = todo.popleft()
        try:
            with os.scandir(folder) as it:
                entries = sorted(itertools.islice(it, MAX_ENTRIES - n + 1), key=lambda e: e.name)
        except OSError:
            continue
        n += len(entries)
        for e in entries:
            try:
                is_dir = e.is_dir()
            except OSError:
                continue
            if not is_dir:
                if LEFT.fullmatch(e.name):
                    out.append(rel + e.name)
                elif e.name.lower().endswith(TEXTS) and len(texts) < MAX_TEXTS and "/." not in f"/{rel}{e.name}" and os.path.isfile(e.path) and os.path.realpath(e.path).startswith(f"{base}/"):
                    texts.append(e.path)
                continue
            real = os.path.realpath(e.path)
            if e.name in SKIP or real in been or (e.is_symlink() and not detect.inside(d, Path(real))):
                continue
            been.add(real)
            todo.append((e.path, f"{rel}{e.name}/"))
        if n > MAX_ENTRIES:
            return out, texts, False
    return out, texts, True


def named(texts):
    """The archives that these pages and scripts name, each as far as its path is written there. What is past a limit is not read, so an archive that only that names is
    told."""
    out, total = set(), 0
    for path in texts:
        try:
            with open(path, "rb") as f:
                data = f.read(MAX_TEXT + 1)
        except OSError:
            continue
        total += len(data)
        if total > MAX_READ:
            break
        text = data.decode("utf-8", "replace") if len(data) <= MAX_TEXT else ""
        for m in NAMED.finditer(text):
            before = IN_PATH.match(text[max(0, m.start() - MAX_PATH) : m.start()][::-1])[0][::-1]
            out.add(re.sub(r"^(?:\.{0,2}/)+", "", unquote(before + m[0])))
    return out


def runs(path, body):
    """Whether nginx gives this script to PHP. As in nginx: an exact address first, then the first pattern that fits, then the start of the address."""
    rows = []
    for raw, kind, inner in statements(body):
        m = LOCATION.search(re.sub(r"(?m)^\s*#.*$", "", raw)) if kind == "location" and inner is not None else None
        if m:
            rows.append((m[1] or "", m[2].strip('"'), "fastcgi_pass" in inner))
    for how, what, php in rows:
        if how == "=" and what == path:
            return php
    for how, what, php in rows:
        if how in ("~", "~*"):
            try:
                fits = re.search(what, path, re.I if how == "~*" else 0)
            except re.error:  # a pattern that only nginx understands
                fits = php
            if fits:
                return php
    return any(php and path.startswith(what) for how, what, php in rows if how in ("", "^~"))


def given_out(host, rel):
    """Whether nginx sends this file to anybody who asks. Without an answer it counts: the file is there."""
    try:
        status = waf.ask(host, "/" + quote(rel))[0]
    except OSError:
        return True
    return status == 200 or status >= 500


def open_files(host, root, d, app, php):
    """(at most five names of files that a visitor can open, whether everything was looked at)."""
    found, texts, whole = left_behind(root, d)
    out, asked, own = [], 0, None
    for rel in found:
        if len(out) == MAX_NAMES:
            break
        if rel.lower().endswith(".php"):
            if php(f"/{rel}"):
                out.append(rel)
            continue
        parts = rel.split("/")
        if ARCHIVE.fullmatch(parts[-1]):
            own = named(texts) if own is None else own
            if any("/".join(parts[i:]) in own for i in range(len(parts))):
                continue
        if app:  # the app gives these out itself, and is not asked
            out.append(rel)
            continue
        if asked == MAX_ASKED:
            whole = False
            break
        asked += 1
        if given_out(host, rel):
            out.append(rel)
    return out, whole


# ---------------------------------------------------------------- what a break-in would reach


def box(name):
    """(level, detail) of the isolation of a site; None when the record cannot be read."""
    try:
        if isolaterec.of(name):
            return "ok", ""
    except isolaterec.Damaged:
        return None
    why = isolate.look(name)[0]
    return ("ok", why) if why in ("static", "copy") else ("warn", why or "off")


def account(d):
    """(engine, user) with which the project opens its database on this Mac; None when that is not known."""
    try:
        s = previewenv.find(d)
    except previewenv.Refused:
        return None
    if s.remote or s.engine not in previewenv.PORTS:
        return None
    user = previewenv.user_of(d)
    return (s.engine, user) if re.fullmatch(r"[\w.-]{1,63}", user) else None


def admin(d):
    """The database user of the project when it can open every database, "" when it cannot, None when nobody can say."""
    found = account(d)
    if not found:
        return None
    engine, user = found
    if engine == "pgsql":
        r = dbcore.pg_run(f"SELECT rolsuper FROM pg_roles WHERE rolname = '{user}'", ["-At", "-X"])
        said = r.stdout.strip() == "t"
    else:
        r = dbcore.my_run(f"SELECT count(*) FROM mysql.user WHERE user = '{user}' AND Select_priv = 'Y'", ["-N", "-B"], eng=engine)
        said = r.stdout.strip() not in ("", "0")
    return None if r.returncode or not r.stdout.strip() else user if said else ""


# ---------------------------------------------------------------- the answer


def locked(name, body, state):
    """A password in front of the whole site, or in front of its public address (`macpanel public auth`)."""
    own = [re.sub(r"(?m)^\s*#.*$", "", raw) for raw, kind, _ in statements(body) if kind == "auth_basic"]
    if own and not re.search(r"""\bauth_basic\s+["']?off["']?\s*;""", own[-1]):
        return True
    return state["public"].get(name, {}).get("auth") is True


def items(name):
    """[(id, level, detail)], always in the same order."""
    text = siteroots.conf_of(name).read_text(errors="replace")
    body = next((b for _, kind, b in statements(text) if kind == "server" and b is not None and waf.serves(b)), "")
    state, host, covered = waf.load(), waf.host_of(name), waf.covered(name)
    d, root, app = project(name, text)
    out = []

    def say(key, found, level="bad"):
        if found is not None:
            out.append((key, level if found else "ok", found))

    if d:
        env = settings(name, d, app)
        cached = CACHED.search(detect.read(d, CACHE)) if (d / "artisan").is_file() else None
        say("debug", debug(d, app, env, cached))
        say("env_local", environment(env, cached), "warn")
        with contextlib.suppress(SystemExit, OSError):  # the server is off, or not from MacPanel
            say("dbadmin", admin(d))
    secrets = waf.readable(host)
    leaks = [k for k, r in secrets.items() if r == "passed"]
    say("unreadable", ", ".join(leaks) if leaks or "error" not in secrets.values() else None)
    if root:
        by_apache = f"proxy_pass http://127.0.0.1:{apache.PORT};" in text
        names, whole = open_files(host, root, d, app, lambda path: bool(siteroots.read(name, text)[1]) if by_apache else runs(path, body))
        names = [n for n in names if n != ".env" or "env" not in leaks]  # told already
        out.append(("files", "bad", ", ".join(names)) if names else ("files", "ok", "" if whole else "partial"))
        out.append(("hot", "bad" if detect.read(root, "hot", 200).startswith("http") else "ok", ""))
    mode = waf.site(state, name)["mode"] if covered else "off"
    out.append(("waf", "ok" if mode == "block" else "warn", mode))
    out.append(("auto", "ok" if covered and state["auto"]["on"] else "warn", ""))
    out.append(("login", "ok" if locked(name, body, state) else "warn", ""))
    if found := box(name):
        out.append(("isolate", *found))
    return out


def check(a):
    rows = items(waf.active(a.name))
    if a.json:
        print(json.dumps({"items": [{"id": k, "level": level, "detail": detail} for k, level, detail in rows]}))
        return
    for k, level, detail in rows:
        print(f"{level:5} {k:12} {detail}".rstrip())
