"""Klasifikasi dan deteksi pembaruan untuk `lab update check --json`.

Satu daftar datar dengan `kind`, supaya panel bisa memisahkannya menjadi tab:
  runtime : PHP, Python/Node/Go dari Homebrew, dan alat mise (node, go, python, pnpm)
  service : layanan yang dijalankan Homebrew (nginx, PostgreSQL, MySQL, Redis, Apache, cloudflared, dnsmasq, ...)
  app     : aplikasi npm di server/apps/* (mis. 9Router)
  tool    : alat CLI yang Anda pasang sendiri (gh, composer, ...)
  lib     : pustaka dependensi yang dipasang Homebrew otomatis (bukan pasangan langsung)
  panel   : MacPanel sendiri (commit baru di cabang yang diklona)

Fungsi di sini tidak menyentuh disk atau jaringan, kecuali yang namanya diawali `fetch_` atau `read_`.
"""

import json
import re
import subprocess
import urllib.request
from pathlib import Path

RUNTIME_BREW = re.compile(r"^(php(@\d+\.\d+)?|python@[\d.]+|node(@\d+)?|go|openjdk(@\d+)?)\Z")
SERVICE_BREW = re.compile(r"^(nginx|httpd|redis|dnsmasq|cloudflared|mailpit|netdata|tailscale|postgresql(@\d+)?|mysql(@[\d.]+)?|mariadb(@[\d.]+)?)\Z")
KINDS = ("runtime", "service", "app", "tool", "lib", "panel", "newver")
NPM_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,59}\Z")
# Output of git describe: v0.2.0, v0.2.0-3-g1ef14f4, or only a hash. "dev" (built without git) does not match on purpose: it can be a branch name.
RELEASE = re.compile(r"(v\d[\w.]*(-[\w.]+)*|[0-9a-f]{7,40})\Z", re.ASCII)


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
MISE_SERIES = re.compile(r"^\d+(\.\d+){0,2}\Z")


def series_of(tool, version, depth=None):
    d = depth or SERIES_DEPTH.get(tool, 1)
    return ".".join(str(version).split(".")[:d])


def short(name):
    """Nama pendek formula. `brew leaves`, `brew outdated`, `brew list --pinned`, dan dependensi menulis formula tap pihak ketiga sebagai
    `pemilik/tap/nama`, sedangkan `brew info` dan `brew list --versions` memakai nama pendek. Satu rak Cellar = satu nama pendek."""
    return str(name).rsplit("/", 1)[-1]


def short_names(text):
    """Himpunan nama pendek dari keluaran brew satu nama per baris."""
    return {short(n) for n in (text or "").split()}


def classify_brew(name, services, leaves):
    if RUNTIME_BREW.match(name):
        return "runtime"
    if SERVICE_BREW.match(name) or name in services:
        return "service"
    return "tool" if name in leaves else "lib"


DB_BREW = re.compile(r"^(postgresql(@\d+)?|mysql(@[\d.]+)?|mariadb(@[\d.]+)?|redis|valkey)\Z")
HOMEPAGE = re.compile(r"^https?://[A-Za-z0-9.-]{1,100}(/[A-Za-z0-9._~%/+:@!$&'()*,;=?#-]{0,200})?\Z")


def action_page(kind, name):
    """Halaman panel tempat versi mayor runtime/database/layanan ditangani (id rute UI). Alat dan pustaka: tidak ada."""
    if kind == "runtime":
        return "runtime"
    if kind == "service":
        return "database" if DB_BREW.match(name) else "aplikasi"
    return ""


def safe_homepage(url):
    return url if isinstance(url, str) and HOMEPAGE.match(url) else ""


def active_version(f, active=None):
    """Versi AKTIF dari satu baris `brew outdated`. `installed_versions` memuat semua keg terurut naik (tailscale: 1.104.7 lama dan
    1.106.6 aktif), jadi elemen pertama bukan yang dipakai. active = {formula: versi tujuan symlink opt/<formula>}."""
    vs = f.get("installed_versions") or [""]
    cur = (active or {}).get(short(f.get("name")))
    return cur if cur in vs else vs[-1]


