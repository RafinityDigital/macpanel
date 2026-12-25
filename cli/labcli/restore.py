"""lab restore: the list of what is on the machine (manifest) in every backup, and the plan to restore it on a new Mac.

  lab restore manifest              print the manifest of this machine (JSON); called by backup.sh
  lab restore files plain|secret    list the configuration files for backup.sh, relative to / or HOME
  lab restore plan [BACKUP]         compare a backup with this Mac; read-only
  lab restore packages [BACKUP]     install the packages from the manifest; without --yes only a plan
  lab restore db ENGINE [BACKUP]    load a dump into a database engine that is still EMPTY; without --yes only a plan

BACKUP: a name (timestamp), or a folder: one backup, the macmini-backup folder, or the final backup of a level 3 uninstall.
The manifest comes from outside this machine: every name is matched against a strict pattern before it becomes a command argument.
Secret contents are never read to the screen; only the names of their files are mentioned.
"""

import gzip
import hashlib
import json
import os
import platform
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from labcli import backupdest, backuploc, dbver, setup
from labcli import dbswitch as sw
from labcli.core import BREW, HOME, LABBIN, MISE, OPS, PHPS, ROOT, SITES, formula, sh, tld
from labcli.dbcore import CRED
from labcli.runtime import TOOLS, VER_RE
from labcli.setup import SetupError, reason, t

VERSION = 1
NAME_RE = re.compile(r"^\d{8}-\d{6}\Z")
PKG_RE = re.compile(r"^[a-z0-9][a-z0-9@+._-]{0,80}\Z")
PHP_RE = re.compile(r"^\d{1,2}\.\d{1,2}\Z")
EXT_RE = re.compile(r"^[a-z][a-z0-9_]{0,30}\Z")
DB_FORMULA = re.compile(r"^(mysql|mariadb|postgresql)(@.+)?\Z")
PHP_FORMULA = re.compile(r"^php(@.+)?\Z")
DUMPS = dbver.DUMPS
ETC = Path("/opt/homebrew/etc")
LAUNCH = HOME / "Library/LaunchAgents"
# Secret values in ordinary configuration files. Comment lines and empty values (e.g. `mysqli.default_pw =`) do not count.
SECRET_LINE = re.compile(r"(requirepass|passw|secret|token|api[_-]?key|default_pw)[\w.\]-]*[\"']?\s*[=:\s]\s*[\"']?[^\s\"';=]", re.I)
URL_LOGIN = re.compile(r"://[^/\s:@<>]+:[^/\s@<>]+@")
ENV_SECRET = re.compile(r"PASS|SECRET|TOKEN|KEY|CREDENTIAL", re.I)


# ---------------------------------------------------------------- configuration files that go into the backup


def has_secret(path):
    """True when the file seems to contain a secret, or cannot be read (treated as secret: it is safer not to include it in plain form)."""
    try:
        raw = path.read_bytes()
        if path.suffix == ".plist":
            d = plistlib.loads(raw)
            return any(ENV_SECRET.search(k) for k in d.get("EnvironmentVariables", {})) or any(URL_LOGIN.search(str(a)) for a in d.get("ProgramArguments", []))
    except backupdest.PLIST_ERRORS:
        return True
    lines = [ln for ln in raw.decode("utf-8", "replace").splitlines() if ln.strip() and ln.strip()[0] not in "#;"]
    return any(SECRET_LINE.search(ln) or URL_LOGIN.search(ln) for ln in lines)


def plain_files():
    """(included, skipped) configuration files outside ~/MacPanel. Files that seem to contain a secret are skipped and mentioned by name."""
    cand = []
    for pat in ("php/*/php.ini", "php/*/conf.d/*.ini", "php/*/conf.d/*.ini.disabled", "php/*/php-fpm.d/*.conf", "my.cnf", "my.cnf.d/*.cnf", "mariadb/my.cnf", "mariadb/my.cnf.d/*.cnf"):
        cand += sorted(ETC.glob(pat))
    cand += [*sorted(ETC.glob("redis.d/*.conf")), ETC / "redis.conf", ETC / "dnsmasq.conf", *sorted(ETC.glob("dnsmasq.d/*.conf"))]
    # The agents of proxy connections are recreated from the list of connections (secrets archive), so they are not included here.
    cand += [p for pat in ("com.lab.*.plist", "com.macminiops.*.plist") for p in sorted(LAUNCH.glob(pat)) if not p.name.startswith("com.macminiops.proxy.")]
    cand += [CRED / n for n in ("backup.conf", "backup-dest.conf", "db-versions.json", "php-default")]
    cand += sorted((CRED / "disabled-tasks").glob("com.lab.*.plist"))  # restored but not turned on yet
    cand = [p for p in cand if p.is_file()]
    skip = [p for p in cand if has_secret(p)]
    return [p for p in cand if p not in skip], skip


