"""macpanel tailscale: status and installation of Tailscale (Homebrew formula + system daemon).

The panel and your SSH are reached through the tailnet, so the installation only prepares the package and the daemon. The login (tailscale up) opens a browser
and is something you do yourself; it is never run from here. Without --apply only a plan. Removal: macpanel uninstall --level 4.
"""

import json
import os
import sys
from pathlib import Path

from labcli.core import PROG
from labcli.netcheck import tailscale_status
from labcli.uninstall import BREW, TS_FORMULA, Runner, UninstallError, execute, step

DAEMON_PLIST = Path("/Library/LaunchDaemons/sh.brew.tailscale.plist")


IN_APP = "Tailscale di Mac ini dari Tailscale.app; login, nyalakan, atau matikan lewat aplikasinya. Paket Homebrew tidak dipasang di sampingnya"


class TsEnv:
    def __init__(self, formula, daemon, home=None, brew=BREW, app=False):
        self.formula, self.daemon, self.app = formula, daemon, app and not formula
        self.home = Path(home or Path.home())
        self.brew = Path(brew)
        self.mp = self.home / "MacPanel"


def detect():
    from labcli import netcheck

    brew = Path(BREW)
    return TsEnv((brew / "Cellar" / TS_FORMULA).is_dir(), DAEMON_PLIST.exists(), app=os.access(netcheck.TS_FALLBACK, os.X_OK))


def plan_install(env):
    """Pure. The steps needed to get the package installed and the system daemon running; empty when nothing is missing."""
    P = []
    if not env.formula:
        P.append(step(0, "install", "exec", "brew install tailscale", argv=[str(env.brew / "bin/brew"), "install", TS_FORMULA]))
    if not env.daemon or not env.formula:
        P.append(step(0, "install", "sudo", "jalankan tailscaled sebagai layanan sistem (hidup sejak boot)", argv=[str(env.brew / "bin/brew"), "services", "start", TS_FORMULA]))
    return P


NEXT = [
    "Login ke Tailscale (membuka browser; hanya Anda yang bisa): tailscale up",
    "Pastikan wildcard DNS *.<akhiran domain lokal> mengarah ke IP Tailscale baru: macpanel sys dns (IP berubah bila perangkat baru dibuat)",
    "Cek: macpanel tailscale status",
]


def _self_info(raw):
    """IP, name, and version from the same output of `tailscale status --json` (no second call)."""
    try:
        d = json.loads(raw)
    except ValueError:
        return {}
    me = d.get("Self") if isinstance(d.get("Self"), dict) else {}
    ips = [x for x in (me.get("TailscaleIPs") or []) if isinstance(x, str) and "." in x]
    return {"ip": ips[0] if ips else None, "name": str(me.get("DNSName") or "").rstrip(".")[:80] or None, "version": str(d.get("Version") or "")[:40] or None}


def status():
    import subprocess

    seen = []

    def run(argv, **kw):
        r = subprocess.run(argv, **kw)
        seen.append(r.stdout)
        return r

    data, err = tailscale_status(run)
    if data and seen:
        data.update(_self_info(seen[-1]))
    env = detect()
    return {"formula": env.formula, "app": env.app, "daemon_plist": env.daemon, "tailnet": data, "error": err}


def plan_service(env, act):
    """Pure. start/stop/restart of the daemon (a system service, needs sudo) or down (disconnect, the daemon stays)."""
    brew = str(env.brew / "bin/brew")
    if not env.formula:
        return []
    if act == "down":
        return [step(0, "ts", "exec", "putuskan sambungan Tailscale (daemon tetap hidup; sambung lagi dengan: tailscale up)", argv=[str(env.brew / "bin/tailscale"), "down"])]
    words = {"start": "jalankan tailscaled", "stop": "hentikan tailscaled (akses Tailscale putus saat ini juga)", "restart": "mulai ulang tailscaled (Tailscale putus beberapa detik)"}
    return [step(0, "ts", "sudo", words[act], argv=[brew, "services", act, TS_FORMULA])]


