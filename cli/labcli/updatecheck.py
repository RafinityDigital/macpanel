"""Klasifikasi dan deteksi pembaruan untuk `lab update check --json`.

Satu daftar datar dengan `kind`, supaya panel bisa memisahkannya menjadi tab:
  runtime : PHP, Python/Node/Go dari Homebrew, dan alat mise (node, go, python, pnpm)
  service : layanan yang dijalankan Homebrew (nginx, PostgreSQL, MySQL, Redis, Apache, cloudflared, dnsmasq, ...)
  app     : aplikasi npm di server/apps/* (mis. 9Router)
  tool    : alat CLI yang Anda pasang sendiri (gh, composer, ...)
  lib     : pustaka dependensi yang dipasang Homebrew otomatis (bukan pasangan langsung)
  panel   : MacPanel sendiri (commit baru di origin/main)

Fungsi di sini tidak menyentuh disk atau jaringan, kecuali yang namanya diawali `fetch_` atau `read_`.
"""

import json
import re
import subprocess
from pathlib import Path

RUNTIME_BREW = re.compile(r"^(php(@\d+\.\d+)?|python@[\d.]+|node(@\d+)?|go|openjdk(@\d+)?)$")
SERVICE_BREW = re.compile(r"^(nginx|httpd|redis|dnsmasq|cloudflared|mailpit|netdata|tailscale|postgresql(@\d+)?|mysql(@[\d.]+)?|mariadb(@[\d.]+)?)$")
KINDS = ("runtime", "service", "app", "tool", "lib", "panel", "newver")
NPM_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,59}$")


def json_from(text):
    """JSON dari keluaran yang mungkin diawali baris lain (Homebrew kadang mencetak '==> Downloading ...' ke stdout)."""
    i = (text or "").find("{")
    if i < 0:
        return {}
    try:
        return json.loads(text[i:])
    except ValueError:
        return {}


def is_major(cur, new):
    """Berganti versi mayor. Untuk 0.x, perubahan minor juga dianggap berisiko (semver 0.x tidak menjanjikan kompatibilitas)."""
    a, b = str(cur).split("."), str(new).split(".")
    if a[0] != b[0]:
        return True
    return a[0] == "0" and len(a) > 1 and len(b) > 1 and a[1] != b[1]


def series(v):
    """Seri rilis (mayor.minor). Runtime seperti PHP/Python/Node berganti seri = versi baru yang bisa merusak proyek, bukan patch."""
    return tuple(str(v).split(".")[:2])


# Kedalaman "seri" per alat mise: node/pnpm berganti seri di angka mayor (22, 24, 26); python/go di mayor.minor (3.13, 1.27).
SERIES_DEPTH = {"node": 1, "pnpm": 1, "python": 2, "go": 2}
MISE_SERIES = re.compile(r"^\d+(\.\d+){0,2}$")


def series_of(tool, version, depth=None):
    d = depth or SERIES_DEPTH.get(tool, 1)
    return ".".join(str(version).split(".")[:d])


def classify_brew(name, services, leaves):
    if RUNTIME_BREW.match(name):
        return "runtime"
    if SERVICE_BREW.match(name) or name in services:
        return "service"
    return "tool" if name in leaves else "lib"


DB_BREW = re.compile(r"^(postgresql(@\d+)?|mysql(@[\d.]+)?|mariadb(@[\d.]+)?|redis|valkey)$")
HOMEPAGE = re.compile(r"^https?://[A-Za-z0-9.-]{1,100}(/[A-Za-z0-9._~%/+:@!$&'()*,;=?#-]{0,200})?$")


def action_page(kind, name):
    """Halaman panel tempat versi mayor runtime/database/layanan ditangani (id rute UI). Alat dan pustaka: tidak ada."""
    if kind == "runtime":
        return "runtime"
    if kind == "service":
        return "database" if DB_BREW.match(name) else "aplikasi"
    return ""


def safe_homepage(url):
    return url if isinstance(url, str) and HOMEPAGE.match(url) else ""


