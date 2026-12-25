"""lab update auto: check for updates on a schedule and (when chosen) install only the safe ones.

Off by default. When it is on, the LaunchAgent com.macminiops.auto-update runs `lab update auto tick` every TICK seconds; autosched works out
the schedule and the catching up of missed slots. No root and no sudo.

Safe = a patch/minor update of a command line tool from homebrew/core whose plan (updatecheck.full_plan, matched against the dry run) does not
touch services, runtimes, databases, network/security tools, or a library that one of them uses. Not recognized = not safe."""

import json
import os
import plistlib
import re
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from labcli import autosched as sched
from labcli import backup, launchd, pkglock, update
from labcli import updatecheck as uc
from labcli.core import BREW, ENV, HOME, ROOT, UID, die, sh

LABEL = "com.macminiops.auto-update"
TICK = 300
ITEM_TIMEOUT = 45 * 60
CONF = HOME / ".config/macminiops/auto-update.json"
STATE = HOME / ".config/macminiops/auto-update-state.json"
AGENTS = HOME / "Library/LaunchAgents"
LOG = HOME / "Library/Logs/macminiops-auto-update.log"
PANEL_DB = HOME / ".config/macminiops/panel/panel.db"
SU_PLIST = Path("/Library/Preferences/com.apple.SoftwareUpdate.plist")

# Never automatic, even when it looks like an ordinary tool. This list is an extra belt: services, runtimes and unknown ones are already rejected by the
# classification. The All apps mode pins the fingerprint of mihomo, so upgrading it turns that mode off.
NETWORK = re.compile(
    r"^(mihomo|clash.*|sing-box|xray|v2ray.*|tor|torsocks|gost|privoxy|squid|shadowsocks.*|hysteria|wireguard.*|openvpn|openconnect|tailscale|zerotier.*|headscale|cloudflared|cloudflare-.*|warp.*|dnsmasq|dnscrypt-.*|unbound|bind|stubby|coredns|proxychains.*|haproxy|caddy|traefik|nginx.*|httpd|autossh|openssh)\Z"
)
CONTAINER = re.compile(r"^(docker.*|colima|lima.*|podman.*|qemu|containerd|nerdctl|buildkit|kubernetes-cli|kubectl|helm|minikube|k3d|kind)\Z")
SECURITY = re.compile(r"^(openssl.*|libressl|boringssl|ca-certificates|gnutls|gnupg|libgcrypt|krb5|age|mkcert|libsodium|nss|p11-kit|sudo)\Z")
MANAGERS = re.compile(
    r"^(mise|uv|pyenv.*|rbenv.*|nvm|fnm|volta|asdf|rustup.*|rust|ruby.*|perl|lua.*|deno|bun|node.*|npm|pnpm.*|yarn|corepack|php.*|composer|python.*|pypy.*|go(@.*)?|openjdk.*|java|kotlin|scala|erlang|elixir|dotnet.*|hermes.*)\Z"
)
VERSION = re.compile(r"^\d+(\.\d+)*[a-z]?(_\d+)?\Z", re.ASCII)


# ---------------------------------------------------------------- rules (pure)


def attached(n, svc):
    """The kind that forbids touching a formula automatically; "" for an ordinary tool or library."""
    if uc.DB_BREW.match(n):
        return "database"
    if uc.RUNTIME_BREW.match(n) or MANAGERS.match(n):
        return "runtime"
    if CONTAINER.match(n) or NETWORK.match(n):
        return "network"
    if SECURITY.match(n):
        return "security"
    if uc.SERVICE_BREW.match(n) or n in svc:
        return "service"
    return ""


def newer(a, b):
    """True only when both versions are readable and b is newer than a."""
    if not (VERSION.match(str(a)) and VERSION.match(str(b))):
        return False
    key = lambda v: [int(x) for x in re.findall(r"\d+", v)]  # noqa: E731
    return key(b) > key(a)


