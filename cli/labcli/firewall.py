"""macpanel firewall: close ports to the home network (LAN) with pf, without the panel holding root rights.

Security model: the USER runs this command in a terminal; sudo is called per step with fixed arguments (no shell built from a string).
What runs as root is only the loader owned by root in /usr/local/libexec (copied with `install`, not from a user folder), with the port list file owned
by root. The panel only shows the commands.

Rule per port: loopback is allowed; the tailnet (IPv4 and IPv6, through the Tailscale interface) is allowed in `tailnet` mode; everything else is blocked
(TCP and UDP). At boot the loader blocks FIRST and only then waits for Tailscale, so there is no open gap.

The anchor `macminiops-block` shares /etc/pf.macminiops.conf with the RustDesk lock (anchor `macminiops-rustdesk`), so that the two do not overwrite each
other on `pfctl -f`.
"""

import os
import re
import stat
import subprocess
import sys
import tempfile
import time

from labcli.core import PROG

ANCHOR = "macminiops-block"
ANCHOR_FILE = f"/etc/pf.anchors/{ANCHOR}"
PORTS_FILE = "/etc/macminiops-pf.ports"
CONF = "/etc/pf.macminiops.conf"
BASE_CONF = "/etc/pf.conf"
LABEL = "com.macminiops.pf-block"
LOADER = "/usr/local/libexec/macminiops-pf-block"
PLIST = f"/Library/LaunchDaemons/{LABEL}.plist"
LOG = "/var/log/macminiops-pf-block.log"
RUSTDESK_ANCHOR = "macminiops-rustdesk"
MODES = ("tailnet", "none")
TAILNET = ("100.64.0.0/10", "fd7a:115c:a1e0::/48")
PROTECTED = {22: "SSH: memblokirnya dari LAN bisa mengunci Anda dari mesin ini; atur lewat konfigurasi SSH"}
MAX_PORTS = 50
HELPER_SOCK = "/var/run/macminiops-fw.sock"
HELPER_BIN = "/usr/local/libexec/macminiops-fwhelper"
HELPER_CONF = "/etc/macminiops-fw.conf"
HELPER_LABEL = "com.macminiops.fw-helper"
HELPER_PLIST = f"/Library/LaunchDaemons/{HELPER_LABEL}.plist"
HELPER_VERSION = 1  # must be the same as fwhelper.Version in Go
LEGACY_RUSTDESK = {"anchor_file": f"/etc/pf.anchors/{RUSTDESK_ANCHOR}", "plist": "/Library/LaunchDaemons/com.macminiops.pf-rustdesk.plist", "loader": "/usr/local/libexec/macminiops-pf-rustdesk"}
RUSTDESK_PORTS = (21118, 21119)
PROTECTED_NONE = {53: "DNS situs lokal", 80: "nginx (situs dan panel)", 443: "nginx (situs dan panel)", 9100: "panel", 9101: "webhook panel", 41641: "Tailscale"}


class FirewallError(Exception):
    pass


ROOT_UID = 0


def need_root_folder(path):
    """A program for root is only safe in a folder that belongs entirely to root. On a Mac whose /usr/local was once chowned to an ordinary account (common
    advice for npm and Intel Homebrew), any program of that account can replace the file, and the replacement runs as root at the next boot."""
    p = os.path.dirname(path)
    while p != "/":
        if os.path.lexists(p):
            st = os.lstat(p)
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != ROOT_UID or st.st_mode & 0o022:
                raise FirewallError(f"folder program root bukan milik root atau bisa ditulis akun lain: {p} (jadikan milik root:wheel dengan izin 755, lalu ulangi)")
        p = os.path.dirname(p)


def valid_port(p):
    return isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= 65535


def parse_ports(text):
    """`port mode` per line; empty lines and #comments are skipped. A mistake = FirewallError (do not guess the content of a security file)."""
    out = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 2 or not parts[0].isdigit() or parts[1] not in MODES:
            raise FirewallError(f"{PORTS_FILE} baris {n} tidak valid: {line[:40]!r}")
        p = int(parts[0])
        if not valid_port(p):
            raise FirewallError(f"{PORTS_FILE} baris {n}: port di luar 1-65535")
        out[p] = parts[1]
    return out


