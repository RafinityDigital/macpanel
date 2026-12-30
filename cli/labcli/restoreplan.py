"""The contents of a backup and the plan to restore it: sites, databases, workers, cron, and the state of each on this Mac. Read-only.

`read()` opens the backup once and separates two things:
  info  safe to store and show (names, sizes, site-database pairs); never contains .env contents or keys
  raw   what is needed to run it (nginx configuration, plists, secrets); in memory only
Site-database pairs come only from .env, wp-config.php, or the user's choice. A similar name is only mentioned as a suggestion.
"""

import fcntl
import json
import os
import plistlib
import re
import shlex
import shutil
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from labcli import dbver, launchd, restoredb, setup, siteroots, sitesrc, worker
from labcli import restorebox as box
from labcli.core import APPS_DIR, HOME, MISE, PROTECTED, ROOT, SITES, sh, tld
from labcli.dbcore import CRED, DBNAME_RE, RESERVED, NoEngine, exists
from labcli.docker import COMPOSE_FILES
from labcli.dockerapps import MARKER
from labcli.phpenv import COMPOSER, php_home, sock_ok
from labcli.setup import SetupError, t
from labcli.site import SITE_NAME_PAT

STATE = CRED / "restore"
VERSION = 1
FOLDER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,79}\Z")
TASK_RE = re.compile(r"^com\.lab\.(worker|job)\.([a-z][a-z0-9-]{0,45})\Z")
APACHE_PROXY = "8080"
MARGIN = 1 << 30
LOCAL_HOSTS = {"", "127.0.0.1", "localhost", "::1"}
UV = "/opt/homebrew/bin/uv"
HTTPD = "/opt/homebrew/opt/httpd/bin/httpd"


# ---------------------------------------------------------------- result record (no secrets)


def state_file(bid):
    return STATE / f"{bid}.json"


def load_state(bid):
    try:
        d = json.loads(state_file(bid).read_text())
        return d if d.get("version") == VERSION else {}
    except (OSError, ValueError, AttributeError):
        return {}


