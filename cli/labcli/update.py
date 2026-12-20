"""lab update: periksa dan terapkan pembaruan (Homebrew, mise, aplikasi npm, pustaka; MacPanel hanya diberitahukan)."""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from labcli import launchd
from labcli import php as phpmod
from labcli import pkg as pkgmod
from labcli import services as svcmod
from labcli import updatecheck as uc
from labcli.core import BREW, ENV, MISE, OPS, ROOT, UID, die, sh, stream
from labcli.runtime import TOOLS
from labcli.services import NR_NPM

# Aplikasi npm yang boleh di-upgrade dari panel: nama paket -> (folder di server/apps, label launchd, port untuk uji sehat).
NPM_APPS = {"9router": ("9router", "com.macminiops.9router", 20128)}
# Folder data aplikasi npm: dicadangkan sebelum upgrade dan dipulihkan saat rollback (versi baru bisa memigrasi data saat start).
HOME = Path.home()
NPM_DATA = {"9router": HOME / ".9router"}
DATA_SKIP = ("runtime", "logs")


# Kode keluar "sebagian berhasil": sebagian target naik, tetapi ada yang tertinggal, rusak, atau layanan bermasalah.
# Panel memetakan kode ini (hanya untuk update_apply) ke status job "sebagian".
EXIT_PARTIAL = 3

_GRAPH = {}


def brew_graph():
    """Graf dependensi terpasang dari `brew info --json=v2 --installed` (sekali per proses)."""
    if "g" not in _GRAPH:
        _GRAPH["g"] = uc.brew_graph(uc.json_from(sh([BREW, "info", "--json=v2", "--installed"]).stdout))
    return _GRAPH["g"]


def pin_links(pins, graph, libs):
    """{pin: set(formula yang pustakanya di-link langsung)} untuk pin yang memakai salah satu pustaka; None = tidak terbaca."""
    want = {p for lib in libs for p in graph.get("used_by_all", {}).get(lib, ()) if p in pins}
    out = {}
    for p in sorted(want):
        r = sh([BREW, "linkage", p])
        out[p] = uc.parse_linkage(r.stdout) if r.returncode == 0 and "Homebrew libraries" in (r.stdout or "") else None
    return out


def collect_brew():
    """(item_homebrew, pins). Keluaran brew bisa diawali baris '==> ...', jadi JSON diambil mulai kurung kurawal pertama.
    Pustaka ditandai penjaga pin: dipakai oleh formula ter-pin yang me-link-nya -> ikut diperbarui bersama atau dilewati."""
    pins = set(sh([BREW, "list", "--pinned"]).stdout.split())
    out = uc.json_from(sh([BREW, "outdated", "--json=v2"]).stdout)
    leaves = set(sh([BREW, "leaves"]).stdout.split())
    svc = {ln.split()[0] for ln in sh([BREW, "services", "list"]).stdout.splitlines()[1:] if ln.split()}
    g = brew_graph()
    items = uc.brew_items(out, pins, svc, leaves, g)
    libs = [i["name"] for i in items if i["kind"] == "lib" and i.get("skip") in (None, "major")]
    uc.guard_libs(items, pins, g, pin_links(pins, g, libs))
    return items, pins


def collect(with_net=True):
    items, pins = collect_brew()
    errors = []
    try:
        o = json.loads(sh([MISE, "outdated", "--json"]).stdout or "{}")
        b = json.loads(sh([MISE, "outdated", "--bump", "--json"]).stdout or "{}")
        ls = json.loads(sh([MISE, "ls", "--json"]).stdout or "{}")
        inst = {k: {uc.series_of(k, v.get("version", "")) for v in vs} for k, vs in ls.items()}
        items += uc.mise_items(o, set(TOOLS), installed=inst, bump=b)
    except (ValueError, AttributeError):
        errors.append("mise")
    if with_net:
        for folder in uc.read_npm_apps(OPS / "apps"):
            res = uc.read_npm_outdated(NR_NPM, folder)
            if res is None:
                errors.append(f"npm:{folder.name}")
            else:
                items += uc.npm_items(folder.name, res, set(NPM_APPS))
        p = uc.fetch_panel(OPS / "panel")
        if p is None:
            if (OPS / "panel/.git").exists():
                errors.append("panel")
        else:
            items += uc.panel_item(*p)
    return items, sorted(pins), errors


