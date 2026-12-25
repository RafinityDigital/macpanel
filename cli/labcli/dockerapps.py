"""lab docker app: catalog of Docker apps based on manifests (install, remove, choose a version).

The manifests are in labcli/dockerapps/*.json. Installation: choose a version (closed list from git ls-remote) -> clone -> patch -> .env (never overwrites
an existing one) -> compose up (with the security policy of the panel and retries) -> nginx site -> test.
Removal: the containers and the site are deleted, the data is kept; --delete-data also deletes the volumes, images and folder.
"""

import contextlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from labcli import docker as dkr
from labcli.core import OPS, ROOT, die, tld
from labcli.core import site_exists as core_site_exists

MANIFESTS = Path(__file__).parent / "dockerapps"
GIT = "/usr/bin/git"
MARKER = ".macpanel-app.json"
LOCALTIME = "/etc/localtime"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}\Z")
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,60}\Z")
RETRIES = 5


def www():
    return (ROOT / "wwwroot").resolve()


def _valid_common(m, stem):
    return isinstance(m, dict) and ID_RE.match(str(m.get("id", ""))) and m["id"] == stem


def _sub_tld(v):
    """Replace {tld} in all texts of a built-in manifest with the local domain suffix in effect."""
    if isinstance(v, str):
        return v.replace("{tld}", tld())
    if isinstance(v, list):
        return [_sub_tld(x) for x in v]
    if isinstance(v, dict):
        return {k: _sub_tld(x) for k, x in v.items()}
    return v


def builtin_manifests():
    out = {}
    for f in sorted(MANIFESTS.glob("*.json")):
        m = json.loads(f.read_text())
        if _valid_common(m, f.stem):
            m = _sub_tld(m)
            m.setdefault("kind", "git")
            m["verified"] = True
            m["source"] = "builtin"
            m["_dir"] = str(MANIFESTS)
            out[m["id"]] = m
    return out


def manifests():
    """The built-in (curated) catalog + manifests from the extra Git sources. An outside source cannot overwrite a built-in one."""
    from labcli import catalogsrc

    out = builtin_manifests()
    for mid, m in catalogsrc.external_manifests(set(out)).items():
        out[mid] = m
    return out


def manifest(app_id):
    m = manifests().get(app_id or "")
    if not m:
        die(f"aplikasi '{app_id}' tidak ada di katalog")
        raise SystemExit(1)
    return m


def app_dir(m):
    d = www() / m["dir"]
    if d.parent != www() or d.is_symlink():
        die("folder aplikasi tidak valid")
    return d


def git(*args, cwd=None, timeout=120):
    cmd = [GIT, *args]
    try:
        return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=timeout, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except subprocess.TimeoutExpired:  # an ordinary failure: the caller cleans up the half-finished clone
        return subprocess.CompletedProcess(cmd, 124, "", f"git tidak selesai dalam {timeout} detik")


def marker(d):
    try:
        return json.loads((d / MARKER).read_text())
    except (OSError, ValueError):
        return {}


def write_marker(d, **kw):
    tmp = d / (MARKER + ".tmp")
    try:
        tmp.write_text(json.dumps(dict(marker(d), **kw)))
        os.replace(tmp, d / MARKER)  # a full disk must not truncate it: a running app would show as "not installed" and its folder as someone else's
    finally:
        tmp.unlink(missing_ok=True)


def remote_ok(d, m):
    r = git("-C", str(d), "remote", "get-url", "origin", timeout=20)
    return r.returncode == 0 and r.stdout.strip().rstrip("/").removesuffix(".git") == m["repo"].rstrip("/").removesuffix(".git")


def current_ref(d):
    r = git("-C", str(d), "describe", "--tags", "--always", timeout=20)
    return r.stdout.strip() if r.returncode == 0 else ""


def own_site(m):
    """Site named m['site']: True = forwards to the port of this app, False = belongs to another project, None = does not exist. Paused sites count too."""
    f = dkr.compose_file(www() / m["dir"])
    ports = {str(m["port"]), *re.findall(r"127\.0\.0\.1:(\d+):", f.read_text(errors="replace") if f else "")}  # the manifest port can change between versions
    for ext in (".conf", ".conf.disabled"):
        with contextlib.suppress(FileNotFoundError):
            text = (OPS / "nginx/sites" / f"{m['site']}{ext}").read_text(errors="replace")
            return bool(ports & set(re.findall(r"proxy_pass\s+http://127\.0\.0\.1:(\d+)", text)))
    return None