def brew_items(outdated, pins, services, leaves, graph=None, active=None):
    """graph = hasil brew_graph() (opsional): menambahkan used_by dan homepage. active = versi aktif per formula (symlink opt)."""
    g = graph or {}
    used, home = g.get("used_by", {}), g.get("homepage", {})
    out = []
    for f in outdated.get("formulae", []):
        n = short(f["name"])
        cur, new = active_version(f, active), f["current_version"]
        kind = classify_brew(n, services, leaves)
        if n == "php" and series(cur) != series(new):
            ns = ".".join(str(new).split(".")[:2])
            out.append(
                dict(kind="newver", source="homebrew", name=f"PHP {ns}", **{"from": cur, "to": new}, pinned=False, major=False, upgradable=True, target=f"newver:php:{ns}", note="newseries", formula=n)
            )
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
    compat, built, tap, has_svc = {}, {}, {}, set()
    for f in formulae:
        n = f.get("name")
        if not n:
            continue
        kegs = f.get("installed") or [{}]
        # Beberapa keg bisa menumpuk; yang ter-link adalah yang dipakai. Formula keg-only tidak punya linked_keg: ambil yang terakhir.
        inst = next((k for k in kegs if k and k.get("version") == f.get("linked_keg")), kegs[-1]) or {}
        direct = {short(d) for d in f.get("dependencies") or []} & names
        rt = {short(d.get("full_name")) for d in inst.get("runtime_dependencies") or [] if isinstance(d, dict)}
        deps_all[n] = (direct | rt) & names
        for d in direct:
            used.setdefault(d, set()).add(n)
        # Versi kompatibilitas ABI yang dicatat Homebrew: milik formula terbaru, dan milik pustaka saat dependent ini dipasang.
        compat[n] = f.get("compatibility_version")
        built[n] = {short(d.get("full_name")): d.get("compatibility_version") for d in inst.get("runtime_dependencies") or [] if isinstance(d, dict)}
        tap[n] = f.get("tap") or ""
        if f.get("service"):
            has_svc.add(n)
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
    return dict(used_by=used, used_by_all=used_all, deps_all=deps_all, homepage=home, on_request=onreq, version=ver, pinned=pinned, compat=compat, built=built, tap=tap, has_service=has_svc)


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


def abi_declared(lib, user, graph):
    """True bila Homebrew MENCATAT bahwa versi baru `lib` masih satu versi kompatibilitas dengan saat `user` dipasang. Catatan yang
    hilang di salah satu sisi = tidak diketahui = False. Ini syarat perlu, bukan bukti: untuk formula ter-pin, `apply` masih
    memeriksa isi bottle baru (lihat update.abi_proof) sebelum mengubah apa pun."""
    new = graph.get("compat", {}).get(lib)
    old = graph.get("built", {}).get(user, {}).get(lib)
    return type(new) is int and type(old) is int and new == old


def linked_files(text, lib):
    """Nama berkas dylib milik `lib` yang di-link langsung, dari keluaran `brew linkage <f>`."""
    out, on = set(), False
    for ln in (text or "").splitlines():
        if not ln.startswith(" "):
            on = ln.strip().rstrip(":") == "Homebrew libraries"
            continue
        m = re.search(r"/([A-Za-z0-9._+-]+\.dylib) \(([a-z0-9][a-z0-9@._+-]{0,59})\)\s*$", ln) if on else None
        if m and m.group(2) == lib:
            out.add(m.group(1))
    return out


def held_libs(rows):
    """{pustaka: [pin yang menahannya]} yang tidak boleh naik, termasuk yang masih menunggu bukti kompatibilitas."""
    return {r["name"]: r.get("blocked_by") or r["check_abi"] for r in rows if r.get("kind") == "lib" and not r.get("blocked_libs") and (r.get("blocked_by") or r.get("check_abi"))}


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
        # Patch/minor dengan versi kompatibilitas sama: boleh direncanakan, asalkan apply membuktikannya dari bottle (check_abi).
        if block and not r.get("major") and all(abi_declared(r["name"], p, graph) and links.get(p) for p in block):
            r["check_abi"] = block
            block = []
        if block:
            r["blocked_by"] = block
            if not r.get("skip"):
                r["skip"] = "blocked"
        elif co:
            r["with_pinned"] = co
    return rows


# ---- rencana lengkap: semua yang akan disentuh, bukan hanya yang diminta


def formula_of(row):
    """Nama formula Homebrew sebuah baris (seri PHP baru memakai nama tampilan 'PHP 8.7')."""
    return row.get("formula") or row["name"]