def verdict(row, rows, graph, svc):
    """(safe, reason, related names) for one row of `update check`. Order of the reasons: the one that explains the most comes first."""
    if not isinstance(row, dict):
        return False, "unknown", []
    kind, src, n = row.get("kind"), row.get("source"), row.get("name")
    if kind == "panel":
        return False, "panel", []
    if kind == "newver":
        return False, "newver", []
    if kind == "cask":
        return False, "cask", []
    if src == "npm":
        return False, "npm", []
    if src != "homebrew" or not isinstance(n, str) or kind not in ("tool", "lib", "service", "runtime"):
        return False, "runtime" if src == "mise" else "unknown", []
    if row.get("pinned"):
        return False, "pinned", []
    why = attached(n, svc)
    if why:
        return False, why, []
    if row.get("major") is not False or uc.is_major(row.get("from"), row.get("to")):
        return False, "major", []
    if kind != "tool":
        return False, "library" if kind == "lib" else kind, []
    if row.get("blocked_libs") or row.get("blocked_by"):
        return False, "blocked", list(row.get("blocked_by") or [])
    if row.get("needs"):
        return False, "needs", list(row["needs"])
    if graph.get("tap", {}).get(n) != "homebrew/core":
        return False, "source", []
    if not newer(row.get("from"), row.get("to")):
        return False, "unknown", []
    if n not in graph.get("deps_all", {}):
        return False, "unknown", []
    p = uc.full_plan([n], rows, graph)
    if p["blocked"] or p["stuck"] or p["check_abi"] or p["pinned"]:
        return False, "pulls", sorted({b["name"] for b in p["blocked"]} | set(p["check_abi"]) | set(p["pinned"]))
    by = {uc.formula_of(r): r for r in rows if r.get("source") == "homebrew"}
    pulled = [x for x in p["touched"] if x != n]
    bad = [
        x
        for x in pulled
        if attached(x, svc)
        or by[x].get("major") is not False
        or by[x].get("pinned")
        or by[x].get("kind") not in ("lib", "tool")
        or graph.get("tap", {}).get(x) != "homebrew/core"
        or not newer(by[x].get("from"), by[x].get("to"))
    ]
    if bad:
        return False, "pulls", bad
    users = sorted({u for x in p["touched"] for u in graph.get("used_by_all", {}).get(x, ()) if attached(u, svc)})
    if users:
        return False, "shared", users
    return True, "safe", pulled


def annotate(items, graph, svc):
    """Add auto, auto_reason and auto_names to every row (used by the Updates list and the summary)."""
    for i in items:
        ok, why, names = verdict(i, items, graph, svc)
        i.update(auto=ok, auto_reason=why, auto_names=names[:5])
    return items


# ---------------------------------------------------------------- files and the LaunchAgent


def _read(p):
    try:
        d = json.loads(p.read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, indent=1)
        f.flush()
        os.fsync(f.fileno())  # the slot record must survive a power cut, so that the slot does not run twice
    os.replace(tmp, p)


def _launchctl(*a):
    return subprocess.run(["/bin/launchctl", *a], capture_output=True, text=True, timeout=30)


def agent_plist():
    return {
        "Label": LABEL,
        "ProgramArguments": launchd.via_panel("auto-update", [sys.executable, str(ROOT / "server/scripts/lab"), "update", "auto", "tick"]),
        "RunAtLoad": True,
        "StartInterval": TICK,
        "ProcessType": "Background",
        "EnvironmentVariables": {"PATH": ENV["PATH"], "HOME": str(HOME), "MACPANEL_HOME": str(ROOT)},
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }


def agent_file():
    return AGENTS / f"{LABEL}.plist"


def install_agent():
    f = agent_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(plistlib.dumps(agent_plist()))
    r = launchd.reload_job(_launchctl, f"gui/{UID}", LABEL, f)
    if r.returncode:
        f.unlink(missing_ok=True)
        return (r.stderr or r.stdout).strip()[-160:] or "tanpa pesan"
    return ""