def render_ports(ports):
    head = "# Managed by `macpanel firewall`. Format: port mode (tailnet = still open to the tailnet, none = loopback only).\n"
    return head + "".join(f"{p} {ports[p]}\n" for p in sorted(ports))


def render_anchor(ports, tsif):
    """Content of the anchor. Must be identical to the output of the loader (guarded by a test)."""
    lines = ["pass in quick on lo0 all"]
    for p in sorted(ports):
        if ports[p] == "tailnet" and tsif:
            lines += [f"pass in quick on {tsif} proto {{ tcp udp }} from {net} to any port {p}" for net in TAILNET]
        lines.append(f"block drop in quick proto tcp from any to any port {p}")
        lines.append(f"block drop in quick proto udp from any to any port {p}")
    return "\n".join(lines) + "\n"


LOADER_TEMPLATE = """#!/bin/sh
# Made by `macpanel firewall`. Owned by root; do not edit, run `macpanel firewall install` again.
#   no argument : the daemon at boot. Blocks FIRST (tailnet not allowed yet), then waits for Tailscale WITHOUT A LIMIT and
#                 loads the rules again when the Tailscale interface or the list of ports changes.
#   --once      : applies the rules once, as things are now, and exits (used by the helper after it changed the list of ports).
PORTS=@PORTS@
ANCHOR=@ANCHOR@
CONF=@CONF@
PFCTL=@PFCTL@
IFCONFIG=@IFCONFIG@
MAXLOOPS=@MAXLOOPS@
PATH=/usr/bin:/bin:/usr/sbin:/sbin # sudo meneruskan PATH pemanggil, yang memuat folder yang bisa ditulis akun biasa
export PATH

render() {
  echo "pass in quick on lo0 all"
  [ -r "$PORTS" ] || return 0
  while read -r port mode; do
    case "$port" in ''|\\#*) continue;; esac
    case "$port" in *[!0-9]*) continue;; esac
    [ "$port" -ge 1 ] && [ "$port" -le 65535 ] || continue
    if [ "$mode" = tailnet ] && [ -n "$1" ]; then
      for net in @TAILNET@; do echo "pass in quick on $1 proto { tcp udp } from $net to any port $port"; done
    fi
    echo "block drop in quick proto tcp from any to any port $port"
    echo "block drop in quick proto udp from any to any port $port"
  done < "$PORTS"
}

apply() {
  render "$1" > "$ANCHOR.new" && mv "$ANCHOR.new" "$ANCHOR" && $PFCTL -f "$CONF"
}

detect() {
  TSIF=""
  for u in $($IFCONFIG -l); do
    case "$u" in utun*) $IFCONFIG "$u" | grep -q 'inet 100\\.' && TSIF="$u";; esac
  done
}

mtime() { /usr/bin/stat -f %m "$PORTS" 2>/dev/null || echo 0; }

if [ "$1" = "--once" ]; then
  detect
  apply "$TSIF"
  $PFCTL -e 2>/dev/null || true
  echo "tailscale iface: ${TSIF:-TIDAK TERDETEKSI (port mode tailnet ikut tertutup)}"
  exit 0
fi

# 1) block first (tailnet not allowed yet), so there is no gap while waiting for Tailscale
apply ""
$PFCTL -e 2>/dev/null || true
LAST_IF=""; LAST_M=$(mtime); n=0
detect
[ -n "$TSIF" ] || echo "tailscale iface: TIDAK TERDETEKSI (menunggu; port mode tailnet tertutup sementara)"
# 2) wait without a limit; apply again when the Tailscale interface appears or changes, or the list of ports does
while :; do
  detect; M=$(mtime)
  if [ "$TSIF" != "$LAST_IF" ] || [ "$M" != "$LAST_M" ]; then
    apply "$TSIF"; LAST_IF="$TSIF"; LAST_M="$M"
    echo "$(date '+%F %T') tailscale iface: ${TSIF:-TIDAK TERDETEKSI (port mode tailnet ikut tertutup)}"
  fi
  n=$((n + 1))
  [ "$MAXLOOPS" -gt 0 ] && [ "$n" -ge "$MAXLOOPS" ] && break
  sleep @WAIT@
done
"""


