"""macpanel site: add, remove, enable, and disable nginx sites, and their certificates."""

import re
import sys

from labcli import core, deployhist, previewrec, public, waf
from labcli.core import LABBIN, OPS, PROTECTED, die, sh, stream, tld
from labcli.nginx import LABEL, cert, nginx_test, reload_error
from labcli.projects import app_of, has_worker

SITE_NAME_PAT = LABEL


SITES_DIR = OPS / "nginx/sites"


def close_public(name, *how):
    """A `macpanel public` listener is a copy of a site's server block: without this, a removed or paused site stays open to the internet until its time limit."""
    r = sh([LABBIN, "public", "off", name, *how])
    if r.returncode:
        print(f"PERINGATAN: akses publik {name} tidak bisa dipastikan tertutup (macpanel public status): " + (r.stderr or r.stdout).strip()[-200:], file=sys.stderr)


def site_toggle(name, enable):
    """Pause/enable a site by renaming its config file (nginx only loads *.conf). A failed test = rolled back."""
    if not re.fullmatch(SITE_NAME_PAT, name or ""):
        die("nama situs tidak valid")
    if name in PROTECTED:
        die(f"situs sistem '{name}' tidak boleh dijeda")
    on, off = SITES_DIR / f"{name}.conf", SITES_DIR / f"{name}.conf.disabled"
    src, dst = (off, on) if enable else (on, off)
    if not src.exists():
        die(f"situs '{name}' tidak ada" if not dst.exists() else f"situs '{name}' sudah {'aktif' if enable else 'nonaktif'}")
    if dst.exists():
        die(f"{dst.name} sudah ada")
    if not enable:
        close_public(name, *(["--pause"] if public.fixed_state(name) else []))  # a fixed address shows nothing now, and comes back together with the site
    src.rename(dst)
    t = nginx_test()
    if t.returncode:
        dst.rename(src)
        die("nginx -t gagal, dikembalikan: " + (t.stdout + t.stderr).strip()[-300:])
    why = waf.refresh()  # puts up the page of a paused site, or takes it away
    if why is None:
        why = reload_error()
    if why:
        dst.rename(src)
        reload_error()
        die("reload gagal, dikembalikan: " + why)
    print(f"OK: {name}.{tld()} {'diaktifkan' if enable else 'dijeda'}")
    if enable and public.waiting(name):
        r = sh([LABBIN, "public", "resume"])
        if r.returncode or public.waiting(name):
            print(f"PERINGATAN: alamat tetap {name} belum terbuka lagi (macpanel public resume): " + (r.stderr or r.stdout).strip()[-200:], file=sys.stderr)


def site_remove(name):
    """Remove a site and the worker of its app project; the folder stays. Returns (exit code of addsite.sh, worker still running?)."""
    if not re.fullmatch(SITE_NAME_PAT, name or ""):
        die("nama situs tidak valid")
    if previewrec.is_copy(name):
        die(f"{name} salinan uji. Hapus dengan: macpanel preview remove {name}")
    for n in previewrec.of(name):  # they follow its branches with its deploy key, and hold its data
        print(f"== hapus salinan {n} ==", flush=True)
        if stream([LABBIN, "preview", "remove", n]):
            die(f"salinan {n} belum terhapus, jadi situs {name} juga belum dihapus")
    close_public(name)
    app = app_of(name) is not None  # its process goes along; a worker that only has the same name stays
    if app:
        r = sh([LABBIN, "worker", "remove", name])
        if r.returncode:
            print(f"PERINGATAN: worker {name} belum berhenti (macpanel worker remove {name}): " + (r.stderr or r.stdout).strip()[-200:], file=sys.stderr)
    rc = stream([str(OPS / "scripts/addsite.sh"), "--remove", name])
    if not rc:
        waf.forget(name)
        deployhist.forget(name)
        if (r := sh([core.LABBIN, "isolate", "_forget", name])).returncode:
            print(f"PERINGATAN: kurungan {name} belum terhapus: " + (r.stderr or r.stdout).strip()[-200:], file=sys.stderr)
        elif r.stdout.strip():
            print(r.stdout.strip())
    return rc, app and has_worker(name)


def site(a):
    s = str(OPS / "scripts/addsite.sh")
    if a.act == "list":
        sys.exit(stream([s, "--list"]))
    if a.act == "remove":
        rc, _ = site_remove(a.name)
        return rc
    if a.act in ("enable", "disable"):
        site_toggle(a.name, a.act == "enable")
        return
    if a.act == "cert":
        cert(a.name, a.aliases)
        return
    cmd = [s, a.name, a.target] + (["--php", a.php] if a.php else []) + (["--wordpress"] if getattr(a, "wordpress", False) else []) + (["--apache"] if getattr(a, "apache", False) else [])
    if re.fullmatch(SITE_NAME_PAT, a.name or "") and not any((SITES_DIR / f"{a.name}.conf{x}").exists() for x in ("", ".disabled")):
        waf.forget(a.name)  # `addsite.sh --remove`, or a removal that nginx did not load, leaves the maintenance mode and the blocks of an old site
    rc = stream(cmd)
    return rc
