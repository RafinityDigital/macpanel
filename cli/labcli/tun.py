"""Cakupan "Semua aplikasi" (TUN): sisi TANPA root. Menyusun skrip pasang yang dijalankan pemilik dengan sudo, membaca keadaan, dan menulis permintaan.

Modul ini dan panel tidak pernah menjadi root. Yang berjalan sebagai root hanya tunroot/tun.sh dan salinan mihomo yang sidik jarinya dipatok di PINS,
keduanya di folder milik root. Satu-satunya jalan ke sana adalah berkas box/request: satu baris perintah tetap plus alamat IP server VPN
(lihat parse_request di tun.sh). Akun, password, dan nama server tidak pernah dikirim: TUN hanya meneruskan ke port SOCKS koneksi di 127.0.0.1.

UDP (link): 1 = ikut lewat koneksi, hanya bila terbukti membawanya; 0 = ditolak; 2 = WARP memakai terowongan penuhnya sendiri (warpfull).

Batas waktu percobaan, pengembalian rute, dan penahanan mode ketat ditegakkan di sisi root, bukan di sini: semuanya tetap jalan walau panel mati.
"""

import contextlib
import hashlib
import ipaddress
import json
import os
import plistlib
import secrets
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

from labcli import mihomo, proxyacct, warp, warpfull
from labcli import proxysrc as P

SRC = Path(__file__).with_name("tunroot")
DIR = Path("/Library/MacPanelTun")
LABEL = "com.macminiops.tun"
PLIST = f"/Library/LaunchDaemons/{LABEL}.plist"
ROOT_UID = 0
TRIAL_S = 180
MAX_EP = 32
STALE_S = 30
VERSION = "1.19.35"
# macOS -> (SHA-256 paket Homebrew, SHA-256 bin/mihomo di dalamnya). Diperbarui bersama rilis MacPanel, sesudah aturannya diuji dengan versi itu.
PINS = {
    "27": ("69ea635a71b952d7d91787d234346012c02fc343993bc20109c64b799e3ac6d9", "e98f360d6862318c198f439a6680653cadb55feb30378e79064123cc791c1b65"),
    "26": ("fc7b4b6fad9e6687ffbefb46be97c2cd194fa8bacd0d5f8fdbc838291555be98", "3a1a23641d66e62cbbe07ed03ab81ecb5e2b5ab7d5e3ad34c24c8fbad20c4dad"),
    "15": ("277d03bcf9dec4dc30b38758b52dd9d1a0025935695066de14340043bd8a712a", "39c660a7563c32e232634e3293b01fb7337370a35ede4a83191af9fa14c3810f"),
}
FAKE_NET = ipaddress.ip_network("198.18.0.0/15")

