"""Where a site comes from: a new folder, an existing one, or a Git clone; and deleting the folder together with the site."""

import contextlib
import errno
import html
import os
import re
import shutil
import time
from pathlib import Path

from labcli import appdetect, appsetup, core, detect, gitrepo, pages, previewrec, projects, siteroots, worker
from labcli.core import APPS_DIR, ENV, PHPS, PROTECTED, ROOT, die, du_kb, lab, need, sh, site_exists, tld
from labcli.deploy import only_one
from labcli.install import pick_php
from labcli.phpdefault import preferred_php
from labcli.phpenv import php_home
from labcli.projects import new_name
from labcli.public import dump
from labcli.site import SITE_NAME_PAT, site, site_remove
from labcli.undo import on_failure

REPLACED = ROOT / "backup/replaced"
MAX_LIST = 300
NOT_READY = 3  # same as core.ExitPartial in the panel: the folder is there, the site is not


# ---------------------------------------------------------------- sample page


def page(name, folder, file, building=False):
    """In the style of the pages that nginx shows itself (pages.py); the visitor's language is not known here, so both are on it."""
    n, d, f = html.escape(name), html.escape(folder), html.escape(file)
    if building:
        text = (
            "Kodenya sudah ada, tetapi belum di-build. Jalankan langkah install dan build di tab Deploy; hasilnya menggantikan halaman ini.",
            "The code is here but has not been built yet. Run the install and build steps on the Deploy tab; the result replaces this page.",
        )
    else:
        text = (
            "Situs ini sudah aktif. Hapus berkas contoh ini, lalu taruh kode Anda di foldernya.",
            "This site is live. Delete this sample file and put your code in the folder.",
        )
    return (
        f'<!doctype html>\n<html lang="id">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n'
        f'<title>{n}</title>\n{pages.STYLE}\n</head>\n<body>\n<main>\n<h1>{n}</h1>\n<p>{text[0]}</p>\n<p lang="en">{text[1]}</p>\n</main>\n'
        f"<footer><dl>\n<div><dt>Folder</dt><dd>{d}</dd></div>\n<div><dt>File</dt><dd>{f}</dd></div>\n</dl></footer>\n</body>\n</html>\n"
    )


def short(p):
    """Path for display: ~/MacPanel/... when it is under the home folder."""
    s, home = str(p), str(core.HOME)
    return "~" + s[len(home) :] if s.startswith(home + "/") else s


# ---------------------------------------------------------------- new folder


def add_site(name, root, php, wordpress=False, apache=False):
    args = ["site", "add", name, str(root)]
    args += (["--php", php] if php else []) + (["--wordpress"] if wordpress and not apache else []) + (["--apache"] if apache else [])
    need(lab(*args), "tambah situs")


def undo_folder(name, *folders):
    if site_exists(name):
        lab("site", "remove", name)
    for d in folders:
        shutil.rmtree(d, ignore_errors=True)


def site_new(a):
    n = a.name
    new_name(n)
    v = pick_php(a.php) if a.php else ""
    dest = APPS_DIR / n
    root = dest / "public" if v else dest
    file = root / ("index.php" if v else "index.html")
    with on_failure(lambda: undo_folder(n, dest), "dibatalkan: folder yang baru dibuat dibersihkan"):
        root.mkdir(parents=True)
        file.write_text(page(n, short(root), str(file.relative_to(dest))))
        add_site(n, root, v, apache=a.apache)
    print(f"OK: situs https://{n}.{tld()} dan foldernya {short(root)} sudah dibuat")


# ---------------------------------------------------------------- existing folder


def installed_php():
    return [v for v in PHPS if php_home(v).exists()]


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30].strip("-")
    return s if re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", s) else ""


def describe(d, vers, preferred):
    k = detect.detect(d)
    php = detect.pick_version(k["need"], vers, preferred) if k["mode"] == "php" else ""
    return k | dict(
        path=str(d.relative_to(APPS_DIR.resolve())), dir=str(d), name=slug(d.name), php=php, roots=detect.roots(d, k["root"]), git=(d / ".git").exists(), usable=not siteroots.SPECIAL.search(str(d))
    )


def candidates():
    """Folders in wwwroot that are not a site yet. One that does not look like a project (an organisation name, say) is opened one level."""
    www = APPS_DIR.resolve()
    used = {s["root"] for s in siteroots.every()} | {Path(m["dir"]) for m in projects.apps() if site_exists(m["name"])}
    taken = lambda d: any(r == d or d in r.parents for r in used) or previewrec.is_copy(d.name)

    def subs(d):
        try:
            return sorted((p for p in d.iterdir() if p.is_dir() and not p.is_symlink() and not p.name.startswith(".")), key=lambda p: p.name.lower())
        except OSError:
            return []

    out = []
    for d in subs(www):
        inside = [] if detect.looks_like_project(d) else [x for x in subs(d) if detect.looks_like_project(x)]
        out += [x for x in (inside or [d]) if not taken(x)]
    return out