def brew_items(outdated, pins, services, leaves, graph=None):
    """graph = hasil brew_graph() (opsional): menambahkan used_by dan homepage."""
    g = graph or {}
    used, home = g.get("used_by", {}), g.get("homepage", {})
    out = []
    for f in outdated.get("formulae", []):
        n = f["name"]
        cur, new = f["installed_versions"][0], f["current_version"]
        kind = classify_brew(n, services, leaves)
        if n == "php" and series(cur) != series(new):
            ns = ".".join(str(new).split(".")[:2])
            out.append(dict(kind="newver", source="homebrew", name=f"PHP {ns}", **{"from": cur, "to": new}, pinned=False, major=False, upgradable=True, target=f"newver:php:{ns}", note="newseries"))
            continue
        major = is_major(cur, new) or (kind == "runtime" and series(cur) != series(new))
        pinned = n in pins
        note = "major" if major else ("pinned" if pinned else ("bulk" if kind == "lib" else ("restart" if kind == "service" else "")))
        # Alat CLI tanpa data boleh naik mayor dengan konfirmasi (allow_major); runtime/layanan mayor ditangani di halamannya.
        can = kind != "lib" and (not major or kind == "tool")
        row = dict(kind=kind, source="homebrew", name=n, **{"from": cur, "to": new}, pinned=pinned, major=major, upgradable=can, target=n, note=note)
        row["used_by"] = sorted(used.get(n, ()))[:20]
        hp = safe_homepage(home.get(n))
        if hp:
            row["homepage"] = hp
        if major and action_page(kind, n):
            row["action_page"] = action_page(kind, n)
        if major and kind == "lib":
            row["skip"] = "major"
        elif pinned and kind == "lib":
            row["skip"] = "pinned"
        out.append(row)
    return out


# ---- graf dependensi Homebrew (dari `brew info --json=v2 --installed`; tanpa `brew uses` per formula yang lambat)


def brew_graph(info):
    """{used_by: {f: set(dependent langsung)}, used_by_all: {f: set(dependent rekursif)}, deps_all: {f: set(dependensi rekursif)},
    homepage, on_request, version, pinned}. Dependent langsung = formula terpasang yang mendeklarasikan f di `dependencies`;
    rekursif = juga lewat runtime_dependencies terpasang (sudah tertutup) dan penelusuran balik."""
    formulae = (info or {}).get("formulae", []) or []
    names = {f.get("name") for f in formulae if f.get("name")}
    used, deps_all, home, onreq, ver, pinned = {}, {}, {}, {}, {}, set()
    for f in formulae:
        n = f.get("name")
        if not n:
            continue
        inst = (f.get("installed") or [{}])[-1] or {}
        direct = {d for d in f.get("dependencies") or [] if d in names}
        rt = {d.get("full_name") for d in inst.get("runtime_dependencies") or [] if isinstance(d, dict)}
        deps_all[n] = (direct | rt) & names
        for d in direct:
            used.setdefault(d, set()).add(n)
        home[n] = f.get("homepage") or ""
        onreq[n] = bool(inst.get("installed_on_request"))
        ver[n] = inst.get("version") or ""
        if f.get("pinned"):
            pinned.add(n)
    # Tutup dependensi secara rekursif (runtime_dependencies sudah tertutup, tetapi `dependencies` tidak).
    changed = True
    while changed:
        changed = False
        for n, ds in deps_all.items():
            more = set().union(*(deps_all.get(d, set()) for d in ds)) - ds - {n} if ds else set()
            if more:
                ds |= more
                changed = True
    used_all = {}
    for n, ds in deps_all.items():
        for d in ds:
            used_all.setdefault(d, set()).add(n)
    return dict(used_by=used, used_by_all=used_all, deps_all=deps_all, homepage=home, on_request=onreq, version=ver, pinned=pinned)


def parse_linkage(text):
    """Nama formula yang pustakanya di-link langsung, dari bagian 'Homebrew libraries:' keluaran `brew linkage <f>`."""
    out, on = set(), False
    for ln in (text or "").splitlines():
        if not ln.startswith(" "):
            on = ln.strip().rstrip(":") == "Homebrew libraries"
            continue
        m = re.search(r"\(([a-z0-9][a-z0-9@._+-]{0,59})\)\s*$", ln) if on else None
        if m:
            out.add(m.group(1))
    return out


