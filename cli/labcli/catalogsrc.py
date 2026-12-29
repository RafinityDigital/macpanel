"""Extra catalog sources from Git repositories (layer 2 of the Docker app catalog).

A repository holds `<id>.json` + `<id>.compose.yml` per app (same format as the built-in catalog, only the kind `image`). The content comes from a third
party, so it is strictly limited: no kind `git` (build + code patches), no overwriting of built-in apps, folder and site are forced to be the same as
the id, ports in the unprivileged range, limited names for .env variables, and the compose file still goes through the security policy of the panel
(ports only on 127.0.0.1, no privileged, no docker.sock) at installation. The apps are marked as unverified; installing one needs explicit consent
after its content was reviewed (`macpanel docker app inspect`).
"""

import json
import os
import re
import shutil
import subprocess
import time

from labcli.core import HOME, die

DIR = HOME / ".config" / "macminiops" / "catalog"
REG = DIR / "sources.json"
CLONES = DIR / "clones"
GIT = "/usr/bin/git"
SRC_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,19}\Z")
URL_RE = re.compile(r"^https://[A-Za-z0-9][A-Za-z0-9.-]{0,100}\.[a-z]{2,}(:[0-9]{1,5})?/[A-Za-z0-9._~/-]{1,200}\Z")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}\Z")
PATH_RE = re.compile(r"^(/[A-Za-z0-9._~/-]{0,100})?\Z")
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}\Z")
ENV_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}=[^\n\r\x00]{0,300}\Z")
CATEGORIES = {"monitoring", "database", "developer", "productivity", "network", "storage", "media", "other"}
MAX_MANIFEST = 16384
MAX_COMPOSE = 65536
MAX_APPS = 40


def _load():
    try:
        d = json.loads(REG.read_text())
    except (OSError, ValueError):
        d = {}
    d.setdefault("sources", [])
    return d


def _save(d):
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    tmp = REG.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(REG)


def valid_url(u):
    """Only https, no credentials in the URL, no raw IP, no query/fragment."""
    if not isinstance(u, str) or not URL_RE.match(u) or "@" in u or ".." in u:
        return False
    host = u.split("/")[2].split(":")[0]
    return not re.fullmatch(r"[0-9.]+", host) and host != "localhost"


def validate_manifest(m, stem, taken):
    """The reason for the rejection (str), or None when the manifest is safe to load. `taken` = ids that must not be overwritten."""
    if not isinstance(m, dict):
        return "bukan objek"
    if m.get("id") != stem or not ID_RE.match(str(m.get("id", ""))):
        return "id harus sama dengan nama berkas"
    if m["id"] in taken:
        return "bentrok dengan aplikasi bawaan"
    if m.get("kind") != "image":
        return "hanya jenis image yang diizinkan dari sumber luar"
    for k in ("name", "desc"):
        if not isinstance(m.get(k), str) or not 1 <= len(m[k]) <= 400:
            return f"{k} tidak valid"
    if m.get("dir", m["id"]) != m["id"] or m.get("site", m["id"]) != m["id"]:
        return "dir dan site harus sama dengan id"
    port = m.get("port")
    if not isinstance(port, int) or isinstance(port, bool) or not 1024 <= port <= 65535:
        return "port harus 1024-65535"
    tags = m.get("tags")
    if not isinstance(tags, list) or not 1 <= len(tags) <= 20 or not all(isinstance(t, str) and REF_RE.match(t) for t in tags):
        return "tags tidak valid"
    env = m.get("env", [])
    if not isinstance(env, list) or len(env) > 40 or not all(isinstance(x, str) and (x.startswith("#") and len(x) < 300 or ENV_RE.match(x)) for x in env):
        return "env tidak valid"
    if m.get("category", "other") not in CATEGORIES:
        return "kategori tidak dikenal"
    ram = m.get("ram_mb", 0)
    if not isinstance(ram, int) or isinstance(ram, bool) or not 0 <= ram <= 65536:
        return "ram_mb tidak valid"
    op = m.get("open_path", "")
    if not isinstance(op, str) or not PATH_RE.match(op) or ".." in op or "//" in op:
        return "open_path tidak valid"
    if "patches" in m or "repo" in m or "proxy" in m:
        return "patches/repo/proxy tidak diizinkan dari sumber luar"
    return None


def scan_clone(srcid, taken=()):
    """(valid manifests, list of the rejected ones) from one clone of a source."""
    root = CLONES / srcid
    ok, bad = {}, []
    if not root.is_dir() or root.is_symlink():
        return ok, bad
    for f in sorted(root.glob("*.json")):
        if len(ok) >= MAX_APPS:
            bad.append((f.name, "melebihi batas jumlah aplikasi"))
            break
        if f.is_symlink() or f.stat().st_size > MAX_MANIFEST:
            bad.append((f.name, "berkas tidak wajar"))
            continue
        try:
            m = json.loads(f.read_text())
        except ValueError:
            bad.append((f.name, "bukan JSON"))
            continue
        why = validate_manifest(m, f.stem, set(taken) | set(ok))
        c = root / f"{f.stem}.compose.yml"
        if not why and (not c.is_file() or c.is_symlink() or c.stat().st_size > MAX_COMPOSE):
            why = "berkas .compose.yml tidak ada atau tidak wajar"
        if why:
            bad.append((f.name, why))
            continue
        m.update(dir=m["id"], site=m["id"], verified=False, source=srcid, _dir=str(root))
        ok[m["id"]] = m
    return ok, bad


