"""The domain of the owner at Cloudflare: login, the one tunnel, and the DNS records that point to it. `macpanel public` builds the fixed addresses on top of this.

- Everything is in DIR (0700, files 0600). cloudflared gets DIR as its HOME, so ~/.cloudflared, where a tunnel of the owner may live, is never read or written.
- cert.pem holds an API token and tunnel.json the secret of the tunnel. Neither may reach stdout, a log, an argument, or an error message.
- A DNS record is only ever deleted when it is a CNAME to exactly <id of our tunnel>.cfargotunnel.com, and never overwritten.
- Every name that was requested stays in `names` until its record is known to be gone. So a command that was killed halfway still leaves a trace, and what
  the token may not delete is shown to the owner.

The emergency mode of `macpanel public emergency` is read here as well, below everything that can start a tunnel.
"""

import base64
import contextlib
import fcntl
import http.client
import json
import os
import plistlib
import re
import secrets
import select
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from labcli import launchd, nameservers
from labcli.core import HOME, LABBIN, OPS, UID, active_tlds, sh

CLOUDFLARED = "/opt/homebrew/bin/cloudflared"
DIR = HOME / ".config/macminiops/public/domain"
API = "https://api.cloudflare.com/client/v4"
API_S = 15
DOH = ("https://cloudflare-dns.com/dns-query", "https://1.1.1.1/dns-query")  # the second one is for a Mac whose own DNS does not work
DOH_S = 4
LOGIN_LABEL = "com.macminiops.public-login"
LOGIN_S = 15 * 60
LINK_S = 25  # cloudflared prints the link at once; it needs no network for it
START_S = 10  # launchd has the process of a job there well within this
WAIT_S = 100  # for another command that is changing the same things
NO_OPEN = "/var/empty"  # PATH of the login: cloudflared runs `open` to show the link on the screen of this Mac, and does not find it here
HOOK = "hook"
HOST = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")  # one level: the free certificate of Cloudflare covers no more
DOMAIN = re.compile(r"([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")
UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
HEX = re.compile(r"[0-9a-f]{32}")
TOKEN_BLOCK = re.compile(r"-----BEGIN ARGO TUNNEL TOKEN-----\s*([A-Za-z0-9+/=\s]+?)\s*-----END ARGO TUNNEL TOKEN-----")
LINK = re.compile(r"https://dash\.cloudflare\.com/argotunnel\?[A-Za-z0-9%&=_.~+/:-]+")
ROUTED = re.compile(r"(?:Added CNAME )?(\S+) (?:which will route to this tunnel|is already configured to route to your tunnel|updated to route to your tunnel)")
BLANK = {"domain": "", "nameservers": [], "tunnel": "", "name": "", "old": [], "names": [], "hook": 0, "trouble": "", "note": ""}
TROUBLE_TEXT = {
    "cert": "Cloudflare menolak login yang tersimpan. Login lagi",
    "tunnel": "Cloudflare menolak kredensial tunnel ini. Login lagi",
}
LOST = "kredensial Cloudflare hilang atau rusak. Login lagi"
DAMAGED = "berkas pengaturan domain rusak. Putuskan domainnya, lalu isi lagi"
OFFLINE = "Cloudflare tidak bisa dihubungi. Periksa internet Mac ini, lalu coba lagi"
SETTINGS = OPS / "nginx/guard/guard.json"  # written by waf.py
LEVELS = ("", "maint", "cut")  # of the emergency mode, from open to closed
OPEN = {"level": "", "at": 0}
CUT = "semua alamat publik sedang diputus (mode darurat). Buka lagi dulu: macpanel public emergency off"


class Problem(Exception):
    """The reason for the user, without secrets."""


class ApiError(Exception):
    """kind: denied (the token may not do this), gone, offline, other."""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


# ---------------------------------------------------------------- files


def folder():
    DIR.mkdir(parents=True, exist_ok=True)
    for d in (DIR.parent, DIR):
        os.chmod(d, 0o700)
    return DIR


def put(name, text):
    """Replace a file at once, 0600 from its first byte."""
    tmp = folder() / f".{name}.{os.getpid()}"
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(text)
    os.replace(tmp, DIR / name)


