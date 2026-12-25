"""Proxy of the active connection for Docker apps in the catalog (starting with ScopeWeaver).

ScopeWeaver ignores HTTP_PROXY from the environment ON PURPOSE; it has its own setting, a "global egress proxy" for all traffic to targets ("so no host leaks
the real source IP"), stored in the `settings` table of its PostgreSQL and read at start. That is why the proxy is set by writing that one row and then
restarting the app container, not through an environment variable.

Security: the only values that may be written are `socks5://host.docker.internal:<port>` or empty (strict regex), and the SQL is fixed, so there is no room for
injection. No shell from a string. The proxy is only turned on when the active connection is serving. The name `uses_warp` and the file `warp-apps.json` are
kept for compatibility; they mean "uses the panel's proxy", through any connection.
"""

import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from labcli import docker as dkr
from labcli import dockerapps as da
from labcli.core import HOME
from labcli.warp import PROXY_PORT, WarpError, egress_info, not_serving, panel_port

STATE = HOME / ".config" / "macminiops" / "warp-apps.json"
VAL_RE = re.compile(r"socks5://host\.docker\.internal:[0-9]{2,5}")  # always used with fullmatch: `$` also matches before a final newline
IDENT_RE = re.compile(r"[a-z][a-z0-9_]{0,31}")
ENV_RE = re.compile(r"^([A-Z_]+)=(.*)$")


def our_value(port=PROXY_PORT):
    return f"socks5://host.docker.internal:{int(port)}"


def is_ours(value):
    """A value made by the panel, also when the active connection has changed since the app was turned on."""
    return bool(value and VAL_RE.fullmatch(value)) and panel_port(int(value.rsplit(":", 1)[1]))


def spec(m):
    """The proxy configuration in the app's manifest, or None when the app does not support it."""
    p = m.get("proxy")
    if not isinstance(p, dict) or p.get("kind") != "pg_setting":
        return None
    for k in ("service", "app_service", "key"):
        if not isinstance(p.get(k), str) or not IDENT_RE.fullmatch(p[k].replace("-", "_")):
            return None
    return p


def need_spec(m):
    sp = spec(m)
    if sp is None:
        raise WarpError(f"aplikasi '{m.get('id')}' tidak mendukung proxy dari panel")
    return sp


def mask(value):
    """The value for display: without user:password. The flag `login` is set when there are credentials."""
    if not value:
        return {"shown": "", "login": False}
    try:
        u = urlsplit(value)
        host = u.hostname or ""
        shown = f"{u.scheme}://{host}" + (f":{u.port}" if u.port else "")
        return {"shown": shown, "login": bool(u.username or u.password)}
    except ValueError:
        return {"shown": "(tidak terbaca)", "login": False}


def _dk(args, input=None, timeout=30):
    cmd = [dkr.DOCKER, *args]
    try:
        return subprocess.run(cmd, env=dkr.DOCKER_ENV, encoding="utf-8", errors="replace", input=input, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"docker {args[0]} belum selesai dalam {timeout} detik")


def find_container(m, service):
    r = _dk(["ps", "-a", "--filter", f"label=com.docker.compose.project={m['dir']}", "--filter", f"label=com.docker.compose.service={service}", "--format", "{{.Names}}|{{.State}}"])
    for ln in r.stdout.splitlines():
        name, _, state = ln.partition("|")
        if name:
            return name, state
    return None, ""


def env_vals(d):
    out = {}
    try:
        for ln in (Path(d) / ".env").read_text().splitlines():
            mt = ENV_RE.match(ln.strip())
            if mt:
                out[mt.group(1)] = mt.group(2)
    except OSError:
        pass
    return out


def _db_ident(m):
    ev = env_vals(da.app_dir(m))
    u, db = ev.get("POSTGRES_USER", ""), ev.get("POSTGRES_DB", "")
    if not (IDENT_RE.fullmatch(u) and IDENT_RE.fullmatch(db)):
        raise WarpError("nama pengguna/database aplikasi tidak terbaca dari .env")
    return u, db


def _psql(m, pg, sql):
    u, db = _db_ident(m)
    r = _dk(["exec", "-i", pg, "psql", "-U", u, "-d", db, "-v", "ON_ERROR_STOP=1", "-tA", "-f", "-"], input=sql)
    if r.returncode:
        raise WarpError("database aplikasi menolak: " + (r.stderr or r.stdout).strip()[-160:])
    return r.stdout.strip()


def read_value(m):
    sp = need_spec(m)
    pg, state = find_container(m, sp["service"])
    if not pg or state != "running":
        raise WarpError("database aplikasi belum berjalan")
    return _psql(m, pg, f"SELECT value FROM settings WHERE key = '{sp['key']}';"), pg


PREV_RE = re.compile(r"(https?|socks5)://[A-Za-z0-9._~:@%+=-]{1,250}")


def restore_value(rec):
    """The value that is put back when turned off: the user's old proxy if there is one AND it is safe to insert into an SQL literal, otherwise empty."""
    prev = (rec or {}).get("prev", "")
    return prev if isinstance(prev, str) and PREV_RE.fullmatch(prev) else ""