def secret_files():
    """The credentials in ~/.config/macminiops that may only go into the encrypted archive."""
    out = [CRED / n for n in ("db.env", "redis.env", "dbusers.json", "regproxy.json", "warp-apps.json", "catalog/sources.json", "proxy/sources.json")]
    for d in ("projects", "proxy/secrets", "proxy/mihomo"):
        out += sorted((CRED / d).rglob("*"))
    # Workers/cron whose env contains a secret are not in the plain archive: their definition is only in this encrypted archive.
    out += [p for p in plain_files()[1] if p.name.startswith(("com.lab.worker.", "com.lab.job.")) and p.is_relative_to(HOME)]
    return [p for p in out if p.is_file() and not p.is_symlink() and p.suffix not in (".log", ".lock", ".sock", ".db", ".mmdb", ".dat")]


def cmd_files(a):
    base = Path("/") if a.kind == "plain" else HOME
    for p in plain_files()[0] if a.kind == "plain" else secret_files():
        rel = str(p.relative_to(base))
        if "\n" not in rel:
            print(rel)


# ---------------------------------------------------------------- manifest


def _json(argv, default):
    try:
        return json.loads(sh(argv).stdout)
    except (OSError, ValueError):
        return default


def brew_state():
    d = _json([BREW, "info", "--json=v2", "--installed"], {})
    fs = [
        dict(name=f["name"], tap=f.get("tap") or "", version=f["installed"][-1]["version"], pinned=bool(f.get("pinned")))
        for f in d.get("formulae", [])
        if f.get("installed") and any(k.get("installed_on_request") for k in f["installed"])
    ]
    return dict(formulae=fs, casks=[dict(name=c["token"], tap=c.get("tap") or "") for c in d.get("casks", [])])


def mise_state():
    if not Path(MISE).exists():
        return []
    out = []
    for name, vers in _json([MISE, "ls", "--json"], {}).items():
        out += [dict(tool=name, version=v.get("version", ""), default=v.get("requested_version") if v.get("active") else None) for v in vers if v.get("installed")]
    return out


def php_state():
    out = []
    for v in PHPS:
        if Path(f"/opt/homebrew/opt/{formula(v)}").exists():
            d = ETC / "php" / v / "conf.d"
            out.append(dict(version=v, extensions=sorted(p.name[len("ext-lab-") : -len(".ini")] for p in d.glob("ext-lab-*.ini"))))
    return out


def site_state():
    out = []
    for f in sorted(SITES.glob("*.conf*")) if SITES.is_dir() else []:
        if not re.search(r"\.conf(\.disabled)?$", f.name):
            continue
        text = f.read_text(errors="replace")
        root, port, php = (re.search(p, text, re.M) for p in (r"^\s*root\s+([^;]+);", r"proxy_pass\s+http://127\.0\.0\.1:(\d+)", r"php-fpm-dev-(\d+\.\d+)\.sock"))
        out.append(
            dict(
                name=f.name.split(".conf")[0],
                enabled=f.name.endswith(".conf"),
                root=root.group(1).strip() if root else None,
                port=int(port.group(1)) if port else None,
                php=php.group(1) if php else None,
            )
        )
    return out


