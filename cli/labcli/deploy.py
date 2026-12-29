"""macpanel deploy: deploy steps per site (git, composer, node, build, restart) and the deploy key for private repositories."""

import contextlib
import fcntl
import json
import re
import subprocess
import time
from pathlib import Path

from labcli import apache, gitrepo, siteroots, worker
from labcli.core import (
    APPS_DIR,
    ENV,
    HOME,
    LABBIN,
    MISE,
    PROTECTED,
    ROOT,
    SITES,
    die,
    sh,
    stream,
)
from labcli.nginx import LABEL
from labcli.phpenv import COMPOSER, fpm_off, php_binary, restart_fpm
from labcli.projects import meta_of, mise_x
from labcli.public import dump


def site_conf(name):
    if not re.fullmatch(LABEL, name or ""):
        die("nama situs tidak valid")
    if name in PROTECTED:
        die(f"situs sistem '{name}' tidak bisa di-deploy dari sini")
    p = SITES / f"{name}.conf"
    if not p.exists():
        die(f"situs '{name}' tidak ada atau sedang dijeda")
    return p.read_text()


def served(name):
    """(served folder, text of the config that decides it, Apache site?). For an Apache site nginx only forwards; the folder and its PHP are in the vhost."""
    t = site_conf(name)
    vhost = apache.SITES / f"{name}.conf"
    if f"proxy_pass http://127.0.0.1:{apache.PORT};" in t and vhost.exists():
        t = vhost.read_text()
        m = re.search(r'^\s*DocumentRoot\s+"([^"]+)"', t, re.MULTILINE)
        return (Path(m.group(1)).resolve() if m else None), t, True
    m = re.search(r"^\s*root\s+([^;\s]+);", t, re.MULTILINE)
    return (Path(m.group(1)).resolve() if m else None), t, False


def project(name):
    """Project folder (above public/ or the build output), which must be under ~/MacPanel/wwwroot. The PHP version comes from the FPM socket."""
    root, t, _ = served(name)
    if meta_of(APPS_DIR / name):
        return (APPS_DIR / name).resolve(), None  # a Go/Python/Next.js project
    if root is None:
        die("situs ini tidak punya root (bukan situs PHP/statis)")
    base = (ROOT / "wwwroot").resolve()
    d = siteroots.project_dir(root, base)
    if base not in d.parents:
        die("folder proyek harus di bawah ~/MacPanel/wwwroot")
    if not d.is_dir():
        die("folder proyek tidak ada")
    v = re.search(r"php-fpm-dev-(\d\.\d{1,2})\.sock", t)
    return d, (v.group(1) if v else None)