def site_exists(m):
    return (OPS / "nginx/sites" / f"{m['site']}.conf").exists() and own_site(m) is True


def need_free_site(m):
    if own_site(m) is False:
        die(f"nama situs {m['site']}.{tld()} sudah dipakai proyek lain. Hapus atau ganti nama situs itu dulu; tidak ada yang diubah")


def containers(m):
    """(total, running) containers of the compose project."""
    if not dkr.running():
        return 0, 0
    r = dkr.dk("ps", "-a", "--filter", f"label=com.docker.compose.project={m['dir']}", "--format", "{{.State}}")
    if isinstance(r, int):
        return 0, 0
    st = [x for x in r.stdout.split() if x]
    return len(st), sum(1 for x in st if x == "running")


def is_image(m):
    return m.get("kind") == "image"


def status(m):
    d = www() / m["dir"]
    mk = marker(d) if d.is_dir() else {}
    total, up = (0, 0)
    if d.is_symlink():  # a project of the user that happens to have the same name: not part of the catalog, and it must not break the whole list
        has = False
    elif is_image(m):
        has = d.is_dir() and dkr.compose_file(d) is not None and mk.get("id") == m["id"]
    else:
        has = d.is_dir() and dkr.compose_file(d) is not None and remote_ok(d, m)
    if not has:
        state = "not_installed"
    elif mk.get("state") == "removed":
        state = "removed"
    else:
        total, up = containers(m)
        state = "running" if up else "stopped"
        if mk.get("state") == "installing" and not total:
            state = "removed"  # install failed before any container existed: folder, .env and volumes exist, so it can be installed again or its data deleted
    if state == "removed":
        total, up = (0, 0)
    return dict(
        id=m["id"],
        name=m["name"],
        desc=m["desc"],
        state=state,
        ref=(mk.get("ref") or ("" if is_image(m) else current_ref(d))) if has else "",
        site=f"{m['site']}.{tld()}" if has and site_exists(m) else "",
        containers=total,
        running=up,
        data_kept=state == "removed",
        kind=m.get("kind", "git"),
        category=m.get("category", "other"),
        ram_mb=int(m.get("ram_mb", 0) or 0),
        verified=bool(m.get("verified", False)),
        source=m.get("source", "builtin"),
        notes=m.get("notes", ""),
        open_path=m.get("open_path", ""),
    )


def refs(m):
    """List of the versions that may be chosen: tags that match the pattern (newest first) + the main branch. Closed: it does not accept free refs.
    Apps of the kind image: a fixed list of tags from the manifest (no network)."""
    if is_image(m):
        return [dict(ref=t, kind="tag") for t in m["tags"]]
    r = git("ls-remote", "--tags", "--refs", m["repo"], timeout=90)
    if r.returncode:
        die("tidak bisa membaca daftar versi dari GitHub: " + (r.stderr or r.stdout).strip()[-200:])
    tags = []
    for ln in r.stdout.splitlines():
        name = ln.split("refs/tags/")[-1].strip()
        if re.match(m["tag_re"], name):
            tags.append(name)
    tags.sort(key=lambda t: [int(x) for x in re.findall(r"\d+", t)], reverse=True)
    return [dict(ref=t, kind="tag") for t in tags] + [dict(ref=m["branch"], kind="branch")]


def apply_patches(d, m):
    done, skipped = [], []
    for p in m.get("patches", []):
        f = (d / p["file"]).resolve()
        if d.resolve() not in f.parents or not f.is_file():
            skipped.append(p["file"])
            continue
        s = f.read_text()
        if p["to"] in s:
            done.append(p["file"])
        elif p["from"] in s:
            f.write_text(s.replace(p["from"], p["to"], 1))
            done.append(p["file"])
        else:
            skipped.append(p["file"])
    return done, skipped


def write_env(d, m):
    f = d / ".env"
    if f.exists():
        return False
    body = "\n".join(ln.replace("{random}", secrets.token_hex(24)) for ln in m["env"]) + "\n"
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as h:
        h.write(body)
    return True


def compose_base(d, f):
    return ["compose", "-f", str(f), "--project-directory", str(d), "-p", d.name]


