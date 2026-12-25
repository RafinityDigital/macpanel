"""lab domain: akhiran (TLD) domain lokal yang berlaku global, dan migrasinya.

Sumber kebenaran: berkas `<root>/server/tld`. Selama migrasi, akhiran lama ada di `<root>/server/tld-old` dan kedua nama
dilayani berdampingan (server_name berisi nama baru + lama, sertifikat memuat keduanya, dnsmasq menjawab keduanya), sehingga
perangkat yang belum mengenal akhiran baru tidak terkunci. `finish` mematikan nama lama; `rollback` memulihkan cadangan.

Yang butuh sudo hanya dnsmasq (mulai ulang) dan /etc/resolver; password lewat stdin lewat Runner yang sama dengan `lab doh`.
Yang tidak pernah diubah otomatis: berkas .env aplikasi Anda (hanya dilaporkan) dan DNS Tailscale (konsol admin).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from labcli import apache, dnslock
from labcli.core import HOME, OPS, ROOT, sh
from labcli.undo import hold_signals, stoppable

CERTS = Path(os.environ.get("MACPANEL_CERTS", "/opt/homebrew/etc/nginx/certs"))
DNSMASQ_CONF = dnslock.CONF  # the Homebrew way; while locked dnslock.conf_file() is the one in use
RESOLVER_DIR = Path(os.environ.get("MACPANEL_RESOLVER_DIR", "/etc/resolver"))
PANEL_PLIST = Path(os.environ.get("MACPANEL_PANEL_PLIST", str(HOME / "Library/LaunchAgents/com.macminiops.panel.plist")))
PANEL_LABEL = "com.macminiops.panel"
NGINX = "/opt/homebrew/bin/nginx"
MKCERT = "/opt/homebrew/bin/mkcert"
DNSMASQ_BIN = "/opt/homebrew/opt/dnsmasq/sbin/dnsmasq"

DEFAULT_TLD = "lab"
RECOMMENDED = ("lab", "test", "internal", "home.arpa")
# Tidak pernah boleh: bentrok protokol (mDNS), tidak bisa dari perangkat lain, atau dicadangkan untuk keperluan lain.
RESERVED = {"local", "localhost", "onion", "invalid", "example", "arpa", "in-addr.arpa", "ip6.arpa", "alt"}
# TLD publik populer dan yang dipaksa HTTPS (HSTS preload): nama situs lokal di sini akan menabrak internet nyata.
PUBLIC = set(
    "com net org io ai co me tv cc xyz info biz online site tech cloud store shop blog one app dev page new zip mov foo day "
    "app edu gov mil int cn ru de uk fr jp in us nl br au ca id my sg th vn ph kr tw hk es it pl se no fi dk ch at be pt gr "
    "tr ua cz ro hu bg ir il za mx ar cl pe ve nz ie".split()
)
# Dipakai luas di jaringan rumah/kantor tetapi tidak resmi dicadangkan: boleh, dengan konfirmasi.
COLLISION = {"home", "corp", "lan", "intranet", "private", "localdomain", "internal-lab"}

LABEL = r"[a-z]([a-z0-9-]{0,18}[a-z0-9])?"
TLD_RE = re.compile(rf"^{LABEL}(\.{LABEL}){{0,2}}\Z")
HOST_LABEL = r"[A-Za-z0-9*][A-Za-z0-9-]*"
FILE_EXT = r"(?:-key)?\.(?:pem|conf|log|key|crt|sock)"


class DomainError(Exception):
    pass


# ----------------------------------------------------------------------------- dasar


def tld_file():
    return OPS / "tld"


def old_file():
    return OPS / "tld-old"


def current_tld():
    try:
        v = tld_file().read_text().strip().lower()
    except OSError:
        return DEFAULT_TLD
    return v or DEFAULT_TLD


def transition_old():
    """Akhiran lama yang masih dilayani berdampingan, atau None."""
    try:
        v = old_file().read_text().strip().lower()
    except OSError:
        return None
    return v or None


def active_tlds():
    """Semua akhiran yang saat ini dilayani: yang utama dan (bila ada migrasi berjalan) yang lama."""
    cur, old = current_tld(), transition_old()
    return [cur] + ([old] if old and old != cur else [])


def atomic_write(path, text, mode=None):
    path = Path(path)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(text)
    if mode is None and path.exists():
        mode = path.stat().st_mode & 0o777
    if mode is not None:
        os.chmod(tmp, mode)
    os.replace(tmp, path)


def validate(raw):
    """Periksa calon akhiran. level: ok (disarankan), warn (boleh dengan konfirmasi), bad (ditolak). `code` kunci terjemahan UI."""
    t = (raw or "").strip().lower().lstrip(".")
    if not t:
        return dict(tld="", ok=False, level="bad", code="empty")
    if len(t) > 40 or not TLD_RE.match(t):
        return dict(tld=t, ok=False, level="bad", code="format")
    if t in RECOMMENDED:
        return dict(tld=t, ok=True, level="ok", code="recommended")
    last = t.rsplit(".", 1)[-1]
    if t in RESERVED or last in RESERVED:
        return dict(tld=t, ok=False, level="bad", code="reserved")
    if last in PUBLIC or (len(t.split(".")) == 1 and len(t) == 2):
        return dict(tld=t, ok=False, level="bad", code="public")
    if last in COLLISION:
        return dict(tld=t, ok=True, level="warn", code="collision")
    return dict(tld=t, ok=True, level="warn", code="custom")


def host_re(tld):
    """Nama host berakhiran `tld`. Tidak menangkap domain lain (x.lab.example.com) tetapi menangkap x.lab.pem (nama berkas sertifikat)."""
    t = re.escape(tld)
    return re.compile(rf"(?<![A-Za-z0-9_-])((?:{HOST_LABEL}\.)+){t}(?=(?:{FILE_EXT}\b)|(?![A-Za-z0-9_-]|\.[A-Za-z0-9]))")


# server_name nginx (kelompok 1-3), atau satu baris ServerName/ServerAlias Apache (4-6)
NAMES_RE = re.compile(r"(server_name\s+)([^;]+)(;)|^([ \t]*)Server(Name|Alias)[ \t]+(\S[^\n]*?)[ \t]*(?:\n|\Z)", re.MULTILINE)


def rewrite(text, old, new, keep_old=True):
    """Ganti nama host `.old` menjadi `.new` di seluruh teks konfigurasi. Di daftar nama situs (server_name nginx, ServerName/ServerAlias Apache) nama
    lama ikut dipertahankan di belakang nama baru (keep_old) agar kedua nama dilayani selama masa transisi."""
    rx = host_re(old)
    main = ""  # ServerName vhost yang sedang dibaca

    def swap(m):
        return m.group(1) + new

    def names(toks):
        kept = [t for t in toks if rx.fullmatch(t)] if keep_old else []
        return list(dict.fromkeys([rx.sub(swap, t) for t in toks] + kept))

    def directive(m):
        nonlocal main
        if m.group(1):
            return m.group(1) + " ".join(names(m.group(2).split())) + m.group(3)
        pad, out = m.group(4), names(m.group(6).split())
        if m.group(5) == "Name":
            main, line, out = out[0], f"{pad}ServerName {out[0]}\n", out[1:]
        else:
            line, out = "", [t for t in out if t != main]
        return line + (f"{pad}ServerAlias {' '.join(out)}\n" if out else "")

    pieces = []
    last = 0
    for m in NAMES_RE.finditer(text):
        pieces.append(rx.sub(swap, text[last : m.start()]))
        pieces.append(directive(m))
        last = m.end()
    pieces.append(rx.sub(swap, text[last:]))
    return "".join(pieces)


def drop_old(text, old):
    """Buang nama berakhiran `.old` dari daftar nama situs (selesai masa transisi). Rujukan lain sudah berupa nama baru."""
    rx = host_re(old)

    def directive(m):
        toks = [t for t in (m.group(2) or m.group(6)).split() if not rx.fullmatch(t)]
        if m.group(1):
            return m.group(1) + " ".join(toks) + m.group(3)
        return f"{m.group(4)}Server{m.group(5)} {' '.join(toks)}\n" if toks else ""

    return NAMES_RE.sub(directive, text)


def server_names(text):
    out = []
    for m in re.finditer(r"server_name\s+([^;]+);", text):
        for t in m.group(1).split():
            if t not in out:
                out.append(t)
    return out


def local_names(text, tlds):
    """Nama server_name yang berakhiran salah satu akhiran lokal (inilah yang boleh masuk sertifikat mkcert)."""
    return [n for n in server_names(text) if any(host_re(t).fullmatch(n) for t in tlds)]


def cert_paths(text):
    """Jalur sertifikat di dalam folder CERTS yang dirujuk konfigurasi: (pem, key) atau None bila bukan jalur kita."""
    c = re.search(r"ssl_certificate\s+([^;\s]+);", text)
    k = re.search(r"ssl_certificate_key\s+([^;\s]+);", text)
    if not c or not k:
        return None
    pem, key = Path(c.group(1)), Path(k.group(1))
    if pem.parent != CERTS or key.parent != CERTS:
        return None
    return pem, key


def cert_sans(pem):
    """Nama (SAN) di dalam berkas sertifikat; kosong bila tak terbaca. Dipakai agar wildcard lama (*.situs.lab) ikut terbawa ke sertifikat baru."""
    try:
        import ssl

        info = ssl._ssl._test_decode_cert(str(pem))  # noqa: SLF001 - the only way to read a PEM without openssl
        return [v for k, v in info.get("subjectAltName", ()) if k == "DNS"]
    except Exception:  # noqa: BLE001
        return []


def wildcard_names(pem, old, new):
    """Wildcard di sertifikat lama (mis. *.untung.lab) dipetakan ke akhiran baru (*.untung.test)."""
    rx = host_re(old)
    out = []
    for n in cert_sans(pem):
        if n.startswith("*.") and rx.fullmatch(n[2:]):
            out.append("*." + rx.sub(lambda m: m.group(1) + new, n[2:]))
    return out


def model_of(text):
    first = text.split("\n", 1)[0]
    if not first.startswith("# panel-model:"):
        return None
    try:
        return json.loads(first[len("# panel-model:") :])
    except ValueError:
        return None


# ----------------------------------------------------------------------------- inventaris


def site_files():
    """Semua situs, termasuk yang dijeda (*.conf.disabled): tanpa ini namanya dan sertifikatnya tertinggal di akhiran lama dan tidak bisa diaktifkan lagi."""
    d = OPS / "nginx/sites"
    return sorted(p for p in [*d.glob("*.conf"), *d.glob("*.conf.disabled")] if p.is_file() and not p.is_symlink())


def site_name(p):
    return p.name.split(".conf")[0]


def extra_files():
    """Konfigurasi lain yang memuat nama host: listener publik sementara dan vhost Apache."""
    out = []
    for d in (OPS / "nginx/public", OPS / "apache/sites"):
        if d.is_dir():
            out += sorted(p for p in d.glob("*.conf") if p.is_file() and not p.is_symlink())
    return out


def compose_files(wwwroot=None):
    """docker-compose.yml aplikasi Docker terpasang yang memuat nama host lokal (ROOT_URL, WEBHOOK_URL, dsb)."""
    base = wwwroot or (ROOT / "wwwroot")
    out = []
    if base.is_dir():
        for d in sorted(base.iterdir()):
            f = d / "docker-compose.yml"
            if d.is_dir() and not d.is_symlink() and f.is_file() and not f.is_symlink():
                out.append(f)
    return out


ENV_KEY_RE = re.compile(r"^(APP_URL|[A-Z0-9_]*(URL|HOST|DOMAIN|ORIGIN)[A-Z0-9_]*)\Z")


def env_hits(tlds, wwwroot=None):
    """Berkas .env proyek yang menyebut nama host lokal: HANYA nama berkas dan nama kunci yang dilaporkan, tanpa nilai. Tidak diubah."""
    base = wwwroot or (ROOT / "wwwroot")
    # nama host lengkap (app.lab) maupun domain sesi telanjang (.lab)
    rxs = [host_re(t) for t in tlds] + [re.compile(rf"(?<![A-Za-z0-9_-])\.{re.escape(t)}(?![A-Za-z0-9_-])") for t in tlds]
    hits = []
    if not base.is_dir():
        return hits
    for d in sorted(base.iterdir()):
        if not d.is_dir() or d.is_symlink():
            continue
        for f in (d / ".env", d / "app/.env"):
            if not f.is_file() or f.is_symlink():
                continue
            try:
                lines = f.read_text(errors="replace").splitlines()
            except OSError:
                continue
            for ln in lines:
                if ln.lstrip().startswith("#") or "=" not in ln:
                    continue
                k, _, v = ln.partition("=")
                k = k.strip()
                if ENV_KEY_RE.match(k) and any(rx.search(v) for rx in rxs):
                    hits.append(dict(site=d.name, file=str(f.relative_to(base)), key=k))
    return hits


AGENTS = Path(os.environ.get("MACPANEL_AGENTS_DIR", str(HOME / "Library/LaunchAgents")))


def job_hits(tlds, agents=None):
    """Job cron dan worker (LaunchAgent com.lab.*) yang perintahnya menyebut nama host lokal (mis. URL schedule/run). Hanya nama job; tidak diubah."""
    base = agents or AGENTS
    rxs = [host_re(t) for t in tlds]
    out = []
    if not base.is_dir():
        return out
    for f in sorted(base.glob("com.lab.*.plist")):
        if f.is_symlink() or not f.is_file():
            continue
        try:
            txt = f.read_text(errors="replace")
        except OSError:
            continue
        if any(rx.search(txt) for rx in rxs):
            out.append(f.name[len("com.lab.") : -len(".plist")])
    return out


def dnsmasq_state(tld):
    try:
        lines = (dnslock.conf_file() or DNSMASQ_CONF).read_text(errors="replace").splitlines()
    except OSError:
        return dict(conf=False, ip=None, tlds=[])
    addrs = []
    for ln in lines:
        m = re.match(r"^\s*address=/([a-z0-9.-]+)/([0-9.]+)\s*$", ln)
        if m:
            addrs.append((m.group(1), m.group(2)))
    ip = next((i for t, i in addrs if t == tld), None) or (addrs[0][1] if addrs else None)
    return dict(conf=True, ip=ip, tlds=[t for t, _ in addrs])


def resolver_state(tld):
    f = RESOLVER_DIR / tld
    if not f.exists():
        return dict(exists=False, managed_by_tailscale=False)
    try:
        txt = f.read_text(errors="replace")
    except OSError:
        txt = ""
    return dict(exists=True, managed_by_tailscale="tailscale" in txt.lower())


def panel_origins(plist=None):
    try:
        t = (plist or PANEL_PLIST).read_text()
    except OSError:
        return []
    m = re.search(r"<string>--origin</string>\s*<string>([^<]+)</string>", t)
    return m.group(1).split(",") if m else []


def inventory(new=None):
    old = current_tld()
    tlds = active_tlds()
    sites = []
    for f in site_files():
        text = f.read_text(errors="replace")
        names = local_names(text, tlds)
        cp = cert_paths(text)
        sites.append(
            dict(
                name=site_name(f),
                kind="managed" if model_of(text) is not None else "custom",
                hosts=names,
                wildcard=any(n.startswith("*.") for n in names),
                cert=bool(cp and cp[0].exists()),
                cert_ours=cp is not None,
                system=site_name(f) in ("panel", "db", "stats", "home"),
            )
        )
    others = [str(p.relative_to(OPS)) for p in extra_files() if any(host_re(t).search(p.read_text(errors="replace")) for t in tlds)]
    apps = [str(p.parent.name) for p in compose_files() if any(host_re(t).search(p.read_text(errors="replace")) for t in tlds)]
    dns = dnsmasq_state(old)
    out = dict(
        tld=old,
        old=transition_old(),
        sites=sites,
        other_confs=others,
        compose_apps=apps,
        env_hits=env_hits(tlds),
        job_hits=job_hits(tlds),
        dns=dict(dns, resolver=resolver_state(old)),
        panel_origins=panel_origins(),
        recommended=list(RECOMMENDED),
    )
    if new is not None:
        out["check"] = validate(new)
    return out


# ----------------------------------------------------------------------------- langkah


def nginx_test():
    r = sh([NGINX, "-t", "-c", str(OPS / "nginx/nginx.conf")])
    return r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()[-400:]


def nginx_reload():
    if sh(["/usr/bin/pgrep", "-f", "nginx: master"]).returncode:
        return True  # nginx tidak berjalan: tidak ada yang dimuat ulang
    return sh([NGINX, "-s", "reload"]).returncode == 0


def issue_cert(pem, key, names):
    r = sh([MKCERT, "-cert-file", str(pem), "-key-file", str(key), *names])
    if r.returncode:
        raise DomainError("mkcert gagal: " + ((r.stderr or r.stdout) or "")[-200:])
    os.chmod(key, 0o600)


def restart_dnsmasq(runner):
    runner.sudo("mulai ulang dnsmasq", ["/bin/launchctl", "kickstart", "-k", dnslock.service()])
    time.sleep(1.5)


def dnsmasq_back(runner, tlds):
    """After a failed step: dnsmasq answers as it did before. When not locked, restore_files has already put its file back."""
    try:
        if dnslock.locked():
            dnslock.change(runner, tlds=tlds)
        else:
            restart_dnsmasq(runner)
    except Exception:  # noqa: BLE001
        runner.say("  ! dnsmasq tidak bisa dimulai ulang otomatis; jalankan: sudo launchctl kickstart -k " + dnslock.service())


def resolves(tld, ip, probe="x-uji"):
    r = sh(["/usr/bin/dig", "+short", "+time=2", "+tries=1", "@127.0.0.1", f"{probe}.{tld}"])
    got = (r.stdout or "").split()
    return bool(got) and (ip is None or got[0] == ip)


def snapshot(old, new, files, kind="set"):
    ts = time.strftime("%Y%m%d-%H%M%S")
    base = ROOT / "backup"
    d, n = base / f"domain-{ts}-{kind}", 1
    while d.exists():  # dua langkah dalam detik yang sama tidak boleh menimpa cadangan
        n += 1
        d = base / f"domain-{ts}-{kind}-{n}"
    d.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = dict(ts=ts, old=old, new=new, kind=kind, files=[], created=[])
    for i, (label, src) in enumerate(files):
        src = Path(src)
        if src.is_file():
            dst = d / f"{i:03d}-{label}-{src.name}"
            shutil.copy2(src, dst)
            manifest["files"].append(dict(label=label, src=str(src), copy=dst.name))
    atomic_write(d / "manifest.json", json.dumps(manifest, indent=1), 0o600)
    return d, manifest


def restore_files(bdir, manifest):
    """Kembalikan semua berkas dari cadangan yang dibuat di awal langkah ini.
    Berkas tld yang dulu tidak ada (akhiran bawaan) dihapus: tanpa itu akhiran baru tetap berlaku di atas konfigurasi lama."""
    errs = []
    for ent in manifest["files"]:
        try:
            shutil.copy2(bdir / ent["copy"], ent["src"])
        except OSError as e:
            errs.append(f"{ent['src']}: {e.strerror or e}")
    if not any(ent["label"] == "tld" for ent in manifest["files"]):
        tld_file().unlink(missing_ok=True)
    return errs


def latest_backup():
    base = ROOT / "backup"
    dirs = sorted(base.glob("domain-*/manifest.json")) if base.is_dir() else []
    for m in reversed(dirs):
        try:
            if json.loads(m.read_text()).get("kind") == "set":
                return m.parent
        except (OSError, ValueError):
            continue
    return None


def save_manifest(d, manifest):
    atomic_write(d / "manifest.json", json.dumps(manifest, indent=1), 0o600)


def detached_panel_restart(delay=3):
    """Mulai ulang panel SETELAH proses ini selesai (panel yang memanggil kita ikut mati saat restart)."""
    if os.environ.get("MACPANEL_NO_RESTART"):
        return False
    uid = os.getuid()
    subprocess.Popen(
        ["/bin/sh", "-c", f"sleep {int(delay)}; /bin/launchctl kickstart -k gui/{uid}/{PANEL_LABEL}"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return True


def apache_reload():
    """Vhost memuat nama host: tanpa muat ulang, Apache menjawab nama barunya dengan vhost bawaan (403)."""
    if any(p.parent == OPS / "apache/sites" for p in extra_files()):
        apache.graceful()


def moved_origins(old, new):
    """Alamat panel untuk masa transisi: nama baru dan lama berdampingan; alamat tambahan milik Anda (mis. nama Tailscale) tidak berubah."""
    out = [x for o in panel_origins() for x in (host_re(old).sub(lambda m: m.group(1) + new, o), o)]
    return list(dict.fromkeys(out)) or [f"https://panel.{new}", f"https://panel.{old}"]


def set_panel_origins(origins):
    t = PANEL_PLIST.read_text()
    val = ",".join(origins)
    t2, n = re.subn(r"(<string>--origin</string>\s*<string>)([^<]+)(</string>)", lambda m: m.group(1) + val + m.group(3), t, count=1)
    if n != 1:
        raise DomainError("LaunchAgent panel tidak memuat --origin; ubah manual")
    atomic_write(PANEL_PLIST, t2)


def refresh_proxy_bypass():
    """Bila proxy sistem sedang menyala, perbarui daftar bypass agar akhiran baru tidak ikut diproxy."""
    try:
        from labcli import warp

        info = warp.sysproxy_info()
        if not info.get("enabled"):
            return False
        for s in info.get("services", []):
            if s.get("enabled"):
                warp._set_bypass(s["name"], warp.merge_bypass(warp.service_bypass(s["name"])), warp._run)
        return True
    except Exception:  # noqa: BLE001 - the migration must not fail over the bypass list
        return False


def manual_steps(new, ip, inv):
    steps = [dict(code="tailscale_dns", tld=new, ip=ip or "")]
    if inv["env_hits"]:
        steps.append(dict(code="env_urls", n=len(inv["env_hits"])))
    if inv["compose_apps"]:
        steps.append(dict(code="restart_apps", apps=inv["compose_apps"]))
    if inv.get("job_hits"):
        steps.append(dict(code="jobs_urls", jobs=inv["job_hits"]))
    steps.append(dict(code="relogin", host=f"panel.{new}"))
    return steps


# ----------------------------------------------------------------------------- set / finish / rollback


def plan_set(new):
    v = validate(new)
    if not v["ok"]:
        raise DomainError(f"akhiran tidak diterima ({v['code']})")
    new = v["tld"]
    old = current_tld()
    if new == old:
        raise DomainError("akhiran baru sama dengan yang sekarang")
    if transition_old():
        raise DomainError(f"migrasi sebelumnya belum selesai (akhiran lama .{transition_old()} masih berdampingan): jalankan lab domain finish atau rollback")
    return old, new, v


def apply_set(new, runner, confirm_warn=False):
    old, new, v = plan_set(new)
    if v["level"] == "warn" and not confirm_warn:
        raise DomainError(f"akhiran .{new} tidak disarankan ({v['code']}); ulangi dengan --accept-risk bila memang disengaja")
    inv = inventory()
    ok, out = nginx_test()
    if not ok:
        raise DomainError("nginx -t gagal SEBELUM mengubah apa pun; perbaiki dulu:\n" + out)
    for tool in (MKCERT, NGINX):
        if not Path(tool).exists():
            raise DomainError(f"{tool} tidak ada")
    dns = dnsmasq_state(old)
    if not dns["conf"] or not dns["ip"]:
        raise DomainError("dnsmasq.conf tidak terbaca atau tanpa address=/<akhiran>/<ip>")
    files = [("tld", tld_file()), ("dnsmasq", DNSMASQ_CONF), ("plist", PANEL_PLIST)]
    files += [("site", p) for p in site_files()] + [("extra", p) for p in extra_files()] + [("compose", p) for p in compose_files()]
    bdir, manifest = snapshot(old, new, files)
    runner.say(f"  - cadangan: {bdir}")
    made_certs, written, created_resolver = [], [], False
    dnsmasq_changed = False

    def undo():
        runner.say("  ! gagal; memulihkan cadangan")
        for err in restore_files(bdir, manifest):
            runner.say("  ! tidak bisa dipulihkan: " + err)
        old_file().unlink(missing_ok=True)  # plan_set menjamin belum ada sebelum langkah ini
        for p in made_certs:
            for q in p:
                try:
                    Path(q).unlink()
                except OSError:
                    pass
        if dnsmasq_changed:
            dnsmasq_back(runner, (old,))
        if created_resolver:
            try:
                runner.sudo("hapus resolver baru", ["/bin/rm", "-f", str(RESOLVER_DIR / new)], tolerate=True)
            except Exception:  # noqa: BLE001
                pass
        nginx_reload()
        apache_reload()

    try:
        # 1. sertifikat: nama baru + lama, ditulis ke jalur bernama baru (yang lama dibiarkan sampai finish)
        new_texts, warn_certs = {}, []
        sites_now = site_files()
        for p in sites_now + extra_files():
            text = p.read_text(errors="replace")
            nt = rewrite(text, old, new, keep_old=True)
            new_texts[p] = nt
            cp_new = cert_paths(nt)
            cp_old = cert_paths(text)
            if p in sites_now and local_names(text, [old]) and "ssl_certificate" in text and (cp_old is None or cp_new == cp_old):
                warn_certs.append(site_name(p))  # sertifikat di luar folder kita atau bukan bernama host: tidak bisa dibuat ulang otomatis
            if p in sites_now and cp_new and cp_old and cp_new != cp_old:
                names = local_names(nt, [new, old])
                for w in wildcard_names(cp_old[0], old, new):
                    names += [w, "*." + w[2:].rsplit("." + new, 1)[0] + "." + old] if w not in names else []
                names = list(dict.fromkeys(names))
                if names:
                    issue_cert(cp_new[0], cp_new[1], names)
                    made_certs.append((cp_new[0], cp_new[1]))
        runner.say(f"  - sertifikat baru: {len(made_certs)}")
        # 2. dnsmasq: tambahkan akhiran baru berdampingan dengan yang lama
        if dnslock.locked():
            dnsmasq_changed = True
            dnslock.change(runner, tlds=(new, old))
        elif not re.search(rf"^\s*address=/{re.escape(new)}/", conf := DNSMASQ_CONF.read_text(), re.M):
            lines = conf.rstrip("\n").split("\n")
            idx = max(i for i, ln in enumerate(lines) if re.match(rf"^\s*address=/{re.escape(old)}/", ln))
            lines.insert(idx + 1, f"address=/{new}/{dns['ip']}")
            if not dnsmasq_dry_test("\n".join(lines) + "\n"):
                raise DomainError("dnsmasq --test menolak konfigurasi baru")
            atomic_write(DNSMASQ_CONF.resolve() if DNSMASQ_CONF.is_symlink() else DNSMASQ_CONF, "\n".join(lines) + "\n")
            dnsmasq_changed = True
            restart_dnsmasq(runner)
        if not runner.dry and not resolves(new, dns["ip"]):
            raise DomainError(f"dnsmasq tidak menjawab *.{new} setelah dimulai ulang")
        runner.say(f"  - dnsmasq menjawab *.{new}")
        # 3. resolver macOS
        if not (RESOLVER_DIR / new).exists():
            runner.sudo(
                "tulis /etc/resolver",
                ["/bin/sh", "-c", f"mkdir -p {RESOLVER_DIR} && printf 'nameserver 127.0.0.1\\n' > {RESOLVER_DIR / new}"],
            )
            created_resolver = True
        manifest["created_resolver"] = created_resolver
        manifest["created_certs"] = [str(x) for pair in made_certs for x in pair]
        save_manifest(bdir, manifest)
        # 4. nginx / apache / listener publik
        for p, nt in new_texts.items():
            atomic_write(p, nt)
            written.append(p)
        ok, out = nginx_test()
        if not ok:
            raise DomainError("nginx -t menolak konfigurasi baru:\n" + out)
        if not nginx_reload():
            raise DomainError("nginx reload gagal")
        apache_reload()
        runner.say(f"  - nginx: {len(written)} berkas ditulis ulang, reload berhasil")
        # 5. aplikasi Docker (berkas compose): nama baru saja; aplikasi perlu dimulai ulang oleh Anda
        for p in compose_files():
            t = p.read_text(errors="replace")
            nt = rewrite(t, old, new, keep_old=False)
            if nt != t:
                atomic_write(p, nt)
        # 6. status dan panel (terakhir)
        atomic_write(old_file(), old + "\n", 0o644)
        atomic_write(tld_file(), new + "\n", 0o644)
        set_panel_origins(moved_origins(old, new))
        refresh_proxy_bypass()
    except BaseException:  # termasuk Ctrl+C dan SIGTERM
        hold_signals()
        undo()
        raise
    restarted = detached_panel_restart()
    return dict(old=old, new=new, backup=str(bdir), manual=manual_steps(new, dns["ip"], inv), warn_certs=warn_certs, panel_restart=restarted)


def dnsmasq_dry_test(text):
    exe = DNSMASQ_BIN if Path(DNSMASQ_BIN).exists() else shutil.which("dnsmasq")
    if not exe:
        return True  # tidak bisa diuji; dnsmasq di mesin ini memang ada (Homebrew), jadi ini hanya cabang tes
    tmp = ROOT / f".dnsmasq-test-{os.getpid()}.conf"
    try:
        tmp.write_text(text)
        return subprocess.run([exe, "--test", "-C", str(tmp)], capture_output=True, text=True).returncode == 0
    finally:
        tmp.unlink(missing_ok=True)


def apply_finish(runner):
    """Matikan nama lama. Langkah yang bisa dibatalkan dulu (konfigurasi, dnsmasq); sertifikat dibuat ulang paling akhir dan tidak fatal
    (sertifikat lama tetap sah untuk nama baru bila pembuatan ulang gagal)."""
    old = transition_old()
    if not old:
        raise DomainError("tidak ada migrasi yang berjalan")
    new = current_tld()
    files = [("tld", tld_file()), ("tld-old", old_file()), ("dnsmasq", DNSMASQ_CONF), ("plist", PANEL_PLIST)]
    files += [("site", p) for p in site_files()] + [("extra", p) for p in extra_files()]
    bdir, manifest = snapshot(old, new, files, kind="finish")
    runner.say(f"  - cadangan: {bdir}")
    reissue = []
    dnsmasq_changed = False
    try:
        for p in site_files() + extra_files():
            t = p.read_text(errors="replace")
            nt = drop_old(t, old)
            cp = cert_paths(t)
            if p.parent == OPS / "nginx/sites" and cp and local_names(t, [old]) and cp[0].exists():
                keep = [n for n in cert_sans(cp[0]) if n.startswith("*.") and host_re(new).fullmatch(n[2:])]
                reissue.append((cp, list(dict.fromkeys(local_names(nt, [new]) + keep))))
            if nt != t:
                atomic_write(p, nt)
        ok, out = nginx_test()
        if not ok:
            raise DomainError("nginx -t menolak konfigurasi akhir:\n" + out)
        nginx_reload()
        apache_reload()
        set_panel_origins([o for o in panel_origins() if not host_re(old).search(o)] or [f"https://panel.{new}"])  # bisa menolak: sebelum dnsmasq dan /etc/resolver, yang butuh sudo untuk dikembalikan
        if dnslock.locked():
            dnsmasq_changed = True
            dnslock.change(runner, tlds=(new,))
        else:
            conf = DNSMASQ_CONF.read_text()
            nc = "\n".join(ln for ln in conf.split("\n") if not re.match(rf"^\s*address=/{re.escape(old)}/", ln))
            if nc != conf:
                atomic_write(DNSMASQ_CONF.resolve() if DNSMASQ_CONF.is_symlink() else DNSMASQ_CONF, nc)
                dnsmasq_changed = True
                restart_dnsmasq(runner)
        r = resolver_state(old)
        if r["exists"] and not r["managed_by_tailscale"]:
            runner.sudo("hapus resolver lama", ["/bin/rm", "-f", str(RESOLVER_DIR / old)], tolerate=True)
        old_file().unlink(missing_ok=True)
    except BaseException:
        hold_signals()
        for err in restore_files(bdir, manifest):
            runner.say("  ! tidak bisa dipulihkan: " + err)
        if dnsmasq_changed:
            dnsmasq_back(runner, (new, old))
        nginx_reload()
        apache_reload()
        raise
    warn = []
    for (pem, key), names in reissue:
        try:
            if names:
                issue_cert(pem, key, names)
        except DomainError:
            warn.append(pem.name)
    for p in list(CERTS.glob("*.pem")):
        if p.name.endswith(f".{old}.pem") or p.name.endswith(f".{old}-key.pem"):
            p.unlink(missing_ok=True)
    nginx_reload()
    refresh_proxy_bypass()
    return dict(old=old, new=new, backup=str(bdir), warn_certs=warn, panel_restart=detached_panel_restart())


def rollback_plan(bdir, manifest):
    """Isi setiap berkas sesudah migrasi dibatalkan: (berkas -> isi, nama yang suntingannya dipertahankan, sertifikat yang dibuat ulang, sertifikat basi).

    Yang tidak disentuh sejak `set` kembali persis seperti cadangannya. Yang disunting atau dibuat selama transisi mempertahankan isinya; hanya nama
    hostnya yang kembali ke akhiran lama. Yang sudah Anda hapus tidak dihidupkan lagi."""
    old, new = manifest["old"], manifest["new"]
    copies = {ent["src"].removesuffix(".disabled"): bdir / ent["copy"] for ent in manifest["files"]}
    texts, kept, certs, stale = {}, [], [], [Path(q) for q in manifest.get("created_certs", [])]
    for kind, files in (("site", site_files()), ("extra", extra_files()), ("compose", compose_files())):
        for p in files:
            now = p.read_text(errors="replace")
            copy = copies.get(str(p).removesuffix(".disabled"))
            before = copy.read_text(errors="replace") if copy and copy.is_file() else None
            if before is not None and now in (before, rewrite(before, old, new, keep_old=kind != "compose")):
                texts[p] = before
                continue
            back = rewrite(now, new, old, keep_old=False)
            if back == now:
                continue
            texts[p] = back
            kept.append(p.parent.name if kind == "compose" else site_name(p))
            was, cp = cert_paths(now), cert_paths(back)
            if kind == "site" and cp:
                wild = [n for n in cert_sans(cp[0]) if n.startswith("*.")] + (wildcard_names(was[0], new, old) if was else [])
                certs.append((cp, list(dict.fromkeys(local_names(back, [old]) + wild))))
                stale += [q for q in was or () if q not in cp]
    return texts, kept, certs, stale


def apply_rollback(runner, name=None):
    """Batalkan migrasi yang belum diselesaikan. Suntingan yang dibuat selama transisi dipertahankan (lihat rollback_plan); gagal di tengah = keadaan
    transisi kembali seperti sebelum perintah ini, jadi bisa diulang."""
    if not transition_old():
        raise DomainError("tidak ada migrasi yang bisa dibatalkan: akhiran lama sudah dimatikan (finish). Untuk kembali, jalankan lab domain set <akhiran lama>")
    bdir = (ROOT / "backup" / name) if name else latest_backup()
    if not bdir or not (bdir / "manifest.json").exists():
        raise DomainError("tidak ada cadangan migrasi domain")
    manifest = json.loads((bdir / "manifest.json").read_text())
    if manifest.get("kind") != "set":
        raise DomainError("cadangan ini bukan cadangan awal migrasi")
    runner.say(f"  - memulihkan dari {bdir.name}")
    old, new = manifest["old"], manifest["new"]
    first = {ent["label"]: bdir / ent["copy"] for ent in manifest["files"] if ent["label"] in ("tld", "dnsmasq", "plist")}
    texts, kept, certs, stale = rollback_plan(bdir, manifest)
    files = [("tld", tld_file()), ("tld-old", old_file()), ("dnsmasq", DNSMASQ_CONF), ("plist", PANEL_PLIST)]
    files += [("berkas", p) for p in texts] + [("cert", q) for cp, _ in certs for q in cp]
    undo_dir, undo_manifest = snapshot(old, new, files, kind="rollback")
    fresh = [q for cp, _ in certs for q in cp if not q.exists()]
    dns_touched = False
    try:
        for cp, names in certs:
            issue_cert(*cp, names)
        for p, text in texts.items():
            atomic_write(p, text)
        ok, out = nginx_test()
        if not ok:
            raise DomainError("nginx -t gagal setelah memulihkan:\n" + out)
        if "tld" in first:
            shutil.copy2(first["tld"], tld_file())
        else:
            tld_file().unlink(missing_ok=True)  # dulu akhiran bawaan tanpa berkas
        if "plist" in first:
            set_panel_origins(panel_origins(first["plist"]))
        if not dnslock.locked():
            before = first["dnsmasq"].read_text() if "dnsmasq" in first else ""  # missing = it was not in use yet during `set`
            address = re.compile(rf"^[ \t]*address=/{re.escape(new)}/[^\n]*\n?", re.MULTILINE)
            if not address.search(before):
                now = address.sub("", DNSMASQ_CONF.read_text())
                atomic_write(DNSMASQ_CONF.resolve(), before if now.rstrip("\n") == before.rstrip("\n") else now)
        if not nginx_reload():
            raise DomainError("nginx reload gagal")
        apache_reload()
        dns_touched = True
        if dnslock.locked():
            dnslock.change(runner, tlds=(old,))
        else:
            restart_dnsmasq(runner)
        old_file().unlink(missing_ok=True)
    except BaseException:
        hold_signals()
        for err in restore_files(undo_dir, undo_manifest):
            runner.say("  ! tidak bisa dipulihkan: " + err)
        for q in fresh:
            q.unlink(missing_ok=True)
        nginx_reload()
        apache_reload()
        if dns_touched:
            dnsmasq_back(runner, (new, old))
        raise
    for q in stale:
        q.unlink(missing_ok=True)
    if manifest.get("created_resolver"):
        runner.sudo("hapus resolver baru", ["/bin/rm", "-f", str(RESOLVER_DIR / new)], tolerate=True)
    refresh_proxy_bypass()
    return dict(restored=len(texts), kept=kept, tld=current_tld(), panel_restart=detached_panel_restart())


# ----------------------------------------------------------------------------- CLI


def run(a):
    from labcli.firewall import EXIT_BAD_PASSWORD, FirewallError, Runner, check_sudo_password, read_password_stdin

    try:
        if a.act == "status":
            print(json.dumps(inventory(), ensure_ascii=False))
            return 0
        if a.act == "check":
            inv = inventory(a.tld)
            v = inv["check"]
            if v["ok"]:
                try:
                    old, new, _ = plan_set(a.tld)
                    inv["plan"] = dict(old=old, new=new, sites=[dict(name=s["name"], to=[re.sub(rf"\.{re.escape(old)}$", f".{new}", h) for h in s["hosts"]]) for s in inv["sites"]])
                except DomainError as e:
                    inv["plan_error"] = str(e)
            print(json.dumps(inv, ensure_ascii=False))
            return 0
        pw = None
        if getattr(a, "password_stdin", False):
            pw = read_password_stdin()
            if not check_sudo_password(pw):
                print("lab: password sudo salah", file=sys.stderr)
                return EXIT_BAD_PASSWORD
        runner = Runner(dry=getattr(a, "dry_run", False), password=pw)
        try:
            with stoppable():
                if not runner.dry and pw is None and subprocess.run(["sudo", "-v"]).returncode:
                    raise DomainError("sudo gagal; jalankan dari terminal Anda sendiri (password diminta SEKALI di sini)")
                if a.act == "set":
                    if runner.dry:
                        old, new, v = plan_set(a.tld)
                        print(f"RENCANA: .{old} -> .{new} ({v['code']}); {len(site_files())} situs, sertifikat dibuat ulang, dnsmasq dan /etc/resolver diubah (sudo)")
                        return 0
                    r = apply_set(a.tld, runner, confirm_warn=getattr(a, "accept_risk", False))
                elif a.act == "finish":
                    r = apply_finish(runner)
                else:
                    r = apply_rollback(runner, getattr(a, "backup", None))
                print("OK: " + json.dumps(r, ensure_ascii=False))
        finally:
            runner.cleanup()
        return 0
    except (DomainError, dnslock.LockError, FirewallError) as e:
        print("lab:", e, file=sys.stderr)
        return 1
