"""lab pkg: hapus satu paket Homebrew (alat CLI atau aplikasi Mac) dengan aman, dan bersihkan pustaka yatim.

Prinsip:
- Tanpa --yes hanya rencana (apa yang dihapus, ukuran yang kembali, pustaka yang jadi yatim, baris Brewfile).
- Kelayakan selalu dihitung ulang dari Homebrew saat itu juga (bukan dari cache inventaris atau dari panel).
- Hanya alat CLI (kind tool) dan aplikasi Mac (cask) yang dipasang sendiri, tidak dipakai paket lain, tidak di-pin,
  tidak punya layanan berjalan, dan tidak dipakai MacPanel (protected_formulas).
- `brew uninstall` TANPA --force dan TANPA --zap (data dan preferensi aplikasi tetap ada); pin ditolak, tidak dilepas.
- HOMEBREW_NO_AUTOREMOVE=1 saat uninstall: pustaka yatim tidak ikut terhapus diam-diam; dibersihkan lewat
  `lab pkg autoremove` yang punya pratinjau sendiri dan menolak bila ada paket yang dipakai MacPanel.
"""

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from labcli import pkglock
from labcli import updatecheck as uc
from labcli.core import BREW, ENV, OPS, die, du_kb, sh, stream

PREFIX = "/opt/homebrew"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]{0,59}\Z")
# Nama lengkap dari tap pihak ketiga: pemilik/tap/nama.
FULL_RE = re.compile(r"^(?:[a-z0-9][a-z0-9_.-]{0,38}/[a-z0-9][a-z0-9_.-]{0,38}/)?[a-z0-9][a-z0-9@._+-]{0,59}\Z")

LABCLI = Path(__file__).resolve().parent
REPO = LABCLI.parents[1]

# ---- daftar terlindungi (dipakai MacPanel), dihitung dari kode

REF_RE = re.compile(r"/opt/homebrew/(?:bin|opt)/([A-Za-z0-9@._+-]+)")
OPT_FSTR_RE = re.compile(r"\{(?:\w+\.)?BREW_OPT\}/([a-z0-9][a-z0-9@._+-]*)")
# Biner yang dicari lewat PATH (mis. shutil.which("macmon")) juga dianggap dipanggil kode.
WHICH_RE = re.compile(r"""which\(\s*["']([a-z0-9][a-z0-9@._+-]*)["']""")
# Alat yang hanya terlindungi bila kode benar-benar memanggilnya sebagai argv (mis. ["gh", ...]).
ARGV_TOOLS = ("gh",)
DB_RE = re.compile(r"^(mysql|mariadb|postgresql)(@[\d.]+)?\Z")
PHP_RE = re.compile(r"^php(@\d+\.\d+)?\Z")
STATIC = {
    "mise": "runtime",
    "uv": "tools",
    "git": "deploy",
    "nginx": "core",
    "dnsmasq": "core",
    "dnscrypt-proxy": "core",
    "mkcert": "core",
    "tailscale": "core",
    "colima": "docker",
    "docker": "docker",
    "docker-compose": "docker",
    "docker-buildx": "docker",
    "lima": "docker",
    "cloudflared": "tunnel",
}
REASONS = ("catalog", "database", "runtime", "core", "docker", "tunnel", "deploy", "tools", "ext", "bundle", "code", "git")
GIT_BIN_RE = re.compile(r"(?:/opt/homebrew/(?:bin|opt)/)([a-z0-9][a-z0-9@._+-]{0,59})")


def _clean(n):
    n = (n or "").rstrip("@._+-")
    return n if NAME_RE.match(n) else ""