def remove_agent():
    _launchctl("bootout", f"gui/{UID}/{LABEL}")
    agent_file().unlink(missing_ok=True)


def agent_loaded():
    return agent_file().exists() and _launchctl("print", f"gui/{UID}/{LABEL}").returncode == 0


# ---------------------------------------------------------------- state of the machine


def alive(pid):
    try:
        os.kill(pid, 0)
    except (OSError, TypeError, OverflowError):
        return False
    return True


def boot_time():
    m = re.search(r"sec = (\d+)", sh(["/usr/sbin/sysctl", "-n", "kern.boottime"]).stdout or "")
    return int(m.group(1)) if m else 0


def online():
    """The data and download servers of Homebrew are reachable (both are needed)."""
    for host in ("formulae.brew.sh", "ghcr.io"):
        try:
            socket.create_connection((host, 443), timeout=5).close()
        except OSError:
            return False
    return True


BREW_BUSY = re.compile(r"/Homebrew/brew\.rb (install|upgrade|reinstall|uninstall|remove|rm|update|cleanup|autoremove|tap|untap|pin|unpin|bundle|link|unlink)\b")


def busy():
    """Name of other work that is running ("" when there is none): a backup, a job of the panel, or a brew that changes packages."""
    if backup.loc.backup_running(ROOT / "backup/.lock/pid"):  # pid AND its command: a lock stays behind when the Mac dies during a backup, and pids are reused
        return "backup"
    if PANEL_DB.exists():
        try:
            con = sqlite3.connect(f"file:{PANEL_DB}?mode=ro", uri=True, timeout=3)
            try:
                if con.execute("select 1 from jobs where status in ('berjalan','antre') limit 1").fetchone():
                    return "panel"
            finally:
                con.close()
        except sqlite3.Error:
            return "panel"  # unreadable = unknown = do not run
    if BREW_BUSY.search(sh(["/bin/ps", "-axo", "command="]).stdout or ""):
        return "brew"
    return ""


def sick_services():
    """Homebrew services with the status error. Updating on top of a system that has a problem only hides the cause."""
    return sorted(ln.split()[0] for ln in (sh([BREW, "services", "list"]).stdout or "").splitlines()[1:] if len(ln.split()) > 1 and ln.split()[1] == "error")


def backup_fresh(now):
    every = backup.bk_read_sched()[1]
    last = update.backup_state()["last"]
    return 0 < last <= now + 3600 and now - last <= every * 86400 + 12 * 3600


def outside_items():
    """Updates that are not in the list of the Updates page and are only reported: Mac apps (casks) and macOS (from the records of macOS itself)."""
    out = []
    for c in uc.json_from(sh([BREW, "outdated", "--cask", "--json=v2"], env=update.CHECK_ENV).stdout).get("casks", []) or []:
        have = c.get("installed_versions") or [""]
        out.append(dict(kind="cask", source="homebrew", name=str(c.get("name"))[:60], **{"from": str(have[-1] if isinstance(have, list) else have)[:40], "to": str(c.get("current_version"))[:40]}))
    for u in launchd.read_plist(SU_PLIST).get("RecommendedUpdates") or []:
        if isinstance(u, dict):
            to = str(u.get("Display Version") or "")[:40]
            out.append(dict(kind="macos", source="macos", name=str(u.get("Display Name") or "macOS").removesuffix(to).strip()[:60] or "macOS", **{"from": "", "to": to}))
    return out


def service_names(graph):
    listed = {ln.split()[0] for ln in (sh([BREW, "services", "list"]).stdout or "").splitlines()[1:] if ln.split()}
    return listed | set(graph.get("has_service", ()))


# ---------------------------------------------------------------- one run