def pin_guard(lib, pins, used_by_all, outdated, links):
    """Dependent ter-pin yang bisa rusak bila `lib` di-upgrade (brew tidak membangun ulang formula yang di-pin).

    Berisiko = formula ter-pin yang memakai lib (rekursif) DAN me-link pustakanya langsung (links[pin] = set dari
    parse_linkage; None = tidak diketahui -> dianggap berisiko). Kembalikan (berisiko, ikut_diupgrade, memblokir):
    dependent ter-pin yang punya pembaruan non-mayor di brew outdated ikut di-upgrade (unpin -> upgrade -> pin);
    yang tidak punya membuat lib dilewati."""
    risk = sorted(p for p in used_by_all.get(lib, ()) if p in pins and p != lib and (links.get(p) is None or lib in links[p]))
    co, block = [], []
    for p in risk:
        row = outdated.get(p)
        (co if row and not is_major(row["from"], row["to"]) and series(row["from"])[0] == series(row["to"])[0] else block).append(p)
    return risk, co, block


def guard_libs(rows, pins, graph, links):
    """Tandai baris pustaka (dari brew_items) dengan pinned_dependents, with_pinned, blocked_by, dan skip='blocked'.
    Pustaka yang dilewati karena mayor tetap skip='major' tetapi ikut dinilai (blocked_by/with_pinned), karena boleh
    diperbarui satu per satu dengan --allow-major selama tidak diblokir pin."""
    outdated = {r["name"]: r for r in rows if r.get("source") == "homebrew"}
    for r in rows:
        if r.get("kind") != "lib" or r.get("skip") not in (None, "major"):
            continue
        risk, co, block = pin_guard(r["name"], pins, graph.get("used_by_all", {}), outdated, links)
        r["pinned_dependents"] = risk
        if block:
            r["blocked_by"] = block
            if not r.get("skip"):
                r["skip"] = "blocked"
        elif co:
            r["with_pinned"] = co
    return rows


def lib_plan(rows):
    """Rencana 'perbarui semua pustaka': (yang diperbarui, pin yang ikut diperbarui, yang dilewati beserta alasan)."""
    libs = [r for r in rows if r.get("kind") == "lib"]
    ok = [r["name"] for r in libs if not r.get("skip")]
    co = sorted({p for r in libs if not r.get("skip") for p in r.get("with_pinned", [])})
    skipped = [dict(name=r["name"], reason=r["skip"], blocked_by=r.get("blocked_by", []), used_by=r.get("used_by", [])) for r in libs if r.get("skip")]
    return ok, co, skipped


DRY_HEAD = re.compile(r"^==> Would upgrade (\d+) (requested outdated packages?|outdated packages?|dependents?|dependency|dependencies)\b")
DRY_ROW = re.compile(r"^([a-z0-9][a-z0-9@._+/-]{0,80})\s+(\S+(?:,\s*\S+)*)\s+->\s+(\S+)")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def parse_dry_run(text):
    """Keluaran `brew upgrade --dry-run <f...>` -> {requested, dependents: [{name, from, to}], pinned_skipped: [nama]}.

    Bagian yang dikenali: '==> Would upgrade N requested outdated package(s)', '==> Would upgrade N dependent(s)' (dependent
    yang IKUT diperbarui tanpa diminta) dan 'Warning: Not upgrading N pinned dependent(s):' (baris berikutnya: 'a 1.0, b 2.0')."""
    out = dict(requested=[], dependents=[], pinned_skipped=[])
    sect = None
    for raw in (text or "").splitlines():
        ln = ANSI.sub("", raw).rstrip()
        m = DRY_HEAD.match(ln)
        if m:
            # 'dependent(s)' = pemakai yang ikut dibangun ulang; 'dependency/dependencies' = pustaka yang ditarik naik oleh
            # paket yang diminta (mycli -> cryptography mayor). Keduanya berubah tanpa diminta, jadi tampil di bagian yang sama.
            sect = "dependents" if m.group(2).startswith("dependen") else "requested"
            continue
        if re.match(r"^(Warning: )?Not upgrading \d+ pinned dependents?", ln):
            sect = "pinned"
            continue
        if ln.startswith("==>") or ln.startswith("Warning:") or ln.startswith("Error:") or not ln.strip():
            sect = None if not ln.strip() or ln.startswith("==>") else sect
            continue
        if sect in ("requested", "dependents"):
            r = DRY_ROW.match(ln.strip())
            if r:
                name = r.group(1).split("/")[-1]
                if all(x["name"] != name for x in out[sect]):
                    out[sect].append({"name": name, "from": r.group(2).split(",")[-1].strip(), "to": r.group(3)})
        elif sect == "pinned":
            for part in ln.split(","):
                n = part.strip().split(" ")[0]
                if re.fullmatch(r"[a-z0-9][a-z0-9@._+-]{0,59}", n) and n not in out["pinned_skipped"]:
                    out["pinned_skipped"].append(n)
    return out


