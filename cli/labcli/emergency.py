"""macpanel public emergency: one switch for every public address at once. The .lab addresses stay open to this Mac and to Tailscale.

    maint  visitors get the maintenance page (nginx). The tunnels stay, so nothing changes about the addresses.
    cut    the tunnels stop as well, also the one of the webhook address: no request from the internet reaches this Mac anymore.
    off    as before. An address with a time limit does not come back; the others do, a temporary one with a new name.

The level is kept twice: in guard.json, where waf.py reads it for the page, and in a small file next to the state of the tunnels (publicdomain.py). The stricter of the
two counts, so a damaged file never opens a site. What starts a tunnel looks at it first: every command, `macpanel public resume`, and the processes that launchd runs.
"""

import contextlib
import fcntl
import http.client
import time

from labcli import nginx, pages, public, undo, waf
from labcli import publicdomain as D
from labcli.core import die

LOCK_S = 15  # for another `macpanel waf`: whoever wants everything closed must not wait for a command that hangs
SHOWN_S = 6  # nginx needs a moment to load its configuration, longer with many sites


@contextlib.contextmanager
def turn():
    """waf.locked() with an end."""
    waf.DIR.mkdir(parents=True, exist_ok=True)
    with (waf.DIR / ".lock").open("w") as f:
        end = time.time() + LOCK_S
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() >= end:
                    raise D.Problem("perintah WAF lain belum selesai") from None
                time.sleep(0.1)
        yield


def tell_nginx(level, at):
    """Save the level in guard.json and load the page, or take it away. "" or the reason why not; nothing has changed then."""
    if not nginx.NGINX_CONF.exists():
        return "nginx belum terpasang"
    try:
        with turn():
            s = waf.load()
            s["urgent"] = {"level": level, "at": at}
            return waf.apply(s, always=True)
    except (OSError, D.Problem) as e:
        return str(e)


def page_on():
    """Whether nginx was told to show the page. With an nginx.conf of one's own it never is, and then there is nothing to take away either."""
    try:
        return pages.URGENT in (waf.DIR / "http.conf").read_text()
    except OSError:
        return False