def survey():
    """(all items with auto/auto_reason, the sources that could not be read)."""
    update._GRAPH.clear()
    items, _pins, errors = update.collect()
    g = update.brew_graph()
    if not g.get("deps_all") and "homebrew" not in errors:
        errors.append("homebrew")
    items += outside_items()
    annotate(items, g, service_names(g))
    for i in items:
        if i["kind"] == "macos":
            i["auto_reason"] = "macos"
    return items, errors


class ItemTimeout(Exception):
    pass


def _alarm(_sig, _frm):
    raise ItemTimeout


def install_one(name):
    """Install one tool. ("", row) on success, (reason, row) otherwise. The plan is calculated again right before the installation."""
    items, _errors = survey()
    row = next((i for i in items if i.get("source") == "homebrew" and i.get("name") == name and i["kind"] != "cask"), None)
    if row is None or not row["auto"]:
        return "changed", row
    p = uc.full_plan([name], items, update.brew_graph())
    d, err = update.dry_run_read([name])
    if err or update.dry_run_diff([name], p["touched"]) or d["installs"] or update.started_services() & set(p["touched"]):
        return "changed", row
    update._log(f"otomatis: {name} {row['from']} -> {row['to']}")
    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(ITEM_TIMEOUT)
    try:
        rc = update.brew_upgrade([name], [], label="paket", expected=p["touched"])
    except ItemTimeout:
        return "timeout", row
    except (Exception, SystemExit) as e:
        print(f"GAGAL: {name}: {e}")
        return "failed", row
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    return {0: "", update.EXIT_PARTIAL: "partial"}.get(rc, "failed"), row


def brief(i, **kw):
    return dict(name=i["name"], **{"from": i.get("from", ""), "to": i.get("to", "")}, **kw)


def run_slot(cfg, st, key, late, now):
    """One full run. The slot is marked as done BEFORE the work: a power cut halfway does not make it repeat."""
    st.update(done_key=key[0], done_at=key[1], wait=None, running={"pid": os.getpid(), "at": now, "key": key[0]})
    _write(STATE, st)
    print(f"{time.strftime('%F %T')} mulai: slot {key[0]}{' (mengejar yang terlewat)' if late else ''}, mode {cfg['mode']}")
    res = dict(id=st.get("seq", 0) + 1, at=now, key=key[0], late=late, mode=cfg["mode"], result="ok", why="", installed=[], failed=None, skipped=[], errors=[])
    try:
        items, res["errors"] = survey()
        safe = [i["name"] for i in items if i["auto"]]
        gate = ""
        if cfg["mode"] == "install" and safe:
            gate = "hold" if st.get("hold") else "" if backup_fresh(now) else "backup"
        done, left = [], {}
        if cfg["mode"] == "install" and not gate:
            for n in safe:
                what = busy()
                if what:
                    left[n] = "busy"
                    continue
                why, row = install_one(n)
                if not why:
                    done.append(brief(row))
                elif why == "changed":
                    left[n] = "changed"
                else:
                    res.update(result="failed", failed=brief(row, why=why))
                    left.update({x: "stopped" for x in safe[safe.index(n) + 1 :]})
                    break
        res["installed"], res["why"] = done, gate
        gone = {d["name"] for d in done} | ({res["failed"]["name"]} if res["failed"] else set())
        for i in items:
            if i["auto"] and i["name"] in gone:
                continue
            reason = (left.get(i["name"]) or gate or "notify") if i["auto"] else i["auto_reason"]
            res["skipped"].append(brief(i, reason=reason, names=i.get("auto_names", []) if not i["auto"] else []))
    except (Exception, SystemExit) as e:
        res.update(result="failed", why="crash", failed=res["failed"])
        print(f"GAGAL: {type(e).__name__}: {e}")
    finish(st, res)


