"""macpanel dns: dnsmasq from files owned by root (SEC-8). The side WITHOUT root.

`sudo brew services start dnsmasq` runs a program and a configuration from the Homebrew folder as root, while a normal account can change both.
`macpanel dns lock` moves them to /Library/MacPanelDNS: the program is a copy, the configuration is written by dnsroot/apply.sh from arguments that are
checked there, and every change needs the Mac password. `macpanel dns unlock` brings the Homebrew service back.

Neither this module nor the panel ever becomes root. Other modules (domain, securedns, dnscheck, uninstall) ask locked() and request change();
that is why this module imports none of them.
"""

import hashlib
import ipaddress
import json
import os
import plistlib
import re
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

from labcli.core import ENV, PROG, active_tlds

SRC = Path(__file__).with_name("dnsroot")
DIR = Path("/Library/MacPanelDNS")
DAEMONS = Path("/Library/LaunchDaemons")
LABEL = "com.macminiops.dnsmasq"
OLD_LABELS = ("sh.brew.dnsmasq", "homebrew.mxcl.dnsmasq")  # current Homebrew, older Homebrew
OPT = Path("/opt/homebrew/opt/dnsmasq")
CONF = Path(os.environ.get("MACPANEL_DNSMASQ_CONF", "/opt/homebrew/etc/dnsmasq.conf"))
CONF_D = Path("/opt/homebrew/etc/dnsmasq.d")
DOH_CONF = CONF_D / "macminiops-doh.conf"  # encrypted DNS forwarding while not locked
DOH_PORT = 5053  # dnscrypt-proxy, started by `macpanel doh on`
RESOLVERS = Path(os.environ.get("MACPANEL_RESOLVER_DIR", "/etc/resolver"))
FIREWALL = "/usr/libexec/ApplicationFirewall/socketfilterfw"
TS_EXES = ("/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
TAILNET = ipaddress.ip_network("100.64.0.0/10")
LOOPBACK = "127.0.0.1"
PORT = 53
WAIT_S = 15  # launchd delays a process that lived for less than 10 seconds
ROOT_UID = 0
ROOT_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
LOCK = "/var/run/macpanel-dns.lock"

# Reasons from dnsroot/*.sh (BATAL[code] detail) and from this module. The panel translates them with the lab.dnslock.* dictionary.
WHY_TEXT = {
    "root": "bagian ini harus dijalankan dengan sudo",
    "busy": "perubahan dnsmasq yang lain masih berjalan; tunggu sebentar, lalu ulangi",
    "folder": "folder program root bukan milik root atau bisa ditulis akun lain: {a} (jadikan milik root:wheel dengan izin 755, lalu ulangi)",
    "missing": "dnsmasq dari Homebrew belum terpasang; jalankan dulu: brew install dnsmasq",
    "binary": "program dnsmasq dari Homebrew tidak dikenali; pasang ulang dengan: brew reinstall dnsmasq",
    "library": "dnsmasq ini memakai pustaka di luar macOS ({a}), jadi tidak bisa dikunci; pasang ulang dengan: brew reinstall dnsmasq",
    "write": "tidak bisa menulis {a}",
    "args": "nilai untuk dnsmasq tidak diterima: {a}",
    "address": "alamat {a} tidak ada di Mac ini sekarang. Bila Tailscale mati, nyalakan dulu; bila alamatnya berubah, perbarui di Sistem > DNS (macpanel dns lock)",
    "refused": "dnsmasq menolak konfigurasi itu; yang berjalan tidak berubah",
    "offline": "nama internet tidak terjawab lewat dnsmasq sekarang, jadi hasilnya tidak bisa diuji; tidak ada yang berubah. Ulangi saat internet tersambung",
    "launchd": "macOS menolak menjalankan dnsmasq yang baru; semuanya dikembalikan seperti semula",
    "silent": "sesudah diganti, dnsmasq tidak menjawab {a}; semuanya dikembalikan seperti semula",
    "stopped": "dihentikan di tengah jalan; semuanya dikembalikan seperti semula",
    "stuck": "dnsmasq tidak menjawab dan tidak bisa dikembalikan otomatis; mulai ulang Mac, atau periksa dengan: macpanel sys dns",
    "gone": "berkas untuk kembali ke cara lama tidak ada: {a}; jalankan macpanel dns lock dulu",
    "old_silent": "layanan dnsmasq dari Homebrew tidak menjawab {a}; tetap memakai yang terkunci",
    "left": "masih ada sisa di {a}; jalankan perintah ini sekali lagi",
    "other": "langkah root gagal: {a}",
    "sudo": "sudo gagal; jalankan dari terminal Anda sendiri (password diminta SEKALI di sini)",
    "line": "konfigurasi dnsmasq Anda berisi baris yang tidak dikenal MacPanel, jadi tidak ada yang diubah: {a}. Hapus baris itu bila tidak dipakai, atau tetap pakai cara lama",
    "lacks": "konfigurasi dnsmasq Anda tidak memuat {a}, jadi sekarang ia juga menjawab di luar nama lokal; tidak ada yang diubah. Tambahkan baris itu bila kemampuan itu tidak dipakai, atau tetap pakai cara lama",
    "no_tailnet": "Tailscale tidak menyala, jadi alamat untuk perangkat lain belum ada",
    "open": "dnsmasq belum dikunci di Mac ini",
}


class LockError(Exception):
    pass


def fail(code, a=""):
    return LockError(WHY_TEXT[code].format(a=a))


# ------------------------------------------------------------------ the configuration


@dataclass(frozen=True)
class Conf:
    """Everything a locked configuration can say. There is no room for any other dnsmasq option."""

    tlds: tuple = ()
    answer: str = LOOPBACK
    listen: str = ""  # Tailscale address for other devices; empty = this Mac only
    servers: tuple = ()  # where internet names are forwarded, "IP#port", in order

    def args(self):
        out = [*(f"tld={t}" for t in self.tlds), f"answer={self.answer}"]
        return out + ([f"listen={self.listen}"] if self.listen else []) + [f"server={s}" for s in self.servers]

    def shown(self):
        return {"tlds": list(self.tlds), "answer": self.answer, "listen": [LOOPBACK, *([self.listen] if self.listen else [])], "servers": list(self.servers)}


def encrypted(conf):
    """Internet names go to encrypted DNS (`macpanel doh`), not to a server you chose yourself."""
    return f"{LOOPBACK}#{DOH_PORT}" in conf.servers


def _ip(text):
    try:
        return ipaddress.IPv4Address(text)
    except ValueError:
        return None


def _answerable(text):
    ip = _ip(text)
    return ip is not None and (text == LOOPBACK or ip in TAILNET)


FLAGS = {"bind-interfaces", "no-resolv", "no-hosts", "domain-needed", "strict-order"}
NEEDED = ("listen-address", "no-resolv", "no-hosts")  # without these dnsmasq also answers other networks, internet names, or /etc/hosts


def parse(texts, tlds, strict=True):
    """[(file name, content)] -> Conf. Only lines that keep their meaning when apply.sh rewrites them; anything else is an error naming the line.
    strict=False for the file apply.sh itself wrote: its suffixes are taken as they are."""
    seen, addr, listen, servers = set(), {}, [], []
    for name, text in texts:
        for n, raw in enumerate(text.splitlines(), 1):
            ln = re.sub(r"(^|\s)#.*", "", raw).strip()
            if not ln:
                continue
            key, eq, val = (x.strip() for x in ln.partition("="))
            seen.add(key)
            ok = False
            if key in FLAGS:
                ok = not eq
            elif key == "port":
                ok = val == str(PORT)
            elif key == "conf-dir":  # the Homebrew service reads this folder anyway, and so does old_texts()
                ok = val.split(",")[0].rstrip("/") == str(CONF_D)
            elif key == "listen-address":
                new = [x.strip() for x in val.split(",") if x.strip() != LOOPBACK]
                listen += [x for x in new if x not in listen]
                ok = all(map(_answerable, new)) and len(listen) <= 1
            elif key == "address":
                m = re.fullmatch(r"/([a-z0-9.-]+)/([0-9.]+)", val)
                ok = bool(m) and _answerable(m[2]) and (not strict or m[1] in tlds) and set(addr.values()) <= {m[2]}
                addr.update({m[1]: m[2]} if ok else {})
            elif key == "server":
                m = re.fullmatch(r"([0-9.]+)(?:#([0-9]{1,5}))?", val)
                ok = bool(m) and _ip(m[1]) is not None and len(servers) < 2
                servers += [f"{m[1]}#{m[2] or 53}"] if ok else []
            if not ok:
                raise fail("line", f"{name}:{n}: {ln[:80]}")
    lacks = [x for x in NEEDED if x not in seen] if seen and strict else []
    if lacks:
        raise fail("lacks", ", ".join(lacks))
    answer = next(iter(addr.values()), listen[0] if listen else LOOPBACK)
    return Conf(tuple(tlds if strict else addr), answer, listen[0] if listen else "", tuple(servers))


def fitted(conf, now, reach=None):
    """Follow the current Tailscale address of this Mac. reach: "tailnet" = answer other devices too, "local" = this Mac only, None = keep as it is."""
    if reach == "local":
        return replace(conf, answer=LOOPBACK, listen="")
    if reach == "tailnet" and not now:
        raise fail("no_tailnet")
    if reach == "tailnet":
        return replace(conf, answer=now, listen=now)
    if not now:
        return conf
    return replace(conf, answer=conf.answer if conf.answer == LOOPBACK else now, listen=now if conf.listen else "")


def _quick(argv, timeout=3):
    try:
        r = subprocess.run(argv, env=ENV, text=True, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout if r.returncode == 0 else ""


def tailnet_ip():
    exe = next((e for e in TS_EXES if os.access(e, os.X_OK)), None)
    ip = _quick([exe, "ip", "-4"]).strip() if exe else ""
    return ip if ip != LOOPBACK and _answerable(ip) else ""


# ------------------------------------------------------------------ state


def _read(path):
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return ""


def locked():
    return (DIR / "apply.sh").exists()


def conf_file():
    """The configuration really in use while locked (readable by every account), or None when not locked."""
    return DIR / "dnsmasq.conf" if locked() else None


def version():
    """Version of the locked copy, "" when not locked."""
    return _read(DIR / "dnsmasq.version").strip()


def old_label():
    return next((x for x in OLD_LABELS if (DAEMONS / f"{x}.plist").exists()), OLD_LABELS[0])


def old_installed():
    return any((DAEMONS / f"{x}.plist").exists() for x in OLD_LABELS)


def service():
    """launchctl target of the dnsmasq in use."""
    return f"system/{LABEL if locked() else old_label()}"


def old_texts():
    return [(p.name, _read(p)) for p in (CONF, *sorted(CONF_D.glob("*.conf")))]


def current():
    if not locked():
        raise fail("open")
    return parse([("dnsmasq.conf", _read(DIR / "dnsmasq.conf"))], active_tlds(), strict=False)


def forwarding():
    """Locked and forwarding internet names to encrypted DNS."""
    try:
        return encrypted(current())
    except LockError:
        return False


def silent(conf):
    """The locked dnsmasq is not answering; locking again installs, starts and tests it."""
    ask = ["dig", "+short", "+time=1", "+tries=1", "-p", str(PORT), f"@{LOOPBACK}", f"macpanel-uji.{conf.tlds[0]}", "A"]
    return bool(conf.tlds) and _quick(ask).strip() != conf.answer


def planned(reach=None, now=None):
    """What `macpanel dns lock` will write: from the locked files, or from the Homebrew ones. The suffixes are always the ones MacPanel serves now."""
    was = current() if locked() else parse(old_texts(), active_tlds())
    return fitted(replace(was, tlds=tuple(active_tlds())), tailnet_ip() if now is None else now, reach)


def brew_version():
    """Folder name in the Cellar (includes the Homebrew revision, 2.93_1), or "" when not installed."""
    return os.path.basename(os.path.realpath(OPT)) if (OPT / "sbin/dnsmasq").exists() else ""


def status():
    """state: locked, open (the Homebrew service), absent (not started yet). update: why `macpanel dns lock` should be run again."""
    now = tailnet_ip()
    out = {"state": "locked" if locked() else "open" if old_installed() else "absent", "version": version(), "brew": brew_version(), "tailnet": now}
    out |= {"update": [], "plan": None, "old_address": "", "problem": ""}
    try:
        plan = planned(now=now)
    except LockError as e:
        return out | {"problem": str(e)}
    out["plan"] = plan.shown()
    if out["state"] == "locked":
        was = current()
        out["old_address"] = was.listen or was.answer
        why = {
            "address": (plan.answer, plan.listen) != (was.answer, was.listen),
            "silent": silent(was),
            "suffix": set(plan.tlds) != set(was.tlds),
            "old": old_installed(),
            "version": out["brew"] not in ("", out["version"]),
            "script": _read(DIR / "version").strip() != revision(),
        }
        out["update"] = [k for k, v in why.items() if v]
    elif not out["brew"]:
        out["problem"] = WHY_TEXT["missing"]
    return out


# ------------------------------------------------------------------ root scripts


def daemon_plist(folder=None):
    d = str(folder or DIR)
    return {
        "Label": LABEL,
        # empty pid-file: the default writes into the Homebrew folder as root
        "ProgramArguments": [f"{d}/dnsmasq", "--keep-in-foreground", "--pid-file=", "-C", f"{d}/dnsmasq.conf"],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 5,  # after a boot dnsmasq waits for the Tailscale address to appear
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": "/dev/null",
    }


def old_plist(label):
    """The same as what `sudo brew services start dnsmasq` installs."""
    return {
        "Label": label,
        "KeepAlive": True,
        "RunAtLoad": True,
        "LimitLoadToSessionType": ["Aqua", "Background", "LoginWindow", "StandardIO", "System"],
        "ProgramArguments": [str(OPT / "sbin/dnsmasq"), "--keep-in-foreground", "-C", str(CONF), "-7", f"{CONF_D},*.conf"],
    }


def _part(name, over):
    fields = {
        "PATH": ROOT_PATH,
        "DIR": str(DIR),
        "PLIST": str(DAEMONS / f"{LABEL}.plist"),
        "LABEL": LABEL,
        "OLD": OLD_LABELS[0],
        "OLDP": str(DAEMONS / f"{over.get('OLD', OLD_LABELS[0])}.plist"),
        "BINARY": str(OPT / "sbin/dnsmasq"),
        "RESOLVERS": str(RESOLVERS),
        "FW": FIREWALL,
        "LOCK": LOCK,
        "PORT": str(PORT),
        "WAIT": str(WAIT_S),
        **over,
    }
    text = (SRC / name).read_text(encoding="utf-8").rstrip("\n")
    for k, v in fields.items():
        text = text.replace(f"@{k}@", v)
    return text


def _install(over):
    def xml(d):
        return plistlib.dumps(d).decode().rstrip("\n")

    inner = {f"{n.upper()}_SH": _part(f"{n}.sh", over) for n in ("apply", "remove")}
    inner |= {"PLIST_XML": xml(daemon_plist(over.get("DIR"))), "OLD_XML": xml(old_plist(over.get("OLD", OLD_LABELS[0])))}
    return _part("install.sh", {**over, **inner}) + "\n"


def script(kind, **over):
    """Text of a root script: "install" (contains the other two), "apply" or "remove"."""
    if kind != "install":
        return _part(f"{kind}.sh", over) + "\n"
    return _install(over).replace("@REV@", revision())


def revision():
    """Marks the content of the root scripts; different from the installed one means `macpanel dns lock` should be run again."""
    return hashlib.sha256(_install({}).encode()).hexdigest()[:12]


# ------------------------------------------------------------------ running them


def reason(out, secret=None):
    m = re.search(r"BATAL\[([a-z_]+)\] ?(.*)", out or "")
    if m and m[1] in WHY_TEXT:
        return WHY_TEXT[m[1]].format(a=m[2].strip())
    last = ((out or "").strip().splitlines() or ["tanpa pesan"])[-1]
    return WHY_TEXT["other"].format(a=last.replace(secret or "\0", "***")[-200:])


def _script(name, *args):
    """Command for a script in that folder. It runs as root, so it must really be owned by root."""
    for p in (DIR, DIR / "apply.sh", DIR / "remove.sh"):
        st = os.lstat(p) if os.path.lexists(p) else None
        if st is None or st.st_uid != ROOT_UID or st.st_mode & 0o022 or p.is_symlink():
            raise fail("folder", p)
    return ["/bin/bash", str(DIR / name), *args]


def _done(runner, r):
    if r.returncode:
        raise LockError(reason((r.stderr or "") + (r.stdout or ""), getattr(runner, "password", None)))


def set_conf(runner, conf):
    """Write the whole locked configuration. apply.sh tests the answers and puts the old one back if they fail. False = nothing to change."""
    if conf == current():
        return False
    _done(runner, runner.sudo("tulis konfigurasi dnsmasq terkunci", _script("apply.sh", "set", *conf.args()), tolerate=True, capture=True))
    return True


def change(runner, **want):
    """Change only part of it: tlds or servers."""
    return set_conf(runner, replace(current(), **{k: tuple(v) for k, v in want.items()}))


def lock(runner, reach=None, run=subprocess.run):
    """Install, or update when already locked. The script is passed whole as a bash argument, not as a file: a file in a folder of a normal account
    could be replaced by another program right before root runs it."""
    conf = planned(reach)
    if not brew_version():
        if not locked():
            raise fail("missing")
        if not runner.dry:
            set_conf(runner, conf)  # the Homebrew package is gone: the copy stays, only its configuration is updated
        return conf
    if runner.dry:
        return conf
    text = "exec </dev/null\n" + script("install", OLD=old_label())
    sudo = ["sudo"] if runner.password is None else ["sudo", "-S", "-p", ""]
    r = run([*sudo, "/bin/bash", "-c", text, "macpanel-dns", *conf.args()], input=None if runner.password is None else runner.password + "\n", capture_output=True, text=True)
    _done(runner, r)
    return conf


def _write_old(conf):
    """Make the Homebrew files match the locked one, because the suffix or the forwarding may have changed while locked. -> how to undo that."""
    try:
        if parse(old_texts(), active_tlds()) == conf and _read(CONF):
            return lambda: None
    except LockError:
        pass
    target = CONF.resolve() if CONF.is_symlink() else CONF
    was = {p: p.read_bytes() if p.exists() else None for p in (target, DOH_CONF)}
    if (kept := was[target]) is not None:
        target.with_name(f"{target.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}").write_bytes(kept)
    forward = ["strict-order", *(f"server={s}" for s in conf.servers)] if conf.servers else []
    doh = encrypted(conf)  # in its own file, which `macpanel doh off` deletes; a server you chose yourself belongs in the main one
    lines = [f"port={PORT}", f"listen-address={LOOPBACK}{',' + conf.listen if conf.listen else ''}", "bind-interfaces", "no-resolv", "no-hosts", "domain-needed"]
    lines += [*(f"address=/{t}/{conf.answer}" for t in conf.tlds), *([] if doh else forward)]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(["# Local DNS, written by macpanel dns unlock", *lines]) + "\n")
    if doh:
        DOH_CONF.parent.mkdir(parents=True, exist_ok=True)
        DOH_CONF.write_text("\n".join(["# managed by macpanel doh", *forward]) + "\n")
    else:
        DOH_CONF.unlink(missing_ok=True)

    def undo():
        for p, data in was.items():
            if data is None:
                p.unlink(missing_ok=True)
            else:
                p.write_bytes(data)

    return undo


def unlock(runner):
    """Back to the Homebrew service. The locked one is only deleted once that service is proven to answer."""
    if not brew_version():
        raise fail("missing")
    conf = current()
    if runner.dry:
        return conf
    undo = _write_old(conf)
    try:
        _done(runner, runner.sudo("kembalikan dnsmasq ke layanan Homebrew", _script("remove.sh", "old"), tolerate=True, capture=True))
    except BaseException:
        if locked():
            undo()
        raise
    return conf


def removal(own=()):
    """For `macpanel uninstall`: where the folder is, and the apply.sh arguments without encrypted DNS (own = the servers used before it).
    None = not locked."""
    if not locked():
        return None
    try:
        conf = current()
    except LockError:  # edited by hand as root: it can still be removed
        conf = Conf()
    return {"dir": str(DIR), "plain": replace(conf, servers=tuple(own)).args() if encrypted(conf) else []}


# ------------------------------------------------------------------ CLI


def _describe(conf):
    print(f"  *.{', *.'.join(conf.tlds)} -> {conf.answer}, dijawab di {', '.join(conf.shown()['listen'])}")
    if conf.servers:
        print(f"  nama internet diteruskan ke {', '.join(conf.servers)}")


def dns_cmd(a):
    from labcli.firewall import EXIT_BAD_PASSWORD, FirewallError, Runner, check_sudo_password, read_password_stdin
    from labcli.undo import stoppable

    try:
        if a.act == "status":
            print(json.dumps(status(), ensure_ascii=False))
            return 0
        if a.act == "script":
            print(script(a.kind, **({"OLD": old_label()} if a.kind == "install" else {})), end="")
            return 0
        pw = None
        if a.password_stdin:
            pw = read_password_stdin()
            if not check_sudo_password(pw):
                print(f"{PROG}: password sudo salah", file=sys.stderr)
                return EXIT_BAD_PASSWORD
        runner = Runner(dry=getattr(a, "dry_run", False), out=sys.stdout, password=pw)
        with stoppable():
            if a.act == "lock":
                _describe(planned(a.reach))
                if runner.dry:
                    print("RENCANA: tidak ada yang diubah")
                    return 0
            elif not locked():
                raise fail("open")
            if pw is None and subprocess.run(["sudo", "-v"]).returncode:
                raise fail("sudo")
            if a.act == "lock":
                lock(runner, a.reach)
                print(f"OK: berkas dnsmasq terkunci (dnsmasq {version()}). Kembali ke cara lama: macpanel dns unlock")
            else:
                unlock(runner)
                print("OK: dnsmasq kembali memakai layanan dan berkas Homebrew")
        return 0
    except (LockError, FirewallError) as e:
        print(f"{PROG}:", e, file=sys.stderr)
        return 1
