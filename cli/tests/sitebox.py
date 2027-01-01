"""Sandbox for testing the site commands end to end: the REAL addsite.sh and labcli modules run as separate processes in a fake HOME, MACPANEL_HOME, and
Homebrew prefix. nginx, mkcert, httpd, php, composer, brew, mise, and pgrep are stubs that record their calls in $STUB/calls and can be made to fail with
marker files. sandbox-exec refuses writes outside the temporary folder, the network, and running anything from /opt/homebrew or launchctl, so this machine
cannot be touched even if a path slips through.

What this proves: the order, the files that are written and cleaned up, the exit codes, and the messages. What it does NOT prove: the behavior of the real
nginx, Apache, mkcert, PHP-FPM, and launchd.
"""

import contextlib
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SANDBOX = "/usr/bin/sandbox-exec"

# stall NAME: with the flag NAME, stand still until somebody stops it, and say so in `calls`. Not `sleep`: bash loses a signal that arrives just before it starts a
# program, and the sleep then ran to its end, longer than macpanel waits for a step that is stopped. Perl writes the line itself, so after that the signal counts.
HEAD = r"""#!/bin/bash
echo "$(basename "$0") $*" >> "$STUB/calls"
stall() {
  [ -f "$STUB/$1" ] || return 0
  exec /usr/bin/perl -e 'open my $f, ">>", $ARGV[0] or die; print $f "$ARGV[1]\n"; close $f; sleep 30' "$STUB/calls" "$1"
}
"""
HOSTKEY = "QUFBQSBrdW5jaSBob3N0IHRpcnVhbiB1bnR1ayB0ZXM="  # not a real key; just valid base64
NGINX = r"""if [ "$1" = -s ]; then [ ! -f "$STUB/reload-fail" ]; exit; fi
[ -f "$STUB/nginx-t-fail" ] && { echo "nginx: [emerg] gagal sengaja" >&2; exit 1; }
for f in "$MACPANEL_HOME"/server/nginx/sites/*.conf "$MACPANEL_HOME"/server/nginx/public/*.conf; do
  [ -e "$f" ] || continue
  grep -q RUSAK "$f" && { echo "nginx: [emerg] unknown directive \"RUSAK\" in $f:1" >&2; exit 1; }
  for c in $(sed -n 's/^ *ssl_certificate[_key]* *\(.*\);/\1/p' "$f"); do
    [ -f "$c" ] || { echo "nginx: [emerg] cannot load certificate \"$c\"" >&2; exit 1; }
  done
done
echo "nginx: configuration file test is successful" >&2"""
MKCERT = r"""stall mkcert-slow
[ -f "$STUB/mkcert-stubborn" ] && { trap '' INT TERM; echo mkcert-stubborn >> "$STUB/calls"; sleep 1.5; }
[ -f "$STUB/mkcert-fail" ] && { echo "ERROR: mkcert gagal sengaja" >&2; exit 1; }
pem="$2"; key="$4"; shift 4
echo "cert:$*" > "$pem"; echo key > "$key"
exit 0"""
HTTPD = r"""case " $* " in *" -t "*) [ -f "$STUB/httpd-t-fail" ] && { echo "AH00526: Syntax error (sengaja)" >&2; exit 1; }; echo "Syntax OK" >&2;; esac
exit 0"""
PHP = r"""v="$(basename "$(dirname "$(dirname "$0")")")"; v="${v#php@}"; so="$SITEBOX_BREW/lib/php/$v"; confd="$SITEBOX_BREW/etc/php/$v/conf.d"
startup() {  # ekstensi rusak: PHP mencetak peringatannya ke stdout kecuali display_errors=stderr
  [ -f "$STUB/php-warning-$v" ] || return 0
  m="Warning: PHP Startup: Unable to load dynamic library 'imagick.so' (dlopen(Library not loaded)) in Unknown on line 0"
  case "$*" in *display_errors=stderr*) echo "$m" >&2;; *) printf '\n%s\n' "$m";; esac
}
case "$*" in
  *"create-project"*) d="$4"; mkdir -p "$d/public"; echo "<?php" > "$d/artisan"; echo "<?php" > "$d/public/index.php"
    stall composer-slow
    [ -f "$STUB/composer-fail" ] && { echo "curl error 28 (sengaja)" >&2; exit 1; }
    [ -f "$STUB/composer-noenv" ] && exit 0
    printf 'APP_URL=http://localhost\nDB_CONNECTION=sqlite\n# DB_HOST=127.0.0.1\n# DB_DATABASE=laravel\n' > "$d/.env"; echo '{}' > "$d/composer.json";;
  "artisan migrate:status"*) [ -f vendor/migrated ] || { echo "Migration table not found." >&2; exit 1; }; echo "  0001_users ........ [1] Ran";;
  "artisan migrate"*) stall migrate-slow
    [ -f "$STUB/migrate-fail" ] && { echo "SQLSTATE[HY000] (sengaja)" >&2; exit 1; }; [ -d vendor ] && touch vendor/migrated; echo "migrated";;
  *"/composer install"*) [ -f "$STUB/composer-fail" ] && { echo "curl error 28 (sengaja)" >&2; exit 1; }; mkdir -p vendor; echo "<?php" > vendor/autoload.php;;
  "artisan key:generate"*) sed -i '' 's/^APP_KEY=.*/APP_KEY=base64:kunci-tiruan/' .env; echo "Application key set successfully.";;
  "artisan storage:link"*) ln -s ../storage/app/public public/storage; echo "link";;
  *"echo PHP_VERSION;"*) startup "$*"; printf '%s' "$v.99";;
  *"ini_get('extension_dir')"*) startup "$*"; printf '%s' "$so";;
  *-m) startup "$*"; printf '[PHP Modules]\nCore\njson\n'
    for f in "$confd"/ext-lab-*.ini; do n="$(basename "$f" .ini)"; n="${n#ext-lab-}"; [ -f "$so/$n.so" ] && [ ! -f "$STUB/ext-broken" ] && echo "$n"; done;;
esac
exit 0"""
PECL = r"""v="$(basename "$(dirname "$(dirname "$0")")")"; v="${v#php@}"; so="$SITEBOX_BREW/lib/php/$v"; mkdir -p "$so"
for n in "$@"; do :; done
case "$1" in
  install) [ -f "$STUB/pecl-fail" ] && { echo "error: compiler (sengaja)"; exit 1; }; touch "$so/$n.so"; printf 'extension="%s.so"\n' "$n" >> "$SITEBOX_BREW/etc/php/$v/php.ini";;
  uninstall) rm -f "$so/$n.so";;
esac
exit 0"""
BREW = r"""f="$3"; s="$SITEBOX_BREW/var/run/php-fpm-dev-${f#php@}.sock"
[ -f "$STUB/brew-fail" ] && exit 1
case "$1 $2" in
  "services restart"|"services start") rm -f "$s"
    for x in "$STUB"/fpm-crash-with-*; do [ -f "$SITEBOX_BREW/etc/php/${f#php@}/conf.d/ext-lab-${x##*-}.ini" ] && exit 0; done
    touch "$s";;
  "services stop") rm -f "$s";;
  "services list") [ -f "$STUB/brew-services" ] && cat "$STUB/brew-services";;
  "uninstall "*) [ -f "$STUB/brew-uninstall-fail" ] && { echo "Error: Refusing to uninstall $2 because it is required by composer" >&2; exit 1; }; rm -rf "$SITEBOX_BREW/opt/$2";;
  "install "*) mkdir -p "$SITEBOX_BREW/opt" && cp -R "$SITEBOX_BREW/opt/php@8.4" "$SITEBOX_BREW/opt/$2"; mkdir -p "$SITEBOX_BREW/etc/php/${2#php@}/php-fpm.d";;
  "list --versions") echo "$3 1.0";;
esac
exit 0"""
FPM = r"""[ -f "$STUB/fpm-t-fail" ] && { echo "ERROR: [pool dev] (sengaja)" >&2; exit 78; }
exit 0"""
MISE = r"""case "$1" in
  where|current) [ -f "$STUB/mise-missing" ] && exit 1
    case "$1 $2" in "where "*@23*) echo "$STUB/mise/23.0.0";; "where "*) echo "$STUB/mise/24.1.0";; *) echo "24.1.0";; esac;;
  ls) [ -f "$STUB/mise-missing" ] && { echo "[]"; exit; }
    echo '[{"version": "23.0.0", "installed": true, "active": false}, {"version": "24.1.0", "installed": true, "active": true}]';;
  exec) shift; while [ "$1" != "--" ] && [ $# -gt 0 ]; do shift; done; shift
    [ -f "$STUB/build-fail" ] && { echo "build gagal (sengaja)" >&2; exit 1; }
    [ -f "$STUB/real-workers" ] && exec "$SITEBOX_PY" "$STUB/bin/tools" "$@"
    case "$*" in *"go build"*) mkdir -p bin; cp /usr/bin/true bin/app;; *"-m venv"*) mkdir -p .venv/bin; cp /usr/bin/true .venv/bin/python;;
      *"create next-app"*) echo '{"scripts": {"build": "next build"}}' > package.json; touch pnpm-lock.yaml;; *"pnpm install"*) mkdir -p node_modules/.bin; touch node_modules/.bin/next;; esac;;
esac
exit 0"""
# With real workers: npm, go and pip as far as an app needs them, and with the processes that the real ones leave. npm starts the script of package.json in a
# shell and stays its parent; `go build` makes a program (here one that runs serve.py next to main.go); a venv has a python of its own.
TOOLS = r"""import json, os, subprocess, sys
from pathlib import Path

py, a = os.environ["SITEBOX_PY"], sys.argv[1:]
Path(os.environ["STUB"], "tools").open("a").write(json.dumps([a, {k: v for k, v in os.environ.items() if k.isupper()}]) + "\n")


def program(f, text):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    f.chmod(0o755)


if a[0] in ("npm", "pnpm"):
    script = {"start": "start", "run": a[2] if len(a) > 2 else ""}.get(a[1])
    if script is None:
        sys.exit(0 if a[1] in ("ci", "install") else 1)
    pkg = json.loads(Path("package.json").read_text())["scripts"]
    if script not in pkg:
        sys.exit(f"npm error Missing script: {script}")
    more = [x for x in a[2 if a[1] == "start" else 3:] if x != "--"]
    p = subprocess.Popen(["/bin/sh", "-c", " ".join([pkg[script], *more])])
    sys.exit(p.wait())
if a[:2] == ["go", "build"]:
    src = Path(a[-1]).resolve() / "serve.py"
    program(Path(a[a.index("-o") + 1]), f'#!/bin/sh\nexec "{py}" "{src}"\n')
elif a[1:3] == ["-m", "venv"]:
    program(Path(".venv/bin/python"), f'#!/bin/sh\n[ "$2" = pip ] && {{ echo "pip $*"; exit; }}\nexec "{py}" "$@"\n')
    Path(".venv/pyvenv.cfg").write_text("home = /x\nversion = 24.1.0\n")
    Path(".venv/lib/python24.1/site-packages/pip").mkdir(parents=True)
else:
    os.execv(py, [py, *a[1:]])
"""
CURL = r"""[ -f "$STUB/curl-fail" ] && { echo "curl: (28) timeout (sengaja)" >&2; exit 28; }
while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done
d="$(mktemp -d "$STUB/wp.XXXXXX")"; mkdir "$d/wordpress"; echo "<?php" > "$d/wordpress/index.php"
cat > "$d/wordpress/wp-config-sample.php" <<'EOF'
<?php
define( 'DB_NAME', 'database_name_here' );
define( 'DB_USER', 'username_here' );
define( 'DB_PASSWORD', 'password_here' );
define( 'DB_HOST', 'localhost' );
define( 'AUTH_KEY', 'put your unique phrase here' );
$table_prefix = 'wp_';
/* That's all, stop editing! Happy publishing. */
require_once ABSPATH . 'wp-settings.php';
EOF
/usr/bin/tar -czf "$out" -C "$d" wordpress"""
# Fake SSH server: refuses when the deploy key is not in its arguments, then runs git-upload-pack on the $STUB/repos folder.
SSH = r"""[ -f "$STUB/ssh-deny" ] && { echo "git@git.contoh.example: Permission denied (publickey)." >&2; exit 255; }
[ -f "$STUB/ssh-changed" ] && { echo "Host key verification failed." >&2; exit 255; }
stall ssh-slow
case "$*" in *"/.config/macminiops/deploy/"*) ;; *) echo "kunci lain dipakai" >&2; exit 255;; esac
for last in "$@"; do :; done
cd "$STUB/repos" && eval "/usr/bin/git upload-pack ${last#git-upload-pack }" """
KEYSCAN = r"""[ -f "$STUB/keyscan-down" ] && exit 1
for h in "$@"; do :; done
echo "# $h:22 SSH-2.0-tiruan" >&2
cat "$STUB/hostkey" 2>/dev/null | sed "s/^HOST/$h/" """
STUBS = {
    "bin/nginx": NGINX,
    "bin/ssh": SSH,
    "bin/mkcert": MKCERT,
    "bin/pgrep": '[ -f "$STUB/nginx-up" ]',
    "bin/brew": BREW,
    "bin/composer": "exit 0",
    "bin/php": "exit 0",
    "bin/mise": MISE,
    "opt/httpd/bin/httpd": HTTPD,
}