def node_pm(d):
    if (d / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (d / "package-lock.json").exists():
        return "npm"
    return None


def pkg_script(d, name):
    try:
        return name in (json.loads((d / "package.json").read_text()).get("scripts") or {})
    except (OSError, ValueError):
        return False


MAX_STEPS = 12  # same as maxSteps in internal/deploy/deploy.go and MAX_STEPS in ui/src/pages/Webhook.tsx

# Ticked to begin with on the Deploy tab; queue:restart joins them when the project has a queue worker.
DEFAULT_ON = {"git_pull", "composer_install", "node_install", "node_build", "fpm_restart"}
QUEUE_RE = re.compile(r"\bartisan (?:queue:work|queue:listen|horizon)\b")


def own_workers(d):
    """[(name, command)] of active workers whose working folder is exactly this project folder, so "api" never matches "api-2"."""
    return [(n, cmd) for n, wd, cmd in worker.folders("worker", stored=False) if wd == d]


def queue_workers(d):
    return [n for n, cmd in own_workers(d) if QUEUE_RE.search(cmd)]


def available(d, v):
    s = []
    if (d / ".git").exists():
        s.append(("git_pull", "Tarik perubahan terbaru (git pull --ff-only)"))
    if (d / "composer.json").exists() and Path(COMPOSER).exists():
        s += [
            ("composer_install", "composer install"),
            ("composer_install_nodev", "composer install --no-dev -o"),
            ("composer_update", "composer update"),
            ("dump_autoload", "composer dump-autoload -o"),
        ]
    if node_pm(d):
        s.append(("node_install", f"{node_pm(d)} install (sesuai lockfile)"))
    if node_pm(d) and pkg_script(d, "build"):
        s.append(("node_build", f"{node_pm(d)} run build"))
    if (d / "artisan").exists() and v:
        s += [
            ("artisan_migrate", "php artisan migrate --force"),
            ("artisan_storage_link", "php artisan storage:link"),
            ("artisan_optimize_clear", "php artisan optimize:clear"),
            ("artisan_optimize", "php artisan optimize"),
        ]
    if v:
        s.append(("fpm_restart", f"Mulai ulang FPM {v} (bersihkan opcache)"))
    if (d / "artisan").exists() and v:
        s.append(("artisan_queue_restart", "php artisan queue:restart"))  # after optimize:clear, which also wipes the restart signal from the cache
    m = meta_of(d)
    if m:
        if m["kind"] == "go":
            s.append(("go_build", "go build -o bin/app"))
        if m["kind"] == "python" and (d / "requirements.txt").exists():
            s.append(("pip_install", "pip install -r requirements.txt"))
        s.append(("app_restart", "Mulai ulang aplikasi (worker)"))
    others = [n for n, _ in own_workers(d) if not (m and n == d.name)]
    if others:
        s.append(("workers_restart", f"Mulai ulang worker proyek ini: {', '.join(others)}"))
    return s


def deploy_info(name):
    d, v = project(name)
    on = DEFAULT_ON | ({"artisan_queue_restart"} if queue_workers(d) else set())
    info = dict(site=name, dir=str(d), php=v, laravel=bool(v and (d / "artisan").is_file()), steps=[dict(id=i, label=l, on=i in on) for i, l in available(d, v)], git=None)
    if (d / ".git").exists():
        g = lambda *x: sh([gitrepo.GIT, "-C", str(d), *x]).stdout.strip()
        host, path, ssh = gitrepo.remote(d)
        keyed = gitrepo.deploy_site(d)
        info["git"] = dict(
            branch=g("rev-parse", "--abbrev-ref", "HEAD"),
            commit=g("log", "-1", "--format=%h %s")[:120],
            dirty=bool(g("status", "--porcelain")),
            remote=bool(g("remote")),
            host=host,
            path=path,
            ssh=ssh,
            deploy_key=bool(keyed),
            key_lost=bool(keyed and ssh and gitrepo.lacking(host, keyed)),
        )
    print(dump(info))


def pull(d):
    """git pull. Repositories cloned by the panel use the deploy key; ones set up by hand in Terminal keep using the owner's account key."""
    if not (d / ".git").exists():
        print("bukan repo git")
        return False
    site = gitrepo.deploy_site(d)
    if site:
        why = gitrepo.pull(d, site)
        if why:
            print(f"sebab: {why}", flush=True)
        return not why
    genv = dict(ENV, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND="ssh -o BatchMode=yes")
    return stream([gitrepo.GIT, "-C", str(d), "pull", "--ff-only"], cwd=str(d), env=genv, stdin=subprocess.DEVNULL) == 0


def restart_workers(d):
    names = [n for n, _ in own_workers(d)]
    if not names:
        print("proyek ini tidak punya worker")
    ok = bool(names)
    for n in names:
        r = sh([LABBIN, "worker", "restart", n])
        print((r.stdout + r.stderr).strip(), flush=True)
        ok = ok and r.returncode == 0
    return ok


def explain_missing(cmd):
    """After a step that failed: install.sh does not bring Node, pnpm or Go, and what mise says about that does not tell where to get them."""
    if cmd[0] != MISE:
        return
    if not Path(MISE).exists():
        print("mise belum terpasang; pasang di halaman Runtime, atau jalankan macpanel setup mise")
        return
    at = cmd.index("--") + 1
    if sh([*cmd[:at], "/usr/bin/which", cmd[at]]).returncode:
        print(f"{cmd[at]} belum terpasang; pasang di halaman Runtime")


def run_step(step, d, v, run=None):
    """run: what executes the command. The default is stream (looked up at call time, so that tests can replace it); a restore uses one with a time limit."""
    genv = dict(ENV, GIT_TERMINAL_PROMPT="0", COMPOSER_NO_INTERACTION="1", COMPOSER_ALLOW_SUPERUSER="0")
    phpx = php_binary(v) if v else "/opt/homebrew/bin/php"
    pm = node_pm(d)
    mt = meta_of(d)
    cmds = {
        "composer_install": [phpx, COMPOSER, "install", "--no-interaction", "--prefer-dist"],
        "composer_install_nodev": [phpx, COMPOSER, "install", "--no-interaction", "--prefer-dist", "--no-dev", "-o"],
        "composer_update": [phpx, COMPOSER, "update", "--no-interaction"],
        "dump_autoload": [phpx, COMPOSER, "dump-autoload", "-o", "--no-interaction"],
        "validate": [phpx, COMPOSER, "validate", "--no-interaction"],
        "artisan_key": [phpx, "artisan", "key:generate", "--no-interaction"],
        "artisan_migrate": [phpx, "artisan", "migrate", "--force"],
        "artisan_storage_link": [phpx, "artisan", "storage:link"],
        "artisan_optimize_clear": [phpx, "artisan", "optimize:clear"],
        "artisan_optimize": [phpx, "artisan", "optimize"],
        "artisan_queue_restart": [phpx, "artisan", "queue:restart"],
    }
    if pm == "pnpm":
        cmds["node_install"] = [MISE, "exec", "--", "pnpm", "install", "--frozen-lockfile"]
        cmds["node_build"] = [MISE, "exec", "--", "pnpm", "run", "build"]
    if pm == "npm":
        cmds["node_install"] = [MISE, "exec", "--", "npm", "ci"]
        cmds["node_build"] = [MISE, "exec", "--", "npm", "run", "build"]
    if mt:
        rv = mt["runtime"]
        if mt["kind"] == "go":
            cmds["go_build"] = mise_x("go", rv, "go", "build", "-o", "bin/app", ".")
        if mt["kind"] == "python":
            cmds["pip_install"] = [str(d / ".venv/bin/python"), "-m", "pip", "install", "-r", "requirements.txt"]
        if mt["kind"] == "nextjs" and pm:
            args = {"pnpm": [["pnpm", "install", "--frozen-lockfile"], ["pnpm", "run", "build"]], "npm": [["npm", "ci"], ["npm", "run", "build"]]}[pm]
            cmds["node_install"], cmds["node_build"] = mise_x("nextjs", rv, *args[0]), mise_x("nextjs", rv, *args[1])
    print(f"== {step} ==", flush=True)
    if step == "git_pull":
        ok = pull(d)
        print(f"-- git_pull: {'ok' if ok else 'gagal'}", flush=True)
        return ok
    if step == "workers_restart":
        return restart_workers(d)
    if step == "app_restart":
        if not mt:
            print("bukan proyek aplikasi")
            return False
        r = sh([LABBIN, "worker", "restart", d.name])
        print((r.stdout + r.stderr).strip())
        return r.returncode == 0
    if step == "fpm_restart":
        if not v:
            print("situs ini tidak memakai FPM")
            return False
        if fpm_off(v):
            print(f"FPM {v} sedang dimatikan, jadi tidak dimulai ulang")  # its opcache was lost when FPM stopped
            return True
        ok = restart_fpm(v)
        print("FPM dimulai ulang" if ok else "FPM tidak menjawab")
        return ok
    if step not in cmds:
        print(f"langkah tidak tersedia untuk proyek ini: {step}")
        return False
    link = d / "public/storage"
    if step == "artisan_storage_link" and link.is_symlink() and not link.exists():
        link.unlink()  # broken (the project was moved): artisan thinks there is no link, then fails because the name is taken
    try:
        rc = (run or stream)(cmds[step], cwd=str(d), env=genv, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        rc = 127
    if rc:
        explain_missing(cmds[step])
    print(f"-- {step}: {'ok' if rc == 0 else 'gagal (kode ' + str(rc) + ')'}", flush=True)
    return rc == 0


LOCKS = HOME / ".config/macminiops/deploy"
LOCK_WAIT = 120  # seconds


@contextlib.contextmanager
def only_one(name):
    """One deploy per site: two git/composer/npm runs at the same time in one folder damage each other, and the panel, the webhook and the terminal do not
    know about each other. flock is released by itself when the process dies."""
    p = LOCKS / f"{name}.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w") as f:
        for i in range(LOCK_WAIT + 1):
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if i == 0:
                    print("menunggu deploy lain untuk situs ini selesai…", flush=True)
                if i == LOCK_WAIT:
                    die("deploy lain untuk situs ini masih berjalan; coba lagi setelah selesai")
                time.sleep(1)
        yield


def key_cmd(a):
    """The public key to paste into the repository. The private key is never printed."""
    site = a.site or None
    if site and not re.fullmatch(LABEL, site):
        die("nama situs tidak valid")
    made = gitrepo.make_key(site) if a.create else False
    pub = gitrepo.public_key(site)
    if a.json:
        print(dump(dict(exists=bool(pub), key=pub, own=bool(site and (gitrepo.DIR / f"site-{site}").exists()))))
        return
    if not pub:
        die("kunci deploy belum dibuat: macpanel deploy key --create")
    if made:
        print("OK: kunci deploy dibuat. Tempel baris di bawah ini di pengaturan repositorinya (Deploy keys), cukup akses baca:")
    print(pub)


def host_cmd(a):
    """Fingerprint of a git server: shown first, accepted once. After that, a server with another key is refused."""
    host = gitrepo.check_host(a.host)
    if a.accept:
        gitrepo.accept(host, a.accept)
        print(f"OK: sidik jari {host} dicatat")
        return
    i = gitrepo.host_info(host)
    if a.json:
        print(dump(i))
        return
    print(f"{host} {i['type']} {i['fingerprint']}".replace("  ", " "))
    print({True: "sama dengan yang diumumkan penyedianya", False: "BERBEDA dari yang diumumkan penyedianya: jangan diterima", None: "cocokkan dengan yang diumumkan penyedianya"}[i["official"]])
    if not i["known"]:
        print(f"Menerimanya: macpanel deploy host {host} --accept {i['fingerprint']}")


def use_key(a):
    """Move a repository that was set up in Terminal to the deploy key, or back to the account key."""
    d, _ = project(a.site)
    if not (d / ".git").exists():
        die("situs ini bukan repositori git")
    if a.key == "account":
        gitrepo.mark(d, "")
        print("OK: git pull di situs ini kembali memakai kunci akun Mac Anda")
        return
    host, _, ssh = gitrepo.remote(d)
    if not ssh:
        die("alamat repositorinya bukan git@host:path, jadi tidak memakai kunci SSH")
    if why := gitrepo.lacking(host, a.site):
        die(why)
    gitrepo.mark(d, a.site)
    print("OK: git pull di situs ini sekarang memakai kunci deploy")


def deploy(a):
    if a.act in ("key", "host", "use-key"):
        return {"key": key_cmd, "host": host_cmd, "use-key": use_key}[a.act](a)
    return deploy_info(a.site)
