"""macpanel docker: containers, images and Compose projects (Colima) with the security policy for Compose."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from labcli.core import HOME, ROOT, die

WWW = (ROOT / "wwwroot").resolve()


SOCK = HOME / ".colima/default/docker.sock"


DOCKER = "/opt/homebrew/bin/docker"


DOCKER_ENV = dict(os.environ, PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", DOCKER_HOST=f"unix://{SOCK}", HOME=str(HOME), DOCKER_CLI_HINTS="false", NO_COLOR="1")


DOCKER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\Z")


ID_RE = re.compile(r"^[a-f0-9]{6,64}\Z")


# [host[:port]/]name[:tag][@digest]; only the tag may have capitals (minio/minio:RELEASE.2025-...). Same as dockerRefRE in internal/docker.
REF_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,200}(:[0-9]{1,5}/[a-z0-9._/-]{1,200})?(:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?(@sha256:[a-f0-9]{64})?\Z")


PROJ_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,60}\Z")


PING_SECS = 10


ACTION_SECS = 110  # `docker stop` waits for the stop_grace_period of the container; the panel waits 120 seconds


COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")


def _run(args, timeout):
    # Container logs and labels are arbitrary bytes, not always UTF-8.
    return subprocess.run([DOCKER, *args], env=DOCKER_ENV, encoding="utf-8", errors="replace", capture_output=True, timeout=timeout)


def dk(*args, timeout=120, check=False, stream=False):
    if not Path(DOCKER).exists():
        die("Docker belum terpasang (halaman Aplikasi: Docker)")
    if stream:
        return subprocess.run([DOCKER, *args], env=DOCKER_ENV).returncode
    try:
        r = _run(args, timeout)
    except subprocess.TimeoutExpired:
        die(f"docker {args[0]} belum selesai dalam {timeout} detik; periksa lagi sebentar lagi, atau nyalakan ulang Docker bila tetap macet")
    if check and r.returncode:
        die((r.stderr or r.stdout).strip()[-300:] or "perintah docker gagal")
    return r


def ping():
    """up, down, or stuck (its socket exists but does not answer). Whatever is going to change something must tell stuck from down: the VM is still alive."""
    if not SOCK.exists() or not Path(DOCKER).exists():
        return "down"
    try:
        return "up" if _run(["version", "--format", "{{.Server.Version}}"], PING_SECS).returncode == 0 else "down"
    except subprocess.TimeoutExpired:
        return "stuck"


def running():
    return ping() == "up"


STUCK = "Docker tidak menjawab. Hentikan lalu nyalakan lagi dari halaman Aplikasi (macpanel service restart docker)"


def need_running():
    if not Path(DOCKER).exists():
        die("Docker belum terpasang (halaman Aplikasi: Docker)")
    st = ping()
    if st != "up":
        die(STUCK if st == "stuck" else "Docker belum berjalan (jalankan dari halaman Aplikasi atau menu Docker)")


def jlines(out):
    res = []
    for ln in out.splitlines():
        ln = ln.strip()
        if ln:
            try:
                res.append(json.loads(ln))
            except ValueError:
                pass
    return res


def status():
    inst = Path(DOCKER).exists()
    st = dict(installed=inst, running=False, version="", containers=0, running_containers=0, images=0)
    now = ping() if inst else "down"
    if now == "stuck":
        die(STUCK)
    if now == "up":
        st["running"] = True
        st["version"] = dk("version", "--format", "{{.Server.Version}}").stdout.strip()
        cs = jlines(dk("ps", "-a", "--format", "{{json .}}").stdout)
        st["containers"], st["running_containers"] = len(cs), sum(1 for c in cs if c.get("State") == "running")
        st["images"] = len(jlines(dk("images", "--format", "{{json .}}").stdout))
    return st


def containers():
    out = []
    for c in jlines(dk("ps", "-a", "--format", "{{json .}}", check=True).stdout):
        out.append(
            dict(
                id=c.get("ID", "")[:12],
                name=c.get("Names", ""),
                image=c.get("Image", ""),
                state=c.get("State", ""),
                status=c.get("Status", ""),
                ports=c.get("Ports", ""),
                project=(re.search(r"com\.docker\.compose\.project=([^,]+)", c.get("Labels", "")) or [None, ""])[1],
            )
        )
    return out


def images():
    return [
        dict(id=i.get("ID", "")[:12], repo=i.get("Repository", ""), tag=i.get("Tag", ""), size=i.get("Size", ""), created=i.get("CreatedSince", ""))
        for i in jlines(dk("images", "--format", "{{json .}}", check=True).stdout)
    ]


def compose_file(d):
    for f in COMPOSE_FILES:
        if (d / f).is_file() and not (d / f).is_symlink():
            return d / f
    return None


def projects():
    res = []
    if not WWW.is_dir():
        return res
    for d in sorted(p for p in WWW.iterdir() if p.is_dir() and not p.is_symlink()):
        f = compose_file(d)
        if f:
            res.append(dict(name=d.name, file=f.name))
    return res


def proj_dir(name):
    if not PROJ_RE.match(name or ""):
        die("nama proyek tidak valid")
    d = (WWW / name).resolve()
    if d.parent != WWW or not d.is_dir() or (WWW / name).is_symlink():
        die("proyek tidak ada di wwwroot")
    f = compose_file(d)
    if not f:
        die("tidak ada compose.yaml / docker-compose.yml di folder proyek")
    return d, f


# An allowlist, not a blocklist: every version of Compose adds keys, and some of them open a way out of the container. `provider` runs a program on this Mac,
# `use_api_socket` gives the container the Docker socket, `device_cgroup_rules` opens the disk of the VM. Unknown keys are rejected.
SERVICE_KEYS = frozenset(
    "annotations attach blkio_config build cap_drop cgroup command configs container_name cpu_count cpu_percent cpu_period cpu_quota cpu_rt_period cpu_rt_runtime cpu_shares cpus cpuset "
    "depends_on deploy develop dns dns_opt dns_search domainname entrypoint env_file environment expose external_links extra_hosts group_add healthcheck hostname image init "
    "ipc label_file labels links logging mac_address mem_limit mem_reservation mem_swappiness memswap_limit network_mode networks oom_kill_disable oom_score_adj pid "
    "pids_limit platform ports post_start pre_stop profiles pull_policy read_only restart scale secrets security_opt shm_size stdin_open stop_grace_period stop_signal "
    "storage_opt tmpfs tty ulimits user volumes volumes_from working_dir".split()
)
BUILD_KEYS = frozenset(
    "additional_contexts args cache_from cache_to context dockerfile dockerfile_inline extra_hosts labels network no_cache no_cache_filter platforms provenance pull sbom secrets "
    "shm_size tags target ulimits".split()
)
TOP_KEYS = frozenset("configs name networks secrets services version volumes".split())
# Besides these values, only sharing with another service in the same file is allowed ("service:<name>"), not with the host or another container.
NAMESPACES = {"network_mode": ("none", "bridge", "default"), "pid": (), "ipc": ("none", "private", "shareable"), "cgroup": ("private",)}


def _inside(p, root):
    try:
        rp = Path(str(p)).resolve()
    except (OSError, ValueError, RuntimeError):
        return False
    return rp == root or root in rp.parents


def policy_errors(cfg, own=None):
    """Check the result of `compose_cfg` (already normalized) against the security policy. Host files may only come from wwwroot. own = the folder of an app
    from the catalog: the content of its file comes from a third party, so only that folder itself, and no volumes or networks of other projects."""
    errs, files = [], []  # files: (service, key, path on this Mac)
    for k, v in cfg.items():
        if v and k not in TOP_KEYS and not k.startswith("x-"):
            errs.append(f"compose: {k} tidak diizinkan")
    for name, s in (cfg.get("services") or {}).items():
        for k, v in s.items():
            if v and k not in SERVICE_KEYS and not k.startswith("x-"):
                errs.append(f"{name}: {k} tidak diizinkan")
        for k, ok in NAMESPACES.items():
            v = str(s.get(k) or "")
            if v and v not in ok and not v.startswith("service:"):
                errs.append(f"{name}: {k}={v} tidak diizinkan")
        for v in s.get("volumes_from") or []:
            if str(v).startswith("container:"):
                errs.append(f"{name}: volumes_from={v} tidak diizinkan")
        for v in s.get("security_opt") or []:
            if not re.fullmatch(r"no-new-privileges([:=]true)?", str(v)):  # a custom seccomp profile file is the same as unconfined
                errs.append(f"{name}: security_opt {v} tidak diizinkan")
        if any(h.get("privileged") for k in ("post_start", "pre_stop") for h in s.get(k) or []):
            errs.append(f"{name}: privileged tidak diizinkan")
        if (((s.get("deploy") or {}).get("resources") or {}).get("reservations") or {}).get("devices"):
            errs.append(f"{name}: devices tidak diizinkan")
        for p in s.get("ports") or []:
            if p.get("host_ip") != "127.0.0.1":  # without `published` Docker picks a random port on all interfaces
                pub = p.get("published") or p.get("target")
                errs.append(f'{name}: port {pub} harus diikat ke 127.0.0.1 (tulis "127.0.0.1:{pub}:{p.get("target")}")')
        for v in s.get("volumes") or []:
            if v.get("type") in ("volume", "tmpfs", "image"):
                continue
            src = str(v.get("source", ""))
            files.append((name, "mount", src))
            if v.get("type") != "bind" or "docker.sock" in src:
                errs.append(f"{name}: mount {src} di luar wwwroot atau berisi docker.sock")
        files += [(name, k, f.get("path") if isinstance(f, dict) else f) for k in ("env_file", "label_file") for f in s.get(k) or []]
        b = s.get("build") or {}
        if isinstance(b, str):
            b = {"context": b}
        for k, v in b.items():
            if v and k not in BUILD_KEYS:
                errs.append(f"{name}: build.{k} tidak diizinkan")
        if b:
            files += [(name, "build context", b.get("context")), (name, "dockerfile", Path(str(b.get("context"))) / str(b.get("dockerfile") or "Dockerfile"))]
            if b.get("network") not in (None, "", "none", "default"):
                errs.append(f"{name}: build.network={b['network']} tidak diizinkan")
            for v in [*(b.get("cache_from") or []), *(b.get("cache_to") or [])]:
                if re.search(r'(^|,)[\s"]*(src|dest)\s*=', str(v), re.I):  # type=local reads or writes any folder on this Mac
                    errs.append(f"{name}: build.cache tidak diizinkan")
            files += [(name, f"additional_contexts {k}", v) for k, v in (b.get("additional_contexts") or {}).items() if str(v).startswith(("/", ".", "~", "oci-layout:"))]
    for kind in ("secrets", "configs"):
        files += [(k, kind, v["file"]) for k, v in (cfg.get(kind) or {}).items() if (v or {}).get("file")]
    for name, k, f in files:
        if own is None and not _inside(f, WWW):
            errs.append(f"{name}: {k} {f} di luar wwwroot")
        if own is not None and not _inside(f, own):
            errs.append(f"{name}: {k} {f} di luar folder aplikasi")
    for vn, v in (cfg.get("volumes") or {}).items():
        o = (v or {}).get("driver_opts") or {}
        dev = str(o.get("device", ""))
        if dev or "bind" in str(o.get("o", "")) or (v or {}).get("driver") not in (None, "", "local"):
            if not dev or not _inside(dev, WWW if own is None else own):
                errs.append(f"volume {vn}: driver_opts/driver tidak diizinkan (hanya volume lokal biasa atau device di wwwroot)")
    for nn, v in (cfg.get("networks") or {}).items():
        if (v or {}).get("driver") not in (None, "", "bridge") or (v or {}).get("name") == "host":
            errs.append(f"network {nn}: hanya jaringan bridge yang diizinkan")
    if own is not None:
        for kind in ("volumes", "networks"):
            for k, v in (cfg.get(kind) or {}).items():
                if (v or {}).get("external") or not str((v or {}).get("name", "")).startswith(f"{cfg.get('name')}_"):
                    errs.append(f"{k}: {kind} milik proyek lain tidak diizinkan")
    return errs


def host_programs(cfg):
    """Services that run a program on this Mac. `compose down` runs it too, so a file like this must not reach Docker at all."""
    return [f"{n}: provider tidak diizinkan" for n, v in (cfg.get("services") or {}).items() if v.get("provider")]


def compose_cfg(d, f):
    # --no-env-resolution: without it the content of env_file is already merged into `environment` and its path is lost, so it cannot be checked.
    r = dk("compose", "-f", str(f), "--project-directory", str(d), "-p", d.name, "config", "--no-env-resolution", "--format", "json", timeout=60)
    if r.returncode and "unknown flag" in (r.stderr or ""):
        die("docker-compose terlalu lama untuk pemeriksaan keamanan. Perbarui dulu: brew upgrade docker-compose")
    if r.returncode:
        die("compose.yaml tidak valid: " + (r.stderr or r.stdout).strip()[-300:])
    try:
        return json.loads(r.stdout)
    except ValueError:
        die("keluaran compose tidak terbaca")


def cmd_compose(a):
    if a.act == "list":
        print(json.dumps(dict(projects=projects())))
        return
    need_running()
    d, f = proj_dir(a.project)
    base = ["compose", "-f", str(f), "--project-directory", str(d), "-p", d.name]
    if a.act == "up":
        errs = policy_errors(compose_cfg(d, f))
        if errs:
            die("ditolak oleh kebijakan keamanan: " + "; ".join(errs))
        sys.exit(dk(*base, "up", "-d", "--remove-orphans", stream=True))
    if a.act == "down":
        errs = host_programs(compose_cfg(d, f))
        if errs:
            die("ditolak oleh kebijakan keamanan: " + "; ".join(errs))
        sys.exit(dk(*base, "down", stream=True))
    if a.act == "ps":
        print(
            json.dumps(
                dict(
                    services=[
                        dict(
                            name=c.get("Service", ""),
                            state=c.get("State", ""),
                            status=c.get("Status", ""),
                            ports=c.get("Publishers") and ",".join(f"{p.get('URL', '')}:{p.get('PublishedPort')}->{p.get('TargetPort')}" for p in c.get("Publishers") if p.get("PublishedPort")) or "",
                        )
                        for c in jlines(dk(*base, "ps", "-a", "--format", "json", check=True).stdout)
                    ]
                )
            )
        )
        return
    if a.act == "logs":
        r = dk(*base, "logs", "--no-color", "--tail", str(max(1, min(a.n, 500))), check=True)
        print(r.stdout + r.stderr)


def target(x):
    if not (DOCKER_NAME_RE.match(x or "") or ID_RE.match(x or "")):
        die("nama/id container tidak valid")
    return x


def cmd_container(a):
    need_running()
    t = target(a.target)
    if a.act == "logs":
        r = dk("logs", "--tail", str(max(1, min(a.n, 500))), t, check=True)
        print(r.stdout + r.stderr)
        return
    if a.act == "remove":
        r = dk("rm", "-f", t, check=True)
        print("OK: container dihapus")
        return
    dk(a.act, t, check=True, timeout=ACTION_SECS)
    print(f"OK: container {a.act}")


def cmd_image(a):
    need_running()
    if a.act == "prune":
        r = dk("image", "prune", "-f", check=True)
        print(r.stdout.strip() or "OK")
        return
    if not REF_RE.match(a.ref or ""):
        die("referensi image tidak valid")
    if a.act == "pull":
        sys.exit(dk("pull", a.ref, stream=True))
    r = dk("rmi", a.ref, check=True)
    print("OK: image dihapus")
