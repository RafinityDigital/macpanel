"""macpanel nginx: test, reload, and local certificates (mkcert)."""

import os
import re
import shutil
import sys
import time
from pathlib import Path

from labcli import isolaterun
from labcli.core import OPS, active_tlds, die, sh, tld

NGINX = os.environ.get("MACPANEL_BREW_PREFIX", "/opt/homebrew") + "/bin/nginx"  # the variable is only for tests
NGINX_CONF = OPS / "nginx/nginx.conf"
GUARD = OPS / "nginx/guard"  # the files that `macpanel waf` writes
# Loaded inside every site. The brackets make it a pattern: no error while the file does not exist.
GUARD_SERVER = f"include {GUARD}/server[.]conf;"
SITE_LOG = "macpanel_site"  # the format of the log that a site has for itself, defined in guard/logs.conf: the usual one of nginx, without passwords and keys


def log_format():
    """What stands behind the name of the log in the configuration of a site. Nothing before `macpanel waf` has written the format: nginx refuses an unknown one."""
    return f" {SITE_LOG}" if (GUARD / "logs.conf").exists() else ""


CERTS = Path("/opt/homebrew/etc/nginx/certs")


def nginx_test():
    return sh([NGINX, "-t", "-c", str(NGINX_CONF)])


def version():
    """(1, 31, 11); () when it cannot be read, also because nginx is not installed (yet)."""
    try:
        m = re.search(r"nginx/(\d+)\.(\d+)\.(\d+)", sh([NGINX, "-v"]).stderr)
    except OSError:
        return ()
    return tuple(map(int, m.groups())) if m else ()


def reload_error():
    """Reload nginx; returns the reason on failure, empty on success. An nginx that is not running is not a failure: the config is read when it is started."""
    if sh(["/usr/bin/pgrep", "-f", "nginx: master"]).returncode:
        return ""
    r = sh([NGINX, "-s", "reload"])
    return ((r.stdout + r.stderr).strip()[-200:] or f"kode {r.returncode}") if r.returncode else ""


def serving():
    """The processes of nginx that take visitors. After a reload the old ones only finish what they were doing, and say so in their name."""
    rows = (x.split(None, 1) for x in sh(["/bin/ps", "-axo", "pid=,command="]).stdout.splitlines())
    return {r[0] for r in rows if len(r) == 2 and r[1].strip() == "nginx: worker process"}


def reload_and_wait(secs=10):
    """reload_error(), and only back when nobody is served by the old config anymore. nginx reports a reload as done before that."""
    old = serving()
    why = reload_error()
    until = time.monotonic() + secs
    while not why and old & serving():
        if time.monotonic() > until:
            return "nginx masih memakai config yang lama"
        time.sleep(0.05)
    return why


def nginx(a):
    if a.act == "reload":
        from labcli import public  # here, not at the top: public uses this module

        isolaterun.hold_addresses()
        public.sync()
    t = nginx_test()
    out = (t.stdout + t.stderr).strip()
    if t.returncode:
        print(out)
        sys.exit(1)
    if a.act == "test":
        print("OK: nginx -t lolos")
        return
    r = sh([NGINX, "-s", "reload"])
    if r.returncode:
        print((r.stdout + r.stderr).strip())
        sys.exit(1)
    print("OK: nginx -t lolos, reload berhasil")


LABEL = r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?"  # site name, the same as core.SiteRE in the panel (1-40); a DNS label is at most 63


def local_names(text):
    """The local names in `server_name` (including wildcards, and the old suffix during a domain migration): all of them must be in the mkcert certificate."""
    tlds = "|".join(re.escape(t) for t in active_tlds())
    names = [n for m in re.finditer(r"^\s*server_name\s+([^;]+);", text, re.M) for n in m.group(1).split()]
    return [n for n in dict.fromkeys(names) if re.fullmatch(rf"(\*\.)?({LABEL}\.)+({tlds})", n)]


def cert(name, aliases=()):
    """Recreate the certificate of a site for all names it serves plus `aliases`. A failure at any point = the old certificate stays in use."""
    if not re.fullmatch(LABEL, name):
        die("nama situs tidak valid")
    if not (OPS / "tld").exists():
        die(f"{OPS / 'tld'} belum ada; jalankan install.sh dulu")
    host = f"{name}.{tld()}"
    conf = next((p for p in (OPS / f"nginx/sites/{name}.conf", OPS / f"nginx/sites/{name}.conf.disabled") if p.exists()), None)
    if conf is None:
        die("situs tidak ada")
    for al in aliases:
        if not re.fullmatch(rf"{LABEL}\.{re.escape(tld())}", al):
            die(f"domain tambahan tidak valid: {al!r}")
    names = list(dict.fromkeys([host, *local_names(conf.read_text(errors="replace")), *aliases]))
    CERTS.mkdir(parents=True, exist_ok=True)
    files = [CERTS / f"{host}.pem", CERTS / f"{host}-key.pem"]
    new, old = ([p.with_name(f".{p.name}.{x}") for p in files] for x in ("baru", "lama"))
    try:
        r = sh(["/opt/homebrew/bin/mkcert", "-cert-file", str(new[0]), "-key-file", str(new[1]), *names])
        if r.returncode:
            die("mkcert gagal: " + (r.stderr or r.stdout)[-200:])
        os.chmod(new[1], 0o600)
        had = [p.exists() for p in files]
        for p, n, o, h in zip(files, new, old, had, strict=True):
            if h:
                shutil.copy2(p, o)
            os.replace(n, p)
        t = nginx_test()
        why = "nginx -t gagal: " + (t.stdout + t.stderr).strip()[-200:] if t.returncode else reload_error()
        if why:
            for p, o, h in zip(files, old, had, strict=True):
                os.replace(o, p) if h else p.unlink()
            die(f"sertifikat baru gagal dimuat, yang lama dikembalikan: {why}")
    finally:
        for p in (*new, *old):
            p.unlink(missing_ok=True)
    print(f"OK: sertifikat {', '.join(names)} diperbarui, nginx reload")