NOTE = warp.STATE_DIR / "tun-setup.json"  # penyiapan ulang selagi menyala: yang sedang berjalan, atau yang gagal menyalakannya lagi. Dibaca juga oleh internal/warp/outage.go
SETUP_S = 900  # detik; penyiapan ulang yang lebih lama dari ini pasti sudah terputus
LOOKS, LOOK_S = 3, 4  # sesudah disiapkan ulang, percobaannya dilihat sekian kali berjarak sekian detik sebelum dipertahankan
MESSAGE_S = 600  # detik pesan hasil percobaan tampil di panel
ACTIVE = ("starting", "trial", "on", "held")
STATES = (*ACTIVE, "off", "waiting", "failed")
# Alasan dari tun.sh dan dari preflight(). Panel menerjemahkannya lewat katalog galat (err.tun.<kode>).
WHY_TEXT = {
    "absent": "cakupan Semua aplikasi belum disiapkan di Mac ini",
    "outdated": "bagian root-nya dari versi lama; jalankan lagi penyiapannya",
    "unloaded": "bagian root-nya tidak berjalan sesudah dihentikan darurat; jalankan lagi penyiapannya atau mulai ulang Mac",
    "no_answer": "bagian root-nya tidak menjawab; tidak ada yang berubah",
    "warp_mode": "Cloudflare WARP tidak dalam mode Proxy, jadi keduanya akan berebut rute; ganti dulu mode WARP ke Proxy",
    "fake_ip": "DNS di jaringan ini menjawab dengan alamat pengganti (198.18.x.x) yang hanya dikenal router; nyalakan DNS terenkripsi dulu (tab DNS, atau `lab doh on`)",
    "health": "koneksi yang dipilih tidak bisa keluar ke internet",
    "no_network": "tidak ada rute internet di Mac ini",
    "other_vpn": "VPN lain sedang memegang rute internet Mac ini; matikan dulu",
    "process_unseen": "macOS tidak memberi tahu aplikasi pemilik sambungan, jadi Tailscale dan VPN Anda tidak bisa dikecualikan dengan aman",
    "fence": "rute penahan mode ketat tidak bisa dipasang",
    "tun_failed": "antarmuka TUN tidak bisa dibuat",
    "tailscale_moved": "rute Tailscale ikut berubah",
    "no_internet": "internet tidak jalan lewat koneksi ini",
    "crash": "program TUN berhenti sendiri",
    "dead": "koneksi yang dipilih tidak menjawab",
    "untrusted": "berkas bagian root berubah atau bukan milik root; jalankan lagi penyiapannya",
    "interrupted": "terhenti karena Mac atau layanannya dimulai ulang",
    "emergency": "dihentikan darurat dari Terminal",
    "carries": "semua aplikasi masih keluar lewat koneksi ini; matikan proxy dulu, baru hapus koneksinya",
    "tailscale_lost": "Tailscale terputus selama WARP memegang semua lalu lintas, jadi akses jarak jauh akan hilang; dibatalkan",
    "busy": "Semua aplikasi sedang menyala; matikan proxy dulu",
    "setup": "penyiapan ulangnya gagal",
    "setup_wait": "koneksi yang dipakai sedang tidak menjawab, jadi Semua aplikasi tidak bisa dinyalakan lagi sesudah disiapkan ulang; tunggu sampai pulih, atau matikan proxy dulu",
    "remote_lost": "Tailscale terputus sesudah disiapkan ulang, jadi akses jarak jauh akan hilang",
}
NOW_OFF = "Semua aplikasi sekarang MATI dan aplikasi di Mac ini keluar tanpa proxy; sebabnya: {reason}"


def fail(code):
    return P.SourceError(WHY_TEXT[code])


# ------------------------------------------------------------------ skrip root


def _part(name, over):
    fields = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "DIR": str(DIR),
        "PLIST": PLIST,
        "LABEL": LABEL,
        "TRIAL": str(TRIAL_S),
        "GRACE": str(warp.GUARD_GRACE),
        "PROBE": "15",
        "FUSE": "15",
        "SETTLE": "10",
        "HANG": "90",
        "VERSION": VERSION,
        "LOCAL": mihomo.BIN,
        **over,
    }
    text = (SRC / name).read_text(encoding="utf-8").rstrip("\n")
    for k, v in fields.items():
        text = text.replace(f"@{k}@", v)
    return text


def daemon_plist(folder=None):
    """Mulai saat boot, tetapi tun.sh langsung selesai bila belum pernah dikonfirmasi. Permintaan baru membangunkannya lewat WatchPaths."""
    d = str(folder or DIR)
    return {
        "Label": LABEL,
        "ProgramArguments": ["/bin/bash", f"{d}/tun.sh", "run"],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "WatchPaths": [f"{d}/box/request"],
        "ThrottleInterval": 5,
        "ExitTimeOut": 30,
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": "/dev/null",
    }


def script(kind, **over):
    """Teks skrip untuk pemilik: "install" (memuat ketiga skrip root di dalamnya) atau "remove"."""
    if kind == "remove":
        return _part("remove.sh", over) + "\n"
    body = _install(over)
    return body.replace("@REV@", _digest(body))


def _install(over):
    inner = {f"{n.upper()}_SH": _part(f"{n}.sh", over) for n in ("tun", "stop", "remove")}
    pins = "\n".join(f"  {v}) BOTTLE={b} BIN={x} ;;" for v, (b, x) in PINS.items())
    xml = plistlib.dumps(daemon_plist(over.get("DIR"))).decode().rstrip("\n")
    return _part("install.sh", {**over, "PINS": pins, "PLIST_XML": xml, **inner}) + "\n"


def _digest(body):
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def revision():
    """Penanda isi skrip pasang; berbeda dari yang terpasang berarti bagian root-nya perlu disiapkan ulang."""
    return _digest(_install({}))


# ------------------------------------------------------------------ keadaan


def _read(name):
    try:
        with open(DIR / name, encoding="utf-8") as f:
            return f.read(4096)
    except (OSError, UnicodeDecodeError):
        return ""