def external_manifests(taken):
    out = {}
    for s in _load()["sources"]:
        if not SRC_ID_RE.match(s.get("id", "")):
            continue
        ok, _ = scan_clone(s["id"], set(taken) | set(out))
        out.update(ok)
    return out


def _git(*args, cwd=None, timeout=180):
    cmd = [GIT, *args]
    try:
        return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=timeout, env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1"))
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"git tidak selesai dalam {timeout} detik")


def add_source(url, sid=None, git=_git):
    if not valid_url(url):
        die("URL sumber tidak valid (wajib https, tanpa kredensial, bukan IP mentah)")
    sid = sid or re.sub(r"[^a-z0-9-]", "-", url.rstrip("/").split("/")[-1].removesuffix(".git").lower())[:20].strip("-") or "sumber"
    if not SRC_ID_RE.match(sid):
        die("id sumber tidak valid")
    d = _load()
    if any(s["id"] == sid for s in d["sources"]):
        die(f"sumber '{sid}' sudah ada")
    if any(s["url"] == url for s in d["sources"]):
        die("URL itu sudah terdaftar")
    CLONES.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    dest = CLONES / sid
    shutil.rmtree(dest, ignore_errors=True)
    r = git("clone", "--depth", "1", "--no-tags", "--config", "core.hooksPath=/dev/null", url, str(dest), timeout=300)
    if r.returncode:
        shutil.rmtree(dest, ignore_errors=True)
        die("clone gagal: " + (r.stderr or r.stdout).strip()[-200:])
    shutil.rmtree(dest / ".git", ignore_errors=True)  # files only; no hooks or history are left
    ok, bad = scan_clone(sid)
    d["sources"].append(dict(id=sid, url=url, added=int(time.time()), synced=int(time.time())))
    _save(d)
    return sid, ok, bad


def sync_source(sid, git=_git):
    d = _load()
    s = next((x for x in d["sources"] if x["id"] == sid), None)
    if not s:
        die(f"sumber '{sid}' tidak ada")
        raise SystemExit(1)
    tmp = CLONES / f".{sid}.new"
    shutil.rmtree(tmp, ignore_errors=True)
    r = git("clone", "--depth", "1", "--no-tags", "--config", "core.hooksPath=/dev/null", s["url"], str(tmp), timeout=300)
    if r.returncode:
        shutil.rmtree(tmp, ignore_errors=True)
        die("sinkron gagal; salinan lama dipertahankan: " + (r.stderr or r.stdout).strip()[-200:])
    shutil.rmtree(tmp / ".git", ignore_errors=True)
    final = CLONES / sid
    old = CLONES / f".{sid}.old"
    shutil.rmtree(old, ignore_errors=True)
    if final.exists():
        final.rename(old)
    tmp.rename(final)
    shutil.rmtree(old, ignore_errors=True)
    s["synced"] = int(time.time())
    _save(d)
    return scan_clone(sid)


def remove_source(sid):
    d = _load()
    if not any(x["id"] == sid for x in d["sources"]):
        die(f"sumber '{sid}' tidak ada")
    d["sources"] = [x for x in d["sources"] if x["id"] != sid]
    _save(d)
    if SRC_ID_RE.match(sid):
        shutil.rmtree(CLONES / sid, ignore_errors=True)


def list_sources():
    out = []
    for s in _load()["sources"]:
        ok, bad = scan_clone(s["id"])
        out.append(dict(id=s["id"], url=s["url"], synced=s.get("synced", 0), apps=sorted(ok), rejected=[dict(file=f, why=w) for f, w in bad]))
    return out


def cmd_source(a):
    if a.sact == "list":
        print(json.dumps(dict(sources=list_sources())))
    elif a.sact == "add":
        sid, ok, bad = add_source(a.url, a.id)
        print(json.dumps(dict(id=sid, apps=sorted(ok), rejected=[dict(file=f, why=w) for f, w in bad])))
    elif a.sact == "sync":
        ok, bad = sync_source(a.id)
        print(json.dumps(dict(id=a.id, apps=sorted(ok), rejected=[dict(file=f, why=w) for f, w in bad])))
    elif a.sact == "remove":
        remove_source(a.id)
        print(f"OK: sumber {a.id} dihapus (aplikasi yang sudah terpasang dari sumber ini tidak disentuh)")
