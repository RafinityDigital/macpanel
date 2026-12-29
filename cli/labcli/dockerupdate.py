"""Updates of the apps from the Docker catalog (`macpanel update apply docker:<id>`).

The new version is built or downloaded while the old one keeps running. Only then the containers stop, their data is copied, and the new version starts. When it
does not answer, code, image and data go back to how they were. A journal in the marker of the app lets the next run finish that after a power cut.

backup/docker-update/<id>-<time>/   journal.json, the changed files of the old version, vol-<n>.tar (named volumes), dir-<n> (folders next to the compose file)
"""

import json
import re
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

from labcli import deployhist, dockerproxy
from labcli import docker as dkr
from labcli import dockerapps as da
from labcli import updatecheck as uc
from labcli.core import ROOT, die
from labcli.undo import on_failure, stoppable

DIR = ROOT / "backup/docker-update"
KEEP = 2  # copies per app, the newest ones
OLD = "macpanel-before"  # tag that keeps the old image alive during an update
TRIES = 3


def number(ref):
    return [int(x) for x in re.findall(r"\d+", ref)]


def newest(m, cur, refs):
    """The version to offer, "" when there is none. A branch is never offered, and an app that follows a branch is left alone."""
    tags = [r["ref"] for r in refs if r["kind"] == "tag"]
    if not tags or not cur or tags[0] == cur:
        return ""
    if da.is_image(m):
        return tags[0]  # the list of the manifest is in order, newest first
    return tags[0] if re.match(m["tag_re"], cur) and number(tags[0]) > number(cur) else ""


def installed(m):
    """The marker of an installed app, {} otherwise. Does not need Docker to run."""
    d = da.www() / m["dir"]
    mk = da.marker(d) if d.is_dir() and not d.is_symlink() else {}
    return mk if mk.get("id") == m["id"] and mk.get("state") == "installed" and dkr.compose_file(d) else {}


def items():
    """(rows for `macpanel update check`, apps whose versions could not be read)."""
    rows, errors = [], []
    for m in da.manifests().values():
        mk = installed(m)
        if not mk:
            continue
        try:
            new = newest(m, mk.get("ref", ""), da.refs(m))
        except SystemExit:  # GitHub cannot be reached
            errors.append(f"docker:{m['id']}")
            continue
        if new:
            cur, can = mk["ref"], bool(m.get("verified"))
            major = uc.is_major(cur.lstrip("v"), new.lstrip("v"))
            row = dict(kind="app", source="docker", name=m["id"], pinned=False, major=major, upgradable=can, target=f"docker:{m['id']}", note="major" if major else "" if can else "manual")
            rows.append(row | {"from": cur, "to": new, "homepage": f"{m['repo'].removesuffix('.git')}/releases" if m.get("repo", "").startswith("https://github.com/") else ""})
    return rows, errors


# ---- copies


def base(d):
    """Compose arguments, with the extra file of the panel when the app goes through the proxy."""
    f, extra = dkr.compose_file(d), dockerproxy.override_path(d.name)
    out = da.compose_base(d, f)
    return [*out[:3], "-f", str(extra), *out[3:]] if extra.is_file() else out


def tar_volume(name, image, args, **kw):
    """Run tar on a volume in a container of an image that is already here, without network."""
    cmd = [dkr.DOCKER, "run", "--rm", "-i", "--pull", "never", "--network", "none", "--user", "0", "--entrypoint", "sh", "-v", f"{name}:/v", image, "-c", args]
    return subprocess.run(cmd, env=dkr.DOCKER_ENV, stderr=subprocess.PIPE, **kw).returncode == 0


def save_volume(name, image, out):
    with open(out, "wb") as h:
        ok = tar_volume(name, image, "cd /v && tar -cf - .", stdin=subprocess.DEVNULL, stdout=h)
    out.chmod(0o600)
    try:
        with tarfile.open(out) as t:
            return ok and bool(t.getnames())
    except (tarfile.TarError, OSError):
        return False


def load_volume(name, image, src):
    with open(src, "rb") as h:
        return tar_volume(name, image, "find /v -mindepth 1 -maxdepth 1 -exec rm -rf {} + && cd /v && tar -xpf -", stdin=h, stdout=subprocess.DEVNULL)


def image_of(d, name, sv):
    return sv.get("image") or f"{d.name}-{name}"


def data_of(d, cfg):
    """({volume name: image that uses it}, [folders of the app that its containers write to])"""
    have = set(dkr.dk("volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={d.name}", check=True).stdout.split())
    vols, dirs = {}, []
    for name, sv in (cfg.get("services") or {}).items():
        for v in sv.get("volumes") or []:
            if v.get("type") == "volume":
                full = ((cfg.get("volumes") or {}).get(v.get("source")) or {}).get("name") or f"{d.name}_{v.get('source')}"
                if full in have:
                    vols.setdefault(full, image_of(d, name, sv))
            elif v.get("type") == "bind" and not v.get("read_only"):
                p = Path(v["source"])
                if p != d and d in p.parents and p.exists() and (rel := str(p.relative_to(d))) not in dirs:
                    dirs.append(rel)
    return vols, dirs