def write_value(m, pg, value, restoring=False):
    """The only way to write to the app's database. Turning on may only write the panel's value (exact pattern); only the path that puts things back
    (`restoring=True`, the value has already passed restore_value) may write the user's old proxy."""
    ok = value == "" or VAL_RE.fullmatch(value) or (restoring and PREV_RE.fullmatch(value))
    if not ok:
        raise WarpError("nilai proxy ditolak")
    sp = need_spec(m)
    _psql(m, pg, f"INSERT INTO settings(key, value) VALUES ('{sp['key']}', '{value}') ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();")


def reachable(pg, port=PROXY_PORT):
    """From the container network: whether the local proxy on the Mac can be reached through host.docker.internal."""
    img = _dk(["inspect", pg, "--format", "{{.Config.Image}}"]).stdout.strip()
    if not img:
        return False
    cmd = f"exec 3<>/dev/tcp/host.docker.internal/{int(port)}"
    r = _dk(["run", "--rm", "--add-host", "host.docker.internal:host-gateway", "--entrypoint", "bash", img, "-c", cmd], timeout=40)
    return r.returncode == 0


def load_state():
    try:
        d = json.loads(STATE.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(d):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".new")
    tmp.write_text(json.dumps(d))
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)


def app_status(m, probe=True):
    sp = spec(m)
    st = da.status(m)
    base = {"id": m["id"], "name": m["name"], "state": st["state"], "supported": sp is not None}
    if sp is None:
        return base
    base.update(available=False, reason="", uses_warp=False, other=False, value="", login=False, reachable=None)
    if st["state"] not in ("running", "stopped"):
        base["reason"] = "aplikasi belum terpasang"
        return base
    if not dkr.running():
        base["reason"] = "Docker belum berjalan"
        return base
    try:
        value, pg = read_value(m)
    except WarpError as e:
        base["reason"] = str(e)
        return base
    mk = mask(value)
    info = egress_info()
    base.update(available=True, value=mk["shown"], login=mk["login"], uses_warp=is_ours(value), other=bool(value) and not is_ours(value))
    if probe and info["proxy_alive"]:
        base["reachable"] = reachable(pg, info["proxy_port"])
    return base


def apps_status(probe=True):
    from labcli import dockerproxy as dp

    cat = [m for m in da.manifests().values() if spec(m)]
    # Only the ones that are really installed: a catalog app that was removed must not stay in the list.
    apps = [a for a in (app_status(m, probe) for m in cat) if a["state"] in ("running", "stopped")]
    docker = False
    try:
        docker = bool(dkr.running())
        apps += dp.status(exclude={m["dir"] for m in cat}, probe=probe)
    except (OSError, subprocess.SubprocessError):  # a Docker that fails to answer must not break the catalog list
        pass
    apps.sort(key=lambda a: str(a.get("name", "")).lower())
    return {"apps": apps, "docker": docker}


def _restart(m):
    sp = need_spec(m)
    name, state = find_container(m, sp["app_service"])
    if not name:
        raise WarpError("container aplikasi tidak ditemukan")
    r = _dk(["restart", name], timeout=90)
    if r.returncode:
        raise WarpError("restart container gagal: " + (r.stderr or r.stdout).strip()[-160:])


def app_set(app_id, on):
    cat = da.manifests().get(app_id or "")
    if cat is None or not spec(cat):
        from labcli import dockerproxy as dp

        if cat is not None:  # in the catalog but without built-in proxy support: do not handle it through the general path
            raise WarpError(f"aplikasi '{app_id}' tidak mendukung proxy dari panel")
        return dp.set_project(app_id, on)
    m = cat
    if not spec(m):
        raise WarpError(f"aplikasi '{app_id}' tidak mendukung proxy dari panel")
    if not dkr.running():
        raise WarpError("Docker belum berjalan")
    value, pg = read_value(m)
    info = egress_info()
    ours = our_value(info["proxy_port"])
    state = load_state()
    if on:
        if not info["proxy_alive"]:
            raise WarpError(not_serving(info))
        if not reachable(pg, info["proxy_port"]):
            raise WarpError("proxy tidak terjangkau dari dalam container (host.docker.internal)")
        if value == ours:
            return "sudah menyala"
        if value and not is_ours(value):
            if not PREV_RE.fullmatch(value):
                raise WarpError("proxy yang terpasang di aplikasi ini berisi karakter yang tidak bisa dikembalikan nanti; catat lalu kosongkan dulu di aplikasinya")
            save_state(dict(state, **{app_id: {"prev": value}}))  # the user's own proxy: save it, put it back when turned off
        write_value(m, pg, ours)
    else:
        if not is_ours(value):
            return "tidak ada yang perlu dikembalikan"  # not a proxy of the panel: leave it alone
        write_value(m, pg, restore_value(state.get(app_id)), restoring=True)
        save_state({k: v for k, v in state.items() if k != app_id})
    try:
        _restart(m)
    except WarpError:  # the app is still running with the old value: the record must match, so that the next attempt restarts it again
        write_value(m, pg, value, restoring=True)
        save_state(state)
        raise
    return "menyala" if on else "dimatikan"
