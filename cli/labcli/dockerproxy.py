"""Proxy of the active connection for any Docker Compose project (also one that was not installed through the panel).

How it works: the original compose file is NEVER changed. The panel makes one extra file in `~/.config/macminiops/warp-compose/<project>.yaml` with the
proxy variables for the services that are running, then runs `docker compose up -d <service>` with the original file + the extra file.
Turning it off = deleting the extra file and running `up -d` again, so that the original settings come back by themselves.

Limits to understand: proxy variables are only honored by applications that read them (some applications ignore them on purpose), and the containers are
created again (data inside a container that is not stored in a volume is lost).
Projects are found by their container labels (com.docker.compose.*), not from a fixed list. No shell built from a string.
"""

import json
import os
import re
import subprocess
from pathlib import Path

from labcli import docker as dkr
from labcli.core import HOME, active_tlds
from labcli.warp import PROXY_PORT, WarpError, egress_info, not_serving, panel_port

OVERRIDE_DIR = HOME / ".config" / "macminiops" / "warp-compose"
PROJ_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,60}")
SVC_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
MARK = "# made by macpanel (proxy); without this file the original settings apply again"
PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
LOCAL_NO_PROXY = ("localhost", "127.0.0.1", "::1", "host.docker.internal", *(f".{t}" for t in active_tlds()), "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")


def http_url(port=PROXY_PORT):
    return f"http://host.docker.internal:{int(port)}"


def socks_url(port=PROXY_PORT):
    return f"socks5h://host.docker.internal:{int(port)}"


def is_ours(url):
    """An HTTP_PROXY set by the panel, also when the active connection has changed since the project was turned on."""
    m = re.fullmatch(r"http://host\.docker\.internal:(\d{2,5})", url or "")
    return bool(m) and panel_port(int(m[1]))


UP_SECS = 100  # the panel waits 150 seconds; the rest is for putting things back


def _dk(args, timeout=30):
    return subprocess.run([dkr.DOCKER, *args], env=dkr.DOCKER_ENV, encoding="utf-8", errors="replace", capture_output=True, timeout=timeout)


def _up(args, services, timeout=UP_SECS):
    """`compose up` for those services only; "" on success, otherwise the cause."""
    try:
        r = _dk([*args, "up", "-d", "--no-build", "--no-deps", *services], timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"belum selesai dalam {timeout} detik"
    return (r.stderr or r.stdout).strip()[-200:] or f"kode {r.returncode}" if r.returncode else ""


def safe_path(p):
    """Path from a Docker label: absolute, exists, no symlink, no control characters, and inside the home folder (a project of the user)."""
    if not isinstance(p, str) or not p.startswith("/") or any(ord(c) < 32 for c in p) or ".." in p.split("/"):
        return None
    q = Path(p)
    try:
        if q.is_symlink() or not q.exists():
            return None
        r = q.resolve()
        r.relative_to(HOME.resolve())
    except (OSError, ValueError):
        return None
    return r


def inspect_all():
    """Containers (in any state) with their labels and environment, in one call."""
    ids = _dk(["ps", "-a", "-q", "--no-trunc"]).stdout.split()
    ids = [i for i in ids if re.fullmatch(r"[a-f0-9]{12,64}", i)]
    if not ids:
        return []
    r = _dk(["inspect", *ids], timeout=60)
    try:
        return json.loads(r.stdout) if r.returncode == 0 else []
    except ValueError:
        return []


def projects(items=None):
    """Group the containers per compose project by their labels. Containers without compose are ignored."""
    out = {}
    for c in inspect_all() if items is None else items:
        cfg = c.get("Config") or {}
        lab = cfg.get("Labels") or {}
        name = lab.get("com.docker.compose.project", "")
        svc = lab.get("com.docker.compose.service", "")
        if not PROJ_RE.fullmatch(name) or not SVC_RE.fullmatch(svc):
            continue
        env = dict(e.split("=", 1) for e in (cfg.get("Env") or []) if "=" in e)
        p = out.setdefault(name, dict(name=name, dir=lab.get("com.docker.compose.project.working_dir", ""), files=lab.get("com.docker.compose.project.config_files", ""), services={}))
        st = (c.get("State") or {}).get("Status", "")
        p["services"].setdefault(svc, []).append(dict(state=st, env=env))
    return out


def running_services(p):
    return sorted(s for s, cs in p["services"].items() if any(c["state"] == "running" for c in cs))


def proxy_env_of(p):
    """The HTTP_PROXY value that the running services see ('' when there is none, 'beragam' when they differ)."""
    vals = {c["env"].get("HTTP_PROXY") or c["env"].get("http_proxy") or "" for s in running_services(p) for c in p["services"][s] if c["state"] == "running"}
    return vals.pop() if len(vals) == 1 else ("beragam" if vals else "")


def override_path(name):
    if not PROJ_RE.fullmatch(name):
        raise WarpError("nama proyek tidak valid")
    return OVERRIDE_DIR / f"{name}.yaml"


def build_override(services, port=PROXY_PORT):
    """The extra YAML. Only values made here and service names that passed SVC_RE go into it."""
    for s in services:
        if not SVC_RE.fullmatch(s):
            raise WarpError("nama service tidak valid")
    noproxy = ",".join([*LOCAL_NO_PROXY, *sorted(services)])
    lines = [MARK, "services:"]
    for s in sorted(services):
        lines += [f"  {s}:", "    environment:"]
        for k in PROXY_KEYS:
            v = socks_url(port) if k.lower() == "all_proxy" else http_url(port)
            lines.append(f"      {k}: {v}")
        lines += [f"      NO_PROXY: {noproxy}", f"      no_proxy: {noproxy}", "    extra_hosts:", '      - "host.docker.internal:host-gateway"']
    return "\n".join(lines) + "\n"


def orig_files(p):
    """The original compose files. The label config_files of a container that the panel has created again also contains the extra file of the panel; that one
    must be filtered out, otherwise turning off the proxy never takes effect."""
    return [f for f in p["files"].split(",") if f and Path(f).parent != OVERRIDE_DIR]


def compose_args(p, override=None):
    files = [safe_path(f) for f in orig_files(p)]
    wd = safe_path(p["dir"])
    if wd is None or not files or any(f is None for f in files):
        raise WarpError("berkas compose proyek tidak ditemukan atau berada di luar home")
    args = ["compose", "-p", p["name"], "--project-directory", str(wd)]
    for f in files:
        args += ["-f", str(f)]
    if override:
        args += ["-f", str(override)]
    return args


def reachable(items=None, port=PROXY_PORT):
    """Is the local proxy on the Mac reachable from the container network? None = cannot be tested (no image that has bash/nc)."""
    seen = []
    for c in (inspect_all() if items is None else items)[:6]:
        img = (c.get("Config") or {}).get("Image", "")
        if img and img not in seen and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:@-]{0,200}", img):
            seen.append(img)
    for img in seen[:3]:
        for ep, cmd in (("bash", f"exec 3<>/dev/tcp/host.docker.internal/{int(port)}"), ("sh", f"nc -z -w 3 host.docker.internal {int(port)}")):
            r = _dk(["run", "--rm", "--add-host", "host.docker.internal:host-gateway", "--entrypoint", ep, img, "-c", cmd], timeout=40)
            if r.returncode == 0:
                return True
            if r.returncode not in (126, 127) and "executable file not found" not in (r.stderr or ""):
                return False
    return None