def folders():
    found = candidates()
    vers, preferred = installed_php(), preferred_php()
    rows = []
    for d in found[:MAX_LIST]:
        with contextlib.suppress(OSError):  # deleted or unreadable while we look
            rows.append(describe(d, vers, preferred))
    kept = [dict(id=p.name, name=NAME.fullmatch(p.name).group(1), at=int(time.mktime(time.strptime(p.name[-15:], "%Y%m%d-%H%M%S"))), kb=du_kb(p, timeout=5) or 0) for p in replaced_list()[:50]]
    print(dump(dict(folders=rows, more=max(0, len(found) - MAX_LIST), replaced=kept)))


# ---------------------------------------------------------------- Git clone


def build_root(name, target):
    """Build output is usually not in git, so its folder may not exist yet: make it, holding a page that says what to do. None if it exists."""
    root = Path(target).expanduser()
    up = root.parent.resolve()
    if root.exists():
        return None
    if root.name not in siteroots.WEB_DIRS or APPS_DIR.resolve() not in up.parents or not (up / "package.json").is_file():
        die(f"folder tidak ada: {target}")
    (up / root.name).mkdir()
    (up / root.name / "index.html").write_text(page(name, short(up / root.name), "index.html", building=True))
    return up / root.name


def outside_links(root, project):
    """A link in the served folder that leads outside the project: nginx follows it, so files on this Mac could be read through the site."""
    base = project.resolve()
    for top, dirs, files in os.walk(root):
        for f in dirs + files:
            p = Path(top, f)
            if p.is_symlink() and base not in p.resolve().parents and p.resolve() != base:
                yield str(p.relative_to(project))


def check_source(url, branch, site):
    host = gitrepo.check_url(url)
    if branch:
        gitrepo.check_branch(branch)
    if gitrepo.is_ssh(url) and (why := gitrepo.lacking(host, site)):
        die(why)


def site_git(a):
    n = a.name
    new_name(n)
    check_source(a.url, a.branch, n)
    if a.php and a.php != "none":
        pick_php(a.php)
    dest, part = APPS_DIR / n, APPS_DIR / f".{n}.klon"
    with only_one(n):
        shutil.rmtree(part, ignore_errors=True)  # left by a clone whose process was killed
        APPS_DIR.mkdir(parents=True, exist_ok=True)
        with on_failure(lambda: undo_folder(n, part, dest), "dibatalkan: folder yang baru diklon dibersihkan"):
            print("== klon repositori ==", flush=True)
            why = gitrepo.clone(a.url, part, a.branch, n)
            if why:
                die(f"klon gagal: {why}")
            k = detect.detect(part)
            os.rename(part, dest)
            notes(dest)
            if k["mode"]:
                serve(n, dest, k, a.php)
                return 0
    left(n, dest, k["kind"])
    return NOT_READY


def notes(dest):
    if (dest / ".gitmodules").exists():
        print("catatan: submodule repositori ini tidak ikut diambil")
    with contextlib.suppress(OSError):
        if "filter=lfs" in (dest / ".gitattributes").read_text(errors="replace"):
            print("catatan: berkas Git LFS repositori ini tidak ikut diambil, hanya penunjuknya")


def left(name, dest, kind):
    """The folder is complete but nothing in it can be served as is: keep it, and name the next step. The panel goes on by itself after LANJUT."""
    seen = appdetect.look(dest.name) if kind == "app" else {}
    if seen.get("kind"):
        print(f"SEBAGIAN BERHASIL. Kodenya ada di {short(dest)}. Berikutnya: siapkan aplikasinya supaya situsnya dibuat")
        print(f"Berikutnya di Terminal: macpanel site app-check {dest.name}, lalu macpanel site app {name} --folder {dest.name}")
        print(f"LANJUT: {dest.name}")
    elif kind == "app":
        print(f"SEBAGIAN BERHASIL. Kodenya ada di {short(dest)}, situsnya belum dibuat: {seen['text']}")
    else:
        print(f"SEBAGIAN BERHASIL. Kodenya ada di {short(dest)}, situsnya belum dibuat: tidak ada index.php atau index.html yang dikenali. Tambah situs dengan sumber Folder yang ada")