class Update:
    """The journal `j` is written before every step that changes something, so that undo() knows what to put back."""

    def __init__(self, m, d, j=None):
        self.m, self.d, self.j = m, d, j or {}
        self.box = DIR / self.j["box"] if j else None

    def write(self, **kw):
        self.j.update(kw)
        tmp = self.box / "journal.tmp"
        tmp.write_text(json.dumps(self.j))
        tmp.replace(self.box / "journal.json")

    def begin(self, ref, up):
        self.box = DIR / f"{self.m['id']}-{time.strftime('%Y%m%d-%H%M%S')}"
        self.box.mkdir(parents=True, mode=0o700)
        for p in (DIR, self.box):
            p.chmod(0o700)
        d, git = self.d, not da.is_image(self.m)
        names = [dkr.compose_file(d).name]
        commit = ""
        if git:
            commit = da.git("-C", str(d), "rev-parse", "HEAD").stdout.strip()
            r = da.git("-C", str(d), "diff", "--name-only", "-z", "HEAD")
            if not commit or r.returncode:
                die("folder aplikasi bukan repositori git yang utuh; tidak ada yang diubah")
            names = [n for n in r.stdout.split("\0") if n and (d / n).is_file() and not (d / n).is_symlink()]
        files = {}
        for i, n in enumerate(names):
            shutil.copy2(d / n, self.box / f"file-{i}")
            files[n] = f"file-{i}"
        built = [image_of(d, n, s) for n, s in (dkr.compose_cfg(d, dkr.compose_file(d)).get("services") or {}).items() if s.get("build")]
        self.write(box=self.box.name, ref=ref, up=up, commit=commit, files=files, images={}, volumes={}, dirs={}, stopped=False)
        da.write_marker(d, updating=self.box.name)
        for img in built:
            kept = f"{img.rsplit(':', 1)[0]}:{OLD}"
            if dkr.dk("tag", img, kept).returncode:
                die(f"image lama {img} tidak ada, jadi tidak ada jalan kembali; tidak ada yang diubah")
            self.write(images={**self.j["images"], img: kept})

    def new_code(self, ref):
        d = self.d
        if da.is_image(self.m):
            dkr.compose_file(d).write_text(da.render_compose(self.m, ref))
            return
        r = da.git("-C", str(d), "fetch", "--depth", "1", "origin", f"refs/tags/{ref}", timeout=600)
        if r.returncode:
            die("fetch gagal: " + (r.stderr or r.stdout).strip()[-200:])
        r = da.git("-C", str(d), "checkout", "-q", "-f", "FETCH_HEAD", timeout=60)
        if r.returncode:
            die("checkout gagal: " + (r.stderr or r.stdout).strip()[-200:])
        for s in da.apply_patches(d, self.m)[1]:
            print(f"  tambalan dilewati (pola tidak ditemukan di versi ini): {s}", flush=True)

    def prepare(self):
        d = self.d
        errs = dkr.policy_errors(dkr.compose_cfg(d, dkr.compose_file(d)), d.resolve())
        if errs:
            die("ditolak oleh kebijakan keamanan: " + "; ".join(errs))
        for _ in range(da.RETRIES):
            if dkr.dk(*base(d), "pull" if da.is_image(self.m) else "build", stream=True) == 0:
                return
            time.sleep(5)
        die("versi baru gagal dibangun atau diunduh")

    def save_data(self, vols, dirs):
        self.write(stopped=True)
        if dkr.dk(*base(self.d), "stop", stream=True):
            die("container tidak bisa dihentikan")
        for i, (name, image) in enumerate(vols.items()):
            image = self.j["images"].get(image, image)  # the new build already took the usual name
            if not save_volume(name, image, self.box / f"vol-{i}.tar"):
                die(f"data {name} gagal disalin")
            self.write(volumes={**self.j["volumes"], name: [f"vol-{i}.tar", image]})
        for i, rel in enumerate(dirs):
            if not deployhist.clone(self.d / rel, self.box / f"dir-{i}"):
                die(f"data {rel} gagal disalin")
            self.write(dirs={**self.j["dirs"], rel: f"dir-{i}"})

    def start(self, *extra):
        for _ in range(TRIES):
            if dkr.dk(*base(self.d), "up", "-d", "--remove-orphans", *extra, stream=True) == 0:
                return da.wait_http(self.m["port"], tries=self.m.get("wait_tries", 60))
            time.sleep(5)
        return False

    def finish(self, **marker):
        for kept in self.j["images"].values():
            dkr.dk("image", "rm", kept)
        da.write_marker(self.d, updating="", **marker)
        for old in sorted(p for p in DIR.glob("*") if re.fullmatch(re.escape(self.m["id"]) + r"-\d{8}-\d{6}", p.name))[:-KEEP]:
            shutil.rmtree(old, ignore_errors=True)

    def undo(self):
        """Everything back to the old version. Safe to run again: each step gives the same result."""
        d, j, bad = self.d, self.j, []
        if j["stopped"] and dkr.dk(*base(d), "down", "--remove-orphans", stream=True):
            bad.append("container")
        if j["commit"] and da.git("-C", str(d), "checkout", "-q", "-f", j["commit"], timeout=60).returncode:
            bad.append("git")
        for n, kept in j["files"].items():
            shutil.copy2(self.box / kept, d / n)
        for img, kept in j["images"].items():
            if dkr.dk("tag", kept, img).returncode:
                bad.append(img)
        for name, (f, image) in j["volumes"].items():
            if not load_volume(name, image, self.box / f):
                bad.append(name)
        for rel, kept in j["dirs"].items():
            if not deployhist.swap_in(self.box / kept, d / rel):
                bad.append(rel)
        if j["stopped"] and not bad:
            if not self.start("--no-build"):
                bad.append(self.m["name"])
            elif not j["up"]:
                dkr.dk(*base(d), "stop", stream=True)
        if bad:  # the marker keeps pointing at the copies: the next try starts with this again
            print(f"PERINGATAN: belum kembali sepenuhnya: {', '.join(bad)}. Salinannya ada di {self.box}", flush=True)
            return False
        self.finish()
        return True