def render_loader(ports_file=PORTS_FILE, anchor=ANCHOR_FILE, conf=CONF, pfctl="/sbin/pfctl", ifconfig="/sbin/ifconfig", wait=5, max_loops=0):
    for v in (ports_file, anchor, conf, pfctl, ifconfig):
        if not re.fullmatch(r"/[A-Za-z0-9._/-]+", v):
            raise FirewallError(f"path tidak aman untuk loader: {v!r}")
    s = LOADER_TEMPLATE.replace("@TAILNET@", " ".join(TAILNET))
    for k, v in (("@PORTS@", ports_file), ("@ANCHOR@", anchor), ("@CONF@", conf), ("@PFCTL@", pfctl), ("@IFCONFIG@", ifconfig), ("@WAIT@", str(int(wait))), ("@MAXLOOPS@", str(int(max_loops)))):
        s = s.replace(k, v)
    return s


def render_plist():
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>\n'
        f"  <key>Label</key><string>{LABEL}</string>\n"
        f"  <key>ProgramArguments</key><array><string>{LOADER}</string></array>\n"
        "  <key>RunAtLoad</key><true/>\n"
        "  <key>KeepAlive</key><true/>\n"
        f"  <key>StandardOutPath</key><string>{LOG}</string>\n"
        f"  <key>StandardErrorPath</key><string>{LOG}</string>\n"
        "</dict></plist>\n"
    )


def build_conf(existing, base):
    """The main pf configuration = (the existing configuration, or the system default) + the anchor of the panel. Idempotent."""
    text = existing if existing is not None else base
    marker = f'anchor "{ANCHOR}"'
    if marker in text:
        return text
    if text and not text.endswith("\n"):
        text += "\n"
    return text + f'{marker}\nload anchor "{ANCHOR}" from "{ANCHOR_FILE}"\n'


def check_port_args(port, mode):
    if not valid_port(port):
        raise FirewallError("port harus angka 1-65535")
    if mode not in MODES:
        raise FirewallError(f"mode harus salah satu dari {', '.join(MODES)}")
    if port in PROTECTED:
        raise FirewallError(f"port {port} dilindungi: {PROTECTED[port]}")
    if mode == "none" and port in PROTECTED_NONE:
        raise FirewallError(f"port {port} tidak boleh diblokir total: {PROTECTED_NONE[port]} (boleh diblokir hanya dari LAN: --allow tailnet)")


def pf_syntax_ok(anchor_text):
    """Validate the syntax of the rules with `pfctl -n` (no root, loads nothing). Returns (ok, message)."""
    with tempfile.NamedTemporaryFile("w", suffix=".anchor", delete=False) as f:
        f.write(anchor_text)
        name = f.name
    try:
        r = subprocess.run(["/sbin/pfctl", "-n", "-a", ANCHOR, "-f", name], capture_output=True, text=True, timeout=15)
        msg = "\n".join(ln for ln in (r.stderr + r.stdout).splitlines() if ln.strip() and not re.search(r"flushing|present in|See /etc|ALTQ", ln))
        return r.returncode == 0, msg.replace(name, "aturan")
    finally:
        os.unlink(name)


