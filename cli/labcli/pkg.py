"""macpanel pkg: remove one Homebrew package (a CLI tool or a Mac app) safely, and clean up orphaned libraries.

Principles:
- Without --yes only a plan (what is removed, how much space comes back, which libraries become orphans, the Brewfile lines).
- Eligibility is always computed again from Homebrew at that moment (not from the inventory cache or from the panel).
- Only CLI tools (kind tool) and Mac apps (cask) that were installed on request, are not used by another package, are not pinned, have no running service, and
  are not used by MacPanel (protected_formulas).
- `brew uninstall` WITHOUT --force and WITHOUT --zap (the data and preferences of an app stay); a pin is refused, not released.
- HOMEBREW_NO_AUTOREMOVE=1 during the uninstall: orphaned libraries are not silently removed along with it; `macpanel pkg autoremove` cleans them up, with a preview
  of its own, and refuses when a package that MacPanel uses is among them.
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
# Full name from a third-party tap: owner/tap/name.
FULL_RE = re.compile(r"^(?:[a-z0-9][a-z0-9_.-]{0,38}/[a-z0-9][a-z0-9_.-]{0,38}/)?[a-z0-9][a-z0-9@._+-]{0,59}\Z")

LABCLI = Path(__file__).resolve().parent
REPO = LABCLI.parents[1]

# ---- protected list (used by MacPanel), computed from the code

REF_RE = re.compile(r"/opt/homebrew/(?:bin|opt)/([A-Za-z0-9@._+-]+)")
OPT_FSTR_RE = re.compile(r"\{(?:\w+\.)?BREW_OPT\}/([a-z0-9][a-z0-9@._+-]*)")
# Binaries that are looked up through PATH (e.g. shutil.which("macmon")) also count as called by the code.
WHICH_RE = re.compile(r"""which\(\s*["']([a-z0-9][a-z0-9@._+-]*)["']""")
# Tools that are protected only when the code really calls them as argv (e.g. ["gh", ...]).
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
    """Names that the code refers to: /opt/homebrew/(bin|opt)/<name>, f"{BREW_OPT}/<name>", and argv ["gh", ...].
    Returns (bin_or_opt: set, argv: set). Test files are skipped."""
    if dirs is None:
        dirs = [LABCLI, REPO / "internal", REPO / "cmd"]
    refs, argv = set(), set()
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*")):
            # pkg.py itself contains the list of patterns (ARGV_TOOLS); scanning it would make every pattern look "used".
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
    """The package that owns a file in the Homebrew prefix, through its symlink target: Cellar/<f>/... or Caskroom/<c>/...; None otherwise."""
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
    """{formula: catalog id} for the Homebrew services on the Apps page (including the Docker packages)."""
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
    """The packages that come with MacPanel (the ones `macpanel uninstall` removes), e.g. macmon for the Machine health card."""
    from labcli import uninstall

    return set(uninstall.FORMULAS) | set(uninstall.DOCKER_FORMULAS)


def git_helper_bins(text=None):
    """Names of the Homebrew binaries that the global git configuration uses as helpers (credential.*helper, core.sshCommand, gpg.program). A real example:
    credential.https://github.com.helper = '!/opt/homebrew/bin/gh auth git-credential'; removing gh makes git push/pull over HTTPS to GitHub fail.
    text = the output of `git config --get-regexp` (for tests)."""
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
    """{package name: reason} for all packages that MacPanel uses. The only source of the protected list.

    Reasons (codes for the UI): catalog (a service on the Apps page), database, runtime (php*, mise), core (nginx, DNS, certificates, Tailscale), docker,
    tunnel (cloudflared), deploy (git, gh when the code calls it), tools (uv), ext (build requirements of the PHP extensions), bundle (packages that come
    with MacPanel according to `macpanel uninstall`), code (the MacPanel code refers to it through /opt/homebrew/bin|opt/<name>; the owner of a bin symlink
    counts too, e.g. warp-cli -> cask).
    names = the installed packages: the patterns for databases (mysql*, mariadb*, postgresql*) and php* apply to all of them."""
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


# ---- facts about what is installed, and eligibility


def services_started(text):
    """Formulas with a running brew service (status started/scheduled) from `brew services list`."""
    out = set()
    for ln in (text or "").splitlines()[1:]:
        p = ln.split()
        if len(p) > 1 and p[1] in ("started", "scheduled"):
            out.add(p[0])
    return out


def services_names(text):
    return {ln.split()[0] for ln in (text or "").splitlines()[1:] if ln.split()}


def facts(info, leaves, svc_names, started, pins):
    """{(name, cask): facts} for all installed packages from `brew info --json=v2 --installed`."""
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
    """Reason why a package must NOT be removed from the panel/CLI; "" when it may be. f = one entry of facts() or None (not installed).

    The order is deliberate: the lock reason that means the most to the user comes first."""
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
    """argv of brew uninstall. NEVER --force (it ignores dependents/pins) or --zap (it deletes user data)."""
    if not NAME_RE.match(name or ""):
        raise ValueError("nama paket tidak valid")
    return [BREW, "uninstall", "--cask" if cask else "--formula", name]


# ---- Brewfile


def brewfile_path():
    return OPS / "Brewfile"


def brewfile_matches(text, name, cask):
    """Indexes of the Brewfile lines that record exactly this package: `brew "x"`, `brew "owner/tap/x"`, `cask "x"` (options or a comment may follow). Names
    that only look similar (x-extra, xx) and comments do not match."""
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
    """Remove the lines that match exactly. Puts a backup Brewfile.bak-<time> next to the file, writes atomically (temporary file + rename), and keeps the file
    permissions. Returns (removed_lines, backup_path); without a match: ([], None) and the file is not touched."""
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
    """Formula names from the '==> Would autoremove N unneeded formula(e):' section (or 'Autoremoving ...') of the brew output.
    One name per line, possibly with a tap prefix (owner/tap/name). Other lines (Would uninstall, file lists) are ignored."""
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


# ---- reading from Homebrew (shared by plan/remove/autoremove/inventory)


def unreadable(r):
    die(f"Homebrew tidak terbaca, jadi tidak ada yang dihapus: {((r.stderr or r.stdout or '').strip().splitlines() or ['tanpa pesan'])[-1][:200]}")


def brew_read(*args):
    """Output of one Homebrew read command. Failure = stop: its empty output would be read as "no running services" or "no unused libraries"."""
    r = sh([BREW, *args])
    if r.returncode:
        unreadable(r)
    return r.stdout or ""


def read_state():
    r = sh([BREW, "info", "--json=v2", "--installed"])
    info = uc.json_from(r.stdout)
    if "formulae" not in info:  # one broken formula can make the exit code nonzero although the list is complete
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
    """The plan to remove one package (read-only)."""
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
    "lib": "pustaka; bersihkan lewat macpanel pkg autoremove",
    "pinned": "di-pin (lepas pin dulu dengan sadar: macpanel update pin <nama> --off)",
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
            f"  pustaka yang jadi yatim ({len(res['orphans'])}, tidak ikut dihapus; bersihkan dengan macpanel pkg autoremove): "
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
                print(f"Jalankan: macpanel pkg remove {name}{' --cask' if cask else ''} --yes")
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
        print(f"Pustaka yatim yang tersisa: {', '.join(o['name'] for o in res['orphans'])}. Bersihkan: macpanel pkg autoremove")
    return rc


def plan_autoremove(state=None, protected=None):
    """Preview of brew autoremove (read-only): names, estimated size, the protected packages among them, and the installed packages that use one of them (for
    the linkage check afterwards; usually empty)."""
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
            print(f"Jalankan: macpanel pkg autoremove --yes --expect {res['expect']}")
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
    """Add removable, block, protected_reason, and app_id (the id in the Apps catalog) to the inventory rows."""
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