def broken_from_linkage_test(text):
    """Nama formula yang rusak dari `brew linkage --test a b c`. Formatnya: '==> Checking a linkage', lalu bila rusak bagian
    'Missing libraries:' / 'Broken dependencies:' (judul di kolom 0, isinya berindentasi). Bagian lain (mis. 'Undeclared
    dependencies with linkage') hanya catatan kerapian formula, bukan program yang gagal jalan."""
    bad, cur = set(), None
    for raw in (text or "").splitlines():
        ln = ANSI.sub("", raw).rstrip()
        m = re.match(r"^==> Checking ([a-z0-9][a-z0-9@._+-]{0,59}) linkage", ln)
        if m:
            cur = m.group(1)
            continue
        if cur and re.match(r"^(Broken dependencies|Missing libraries):", ln):
            bad.add(cur)
    return bad


INV_KINDS = ("app", "runtime", "tool", "lib")


def parse_lsof_listen(text):
    """Alamat dengar TCP dari `lsof -nP -a -p PID -iTCP -sTCP:LISTEN -Fn` (baris 'n127.0.0.1:8025', 'n*:1025', 'n[::1]:8025')."""
    out = set()
    for ln in (text or "").splitlines():
        if ln.startswith("n") and ":" in ln and "->" not in ln:
            out.add(ln[1:].strip())
    return out


def is_loopback(addr):
    host = addr.rsplit(":", 1)[0].strip("[]")
    return host.startswith("127.") or host in ("::1", "localhost")


def bind_widened(before, after):
    """Alamat dengar baru yang TIDAK loopback padahal sebelumnya layanan itu hanya mendengar di loopback per port
    (mis. mailpit 127.0.0.1:8025 -> *:8025 setelah plist kustom tertimpa). Port yang memang sudah terbuka sebelumnya tidak dihitung."""
    if not before:
        return []
    open_before = {a.rsplit(":", 1)[-1] for a in before if not is_loopback(a)}
    all_local = all(is_loopback(a) for a in before)
    return sorted(a for a in after if not is_loopback(a) and a not in before and (all_local or a.rsplit(":", 1)[-1] not in open_before))


def inventory_items(info, services, leaves, pins=()):
    """Semua paket Homebrew terpasang (formula + cask) untuk tab Sistem > Terpasang. Jenis: app (layanan atau cask), runtime, tool, lib."""
    g = brew_graph(info)
    pins = set(pins) | g["pinned"]
    out = []
    for f in (info or {}).get("formulae", []) or []:
        n = f.get("name")
        if not n:
            continue
        k = classify_brew(n, services, leaves)
        st = (f.get("versions") or {}).get("stable") or ""
        rev = f.get("revision") or 0
        latest = f"{st}_{rev}" if st and rev else st
        row = dict(
            name=n,
            version=g["version"].get(n, ""),
            kind="app" if k == "service" else k,
            service=k == "service",
            cask=False,
            pinned=n in pins,
            on_request=g["on_request"].get(n, False),
            used_by=sorted(g["used_by"].get(n, ()))[:20],
            used_by_count=len(g["used_by"].get(n, ())),
            outdated=bool(f.get("outdated")),
            latest=latest if f.get("outdated") else "",
            desc=(f.get("desc") or "")[:160],
        )
        hp = safe_homepage(f.get("homepage"))
        if hp:
            row["homepage"] = hp
        out.append(row)
    for c in (info or {}).get("casks", []) or []:
        n = c.get("token")
        if not n:
            continue
        row = dict(
            name=n,
            version=str(c.get("installed") or ""),
            kind="app",
            service=False,
            cask=True,
            pinned=False,
            on_request=True,
            used_by=[],
            used_by_count=0,
            outdated=bool(c.get("outdated")),
            latest=str(c.get("version") or "") if c.get("outdated") else "",
            desc=(c.get("desc") or "")[:160],
        )
        hp = safe_homepage(c.get("homepage"))
        if hp:
            row["homepage"] = hp
        out.append(row)
    out.sort(key=lambda r: (INV_KINDS.index(r["kind"]), r["name"]))
    return out