def raw_status():
    """status.json dari sisi root, atau None bila tidak terpasang. Isi yang tidak dikenal tidak diteruskan."""
    try:
        d = json.loads(_read("box/status.json"))
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("state") not in STATES:
        return None
    num = lambda k: d[k] if isinstance(d.get(k), int) and not isinstance(d.get(k), bool) else 0  # noqa: E731
    out = {k: num(k) for k in ("port", "left", "since", "beat", "link")}
    out |= {"state": d["state"], "reason": str(d.get("reason", "")), "strict": d.get("strict") is True, "answers": d.get("answers") is not False}
    return out | {"nonce": str(d.get("nonce", "")), "changed": str(d.get("changed", "")), "kept": d.get("kept") is True}


def _expired(st):
    """Pesan percobaan yang gagal atau habis waktunya hilang sendiri. Mode yang sudah dipertahankan lalu gagal, dan jaringan yang belum kembali, tidak."""
    told = st["state"] == "failed" or (st["state"] == "off" and st["reason"] not in ("", "stopped"))
    return told and not st["kept"] and not st["changed"] and time.time() - st["since"] > MESSAGE_S


def _silent(st):
    return abs(time.time() - st.get("beat", time.time())) > STALE_S


def _after_move(sleep=time.sleep):
    """Keadaan sesudah perpindahan yang sedang berjalan selesai. Macet = galat, bukan dilewati diam-diam."""
    st = raw_status()
    for _ in range(100):
        if not st or st["state"] != "starting" or _silent(st):
            break
        sleep(0.5)
        st = raw_status()
    if st and st["state"] == "starting":
        raise fail("no_answer")
    return st


def loaded():
    return P._run(["/bin/launchctl", "print", f"system/{LABEL}"]).returncode == 0


def active(st=None):
    """Lalu lintas semua aplikasi sedang lewat TUN (atau ditahan olehnya)."""
    st = st or raw_status()
    return bool(st) and st["state"] in ACTIVE


def carrying():
    """Mode yang sudah dipertahankan: pindah koneksi ikut memindahkan semua aplikasi (sync)."""
    st = raw_status()
    return bool(st) and st["state"] in ("on", "held", "waiting")


def in_the_way():
    """Koneksi lama yang mati ikut menahan uji koneksi lain: pagar mode ketat berdiri tanpa inti, atau WARP mode penuh macet selagi memegang rutenya."""
    st = raw_status()
    if not st or (st["link"] != 2 and st["state"] != "held"):
        return False
    return P.outside() is False if st["state"] != "held" else st["link"] == 2 or st["reason"] not in ("", "dead")  # "dead" selain WARP: intinya masih jalan


def uses(port):
    """Koneksi di port ini sedang dipakai cakupan Semua aplikasi, atau sedang ditunggu pulih."""
    st = raw_status()
    return bool(st) and st["state"] in (*ACTIVE, "waiting") and st["port"] == port


def need_free(port):
    if uses(port):
        raise fail("carries")


def source_of(port, reg=None):
    if port == warp.PROXY_PORT:
        return "warp"
    return next((i for i, s in (reg or P.load())["sources"].items() if s["port"] == port), None) if port else None


def status():
    st = raw_status()
    if st is None:
        return {"installed": False, "state": "absent", "trial": TRIAL_S}
    st.pop("nonce")
    beat = st.pop("beat")
    st["udp"] = st.pop("link") in (1, 2)
    if _expired(st):
        st |= {"state": "off", "reason": ""}
    st["state"] = "unknown" if st["state"] in (*ACTIVE, "waiting") and abs(time.time() - beat) > STALE_S else st["state"]
    return {"installed": True, **st, "source": source_of(st["port"]), "outdated": _read("version").strip() != revision(), "loaded": loaded(), "trial": TRIAL_S, "folder": str(DIR)}


# ------------------------------------------------------------------ permintaan