def serve(name, dest, k, want):
    root = (dest / k["root"]).resolve()
    if k["kind"] == "build" and not (root / "index.html").exists():
        root.mkdir(parents=True, exist_ok=True)
        (root / "index.html").write_text(page(name, short(root), "index.html", building=True))
    bad = next(outside_links(root, dest), "")
    if bad:
        die(f"repositori ini memuat tautan yang menunjuk ke luar foldernya ({bad}), jadi tidak dijadikan situs")
    v = ""
    if k["mode"] == "php" and want != "none":
        v = want or detect.pick_version(k["need"], installed_php(), preferred_php())
        if not v:
            die(f"proyek ini butuh PHP {k['need']}, dan versi itu belum terpasang. Pasang dulu di halaman Runtime" if k["need"] else "tidak ada PHP terpasang")
    print("== daftarkan situs ==", flush=True)
    add_site(name, root, v, wordpress=k["kind"] == "wordpress")
    host = f"{name}.{tld()}"
    if k["kind"] == "laravel":
        print(f"OK: {name} diklon ke {short(dest)}. Berikutnya: Siapkan proyek Laravel di tab Deploy, lalu buka https://{host}")
    elif k["kind"] == "build" or ((dest / "composer.json").exists() and not (dest / "vendor").exists()):
        print(f"OK: {name} diklon ke {short(dest)}. Berikutnya: pasang dependensi dan build di tab Deploy, lalu buka https://{host}")
    else:
        print(f"OK: {name} diklon ke {short(dest)}. Buka https://{host}")


# ---------------------------------------------------------------- deleting a folder


def users_of(d, name):
    """Who else uses folder d, apart from site `name` and the worker of its own app project."""
    inside = lambda p: p == d or d in p.parents
    out = [s["name"] for s in siteroots.every() if s["name"] != name and (inside(s["root"]) or s["dir"] in d.parents)]
    app = projects.app_of(name)
    own = name if app and Path(app["dir"]) == d else ""
    for kind, word in (("worker", "worker"), ("job", "cron")):
        out += [f"{word} {n}" for n, wd, _ in worker.folders(kind) if inside(wd) and not (kind == "worker" and n == own)]
    return list(dict.fromkeys(out))


def folder_of(name):
    """Project folder of a site, active or paused; None for a proxy site without a folder."""
    f = siteroots.conf_of(name)
    if f is None:
        die(f"situs '{name}' tidak ada")
    root, _ = siteroots.read(name, f.read_text(errors="replace"))
    app = None if root else projects.meta_of(APPS_DIR / name) if previewrec.is_copy(name) else projects.app_of(name)
    d = siteroots.project_dir(root) if root else Path(app["dir"]) if app else None
    return d if d and d.is_dir() else None


def folder_info(name):
    """For the Delete dialog: which folder, how big, may it go, and is there room to keep a copy first."""
    d = folder_of(name)
    if d is None or APPS_DIR.resolve() not in d.parents:
        return dict(dir=str(d or ""), kb=0, ok=False, why="outside" if d else "none", users=[], keep=False)
    users = users_of(d, name)
    kb = du_kb(d) or 0
    return dict(dir=str(d), kb=kb, ok=not users, why="used" if users else "", users=users, keep=can_keep(d, kb))


def can_keep(d, kb):
    """On the same disk the folder is only renamed and needs no space. On another disk it has to be copied."""
    base = next(p for p in (REPLACED, *REPLACED.parents) if p.exists())
    return base.stat().st_dev == d.stat().st_dev or shutil.disk_usage(base).free // 1024 > kb + gitrepo.KEEP_FREE_KB


def check_delete(name, permanent):
    """(folder that may go, keep a copy first?). Stops with the reason before the site is touched."""
    i = folder_info(name)
    if i["why"] == "none":
        die("situs ini tidak punya folder proyek di wwwroot, jadi tidak ada folder yang bisa dihapus")
    if i["why"] == "outside":
        die("folder proyek harus di bawah ~/MacPanel/wwwroot")
    if i["why"]:
        die(f"foldernya masih dipakai {', '.join(i['users'])}; tidak ada yang dihapus")
    if not i["keep"] and not permanent:
        die("ruang disk tidak cukup untuk menyimpan salinan foldernya; tidak ada yang dihapus. Kosongkan ruang dulu, atau tambahkan --permanent")
    return Path(i["dir"]), i["keep"]