def compose_up(d, log=print):
    f = dkr.compose_file(d)
    errs = dkr.policy_errors(dkr.compose_cfg(d, f), d.resolve())
    if errs:
        die("ditolak oleh kebijakan keamanan: " + "; ".join(errs))
    for i in range(1, RETRIES + 1):
        # --build is required: without it compose reuses the old image although the code has changed version, so that the recorded version differs from the
        # running one. When the code has not changed, the cached layers make it fast.
        if dkr.dk(*compose_base(d, f), "up", "-d", "--build", "--remove-orphans", stream=True) == 0:
            return
        log(f"percobaan {i}/{RETRIES} gagal (biasanya jaringan memutus unduhan); lapisan yang sudah jadi tersimpan")
        time.sleep(5)
    die("pembangunan gagal setelah beberapa percobaan; jalankan lagi, kemajuan tersimpan")


def wait_http(port, tries=40):
    """Healthy when there is any HTTP answer below 500. A 4xx code (e.g. 401, or 404 before the initial setup) means that the app is alive."""
    import urllib.error
    import urllib.request

    for _ in range(tries):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
                if r.status < 500:
                    return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return True
        except Exception:
            pass
        time.sleep(3)
    return False


def site_add(m):
    if own_site(m) is None:
        r = subprocess.run([str(OPS / "scripts/lab"), "site", "add", m["site"], str(m["port"])], text=True, capture_output=True, timeout=120)
        if r.returncode:
            die("situs nginx gagal dibuat: " + (r.stderr or r.stdout).strip()[-200:])


def site_remove(m):
    # A paused site only has <name>.conf.disabled; check both so that removing the app does not leave it behind (that leftover used to show up twice in the
    # Websites list after the app was installed again). A site of someone else with that name is not touched.
    if core_site_exists(m["site"]) and own_site(m):
        r = subprocess.run([str(OPS / "scripts/lab"), "site", "remove", m["site"]], text=True, capture_output=True, timeout=120)
        if r.returncode:
            die("situs nginx gagal dihapus: " + (r.stderr or r.stdout).strip()[-200:])


def free_gb(path):
    return shutil.disk_usage(path).free / 1e9


def mac_tz():
    """Time zone of this Mac (e.g. Europe/Berlin) from the link /etc/localtime; UTC when it is not readable."""
    m = re.search(r"/zoneinfo/([A-Za-z0-9_+/-]{1,64})\Z", os.path.realpath(LOCALTIME))
    return m.group(1) if m else "UTC"


def render_compose(m, tag):
    src = Path(m["_dir"]) / f"{m['id']}.compose.yml"
    if not src.is_file() or src.is_symlink() or src.stat().st_size > 65536:
        die(f"compose bawaan {m['id']} tidak ada atau terlalu besar")
    return src.read_text().replace("{tag}", tag).replace("{port}", str(m["port"])).replace("{tld}", tld()).replace("{tz}", mac_tz())