def save_state(st):
    STATE.mkdir(parents=True, exist_ok=True)
    STATE.chmod(0o700)
    f = state_file(st["info"]["id"])
    tmp = f.with_suffix(".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as w:
        json.dump(dict(st, version=VERSION, saved=int(time.time())), w)
    os.replace(tmp, f)


class Busy(SetupError):
    pass


def lock():
    """A lock for one restore at a time. The lock of a dead process releases itself, so 'running' is never stale."""
    STATE.mkdir(parents=True, exist_ok=True)
    f = open(STATE / ".lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        f.close()
        raise Busy(t("pemulihan lain sedang berjalan; tunggu sampai selesai", "another restore is running; wait until it finishes")) from e
    return f


def running():
    try:
        lock().close()
        return False
    except Busy:
        return True


# ---------------------------------------------------------------- .env and credentials


def dotenv(text):
    out = {}
    for ln in text.splitlines():
        m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", ln)
        if m:
            v = m.group(2)
            q = re.match(r"""^(["'])(.*?)\1""", v)
            out[m.group(1)] = q.group(2) if q else re.sub(r"\s+#.*$", "", v)
    return out


def db_of_env(env):
    """dict(conn, host, port, name, user, password) from DB_* or DATABASE_URL; None when no database is mentioned."""
    if env.get("DB_DATABASE"):
        g = lambda k: env.get("DB_" + k, "")
        return dict(conn=g("CONNECTION").lower(), host=g("HOST"), port=g("PORT"), name=g("DATABASE"), user=g("USERNAME"), password=g("PASSWORD"))
    try:
        u = urlsplit(env.get("DATABASE_URL", ""))
        port = str(u.port or "")
    except ValueError:
        return None
    conn = {"postgres": "pgsql", "postgresql": "pgsql", "mysql": "mysql", "mariadb": "mariadb"}.get(u.scheme.split("+")[0])
    if not conn or len(u.path) < 2:
        return None
    return dict(conn=conn, host=u.hostname or "", port=port, name=unquote(u.path[1:]), user=unquote(u.username or ""), password=unquote(u.password or ""))


def match_db(ref, have):
    """The 'engine:name' that the site configuration means, only when it is certain. have: {engine: {name: ...}}, the contents of the dumps."""
    if not ref or ref["host"] not in LOCAL_HOSTS:
        return None
    if ref["conn"] == "pgsql":
        eng = ["pgsql"]
    elif ref["conn"] in ("", "mysql", "mariadb"):
        eng = {"3306": ["mariadb"], "3307": ["mysql"]}.get(ref["port"]) or (["mariadb"] if ref["conn"] == "mariadb" else ["mariadb", "mysql"])
    else:
        return None
    hit = [e for e in eng if ref["name"] in have.get(e, {})]
    return f"{hit[0]}:{ref['name']}" if len(hit) == 1 else None


# ---------------------------------------------------------------- old -> new paths


class Paths:
    """The paths of the old Mac. Only whole paths are replaced: /Users/ali does not match /Users/alice."""

    def __init__(self, home, root):
        ok = lambda p: isinstance(p, str) and re.fullmatch(r"(/[A-Za-z0-9._@+ -]+){2,20}", p) and ".." not in p.split("/")
        self.root = root if ok(root) else None
        self.home = home if ok(home) else None
        self.pairs = [(o, n) for o, n in ((self.root, str(ROOT)), (self.home, str(HOME))) if o and o != n]

    def swap(self, s):
        for old, new in self.pairs:
            s = re.sub(rf"(?<![A-Za-z0-9._/-]){re.escape(old)}(?=$|[/\s\"';:,)}}\]])", lambda _m, n=new: n, s)
        return s

    def deep(self, v):
        if isinstance(v, str):
            return self.swap(v)
        if isinstance(v, list):
            return [self.deep(x) for x in v]
        return {k: self.deep(x) for k, x in v.items()} if isinstance(v, dict) else v


def old_paths(m, raw):
    if m:
        return Paths(m.get("home"), m.get("root"))
    # An old backup without a manifest: the old MacPanel root is read from its own nginx configuration.
    for text in raw["confs"].values():
        hit = re.search(r"include\s+(/[^;\s]+)/server/nginx/snippets/", text or "")
        if hit and hit.group(1).endswith("/" + raw["prefix"]):
            return Paths(hit.group(1)[: -len(raw["prefix"]) - 1], hit.group(1))
    return Paths(None, None)


# ---------------------------------------------------------------- reading the contents of a backup


def parse_plist(hexed):
    try:
        d = plistlib.loads(bytes.fromhex(hexed))
        d = launchd.plain(d) if isinstance(d, dict) else d
        return d if isinstance(d, dict) and isinstance(d.get("ProgramArguments"), list) and d["ProgramArguments"] and all(isinstance(x, str) for x in d["ProgramArguments"]) else None
    except Exception:  # noqa: BLE001 - a plist from outside: whatever cannot be read is broken
        return None


def folder_of(path, root):
    """(top folder in wwwroot, rest of the path) for a path of the old Mac; None when it is outside wwwroot."""
    base = f"{root}/wwwroot/"
    if not root or not str(path or "").startswith(base):
        return None
    top, _, rest = str(path)[len(base) :].strip("/").partition("/")
    return (top, rest) if top and ".." not in rest.split("/") else None


def site_of_conf(fname, text, raw, paths, tasks):
    name = fname.split(".conf")[0]
    g = lambda p: (m := re.search(p, text or "", re.M)) and m.group(1).strip()
    s = dict(id=name, name=name, kind="static", enabled=fname.endswith(".conf"), folder=None, root="", port=None, php=g(r"php-fpm-dev-(\d+\.\d+)\.sock"), wildcard=f"*.{name}." in (text or ""))
    s["auth"] = bool(g(r"^\s*(auth_basic_user_file)\s"))
    root, port = g(r"^\s*root\s+([^;]+);"), g(r"proxy_pass\s+http://127\.0\.0\.1:(\d+)")
    if port == APACHE_PROXY and raw["apache"].get(name):
        vhost = raw["apache"][name]
        m, v = re.search(r'DocumentRoot\s+"([^"]+)"', vhost), re.search(r"php-fpm-dev-(\d+\.\d+)\.sock", vhost)
        root, port = m.group(1) if m else None, None
        s.update(kind="apache", php=v.group(1) if v else None)
    if root:
        hit = folder_of(root, paths.root)
        if hit:
            s["folder"], s["root"] = hit
        s["kind"] = s["kind"] if s["kind"] == "apache" else "php" if s["php"] else "static"
        s["outside"] = not hit
    elif port:
        s.update(kind="proxy", port=int(port), folder=proxy_folder(name, int(port), raw, paths, tasks))
    return s


def proxy_folder(name, port, raw, paths, tasks):
    """The folder of the app behind a port: from the worker that uses that port, .macpanel.json, or a folder with exactly the same name."""
    for p in tasks.values():
        d = p and folder_of(p.get("WorkingDirectory"), paths.root)
        env = p.get("EnvironmentVariables") if p else None
        if d and (str((env if isinstance(env, dict) else {}).get("PORT")) == str(port) or str(port) in p["ProgramArguments"]):
            return d[0]
    for f, d in raw["folders"].items():
        try:
            if json.loads(d["texts"].get(".macpanel.json", "{}")).get("port") == port:
                return f
        except (ValueError, AttributeError):
            continue
    return name if raw["folders"].get(name, {}).get("dir") else None


def project_dir(s, folder):
    """The project folder (relative to the site folder): where composer.json / package.json is, above public/ or dist/."""
    have = {os.path.dirname(m) for m in folder["marks"]}
    cur = s["root"].strip("/")
    while True:
        if cur in have:
            return cur
        if not cur:
            return ""
        cur = os.path.dirname(cur)


def package_plan(folder, proj):
    """The package and build steps that will run, based only on the markers in the project folder."""
    at = lambda n: f"{proj}/{n}" if proj else n
    has = lambda n: at(n) in folder["marks"]
    out = []
    if has("composer.json"):
        out.append("composer" if has("composer.lock") else "composer_nolock")
    pm = "pnpm" if has("pnpm-lock.yaml") else "npm" if has("package-lock.json") else None
    if pm:
        out.append(pm)
        try:
            scripts = json.loads(folder["texts"].get(at("package.json"), "{}")).get("scripts")
        except (ValueError, AttributeError):
            scripts = None
        if isinstance(scripts, dict) and "build" in scripts:
            out.append("build")
    elif has("package.json"):
        out.append("node_manual")
    if has("uv.lock"):
        out.append("uv")
    elif has("requirements.txt"):
        out.append("pip")
    try:
        if has("go.mod") and json.loads(folder["texts"].get(at(".macpanel.json"), "{}")).get("kind") == "go":
            out.append("go")
    except (ValueError, AttributeError):
        pass
    return out


def task_info(label, p, raw, paths, secret):
    kind, name = TASK_RE.match(label).groups()
    out = dict(id=label, kind=kind, name=name, folder=None, cmd="", schedule="", secret=secret, problem="")
    if p is None or p.get("Label") != label:
        return dict(out, problem="damaged")
    d = folder_of(p.get("WorkingDirectory"), paths.root)
    typ = p.get("LabType") if p.get("LabType") in worker.TYPES else "cmd"
    if typ == "shell" and not (raw["scripts"].get(name) or isinstance(p.get("_script_text"), str)):
        out["problem"] = "script"
    if not d and p.get("WorkingDirectory") != f"{paths.root}/wwwroot":
        out["problem"] = out["problem"] or "outside"
    interval = p.get("StartInterval")
    out.update(folder=d[0] if d else None, type=typ, schedule=str(p.get("LabSchedule") or (f"every {interval}s" if interval else ""))[:100])
    # Arguments can contain a token: anything that looks secret is not shown.
    cmd = " ".join(shlex.quote(x) for x in [os.path.basename(p["ProgramArguments"][0]), *p["ProgramArguments"][1:]])
    out["cmd"] = "" if secret else re.sub(r"(?i)((?:pass\w*|token|secret|key)=?\s*)\S+|(://[^/\s:@]+:)[^/\s@]+(?=@)", lambda m: (m.group(1) or m.group(2)) + "***", cmd)[:200]
    return out


def read(folder, key=None):
    """(info, raw). Checks the checksums of the whole backup first; writes nothing."""
    files = sorted(box.verify(folder))
    if "developer.tar.gz" not in files and not any(f in files for f in box.DUMPS.values()):
        raise SetupError(t("backup ini tidak memuat situs maupun database", "this backup contains no sites and no databases"))
    m = box.read_manifest(folder) if "manifest.json" in files else None
    raw = box.scan(folder)
    paths = old_paths(m, raw)
    sec = box.secrets(folder, key, raw["prefix"]) if key else {}
    plists = {**raw["plists"], **(box.config_tasks(folder) if "config.tar.gz" in files else {})}
    hidden = {hit.group(1): v.hex() for n, v in sec.items() if (hit := box.TASK_FILE.search(n))}
    tasks = {k: parse_plist(v) for k, v in sorted({**plists, **hidden}.items()) if TASK_RE.match(k)}
    dumps = {e: restoredb.databases(folder / f, e) for e, f in box.DUMPS.items() if f in files}
    sites = [site_of_conf(n, c, raw, paths, tasks) for n, c in sorted(raw["confs"].items()) if n.split(".conf")[0] not in PROTECTED]
    used = {s["folder"] for s in sites}
    sites += [
        dict(id=f"folder:{n}", name=n, kind="folder", enabled=True, folder=n, root="", port=None, php=None, wildcard=False, auth=False)
        for n, d in sorted(raw["folders"].items())
        if d["dir"] and n not in used and n[0] != "."
    ]
    env_base = f"{raw['prefix']}/wwwroot/"
    links, how = {}, {}
    for s in sites:
        f = raw["folders"].get(s["folder"] or "")
        s.update(size=f["size"] if f else 0, files=f["files"] if f else 0, project="", steps=[], envs=[], dbs=[], app=False)
        if not f:
            continue
        s["project"] = project_dir(s, f)
        s["steps"] = package_plan(f, s["project"])
        s["app"] = bool(f["marks"])
        base = f"{env_base}{s['folder']}/"
        s["envs"] = sorted(n[len(base) :] for n in sec if n.startswith(base))
        main = os.path.join(s["project"], ".env")
        ref = db_of_env(dotenv(sec[base + main].decode("utf-8", "replace"))) if main in s["envs"] else None
        why = "env"
        wp = f["texts"].get(os.path.join(s["project"], "wp-config.php"))
        if wp and not ref:
            v = json.loads(wp)
            host, _, port = v.get("DB_HOST", "").partition(":")
            ref, why = dict(conn="mysql", host=host, port=port, name=v.get("DB_NAME", "")), "wp"
        dbid = match_db(ref, dumps)
        if dbid:
            s["dbs"].append(dbid)
            links.setdefault(dbid, []).append(s["id"])
            how[dbid] = why
        elif ref and ref["name"]:
            s["db_missing"] = ref["name"][:64]
    norm = lambda n: re.sub(r"[^a-z0-9]", "", n.lower())
    rows = []
    for e, names in dumps.items():
        for n, d in sorted(names.items()):
            i = f"{e}:{n}"
            hint = next((s["id"] for s in sites if i not in links and norm(s["name"]) == norm(n)), None)
            rows.append(dict(id=i, engine=e, label=dbver.LABEL[e], name=n, size=d["size"], tables=d["tables"], sites=links.get(i, []), how=how.get(i, "unknown"), hint=hint))
    listed = [task_info(k, p, raw, paths, k in hidden) for k, p in tasks.items()]
    listed += [
        dict(
            id=w,
            kind=TASK_RE.match(w).group(1),
            name=TASK_RE.match(w).group(2),
            folder=None,
            cmd="",
            schedule="",
            secret=True,
            problem="locked" if "secrets.tar.gz.age" in files and not key else "missing",
        )
        for w in (m or {}).get("workers", [])
        if isinstance(w, str) and TASK_RE.match(w) and w not in tasks
    ]
    old_tld = raw["tld"] or (m or {}).get("tld") or tld()
    docker = (m or {}).get("docker") or {}
    info = dict(
        id=box.backup_id(folder),
        name=folder.name,
        path=str(folder),
        checked=int(time.time()),
        manifest=bool(m),
        skipped=[dict(engine=e, last=box.last_with(folder, e)) for e in (m or {}).get("skipped", [])],
        config="config.tar.gz" in files,
        secrets="secrets.tar.gz.age" in files,
        unlocked=bool(key),
        old_home=paths.home,
        old_root=paths.root,
        old_tld=old_tld if re.fullmatch(r"[a-z][a-z0-9.-]{0,39}", old_tld) else tld(),
        sites=sites,
        databases=rows,
        tasks=listed,
        docker_dumps=[f for f in files if f.startswith("docker-")],
        docker_volumes=[str(v)[:80] for v in docker.get("volumes", [])][:50],
    )
    return info, dict(raw, tasks=tasks, secrets=sec, paths=paths)


# ---------------------------------------------------------------- state on this Mac


def need(what, ok, must, fix, page):
    return dict(what=what, ok=bool(ok), must=must, fix=fix, page=page)


def needs(s):
    """What the site needs on this Mac. must: without it the site cannot be restored; otherwise only the package steps fail."""
    out, v = [], s["php"]
    if v:
        have = php_home(v).exists()
        out.append(need(f"PHP {v}", have and sock_ok(v), True, f"macpanel php install {v}" if not have else f"brew services start php@{v}", "php"))
    if s["kind"] == "apache":
        out.append(need("Apache", Path(HTTPD).exists(), True, "macpanel app install httpd", "apps"))
    st = set(s["steps"])
    if "composer" in st:
        out.append(need("Composer", Path(COMPOSER).exists(), False, "macpanel composer install", "php"))
    for tool, when in (("node", {"npm", "pnpm"}), ("pnpm", {"pnpm"}), ("python", {"pip"}), ("go", {"go"})):
        if st & when:
            ok = Path(MISE).exists() and sh([MISE, "where", tool]).returncode == 0
            out.append(need({"node": "Node.js", "pnpm": "pnpm", "python": "Python", "go": "Go"}[tool], ok, False, f"macpanel runtime use {tool} " + ("lts" if tool == "node" else "latest"), "php"))
    if "uv" in st:
        out.append(need("uv", Path(UV).exists(), False, "brew install uv", "php"))
    return out


def site_exists(name):
    return any((SITES / f"{name}.conf{x}").exists() for x in ("", ".disabled"))


def ours(st, folder):
    """True when this folder in wwwroot was created by this restore (the same inode), not another folder that happens to have the same name."""
    try:
        s = os.lstat(APPS_DIR / folder)
    except OSError:
        return False
    return [s.st_dev, s.st_ino] == st.get("folders", {}).get(folder)


def our_site(st, name):
    rec = st.get("confs", {}).get(name)
    try:
        return bool(rec) and list(os.lstat(rec["path"])[1:3]) == rec["id"]
    except OSError:
        return False


def result(st, kind, i, live):
    r = st.get("results", {}).get(f"{kind}:{i}") or {}
    if r.get("status") in ("run", "wait") and not live:  # its process died halfway: do not show "running" forever
        again = t("Pulihkan lagi; langkah yang sudah selesai dilewati.", "Restore again; finished steps are skipped.")
        return dict(r, status="fail", error=t("terputus sebelum selesai", "interrupted before it finished"), fix=again)
    return r


def site_over(s):
    """(on this Mac?, why it cannot be replaced) for a site of the backup."""
    d = APPS_DIR / s["folder"] if s["folder"] else None
    address = s["kind"] != "folder" and site_exists(s["name"])
    if not address and not (d and os.path.lexists(d)):
        return False, ""
    if not d or not s["files"]:
        return True, t("foldernya tidak ada di backup ini", "its folder is not in this backup")
    if d.is_symlink() or (d.exists() and not d.is_dir()):
        return True, t("foldernya di Mac ini berupa tautan", "its folder on this Mac is a link")
    if any((d / f).exists() for f in (MARKER, *COMPOSE_FILES)):
        return True, t("berjalan di Docker, dan datanya tidak ada di backup", "it runs in Docker, and its data is not in the backup")
    now = sitesrc.folder_of(s["name"]) if address else None
    if now and now != d.resolve():
        return True, t(f"alamatnya sekarang memakai folder lain ({now.name})", f"its address now uses another folder ({now.name})")
    return True, ""


def php_now(s):
    """The PHP version of a site whose address stays on this Mac: that one runs it, not the version in the backup. "" when there is no such address."""
    f = siteroots.conf_of(s["name"]) if s["kind"] != "folder" and site_exists(s["name"]) else None
    return siteroots.read(s["name"], f.read_text(errors="replace"))[1] if f else ""


def db_over(d):
    if not db_here(d) or restoredb.unfinished(d["engine"], d["name"]):
        return False, ""
    if not (restoredb.PROJ / f"{d['name']}.{d['engine']}.env").is_file():
        return True, t("dibuat di luar panel, jadi isinya tidak bisa diganti dari sini", "it was not created by the panel, so its contents cannot be replaced from here")
    return True, ""


def refused(why):
    return t(f"sudah ada di Mac ini dan tidak bisa diganti: {why}", f"already on this Mac and cannot be replaced: {why}")


def site_block(s, st, done=False):
    """(why it cannot be selected, does selecting it replace what is on this Mac)."""
    if (s["kind"] != "folder" and not re.fullmatch(SITE_NAME_PAT, s["name"])) or (s["folder"] and not FOLDER_RE.match(s["folder"])):
        return t("nama foldernya tidak didukung", "its folder name is not supported"), False
    if s.get("outside"):
        return t("foldernya di luar wwwroot, jadi tidak ikut backup", "its folder is outside wwwroot, so it is not in the backup"), False
    lack = next((n for n in s["needs"] if n["must"] and not n["ok"]), None)
    lack = t(f"{lack['what']} belum terpasang atau belum berjalan", f"{lack['what']} is not installed or not running") if lack else ""
    here, why = site_over(s)
    if done:
        return "", here and not (why or lack)
    others = s["folder"] and os.path.lexists(APPS_DIR / s["folder"]) and not ours(st, s["folder"])
    if here and (others or (s["kind"] != "folder" and site_exists(s["name"]) and not our_site(st, s["name"]))):
        return (refused(why or lack), False) if why or lack else ("", True)
    return lack, False


def engine_up(eng, seen={}):  # noqa: B006 - remembered for one command
    if eng not in seen:
        seen[eng] = setup.answers(eng)
    return seen[eng]


def db_block(d, done=False):
    """Same as site_block, for a database."""
    if not DBNAME_RE.match(d["name"]) or d["name"] in RESERVED:
        return t("nama databasenya tidak didukung untuk pemulihan otomatis", "its database name is not supported for automatic restore"), False
    if not engine_up(d["engine"]):
        return t(f"{d['label']} belum terpasang atau belum berjalan", f"{d['label']} is not installed or not running"), False
    here, why = db_over(d)
    if done:
        return "", here and not why
    return (refused(why) if why else ""), here and not why


def db_here(d):
    try:
        return exists(d["engine"], d["name"])
    except (NoEngine, OSError):
        return False


def task_block(k):
    why = {
        "damaged": t("definisinya di backup rusak", "its definition in the backup is damaged"),
        "script": t("isi skripnya tidak ada di backup", "its script is not in the backup"),
        "outside": t("berjalan di luar folder situs", "it runs outside the site folders"),
        "locked": t("definisinya memuat rahasia; masukkan kunci backup untuk membukanya", "its definition contains secrets; enter the backup key to open it"),
        "missing": t("definisinya tidak ada di backup ini", "its definition is not in this backup"),
    }.get(k["problem"])
    if why:
        return why
    if k["name"] in worker.names(k["kind"]) or k["name"] in worker.disabled_names(k["kind"]):
        return t("sudah ada di Mac ini", "already exists on this Mac")
    return ""


def missing(info):
    """What is missing from this backup, in sentences."""
    out = [box.skipped_text(x["engine"], x["last"]) for x in info.get("skipped", [])]  # .get: a check that was saved before the update
    if not info["manifest"]:
        out.append(t("Daftar paket tidak ada: backup ini dibuat MacPanel versi lama.", "No package list: this backup was made by an older MacPanel."))
    if not info["config"]:
        out.append(t("Worker dan cron tidak ada di backup ini. Buat lagi di halaman Worker dan cron.", "Workers and cron jobs are not in this backup. Create them again on the Workers and cron page."))
    if not info["secrets"]:
        out.append(
            t(
                "Berkas .env dan kata sandi tidak ada di backup ini: enkripsi belum diatur saat backup dibuat.",
                "The .env files and passwords are not in this backup: encryption was not set up when it was made.",
            )
        )
    if not info["databases"]:
        out.append(t("Tidak ada database proyek di backup ini.", "There are no project databases in this backup."))
    return out


def overlay(st):
    """info + the current state: what can be selected, what is already done, and the reason when something cannot be selected."""
    info, live = st["info"], running()
    out = dict(info, tld=tld(), missing=missing(info), running=live, free=free_space(), run=st.get("run"))
    out["same_home"] = info["old_root"] in (None, str(ROOT))
    sites = [dict(s, php=php_now(s) or s["php"]) for s in info["sites"]]
    out["sites"] = [dict(s, needs=needs(s), result=result(st, "site", s["id"], live)) for s in sites]
    for s in out["sites"]:
        done = s["result"].get("status") in ("ok", "todo") and (not s["folder"] or ours(st, s["folder"])) and (s["kind"] == "folder" or site_exists(s["name"]))
        s["done"] = done and s["result"]["status"] == "ok"
        s["blocked"], s["exists"] = site_block(s, st, done)
    out["databases"] = [dict(d, result=result(st, "db", d["id"], live)) for d in info["databases"]]
    for d in out["databases"]:
        up = engine_up(d["engine"])
        d["engine_up"] = up
        d["done"] = d["result"].get("status") == "ok" and up and db_here(d)
        d["blocked"], d["exists"] = db_block(d, d["done"])
    out["tasks"] = [dict(k, result=result(st, "task", k["id"], live)) for k in info["tasks"]]
    for k in out["tasks"]:
        k["on"] = k["name"] in worker.names(k["kind"])
        k["done"] = k["result"].get("status") == "ok" and (k["on"] or k["name"] in worker.disabled_names(k["kind"]))
        k["blocked"] = "" if k["done"] else task_block(k)
    return out


def free_space():
    p = APPS_DIR if APPS_DIR.is_dir() else HOME
    return shutil.disk_usage(p).free


def space_needed(info, folders, dbs):
    """What is replaced moves aside on the same disk, so it needs no extra space."""
    size = {s["folder"]: s["size"] for s in info["sites"] if s["folder"]}
    return sum(size[f] for f in folders) + 2 * sum(d["size"] for d in info["databases"] if d["id"] in dbs) + MARGIN


# ---------------------------------------------------------------- list of backups


def listing():
    """Backups on all mounted disks, also those never selected as a location on this Mac, and on disks that are not mounted."""
    from labcli import backuploc as loc

    rows, seen = [], set()
    for x in [loc.INTERNAL, *(v["id"] for v in loc.volumes() if v["found"] and v["supported"])]:
        try:
            found = loc.scan_root(x)
        except OSError:
            continue
        rows += [dict(r, available=True) for r in found]
        seen.add(x)
    rows += [dict(i, available=False) for i in loc.load_catalog()["items"] if i["loc"] not in seen and not loc.is_mounted(i["loc"])]
    rows += [dict(r, available=True) for x in {i["loc"] for i in loc.load_catalog()["items"]} - seen if loc.is_mounted(x) for r in _scan(loc, x)]
    out, making = [], loc.backup_running(ROOT / "backup/.lock/pid")
    for r in sorted(rows, key=lambda r: (r["available"], r["name"]), reverse=True):
        f = set(r["files"])
        complete = "SHA256SUMS" in f and ("developer.tar.gz" in f or bool(f & set(box.DUMPS.values()))) and not (r["available"] and loc.incomplete(loc.root_of(r["loc"]) / r["name"]))
        out.append(
            dict(
                loc=r["loc"],
                disk=loc.display_name(r["loc"]),
                name=r["name"],
                at=r["at"],
                size=r["size"],
                available=r["available"],
                complete=complete,
                making=making and not complete and r["available"] and not out,  # the one being written is always the newest
                old="manifest.json" not in f,
                secrets="secrets.tar.gz.age" in f,
                skipped=r.get("skipped", []),
            )
        )
    act = loc.active()
    return dict(backups=out, active=dict(loc=act, disk=loc.display_name(act), mounted=loc.is_mounted(act)), running=running(), last=last_run())


def _scan(loc, x):
    try:
        return loc.scan_root(x)
    except OSError:
        return []


def last_run():
    """The last restore (backup name and when), to continue after the page is reloaded."""
    best = None
    for f in STATE.glob("*.json") if STATE.is_dir() else []:
        st = load_state(f.stem)
        if st.get("run") and (best is None or st["run"]["at"] > best["at"]):
            best = dict(st["run"], id=f.stem, name=st["info"]["name"])
    return best


def by_location(loc_, name):
    from labcli import backuploc as loc

    if not loc.valid_loc(loc_) or not loc.NAME_RE.match(name or ""):
        raise SetupError(t("lokasi atau nama backup tidak valid", "invalid backup location or name"))
    p = loc.root_of(loc_) / name
    if not loc.is_mounted(loc_):
        raise SetupError(t(f"disk {loc.display_name(loc_)} tidak terpasang. Colokkan disknya, lalu coba lagi", f"the disk {loc.display_name(loc_)} is not connected. Connect it, then try again"))
    if p.is_symlink() or not p.is_dir():
        raise SetupError(t(f"backup {name} tidak ada di lokasi itu", f"backup {name} is not in that location"))
    return p