def get(name):
    """A JSON object from DIR, or None when it is missing or damaged."""
    try:
        d = json.loads((DIR / name).read_text())
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def load():
    """The state, with every field of the right kind also after someone edited the file; `damaged` when there is a file that says nothing useful."""
    raw = get("domain.json")
    st = {**BLANK, "damaged": raw is None and (DIR / "domain.json").exists()}
    if raw is None:
        return st
    texts = lambda k, rx: [x for x in raw.get(k) or [] if isinstance(x, str) and rx.fullmatch(x)] if isinstance(raw.get(k), list) else []
    if isinstance(raw.get("domain"), str) and DOMAIN.fullmatch(raw["domain"]):
        st["domain"] = raw["domain"]
    st["damaged"] = not st["domain"]
    st["nameservers"], st["names"], st["old"] = texts("nameservers", DOMAIN), texts("names", DOMAIN), texts("old", UUID)
    st["tunnel"] = raw["tunnel"] if UUID.fullmatch(str(raw.get("tunnel"))) else ""
    st["hook"] = raw["hook"] if type(raw.get("hook")) is int and raw["hook"] > 0 else 0
    st["trouble"] = raw["trouble"] if raw.get("trouble") in TROUBLE_TEXT else ""
    for k in ("name", "note"):
        st[k] = raw[k][:300] if isinstance(raw.get(k), str) else ""
    return st


def save(st):
    put("domain.json", json.dumps({k: st[k] for k in BLANK}))


@contextlib.contextmanager
def _short():
    fd = os.open(folder(), os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def update(**change):
    """Change a few fields. The tunnel process writes too, while a command is busy. After `domain remove` a late write must not bring the domain back."""
    if not (DIR / "domain.json").exists():
        return load()
    with _short():
        st = load()
        if not st["damaged"]:
            st.update(change)
            save(st)
        return st


def remember(name):
    return update(names=sorted({*load()["names"], name}))


def forget(name):
    return update(names=[n for n in load()["names"] if n != name])


# ---------------------------------------------------------------- the emergency mode


def valid_level(d):
    """{"level", "at"} of one record; None when it says nothing that can be used."""
    if not isinstance(d, dict) or not isinstance(d.get("level"), str) or d["level"] not in LEVELS:
        return None
    at = d.get("at")
    return {"level": d["level"], "at": at if type(at) is int and 0 <= at < 10**11 else 0}


def noted():
    """The second record of the emergency mode, apart from the settings of the WAF: a damaged guard.json must not open what was closed. None when there is none,
    which means that the mode is off. One that cannot be read counts as the strictest level. lost: the sites whose address had a time limit."""
    try:
        d = json.loads((DIR.parent / "emergency").read_text())
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError, RecursionError):
        d = None
    lost = d.get("lost") if isinstance(d, dict) else None
    return {**(valid_level(d) or {"level": "cut", "at": 0}), "lost": [n for n in lost if isinstance(n, str) and HOST.fullmatch(n)] if isinstance(lost, list) else []}


def note_level(level, at=0, lost=()):
    """Write that record; without a level it goes away."""
    f = DIR.parent / "emergency"
    if not level:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(f.parent, 0o700)
    tmp = f.with_name(f".emergency.{os.getpid()}")
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as w:
            w.write(json.dumps({"level": level, "at": at, "lost": sorted(lost)}))
            w.flush()
            os.fsync(w.fileno())  # a power cut must not leave an empty file, or none
        os.replace(tmp, f)
    finally:
        tmp.unlink(missing_ok=True)


def stricter(mine):
    """The mode in force. mine: what guard.json says. When that cannot be used the second record decides, and without one everything counts as cut."""
    note = noted()
    got = valid_level(mine) or note or {"level": "cut", "at": 0}
    worst = max((got, note or OPEN), key=lambda r: LEVELS.index(r["level"]))
    return {"level": worst["level"], "at": worst["at"]}


def emergency():
    """The mode in force: {"level", "at"}."""
    try:
        d = json.loads(SETTINGS.read_text())
    except (OSError, ValueError, RecursionError):
        d = {}
    return stricter(d.get("urgent", OPEN) if isinstance(d, dict) else OPEN)


