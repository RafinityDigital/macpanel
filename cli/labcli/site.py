"""lab site: tambah, hapus, aktifkan, nonaktifkan, dan sertifikat situs nginx."""

import re
import sys

from labcli.core import LABBIN, OPS, PROTECTED, ROOT, die, sh, stream, tld
from labcli.nginx import LABEL, cert, nginx_test, reload_error
from labcli.projects import has_worker

SITE_NAME_PAT = LABEL


SITES_DIR = OPS / "nginx/sites"


def close_public(name):
    """Listener `lab public` adalah salinan blok server situs: tanpa ini situs yang dihapus atau dijeda tetap terbuka ke internet sampai batas waktunya."""
    r = sh([LABBIN, "public", "off", name])
    if r.returncode:
        print(f"PERINGATAN: akses publik {name} tidak bisa dipastikan tertutup (lab public status): " + (r.stderr or r.stdout).strip()[-200:], file=sys.stderr)


def site_toggle(name, enable):
    """Jeda/aktifkan situs dengan mengganti nama berkas config (nginx hanya memuat *.conf). Gagal uji = dikembalikan."""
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
        close_public(name)
    src.rename(dst)
    t = nginx_test()
    if t.returncode:
        dst.rename(src)
        die("nginx -t gagal, dikembalikan: " + (t.stdout + t.stderr).strip()[-300:])
    why = reload_error()
    if why:
        dst.rename(src)
        reload_error()
        die("reload gagal, dikembalikan: " + why)
    print(f"OK: {name}.{tld()} {'diaktifkan' if enable else 'dijeda'}")


def site(a):
    s = str(OPS / "scripts/addsite.sh")
    if a.act == "list":
        sys.exit(stream([s, "--list"]))
    if a.act == "remove":
        if not re.fullmatch(SITE_NAME_PAT, a.name or ""):
            die("nama situs tidak valid")
        close_public(a.name)
        if (ROOT / "wwwroot" / a.name / ".macpanel.json").exists() and has_worker(a.name):  # proyek Go/Python/Next.js: hentikan prosesnya juga
            r = sh([LABBIN, "worker", "remove", a.name])
            if r.returncode:
                print(f"PERINGATAN: worker {a.name} belum berhenti (lab worker remove {a.name}): " + (r.stderr or r.stdout).strip()[-200:], file=sys.stderr)
        sys.exit(stream([s, "--remove", a.name]))
    if a.act in ("enable", "disable"):
        site_toggle(a.name, a.act == "enable")
        return
    if a.act == "cert":
        cert(a.name, a.aliases)
        return
    cmd = [s, a.name, a.target] + (["--php", a.php] if a.php else []) + (["--wordpress"] if getattr(a, "wordpress", False) else []) + (["--apache"] if getattr(a, "apache", False) else [])
    sys.exit(stream(cmd))