def mise_newver_item(tool, cur, latest):
    ns = series_of(tool, latest)
    return dict(kind="newver", source="mise", name=f"{tool} {ns}", **{"from": cur, "to": latest}, pinned=False, major=False, upgradable=True, target=f"newver:mise:{tool}@{ns}", note="newseries")


def mise_items(outdated, tools, installed=None, bump=None):
    """Update di dalam seri yang sama -> kind runtime. Seri baru (node 28, python 3.15, ...) -> kind newver: dipasang BERDAMPINGAN,
    tidak pernah menggantikan. installed = {alat: {seri}} agar seri yang sudah terpasang tidak ditawarkan lagi."""
    installed = installed or {}
    out, seen = [], set()

    def have(tool, ns):
        return ns in installed.get(tool, set())

    for k, v in (outdated or {}).items():
        if k not in tools:
            continue
        cur, new = str(v.get("current")), str(v.get("latest"))
        if series_of(k, cur) != series_of(k, new):
            ns = series_of(k, new)
            if not have(k, ns) and (k, ns) not in seen:
                seen.add((k, ns))
                out.append(mise_newver_item(k, cur, new))
            continue
        out.append(dict(kind="runtime", source="mise", name=k, **{"from": cur, "to": new}, pinned=False, major=False, upgradable=True, target=f"mise:{k}", note=""))
    for k, v in (bump or {}).items():
        if k not in tools:
            continue
        cur, new = str(v.get("current")), str(v.get("latest"))
        ns = series_of(k, new)
        if series_of(k, cur) != ns and not have(k, ns) and (k, ns) not in seen:
            seen.add((k, ns))
            out.append(mise_newver_item(k, cur, new))
    return out


def npm_items(app, outdated, upgradable_apps):
    """app = nama folder di server/apps; outdated = keluaran `npm outdated --json` di folder itu."""
    out = []
    for name, v in (outdated or {}).items():
        cur, new = v.get("current"), v.get("latest")
        if not cur or not new or cur == new:
            continue
        major = is_major(cur, new)
        # Aplikasi yang dikenal boleh di-upgrade walau mayor: panel meminta konfirmasi, mencadangkan data, dan rollback bila tidak sehat.
        can = name in upgradable_apps
        out.append(
            dict(
                kind="app",
                source="npm",
                name=name,
                **{"from": cur, "to": new},
                pinned=False,
                major=major,
                upgradable=can,
                target=f"npm:{name}",
                note="major" if major else ("restart" if can else "manual"),
            )
        )
    return out


def panel_item(head, remote, behind):
    if not behind or head == remote:
        return []
    return [dict(kind="panel", source="git", name="macpanel", **{"from": head, "to": remote}, pinned=False, major=False, upgradable=False, target="panel", note="deploy", behind=behind)]


def summarize(items):
    c = {k: 0 for k in KINDS}
    for i in items:
        c[i["kind"]] = c.get(i["kind"], 0) + 1
    return c


def read_npm_outdated(npm, folder, timeout=45):
    """`npm outdated --json` keluar dengan kode 1 bila ada yang usang; itu normal. None bila gagal diukur."""
    try:
        r = subprocess.run([str(npm), "outdated", "--json"], cwd=str(folder), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode not in (0, 1):
        return None
    return json_from(r.stdout)


def read_npm_apps(apps_dir):
    d = Path(apps_dir)
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if (p / "package.json").is_file() and not p.is_symlink())


def fetch_panel(repo, timeout=25):
    """(head, remote, behind) atau None bila bukan repo git atau fetch gagal."""
    repo = str(repo)

    def git(*a):
        return subprocess.run(["/usr/bin/git", "-C", repo, *a], capture_output=True, text=True, timeout=timeout)

    try:
        if git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
            return None
        if git("fetch", "-q", "origin").returncode != 0:
            return None
        head = git("rev-parse", "--short", "HEAD").stdout.strip()
        remote = git("rev-parse", "--short", "origin/main").stdout.strip()
        behind = int(git("rev-list", "--count", "HEAD..origin/main").stdout.strip() or 0)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return head, remote, behind