def cut():
    """No tunnel may run now."""
    return emergency()["level"] == "cut"


def told_to_stop():
    """The same for a process that asks twice a second: only the small file, which is written before the tunnels are stopped."""
    return (noted() or OPEN)["level"] == "cut"


_held = [0]


@contextlib.contextmanager
def busy(wait=None):
    """One command at a time for everything that touches the domain, its tunnel, and its fixed addresses."""
    if _held[0]:
        yield
        return
    DIR.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(DIR.parent / "domain.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        end = time.time() + (WAIT_S if wait is None else wait)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() >= end:
                    raise Problem("perintah lain sedang mengubah alamat tetap. Coba lagi sebentar lagi") from None
                time.sleep(0.1)
        _held[0] += 1
        try:
            yield
        finally:
            _held[0] -= 1
    finally:
        os.close(fd)


# ---------------------------------------------------------------- credentials


def read_cert(path=None):
    """What `cloudflared tunnel login` left: the zone, the account, and the API token. None when it is missing or unusable."""
    try:
        blocks = TOKEN_BLOCK.findall(Path(path or DIR / "cert.pem").read_text())
        d = json.loads(base64.b64decode("".join(blocks[0].split()))) if len(blocks) == 1 else {}
        zone, account, token = d["zoneID"], d["accountID"], d["apiToken"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    ok = HEX.fullmatch(str(zone)) and HEX.fullmatch(str(account)) and re.fullmatch(r"[!-~]{16,}", str(token)) and not d.get("endpoint")
    return {"zone": zone, "account": account, "token": token} if ok else None


def read_tunnel():
    """The credentials file of the tunnel, or None."""
    d = get("tunnel.json")
    return d if d and UUID.fullmatch(str(d.get("TunnelID"))) and d.get("TunnelSecret") and d.get("AccountTag") else None


def clean(text):
    """Output of cloudflared for a message: without credentials, links, and anything else that is long enough to be a secret."""
    cert, tun = read_cert(), read_tunnel()
    for s in (cert and cert["token"], tun and str(tun["TunnelSecret"])):
        if s:
            text = text.replace(s, "…")
    text = re.sub(r"https?://\S+", "…", text)
    text = re.sub(r"[A-Za-z0-9+/=_-]{37,}", "…", text)
    return " ".join(text.split())[-200:]


def condition(st):
    """(state, message) as in the status."""
    if st["damaged"]:
        return "broken", DAMAGED
    if not st["domain"]:
        return "none", ""
    if st["trouble"]:
        return "broken", st["note"] or TROUBLE_TEXT[st["trouble"]]
    if not st["tunnel"]:
        return "login", st["note"]
    tun = read_tunnel()
    return ("ready", "") if read_cert() and tun and tun["TunnelID"] == st["tunnel"] else ("broken", st["note"] or LOST)


def need_ready():
    st = load()
    state, why = condition(st)
    if state == "none":
        raise Problem("belum ada domain. Isi dulu: macpanel public domain set DOMAIN")
    if state == "login":
        raise Problem("domain belum terhubung ke Cloudflare. Login dulu: macpanel public domain login")
    if state == "broken":
        raise Problem(why)
    if not Path(CLOUDFLARED).exists():
        raise Problem("Cloudflare Tunnel belum terpasang (macpanel app install cloudflared)")
    return st


# ---------------------------------------------------------------- API


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # the token must not follow to another host


def api(method, path, cert, **query):
    url = f"{API}/{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
    req = urllib.request.Request(url, method=method, headers={"Authorization": f"Bearer {cert['token']}", "Accept": "application/json", "User-Agent": "macpanel"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay()).open(req, timeout=API_S) as r:
            d = json.loads(r.read(1 << 22))
    except urllib.error.HTTPError as e:
        e.close()
        raise ApiError({401: "denied", 403: "denied", 404: "gone"}.get(e.code, "offline" if e.code >= 500 else "other")) from None
    except (OSError, http.client.HTTPException):
        raise ApiError("offline") from None
    except ValueError:
        raise ApiError("other") from None
    if not isinstance(d, dict) or d.get("success") is not True:
        raise ApiError("other")
    return d.get("result")


def records(cert, **want):
    """The DNS records of the zone that match exactly. The filter is applied once more here: a server that ignores it must not lead to a wrong deletion."""
    got = api("GET", f"zones/{cert['zone']}/dns_records", cert, per_page=100, **{f"{k}.exact": v for k, v in want.items()})
    rows = [r for r in got if isinstance(r, dict)] if isinstance(got, list) else []
    return [r for r in rows if all(str(r.get(k, "")).lower() == v for k, v in want.items())]


def ours(st, r):
    return r.get("type") == "CNAME" and str(r.get("content")) in {f"{i}.cfargotunnel.com" for i in (st["tunnel"], *st["old"]) if i}


def erase(st, cert, name):
    """Delete our own records at that name; what belongs to someone else stays."""
    for r in records(cert, name=name):
        if ours(st, r) and HEX.fullmatch(str(r.get("id"))):
            try:
                api("DELETE", f"zones/{cert['zone']}/dns_records/{r['id']}", cert)
            except ApiError as e:
                if e.kind != "gone":
                    raise


def drop(name):
    """True when no record of ours is left at that name. False when Cloudflare did not allow it or could not be reached: the name then stays in `names`."""
    cert = read_cert()
    if not cert:
        return False
    try:
        erase(load(), cert, name)
    except ApiError:
        return False
    forget(name)
    return True


def unused(st, used):
    return [n for n in st["names"] if n not in used]


def tidy(used):
    """Try once more to delete the records that nobody uses anymore. Stops at the first that does not work: the next one would not either."""
    for n in unused(load(), used):
        if not drop(n):
            return


def announced(name):
    """Whether the public DNS knows this name: True, False, or None when nobody could be asked. Over HTTPS and not through the DNS of this Mac: that would remember
    the empty answer, and the address would stay unreachable here after everybody else can open it."""
    for url in DOH:
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode({'name': name, 'type': 'A'})}", headers={"Accept": "application/dns-json", "User-Agent": "macpanel"})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=DOH_S) as r:
                d = json.loads(r.read(1 << 16))
        except (OSError, ValueError, http.client.HTTPException):
            continue
        if isinstance(d, dict) and d.get("Status") in (0, 3):  # 3 = there is no such name; anything else is a problem of the resolver
            rows = d.get("Answer")
            return any(isinstance(r, dict) and r.get("type") in (1, 28) for r in rows) if isinstance(rows, list) else False
    return None


# ---------------------------------------------------------------- cloudflared


def flared(*args, secs=60):
    """Run `cloudflared tunnel ...` with our certificate and without any config file of the owner in /etc or /usr/local/etc."""
    put("empty.yml", "{}\n")
    cmd = [CLOUDFLARED, "tunnel", "--config", str(DIR / "empty.yml"), "--origincert", str(DIR / "cert.pem"), *args]
    try:
        r = subprocess.run(cmd, env=child_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=secs)
    except subprocess.TimeoutExpired:
        raise Problem(OFFLINE) from None
    except OSError:
        raise Problem("Cloudflare Tunnel belum terpasang (macpanel app install cloudflared)") from None
    return r.returncode, r.stdout + r.stderr


def child_env(path="/usr/bin:/bin"):
    return {"PATH": path, "HOME": str(DIR), "NO_AUTOUPDATE": "true", "TUNNEL_GRACE_PERIOD": "5s", "TUNNEL_DISABLE_PATH_NORMALIZATION": "true"}


def refused(out):
    """cloudflared says that the token is not accepted (cfapi.ErrUnauthorized, or the text of the API)."""
    return re.search(r"unauthorized|authentication error|invalid access token", out, re.I) is not None


def route(name):
    """Point one name to our tunnel. The record is only added: cloudflared runs without its overwrite option, and what is there already is looked at first."""
    st, cert = need_ready(), read_cert()
    known = name in st["names"]
    taken = f"{name} sudah dipakai catatan DNS lain, dan catatan itu tidak diubah. Pilih nama lain"
    try:
        if any(not ours(st, r) for r in records(cert, name=name)):
            raise Problem(taken)
    except ApiError:
        pass  # not allowed to look, or no connection: Cloudflare itself refuses a name that exists
    remember(name)
    rc, out = flared("route", "dns", st["tunnel"], name)
    if rc:
        # Cloudflare said no, so there is no new record. Known names stay: that one can be our own, still pointing to a tunnel from before.
        if not known and (refused(out) or "Failed to add route" in out):
            forget(name)
        if re.search(r"already exists|\bcode: 8105[0-9]\b", out):
            raise Problem(taken)
        if refused(out):
            update(trouble="cert", note="")
            raise Problem(TROUBLE_TEXT["cert"])
        raise Problem(f"catatan DNS {name} gagal dibuat: {clean(out)}")
    m = ROUTED.search(out)
    made = m[1].rstrip(".").lower() if m else ""
    if made == name:
        return
    if not made:
        with contextlib.suppress(ApiError):
            if any(ours(st, r) for r in records(cert, name=name)):
                return
        raise Problem(f"catatan DNS {name} tidak bisa dipastikan sudah dibuat: {clean(out)}")
    # The certificate belongs to another zone: Cloudflare puts that zone behind the name, <name>.<other zone>.
    forget(name)
    if DOMAIN.fullmatch(made):
        remember(made)
        drop(made)
    update(trouble="cert", note="")
    raise Problem(f"login itu untuk domain lain, sehingga catatannya menjadi {made}. Login lagi dan pilih {st['domain']}")


def create():
    """Make the tunnel. cloudflared writes the secret to tunnel.json; its --output json would print a token, so the ID is read from that file."""
    (DIR / "tunnel.json").unlink(missing_ok=True)
    name = f"macpanel-{secrets.token_hex(3)}"
    rc, out = flared("create", "--credentials-file", str(DIR / "tunnel.json"), name)
    with contextlib.suppress(OSError):
        os.chmod(DIR / "tunnel.json", 0o600)  # cloudflared makes it 0400
    tun = read_tunnel()
    if rc or not tun:
        if refused(out):
            (DIR / "cert.pem").unlink(missing_ok=True)
            raise Problem(TROUBLE_TEXT["cert"])
        raise Problem(f"tunnel gagal dibuat: {clean(out)}")
    return tun["TunnelID"], name


# ---------------------------------------------------------------- the domain


def valid(text):
    """The domain as it is stored. Names that can never be at Cloudflare are refused here, with the reason."""
    d = text.strip().rstrip(".").lower()
    if any(d == t or d.endswith("." + t) for t in active_tlds()):
        raise Problem(f"{d} hanya nama lokal di Mac ini. Isi domain yang terdaftar di internet, misalnya contoh.com")
    if len(d) > 180 or not DOMAIN.fullmatch(d):
        raise Problem("domain tidak valid. Isi domain utamanya saja, misalnya contoh.com atau contoh.co.id")
    return d


def set_domain(text, used):
    d = valid(text)
    st = load()
    if st["domain"] and st["domain"] != d and (st["tunnel"] or used or st["names"] or read_cert()):
        raise Problem(f"domain {st['domain']} masih dipakai. Putuskan dulu: macpanel public domain remove --yes")
    state, ns = nameservers.look_up(d)
    if state == "unregistered":
        raise Problem(f"{d} belum terdaftar. Beli atau daftarkan dulu domainnya")
    if state == "other":
        raise Problem(f"{d} belum memakai Cloudflare. Nameserver sekarang: {', '.join(ns)}. Tambahkan domainnya di Cloudflare, lalu ganti nameserver di tempat membelinya")
    if state == "inside":
        raise Problem(f"{d} bukan domain utama atau belum punya nameserver. Isi domain utamanya, misalnya contoh.com")
    if state == "silent":
        raise Problem(f"nameserver {d} tidak menjawab. Periksa domainnya di Cloudflare dan di tempat membelinya")
    if state != "cloudflare":
        raise Problem(f"nameserver {d} tidak bisa diperiksa. Periksa internet Mac ini, lalu coba lagi")
    if st["domain"] != d:
        stop_login()
        st = {**BLANK}
    save({**st, "domain": d, "nameservers": ns})
    return d


# ---------------------------------------------------------------- login


def lc(*a):
    return sh(["/bin/launchctl", *a])


def running(label):
    """The job is registered and its process is alive."""
    r = lc("print", f"gui/{UID}/{label}")
    return r.returncode == 0 and re.search(r"^\s*state = running\s*$", r.stdout, re.M) is not None


def stop(label):
    target = f"gui/{UID}/{label}"
    if not lc("print", target).returncode:
        lc("bootout", target)
        launchd.wait_gone(lc, target, tries=60)


def job(label, act, log, **keys):
    """The definition of a job that runs `macpanel public <act>`. Without ProcessType=Background: macOS would run every fixed address on the efficiency cores."""
    out = str(DIR / log)
    return plistlib.dumps({"Label": label, "ProgramArguments": [LABBIN, "public", act], "RunAtLoad": True, "StandardOutPath": out, "StandardErrorPath": out, **keys})


def link():
    """The login that is waiting for the owner now: {url, expires}."""
    d = get("login.json") or {}
    url, end = d.get("url"), d.get("expires")
    if not isinstance(url, str) or not LINK.fullmatch(url) or type(end) is not int or end <= time.time() or not running(LOGIN_LABEL):
        return {"url": "", "expires": 0}
    return {"url": url, "expires": end}


def end_login():
    for n in ("login.json", "login.plist"):
        (DIR / n).unlink(missing_ok=True)
    shutil.rmtree(DIR / ".cloudflared", ignore_errors=True)


def stop_login():
    stop(LOGIN_LABEL)
    end_login()


def start_login():
    """The link for the owner; "" when nothing has to be approved (anymore). A login that is waiting already is given back as it is."""
    with busy():
        st = load()
        state, why = condition(st)
        if state == "none" or st["damaged"]:
            raise Problem(why or "belum ada domain. Isi dulu: macpanel public domain set DOMAIN")
        if not Path(CLOUDFLARED).exists():
            raise Problem("Cloudflare Tunnel belum terpasang (macpanel app install cloudflared)")
        if state == "ready":
            return ""
        end = (get("login.json") or {}).get("expires")
        if type(end) is not int or end <= time.time() or not running(LOGIN_LABEL):
            stop_login()
            update(note="")
            put("login.json", json.dumps({"url": "", "expires": int(time.time()) + LOGIN_S}))
            (DIR / "login.log").unlink(missing_ok=True)
            put("login.log", "")  # launchd would make it readable for everybody
            put("login.plist", job(LOGIN_LABEL, "_login", "login.log", KeepAlive=False).decode())
            r = launchd.bootstrap(lc, f"gui/{UID}", DIR / "login.plist")
            if r.returncode:
                stop_login()
                raise Problem("login gagal dimulai: " + (r.stderr or r.stdout).strip()[-200:])
    # Not inside busy(): with a certificate that is still good, the job goes on to the tunnel at once.
    begin, seen = time.time(), False
    while time.time() < begin + LINK_S:
        now = link()
        if now["url"]:
            return now["url"]
        st = load()
        if condition(st)[0] == "ready":
            return ""
        alive = running(LOGIN_LABEL)
        seen = seen or alive
        # launchd says "spawn scheduled" for a moment before the process is there: that is not a login that has ended.
        if st["note"] or (not alive and (seen or time.time() > begin + START_S)):
            break
        time.sleep(0.2)
    raise Problem(load()["note"] or "cloudflared tidak memberi tautan login. Coba lagi")


def approve():
    """Wait in the background until the owner has approved the link in any browser. cloudflared then writes cert.pem to its HOME."""
    end = (get("login.json") or {}).get("expires")
    end = end if type(end) is int else time.time() + LOGIN_S
    shutil.rmtree(DIR / ".cloudflared", ignore_errors=True)  # with a certificate there, cloudflared does nothing
    p = subprocess.Popen([CLOUDFLARED, "tunnel", "login"], env=child_env(NO_OPEN), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def bye(*_):
        finish(p)
        sys.exit(0)

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    text, shown = "", False
    assert p.stdout is not None
    try:
        while p.poll() is None or select.select([p.stdout], [], [], 0)[0]:
            if time.time() >= end:
                raise Problem("login tidak disetujui dalam 15 menit. Mulai lagi")
            if select.select([p.stdout], [], [], 0.5)[0]:
                chunk = os.read(p.stdout.fileno(), 65536)
                if not chunk:
                    p.wait()
                    break
                text = (text + chunk.decode(errors="replace"))[-20000:]
                m = LINK.search(text)
                if m and not shown and text[m.end() : m.end() + 1].isspace():  # the whole link has arrived
                    put("login.json", json.dumps({"url": m[0], "expires": int(end)}))
                    shown = True
    finally:
        finish(p)
        if get("login.json"):  # without cloudflared the link is dead: gone before anyone can read how the login ended
            put("login.json", json.dumps({"url": "", "expires": int(end)}))
    got = DIR / ".cloudflared/cert.pem"
    if not read_cert(got):
        # cloudflared asks a limited number of times whether the link was approved, so it can stop before our own limit.
        raise Problem("login tidak selesai. Mulai lagi" if shown else f"cloudflared tidak memberi tautan login: {clean(text)}")
    os.chmod(got, 0o600)
    os.replace(got, DIR / "cert.pem")


def finish(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=8)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def zone_name(cert, domain):
    """The domain that the certificate is for: its name, "" when it is another one without a known name, None when the token may not tell."""
    offline = False
    try:
        z = api("GET", f"zones/{cert['zone']}", cert)
        if isinstance(z, dict) and z.get("name"):
            return str(z["name"]).lower()
    except ApiError as e:
        offline = e.kind == "offline"
    try:
        names = [str(r.get("name", "")).lower() for r in records(cert)]  # each one ends in the name of its zone
    except ApiError as e:
        if offline and e.kind == "offline":
            raise Problem(OFFLINE) from None
        return None
    return None if not names else domain if any(n == domain or n.endswith("." + domain) for n in names) else ""


def connect():
    """From a certificate to a tunnel. True when the tunnel is a new one, so that every name has to be pointed to it again."""
    st, cert = load(), read_cert()
    if not cert:
        raise Problem(LOST)
    z = zone_name(cert, st["domain"])
    if z is not None and z != st["domain"]:
        (DIR / "cert.pem").unlink(missing_ok=True)
        raise Problem(f"login itu untuk domain lain{f' ({clean(z)})' if z else ''}. Login lagi dan pilih {st['domain']}")
    tun = read_tunnel()
    if tun and st["trouble"] != "tunnel" and tun["AccountTag"] == cert["account"] and st["tunnel"] in ("", tun["TunnelID"]):
        update(tunnel=tun["TunnelID"], trouble="", note="")
        return False
    tid, name = create()
    old = [i for i in dict.fromkeys([*st["old"], st["tunnel"]]) if i and i != tid]
    update(tunnel=tid, name=name, old=old, trouble="", note="")
    return True


# ---------------------------------------------------------------- the end


def remove():
    """Delete our records, our tunnels, and then the credentials. Returns what the owner has to delete in the dashboard of Cloudflare. When there is no
    connection nothing is thrown away, so that it can be tried again."""
    st, cert, tun = load(), read_cert(), read_tunnel()
    ids = [i for i in dict.fromkeys([st["tunnel"], *st["old"], tun["TunnelID"] if tun else ""]) if i]
    st = {**st, "old": ids}
    left, names = [], list(st["names"])
    if cert:
        try:
            for i in ids:  # also records that the state does not know about, such as after its file was damaged
                names += [str(r.get("name", "")).lower() for r in records(cert, content=f"{i}.cfargotunnel.com") if ours(st, r)]
        except ApiError as e:
            if e.kind == "offline":
                raise Problem(OFFLINE) from None
        for n in dict.fromkeys(names):
            try:
                erase(st, cert, n)
            except ApiError as e:
                if e.kind == "offline":
                    raise Problem(OFFLINE) from None
                left.append(n)
    else:
        left = names
    for i in ids:
        try:
            if not cert:
                raise ApiError("denied")
            api("DELETE", f"accounts/{cert['account']}/cfd_tunnel/{i}", cert, cascade="true")  # the same call as `cloudflared tunnel delete -f`
        except ApiError as e:
            if e.kind == "offline":
                raise Problem(OFFLINE) from None
            if e.kind != "gone":
                left.append(f"tunnel {st['name'] if i == st['tunnel'] and st['name'] else i}")
    shutil.rmtree(DIR, ignore_errors=True)
    return left