def scan_refs(dirs=None):
    """Nama yang dirujuk kode: /opt/homebrew/(bin|opt)/<nama>, f"{BREW_OPT}/<nama>", dan argv ["gh", ...].
    Mengembalikan (bin_atau_opt: set, argv: set). Berkas tes dilewati."""
    if dirs is None:
        dirs = [LABCLI, REPO / "internal", REPO / "cmd"]
    refs, argv = set(), set()
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*")):
            # pkg.py sendiri berisi daftar pola (ARGV_TOOLS); memindainya membuat semua pola tampak "dipakai".
            if f.suffix not in (".py", ".go") or f.name.endswith("_test.go") or f.name.startswith("test_") or "tests" in f.parts or f.resolve() == Path(__file__).resolve():
                continue
            try:
                s = f.read_text(errors="replace")
            except OSError:
                continue
            refs |= {c for c in (_clean(m) for m in REF_RE.findall(s)) if c}
            refs |= {c for c in (_clean(m) for m in OPT_FSTR_RE.findall(s)) if c}
            refs |= {c for c in (_clean(m) for m in WHICH_RE.findall(s)) if c}
            for t in ARGV_TOOLS:
                if re.search(r"""[\[(,]\s*["']""" + re.escape(t) + r"""["']\s*[,\])]""", s):
                    argv.add(t)
    refs.discard("brew")
    return refs, argv


def owner_of(path, prefix=PREFIX):
    """Paket pemilik sebuah berkas di prefix Homebrew lewat tujuan symlink: Cellar/<f>/... atau Caskroom/<c>/...; None bila bukan."""
    try:
        real = os.path.realpath(path)
    except OSError:
        return None
    for root in ("Cellar", "Caskroom"):
        base = os.path.join(os.path.realpath(prefix), root) + os.sep
        if real.startswith(base):
            n = real[len(base) :].split(os.sep, 1)[0]
            return n if NAME_RE.match(n) else None
    return None


def catalog_names():
    """{formula: id katalog} untuk layanan Homebrew di halaman Aplikasi (termasuk paket Docker)."""
    from labcli import services as svc

    out = {c["name"]: c["id"] for c in svc.CATALOG if c["kind"] == "brew"}
    for n in svc.DK_BREW:
        out.setdefault(n, "docker")
    return out


def ext_brew():
    from labcli import ext

    out = set()
    for e in ext.EXTS.values():
        bs = e.get("brew")
        out |= {b for b in bs if isinstance(b, str)} if isinstance(bs, list) else set()
    return out


def bundle_formulas():
    """Paket bawaan MacPanel (yang dilepas `lab uninstall`), mis. macmon untuk kartu Kesehatan mesin."""
    from labcli import uninstall

    return set(uninstall.FORMULAS) | set(uninstall.DOCKER_FORMULAS)


