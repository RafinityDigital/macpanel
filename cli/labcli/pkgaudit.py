"""macpanel audit: known security holes in the composer, npm and pnpm packages of the projects on this Mac.

Only the lock file is used, as a copy in an empty temporary folder: nothing of the project runs, nothing in it is written, and an address in its own composer.json
or .npmrc is never contacted. What leaves this Mac is the names and versions of public packages, to Packagist and the npm registry, the same as with every install.
Private packages of composer and npm projects are taken out first and counted; in a pnpm lock file they cannot be told apart.

One row per package, because a single update usually closes all holes in it."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from labcli import backupdest, repos
from labcli.core import ENV, HOME, MISE, die
from labcli.phpenv import COMPOSER

STATE = HOME / ".config/macminiops/pkg-audit.json"
LOCKS = {"composer.lock": "composer", "package-lock.json": "npm", "pnpm-lock.yaml": "pnpm"}
REGISTRY = "https://registry.npmjs.org/"
PUBLIC = {"registry.npmjs.org", "registry.yarnpkg.com", "registry.npmmirror.com"}  # the last two are public copies of the first
DEPTH = 4
MAX_PROJECTS = 60
MAX_DIRS = 20_000
MAX_LOCK = 30 << 20
MAX_ROWS = 300
SECS = 60
AT_ONCE = 5
ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "": 4}
SEVERITY = {"moderate": "medium", "critical": "critical", "high": "high", "medium": "medium", "low": "low", "info": "low"}


class Unread(Exception):
    """The check could not be done; the text says why. What was found last time stays."""


def find(tops):
    """{project folder: [lock files]}. Does not follow links or look into installed packages. A published copy of a lock file (Modules/Shop and
    public/modules/shop) is the same project and counts once."""
    out, copies, seen = {}, set(), 0
    todo = [(Path(p), 0, "") for p in reversed(tops)]
    while todo and seen < MAX_DIRS and len(out) < MAX_PROJECTS:
        d, deep, site = todo.pop()
        seen += 1
        try:
            with os.scandir(d) as it:
                items = [(e.name, e.is_dir(follow_symlinks=False), e.is_file(follow_symlinks=False)) for e in it]
        except OSError:
            continue
        locks = []
        for n in sorted(n for n, _, is_file in items if is_file and n in LOCKS):
            same = (site, n, digest(d / n))
            if same not in copies:
                copies.add(same)
                locks.append(n)
        if locks and d not in out:
            out[d] = locks
        if deep < DEPTH:
            todo += [(d / n, deep + 1, site or str(d / n)) for n, is_dir, _ in sorted(items, reverse=True) if is_dir and not n.startswith(".") and n not in repos.SKIP]
    return out


def digest(p):
    """The content of a lock file as a short value; a file that cannot be read is like no other."""
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.stat().st_size <= MAX_LOCK else str(p)
    except OSError:
        return str(p)


# ---------------------------------------------------------------- versions: from which one on is it fixed?

NUM = re.compile(r"^v?(\d+(?:\.\d+){0,3})")
BOUND = re.compile(r"^(<=|>=|<|>|==?)?\s*v?(\d+(?:\.\d+){0,3})")


def key(v):
    """(1, 2, 3, 0) for "v1.2.3-beta"; None when it is no number, such as dev-main."""
    m = NUM.match(str(v).strip())
    return tuple(([int(x) for x in m.group(1).split(".")] + [0, 0, 0])[:4]) if m else None


def bounds(part):
    """The conditions of one range: ">=1.0,<1.5", ">=1.0 <1.5" or "1.0 - 1.4"."""
    part = re.sub(r"^\s*(v?\d\S*)\s+-\s+(v?\d\S*)\s*$", r">=\1,<=\2", part)
    return [(m.group(1) or "=", key(m.group(2))) for m in map(BOUND.match, re.split(r"\s*,\s*|\s+(?=[<>=])", part.strip())) if m]


def holds(v, past, conds):
    """Does version v (or, with past, one just above it) meet every condition?"""
    for op, b in conds:
        ok = {"<": v < b, "<=": v < b or (v == b and not past), ">": v > b or (v == b and past), ">=": v >= b, "=": v == b and not past, "==": v == b and not past}[op]
        if not ok:
            return False
    return bool(conds)


def split(text):
    """The ranges of one advisory: "<10.50.4|>=11.0.0,<11.56.1"."""
    return [c for c in map(bounds, re.split(r"\|\|?", text)) if c]


def climb(v, parts):
    """The lowest (version, just above it?) from v on that none of the ranges covers; None when there is none."""
    past = False
    for _ in range(80):
        hit = next((c for c in parts if holds(v, past, c)), None)
        if hit is None:
            return v, past
        top = next(((op, b) for op, b in hit if op in ("<", "<=", "=", "==")), None)
        if top is None:
            return None  # everything from some version on is affected
        v, past = top[1], top[0] != "<"
    return None


def shown(at):
    n = list(at[0])
    while len(n) > 3 and n[-1] == 0:
        n.pop()
    return {"version": ".".join(map(str, n)), "above": at[1]}


def fixes(version, ranges):
    """Where to go from here: {"all": the version that closes every hole, "near": the one of the same major version that closes `closes` of them}. A value is
    {"version", "above"}; above = anything newer than that version, None = there is no fixed version yet. The whole answer is None when the numbers do not explain
    why this version is affected, so that nothing is claimed."""
    v, each = key(version), [split(r) for r in ranges]
    if v is None or not all(any(holds(v, False, c) for c in parts) for parts in each):
        return None
    whole = climb(v, [c for parts in each for c in parts])
    near = max((at for at in (climb(v, parts) for parts in each) if at and at[0][0] == v[0]), default=None)
    if near is None or (whole and whole[0][0] == v[0]):  # everything closed without a new major version: no need for half a step
        return {"all": shown(whole) if whole else None, "near": None, "closes": 0}
    closes = sum(not any(holds(*near, c) for c in parts) for parts in each)
    return {"all": shown(whole) if whole else None, "near": shown(near), "closes": closes}


# ---------------------------------------------------------------- the three package managers


def ask(argv, cwd, env, name):
    try:
        r = subprocess.run(argv, cwd=cwd, env={**ENV, **env}, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=SECS)
    except FileNotFoundError as e:
        raise Unread(f"{name} belum terpasang") from e
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unread(f"pemeriksaan {name} terlalu lama, jadi dihentikan") from e
    i = r.stdout.find("{")
    try:
        d = json.loads(r.stdout[i:]) if i >= 0 else None
    except ValueError:
        d = None
    if not isinstance(d, dict):
        gone = r.returncode == 127 or re.search(r"not found|No such file|couldn't exec|no version is set", r.stderr, re.I)
        raise Unread(f"{name} belum terpasang" if gone else f"{name} tidak bisa memeriksa; periksa internet, lalu coba lagi")
    return d


def lock_json(p):
    try:
        d = json.loads(p.read_text(errors="replace"))
    except (OSError, ValueError) as e:
        raise Unread(f"{p.name} tidak terbaca") from e
    if not isinstance(d, dict):
        raise Unread(f"{p.name} tidak terbaca")
    return d


def row(name, version, dev, holes, to=None, fix="unknown"):
    """holes: [(severity, title, cve, link)]. fix: "version" = see `to`, "yes" = npm can do it, "major" = npm needs a new major version, "none" = no fix yet,
    "unknown" = the source does not say."""
    holes = sorted(
        ((SEVERITY.get(str(s or "").lower(), ""), str(t or "").strip()[:200], str(c or "")[:40], u if str(u or "").startswith("https://") else "") for s, t, c, u in holes),
        key=lambda h: (ORDER[h[0]], h[1]),
    )
    return {
        "name": str(name)[:120],
        "version": str(version)[:40],
        "dev": bool(dev),
        "severity": holes[0][0],
        "n": len(holes),
        "to": to or {"all": None, "near": None, "closes": 0},
        "fix": fix if to is None else "version" if to["all"] or to["near"] else "none",
        "holes": [{"severity": s, "title": t, "cve": c, "link": str(u)[:300]} for s, t, c, u in holes[:5]],
    }


def own_settings(tmp):
    """Settings of npm and pnpm that point into the empty folder, so that no token of the user is read."""
    return ["env", f"XDG_CONFIG_HOME={tmp}", f"npm_config_userconfig={tmp / 'user'}", f"npm_config_globalconfig={tmp / 'global'}", f"npm_config_cache={tmp / 'cache'}"]


def manifest(tmp, src, parts):
    """A package.json with nothing but the wanted packages: no script, no setting."""
    (tmp / "package.json").write_text(json.dumps({"name": "audit", "version": "0.0.0", **{k: src[k] for k in parts if isinstance(src.get(k), dict)}}))


def composer(lock, tmp):
    d, private = lock_json(lock), 0
    for part in ("packages", "packages-dev"):
        every = [p for p in d.get(part) or [] if isinstance(p, dict)]
        d[part] = [p for p in every if str(p.get("notification-url") or "").startswith("https://packagist.org/")]
        private += len(every) - len(d[part])
    have = {str(p.get("name")): (str(p.get("version")), dev) for part, dev in (("packages-dev", True), ("packages", False)) for p in d[part]}
    (tmp / "composer.lock").write_text(json.dumps(d))
    (tmp / "composer.json").write_text("{}")
    env = {"COMPOSER_HOME": str(tmp / "home"), "COMPOSER_CACHE_DIR": str(tmp / "cache")}
    got = ask([COMPOSER, "audit", "--locked", "--no-plugins", "--no-scripts", "--no-interaction", "--format=json"], tmp, env, "Composer")
    if "advisories" not in got:
        raise Unread("Composer tidak bisa memeriksa; periksa internet, lalu coba lagi")
    out = []
    for name, found in got["advisories"].items() if isinstance(got["advisories"], dict) else []:
        found = [x for x in (found.values() if isinstance(found, dict) else found) if isinstance(x, dict)]
        if not found:
            continue
        ver, dev = have.get(name, ("", False))
        to = fixes(ver, [str(x.get("affectedVersions") or "") for x in found])
        out.append(row(name, ver, dev, [(x.get("severity"), x.get("title"), x.get("cve"), x.get("link")) for x in found], to))
    return out, private


def npm(lock, tmp):
    d = lock_json(lock)
    every = {n: x for n, x in d["packages"].items() if isinstance(x, dict)} if isinstance(d.get("packages"), dict) else {}
    if not every.get(""):
        raise Unread("package-lock.json versi lama; jalankan npm install sekali untuk memperbaruinya")
    nodes = {n: x for n, x in every.items() if not n or x.get("inBundle") or urlsplit(str(x.get("resolved") or "")).netloc in PUBLIC}
    private = sum("node_modules/" in n and not x.get("link") for n, x in every.items() if n not in nodes)
    (tmp / "package-lock.json").write_text(json.dumps({**d, "packages": nodes}))
    manifest(tmp, every[""], ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"))
    argv = ["npm", "audit", "--package-lock-only", "--ignore-scripts", "--json", f"--registry={REGISTRY}"]
    got = ask([MISE, "exec", "--", *own_settings(tmp), *argv], tmp, {"MISE_YES": "0"}, "npm")
    if not isinstance(got.get("vulnerabilities"), dict):
        raise Unread("npm tidak bisa memeriksa; periksa internet, lalu coba lagi")
    out = []
    for name, v in got["vulnerabilities"].items():
        own = [x for x in v.get("via") or [] if isinstance(x, dict)]  # the rest only uses a package that is listed itself
        if not own:
            continue
        at = [nodes[n] for n in v.get("nodes") or [] if n in nodes]
        ver = next((x.get("version") for x in at if x.get("version")), "")
        dev = bool(at) and all(x.get("dev") or x.get("devOptional") for x in at)
        fix = v.get("fixAvailable")
        fix = ("major" if isinstance(fix, dict) and fix.get("isSemVerMajor") else "yes") if fix else "none"
        out.append(row(name, ver, dev, [(x.get("severity"), x.get("title"), "", x.get("url")) for x in own], fix=fix))
    return out, private


def pnpm(lock, tmp):
    shutil.copyfile(lock, tmp / "pnpm-lock.yaml")
    src = lock.parent / "package.json"
    manifest(tmp, lock_json(src) if src.is_file() and not src.is_symlink() else {}, ("dependencies", "devDependencies", "optionalDependencies"))
    got = ask([MISE, "exec", "--", *own_settings(tmp), "pnpm", "audit", "--json", f"--registry={REGISTRY}"], tmp, {"MISE_YES": "0"}, "pnpm")
    if not isinstance(got.get("advisories"), dict):
        raise Unread("pnpm tidak bisa memeriksa; periksa internet, lalu coba lagi")
    by = {}
    for x in got["advisories"].values():
        if isinstance(x, dict) and x.get("module_name"):
            by.setdefault(x["module_name"], []).append(x)
    out = []
    for name, found in by.items():
        at = [f for x in found for f in x.get("findings") or [] if isinstance(f, dict)]
        ver = next((str(f["version"]) for f in at if f.get("version")), "")
        to = fixes(ver, [str(x.get("vulnerable_versions") or "") for x in found])
        dev = bool(at) and all(f.get("dev") is True for f in at)
        out.append(row(name, ver, dev, [(x.get("severity"), x.get("title"), next(iter(x.get("cves") or []), ""), x.get("url")) for x in found], to))
    return out, 0


TOOLS = {"composer": composer, "npm": npm, "pnpm": pnpm}


def look(d, locks):
    """[{tool, rows, private, error}] of one project. private: packages that were not checked, because their names stay on this Mac."""
    out = []
    for name in locks:
        tool, src = LOCKS[name], d / name
        rows, private, error = [], 0, ""
        with tempfile.TemporaryDirectory(prefix="lab-audit-") as tmp:
            try:
                if src.stat().st_size > MAX_LOCK:
                    raise Unread(f"{name} terlalu besar")
                rows, private = TOOLS[tool](src, Path(tmp))
            except Unread as e:
                error = str(e)
            except OSError:
                error = f"{name} tidak terbaca"
        rows.sort(key=lambda r: (r["dev"], ORDER[r["severity"]], -r["n"], r["name"]))
        out.append({"tool": tool, "rows": rows[:MAX_ROWS], "private": private, "error": error})
    return out


# ---------------------------------------------------------------- the stored result


def load():
    st = backupdest.read_json(STATE)
    pick = lambda k, kind: [x for x in st[k] if isinstance(x, kind)] if isinstance(st.get(k), list) else []
    return {"at": int(st.get("at") or 0), "projects": pick("projects", dict), "muted": pick("muted", str), "auto": st.get("auto") is not False, "again": st.get("again") is True}


def save(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)


def passing(error):
    """Can this be gone in a few hours? Then the panel tries again before the week is over (auditDue in internal/updates/care.go). A lock file of an old npm or
    a missing program stays: asking about every project four times a day does not help."""
    return error.endswith(("periksa internet, lalu coba lagi", "terlalu lama, jadi dihentikan"))


def scan():
    old = {(p.get("path"), c.get("tool")): c for p in load()["projects"] for c in p.get("checks") or [] if isinstance(c, dict)}
    now, out = int(time.time()), []
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for d, found in pool.map(lambda x: (x[0], look(*x)), find(repos.roots()).items()):
            path = repos.tilde(d)
            checks = []
            for c in found:
                before = old.get((path, c["tool"]))
                if c["error"] and before and before.get("at"):  # no internet today: the holes of last week are still there
                    c = {**before, "error": c["error"]}
                checks.append({"at": 0 if c["error"] else now, **c})
            out.append({"path": path, "checks": checks})
    st = {**load(), "at": now, "projects": out, "again": any(passing(c["error"]) for p in out for c in p["checks"])}
    save(st)
    return st


def show(st):
    print(json.dumps({"at": st["at"], "auto": st["auto"], "projects": [dict(p, muted=p.get("path") in st["muted"]) for p in st["projects"]], "roots": [repos.tilde(p) for p in repos.roots()]}))


def cmd(a):
    st = load()
    if a.act == "scan":
        st = scan()
        if a.json:
            return show(st)
        rows = [r for p in st["projects"] for c in p["checks"] for r in c["rows"]]
        print(f"OK: proyek diperiksa: {len(st['projects'])}, paket yang punya celah: {len(rows)}")
        return None
    if a.act == "auto":
        save({**st, "auto": a.state == "on"})
        print("OK: " + ("celah paket diperiksa tiap minggu" if a.state == "on" else "pemeriksaan mingguan celah paket dimatikan"))
        return None
    if a.act in ("mute", "unmute"):
        if a.path not in [p.get("path") for p in st["projects"]]:
            die("proyek itu tidak ada di daftar. Periksa ulang dulu")
        left = [p for p in st["muted"] if p != a.path]
        save({**st, "muted": [*left, a.path] if a.act == "mute" else left})
        print("OK: " + (f"celah di {a.path} tidak diingatkan lagi" if a.act == "mute" else f"celah di {a.path} diingatkan lagi"))
        return None
    return show(st)