def check(a):
    items, pins, errors = collect()
    if getattr(a, "json", False):
        print(json.dumps(dict(checked=int(time.time()), pins=pins, items=items, errors=errors, counts=uc.summarize(items))))
        return
    brew = [i for i in items if i["source"] == "homebrew"]
    print("Homebrew:" if brew else "Homebrew: semua terbaru")
    for i in brew:
        tag = "PIN" if i["pinned"] else ""
        why = {"blocked": f"(dilewati: dipakai oleh {', '.join(i.get('blocked_by', []))} yang di-pin)", "major": "(MAYOR: dilewati)", "pinned": "(di-pin)"}.get(i.get("skip", ""), "")
        if not why and i["major"]:
            why = "(MAYOR: --allow-major)" if i["kind"] == "tool" else f"(MAYOR: lewat halaman {i.get('action_page', '-')})"
        used = f" dipakai oleh: {', '.join(i['used_by'][:4])}" if i["kind"] == "lib" and i.get("used_by") else ""
        print(f"  {i['name']:18} {i['from']} -> {i['to']}  {tag} {why}  [{i['kind']}]{used}")
    mise = [i for i in items if i["source"] == "mise"]
    print("mise:" if mise else "mise: semua terbaru")
    for i in mise:
        print(f"  {i['name']:10} {i['from']} -> {i['to']}")
    npm = [i for i in items if i["source"] == "npm"]
    print("npm:" if npm else "npm: semua terbaru")
    for i in npm:
        print(f"  {i['name']:18} {i['from']} -> {i['to']}  {'(MAYOR)' if i['major'] else ''}")
    pn = [i for i in items if i["kind"] == "panel"]
    print(f"MacPanel: {pn[0]['behind']} commit baru di origin/main ({pn[0]['from']} -> {pn[0]['to']}); upgrade lewat make deploy" if pn else "MacPanel: terbaru")
    if errors:
        print("Gagal diperiksa:", ", ".join(errors))
    print("Pin aktif:", ", ".join(pins) or "-")
    print("Catatan: PostgreSQL/MySQL di-pin. Update patch: lab update apply <formula> --allow-pinned. Rencana lengkap: lab update plan <target>.")


def _backup_or_die():
    if stream(["/bin/bash", str(OPS / "scripts/backup.sh")]) != 0:
        die("backup gagal, update dibatalkan")


def _log(line):
    log = ROOT / "backup/update-log.txt"
    log.parent.mkdir(exist_ok=True)
    with open(log, "a") as fh:
        fh.write(f"{time.strftime('%F %T')} {line}\n")


def _alive(port, wait=45):
    """True bila server menjawab HTTP (status apa pun di bawah 500) dalam `wait` detik."""
    end = time.time() + wait
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3)
            return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return True
        except OSError:
            pass
        time.sleep(2)
    return False


