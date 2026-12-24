"""lab docker app: katalog aplikasi Docker berbasis manifest (pasang, hapus, pilih versi).

Manifest ada di labcli/dockerapps/*.json. Alur pasang: pilih versi (daftar tertutup dari git ls-remote) -> clone -> tambal -> .env
(tidak pernah menimpa yang sudah ada) -> compose up (dengan kebijakan keamanan panel dan percobaan ulang) -> situs nginx -> uji.
Hapus: container dan situs dihapus, data disimpan; --delete-data juga menghapus volume, image, dan folder.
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
    """Ganti {tld} di semua teks manifest bawaan dengan akhiran domain lokal yang berlaku."""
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
    """Katalog bawaan (terkurasi) + manifest dari sumber Git tambahan. Bawaan tidak bisa ditimpa sumber luar."""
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
    except subprocess.TimeoutExpired:  # kegagalan biasa: pemanggil membersihkan klon separuh jadi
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
        os.replace(tmp, d / MARKER)  # disk penuh tidak boleh memotongnya: aplikasi yang berjalan tampil "belum terpasang" dan foldernya dianggap milik orang
    finally:
        tmp.unlink(missing_ok=True)


def remote_ok(d, m):
    r = git("-C", str(d), "remote", "get-url", "origin", timeout=20)
    return r.returncode == 0 and r.stdout.strip().rstrip("/").removesuffix(".git") == m["repo"].rstrip("/").removesuffix(".git")


def current_ref(d):
    r = git("-C", str(d), "describe", "--tags", "--always", timeout=20)
    return r.stdout.strip() if r.returncode == 0 else ""


def own_site(m):
    """Situs bernama m['site']: True = meneruskan ke port aplikasi ini, False = milik proyek lain, None = tidak ada. Situs yang dijeda ikut dilihat."""
    f = dkr.compose_file(www() / m["dir"])
    ports = {str(m["port"]), *re.findall(r"127\.0\.0\.1:(\d+):", f.read_text(errors="replace") if f else "")}  # port di manifest bisa berganti versi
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
    """(total, berjalan) container proyek compose."""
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
    if d.is_symlink():  # proyek pengguna yang kebetulan bernama sama: bukan milik katalog, dan tidak boleh menggagalkan seluruh daftarnya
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
            state = "removed"  # pemasangan gagal sebelum ada container: folder, .env, dan volumenya ada, jadi bisa dipasang lagi atau dihapus datanya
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
    """Daftar versi yang boleh dipilih: tag sesuai pola (terbaru dulu) + cabang utama. Tertutup: tidak menerima ref bebas.
    Aplikasi berjenis image: daftar tag tetap dari manifest (tanpa jaringan)."""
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
        # --build wajib: tanpa ini compose memakai ulang image lama walau kode sudah berganti versi, sehingga versi yang
        # tercatat tidak sama dengan yang berjalan. Bila kode tidak berubah, lapisan cache membuatnya cepat.
        if dkr.dk(*compose_base(d, f), "up", "-d", "--build", "--remove-orphans", stream=True) == 0:
            return
        log(f"percobaan {i}/{RETRIES} gagal (biasanya jaringan memutus unduhan); lapisan yang sudah jadi tersimpan")
        time.sleep(5)
    die("pembangunan gagal setelah beberapa percobaan; jalankan lagi, kemajuan tersimpan")


def wait_http(port, tries=40):
    """Sehat bila ada jawaban HTTP apa pun di bawah 500. Kode 4xx (mis. 401 atau 404 sebelum setup awal) berarti aplikasi hidup."""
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
    # Situs yang dijeda hanya punya <nama>.conf.disabled; cek keduanya supaya hapus aplikasi tidak meninggalkannya
    # (sisa itu dulu muncul ganda di daftar Website setelah aplikasi dipasang lagi). Situs orang lain dengan nama itu tidak disentuh.
    if core_site_exists(m["site"]) and own_site(m):
        r = subprocess.run([str(OPS / "scripts/lab"), "site", "remove", m["site"]], text=True, capture_output=True, timeout=120)
        if r.returncode:
            die("situs nginx gagal dihapus: " + (r.stderr or r.stdout).strip()[-200:])


def free_gb(path):
    return shutil.disk_usage(path).free / 1e9


def mac_tz():
    """Zona waktu Mac ini (mis. Europe/Berlin) dari tautan /etc/localtime; UTC bila tidak terbaca."""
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
        write_marker(d, id=m["id"], ref=a.ref, state="installing")  # penanda milik kita: pemasangan yang gagal bisa diulang
    (d / "docker-compose.yml").write_text(render_compose(m, a.ref))  # ditimpa: compose bawaan adalah sumber kebenaran (tanpa data di dalamnya)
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
    """Ringkasan yang ditinjau pengguna sebelum memasang: image, port, volume, nama variabel .env. Dari compose yang SUDAH dirender."""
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
    # Folder tanpa satu pun container = build sebelumnya gagal; pasang ulang meneruskannya (lapisan tersimpan).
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
        git("-C", str(d), "checkout", "-q", "--", ".", timeout=60)  # buang tambalan lama; .env dan data (ter-ignore) tidak tersentuh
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
        # Juga saat containernya sudah dihapus: volume dan image hanya bisa dibuang lewat compose, dan compose-nya ada di folder yang akan dihapus.
        dkr.need_running()
        f = dkr.compose_file(d)
        refused = dkr.host_programs(dkr.compose_cfg(d, f))
        if refused and st["containers"]:
            die("ditolak oleh kebijakan keamanan: " + "; ".join(refused))
        log("menghentikan dan menghapus container" + (" beserta volume data" if a.delete_data else " (data disimpan)"))
        extra = (["-v", "--rmi", "all"] if is_image(m) else ["-v"]) if a.delete_data else []
        if refused:  # pemasangannya ditolak, jadi tidak ada container; volume dari versi sebelumnya masih mungkin ada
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