def finish(st, res):
    """Record the result. push = worth a notification: something was installed, something failed, or there is a version that was never reported."""
    keys = [f"{s['name']}@{s['to']}" for s in res["skipped"]]
    seen = set(st.get("notified") or [])
    res["fresh"] = sum(1 for k in keys if k not in seen)
    res["push"] = bool(res["installed"] or res["result"] == "failed" or res["fresh"])
    res["ended"] = int(time.time())
    if keys:  # old versions are kept too: a source that sometimes cannot be read must not cause the same update to be reported again
        st["notified"] = list(dict.fromkeys([*keys, *(st.get("notified") or [])]))[:300]
    if res["result"] == "failed":
        st["hold"] = {"at": res["ended"], "name": (res["failed"] or {}).get("name", "")}
    st.update(seq=res["id"], last=res, running=None, wait=None)
    _write(STATE, st)
    print(f"{time.strftime('%F %T')} selesai: {res['result']}, dipasang {len(res['installed'])}, dilewati {len(res['skipped'])}")


def empty_result(st, now, result, why, key="", failed=None):
    return dict(id=st.get("seq", 0) + 1, at=now, key=key, late=False, mode="", result=result, why=why, installed=[], failed=failed, skipped=[], errors=[])


def tick(now=None):
    """Called by the LaunchAgent. Silent when there is nothing to do."""
    cfg, st = sched.clean_config(_read(CONF)), _read(STATE)
    if not cfg["enabled"]:
        return
    now = int(now or time.time())
    boot = boot_time()
    seen = st.get("boot") or {}
    # Correcting the clock also shifts kern.boottime; a small difference is not a new start.
    if abs(seen.get("id", -1) - boot) > 120 or not 0 <= now - seen.get("at", -1):
        st["boot"] = seen = {"id": boot, "at": now}
        _write(STATE, st)
    with pkglock.try_hold("pembaruan otomatis") as got:
        if got and st.get("running"):
            # The lock is free but the record says it is running: the process died halfway. Wait until the user has seen it, do not repeat it.
            finish(st, empty_result(st, now, "failed", "interrupted", (st["running"] or {}).get("key", "")))
        before = dict(st)
        slot = sched.due(cfg, st, now)
        if st != before:
            _write(STATE, st)
        if slot is None or sched.waiting(st, slot[0], now) or (not got and st.get("running")):
            return
        why, names = "", ()
        if now - seen["at"] < sched.SETTLE:
            return  # just logged in: give the services and the network some time; tried again on the next tick
        if not got:
            why, names = "busy", (pkglock.owner(),)
        elif busy():
            why, names = "busy", (busy(),)
        elif not online():
            why = "network"
        else:
            names = sick_services()
            why = "services" if names else ""
        if why:
            if sched.note_wait(st, slot[0], why, now, names):
                st.update(done_key=slot[0], done_at=slot[1])
                finish(st, empty_result(st, now, "gave_up", why, slot[0]))
            _write(STATE, st)
            return
        run_slot(cfg, st, slot, now - slot[1] > sched.LATE, now)


# ---------------------------------------------------------------- commands


def describe(now=None):
    now = int(now or time.time())
    cfg, st = sched.clean_config(_read(CONF)), _read(STATE)
    out = dict(
        cfg, now=now, state="off", next=0, missed=0, retry=0, waiting=[], hold=st.get("hold"), last=st.get("last"), agent=False, backup_ok=backup_fresh(now), log=str(LOG).replace(str(HOME), "~", 1)
    )
    if not cfg["enabled"]:
        return out
    out["agent"] = agent_loaded()
    run = st.get("running") or {}
    seen = dict(st)  # due() corrects a record from the future; here only on a copy
    slot = sched.due(cfg, seen, now)
    out["next"] = sched.upcoming(cfg, now, "" if slot else seen["done_key"])[1]
    out["state"] = "on"
    if run and alive(run.get("pid")):
        out["state"] = "running"
    elif slot:
        w = st.get("wait") or {}
        w = w if w.get("key") == slot[0] else {}
        out["missed"] = slot[1]
        out["state"] = {"network": "waiting_network", "busy": "postponed", "services": "postponed"}.get(w.get("why"), "catching_up")
        out["waiting"], out["retry"], out["waiting_why"] = w.get("names", []), w.get("next", 0), w.get("why", "")
    if not out["agent"] and out["state"] != "running":
        out["state"] = "broken"
    return out