def move(src, dest):
    """Move a folder. Across disks it is copied under a temporary name first, so an interrupted copy never looks complete and the source stays whole."""
    try:
        os.rename(src, dest)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:
            die(f"foldernya gagal dipindah ({e.strerror}). Foldernya masih utuh di {short(src)}")
    part = dest.with_name(f".{dest.name}.salin")
    with on_failure(lambda: shutil.rmtree(part, ignore_errors=True), f"dibatalkan: foldernya masih utuh di {short(src)}"):
        shutil.rmtree(part, ignore_errors=True)  # left by a copy whose process was killed
        r = sh(["/usr/bin/rsync", "-a", f"{src}/", f"{part}/"], env=ENV)
        if r.returncode:
            die("foldernya gagal disalin: " + (r.stderr or "").strip()[-200:])
        os.rename(part, dest)
    shutil.rmtree(src)


def shelf(name):
    """Where a deleted folder is kept. Two deletions in the same second must not fight over one name."""
    REPLACED.mkdir(parents=True, exist_ok=True)
    os.chmod(REPLACED, 0o700)
    at = int(time.time())
    while (out := REPLACED / f"{name}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(at))}").exists():
        at += 1
    return out


def delete_folder(name, d, keep):
    if not keep:
        shutil.rmtree(d)
        gitrepo.drop_key(name)
        print(f"OK: folder {short(d)} dihapus permanen")
        return
    out = shelf(name)
    move(d, out)
    print(f"OK: folder {short(d)} dipindah ke {short(out)}. Mengembalikannya: Tambah situs dengan sumber Folder yang ada, atau macpanel site replaced restore {out.name}")


# ---------------------------------------------------------------- folders deleted earlier

NAME = re.compile(r"([a-z0-9][a-z0-9-]{0,39})-(\d{8}-\d{6})")  # same as replacedRE in internal/sites/source.go


def replaced_list():
    """Kept site folders, newest first. Other folders in backup/replaced (made by a restore) are not touched."""
    rows = [p for p in REPLACED.iterdir() if NAME.fullmatch(p.name) and p.is_dir() and not p.is_symlink()] if REPLACED.exists() else []
    return sorted(rows, key=lambda p: p.name[-15:], reverse=True)


def replaced(a):
    have = replaced_list()
    if a.ract == "list":
        for p in have:
            print(f"{p.name}\t{(du_kb(p) or 0) // 1024} MB")
        if not have:
            print("tidak ada folder yang disimpan")
        return
    p = next((x for x in have if x.name == a.id), None)
    if p is None:
        die("folder itu tidak ada di backup/replaced")
    name = NAME.fullmatch(p.name).group(1)
    if a.ract == "purge":
        shutil.rmtree(p)
        # That site's own key is useless now, unless a site, folder, or other copy with the same name is still around.
        if not site_exists(name) and not (APPS_DIR / name).exists() and not any(NAME.fullmatch(x.name).group(1) == name for x in replaced_list()):
            gitrepo.drop_key(name)
        print(f"OK: folder {p.name} dihapus permanen")
        return
    dest = APPS_DIR / name
    if dest.exists():
        die(f"{short(dest)} sudah ada; ganti namanya dulu")
    move(p, dest)
    print(f"OK: folder dikembalikan ke {short(dest)}. Tambah situs dengan sumber Folder yang ada untuk membukanya lagi")


def remove_with_folder(name, permanent):
    """Delete a site together with its folder. The folder is checked before anything is touched."""
    if not re.fullmatch(SITE_NAME_PAT, name or ""):
        die("nama situs tidak valid")
    if name in PROTECTED:
        die(f"folder situs sistem '{name}' tidak boleh dihapus")
    with only_one(name):  # a deploy that is still running is writing to that folder
        d, keep = check_delete(name, permanent)
        rc, running = site_remove(name)
        if rc:  # an nginx that failed to reload still serves that folder
            die(f"foldernya belum dihapus karena nginx belum dimuat ulang. Foldernya masih utuh di {short(d)}")
        if running:
            die(f"foldernya belum dihapus karena workernya masih berjalan. Foldernya masih utuh di {short(d)}")
        delete_folder(name, d, keep)


def add_built(a):
    """`macpanel site add --build`: makes a build folder that does not exist yet, and removes it again when the site cannot be created."""
    made = build_root(a.name, a.target)
    rc = site(a)
    if rc and made:
        shutil.rmtree(made, ignore_errors=True)
    return rc


def run(a):
    """Entry point of `macpanel site`: sources and folders are handled here, the rest by site.py."""
    if a.act == "remove" and a.delete_folder:
        return remove_with_folder(a.name, a.permanent)
    if a.act == "add" and a.build:
        return add_built(a)
    if a.act == "folder":
        print(dump(folder_info(a.name)))
        return None
    if a.act == "folders":
        return folders()
    if a.act in ("new", "clone", "replaced", "app-check", "app"):
        return {"new": site_new, "clone": site_git, "replaced": replaced, "app-check": appdetect.check, "app": appsetup.setup}[a.act](a)
    return site(a)