def tailscale_hosts(run=None):
    """Alamat perangkat dan relay yang sedang dipakai Tailscale. Koneksi terpilih bisa lewat Tailscale, jadi sambungannya tidak boleh pindah rute."""
    from labcli.netcheck import ENV
    from labcli.tailscale import find_cli

    exe = find_cli()
    if not exe:
        return []

    def ask(*argv):
        try:
            return json.loads((run or subprocess.run)([exe, *argv], env=ENV, capture_output=True, text=True, timeout=8).stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            return {}

    st = ask("status", "--json")
    out = [(p.get("CurAddr") or "").rpartition(":")[0].strip("[]") for p in (st.get("Peer") or {}).values()]
    home = (st.get("Self") or {}).get("Relay")
    for r in (ask("debug", "derp-map").get("Regions") or {}).values() if home else ():
        if r.get("RegionCode") == home:
            out += [n.get(k, "") for n in r.get("Nodes") or [] for k in ("IPv4", "IPv6")]
    return [x for x in out if x]


def endpoints(sid, reg):
    """Alamat IP publik server VPN koneksi ini; yang sedang dipakai lebih dulu. Hanya untuk jalan langsung di luar TUN (cegah lingkaran)."""
    s = reg["sources"].get(sid) or {}
    hosts = []
    if s.get("kind") == "custom":
        hosts = [s["host"]]
    elif s.get("kind") == "proxy":
        doc, now = mihomo.load_doc(sid), mihomo.current(mihomo.snapshot(), sid)
        hosts = [x["proxy"]["server"] for x in sorted(mihomo.usable(doc), key=lambda x: x["key"] not in (now, s.get("pick")))]
    found = proxyacct.resolve(hosts[: MAX_EP * 2])
    out = []
    for h in dict.fromkeys(hosts[: MAX_EP * 2]):
        for a in map(ipaddress.ip_address, found.get(h, [])):
            text = a.exploded
            if a.is_global and not a.is_multicast and (a.version == 4 or text[0] in "23") and text not in out:
                out.append(text)
    out = out[: MAX_EP // 2]
    for h in tailscale_hosts():
        try:
            a = ipaddress.ip_address(h)
        except ValueError:
            continue
        if a.is_global and not a.is_multicast and (a.version == 4 or a.exploded[0] in "23") and a.exploded not in out:
            out.append(a.exploded)
    return out[:MAX_EP]


def request_text(act, port=0, strict=False, eps=(), nonce=None, now=None, link=0):
    head = f"v2 {nonce or secrets.token_hex(8)} {int(now or time.time())} {act} {int(port)} {int(bool(strict))} {int(link)}"
    return "\n".join([head, *(f"ep {e}" for e in eps), "end"]) + "\n"


def _write(text):
    """Isi berkas yang sudah disediakan root. Tidak pernah membuat berkas atau mengikuti symlink; foldernya harus milik root."""
    box = DIR / "box"
    try:
        if box.is_symlink() or box.stat().st_uid != ROOT_UID:
            raise fail("untrusted")
        fd = os.open(box / "request", os.O_WRONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "wb") as f:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
                raise fail("untrusted")
            f.truncate(0)
            f.write(text.encode())
    except OSError:
        raise fail("no_answer") from None


def send(act, port=0, strict=False, eps=(), wait=50, sleep=time.sleep, link=0, then=None):
    """Kirim satu permintaan dan tunggu keadaan sesudahnya. `then` dijalankan sesudah permintaannya tertulis, sebelum menunggu. Tidak ada jawaban sama sekali dalam 15 detik = no_answer."""
    nonce = secrets.token_hex(8)
    _write(request_text(act, port, strict, eps, nonce, link=link))
    if then:
        then()
    for i in range(wait * 2):
        st = raw_status()
        if st and st["nonce"] == nonce and st["state"] != "starting":
            return st
        if i == 30 and not (st and st["nonce"] == nonce):
            break
        if act == "off" and nonce not in _read("box/request"):  # berkasnya hanya satu; permintaan lain yang datang bersamaan tidak boleh menelan perintah mati
            _write(request_text("off", nonce=nonce))
        sleep(0.5)
    raise fail("no_answer")


def need_ready():
    st = status()
    if not st["installed"]:
        raise fail("absent")
    if st["outdated"]:
        raise fail("outdated")
    if not st["loaded"]:
        raise fail("unloaded")
    return st


def _looked_up():
    """Alamat satu situs menurut DNS macOS; kosong bila DNS tidak menjawab."""
    try:
        return {a[4][0] for a in socket.getaddrinfo("www.gstatic.com", 443, socket.AF_INET, socket.SOCK_STREAM)}
    except OSError:
        return set()


def _names_are_fake():
    return any(ipaddress.ip_address(x) in FAKE_NET for x in _looked_up())


def _startable(run=None, dead="dead"):
    """(id, port) koneksi yang dipilih, sesudah dipastikan bisa membawa semua aplikasi. `dead` = alasan bila koneksinya tidak menjawab."""
    info = warp.warp_info(run)
    sid, port = warp.active_source(run)
    if sid is None:
        raise warp.WarpError(warp.NONE_CHOSEN)
    if sid == "warp":
        port = warp.PROXY_PORT
        if info["state"] != "connected":
            raise fail(dead)
    else:
        if info["cli"] and info["mode"] != "proxy":
            raise fail("warp_mode")
        if not warp.egress_info(run)["proxy_alive"]:
            raise fail(dead)
    if _names_are_fake():
        raise fail("fake_ip")
    return sid, port


def trial(run=None):
    """Mulai percobaan. Pemeriksaan di sini hanya supaya alasannya jelas; sisi root memeriksa ulang yang menentukan."""
    st = need_ready()
    if st["state"] in ACTIVE:
        return st
    sid, port = _startable(run)
    if sid == "warp":
        return _trial_warp(run)
    st = send("trial", port, warp.is_strict(), endpoints(sid, P.load()), link=_udp_link(sid, port))
    return _tried(st)


def _udp_link(sid, port):
    """1 bila koneksinya terbukti membawa UDP, selain itu 0."""
    reg = P.load()
    if (reg["sources"].get(sid) or {}).get("kind") != "proxy":
        with contextlib.suppress(P.SourceError):
            P.own_dns(sid, reg["sources"].get(sid) or {})
        return int(warpfull.carries_udp(port))
    with contextlib.suppress(P.SourceError):
        mihomo.apply(reg)
    if warpfull.carries_udp(port):
        return 1
    # Terbukti 2026-12-24: berkasnya sudah mengizinkan UDP, tetapi mihomo yang berjalan masih memakai isi lama.
    with contextlib.suppress(P.SourceError):
        mihomo.reload()
    return int(warpfull.carries_udp(port))


def _tried(st):
    if st["state"] != "trial":
        raise fail(st["reason"] if st["reason"] in WHY_TEXT else "no_answer")
    return st


def _trial_warp(run=None):
    """WARP memakai terowongan penuhnya sendiri. Apa pun yang gagal, WARP kembali ke mode Proxy."""
    remote = warpfull.tailscale_online()
    try:
        warpfull.begin(run)
        st = _tried(send("trial", warp.PROXY_PORT, warp.is_strict(), endpoints("warp", P.load()), link=2, then=lambda: warpfull.up(run)))
        if remote and not warpfull.wait_tailscale():
            raise fail("tailscale_lost")
        if warp._carries_sysproxy(run):  # port proxy WARP tidak ada lagi; semua aplikasi sudah lewat terowongannya
            warp.sysproxy_off(run)
        return raw_status() or st
    except warp.WarpError:
        with contextlib.suppress(warp.WarpError):
            send("off")
        warpfull.restore(run)
        raise


def keep():
    st = send("confirm")
    if st["state"] not in ("on", "held"):
        raise fail("no_answer")
    _forget()
    sync()  # koneksi atau mode ketat bisa saja diganti selama percobaan
    return st


def off(run=None):
    """Aman dipanggil kapan saja, juga bila tidak terpasang atau sudah mati. Penyiapan ulang yang sedang berjalan tidak akan menyalakannya lagi."""
    _forget()
    return _halt(run)


def _halt(run=None):
    """WARP dikembalikan paling akhir, juga bila sisi root tidak menjawab."""
    try:
        return _off()
    finally:
        warpfull.restore(run)


def _off():
    st = raw_status()
    if st is None or (st["state"] == "off" and st["reason"] in ("", "stopped") and not st["changed"]):
        return st
    if st["state"] in ("off", "failed") and not loaded():
        return st
    # Sudah mati tetapi masih membawa pesan (gagal, waktunya habis): permintaan ini yang membersihkannya, juga dari peringatan panel.
    st = send("off")
    if st["state"] != "off":
        raise fail("no_answer")
    return st


def sync(run=None, udp=False):
    """Koneksi terpilih atau mode ketat berubah: sesuaikan yang sudah dikonfirmasi. Selama percobaan atau saat mati tidak ada yang dikirim.
    udp=True: server di koneksi yang sama berganti, jadi kemampuan UDP-nya diperiksa lagi."""
    st = _after_move()
    if not st or st["state"] not in ("on", "held", "waiting"):
        return False
    sid, port = warp.active_source(run)
    strict = warp.is_strict()
    if sid is None:
        return False
    same = port == st["port"]
    link = 2 if sid == "warp" else st["link"] if same and not udp else _udp_link(sid, port)
    if same and strict == st["strict"] and link == st["link"]:
        return False
    was, then = st["link"], None
    if link == 2 and was != 2:
        warpfull.begin(run)
        then = lambda: warpfull.up(run)  # noqa: E731
    elif was == 2 and link != 2:
        then = lambda: warpfull.restore(run)  # noqa: E731
    send("set", port, strict, endpoints(sid, P.load()), link=link, then=then)
    return True


LATE_S = 30  # uji berkala sisi root yang dimulai lewat koneksi lama (sampai 12 detik), lalu satu putaran uji berikutnya (15 detik)


def follow(sleep=time.sleep):
    """sync() sesudah koneksi lain dipilih. Galat bila tidak sampai menyala di sana, supaya yang memanggil kembali ke koneksi lama."""
    if not sync():
        return False
    st = raw_status()
    for _ in range(LATE_S * 2):  # mode ketat: hasil "mati" milik koneksi LAMA bisa baru dibaca sesudah pindah, dan hilang pada uji berikutnya
        if not st or (st["state"], st["reason"]) != ("held", "dead"):
            break
        sleep(0.5)
        st = raw_status()
    if not st or st["state"] != "on":
        raise fail(st["reason"] if st and st["reason"] in WHY_TEXT else "no_answer")
    return True


# ------------------------------------------------------------------ menyiapkan ulang selagi menyala
#
# install.sh menghentikan yang lama dan selalu berakhir mati. Bila tadinya menyala, di sinilah ia dinyalakan lagi; bila tidak bisa, itu dikatakan
# dengan tegas dan terus terlihat di panel. Jawaban perintahnya saja tidak cukup: browser di Mac ini terputus saat rutenya berpindah.


def _note():
    try:
        d = json.loads(NOTE.read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and isinstance(d.get("at"), (int, float)) else {}


def _forget():
    NOTE.unlink(missing_ok=True)


def setting_up():
    """Sedang disiapkan ulang, dan proses yang akan menyalakannya lagi masih hidup."""
    n = _note()
    if not isinstance(n.get("pid"), int) or time.time() - n["at"] > SETUP_S:
        return False
    try:
        os.kill(n["pid"], 0)
    except (OSError, OverflowError):
        return False
    return True


def shown():
    """Keadaan untuk panel: status(), kecuali sisi root hanya bisa berkata "mati" padahal sedang disiapkan ulang atau gagal menyala lagi."""
    st, n = status(), _note()
    if not n or st["state"] in (*ACTIVE, "waiting"):
        return st
    if setting_up():
        return st | {"state": "starting", "reason": ""}
    if st["state"] == "unknown":
        return st
    return st | {"state": "failed", "reason": n.get("why") or "interrupted", "kept": True, "since": int(n["at"])}


def _was_on(act):
    """Menyala dan sudah dipastikan, jadi harus menyala lagi sesudah disiapkan ulang. Selagi menyala, sisanya ditolak SEBELUM ada yang dihentikan:
    menghapus, percobaan yang belum dipastikan, dan koneksi yang tidak akan bisa menyala lagi (mode ketat yang sedang menahan akan terbuka)."""
    st = raw_status()
    if not st or st["state"] not in (*ACTIVE, "waiting"):
        return False
    kept = act == "setup" and st["state"] in ("on", "held", "waiting")
    if _silent(st):  # yang macet justru harus bisa dipasang ulang
        return kept
    if not kept:
        raise fail("busy")
    if st["state"] != "on" or not st["answers"]:
        raise fail("setup_wait")
    _startable(dead="setup_wait")
    return True


def _calm():
    """Tepat sesudah dipasang, launchd menjalankan layanannya sekali tanpa permintaan (permintaan yang tiba saat itu bisa terlewat), dan DNS bisa diam
    beberapa detik karena rutenya baru berpindah."""
    end = time.monotonic() + 40
    while time.monotonic() < end and ("pid = " in P._run(["/bin/launchctl", "print", f"system/{LABEL}"]).stdout or not _looked_up()):
        time.sleep(1)


def _back_on(remote):
    """Nyalakan lagi lewat jalan yang sama dengan tombolnya: percobaan, dilihat beberapa kali, lalu dipertahankan. Biasanya browser pengguna yang
    melihatnya; di sini tidak ada, jadi Tailscale (`remote`) yang membuktikan akses jarak jauh masih ada. False bila pengguna mematikannya di tengah jalan."""
    try:
        _calm()
        if not _note():
            return False
        trial()
        for _ in range(LOOKS):
            time.sleep(LOOK_S)
            st = raw_status()
            if not _note() or not st or st["state"] != "trial" or not st["answers"]:
                raise fail(st["reason"] if st and st["reason"] in WHY_TEXT else "dead")
        if remote and not warpfull.wait_tailscale():
            raise fail("remote_lost")
        keep()
    except warp.WarpError as e:
        if _note():
            raise _now_off(e) from None
        _halt()
        return False
    return True


def _now_off(e):
    with contextlib.suppress(warp.WarpError):  # percobaan yang tidak dipertahankan tetap mati sendiri
        _halt()
    warp.save_state({"at": int(time.time()), "why": next((k for k, v in WHY_TEXT.items() if v == str(e)), "setup")}, NOTE)
    return P.SourceError(NOW_OFF.format(reason=e))


def root_cmd(a, run=subprocess.run):
    """Pasang atau hapus bagian root. Password hanya lewat stdin sudo."""
    from labcli.firewall import EXIT_BAD_PASSWORD, check_sudo_password, read_password_stdin

    pw = None
    if a.password_stdin:
        pw = read_password_stdin()
        if not check_sudo_password(pw):
            print("lab: password sudo salah", file=sys.stderr)
            return EXIT_BAD_PASSWORD
    on = _was_on(a.act)
    remote = on and warpfull.tailscale_online()
    if on:
        warp.save_state({"at": int(time.time()), "pid": os.getpid()}, NOTE)
    try:
        _as_root(a.act, pw, run)
    except P.SourceError as e:
        st = raw_status()
        if on and not (st and st["state"] in (*ACTIVE, "waiting")):
            raise _now_off(e) from None
        if on:  # gagal sebelum yang lama dihentikan
            _forget()
        raise
    on = on and _back_on(remote)
    _forget()
    if a.act == "remove":
        print("OK: Semua aplikasi dihapus dari Mac ini")
    else:
        print(f"OK: Semua aplikasi siap dan menyala lagi lewat {warp.source_name()}" if on else "OK: Semua aplikasi siap dan masih mati")
    return 0


def _as_root(act, pw, run):
    """Skripnya diberikan utuh lewat argumen bash, bukan lewat berkas: berkas di folder akun biasa bisa diganti program lain tepat sebelum dijalankan
    root. Skripnya sendiri tidak mendapat stdin."""
    text = "exec </dev/null\n" + script("install" if act == "setup" else "remove")
    sudo = ["sudo"] if pw is None else ["sudo", "-S", "-p", ""]
    r = run([*sudo, "/bin/bash", "-c", text], input=None if pw is None else pw + "\n", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = (r.stdout or "").strip()
    if r.returncode:
        last = (out.splitlines() or [f"kode {r.returncode}"])[-1]
        raise P.SourceError(last.removeprefix("BATAL: ").replace(pw or "\0", "***"))


def tun_cmd(a):
    try:
        if a.act in ("setup", "remove"):
            return root_cmd(a)
        if a.act == "status":
            print(json.dumps(shown(), ensure_ascii=False))
        elif a.act == "script":
            print(script(a.kind), end="")
        elif a.act == "guard":
            r = warpfull.guard_once()
            if sys.stdout.isatty():
                print(r)
        elif a.act == "trial":
            print(f"OK: percobaan berjalan; mati sendiri dalam {trial()['left'] or TRIAL_S} detik bila tidak dipertahankan (lab tun keep)")
        elif a.act == "keep":
            keep()
            print("OK: semua aplikasi keluar lewat koneksi yang dipilih, juga sesudah Mac dimulai ulang")
        else:
            st = off()
            print("OK: cakupan Semua aplikasi mati")
            if st and st["changed"]:
                print("PERINGATAN: rute atau DNS Mac berbeda dari sebelum dinyalakan; periksa jaringan Anda")
        return 0
    except warp.WarpError as e:
        print("lab:", e, file=sys.stderr)
        return 1