def configure(a):
    cur = sched.clean_config(_read(CONF))
    new = dict(cur)
    for k in ("mode", "every", "day", "time"):
        v = getattr(a, k, None)
        if v is not None:
            new[k] = v
    if not (new["mode"] in sched.MODES and new["every"] in sched.EVERY and new["day"] in sched.DAYS and sched.TIME_RE.match(new["time"])):
        die("jadwal tidak valid: --every daily|weekly, --day sun..sat, --time JJ:MM, --mode install|notify")
    if a.auto in ("on", "off"):
        new["enabled"] = a.auto == "on"
    if (_read(STATE).get("running") or {}) and alive(_read(STATE)["running"].get("pid")):
        die("pembaruan otomatis sedang berjalan; ubah setelah selesai")
    now = int(time.time())
    st = _read(STATE)
    moved = any(new[k] != cur[k] for k in ("every", "day", "time"))
    if new["enabled"] and (moved or not cur["enabled"]):
        st.update(sched.anchor(new, now), wait=None)
        _write(STATE, st)
    if not new["enabled"]:
        # The agent is removed first: the setting off with the agent alive is harmless (a silent tick), but the other way round is misleading.
        remove_agent()
    _write(CONF, new)
    if new["enabled"] and (not cur["enabled"] or not agent_loaded()):
        err = install_agent()
        if err:
            _write(CONF, dict(new, enabled=False))
            die(f"pembaruan otomatis tidak bisa dinyalakan: {err}")


def print_human(d):
    if d["state"] == "off":
        print("Pembaruan otomatis: mati. Nyalakan: lab update auto on")
    else:
        when = "tiap hari" if d["every"] == "daily" else f"tiap {d['day']}"
        print(f"Pembaruan otomatis: {d['state']} | {when} {d['time']} | mode {d['mode']}")
        print("  berikutnya:", time.strftime("%F %H:%M", time.localtime(d["next"])))
        if d["missed"]:
            print("  jadwal terlewat yang akan dikejar:", time.strftime("%F %H:%M", time.localtime(d["missed"])))
    if d["hold"]:
        print("  DITAHAN setelah kegagalan: pemasangan berhenti sampai Anda menjalankan `lab update auto ack`")
    last = d["last"]
    if last:
        print(f"  terakhir: {time.strftime('%F %H:%M', time.localtime(last['at']))} {last['result']} {last['why']}")
        for i in last["installed"]:
            print(f"    dipasang {i['name']} {i['from']} -> {i['to']}")
        for i in last["skipped"]:
            print(f"    dilewati {i['name']} {i['from']} -> {i['to']}: {i['reason']} {', '.join(i['names'])}")
    print("  log:", d["log"])


def auto_cmd(a):
    if a.auto == "tick":
        return tick()
    if a.auto == "preview":
        items, errors = survey()
        if a.json:
            print(json.dumps(dict(items=[brief(i, kind=i["kind"], auto=i["auto"], reason=i["auto_reason"], names=i["auto_names"]) for i in items], errors=errors)))
            return None
        for i in sorted(items, key=lambda i: not i["auto"]):
            print(f"{'PASANG ' if i['auto'] else 'lewati '} {i['name']:24} {i.get('from', '')} -> {i.get('to', '')}  {i['auto_reason']} {', '.join(i['auto_names'])}")
        if errors:
            print("Gagal diperiksa:", ", ".join(errors))
        return None
    if a.auto in ("on", "off", "set"):
        configure(a)
    elif a.auto == "ack":
        st = _read(STATE)
        if st.pop("hold", None):
            _write(STATE, st)
    d = describe()
    if a.json:
        print(json.dumps(d))
    else:
        print_human(d)
    return None