def apply_npm(a, name):
    if not uc.NPM_NAME.match(name) or name not in NPM_APPS:
        die(f"aplikasi npm {name!r} tidak dikenal atau tidak boleh di-upgrade dari sini")
    folder_name, label, port = NPM_APPS[name]
    folder = OPS / "apps" / folder_name
    res = uc.read_npm_outdated(NR_NPM, folder)
    if res is None:
        die("npm outdated gagal (jaringan atau npm); tidak ada yang diubah")
    row = res.get(name)
    if not row or not row.get("current") or row.get("current") == row.get("latest"):
        die(f"{name} tidak usang")
    cur, new = row["current"], row["latest"]
    major = uc.is_major(cur, new)
    if major and not getattr(a, "allow_major", False):
        die(f"{cur} -> {new} berganti versi mayor (atau minor di seri 0.x): baca catatan rilis, lalu ulangi dengan --allow-major")
    data = NPM_DATA.get(name)
    plan = "simpan package*.json" + (f" dan data {data}" if data else "")
    print(f"rencana: {plan} -> npm install {name}@{new} (tanpa skrip) -> restart {label} -> uji sehat -> rollback bila gagal")
    if major:
        print("PERINGATAN: versi mayor. Rollback memulihkan paket dan data bila tidak sehat, tetapi masalah yang tidak terlihat dari uji sehat tetap mungkin.")
    if a.dry_run:
        return
    bk = ROOT / "backup" / f"update-npm-{name}-{time.strftime('%Y%m%d-%H%M%S')}"
    bk.mkdir(parents=True, exist_ok=True)
    bk.chmod(0o700)
    keep = [f for f in ("package.json", "package-lock.json") if (folder / f).exists()]
    for f in keep:
        shutil.copy2(folder / f, bk / f)
    if data:
        snapshot_data(data, bk / "data")
    _log(f"npm:{name} {cur} -> {new}{' (mayor)' if major else ''} (cadangan {bk.name})")

    def install(ver):
        return stream([str(NR_NPM), "install", "--prefix", str(folder), f"{name}@{ver}", "--ignore-scripts", "--no-audit", "--no-fund"])

    def restore():
        for f in keep:
            shutil.copy2(bk / f, folder / f)

    if install(new):
        restore()
        die("npm install gagal; package.json dikembalikan. Versi lama masih terpasang.")
    sh(["/bin/launchctl", "kickstart", "-k", f"gui/{UID}/{label}"])
    if not _alive(port):
        print(f"{name} tidak menjawab setelah upgrade; mengembalikan {cur} ...")
        install(cur)
        restore()
        if data:
            # Versi baru bisa sudah memigrasi data saat start; hentikan layanan dulu supaya data lama tidak ditimpa lagi.
            plist = HOME / "Library/LaunchAgents" / f"{label}.plist"
            sh(["/bin/launchctl", "bootout", f"gui/{UID}/{label}"])
            restore_data(bk / "data", data)
            lc = lambda *a: sh(["/bin/launchctl", *a])
            launchd.wait_gone(lc, f"gui/{UID}/{label}")
            launchd.bootstrap(lc, f"gui/{UID}", plist)
        else:
            sh(["/bin/launchctl", "kickstart", "-k", f"gui/{UID}/{label}"])
        what = "paket dan data" if data else "paket"
        die(f"upgrade {name} dibatalkan: tidak sehat setelah restart. {what.capitalize()} dikembalikan ke {cur} ({'sehat' if _alive(port, 30) else 'CEK MANUAL: belum menjawab'}). Cadangan: {bk}")
    print(f"OK: {name} {cur} -> {new} | restart {label} | menjawab di :{port} | cadangan {bk.name}")