def parse_devices(text):
    """Pure. Output of `tailscale status --json` -> the devices in the tailnet (this machine first), or None when it is not recognized JSON.

    Only the name, the DNS name, the OS, the Tailscale IP, and the online status; keys, endpoints, and traffic are not included."""
    try:
        d = json.loads(text)
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("BackendState"), str):
        return None

    def one(p, me):
        if not isinstance(p, dict):
            return None
        ips = [x for x in (p.get("TailscaleIPs") or []) if isinstance(x, str)][:4]
        if not ips:
            return None
        return {
            "name": str(p.get("HostName") or "")[:63],
            "dns": str(p.get("DNSName") or "").rstrip(".")[:120],
            "os": str(p.get("OS") or "")[:20],
            "ips": ips,
            "online": p.get("Online") is True,
            "self": me,
        }

    out = [one(d.get("Self"), True)]
    peers = d.get("Peer") if isinstance(d.get("Peer"), dict) else {}
    out += sorted((x for x in (one(p, False) for p in peers.values()) if x), key=lambda x: x["name"].lower())
    return [x for x in out if x][:200]


def find_cli():
    import shutil

    from labcli.netcheck import ENV, TS_FALLBACK

    return shutil.which("tailscale", path=ENV.get("PATH")) or (TS_FALLBACK if os.access(TS_FALLBACK, os.X_OK) else None)


def devices(run=None):
    """`macpanel tailscale devices`: the list of tailnet devices for the panel (the device name next to a session IP and in the allow list of the panel)."""
    import subprocess

    from labcli.netcheck import ENV

    exe = find_cli()
    if not exe:
        return {"devices": [], "error": "tailscale tidak ditemukan", "missing": True}
    try:
        r = (run or subprocess.run)([exe, "status", "--json"], env=ENV, capture_output=True, text=True, timeout=8)
    except subprocess.TimeoutExpired:
        return {"devices": [], "error": "tailscale status timeout"}
    got = parse_devices(r.stdout) if r.returncode == 0 else None
    if got is None:
        return {"devices": [], "error": "tailscale status gagal atau keluarannya tidak dikenal"}
    return {"devices": got, "error": None}


def tailscale_cmd(a):
    if a.tact == "status":
        print(json.dumps(status()))
        return None
    if a.tact == "devices":
        print(json.dumps(devices()))
        return None
    env = detect()
    if a.tact in ("start", "stop", "restart", "down"):
        return _service_cmd(a, env)
    if env.app:
        print(IN_APP + ".")
        return 0
    plan = plan_install(env)
    if not plan:
        print("Tailscale sudah terpasang dan daemon sistem terdaftar. Tidak ada yang perlu dilakukan.")
    else:
        print("Rencana pemasangan Tailscale:")
        for i, s in enumerate(plan, 1):
            print(f"  {i}. {'[sudo] ' if s['op'] == 'sudo' else ''}{s['desc']}")
    print("\nLangkah yang Anda jalankan sendiri sesudahnya:")
    for n in NEXT:
        print(f"  - {n}")
    if not a.apply or not plan:
        if plan:
            print("\nINI HANYA RENCANA. Tambahkan --apply untuk menjalankan.")
        return 0
    if os.geteuid() == 0:
        print(f"{PROG}: jangan jalankan sebagai root; sudo dipanggil per langkah", file=sys.stderr)
        return 1
    try:
        return execute(env, plan, Runner())
    except UninstallError as e:
        print(f"{PROG}:", e, file=sys.stderr)
        return 1


def _service_cmd(a, env):
    from labcli.uninstall import remote_over_tailnet

    plan = plan_service(env, a.tact)
    if not plan:
        print(f"{PROG}: " + (IN_APP if env.app else "Tailscale tidak terpasang lewat Homebrew. Pasang dulu: macpanel tailscale install"), file=sys.stderr)
        return 1
    cuts = a.tact in ("stop", "down")
    print(f"Rencana: {plan[0]['desc']}")
    if cuts:
        print("PERINGATAN: ini memutus akses jarak jauh ke panel dan SSH lewat Tailscale sampai dinyalakan lagi dari layar Mac ini.")
    if not a.apply:
        print("\nINI HANYA RENCANA. Tambahkan --apply untuk menjalankan.")
        return 0
    if os.geteuid() == 0:
        print(f"{PROG}: jangan jalankan sebagai root; sudo dipanggil per langkah", file=sys.stderr)
        return 1
    if cuts and remote_over_tailnet() and not a.allow_remote_cut:
        print(
            f"{PROG}: sesi SSH ini lewat Tailscale; perintah ini memutus sesi ini dan Anda tidak bisa masuk lagi dari jauh. Jalankan dari layar Mac ini, atau tambahkan --allow-remote-cut bila memang sadar.",
            file=sys.stderr,
        )
        return 1
    try:
        return execute(env, plan, Runner())
    except UninstallError as e:
        print(f"{PROG}:", e, file=sys.stderr)
        return 1