def answer(port):
    """What a visitor gets at that listener now: the status code, None when nobody listens, 0 without a proper answer. The page that checks browsers (attackpage.py) is a
    503 as well, and none that closes the site."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        c.request("GET", "/", headers={"User-Agent": "panel-probe", "X-Forwarded-Proto": "https"})
        r = c.getresponse()
        return 0 if r.getheader("X-MacPanel-Check") else r.status
    except ConnectionRefusedError:
        return None
    except (OSError, http.client.HTTPException):
        return 0
    finally:
        c.close()


def still_shown():
    """The sites whose listener does not give the maintenance page. `nginx -s reload` says nothing about that: it also succeeds when nginx keeps its old configuration."""
    left = {n: port for p in public.CONF_DIR.glob("public-*.conf") if (port := public.listens_on(n := p.stem[len("public-") :]))}
    end = time.time() + SHOWN_S
    while True:
        left = {n: port for n, port in left.items() if answer(port) not in (None, 403, 503)}
        if not left or time.time() >= end:
            return sorted(left)
        time.sleep(0.3)


def open_sites(level):
    """What is open now, or comes back when `cut` ends."""
    rows = [r for r in public.status_rows() if not public.waiting(r["site"]) and (level != "cut" or r["forever"])]
    return [{"site": r["site"], "url": r["url"], "kind": r["kind"], "forever": r["forever"]} for r in rows]


def maint():
    before = D.emergency()
    at = before["at"] if before["level"] == "maint" and before["at"] else int(time.time())
    lost = (D.noted() or {"lost": []})["lost"]
    why = tell_nginx("maint", at)
    if why:
        die(f"halaman perawatan tidak bisa dipasang, jadi tidak ada yang berubah: {why}. Bila mendesak, putuskan semuanya: macpanel public emergency cut")
    D.note_level("maint", at)
    failed = reconnect(lost) if before["level"] == "cut" else {}
    shown = still_shown()
    if shown:
        die(f"halaman perawatan belum tampil di {', '.join(shown)}. Bila mendesak, putuskan semuanya: macpanel public emergency cut")
    print("OK: semua alamat publik menampilkan halaman perawatan, juga situs yang dibuka sesudah ini")
    if failed:
        die(not_back(failed))


def cut():
    """Goes on to the end once it has begun, whatever fails on the way and whoever stops waiting: half of it would leave sites open."""
    now = int(time.time())
    before, note = D.emergency(), D.noted()
    at = before["at"] if before["level"] == "cut" and before["at"] else now
    lost, unsaved = {*note["lost"]} if note and note["level"] == "cut" else set(), ""
    with undo.uninterrupted():
        try:
            why = tell_nginx("cut", at)
        except SystemExit:
            why = "nginx tidak selesai"
        if why:
            print(f"PERINGATAN: halaman perawatan tidak bisa dipasang, tetapi pemutusan diteruskan: {why}")
        lost |= public.limited()
        try:
            D.note_level("cut", at, lost)  # from here on nothing starts, and the processes of the tunnels stop by themselves
        except OSError as e:
            unsaved = e.strerror or str(e)
        more, left = public.halt()
        if more - lost:
            lost |= more
            with contextlib.suppress(OSError):
                D.note_level("cut", at, lost)
    say_lost(lost)
    if left:
        die(f"belum berhenti: {', '.join(left)}. Yang lain sudah diputus. Coba lagi: macpanel public emergency cut")
    if unsaved and why:
        die(f"semua tunnel sudah berhenti, tetapi mode daruratnya tidak bisa disimpan, jadi alamatnya bisa terbuka lagi sendiri: {unsaved}")
    print("OK: semua alamat publik diputus, termasuk alamat webhook")


def off():
    before = D.emergency()
    if not before["level"]:
        print("OK: mode darurat memang tidak menyala")
        return
    lost = (D.noted() or {"lost": []})["lost"]
    why = tell_nginx("", 0)
    if why and page_on():
        die(f"mode darurat tetap menyala, karena halaman perawatan tidak bisa dilepas: {why}")
    D.note_level("")
    if D.emergency()["level"]:
        die(f"mode darurat tetap menyala, karena pengaturannya tidak bisa diubah: {why}")
    failed = reconnect(lost) if before["level"] == "cut" else {}
    print("OK: mode darurat dimatikan, situs publik terbuka lagi")
    if failed:
        die(not_back(failed))


def reconnect(lost):
    """Start the tunnels again after `cut` and say what became of each address. {site: why not}"""
    back, failed = public.come_back()
    for n, url in back.items():
        if url:
            print(f"OK: {n} tersambung lagi di {url}")
        else:
            print(f"PERINGATAN: {n} masih menyambung; alamat barunya muncul sendiri begitu tersambung")
    say_lost(lost)
    for n, why in failed.items():
        print(f"PERINGATAN: {n} belum kembali: {why}")
    if "webhook" in back or any(public.is_fixed(public.read_state(n)) for n in back):
        public.tell_connected()
    return failed


def not_back(failed):
    return f"belum kembali: {', '.join(sorted(failed))}. MacPanel mencobanya lagi sendiri tiap beberapa menit"


def say_lost(lost):
    for n in sorted(lost):
        print(f"PERINGATAN: {n} tidak dibuka lagi, karena alamatnya punya batas waktu. Buka lagi dari halaman situsnya bila masih perlu")


def status(as_json):
    now, note = D.emergency(), D.noted()
    d = {**now, "open": open_sites(now["level"]), "lost": note["lost"] if note and now["level"] == "cut" else [], "hook": bool(D.load()["hook"])}
    if as_json:
        print(public.dump(d))
        return
    print({"": "mode darurat: mati", "maint": "mode darurat: pengunjung melihat halaman perawatan", "cut": "mode darurat: semua alamat publik diputus"}[d["level"]])
    for r in d["open"]:
        print(f"{r['site']:20}{'tetap' if r['kind'] == 'fixed' else 'sementara':>11}  {r['url'] or '(alamat baru)'}")
    for n in d["lost"]:
        print(f"{n:20}{'hilang':>11}")


def emergency(a):
    if a.level == "status":
        return status(a.json)
    try:
        return {"maint": maint, "cut": cut, "off": off}[a.level]()
    except D.Problem as e:
        die(str(e))
    except OSError as e:
        die(f"mode darurat tidak bisa disimpan: {e.strerror or e}")