def full_plan(names, rows, graph):
    """Semua formula yang berubah bila `names` di-upgrade, dihitung sampai tidak ada tambahan lagi.

    Mengapa tidak cukup `brew upgrade --dry-run`: dry-run menyebut dependent (php, php@8.2, ...) tetapi TIDAK menyebut dependensi
    usang milik dependent itu. Pada 2026-12-23 `lib:all` melewati krb5, brew menaikkan php sebagai dependent, dan php menarik krb5.
    Karena itu apply menjalankan brew dengan HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK=1 (brew hanya menyentuh yang diminta dan
    dependensinya), dan dependent yang memang harus ikut dimasukkan ke rencana di sini secara terbuka.

    along   : dependent usang yang ikut diminta, karena Homebrew tidak menyatakan pustakanya masih kompatibel dengannya
    deps    : dependensi usang yang ditarik naik oleh brew
    pinned  : pin yang dilepas sementara; check_abi: {pustaka: [pin]} yang harus dibuktikan dulu
    blocked : [{name, blocked_by}] pustaka yang tidak boleh naik; stuck: [{name, needs}] dependent yang harus ikut tetapi tidak bisa"""
    by = {formula_of(r): r for r in rows if r.get("source") == "homebrew"}
    deps_all, used_all = graph.get("deps_all", {}), graph.get("used_by_all", {})
    seen, along, pinned, stuck, todo = [], set(), set(), {}, list(names)
    while todo:
        n = todo.pop(0)
        if n in seen:
            continue
        seen.append(n)
        todo += sorted(d for d in deps_all.get(n, ()) if d in by and d not in seen)
        row = by.get(n)
        if not row:
            continue
        co = row.get("with_pinned", [])
        pinned.update(co)
        todo += [p for p in co if p not in seen]
        if row.get("kind") != "lib":
            continue
        for d in sorted(used_all.get(n, ())):
            r = by.get(d)
            if not r or d in seen or d in along or r.get("pinned") or abi_declared(n, d, graph):
                continue  # tidak usang (Homebrew menganggapnya tidak perlu dibangun ulang), di-pin (penjaga pin), atau kompatibel
            if r.get("kind") == "newver" or r.get("major") or r.get("skip") in ("major", "pinned", "needs"):
                stuck[n] = d
                continue
            along.add(d)
            todo.append(d)
    touched = [n for n in seen if n in by]
    blocked = [dict(name=n, blocked_by=by[n]["blocked_by"]) for n in touched if by[n].get("blocked_by") and not by[n].get("blocked_libs")]
    asked = set(names)
    return dict(
        touched=touched,
        along=sorted(along - asked),
        deps=sorted(set(touched) - asked - along - pinned),
        pinned=sorted(pinned),
        blocked=blocked,
        stuck=[dict(name=k, needs=v) for k, v in sorted(stuck.items())],
        check_abi={n: by[n]["check_abi"] for n in touched if by[n].get("check_abi")},
    )


def mark_blocked_rows(rows, graph):
    """Baris yang upgrade-nya pasti ditolak harus mengatakannya sebelum tombolnya ditekan. php menarik krb5 yang ditahan pin:
    upgradable=False, note='blocked', blocked_libs + blocked_by. needs = paket yang harus diperbarui lebih dulu. Pustaka seperti itu dilewati dari lib:all."""
    todo = [r for r in rows if r.get("source") == "homebrew" and r.get("kind") != "panel" and not r.get("skip")]
    plans = [(r, full_plan([formula_of(r)], rows, graph)) for r in todo]  # hitung semua dulu: hasil satu baris tidak memengaruhi yang lain
    for r, p in plans:
        held = [b for b in p["blocked"] if b["name"] != formula_of(r) and set(b["blocked_by"]) - {r["name"]}]
        libs = [b["name"] for b in held]
        users = sorted({u for b in held for u in b["blocked_by"]})
        needs = sorted({s["needs"] for s in p["stuck"]} - {formula_of(r)})
        if libs:
            r.update(blocked_libs=libs, blocked_by=users, note="blocked", upgradable=False)
        elif needs:
            r.update(needs=needs, note="needs", upgradable=False)
        else:
            continue
        if r["kind"] == "lib":
            r["skip"] = "blocked" if libs else "needs"
    return rows


def lib_plan(rows):
    """Rencana 'perbarui semua pustaka': (yang diperbarui, pin yang ikut diperbarui, yang dilewati beserta alasan)."""
    libs = [r for r in rows if r.get("kind") == "lib"]
    ok = [r["name"] for r in libs if not r.get("skip")]
    co = sorted({p for r in libs if not r.get("skip") for p in r.get("with_pinned", [])})
    skipped = [
        dict(name=r["name"], reason=r["skip"], blocked_by=r.get("blocked_by", []), used_by=r.get("used_by", []), **{k: r[k] for k in ("blocked_libs", "needs") if r.get(k)})
        for r in libs
        if r.get("skip")
    ]
    return ok, co, skipped