def docker_state():
    exe = "/opt/homebrew/bin/docker"
    if not Path(exe).exists():
        return None
    try:
        r = sh([exe, "volume", "ls", "--format", "{{.Name}}"], timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return dict(running=False, volumes=[])
    return dict(running=r.returncode == 0, volumes=r.stdout.split() if r.returncode == 0 else [])


def manifest(skipped=()):
    """skipped: registered engines missing from this backup. The backup list, restore, and warnings read it here instead of guessing from file names."""
    from labcli.services import snapshot

    kept, secret = plain_files()
    git = sh(["/usr/bin/git", "-C", str(OPS / "panel"), "rev-parse", "HEAD"]).stdout.strip()
    keys = setup.root_keys()
    return dict(
        manifest=VERSION,
        created=int(time.time()),
        macos=platform.mac_ver()[0],
        arch=platform.machine(),
        home=str(HOME),
        root=str(ROOT),
        tld=tld(),
        panel_commit=git,
        brew=brew_state(),
        mise=mise_state(),
        php=php_state(),
        databases={e: dbver.active(e) for e in dbver.DEFAULTS if sw.ROOT_KEY[e] in keys},
        skipped=backuploc._engines(skipped),
        services=[dict(id=s["id"], state=s["state"]) for s in snapshot() if s["installed"]],
        sites=site_state(),
        workers=sorted(p.stem for p in LAUNCH.glob("com.lab.*.plist")),
        docker=docker_state(),
        config=[tilde(p) for p in kept],
        config_skipped=[tilde(p) for p in secret],
        secrets_encrypted=bool(backupdest.read_dest()["AGE_RECIPIENT"]),
    )


def tilde(p):
    s = str(p)
    return "~" + s[len(str(HOME)) :] if s.startswith(str(HOME) + "/") else s


# ---------------------------------------------------------------- finding and reading a backup


def find_backup(arg):
    """The folder of one backup. An error when it does not exist; never guesses across locations."""
    from labcli import backuploc as loc

    if not arg:
        names = loc.available_names()
        if not names:
            raise SetupError(
                t(
                    "belum ada backup di Mac ini. Sebut foldernya, mis. lab restore plan /Volumes/<disk>/macmini-backup",
                    "no backup found on this Mac. Name its folder, e.g. lab restore plan /Volumes/<disk>/macmini-backup",
                )
            )
        arg = names[0]
    if NAME_RE.match(arg):
        hit = loc.find(arg)
        if not hit:
            raise SetupError(t(f"backup {arg} tidak ada atau disknya tidak terpasang", f"backup {arg} does not exist or its disk is not connected"))
        return hit[1]
    p = Path(arg).expanduser().resolve()
    if (p / "SHA256SUMS").is_file():
        return p
    for sub in (p, p / "macmini-backup", p / "backup/staging"):
        found = sorted((d for d in sub.glob("20*") if NAME_RE.match(d.name) and (d / "SHA256SUMS").is_file()), reverse=True) if sub.is_dir() else []
        if found:
            return found[0]
    raise SetupError(t(f"tidak ada backup MacPanel di {p}", f"no MacPanel backup in {p}"))


def read_manifest(folder):
    """The filtered manifest; None for an old backup that does not have one yet."""
    f = folder / "manifest.json"
    if not f.exists():
        return None
    try:
        d = json.loads(f.read_text())
        if d["manifest"] != VERSION:
            raise SetupError(t(f"manifest versi {d['manifest']} tidak dikenal; perbarui MacPanel dulu", f"unknown manifest version {d['manifest']}; update MacPanel first"))
        brew = d["brew"]
        return dict(
            d,
            formulae=[x for x in brew["formulae"] if PKG_RE.match(x["name"])],
            casks=[x for x in brew["casks"] if PKG_RE.match(x["name"])],
            mise=[x for x in d["mise"] if PKG_RE.match(x["tool"])],
            php=[dict(version=x["version"], extensions=[e for e in x["extensions"] if EXT_RE.match(e)]) for x in d["php"] if PHP_RE.match(x["version"])],
            databases={e: v for e, v in d["databases"].items() if e in dbver.DEFAULTS and dbver.VER_RE.match(v)},
            skipped=[e for e in DUMPS if e in (d.get("skipped") or [])],
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise SetupError(t(f"manifest rusak: {f}", f"damaged manifest: {f}")) from e


def verify_file(folder, name):
    """Check one file against SHA256SUMS."""
    want = {ln.split(None, 1)[1].lstrip("*"): ln.split()[0] for ln in (folder / "SHA256SUMS").read_text().splitlines() if len(ln.split(None, 1)) == 2}
    h = hashlib.sha256()
    with open(folder / name, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    if want.get(name) != h.hexdigest():
        raise SetupError(t(f"checksum {name} tidak cocok: backup rusak atau berubah", f"checksum mismatch for {name}: the backup is damaged or was changed"))


# ---------------------------------------------------------------- plan


def core_tap(x):
    return x.get("tap", "") in ("", "homebrew/core", "homebrew/cask")


def package_steps(m, casks=False):
    """[(description, argv)] for what is not on this Mac yet. Databases are left out: they have a step of their own because data is involved."""
    here = brew_state()
    have, have_casks = {f["name"] for f in here["formulae"]}, {c["name"] for c in here["casks"]}
    installed = set(sh([BREW, "list", "--formula", "-1"]).stdout.split()) | have
    S = [(f["name"], [BREW, "install", f["name"]]) for f in m["formulae"] if core_tap(f) and f["name"] not in installed and not DB_FORMULA.match(f["name"]) and not PHP_FORMULA.match(f["name"])]
    php_here = {p["version"]: set(p["extensions"]) for p in php_state()}
    for p in m["php"]:
        if p["version"] not in PHPS:  # a series newer than the base list exists only in the `php` formula; once installed, `lab php` knows it
            S.append(("php", [BREW, "install", "php"]))
        if p["version"] not in php_here:
            S.append((f"PHP {p['version']}", [LABBIN, "php", "install", p["version"]]))
        S += [(f"PHP {p['version']}: {e}", [LABBIN, "ext", "install", p["version"], e]) for e in p["extensions"] if e not in php_here.get(p["version"], ())]
    got = {(x["tool"], x["version"]) for x in mise_state()}
    defaults = {x["tool"] for x in mise_state() if x["default"]}
    for x in m["mise"]:
        if x["tool"] not in TOOLS or not VER_RE.match(x["version"]):
            continue
        want = x["default"] if x["default"] and VER_RE.match(x["default"]) else None
        if want and x["tool"] not in defaults:
            S.append((f"{x['tool']} {want}", [LABBIN, "runtime", "use", x["tool"], want]))
        elif not want and (x["tool"], x["version"]) not in got:
            S.append((f"{x['tool']} {x['version']}", [LABBIN, "runtime", "install", x["tool"], x["version"]]))
    if casks:
        S += [(c["name"], [BREW, "install", "--cask", c["name"]]) for c in m["casks"] if core_tap(c) and c["name"] not in have_casks]
    return S


def last_with(folder, eng):
    """Name of the newest backup in the same location that contains a dump of this engine, "" when there is none."""
    try:
        return max((d.name for d in folder.parent.iterdir() if NAME_RE.match(d.name) and (d / DUMPS[eng]).is_file()), default="")
    except OSError:
        return ""


def skipped_text(eng, last):
    """Why this engine cannot be restored from this backup, and from which one it can."""
    name = dbver.LABEL[eng]
    return t(
        f"{name} tidak ada di backup ini: mesinnya tidak bisa di-dump saat itu, biasanya karena sedang dimatikan." + (f" Backup terakhir yang memuatnya: {last}." if last else ""),
        f"{name} is not in this backup: it could not be dumped at the time, usually because it was turned off." + (f" The latest backup that has it: {last}." if last else ""),
    )


def plan(folder):
    """The complete plan as data. Read-only."""
    m = read_manifest(folder)
    files = {f.name: f.stat().st_size for f in folder.iterdir() if f.is_file()}
    dbs = [dict(engine=e, file=f, size=files[f], version=(m or {}).get("databases", {}).get(e), here=setup.answers(e)) for e, f in DUMPS.items() if f in files]
    out = dict(
        backup=str(folder),
        manifest=bool(m),
        files=files,
        databases=dbs,
        skipped=[dict(engine=e, last=last_with(folder, e)) for e in (m or {}).get("skipped", [])],
        secrets="secrets.tar.gz.age" in files,
        panel_db="panel.db" in files,
        packages=[],
        casks=[],
        third_party=[],
        pins=[],
        sites=[],
        workers=[],
    )
    if not m:
        return out
    here = {c["name"] for c in brew_state()["casks"]}
    out.update(
        home=m.get("home"),
        same_home=m.get("home") == str(HOME),
        tld=m.get("tld"),
        packages=[w for w, _ in package_steps(m)],
        casks=[c["name"] for c in m["casks"] if c["name"] not in here],
        third_party=[f"{x['tap']}/{x['name']}" for x in [*m["formulae"], *m["casks"]] if not core_tap(x)],
        pins=[f["name"] for f in m["formulae"] if f.get("pinned")],
        sites=[dict(s, here=site_here(s)) for s in m.get("sites", []) if isinstance(s, dict) and re.fullmatch(r"[a-z0-9-]{1,40}", str(s.get("name")))],
        workers=m.get("workers", []),
        config_skipped=m.get("config_skipped", []),
        docker=m.get("docker"),
    )
    return out


def site_here(s):
    return any((SITES / f"{s['name']}.conf{x}").exists() for x in ("", ".disabled"))


def print_plan(p):
    q = shlex.quote(p["backup"])
    size = lambda n: f"{n / 1e6:.1f} MB"
    print(f"Backup: {p['backup']}")
    if not p["manifest"]:
        print("  " + t("Backup lama tanpa manifest: daftar paket tidak tersedia. Pasang lewat `lab setup stack`.", "Older backup without a manifest: no package list. Install with `lab setup stack`."))
    print("\n" + t("1. Rahasia (kerjakan paling dulu)", "1. Secrets (do this first)"))
    if p["secrets"]:
        print(f"   age -d -i <{t('kunci-privat', 'private-key')}> {q}/secrets.tar.gz.age | tar -xzf - -k -C ~")
        print(
            "   "
            + t(
                "Berisi kata sandi database, .env situs, dan koneksi proxy. -k: berkas yang sudah ada tidak ditimpa.",
                "Holds database passwords, site .env files and proxy connections. -k keeps files that already exist.",
            )
        )
    else:
        print(
            "   "
            + t(
                "TIDAK ADA di backup ini. Kata sandi database, .env situs, dan koneksi proxy harus dibuat ulang.",
                "NOT in this backup. Database passwords, site .env files and proxy connections must be recreated.",
            )
        )
    print("\n" + t("2. Paket", "2. Packages"))
    if p["packages"]:
        print("   " + t("belum ada di Mac ini: ", "missing on this Mac: ") + ", ".join(p["packages"]))
        print(f"   lab restore packages {q} --yes")
    elif p["manifest"]:
        print("   " + t("semua sudah ada", "all present"))
    if p["casks"]:
        print("   " + t("aplikasi Mac (hanya dengan --casks): ", "Mac apps (only with --casks): ") + ", ".join(p["casks"]))
    if p["third_party"]:
        print("   " + t("dari tap pihak ketiga, pasang sendiri: ", "from third-party taps, install yourself: ") + ", ".join(p["third_party"]))
    if p["pins"]:
        print("   " + t("ditahan (pin) di Mac lama: ", "pinned on the old Mac: ") + ", ".join(p["pins"]))
    print("\n" + t("3. Database (satu per satu, hanya ke mesin yang masih kosong)", "3. Databases (one at a time, only into an empty engine)"))
    for d in p["databases"]:
        now = t("sudah berjalan di sini", "already running here") if d["here"] else t("belum ada di sini", "not here yet")
        print(f"   {dbver.LABEL[d['engine']]} {d['version'] or ''} ({size(d['size'])}, {now})")
        if not d["here"]:
            print(f"     lab setup db {d['engine']}")
        print(f"     lab restore db {d['engine']} {q} --yes")
    for x in p["skipped"]:
        print("   " + skipped_text(x["engine"], x["last"]))
    if not p["databases"] and not p["skipped"]:
        print("   " + t("tidak ada dump", "no dumps"))
    print("\n" + t("4. Situs (satu per satu; berkas yang ada tidak ditimpa)", "4. Sites (one at a time; existing files are not overwritten)"))
    if p["manifest"] and not p["same_home"]:
        print(
            "   "
            + t(
                f"Folder rumah berbeda ({p['home']}): daftarkan situs dengan `lab site add`, jangan menyalin conf nginx lama.",
                f"Different home folder ({p['home']}): register sites with `lab site add`; do not copy the old nginx files.",
            )
        )
    for s in p["sites"]:
        kind = f"port {s['port']}" if s.get("port") else s.get("root") or "?"
        print(f"   {s['name']:24}{t('sudah ada', 'present') if s['here'] else t('belum ada', 'missing'):12}{kind}" + (f"  PHP {s['php']}" if s.get("php") else ""))
    print(f"   {t('daftar isi', 'contents')}: tar -tzf {q}/developer.tar.gz")
    print("\n" + t("5. Hanya bisa Anda lakukan", "5. Only you can do these"))
    if p["panel_db"]:
        print(
            "   - "
            + t(
                "Akun panel: kunci 2FA ada di Keychain Mac lama dan tidak ikut backup. Setelah panel.db dipulihkan: panel user 2fa on <nama>",
                "Panel account: the 2FA key is in the old Mac's Keychain and not in the backup. After restoring panel.db: panel user 2fa on <name>",
            )
        )
    print("   - " + t("Tailscale: tailscale up, lalu sesuaikan DNS (IP baru): lab sys dns", "Tailscale: tailscale up, then update DNS (new IP): lab sys dns"))
    print("   - " + t("Sertifikat: CA mkcert baru, percayai lagi di tiap perangkat", "Certificates: a new mkcert CA, trust it again on every device"))
    for w in p["workers"]:
        print(f"   - worker/cron {w}: config.tar.gz, Library/LaunchAgents")
    if p.get("config_skipped"):
        print("   - " + t("memuat rahasia, tidak ikut backup biasa: ", "contain secrets, left out of the plain backup: ") + ", ".join(p["config_skipped"]))
    if p.get("docker"):
        print(
            "   - "
            + t("Volume Docker tidak ikut backup (hanya dump PostgreSQL-nya): ", "Docker volumes are not in the backup (only PostgreSQL dumps): ")
            + (", ".join(p["docker"]["volumes"]) or t("Docker mati saat backup, daftarnya tidak diketahui", "Docker was off during the backup, list unknown"))
        )
    print("\n" + t("Ini hanya rencana; tidak ada yang diubah.", "This is only a plan; nothing was changed."))


def packages(a):
    m = read_manifest(find_backup(a.backup))
    if not m:
        raise SetupError(t("backup ini belum punya manifest; pakai `lab setup stack`", "this backup has no manifest; use `lab setup stack`"))
    steps = package_steps(m, a.casks)
    if not steps:
        print(t("Semua paket dari backup sudah ada.", "Every package from the backup is already here."))
        return 0
    if not a.yes:
        print(t("Yang akan dipasang (versi terbaru, bukan versi lama):", "Would install (current versions, not the old ones):"))
        for what, _ in steps:
            print(f"  - {what}")
        print(t("Belum ada yang dipasang. Tambahkan --yes.", "Nothing was installed. Add --yes."))
        return 0
    if any(argv[1:2] == ["runtime"] for _, argv in steps) and not Path(MISE).exists() and not any(what == "mise" for what, _ in steps):
        steps.insert(0, ("mise", [BREW, "install", "mise"]))
    bad = setup.run_steps(steps)
    if bad:
        print(t("Gagal: ", "Failed: ") + ", ".join(bad))
        return 1
    print(t("OK. Database dan situs belum disentuh; lihat: lab restore plan", "OK. Databases and sites were not touched; see: lab restore plan"))
    return 0


# ---------------------------------------------------------------- loading a dump


def load_dump(inst, path):
    """Stream a dump into an empty engine. The root password of THIS machine is set again at the end: an --all-databases dump brings the root account of the
    old machine."""
    env = dict(os.environ, **sw.LOCALE, **(sw.pg_env(inst) if inst.eng == "pgsql" else sw.my_env(inst)))
    if inst.eng == "pgsql":
        argv, tail = [inst.bin + "psql", "-h127.0.0.1", f"-p{inst.port}", "-Udev", "-d", "postgres", "-X", "-q"], b""
    else:
        argv = [inst.bin + ("mariadb" if inst.eng == "mariadb" else "mysql"), "-h127.0.0.1", f"-P{inst.port}", "-uroot"]
        tail = f"\nFLUSH PRIVILEGES;\nALTER USER 'root'@'127.0.0.1' IDENTIFIED BY '{inst.rootpw}';\nALTER USER 'root'@'localhost' IDENTIFIED BY '{inst.rootpw}';\nFLUSH PRIVILEGES;\n".encode()
    import tempfile

    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, env=env)
        try:
            with gzip.open(path, "rb") as f:
                shutil.copyfileobj(f, p.stdin, 1 << 20)
            p.stdin.write(tail)
            p.stdin.close()
        except BrokenPipeError:
            pass  # the client stopped because of an SQL error; its message is read below
        rc = p.wait()
        err.seek(0)
        text = err.read().decode("utf-8", "replace")
    # pg_dumpall always contains CREATE ROLE dev, which already exists on the new machine
    bad = [ln for ln in text.splitlines() if "ERROR" in ln and 'role "dev" already exists' not in ln]
    if rc or bad:
        raise SetupError((bad or text.strip().splitlines() or [f"rc={rc}"])[0].replace(inst.rootpw, "***")[:300])


def restore_db(a, inst=None):
    folder, eng = find_backup(a.backup), a.engine
    name = DUMPS[eng]
    if not (folder / name).is_file():
        if eng in (read_manifest(folder) or {}).get("skipped", []):
            raise SetupError(skipped_text(eng, last_with(folder, eng)))
        raise SetupError(t(f"backup ini tidak memuat {name}", f"this backup has no {name}"))
    i = inst or sw.live_inst(eng)
    try:
        dbs = sw.user_dbs(i)
    except sw.SwitchError as e:
        raise SetupError(t(f"{dbver.LABEL[eng]} tidak menjawab; jalankan dulu: lab setup db {eng}", f"{dbver.LABEL[eng]} does not answer; first run: lab setup db {eng}")) from e
    if dbs:
        raise SetupError(
            t(
                f"ditolak: {dbver.LABEL[eng]} sudah berisi {', '.join(dbs[:8])}. Dump hanya dimuat ke mesin kosong supaya data tidak tertimpa",
                f"refused: {dbver.LABEL[eng]} already contains {', '.join(dbs[:8])}. A dump is only loaded into an empty engine so no data is overwritten",
            )
        )
    if not a.yes:
        print(t(f"Akan memuat {folder / name} ke {dbver.LABEL[eng]} yang masih kosong. Tambahkan --yes.", f"Would load {folder / name} into the empty {dbver.LABEL[eng]}. Add --yes."))
        return 0
    verify_file(folder, name)
    load_dump(i, folder / name)
    print("OK: " + (", ".join(sw.user_dbs(i)) or t("dump tidak memuat database proyek", "the dump contains no project databases")))
    if eng == "pgsql":
        print(
            t(
                "Kata sandi role PostgreSQL tidak ikut dump. Per proyek: lab db passwd <nama> --engine pgsql, lalu perbarui .env-nya.",
                "PostgreSQL role passwords are not in the dump. Per project: lab db passwd <name> --engine pgsql, then update its .env.",
            )
        )
    return 0


def restore_cmd(a):
    setup.LANG = getattr(a, "lang", "id")
    try:
        if a.act == "manifest":
            print(json.dumps(manifest([x for x in a.skipped.split(",") if x]), indent=1))
            return 0
        if a.act == "files":
            return cmd_files(a)
        if a.act == "packages":
            return packages(a)
        if a.act == "db":
            return restore_db(a)
        if a.act in ("list", "check", "show", "apply"):
            from labcli import restorerun as rr

            return {"list": rr.list_backups, "check": rr.check_backup, "show": rr.show, "apply": rr.apply_backup}[a.act](a)
        p = plan(find_backup(a.backup))
        print(json.dumps(p)) if a.json else print_plan(p)
        return 0
    except (SetupError, sw.SwitchError, OSError) as e:
        print("lab:", reason(e), file=sys.stderr)
        return 1