def status(exclude=(), probe=True):
    if not dkr.running():
        return []
    items = inspect_all()
    ps = projects(items)
    info = egress_info()
    reach = reachable(items, info["proxy_port"]) if probe and info["proxy_alive"] and ps else None
    res = []
    for name, p in sorted(ps.items()):
        if name in exclude:
            continue
        run = running_services(p)
        cur = proxy_env_of(p)
        base: dict = dict(id=name, name=name, kind="compose", state="running" if run else "stopped", supported=True, external=not (dkr.WWW / name).is_dir(), services=run)
        wd, files = safe_path(p["dir"]), [safe_path(f) for f in orig_files(p)]
        reason = "" if run else "tidak ada container yang berjalan"
        if run and (wd is None or not files or None in files):
            reason = "berkas compose tidak terbaca atau di luar home"
        uses = is_ours(cur)
        base.update(available=not reason, reason=reason, uses_warp=uses, other=bool(cur) and not uses, value=cur if cur != "beragam" else "", login=False, reachable=reach)
        res.append(base)
    return res


def set_project(name, on):
    if not dkr.running():
        raise WarpError("Docker belum berjalan")
    p = projects().get(name)
    if not p:
        raise WarpError(f"proyek compose '{name}' tidak ditemukan")
    run = running_services(p)
    if not run:
        raise WarpError("tidak ada container yang berjalan di proyek ini; jalankan dulu")
    info = egress_info()
    ov = override_path(name)
    if on:
        if not info["proxy_alive"]:
            raise WarpError(not_serving(info))
        if reachable(None, info["proxy_port"]) is False:
            raise WarpError("proxy tidak terjangkau dari dalam container (host.docker.internal)")
        if proxy_env_of(p) == http_url(info["proxy_port"]) and ov.exists():
            return "sudah menyala"
        OVERRIDE_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(OVERRIDE_DIR, 0o700)
        tmp = ov.with_suffix(".new")
        tmp.write_text(build_override(run, info["proxy_port"]))
        os.chmod(tmp, 0o600)
        os.replace(tmp, ov)
        args = compose_args(p, ov)
    else:
        if not ov.exists():
            return "tidak ada yang perlu dikembalikan"  # not made by the panel: do not touch it
        args = compose_args(p)
    err = _up(args, run)
    if err:
        if on:  # the old containers may already be stopped: start them again from the original file, and do not leave an extra file that never took effect
            ov.unlink(missing_ok=True)
            again = _up(compose_args(p), run, 40)
            err += f". Pengaturan asli BELUM berjalan lagi: {again}" if again else ". Pengaturan asli dikembalikan"
        raise WarpError("compose up gagal: " + err)
    if not on:
        ov.unlink(missing_ok=True)
    return "menyala" if on else "dimatikan"