DRY_HEAD = re.compile(r"^==> Would upgrade (\d+) (requested outdated packages?|outdated packages?|dependents?|dependency|dependencies)\b")
DRY_INSTALL = re.compile(r"^==> Would install (\d+) (dependency|dependencies)\b")
DRY_CURRENT = re.compile(r"^Warning: ([a-z0-9][a-z0-9@._+/-]{0,80}) \S+ already installed")
DRY_ROW = re.compile(r"^([a-z0-9][a-z0-9@._+/-]{0,80})\s+(\S+(?:,\s*\S+)*)\s+->\s+(\S+)")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def parse_dry_run(text):
    """Keluaran `brew upgrade --dry-run <f...>` -> {requested, dependents: [{name, from, to}], pinned_skipped: [nama]}.

    Bagian yang dikenali: '==> Would upgrade N requested outdated package(s)', '==> Would upgrade N dependent(s)' (dependent
    yang IKUT diperbarui tanpa diminta) dan 'Warning: Not upgrading N pinned dependent(s):' (baris berikutnya: 'a 1.0, b 2.0')."""
    out = dict(requested=[], dependents=[], pinned_skipped=[], installs=[], current=[])
    sect = None
    for raw in (text or "").splitlines():
        ln = ANSI.sub("", raw).rstrip()
        m = DRY_HEAD.match(ln)
        if m:
            # 'dependent(s)' = pemakai yang ikut dibangun ulang; 'dependency/dependencies' = pustaka yang ditarik naik oleh
            # paket yang diminta (mycli -> cryptography mayor). Keduanya berubah tanpa diminta, jadi tampil di bagian yang sama.
            sect = "dependents" if m.group(2).startswith("dependen") else "requested"
            continue
        if DRY_INSTALL.match(ln):
            sect = "installs"
            continue
        m = DRY_CURRENT.match(ln)
        if m:
            out["current"].append(m.group(1).split("/")[-1])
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
        elif sect == "installs":
            name = ln.split()[0].split("/")[-1]
            if re.fullmatch(r"[a-z0-9][a-z0-9@._+-]{0,59}", name) and name not in out["installs"]:
                out["installs"].append(name)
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


def inventory_items(info, services, leaves, pins=(), active=None):
    """Semua paket Homebrew terpasang (formula + cask) untuk tab Sistem > Paket. Jenis: app (layanan atau cask), runtime, tool, lib."""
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
            version=(active or {}).get(n) or g["version"].get(n, ""),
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


def fetch_version(url, timeout=3):
    """Version of the running panel, from its /healthz. "" when it does not answer or is a release that does not say it yet."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a system proxy cannot reach the loopback address of this Mac
    try:
        with direct.open(url, timeout=timeout) as r:
            return str(json.load(r)["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def own_repo(repo):
    """False for an archive unpacked inside another repo, such as dotfiles in the home folder: git would answer for that repo."""
    return (Path(repo) / ".git").exists()


def read_version(repo, ref="", timeout=10):
    """Version of the code in `repo` (or at `ref`), by the same rule as scripts/version.sh: work tags are not releases. "dev" when it is not a git repo."""
    if not own_repo(repo):
        return "dev"
    try:
        r = subprocess.run(["/usr/bin/git", "-C", str(repo), "describe", "--tags", "--match", "v[0-9]*", "--always", ref or "--dirty"], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return "dev"
    return r.stdout.strip() if r.returncode == 0 else "dev"


def fetch_panel(repo, url="", timeout=25):
    """(installed version, latest version, number of commits between them), or None when it is not a git repo or the fetch fails.

    url: /healthz of the running panel. That panel is compared, not the code on disk: after a `git pull` whose install failed, the code is new
    but the panel is still the old one."""
    repo = str(repo)

    def git(*a):
        return subprocess.run(["/usr/bin/git", "-C", repo, *a], capture_output=True, text=True, timeout=timeout)

    if not own_repo(repo):
        return None
    try:
        if git("fetch", "-q", "origin").returncode != 0:
            return None
        up = git("rev-parse", "--abbrev-ref", "@{upstream}").stdout.strip()
        up = up if up.startswith("origin/") else "origin/main"  # cabang yang diklona: `stable` bagi pengguna, `main` bagi pengembang
        running = fetch_version(url) if url else ""
        name = running.removesuffix("-dirty")
        known = RELEASE.match(name) and git("rev-parse", "-q", "--verify", name + "^{commit}").returncode == 0
        behind = int(git("rev-list", "--count", f"{name if known else 'HEAD'}..{up}").stdout.strip() or 0)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return running if known else read_version(repo, "HEAD"), read_version(repo, up), behind