def snapshot_data(src, dst):
    """Salin folder data aplikasi. Basis data SQLite disalin lewat API backup (konsisten walau aplikasi sedang menulis, WAL ikut);
    folder yang bisa dibangun ulang (runtime, logs) dilewati."""
    skip = shutil.ignore_patterns(*DATA_SKIP, "*.sqlite", "*.sqlite-wal", "*.sqlite-shm", "*.db", "*.db-wal", "*.db-shm")
    shutil.copytree(src, dst, ignore=skip, symlinks=True)
    for db in [*src.rglob("*.sqlite"), *src.rglob("*.db")]:
        if any(p in DATA_SKIP for p in db.relative_to(src).parts):
            continue
        out = dst / db.relative_to(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        s = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        d = sqlite3.connect(out)
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
    dst.chmod(0o700)


def restore_data(bk, dst):
    """Kembalikan salinan data. Berkas -wal/-shm milik versi baru dibuang supaya tidak diputar ulang ke basis data lama."""
    for db in [*bk.rglob("*.sqlite"), *bk.rglob("*.db")]:
        live = dst / db.relative_to(bk)
        for extra in (live.with_name(live.name + "-wal"), live.with_name(live.name + "-shm")):
            extra.unlink(missing_ok=True)
    shutil.copytree(bk, dst, dirs_exist_ok=True, symlinks=True)


def apply_libs(a):
    items, _ = collect_brew()
    ok, co, skipped = uc.lib_plan(items)
    if not ok:
        die("tidak ada pustaka usang yang aman diperbarui" + (f" ({len(skipped)} dilewati: {_skip_text(skipped)})" if skipped else ""))
    rows = {i["name"]: i for i in items}
    print(f"rencana: backup -> brew upgrade {len(ok)} pustaka: {', '.join(ok)}")
    if co:
        pairs = ", ".join(f"{p} {rows[p]['from']} -> {rows[p]['to']}" for p in co)
        print(f"  ikut diperbarui (pin dilepas sementara lalu dipasang lagi): {pairs}")
    if skipped:
        print(f"  dilewati {len(skipped)}: {_skip_text(skipped)}")
    if a.dry_run:
        return
    _backup_or_die()
    _log(f"lib:all {len(ok)} pustaka: {' '.join(ok)}" + (f" + pin {' '.join(co)}" if co else ""))
    rc = brew_upgrade(ok, co, label="pustaka")
    if rc:
        sys.exit(rc)


def _skip_text(skipped):
    def one(s):
        if s["reason"] == "blocked":
            return f"{s['name']} (dipakai oleh {', '.join(s['blocked_by'])} yang di-pin, belum ada versi yang dibangun ulang)"
        return f"{s['name']} ({'versi mayor' if s['reason'] == 'major' else 'di-pin'})"

    return "; ".join(one(s) for s in skipped)


# ---- eksekutor brew upgrade bersama: pin, linkage, cleanup, restart layanan, penjaga bind


def started_services():
    out = sh([BREW, "services", "list"]).stdout.splitlines()[1:]
    return {ln.split()[0] for ln in out if len(ln.split()) > 1 and ln.split()[1] == "started"}


def brew_versions():
    """Versi AKTIF tiap formula. Cleanup ditunda selama apply, jadi keg lama masih terdaftar (`mailpit 1.35.1 1.35.0`);
    kolom terakhir bukan versi aktif. Pakai jalur services.brew_versions yang membaca tujuan symlink opt/<formula>."""
    return svcmod.brew_versions()


def outdated_names():
    d = uc.json_from(sh([BREW, "outdated", "--json=v2"]).stdout)
    return {f.get("name") for f in d.get("formulae", [])}


def listeners(name):
    """Alamat dengar TCP proses layanan brew (PID dari launchd sh.brew.<f>). Kosong bila tidak terbaca."""
    r = sh(["/bin/launchctl", "list", f"sh.brew.{name}"])
    m = re.search(r'"PID" = (\d+);', r.stdout or "")
    if not m:
        return set()
    return uc.parse_lsof_listen(sh(["/usr/sbin/lsof", "-nP", "-a", "-p", m.group(1), "-iTCP", "-sTCP:LISTEN", "-Fn"]).stdout)


def linkage_broken(names):
    if not names:
        return set()
    return uc.broken_from_linkage_test(sh([BREW, "linkage", "--test", *sorted(names)]).stdout)


def restart_checked(name, before):
    """Restart lewat jalur lab (plist kustom dipertahankan), lalu pastikan jalan dan bind tidak melebar.
    Mengembalikan (ok, pesan)."""
    svcmod.restart_brew(name)
    time.sleep(5)
    if name not in started_services():
        return False, f"{name}: TIDAK berjalan setelah restart"
    wide = uc.bind_widened(before, listeners(name))
    if not wide:
        return True, f"{name}: restart, berjalan" + (f" ({', '.join(sorted(before))})" if before else "")
    print(f"PERINGATAN KERAS: {name} kini mendengar di {', '.join(wide)} (sebelumnya hanya {', '.join(sorted(before))}). Memulihkan lewat lab ...")
    svcmod.restart_brew(name)
    time.sleep(5)
    wide = uc.bind_widened(before, listeners(name))
    if not wide:
        return False, f"{name}: bind sempat melebar, sudah DIPULIHKAN ke {', '.join(sorted(before))}; periksa config layanan"
    sh([BREW, "services", "stop", name])
    return False, f"{name}: BIND MELEBAR ke {', '.join(wide)} dan tidak bisa dipulihkan; layanan DIHENTIKAN agar tidak terbuka ke LAN"


def brew_upgrade(names, pinned_co, label="paket"):
    """brew upgrade bersama dengan pengaman. Mengembalikan kode keluar: 0 berhasil, EXIT_PARTIAL sebagian, 1 gagal.

    1. pin yang ikut diperbarui dilepas, lalu SELALU dipasang lagi (finally);
    2. HOMEBREW_NO_INSTALL_CLEANUP=1: keg lama tidak dihapus sebelum dependent terbukti sehat;
    3. hasil dinilai dari versi terpasang dan brew outdated, bukan dari kode keluar brew saja;
    4. `brew linkage --test` pada semua dependent terpasang dari yang naik; yang rusak diperbaiki (upgrade/reinstall)
       kecuali di-pin (dilaporkan keras); cleanup hanya bila semua sehat;
    5. layanan berstatus started yang ikut berubah di-restart lewat jalur lab; bind dibandingkan sebelum/sesudah."""
    g = brew_graph()
    started = started_services()
    binds = {n: listeners(n) for n in sorted(started)}
    before = brew_versions()
    env = dict(ENV, HOMEBREW_NO_INSTALL_CLEANUP="1")
    unpinned, problems = [], []
    rc, want = 1, list(names)
    try:
        for p in pinned_co:
            if sh([BREW, "unpin", p]).returncode == 0:
                unpinned.append(p)
            else:
                problems.append(f"{p}: gagal melepas pin, tidak ikut diperbarui")
        want = [*names, *unpinned]
        rc = stream([BREW, "upgrade", *want], env=env)
    finally:
        for p in unpinned:
            if sh([BREW, "pin", p]).returncode != 0:
                print(f"PERINGATAN KERAS: pin {p} GAGAL dipasang lagi. Jalankan: brew pin {p}")
                problems.append(f"{p}: pin gagal dipasang lagi")
    after = brew_versions()
    changed = {n for n, v in after.items() if before.get(n) != v}
    left = sorted(set(want) & outdated_names())
    done = [n for n in want if n in changed]
    print(f"\nHasil brew upgrade (kode keluar {rc}): {len(done)}/{len(want)} {label} naik")
    for n in want:
        print(f"  {n}: {before.get(n, '-')} -> {after.get(n, '-')}" + ("" if n in changed else " (TIDAK berubah)"))
    extra = sorted(changed - set(want))
    if extra:
        print(f"  ikut diperbarui oleh brew ({len(extra)}): " + ", ".join(f"{n} {before.get(n, '-')} -> {after[n]}" for n in extra))
    # Linkage: dependent terpasang (rekursif) dari semua yang berubah, ditambah yang berubah sendiri.
    used_all = g.get("used_by_all", {})
    check = set(changed) | {d for n in changed for d in used_all.get(n, ())}
    check &= set(after)
    broken = linkage_broken(check)
    repaired = set()
    if broken:
        print(f"Linkage rusak setelah upgrade: {', '.join(sorted(broken))}")
        pins = set(sh([BREW, "list", "--pinned"]).stdout.split())
        old = outdated_names()
        for n in sorted(broken):
            if n in pins:
                print(f"PERINGATAN KERAS: {n} di-pin dan linkage-nya rusak. Perbaiki: brew unpin {n} && brew upgrade {n} && brew pin {n}")
                problems.append(f"{n}: rusak dan di-pin")
                continue
            r = stream([BREW, "upgrade" if n in old else "reinstall", n], env=env)
            print(f"  perbaikan {n}: {'upgrade' if n in old else 'reinstall'} -> kode {r}")
            repaired.add(n)
        broken = linkage_broken(check)
        for n in sorted(broken):
            if f"{n}: rusak dan di-pin" not in problems:
                problems.append(f"{n}: linkage masih rusak")
    print(f"Linkage {len(check)} paket: " + ("semua sehat" if not broken else f"RUSAK {', '.join(sorted(broken))}"))
    if not broken and changed:
        sh([BREW, "cleanup", *sorted(changed | repaired)], env=ENV)
        print("Keg lama dibersihkan (brew cleanup) setelah linkage lolos.")
    elif broken:
        print("Keg lama TIDAK dibersihkan supaya program yang masih me-link versi lama tetap jalan.")
    final = brew_versions()
    changed |= {n for n, v in final.items() if after.get(n) != v}
    for v in sorted({phpmod.version_of_formula(n) for n in changed} - {None}):
        # Homebrew mengembalikan www.conf bawaan (TCP 127.0.0.1:9000) saat upgrade PHP; tanpa ini FPM berebut port dan situs 502.
        for step in phpmod.prepare_fpm(v):
            print(f"  FPM {v}: {step}")
    for n in sorted(started & changed):
        ok, msg = restart_checked(n, binds.get(n, set()))
        print(("  " if ok else "  MASALAH: ") + msg)
        if not ok:
            problems.append(msg)
    if left:
        problems.append(f"belum naik: {', '.join(left)}")
    if not done and want:
        print(f"GAGAL: tidak ada {label} yang naik. Cek: brew doctor. Backup ada di ~/MacPanel/backup/staging")
        return 1
    if problems:
        print("SEBAGIAN BERHASIL. Perlu perhatian:")
        for p in problems:
            print(f"  - {p}")
        return EXIT_PARTIAL
    print(f"OK: {len(done)} {label} diperbarui" + (f", {len(extra)} dependent ikut" if extra else ""))
    return 0


def apply_newver(a, t):
    """Pasang seri baru BERDAMPINGAN. Tidak pernah mengganti versi yang sudah ada dan tidak mengubah default."""
    parts = t.split(":", 2)
    if len(parts) != 3:
        die("target versi baru tidak valid")
    src, spec = parts[1], parts[2]
    if src == "mise":
        tool, _, ns = spec.partition("@")
        if tool not in TOOLS or not uc.MISE_SERIES.match(ns):
            die("tool atau seri mise tidak valid")
        if a.dry_run:
            print(f"rencana: mise install {tool}@{ns} (berdampingan; default tidak diubah)")
            return
        _log(f"newver:{tool}@{ns}")
        rc = stream([MISE, "install", f"{tool}@{ns}"])
        if rc:
            die(f"mise install {tool}@{ns} gagal; versi yang ada tidak berubah")
        print(f"OK: {tool} {ns} terpasang berdampingan. Default tidak diubah (lab runtime use {tool} {ns} untuk memakainya).")
        return
    if src == "php":
        items, _ = collect_brew()
        row = next((i for i in items if i["target"] == f"newver:php:{spec}"), None)
        if not row:
            die(f"PHP {spec} bukan seri baru yang tersedia")
        print(f"rencana: backup -> brew upgrade php ({row['from']} -> {row['to']}) -> seri lama dilepas ke php@X.Y -> semua FPM berjalan berdampingan")
        if a.dry_run:
            return
        _backup_or_die()
        _log(f"newver:php:{spec} {row['from']} -> {row['to']}")
        if stream([BREW, "upgrade", "php"]):
            die("brew upgrade php gagal. Versi lama masih di Cellar: brew info php")
        phpmod.rotate(SimpleNamespace(dry_run=False))
        return
    die("sumber versi baru tidak dikenal")


MISE_ATTEST = re.compile(r"attestations? verification failed", re.I)


def mise_hint(text):
    """Saran untuk kegagalan mise yang dikenal. Verifikasi tanda tangan rilis gagal biasanya karena proyeknya mengganti
    identitas penandatangan (mis. pnpm pindah ke rilis GitHub yang ditandatangani dotcom.releases.github.com) dan mise
    versi lama belum mengenalinya. Solusinya memperbarui mise, BUKAN mematikan verifikasi."""
    if MISE_ATTEST.search(text or ""):
        return "SARAN: verifikasi tanda tangan rilis ditolak oleh mise versi ini. Perbarui mise dulu (Pembaruan > Alat > mise, atau: lab update apply mise), lalu ulangi. Jangan mematikan verifikasi."
    return ""


def stream_tee(cmd):
    """Seperti stream(), tetapi keluaran juga dikumpulkan (maks 64 KB terakhir) supaya pesan galat bisa dikenali."""
    p = subprocess.Popen(cmd, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    tail = []
    size = 0
    for ln in p.stdout:
        sys.stdout.write(ln)
        tail.append(ln)
        size += len(ln)
        while size > 65536 and tail:
            size -= len(tail.pop(0))
    return p.wait(), "".join(tail)


def apply_pin(a):
    name, on = a.target, not a.off
    if not re.fullmatch(r"[a-z0-9][a-z0-9@._+-]{0,59}", name):
        die("nama formula tidak valid")
    if name not in set(sh([BREW, "list", "--formula", "-1"]).stdout.split()):
        die(f"{name} tidak terpasang")
    sh([BREW, "pin" if on else "unpin", name], check=True)
    _log(f"{'pin' if on else 'unpin'} {name}")
    print(f"OK: {name} {'di-pin: tidak ikut brew upgrade' if on else 'tidak lagi di-pin'}")


def apply(a):
    t = a.target
    if t.startswith("newver:"):
        return apply_newver(a, t)
    if t == "panel":
        die("MacPanel diperbarui lewat make deploy di repo panel, bukan dari sini")
    if t == "lib:all":
        return apply_libs(a)
    if t.startswith("npm:"):
        return apply_npm(a, t[4:])
    if t.startswith("mise:"):
        tool = t[5:]
        if tool not in TOOLS:
            die("tool mise tidak dikenal")
        if a.dry_run:
            print("dry-run:", MISE, "upgrade", tool)
            return
        rc, text = stream_tee([MISE, "upgrade", tool])
        hint = mise_hint(text) if rc else ""
        if hint:
            print(hint)
        sys.exit(rc)
    if not re.fullmatch(r"[a-z0-9@._+-]+", t):
        die("nama formula tidak valid")
    items, _ = collect_brew()
    p = formula_plan(t, items, getattr(a, "allow_major", False), a.allow_pinned)
    row = p["row"]
    cur, new = row["from"], row["to"]
    co = p["pinned"]
    print(
        f"rencana: backup -> {'unpin -> ' if co else ''}upgrade {t} {cur} -> {new}"
        + (f" (bersama {', '.join(x for x in co if x != t)})" if [x for x in co if x != t] else "")
        + f"{' -> pin lagi' if co else ''} -> cek linkage -> restart layanan yang berubah"
    )
    if row["major"]:
        print(f"PERINGATAN: versi mayor {cur} -> {new}. Baca catatan rilis dulu" + (f": {row['homepage']}" if row.get("homepage") else "."))
    if a.dry_run:
        return
    _backup_or_die()
    _log(f"{t} {cur} -> {new}" + (" (mayor)" if row["major"] else ""))
    rc = brew_upgrade(p["names"], co, label="paket")
    if rc:
        sys.exit(rc)


def formula_plan(t, items, allow_major=False, allow_pinned=False):
    """Rencana upgrade satu formula: {row, names (tanpa pin), pinned (dilepas sementara)}. die() bila tidak boleh.
    `brew upgrade t` juga menaikkan dependensinya yang usang, jadi penjaga pin pustaka berlaku juga di sini."""
    row = next((i for i in items if i["name"] == t and i["source"] == "homebrew"), None)
    if not row:
        die(f"{t} tidak usang (atau tidak terpasang)")
    cur, new = row["from"], row["to"]
    lib = row["kind"] == "lib"
    if lib:
        # Satu pustaka hanya boleh sendiri bila dilewati SEMATA karena versi mayor, dikonfirmasi --allow-major,
        # tidak di-pin, dan tidak diblokir dependent ter-pin. Selain itu tetap lewat lib:all.
        if not allow_major or row.get("skip") != "major":
            die(f"{t} adalah pustaka dependensi: perbarui bersama lewat 'lab update apply lib:all'")
        if row["pinned"]:
            die(f"{t} di-pin: lepas pin dulu di halaman Pembaruan bila memang ingin menaikkan versi mayornya")
        if row.get("blocked_by"):
            # Bentuk tetap (terdaftar di internal/core/errtexts.go) supaya UI bisa menerjemahkannya.
            users = ", ".join(row["blocked_by"])
            die(f"upgrade {t} merusak formula ter-pin tanpa versi pengganti: dipakai oleh {users} yang di-pin, belum ada versi yang dibangun ulang")
    elif row["major"]:
        if row["kind"] != "tool":
            page = {"runtime": "Runtime", "database": "Database", "aplikasi": "Aplikasi"}.get(row.get("action_page", ""), "terkait")
            die(f"{cur} -> {new} berganti versi mayor: tidak otomatis. Tangani di halaman {page} (pasang berdampingan, dump/restore untuk database)")
        if not allow_major:
            die(f"{cur} -> {new} berganti versi mayor: baca catatan rilis, lalu ulangi dengan --allow-major")
    if row["pinned"] and not allow_pinned:
        die(f"{t} di-pin; tambahkan --allow-pinned bila yakin (hanya patch/minor)")
    deps = brew_graph().get("deps_all", {}).get(t, set())
    libs = [i for i in items if i["kind"] == "lib" and i["name"] in deps and i["name"] != t]
    # blocked_by juga pada pustaka skip='major' (ikut dinilai guard_libs): brew upgrade t ikut menaikkannya.
    blocked = [i for i in libs if i.get("skip") == "blocked" or i.get("blocked_by")]
    if blocked:
        die(
            "upgrade "
            + t
            + " ikut menaikkan pustaka yang dipakai formula ter-pin tanpa versi pengganti: "
            + _skip_text([dict(name=i["name"], reason="blocked", blocked_by=i.get("blocked_by", []), used_by=i.get("used_by", [])) for i in blocked])
        )
    co = sorted({p for i in [*libs, row] for p in i.get("with_pinned", [])} | ({t} if row["pinned"] else set()))
    return dict(row=row, names=[] if row["pinned"] else [t], pinned=co, libs=[i["name"] for i in libs])


# ---- rencana transparan dan inventaris (hanya baca)


def plan(a):
    """`lab update plan <target> [--json]`: semua yang akan berubah sebelum konfirmasi. Hanya membaca; `brew upgrade --dry-run`
    tidak mengubah paket terpasang (hanya mengunduh manifes bottle ke cache)."""
    t = a.target
    items, _ = collect_brew() if not t.startswith(("npm:", "mise:")) else ([], set())
    rows = {i["name"]: i for i in items}
    res = dict(target=t, requested=[], dependents=[], pinned=[], restart=[], skipped=[], libs=[], notes=[])

    def ver(n):
        r = rows.get(n)
        return dict(name=n, **{"from": r["from"], "to": r["to"]}) if r else dict(name=n, **{"from": "", "to": ""})

    names, co = [], []
    if t == "lib:all":
        names, co, skipped = uc.lib_plan(items)
        res["skipped"] = skipped
        if not names:
            res["notes"].append("nothing")
    elif t.startswith(("npm:", "mise:", "newver:")) or t == "panel":
        res["notes"].append("simple")
    else:
        if not re.fullmatch(r"[a-z0-9@._+-]+", t):
            die("nama formula tidak valid")
        p = formula_plan(t, items, allow_major=True, allow_pinned=True)
        names, co = p["names"], p["pinned"]
        res["libs"] = p["libs"]
    res["requested"] = [ver(n) for n in names]
    res["pinned"] = [ver(n) for n in co]
    if names:
        r = sh([BREW, "upgrade", "--dry-run", *names])
        dry = uc.parse_dry_run((r.stdout or "") + "\n" + (r.stderr or ""))
        req = {x["name"] for x in res["requested"]}
        res["dependents"] = [d for d in dry["dependents"] if d["name"] not in req and d["name"] not in co]
        # Dependensi usang yang ikut naik bersama formula yang diminta (brew mendaftarnya sebagai 'requested' juga).
        res["dependents"] += [d for d in dry["requested"] if d["name"] not in req and d["name"] not in co and all(d["name"] != x["name"] for x in res["dependents"])]
        if dry["pinned_skipped"]:
            res["notes"].append("pinned-skipped:" + ",".join(dry["pinned_skipped"]))
        if r.returncode:
            res["notes"].append("dry-run-failed")
    touched = {x["name"] for x in res["requested"] + res["pinned"] + res["dependents"]}
    res["restart"] = sorted(started_services() & touched) if touched else []
    if getattr(a, "json", False):
        print(json.dumps(res))
        return
    print(f"Rencana {t}:")
    for k, label in (("requested", "diminta"), ("pinned", "pin dilepas sementara lalu dipasang lagi"), ("dependents", "ikut diperbarui oleh brew")):
        if res[k]:
            print(f"  {label}: " + ", ".join(f"{x['name']} {x['from']} -> {x['to']}" for x in res[k]))
    if res["skipped"]:
        print(f"  dilewati: {_skip_text(res['skipped'])}")
    print(f"  restart layanan: {', '.join(res['restart']) or '-'}")


def inventory(a):
    """`lab update inventory [--json]`: semua paket Homebrew terpasang (formula + cask), hanya baca."""
    info = uc.json_from(sh([BREW, "info", "--json=v2", "--installed"]).stdout)
    leaves = set(sh([BREW, "leaves"]).stdout.split())
    sl = sh([BREW, "services", "list"]).stdout
    svc = pkgmod.services_names(sl)
    pins = set(sh([BREW, "list", "--pinned"]).stdout.split())
    items = uc.inventory_items(info, svc, leaves, pins)
    # Kolom aksi tab Terpasang: boleh dihapus, alasan terkunci, dan link ke halaman Aplikasi (lab pkg menghitung ulang saat eksekusi).
    pkgmod.annotate(items, info, started=pkgmod.services_started(sl), svc_names=svc, leaves=leaves, pins=pins)
    r = sh([BREW, "autoremove", "--dry-run"])
    orphans = pkgmod.parse_autoremove((r.stdout or "") + "\n" + (r.stderr or ""))[:200]
    if getattr(a, "json", False):
        counts = {k: sum(1 for i in items if i["kind"] == k) for k in uc.INV_KINDS}
        print(json.dumps(dict(checked=int(time.time()), items=items, counts=counts, autoremove=orphans)))
        return
    for i in items:
        flags = " ".join(x for x in ("PIN" if i["pinned"] else "", "usang" if i["outdated"] else "", "otomatis" if not i["on_request"] else "") if x)
        used = f" dipakai oleh: {', '.join(i['used_by'][:5])}" if i["kind"] == "lib" and i["used_by"] else ""
        print(f"{i['name']:28} {i['version']:16} {i['kind']:8} {flags}{used}")