def write_new_file(path, body, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w") as h:
        h.write(body)


def install_image(a, m, log=print):
    if a.ref not in {r["ref"] for r in refs(m)}:
        die(f"versi '{a.ref}' tidak ada di daftar manifest")
    if not m.get("verified") and not getattr(a, "accept_unverified", False):
        die(f"{m['name']} berasal dari sumber katalog yang belum diverifikasi; tinjau isinya lalu ulangi dengan --accept-unverified")
    d = app_dir(m)
    st = status(m)["state"]
    mk = marker(d)
    resume = mk.get("id") == m["id"] and mk.get("state") == "installing"
    if st in ("running", "stopped") and not resume:
        die(f"{m['name']} sudah terpasang; hapus dulu bila ingin memasang versi lain")
    if d.exists() and st != "removed" and not resume and any(d.iterdir()):
        die(f"folder {d.name} sudah ada tetapi bukan {m['name']}; tidak ditimpa")
    need_free_site(m)
    need = m.get("min_free_gb", 3)
    if free_gb(www()) < need:
        die(f"ruang disk kurang dari {need} GB")
    log(f"[1/4] menyiapkan {m['name']} {a.ref}")
    d.mkdir(exist_ok=True)
    if st != "removed":
        write_marker(d, id=m["id"], ref=a.ref, state="installing")  # marker of the panel: a failed installation can be repeated
    (d / "docker-compose.yml").write_text(render_compose(m, a.ref))  # overwritten: the built-in compose file is the source of truth (it holds no data)
    log("[2/4] menyiapkan .env" + (" (baru, rahasia acak)" if write_env(d, m) else " (yang ada dipakai, tidak diubah)"))
    log("[3/4] mengunduh image dan menyalakan container")
    compose_up_image(d, log)
    log("[4/4] membuat situs nginx dan menguji")
    site_add(m)
    write_marker(d, id=m["id"], ref=a.ref, state="installed")
    if not wait_http(m["port"], tries=m.get("wait_tries", 60)):
        die(f"container jalan tetapi 127.0.0.1:{m['port']} belum menjawab; lihat log proyek")
    print(f"OK: {m['name']} {a.ref} terpasang di https://{m['site']}.{tld()}")
    if m.get("notes"):
        print("Catatan:", m["notes"])


def compose_up_image(d, log=print):
    f = dkr.compose_file(d)
    errs = dkr.policy_errors(dkr.compose_cfg(d, f), d.resolve())
    if errs:
        die("ditolak oleh kebijakan keamanan: " + "; ".join(errs))
    for i in range(1, RETRIES + 1):
        if dkr.dk(*compose_base(d, f), "up", "-d", "--pull", "missing", "--remove-orphans", stream=True) == 0:
            return
        log(f"percobaan {i}/{RETRIES} gagal (biasanya jaringan memutus unduhan); lapisan yang sudah terunduh tersimpan")
        time.sleep(5)
    die("pengunduhan atau penyalaan gagal setelah beberapa percobaan; jalankan lagi, kemajuan tersimpan")


def inspect_app(m):
    """The summary that the user reviews before installing: image, ports, volumes, names of the .env variables. From the compose file AFTER rendering."""
    import tempfile

    tag = m["tags"][0] if is_image(m) else ""
    out = dict(
        id=m["id"],
        name=m["name"],
        verified=bool(m.get("verified")),
        source=m.get("source", "builtin"),
        services=[],
        env_names=[ln.split("=", 1)[0] for ln in m.get("env", []) if ln and not ln.startswith("#") and "=" in ln],
    )
    if not is_image(m):
        return out
    dkr.need_running()
    with tempfile.TemporaryDirectory() as td:
        d = Path(td).resolve()
        f = d / "docker-compose.yml"
        f.write_text(render_compose(m, tag))
        cfg = dkr.compose_cfg(d, f)
    for name, sv in (cfg.get("services") or {}).items():
        out["services"].append(
            dict(
                name=name,
                image=str(sv.get("image", "")),
                ports=[f"{p.get('host_ip', '')}:{p.get('published', '')}->{p.get('target', '')}" for p in sv.get("ports") or [] if isinstance(p, dict)],
                volumes=[str(v.get("source", "")) + ":" + str(v.get("target", "")) for v in sv.get("volumes") or [] if isinstance(v, dict)],
            )
        )
    out["policy_errors"] = dkr.policy_errors(cfg, d)
    return out


def install(a, log=print):
    m = manifest(a.id)
    if is_image(m):
        dkr.need_running()
        if not REF_RE.match(a.ref or ""):
            die("versi tidak valid")
        return install_image(a, m, log)
    dkr.need_running()
    if not REF_RE.match(a.ref or ""):
        die("versi tidak valid")
    allowed = {r["ref"] for r in refs(m)}
    if a.ref not in allowed:
        die(f"versi '{a.ref}' tidak ada di daftar (tag atau {m['branch']})")
    d = app_dir(m)
    s = status(m)
    # A folder without a single container = the previous build failed; installing again continues it (the layers are cached).
    if s["state"] == "running" or (s["state"] == "stopped" and s["containers"] > 0):
        die(f"{m['name']} sudah terpasang; hapus dulu bila ingin memasang versi lain")
    if d.exists() and not (dkr.compose_file(d) and remote_ok(d, m)):
        die(f"folder {d.name} sudah ada tetapi bukan {m['name']}; tidak ditimpa")
    need_free_site(m)
    need = m.get("min_free_gb", 5)
    if free_gb(www()) < need:
        die(f"ruang disk kurang dari {need} GB")
    log(f"[1/5] mengambil {m['name']} {a.ref}")
    if not d.exists():
        r = git("clone", "--depth", "1", "--branch", a.ref, m["repo"], str(d), timeout=600)
        if r.returncode:
            shutil.rmtree(d, ignore_errors=True)
            die("clone gagal: " + (r.stderr or r.stdout).strip()[-200:])
    else:
        git("-C", str(d), "checkout", "-q", "--", ".", timeout=60)  # drop the old patches; .env and data (ignored by git) are not touched
        r = git("-C", str(d), "fetch", "--depth", "1", "origin", a.ref, timeout=600)
        if r.returncode:
            die("fetch gagal: " + (r.stderr or r.stdout).strip()[-200:])
        r = git("-C", str(d), "checkout", "-q", "-f", "FETCH_HEAD", timeout=60)
        if r.returncode:
            die("checkout gagal: " + (r.stderr or r.stdout).strip()[-200:])
    log("[2/5] menerapkan tambalan keamanan")
    done, skipped = apply_patches(d, m)
    for s in skipped:
        log(f"  tambalan dilewati (pola tidak ditemukan di versi ini): {s}")
    log("[3/5] menyiapkan .env" + (" (baru, kunci LLM kosong)" if write_env(d, m) else " (yang ada dipakai, tidak diubah)"))
    log("[4/5] membangun dan menyalakan container (bisa 10-20 menit pertama kali)")
    compose_up(d, log)
    log("[5/5] membuat situs nginx dan menguji")
    site_add(m)
    write_marker(d, id=m["id"], ref=a.ref, state="installed")
    if not wait_http(m["port"]):
        die(f"container jalan tetapi 127.0.0.1:{m['port']} belum menjawab; lihat log proyek")
    print(f"OK: {m['name']} {a.ref} terpasang di https://{m['site']}.{tld()}")


def drop_volumes(project):
    r = dkr.dk("volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}")
    names = r.stdout.split()
    return r.returncode == 0 and (not names or dkr.dk("volume", "rm", *names).returncode == 0)


def remove(a, log=print):
    m = manifest(a.id)
    if a.delete_data and not a.yes:
        die("menghapus data butuh --yes")
    d = app_dir(m)
    st = status(m)
    if st["state"] == "not_installed":
        die(f"{m['name']} belum terpasang")
    if st["state"] != "removed" or a.delete_data:
        # Also when the containers are gone: volumes and images can only be removed through compose, and the compose file is in the folder to be deleted.
        dkr.need_running()
        f = dkr.compose_file(d)
        refused = dkr.host_programs(dkr.compose_cfg(d, f))
        if refused and st["containers"]:
            die("ditolak oleh kebijakan keamanan: " + "; ".join(refused))
        log("menghentikan dan menghapus container" + (" beserta volume data" if a.delete_data else " (data disimpan)"))
        extra = (["-v", "--rmi", "all"] if is_image(m) else ["-v"]) if a.delete_data else []
        if refused:  # the installation was refused, so there is no container; volumes of an earlier version may still exist
            if a.delete_data and not drop_volumes(d.name):
                die("volume data gagal dihapus")
        elif dkr.dk(*compose_base(d, f), "down", *extra, stream=True) != 0:
            die("compose down gagal")
        site_remove(m)
        write_marker(d, state="removed")
    if a.delete_data:
        if not is_image(m):
            dkr.dk("image", "rm", "-f", f"{m['id']}:local")
        if d.resolve().parent != www() or d.is_symlink() or d.name != m["dir"]:
            die("folder aplikasi tidak aman untuk dihapus")
        shutil.rmtree(d)
        print(f"OK: {m['name']} dihapus beserta data, volume, image, dan folder")
        return
    print(f"OK: {m['name']} dihapus; data, .env, volume, dan image disimpan (pasang lagi memakainya)")


def cmd_app(a):
    if a.act == "list":
        print(json.dumps(dict(apps=[status(m) for m in manifests().values()])))
    elif a.act == "versions":
        m = manifest(a.id)
        d = app_dir(m)
        cur = marker(d).get("ref") or (current_ref(d) if d.is_dir() and not is_image(m) else "")
        print(json.dumps(dict(refs=refs(m), current=cur)))
    elif a.act == "inspect":
        print(json.dumps(inspect_app(manifest(a.id))))
    elif a.act == "source":
        from labcli import catalogsrc

        catalogsrc.cmd_source(a)
    elif a.act == "install":
        install(a)
    elif a.act == "remove":
        remove(a)
    sys.stdout.flush()