def script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HEAD + body + "\n")
    path.chmod(0o755)


class Box:
    """One fake MacPanel that persists across several lab commands."""

    def __init__(self, tmp, tld="lab", php=("8.3", "8.4")):
        self.tmp = Path(os.path.realpath(tmp))
        self.home, self.root, self.brew, self.stub = self.tmp / "home", self.tmp / "home/MacPanel", self.tmp / "brew", self.tmp / "stub"
        self.ops, self.www = self.root / "server", self.root / "wwwroot"
        self.sites, self.certs, self.vhosts = self.ops / "nginx/sites", self.brew / "etc/nginx/certs", self.ops / "apache/sites"
        for d in (self.sites, self.ops / "nginx/snippets", self.ops / "nginx/public", self.ops / "scripts", self.www, self.certs, self.brew / "var/run", self.stub / "bin", self.tmp / "t"):
            d.mkdir(parents=True, exist_ok=True)
        (self.ops / "tld").write_text(tld + "\n")
        (self.ops / "nginx/nginx.conf").write_text(f"http {{\n    include {self.sites}/*.conf;\n    include {self.ops}/nginx/public/*.conf;\n}}\n")
        for f in ("proxy.conf", "tailnet_only.conf"):
            (self.ops / "nginx/snippets" / f).write_text((REPO / "nginx/snippets" / f).read_text())
        for rel, body in STUBS.items():
            script(self.brew / rel, body)
        for v in php:
            script(self.brew / f"opt/php@{v}/bin/php", PHP)
            script(self.brew / f"opt/php@{v}/bin/pecl", PECL)
            script(self.brew / f"opt/php@{v}/sbin/php-fpm", FPM)
            (self.brew / f"etc/php/{v}/php-fpm.d").mkdir(parents=True, exist_ok=True)
            (self.brew / f"etc/php/{v}/php.ini").write_text("; php.ini\n")
            self.fpm(v)
        script(self.stub / "bin/pgrep", STUBS["bin/pgrep"])  # Python calls it by its absolute path /usr/bin/pgrep
        script(self.stub / "bin/curl", CURL)
        (self.stub / "bin/tools").write_text(TOOLS)
        script(self.stub / "bin/ssh-keyscan", KEYSCAN)
        (self.stub / "hostkey").write_text(f"HOST ssh-ed25519 {HOSTKEY}\n")
        (self.stub / "nginx-up").touch()
        add = self.ops / "scripts/addsite.sh"
        add.write_text((REPO / "cli/addsite.sh").read_text().replace("/opt/homebrew", str(self.brew)))
        add.chmod(0o755)
        lab = self.ops / "scripts/macpanel"
        lab.write_text(f'#!/bin/bash\nexec "{sys.executable}" "{Path(__file__).with_name("sitebox_lab.py")}" "$@"\n')
        lab.chmod(0o755)
        self.out = ""

    def fpm(self, v, up=True):
        """Fake FPM socket (addsite.sh checks -S). AF_UNIX paths are limited to 104 bytes, so it is bound with a relative name."""
        p = self.brew / f"var/run/php-fpm-dev-{v}.sock"
        p.unlink(missing_ok=True)
        if not up:
            return
        cwd = os.getcwd()
        s = socket.socket(socket.AF_UNIX)
        try:
            os.chdir(p.parent)
            s.bind(p.name)
        finally:
            os.chdir(cwd)
            s.close()

    def profile(self):
        py = {os.path.realpath(sys.executable), sys.executable}
        # Real workers open a port and are asked on it. Never the ports of the services of this Mac: its own nginx and databases listen there.
        local = (
            ""
            if not (self.stub / "real-workers").exists()
            else f"""(allow network-inbound (local ip "localhost:*"))
(allow network-outbound (remote ip "localhost:*"))
{" ".join(f'(deny network-outbound (remote ip "localhost:{p}"))' for p in (80, 443, 3306, 3307, 5432, 6379, 6380, 8444))}
(allow process-exec (literal "/bin/ps") (with no-sandbox))"""
        )
        return f"""(version 1)
(allow default)
(deny network*)
(allow network-bind (local ip "localhost:*"))
{local}
(deny file-write*)
(allow file-write* (subpath "{self.tmp}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd") (literal "/dev/stdout") (literal "/dev/stderr"))
(deny process-exec (subpath "/opt/homebrew") (literal "/bin/launchctl") (literal "/usr/bin/security") (literal "/usr/bin/sudo") (literal "/usr/sbin/networksetup"))
(allow process-exec (subpath "{os.path.realpath(sys.base_prefix)}") {" ".join(f'(literal "{p}")' for p in py)})
"""

    def env(self):
        return {
            "HOME": str(self.home),
            "MACPANEL_HOME": str(self.root),
            "PATH": f"{self.brew}/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "TMPDIR": str(self.tmp / "t"),
            "LANG": "en_US.UTF-8",
            "STUB": str(self.stub),
            "SITEBOX_BREW": str(self.brew),
            "SITEBOX_PY": sys.executable,
            "PYTHONDONTWRITEBYTECODE": "1",
            "USER": "penguji",
        }

    def run(self, argv, stdin="", timeout=120):
        r = subprocess.run([SANDBOX, "-p", self.profile(), *map(str, argv)], env=self.env(), input=stdin, capture_output=True, text=True, timeout=timeout, cwd=self.tmp)
        self.out = r.stdout + r.stderr
        return r.returncode

    def start(self, *args):
        """Run `macpanel ...` without waiting, in its own process group as the panel does. For testing a process that is stopped halfway."""
        # a pytest that runs in the background passes on an ignored SIGINT; the panel (launchd) does not
        default_int = ["/usr/bin/perl", "-e", "$SIG{INT} = 'DEFAULT'; exec @ARGV or die $!"]
        argv = [*default_int, SANDBOX, "-p", self.profile(), "/bin/bash", self.ops / "scripts/macpanel", *args]
        return subprocess.Popen(list(map(str, argv)), env=self.env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=self.tmp, start_new_session=True)

    def wait_call(self, prefix, timeout=20):
        """Wait until a stub command is called (e.g. mkcert), the sign that the process is halfway."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if any(c.startswith(prefix) for c in self.calls()):
                return
            time.sleep(0.05)
        raise AssertionError(f"{prefix} tidak pernah dipanggil: {self.calls()}")

    def lab(self, *args, **kw):
        """Run `macpanel ...`; returns the exit code (output in self.out)."""
        return self.run(["/bin/bash", self.ops / "scripts/macpanel", *args], **kw)

    def ok(self, *args, **kw):
        rc = self.lab(*args, **kw)
        assert rc == 0, f"macpanel {' '.join(map(str, args))} -> {rc}\n{self.out}"
        return self.out

    def bad(self, *args, **kw):
        rc = self.lab(*args, **kw)
        assert rc != 0, f"macpanel {' '.join(map(str, args))} seharusnya gagal\n{self.out}"
        return self.out

    def flag(self, name, on=True, text=""):
        p = self.stub / name
        if on:
            p.write_text(text)
        else:
            p.unlink(missing_ok=True)

    def stop_workers(self):
        """End what real workers left. Only the processes that this box started itself: their numbers are in its own files."""
        for f in (self.stub / "launchd").glob("*.pid"):
            state = f.with_suffix(".state")
            child = re.search(r"^pid = (\d+)", state.read_text(), re.M) if state.exists() else None
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(f.read_text()), signal.SIGKILL)
            f.unlink()
            with contextlib.suppress(ProcessLookupError):
                if child:
                    os.killpg(int(child[1]), signal.SIGKILL)  # a group of its own, made by KEEP in sitebox_lab.py

    def calls(self, clear=False):
        p = self.stub / "calls"
        lines = p.read_text().splitlines() if p.exists() else []
        if clear:
            p.unlink(missing_ok=True)
        return lines

    def tree(self, *roots):
        """Contents of all files under the managed folders (to compare before and after an action that must leave no trace)."""
        out = {}
        for base in roots or (self.sites, self.certs, self.ops / "apache", self.ops / "nginx/public", self.www):
            for p in sorted(base.rglob("*")) if base.exists() else []:
                if p.is_file() and not p.is_symlink():
                    out[str(p.relative_to(self.tmp))] = p.read_bytes()
        return out

    def repo(self, path, files, branch="main", links=()):
        """A repository "on the internet": https://git.contoh.example/<path> and git@git.contoh.example:<path>. Returns its work tree for later commits."""
        work, bare = self.stub / "kerja" / path, self.stub / "repos" / path
        bare.parent.mkdir(parents=True, exist_ok=True)
        work.mkdir(parents=True)
        self.git(work, "init", "-q", "-b", branch)
        for rel, target in links:
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).symlink_to(target)
        self.git(self.stub, "init", "-q", "--bare", "-b", branch, bare)
        self.git(work, "remote", "add", "origin", bare)
        self.push(work, files)
        return work

    def push(self, work, files):
        for rel, text in files.items():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text(text)
        self.git(work, "add", "-A")
        self.git(work, "commit", "-q", "-m", "ubah")
        self.git(work, "push", "-q", "origin", "HEAD")

    def git(self, cwd, *args):
        who = ("-c", "user.name=Penguji", "-c", "user.email=penguji@contoh.example", "-c", "commit.gpgsign=false")
        env = self.env() | {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin"}
        r = subprocess.run(["/usr/bin/git", *who, *map(str, args)], cwd=cwd, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def project(self, name, kind="php"):
        """Project folder in wwwroot: php (Laravel: public/index.php + artisan), static (index.html), or wp (index.php at the root)."""
        d = self.www / name
        (d / "public").mkdir(parents=True, exist_ok=True)
        if kind == "php":
            (d / "artisan").write_text("<?php\n")
            (d / "composer.json").write_text('{"require": {"laravel/framework": "^12.0"}}')
            (d / "public/index.php").write_text("<?php\n")
            return d / "public"
        (d / "index.html").write_text("halo\n")
        if kind == "wp":
            (d / "index.php").write_text("<?php\n")
        return d