def leftover(m, d):
    """An update that was cut off (power, SIGKILL) is taken back first."""
    name = da.marker(d).get("updating") or ""
    if not name:
        return
    try:
        if not re.fullmatch(r"[a-z0-9-]{1,60}", name):
            raise ValueError(name)
        j = json.loads((DIR / name / "journal.json").read_text())
    except (OSError, ValueError):
        die("salinan dari pembaruan yang terputus tidak terbaca; tidak ada yang diubah")
    print("pembaruan sebelumnya terputus; mengembalikan versi lama dulu", flush=True)
    if not Update(m, d, j).undo():
        die("versi lama belum bisa dikembalikan; tidak ada pembaruan baru yang dijalankan")


def apply(a, app_id):
    m = da.manifest(app_id)
    d = da.app_dir(m)
    mk = installed(m)
    if not mk:
        die(f"{m['name']} belum terpasang")
    if not m.get("verified"):
        die(f"{m['name']} berasal dari sumber katalog yang belum diverifikasi; pasang versi barunya lewat halaman Docker")
    cur = mk.get("ref", "")
    new = newest(m, cur, da.refs(m))
    if not new and not mk.get("updating"):
        print(f"OK: {m['name']} sudah versi terbaru")
        return
    if new and uc.is_major(cur.lstrip("v"), new.lstrip("v")) and not getattr(a, "allow_major", False):
        die(f"{cur} -> {new} berganti versi mayor (atau minor di seri 0.x): baca catatan rilis, lalu ulangi dengan --allow-major")
    if a.dry_run:
        print(f"rencana: siapkan {m['name']} {new} -> hentikan -> salin data -> nyalakan -> uji -> kembali ke {cur} bila gagal")
        return
    dkr.need_running()
    leftover(m, d)
    need = m.get("min_free_gb", 3)
    if da.free_gb(da.www()) < need:
        die(f"ruang disk kurang dari {need} GB")
    up = da.containers(m)[1] > 0
    vols, dirs = data_of(d, dkr.compose_cfg(d, dkr.compose_file(d)))
    for name, image in vols.items():  # before anything changes: an image without tar cannot be used to copy its data
        if not tar_volume(name, image, "command -v tar && command -v find", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL):
            die(f"data {name} tidak bisa disalin dengan image {image}; tidak ada yang diubah")
    u = Update(m, d)
    back = []

    def undo():
        if da.marker(d).get("updating"):
            print("== kembali ke versi sebelumnya ==", flush=True)
            back.append(u.undo())

    with stoppable(), on_failure(undo, f"pembaruan {m['name']} dibatalkan"):
        print(f"[1/4] mengambil {m['name']} {new}", flush=True)
        u.begin(cur, up)
        u.new_code(new)
        print("[2/4] membangun atau mengunduh versi baru; versi lama tetap berjalan", flush=True)
        u.prepare()
        print("[3/4] menghentikan aplikasi dan menyalin datanya", flush=True)
        u.save_data(vols, dirs)
        print("[4/4] menyalakan versi baru dan menguji", flush=True)
        if not u.start():
            die(f"{m['name']} {new} tidak menjawab")
        if not up:
            dkr.dk(*base(d), "stop", stream=True)
        u.finish(ref=new)
    print(f"OK: {m['name']} diperbarui dari {cur} ke {new}")