def git_helper_bins(text=None):
    """Nama binari Homebrew yang dipakai konfigurasi git global sebagai helper (credential.*helper, core.sshCommand,
    gpg.program). Contoh nyata: credential.https://github.com.helper = '!/opt/homebrew/bin/gh auth git-credential';
    menghapus gh membuat git push/pull HTTPS ke GitHub gagal. text = keluaran `git config --get-regexp` (untuk tes)."""
    if text is None:
        try:
            r = subprocess.run(
                ["/usr/bin/git", "config", "--global", "--get-regexp", r"^(credential\..*helper|core\.sshcommand|gpg\.program)$"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            text = r.stdout
        except (OSError, subprocess.SubprocessError):
            text = ""
    return {m.group(1) for m in GIT_BIN_RE.finditer(text or "")}


def protected_formulas(dirs=None, prefix=PREFIX, catalog=None, exts=None, names=(), bundle=None, git_bins=None):
    """{nama paket: alasan} untuk semua paket yang dipakai MacPanel. Satu-satunya sumber daftar terlindungi.

    Alasan (kode untuk UI): catalog (layanan di halaman Aplikasi), database, runtime (php*, mise), core (nginx, DNS, sertifikat,
    Tailscale), docker, tunnel (cloudflared), deploy (git, gh bila dipanggil kode), tools (uv), ext (bahan build ekstensi PHP),
    bundle (paket bawaan MacPanel menurut `lab uninstall`),
    code (dirujuk kode MacPanel lewat /opt/homebrew/bin|opt/<nama>; pemilik symlink bin juga ikut, mis. warp-cli -> cask).
    names = paket terpasang: pola database (mysql*, mariadb*, postgresql*) dan php* berlaku untuk semuanya."""
    catalog = catalog_names() if catalog is None else catalog
    exts = ext_brew() if exts is None else exts
    bundle = bundle_formulas() if bundle is None else bundle
    refs, argv = scan_refs(dirs)
    out = {}

    def add(n, why):
        if n and NAME_RE.match(n) and n not in out:
            out[n] = why

    for n in catalog:
        add(n, "catalog")
    for n in refs | set(STATIC) | set(catalog) | exts | set(bundle) | set(names):
        if DB_RE.match(n):
            add(n, "database")
        elif PHP_RE.match(n):
            add(n, "runtime")
    for n, why in STATIC.items():
        add(n, why)
    for t in argv:
        add(t, "deploy")
    for n in sorted(exts):
        add(n, "ext")
    for n in sorted(bundle):
        add(n, "bundle")
    for n in sorted(git_helper_bins() if git_bins is None else git_bins):
        add(n, "git")
        own = owner_of(os.path.join(prefix, "bin", n), prefix)
        if own:
            add(own, "git")
    for n in sorted(refs):
        add(n, "code")
        for sub in ("bin", "opt"):
            own = owner_of(os.path.join(prefix, sub, n), prefix)
            if own:
                add(own, out.get(n, "code"))
    return out


# ---- fakta terpasang dan kelayakan


def services_started(text):
    """Formula dengan layanan brew yang berjalan (status started/scheduled) dari `brew services list`."""
    out = set()
    for ln in (text or "").splitlines()[1:]:
        p = ln.split()
        if len(p) > 1 and p[1] in ("started", "scheduled"):
            out.add(p[0])
    return out


def services_names(text):
    return {ln.split()[0] for ln in (text or "").splitlines()[1:] if ln.split()}


def facts(info, leaves, svc_names, started, pins):
    """{(nama, cask): fakta} untuk semua paket terpasang dari `brew info --json=v2 --installed`."""
    g = uc.brew_graph(info)
    pins = set(pins) | g["pinned"]
    out = {}
    for f in (info or {}).get("formulae", []) or []:
        n = f.get("name")
        if not n:
            continue
        k = uc.classify_brew(n, svc_names, leaves)
        out[(n, False)] = dict(
            name=n,
            cask=False,
            kind=k,
            version=g["version"].get(n, ""),
            on_request=g["on_request"].get(n, False),
            pinned=n in pins,
            used_by=sorted(g["used_by_all"].get(n, set()) | g["used_by"].get(n, set())),
            running=n in started,
            deps=sorted(g["deps_all"].get(n, ())),
        )
    for c in (info or {}).get("casks", []) or []:
        n = c.get("token")
        if not n:
            continue
        apps = []
        for a in c.get("artifacts") or []:
            if isinstance(a, dict) and "app" in a:
                tgt = a.get("target")
                names = a["app"] if isinstance(a["app"], list) else [a["app"]]
                apps += [tgt] if isinstance(tgt, str) else [f"/Applications/{x}" for x in names if isinstance(x, str)]
        out[(n, True)] = dict(name=n, cask=True, kind="app", version=str(c.get("installed") or ""), on_request=True, pinned=bool(c.get("pinned")), used_by=[], running=False, deps=[], apps=apps)
    return out


def block_reason(f, protected):
    """Alasan paket TIDAK boleh dihapus dari panel/CLI; "" bila boleh. f = satu entri facts() atau None (tidak terpasang).

    Urutan sengaja: alasan terkunci yang paling bermakna bagi pengguna lebih dulu."""
    if not f:
        return "missing"
    if f["name"] in protected:
        return "protected"
    if not f["cask"]:
        if f["kind"] == "runtime":
            return "runtime"
        if f["kind"] == "service":
            return "service"
        if f["kind"] != "tool":
            return "lib"
    if f["pinned"]:
        return "pinned"
    if f["used_by"]:
        return "used"
    if not f["on_request"]:
        return "auto"
    if f["running"]:
        return "running"
    return ""


def uninstall_argv(name, cask):
    """argv brew uninstall. TIDAK PERNAH --force (mengabaikan dependent/pin) atau --zap (menghapus data pengguna)."""
    if not NAME_RE.match(name or ""):
        raise ValueError("nama paket tidak valid")
    return [BREW, "uninstall", "--cask" if cask else "--formula", name]


# ---- Brewfile


def brewfile_path():
    return OPS / "Brewfile"


def brewfile_matches(text, name, cask):
    """Indeks baris Brewfile yang mencatat paket ini persis: `brew "x"`, `brew "pemilik/tap/x"`, `cask "x"` (boleh diikuti opsi
    atau komentar). Nama lain yang hanya mirip (x-extra, xx) dan komentar tidak cocok."""
    kw = "cask" if cask else "brew"
    rx = re.compile(r"""^\s*""" + kw + r"""\s+(["'])(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/)?""" + re.escape(name) + r"""\1\s*(?:[,#].*)?$""")
    return [i for i, ln in enumerate((text or "").splitlines()) if rx.match(ln)]


def brewfile_lines(name, cask, path=None):
    p = Path(path or brewfile_path())
    try:
        text = p.read_text()
    except OSError:
        return []
    lines = text.splitlines()
    return [lines[i].strip() for i in brewfile_matches(text, name, cask)]


def brewfile_remove(name, cask, path=None, now=None):
    """Hapus baris yang cocok persis. Cadangan Brewfile.bak-<waktu> di sebelahnya, tulis atomik (berkas sementara + rename),
    izin berkas dipertahankan. Mengembalikan (baris_dihapus, jalur_cadangan); tanpa kecocokan: ([], None) dan berkas tidak disentuh."""
    p = Path(path or brewfile_path())
    try:
        text = p.read_text()
    except OSError:
        return [], None
    idx = set(brewfile_matches(text, name, cask))
    if not idx:
        return [], None
    lines = text.splitlines(keepends=True)
    gone = [lines[i].strip() for i in sorted(idx)]
    keep = "".join(ln for i, ln in enumerate(lines) if i not in idx)
    stamp = (now or datetime.datetime.now()).strftime("%Y%m%d-%H%M%S")
    bak = p.with_name(f"{p.name}.bak-{stamp}")
    shutil.copy2(p, bak)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=f".{p.name}.")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(keep)
        os.chmod(tmp, p.stat().st_mode & 0o777)
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return gone, bak


# ---- autoremove


def parse_autoremove(text):
    """Nama formula dari bagian '==> Would autoremove N unneeded formula(e):' (atau 'Autoremoving ...') keluaran brew.
    Satu nama per baris, bisa berawalan tap (pemilik/tap/nama). Baris lain (Would uninstall, daftar berkas) diabaikan."""
    out, on = [], False
    for raw in (text or "").splitlines():
        ln = uc.ANSI.sub("", raw).strip()
        if re.match(r"^==> (Would autoremove|Autoremoving) \d+ unneeded formula", ln):
            on = True
            continue
        if not ln or ln.startswith("==>") or ln.startswith("Warning:") or ln.startswith("Error:"):
            on = False if ln.startswith("==>") or not ln else on
            continue
        if on and FULL_RE.match(ln) and ln not in out:
            out.append(ln)
    return out


short = uc.short


def plan_hash(names):
    return hashlib.sha256("\n".join(sorted(names)).encode()).hexdigest()[:12]


# ---- pembacaan Homebrew (dipakai bersama oleh plan/remove/autoremove/inventory)


def unreadable(r):
    die(f"Homebrew tidak terbaca, jadi tidak ada yang dihapus: {((r.stderr or r.stdout or '').strip().splitlines() or ['tanpa pesan'])[-1][:200]}")


def brew_read(*args):
    """Keluaran satu perintah baca Homebrew. Gagal = berhenti: keluaran kosongnya akan terbaca sebagai "tidak ada layanan berjalan" atau "tidak ada
    pustaka yang tidak terpakai"."""
    r = sh([BREW, *args])
    if r.returncode:
        unreadable(r)
    return r.stdout or ""


def read_state():
    r = sh([BREW, "info", "--json=v2", "--installed"])
    info = uc.json_from(r.stdout)
    if "formulae" not in info:  # satu formula rusak bisa membuat kodenya bukan nol walau daftarnya utuh
        unreadable(r)
    leaves = uc.short_names(brew_read("leaves"))
    sl = brew_read("services", "list")
    pins = uc.short_names(brew_read("list", "--pinned"))
    return info, facts(info, leaves, services_names(sl), services_started(sl), pins)


def keg_kb(name):
    return du_kb(Path(PREFIX) / "Cellar" / short(name)) if NAME_RE.match(short(name)) else None


def app_kb(f):
    total = du_kb(Path(PREFIX) / "Caskroom" / f["name"]) or 0
    for a in f.get("apps", []):
        if (a.startswith("/Applications/") or a.startswith(str(Path.home() / "Applications") + "/")) and ".." not in a and os.path.exists(a):
            total += du_kb(a) or 0
    return total


def plan_remove(name, cask, state=None, protected=None):
    """Rencana hapus satu paket (hanya baca)."""
    _info, fx = state or read_state()
    protected = protected_formulas(names=[k[0] for k in fx]) if protected is None else protected
    f = fx.get((name, cask))
    other = fx.get((name, not cask))
    block = block_reason(f, protected)
    res = dict(
        name=name,
        cask=cask,
        kind=(f or {}).get("kind", ""),
        version=(f or {}).get("version", ""),
        eligible=block == "",
        block=block,
        protected_reason=protected.get(name, ""),
        used_by=(f or {}).get("used_by", [])[:20],
        size_kb=0,
        orphans=[],
        brewfile=brewfile_lines(name, cask),
        keeps_data=cask,
        command=" ".join(["brew", *uninstall_argv(name, cask)[1:]]),
        other_kind=bool(other) and not f,
    )
    if f:
        res["size_kb"] = (app_kb(f) if cask else keg_kb(name)) or 0
    if f and block == "":
        r = sh(uninstall_argv(name, cask)[:2] + ["--dry-run", *uninstall_argv(name, cask)[2:]], env={k: v for k, v in ENV.items() if k != "HOMEBREW_NO_AUTOREMOVE"})
        res["orphans"] = [dict(name=o, size_kb=keg_kb(o) or 0) for o in parse_autoremove((r.stdout or "") + "\n" + (r.stderr or "")) if short(o) != name][:50]
    return res


def human_kb(kb):
    kb = kb or 0
    for unit in ("KB", "MB", "GB"):
        if kb < 1024 or unit == "GB":
            return f"{kb:.0f} {unit}" if unit == "KB" else f"{kb:.1f} {unit}"
        kb /= 1024
    return ""


BLOCK_TEXT = {
    "missing": "tidak terpasang",
    "protected": "dipakai MacPanel",
    "runtime": "runtime; kelola di halaman Runtime/PHP",
    "service": "layanan; kelola di halaman Aplikasi",
    "lib": "pustaka; bersihkan lewat lab pkg autoremove",
    "pinned": "di-pin (lepas pin dulu dengan sadar: lab update pin <nama> --off)",
    "used": "masih dipakai paket lain",
    "auto": "dipasang otomatis sebagai dependensi",
    "running": "layanannya sedang berjalan",
}
PROTECT_TEXT = {
    "catalog": "layanan di halaman Aplikasi",
    "database": "mesin database",
    "runtime": "runtime PHP/mise",
    "core": "fitur inti (web, DNS, sertifikat, Tailscale)",
    "docker": "halaman Docker",
    "tunnel": "tunnel publik",
    "deploy": "alur deploy",
    "tools": "alat CLI MacPanel",
    "ext": "build ekstensi PHP",
    "bundle": "paket bawaan MacPanel",
    "code": "dipanggil kode MacPanel",
    "git": "helper git global",
}


def why(res):
    t = BLOCK_TEXT.get(res["block"], res["block"])
    if res["block"] == "protected":
        t += f" ({PROTECT_TEXT.get(res['protected_reason'], res['protected_reason'])})"
    if res["block"] == "used" and res.get("used_by"):
        t += ": " + ", ".join(res["used_by"][:5])
    if res["block"] == "missing" and res.get("other_kind"):
        t += "; " + ("ini formula, hapus tanpa --cask" if res["cask"] else "ini aplikasi Mac (cask), tambahkan --cask")
    return t


def print_plan(res):
    label = "aplikasi Mac (cask)" if res["cask"] else {"tool": "alat CLI", "lib": "pustaka", "runtime": "runtime", "service": "layanan"}.get(res["kind"], "formula")
    print(f"Rencana hapus {res['name']} {res['version']} ({label}):")
    if not res["eligible"]:
        print(f"  DITOLAK: {why(res)}")
        return
    print(f"  perintah: {res['command']}  (tanpa --force{', tanpa --zap' if res['cask'] else ''})")
    print(f"  ruang kembali: ~{human_kb(res['size_kb'])}")
    if res["cask"]:
        print("  data dan preferensi aplikasi TIDAK dihapus")
    if res["orphans"]:
        print(
            f"  pustaka yang jadi yatim ({len(res['orphans'])}, tidak ikut dihapus; bersihkan dengan lab pkg autoremove): "
            + ", ".join(f"{o['name']} ~{human_kb(o['size_kb'])}" for o in res["orphans"])
        )
    else:
        print("  pustaka yang jadi yatim: tidak ada")
    if res["brewfile"]:
        print(f"  Brewfile: baris dihapus setelah uninstall berhasil (cadangan .bak-<waktu>): {' | '.join(res['brewfile'])}")
    else:
        print("  Brewfile: tidak tercatat")


def installed(name, cask):
    r = sh([BREW, "list", "--cask" if cask else "--formula", "--versions", name])
    return r.returncode == 0 and bool((r.stdout or "").strip())


def remove(a):
    name, cask = a.name, bool(getattr(a, "cask", False))
    if not NAME_RE.match(name or ""):
        die("nama paket tidak valid (huruf kecil, angka, @ . _ + -; maks 60)")
    res = plan_remove(name, cask)
    if getattr(a, "dry_run", False) or not getattr(a, "yes", False):
        if getattr(a, "json", False):
            print(json.dumps(res))
        else:
            print_plan(res)
            if res["eligible"]:
                print(f"Jalankan: lab pkg remove {name}{' --cask' if cask else ''} --yes")
        return 0
    if not res["eligible"]:
        die(f"{name} tidak dihapus: {why(res)}")
    print_plan(res)
    with pkglock.hold(f"pkg remove {name}"):
        rc = stream(uninstall_argv(name, cask), env=dict(ENV, HOMEBREW_NO_AUTOREMOVE="1"))
    if installed(name, cask):
        die(f"brew uninstall gagal (kode {rc}); {name} masih terpasang, Brewfile tidak diubah")
    print(f"OK: {name} dihapus (~{human_kb(res['size_kb'])} kembali)")
    rc = 0
    try:
        gone, bak = brewfile_remove(name, cask)
        if gone:
            print(f"Brewfile: {len(gone)} baris dihapus ({' | '.join(gone)}); cadangan {bak.name}")
    except OSError as e:
        print(f"Brewfile tidak bisa diubah ({e.strerror}); hapus sendiri baris {name} di {brewfile_path()} supaya tidak terpasang lagi")
        rc = 3
    if res["orphans"]:
        print(f"Pustaka yatim yang tersisa: {', '.join(o['name'] for o in res['orphans'])}. Bersihkan: lab pkg autoremove")
    return rc


def plan_autoremove(state=None, protected=None):
    """Pratinjau brew autoremove (hanya baca): nama, perkiraan ukuran, paket terlindungi di dalamnya, dan paket terpasang yang
    memakai salah satunya (untuk cek linkage sesudahnya; biasanya kosong)."""
    _info, fx = state or read_state()
    protected = protected_formulas(names=[k[0] for k in fx]) if protected is None else protected
    r = sh([BREW, "autoremove", "--dry-run"])
    if r.returncode:
        unreadable(r)
    names = parse_autoremove((r.stdout or "") + "\n" + (r.stderr or ""))
    items = [dict(name=n, size_kb=keg_kb(n) or 0, protected_reason=protected.get(short(n), ""), brewfile=bool(brewfile_lines(short(n), False))) for n in names]
    gone = {short(n) for n in names}
    affected = sorted({u for n in gone for u in (fx.get((n, False)) or {}).get("used_by", [])} - gone)
    return dict(
        items=items,
        total_kb=sum(i["size_kb"] for i in items),
        blocked=[i["name"] for i in items if i["protected_reason"]],
        affected=affected,
        expect=plan_hash(names),
        ok=True,
    )


def autoremove(a):
    res = plan_autoremove()
    if getattr(a, "dry_run", False) or not getattr(a, "yes", False):
        if getattr(a, "json", False):
            print(json.dumps(res))
            return 0
        if not res["items"]:
            print("Tidak ada pustaka yang tidak terpakai.")
            return 0
        print(f"Pustaka tak terpakai ({len(res['items'])}, ~{human_kb(res['total_kb'])}):")
        for i in res["items"]:
            print(f"  {i['name']:32} ~{human_kb(i['size_kb'])}" + (f"  TERLINDUNGI ({PROTECT_TEXT.get(i['protected_reason'])})" if i["protected_reason"] else ""))
        if res["blocked"]:
            print("Tidak bisa dijalankan: ada paket yang dipakai MacPanel. Tandai sebagai dipasang sendiri dulu: " + "; ".join(f"brew tab --installed-on-request {short(b)}" for b in res["blocked"]))
        else:
            print(f"Jalankan: lab pkg autoremove --yes --expect {res['expect']}")
        return 0
    exp = getattr(a, "expect", None)
    if exp is not None and not re.fullmatch(r"[0-9a-f]{12}", exp):
        die("--expect tidak valid")
    if not res["items"]:
        print("Tidak ada pustaka yang tidak terpakai.")
        return 0
    if exp is not None and exp != res["expect"]:
        die("daftar pustaka berubah sejak pratinjau; buka pratinjau lagi")
    if res["blocked"]:
        die("autoremove ditolak: akan menghapus paket yang dipakai MacPanel: " + ", ".join(res["blocked"]))
    print(f"Menghapus {len(res['items'])} pustaka tak terpakai (~{human_kb(res['total_kb'])}): " + ", ".join(i["name"] for i in res["items"]))
    with pkglock.hold("pkg autoremove"):
        rc = stream([BREW, "autoremove"])
    left = [i["name"] for i in res["items"] if installed(short(i["name"]), False)]
    if res["affected"]:
        names = [n for n in res["affected"] if NAME_RE.match(n)]
        broken = uc.broken_from_linkage_test(sh([BREW, "linkage", "--test", *names]).stdout) if names else set()
        print(f"Linkage {len(names)} paket yang memakainya: " + ("semua sehat" if not broken else f"RUSAK {', '.join(sorted(broken))} (perbaiki: brew reinstall <nama>)"))
        if broken:
            return 3
    else:
        print("Linkage: tidak ada paket terpasang yang memakai pustaka yang dihapus; tidak perlu dicek.")
    if left:
        print(f"Masih terpasang (kode brew {rc}): {', '.join(left)}")
        return 3 if len(left) < len(res["items"]) else 1
    print(f"OK: {len(res['items'])} pustaka dihapus (~{human_kb(res['total_kb'])} kembali)")
    return 0


def annotate(items, info, protected=None, started=None, svc_names=None, leaves=None, pins=None):
    """Tambahkan removable, block, protected_reason, dan app_id (id katalog Aplikasi) ke baris inventaris."""
    fx = facts(info, set(leaves or ()), set(svc_names or ()), set(started or ()), set(pins or ()))
    protected = protected_formulas(names=[k[0] for k in fx]) if protected is None else protected
    cat = catalog_names()
    for r in items:
        f = fx.get((r["name"], bool(r.get("cask"))))
        b = block_reason(f, protected)
        r["removable"] = b == ""
        r["block"] = b
        r["protected_reason"] = protected.get(r["name"], "")
        r["app_id"] = "" if r.get("cask") else cat.get(r["name"], "")
    return items


def pkg_cmd(a):
    return remove(a) if a.act == "remove" else autoremove(a)