def read_ports_file(path=PORTS_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            return parse_ports(f.read(20000))
    except FileNotFoundError:
        return {}


def guarded_listing():
    """Ports covered by block rules in the anchor of the panel (proves WRITTEN, not ACTIVE)."""
    from labcli.exposure import pf_guarded_ports

    return sorted(pf_guarded_ports())


class HelperUnavailable(FirewallError):
    pass


def helper_call(req, sock=HELPER_SOCK, timeout=8):
    """One JSON request to the root helper through a Unix socket (no sudo). HelperUnavailable when the helper is not installed/running."""
    import json
    import socket

    if not os.path.exists(sock):
        raise HelperUnavailable("helper firewall belum terpasang (jalankan sekali: macpanel firewall install)")
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.settimeout(timeout)
    try:
        c.connect(sock)
        c.sendall(json.dumps(req).encode() + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = c.recv(65536)
            if not chunk:
                break
            buf += chunk
    except OSError as e:
        raise HelperUnavailable(f"helper firewall tidak menjawab ({e.strerror or e})") from e
    finally:
        c.close()
    try:
        return json.loads(buf.decode())
    except ValueError as e:
        raise FirewallError("jawaban helper tidak terbaca") from e


def helper_info(call=None):
    """State of the helper for `status`: installed, reachable, version, ports ACTIVE in the kernel (only the root helper can prove that)."""
    call = call or helper_call  # looked up at run time (not at definition time) so that tests can replace it
    info = {"installed": os.path.exists(HELPER_BIN), "reachable": False, "version": None, "outdated": False, "pf_enabled": None, "active": [], "pending": None, "error": ""}
    try:
        r = call({"op": "status"})
    except FirewallError as e:
        info["error"] = str(e)
        return info
    info.update(reachable=True, version=r.get("version"), pf_enabled=r.get("pf_enabled"), active=r.get("active") or [], pending=r.get("pending"))
    info["outdated"] = r.get("version") != HELPER_VERSION
    return info


def legacy_rustdesk():
    return os.path.exists(LEGACY_RUSTDESK["anchor_file"])


def status():
    ports = read_ports_file()
    return {
        "helper": helper_info(),
        "rustdesk_legacy": legacy_rustdesk(),
        "ports": [{"port": p, "mode": ports[p]} for p in sorted(ports)],
        "anchor_file": os.path.exists(ANCHOR_FILE),
        "loader": os.path.exists(LOADER),
        "daemon_plist": os.path.exists(PLIST),
        "port_tertulis_diblokir": guarded_listing(),
        "aktif": "lihat helper.active (dibuktikan helper root); tanpa helper: macpanel firewall verify (sudo)",
    }


class Runner:
    """Runs the sudo steps. Separate, so that the planning can be tested and --dry-run touches nothing."""

    def __init__(self, dry=False, out=sys.stdout, password=None):
        self.dry, self.out = dry, out
        self.tmp = []
        self.password = password  # only in memory; never printed, stored or put into process arguments

    def say(self, *a):
        print(*a, file=self.out)

    def tmpfile(self, text):
        f = tempfile.NamedTemporaryFile("w", delete=False, prefix="labfw-")
        f.write(text)
        f.close()
        self.tmp.append(f.name)
        return f.name

    def sudo(self, desc, argv, tolerate=False, capture=False):
        full = ["sudo", *argv]
        self.say(f"  - {desc}: {' '.join(full)}")
        if self.dry:
            return subprocess.CompletedProcess(full, 0, "", "")
        if self.password is not None:
            # the password goes through stdin (sudo -S), NOT through arguments/env; the output is captured so that the prompt does not leak into a log
            r = subprocess.run(["sudo", "-S", "-p", "", *argv], text=True, input=self.password + "\n", capture_output=True)
        else:
            r = subprocess.run(full, text=True, capture_output=capture)
        if r.returncode and not tolerate:
            raise FirewallError(f"langkah gagal ({desc}), kode {r.returncode}")
        return r

    def cleanup(self):
        for n in self.tmp:
            try:
                os.unlink(n)
            except OSError:
                pass


def install_plan(ports, run, base_conf_text=None, migrate_rustdesk=False):
    """A safe order: install the loader+port list, write the anchor, validate the new configuration BEFORE replacing the old one (with a backup), load it,
    then register the boot daemon. A failure halfway leaves no broken pf configuration behind."""
    if not run.dry:
        need_root_folder(LOADER)
    ts = time.strftime("%Y%m%d-%H%M%S")
    ok, msg = pf_syntax_ok(render_anchor(ports, "utun0"))
    if not ok:
        raise FirewallError(f"aturan tidak valid menurut pfctl: {msg}")
    run.say("Langkah (butuh sudo, password diketik di terminal ini):")
    run.sudo("folder loader", ["/bin/mkdir", "-p", os.path.dirname(LOADER)])
    run.sudo("pasang loader (milik root)", ["/usr/bin/install", "-o", "root", "-g", "wheel", "-m", "755", run.tmpfile(render_loader()), LOADER])
    run.sudo("simpan daftar port (milik root)", ["/usr/bin/install", "-o", "root", "-g", "wheel", "-m", "644", run.tmpfile(render_ports(ports)), PORTS_FILE])
    run.sudo("pasang daemon boot", ["/usr/bin/install", "-o", "root", "-g", "wheel", "-m", "644", run.tmpfile(render_plist()), PLIST])
    run.sudo("tulis berkas anchor (loader; pfctl boleh gagal di tahap ini)", [LOADER, "--once"], tolerate=True)
    existing = None
    if os.path.exists(CONF) or run.dry:
        r = run.sudo("baca konfigurasi pf kita", ["/bin/cat", CONF], tolerate=True, capture=True)
        existing = r.stdout if (r.returncode == 0 and r.stdout) else None
    if migrate_rustdesk and existing is not None:
        existing = strip_rustdesk(existing)
    new_conf = build_conf(existing, base_conf_text if base_conf_text is not None else open(BASE_CONF).read())
    tmpconf = run.tmpfile(new_conf)
    if existing is not None:
        run.sudo("cadangkan konfigurasi lama", ["/bin/cp", "-p", CONF, f"{CONF}.bak.{ts}"])
    run.sudo("uji sintaks konfigurasi baru (tidak memuat)", ["/sbin/pfctl", "-n", "-f", tmpconf])
    run.sudo("pasang konfigurasi baru", ["/usr/bin/install", "-o", "root", "-g", "wheel", "-m", "600", tmpconf, CONF])
    run.sudo("muat aturan dan nyalakan pf", [LOADER, "--once"])
    run.sudo("lepas daemon lama (boleh belum ada)", ["/bin/launchctl", "bootout", f"system/{LABEL}"], tolerate=True)
    run.sudo("daftarkan daemon boot", ["/bin/launchctl", "bootstrap", "system", PLIST])
    if migrate_rustdesk:
        run.say("Migrasi kunci RustDesk lama ke aturan biasa (21118 dan 21119 mode tailnet):")
        run.sudo("lepas daemon kunci RustDesk lama", ["/bin/launchctl", "bootout", "system/com.macminiops.pf-rustdesk"], tolerate=True)
        run.sudo("hapus berkas kunci RustDesk lama", ["/bin/rm", "-f", *LEGACY_RUSTDESK.values()])


def render_helper_conf(uid):
    if not (isinstance(uid, int) and not isinstance(uid, bool) and uid >= 1):
        raise FirewallError("uid tidak valid")
    return f"# Made by `macpanel firewall install`. Only this user may give the firewall helper commands.\nuid={uid}\n"


def render_helper_plist():
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>\n'
        f"  <key>Label</key><string>{HELPER_LABEL}</string>\n"
        f"  <key>ProgramArguments</key><array><string>{HELPER_BIN}</string></array>\n"
        "  <key>RunAtLoad</key><true/>\n"
        "  <key>KeepAlive</key><true/>\n"
        "  <key>StandardOutPath</key><string>/var/log/macminiops-fw-helper.log</string>\n"
        "  <key>StandardErrorPath</key><string>/var/log/macminiops-fw-helper.log</string>\n"
        "</dict></plist>\n"
    )


def strip_rustdesk(conf_text):
    """Remove the anchor lines of the old RustDesk lock from the pf configuration (it is now managed as an ordinary rule in the port list)."""
    return "".join(ln for ln in conf_text.splitlines(keepends=True) if RUSTDESK_ANCHOR not in ln)


def install_helper_plan(ports, run, helper_src, uid, migrate_rustdesk=False):
    """Install EVERYTHING once (needs sudo, the password is typed in the terminal): the new loader, the port list, the boot daemon, the root helper.
    After this, blocking/allowing a port from the panel or with `macpanel firewall block` no longer needs sudo."""
    if not os.path.isfile(helper_src):
        raise FirewallError(f"biner helper tidak ada: {helper_src} (jalankan: make build)")
    ports = dict(ports)
    if migrate_rustdesk:
        for p in RUSTDESK_PORTS:
            ports.setdefault(p, "tailnet")
    install_plan(ports, run, migrate_rustdesk=migrate_rustdesk)
    run.say("Helper firewall:")
    run.sudo("pasang biner helper (milik root)", ["/usr/bin/install", "-o", "root", "-g", "wheel", "-m", "755", helper_src, HELPER_BIN])
    run.sudo("tulis konfigurasi helper (user yang diizinkan)", ["/usr/bin/install", "-o", "root", "-g", "wheel", "-m", "644", run.tmpfile(render_helper_conf(uid)), HELPER_CONF])
    run.sudo("pasang daemon helper", ["/usr/bin/install", "-o", "root", "-g", "wheel", "-m", "644", run.tmpfile(render_helper_plist()), HELPER_PLIST])
    run.sudo("lepas helper lama (boleh belum ada)", ["/bin/launchctl", "bootout", f"system/{HELPER_LABEL}"], tolerate=True)
    run.sudo("jalankan helper", ["/bin/launchctl", "bootstrap", "system", HELPER_PLIST])
    return ports


def verify(ports, run, rustdesk=True):
    """Proof of ACTIVE: pf is on and the rules are really loaded in the kernel. Needs sudo."""
    problems = []
    r = run.sudo("status pf", ["/sbin/pfctl", "-s", "info"], tolerate=True, capture=True)
    enabled = "Status: Enabled" in (r.stdout or "")
    run.say("pf menyala" if enabled else "PERINGATAN: pf TIDAK menyala")
    if not enabled and not run.dry:
        problems.append("pf mati")
    r = run.sudo("aturan termuat", ["/sbin/pfctl", "-a", ANCHOR, "-s", "rules"], tolerate=True, capture=True)
    rules = r.stdout or ""
    for p in sorted(ports):
        hit = re.search(rf"block drop in quick proto tcp .* port (?:= )?{p}\b", rules) is not None
        run.say(f"port {p}: " + ("aturan blokir TERMUAT" if hit else "aturan blokir TIDAK ditemukan"))
        if not hit and not run.dry:
            problems.append(f"port {p} tidak terblokir")
    if rustdesk and os.path.exists(f"/etc/pf.anchors/{RUSTDESK_ANCHOR}"):
        r = run.sudo("aturan RustDesk termuat", ["/sbin/pfctl", "-a", RUSTDESK_ANCHOR, "-s", "rules"], tolerate=True, capture=True)
        ok = "21118" in (r.stdout or "")
        run.say("RustDesk 21118: " + ("aturan termuat" if ok else "aturan TIDAK ditemukan"))
        if not ok and not run.dry:
            problems.append("aturan RustDesk tidak termuat")
    return problems


def helper_set(port, mode, revert=0, call=None):
    """Change one rule through the helper (no sudo). Returns the answer of the helper; FirewallError when it is refused."""
    call = call or helper_call
    req = {"op": "set", "port": port, "mode": mode}
    if revert:
        req["revert_after"] = revert
    r = call(req)
    if r.get("version") != HELPER_VERSION:
        raise FirewallError("versi helper berbeda dari MacPanel; jalankan ulang: macpanel firewall install")
    if not r.get("ok"):
        raise FirewallError(r.get("error") or "helper menolak permintaan")
    return r


EXIT_BAD_PASSWORD = 3


def check_sudo_password(pw, runner=subprocess.run):
    """Test the password without running anything that makes a change. `sudo -k` first, so that cached credentials do not let a wrong password pass."""
    if not pw or "\n" in pw or "\x00" in pw or len(pw) > 256:
        return False
    runner(["sudo", "-k"], capture_output=True)
    r = runner(["sudo", "-S", "-p", "", "-v"], text=True, input=pw + "\n", capture_output=True)
    runner(["sudo", "-k"], capture_output=True)
    return r.returncode == 0


def read_password_stdin(stream=None):
    stream = stream or sys.stdin
    line = stream.readline()
    return line[:-1] if line.endswith("\n") else line


def cmd_uninstall(a, run):
    """Remove the helper and ALL rules. Through the helper (no sudo); when there is no helper, the manual sudo path."""
    if not run.dry:
        try:
            r = helper_call({"op": "uninstall"})
        except HelperUnavailable:
            r = None
        if r is not None:
            if not r.get("ok"):
                raise FirewallError(r.get("error") or "helper menolak")
            print("OK: helper dan semua aturan firewall dihapus. Port yang tadi diblokir terbuka lagi ke jaringan rumah.")
            return None
        print("(helper tidak terpasang/tidak menjawab: memakai sudo)")
    run.say("Langkah penghapusan:")
    run.sudo("kosongkan aturan blokir", ["/sbin/pfctl", "-a", ANCHOR, "-F", "rules"], tolerate=True)
    run.sudo("lepas daemon blokir", ["/bin/launchctl", "bootout", f"system/{LABEL}"], tolerate=True)
    run.sudo("lepas daemon helper", ["/bin/launchctl", "bootout", f"system/{HELPER_LABEL}"], tolerate=True)
    run.sudo("muat ulang konfigurasi pf bawaan", ["/sbin/pfctl", "-f", BASE_CONF], tolerate=True)
    run.sudo("hapus berkas", ["/bin/rm", "-f", PLIST, HELPER_PLIST, LOADER, HELPER_BIN, HELPER_CONF, PORTS_FILE, ANCHOR_FILE, CONF, HELPER_SOCK])
    if not run.dry:
        print("OK: firewall MacPanel dihapus. Port yang tadi diblokir terbuka lagi ke jaringan rumah.")
    return None


def cmd_install(a, run):
    import pathlib

    helper_src = str(pathlib.Path(__file__).resolve().parents[2] / "fwhelper")
    ports = read_ports_file()
    if not run.dry and run.password is None:
        r = subprocess.run(["sudo", "-v"])
        if r.returncode:
            raise FirewallError("sudo gagal; jalankan dari terminal Anda sendiri (password diminta SEKALI di sini)")
    ports = install_helper_plan(ports, run, helper_src, os.getuid(), migrate_rustdesk=legacy_rustdesk())
    if run.dry:
        print("DRY-RUN: tidak ada yang dijalankan atau diubah.")
        return None
    for _ in range(20):
        if os.path.exists(HELPER_SOCK):
            break
        time.sleep(0.5)
    info = helper_info()
    if not info["reachable"]:
        print("PERINGATAN: helper belum menjawab:", info["error"], "(lihat /var/log/macminiops-fw-helper.log)", file=sys.stderr)
        return 1
    missing = [p for p in sorted(ports) if p not in info["active"]]
    print(f"OK: helper terpasang (versi {info['version']}). Mulai sekarang blokir/izinkan port dari panel atau `macpanel firewall block` TANPA sudo.")
    print("Port aktif di kernel:", ", ".join(map(str, info["active"])) or "(belum ada)")
    if missing:
        print("PERINGATAN: tertulis tetapi belum aktif:", ", ".join(map(str, missing)), file=sys.stderr)
        return 1
    return None


def firewall_cmd(a):
    import json

    if a.mode == "status":
        print(json.dumps(status(), indent=2, ensure_ascii=False))
        return None
    pw = None
    if a.mode == "install" and getattr(a, "password_stdin", False):
        pw = read_password_stdin()
        if not check_sudo_password(pw):
            print(f"{PROG}: password sudo salah", file=sys.stderr)
            return EXIT_BAD_PASSWORD
    run = Runner(dry=getattr(a, "dry_run", False), password=pw)
    try:
        if a.mode == "uninstall":
            return cmd_uninstall(a, run)
        if a.mode == "install":
            return cmd_install(a, run)
        if a.mode == "confirm":
            r = helper_call({"op": "confirm"})
            if not r.get("ok"):
                raise FirewallError(r.get("error") or "konfirmasi ditolak")
            print("OK: perubahan dikonfirmasi; aturan tetap berlaku.")
            return None
        if a.mode == "verify":
            info = helper_info()
            if info["reachable"]:
                ports = read_ports_file()
                miss = [p for p in sorted(ports) if p not in info["active"]]
                if not info["pf_enabled"]:
                    print("GAGAL: pf TIDAK menyala", file=sys.stderr)
                    return 1
                if miss:
                    print("GAGAL: tertulis tetapi tidak aktif di kernel:", ", ".join(map(str, miss)), file=sys.stderr)
                    return 1
                print("OK: aturan aktif di kernel (dibaca helper root). Uji dari perangkat lain di Wi-Fi yang sama untuk bukti akhir (uji dari mesin ini lewat loopback tidak valid).")
                return None
            probs = verify(read_ports_file(), run)
            if probs:
                print("GAGAL:", "; ".join(probs), file=sys.stderr)
                return 1
            print("OK: aturan aktif di kernel. Uji dari perangkat lain di Wi-Fi yang sama untuk bukti akhir (uji dari mesin ini lewat loopback tidak valid).")
            return None
        if a.port is None:
            raise FirewallError("beri nomor port")
        port = int(a.port)
        ports = read_ports_file()
        mode = a.allow if a.mode == "block" else "remove"
        if a.mode == "block":
            check_port_args(port, a.allow)
        elif port not in ports:
            raise FirewallError(f"port {port} tidak ada di daftar blokir (macpanel firewall status)")
        if not run.dry:
            try:  # main path: the root helper (no sudo, no password)
                r = helper_set(port, mode, getattr(a, "revert_after", 0) or 0)
            except HelperUnavailable:
                pass
            else:
                active = r.get("active") or []
                if (a.mode == "block") != (port in active):
                    raise FirewallError(f"aturan tertulis tetapi {'belum aktif' if a.mode == 'block' else 'masih aktif'} di kernel; lihat /var/log/macminiops-pf-block.log")
                if a.mode == "block":
                    if a.allow == "tailnet":
                        print(f"OK: port {port} diblokir dari jaringan rumah (Tailscale tetap boleh). Aturannya terbukti berlaku di kernel.")
                    else:
                        print(f"OK: port {port} diblokir dari semua perangkat lain, termasuk Tailscale. Aturannya terbukti berlaku di kernel.")
                else:
                    print(f"OK: port {port} dibuka kembali. Tidak ada aturan aktif untuk port ini di kernel.")
                if r.get("pending"):
                    print(f"PERHATIAN: dikembalikan otomatis kecuali dikonfirmasi: macpanel firewall confirm (batas {max(int(r['pending']['until'] - time.time()), 0)} detik).")
                print("Belum terbukti dari luar: uji dari perangkat lain di Wi-Fi yang sama.")
                return None
            print("(helper belum terpasang: memakai sudo di terminal ini; pasang sekali dengan `macpanel firewall install` agar tanpa sudo)")
        if a.mode == "block":
            if ports.get(port) == a.allow:
                print(f"port {port} sudah diblokir (mode {a.allow}); memasang ulang agar pasti termuat")
            elif len(ports) >= MAX_PORTS:
                raise FirewallError(f"maksimal {MAX_PORTS} port")
            ports[port] = a.allow
        else:
            del ports[port]
        if not run.dry:
            r = subprocess.run(["sudo", "-v"])
            if r.returncode:
                raise FirewallError("sudo gagal; jalankan dari terminal Anda sendiri")
        install_plan(ports, run)
        if not run.dry:
            probs = verify(ports, run)
            if probs:
                print("PERINGATAN:", "; ".join(probs), file=sys.stderr)
                return 1
        if run.dry:
            print("DRY-RUN: tidak ada yang dijalankan atau diubah.")
            return None
        if a.mode == "block":
            if a.allow == "tailnet":
                print(f"OK: port {port} diblokir dari jaringan rumah (Tailscale tetap boleh).")
            else:
                print(f"OK: port {port} diblokir dari semua perangkat lain, termasuk Tailscale.")
            print("Belum terbukti dari luar: uji dari perangkat lain di Wi-Fi yang sama (mis. pemindai port di HP).")
        else:
            print(f"OK: port {port} dibuka kembali.")
        return None
    except FirewallError as e:
        print(f"{PROG}:", e, file=sys.stderr)
        return 1
    finally:
        run.cleanup()
