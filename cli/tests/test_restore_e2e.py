"""A real move to a new Mac, in a sandbox: the real backup.sh, age, MariaDB, nginx, php-fpm and mkcert, then `macpanel restore apply`.

The "old Mac" and the "new Mac" are two different home folders with different domain suffixes. sandbox-exec refuses writes outside the test folder and
refuses the real launchctl, security, brew and sudo. Ports and the Homebrew prefix are changed in a COPY of the scripts, so this machine's services are not
touched. Fakes: brew, launchctl (recorded), mise (runs node directly), docker.
"""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from labcli import dbswitch as sw
from labcli import dbver

REPO = Path(__file__).resolve().parents[2]
BREW = Path("/opt/homebrew")
PHP = "8.4"
TOOLS = ("nginx", "mkcert", "age", "age-keygen")
MISSING = [x for x in (*(f"bin/{n}" for n in TOOLS), f"opt/php@{PHP}/sbin/php-fpm", f"opt/{dbver.formula('mariadb')}/bin/mariadbd") if not (BREW / x).exists()]
NODE = shutil.which("node")
if NODE and Path(NODE).resolve().name == "mise":  # the mise shim looks for its settings in HOME, which is a fake HOME here: use the real program
    NODE = subprocess.run([str(Path(NODE).resolve()), "which", "node"], capture_output=True, text=True).stdout.strip() or None
pytestmark = [
    pytest.mark.macos,
    pytest.mark.skipif(os.environ.get("MACPANEL_DB_INTEGRATION") != "1", reason="real binaries; set MACPANEL_DB_INTEGRATION=1"),
    pytest.mark.skipif(bool(MISSING) or not NODE, reason=f"belum terpasang: {MISSING or 'node'}"),
]

INDEX_PHP = """<?php
$env = parse_ini_file(__DIR__ . '/../.env');
$db = new mysqli('127.0.0.1', $env['DB_USERNAME'], $env['DB_PASSWORD'], $env['DB_DATABASE'], (int) $env['DB_PORT']);
echo 'barang: ', $db->query('SELECT COUNT(*) FROM barang')->fetch_row()[0], ' ', $env['CATATAN'], ' ', $env['APP_URL'];
"""
SERVER_JS = "require('http').createServer((q, s) => s.end(require('fs').readFileSync(__dirname + '/dist/halaman.txt'))).listen(process.env.PORT, '127.0.0.1')\n"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Mac:
    """One fake Mac: HOME, ~/MacPanel, and a copy of the panel scripts with prefix and ports pointing to the sandbox."""

    def __init__(self, box, name, tld):
        self.box, self.home, self.tld = box, box.base / name, tld
        self.root = self.home / "MacPanel"
        self.cred = self.home / ".config/macminiops"
        self.scripts = self.root / "server/scripts"
        for d in (self.cred, self.root / "wwwroot", self.root / "server/nginx/sites", self.root / "server/nginx/public", self.root / "server/panel", self.home / "Library/LaunchAgents"):
            d.mkdir(parents=True)
        shims = self.home / ".local/share/mise/shims"
        shims.mkdir(parents=True)
        (shims / "node").symlink_to(NODE)
        (self.root / "server/tld").write_text(tld + "\n")
        shutil.copytree(REPO / "cli", self.scripts, symlinks=True, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copytree(REPO / "nginx/snippets", self.root / "server/nginx/snippets")
        conf = (REPO / "nginx/nginx.conf").read_text().replace("__ROOT__", str(self.root))
        (self.root / "server/nginx/nginx.conf").write_text(conf)
        for f in [*self.scripts.rglob("*.py"), *self.scripts.glob("*.sh"), self.scripts / "lab", *(self.root / "server/nginx").rglob("*.conf")]:
            f.write_text(box.localize(f.read_text(), f.name))
        (self.root / "server/panel/panel").write_text(box.policy_wrapper())
        (self.root / "server/panel/panel").chmod(0o755)

    def env(self, **kw):
        return {
            "HOME": str(self.home), "MACPANEL_HOME": str(self.root), "PATH": f"{self.box.prefix}/bin:{Path(NODE).parent}:/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": str(self.box.base / "tmp"),
            "CAROOT": str(self.box.base / "ca"), "STUB": str(self.home), "LANG": "en_US.UTF-8", "npm_config_cache": str(self.box.base / "npm"), "npm_config_update_notifier": "false", **kw,
        }  # fmt: skip

    def run(self, *argv, inp=None, ok=True, **env):
        r = subprocess.run(["/usr/bin/sandbox-exec", "-f", str(self.box.base / "p.sb"), *map(str, argv)], input=inp, capture_output=True, text=True, env=self.env(**env), timeout=240, cwd=self.home)
        self.box.outputs.append(r.stdout + r.stderr)
        assert not ok or r.returncode == 0, r.stdout + r.stderr
        return r

    def lab(self, *a, **kw):
        return self.run(self.scripts / "macpanel", *a, **kw)

    def show(self, backup):
        return json.loads(self.lab("restore", "show", backup).stdout)

    def nginx(self, *a):
        return self.run(self.box.prefix / "bin/nginx", *a)

    def get(self, site, header=False, user=None):
        host, p = f"{site}.{self.tld}", self.box.https
        a = ["/usr/bin/curl", "-s", "--noproxy", "*", "--cacert", str(self.box.base / "ca/rootCA.pem"), "--resolve", f"{host}:{p}:127.0.0.1", f"https://{host}:{p}/", *(["-u", user] if user else [])]
        return subprocess.run([*a, "-D", "-"] if header else a, capture_output=True, text=True).stdout

    def launchctl(self):
        f = self.home / "launchctl.log"
        return f.read_text() if f.exists() else ""


class Box:
    def __init__(self):
        self.base = Path(tempfile.mkdtemp(prefix="mp-")).resolve()
        self.prefix = self.base / "pfx"  # short: a socket path has at most 104 characters; and it is not a prefix of its home folder's name
        self.http, self.https, self.db_port = free_port(), free_port(), free_port()
        self.outputs, self.procs, self.db = [], [], None
        for d in ("bin", "opt", "etc/nginx/certs", "var/run/t", "var/log/nginx/sites", "../tmp", "../ca"):
            (self.prefix / d).mkdir(parents=True, exist_ok=True)
        for f in ("mime.types", "fastcgi_params"):
            shutil.copy(BREW / "etc/nginx" / f, self.prefix / "etc/nginx" / f)
        for o in (f"php@{PHP}", dbver.formula("mariadb")):
            (self.prefix / "opt" / o).symlink_to((BREW / "opt" / o).resolve())
        (self.prefix / "bin/mkcert").symlink_to(BREW / "bin/mkcert")
        (self.prefix / "bin/age-keygen").symlink_to(BREW / "bin/age-keygen")
        run, log = f"{self.prefix}/var/run", f"{self.prefix}/var/log/nginx/error.log"
        for name, body in {
            "brew": "exit 0",
            "docker": "exit 1",
            "launchctl": 'echo "$*" >> "$STUB/launchctl.log"; [ "$1" != print ]',
            "mise": f'[ "$1" = where ] && exit 0; [ "$1" = exec ] || exit 0; while [ "$1" != -- ]; do shift; done; shift; export PATH="{Path(NODE).parent}:$PATH"; exec "$@"',
            "age": f'echo "$*" >> "{self.base}/age.log"; exec {BREW}/bin/age "$@"',
            "nginx": f'case " $* " in *" -c "*) ;; *) set -- "$@" -c "$MACPANEL_HOME/server/nginx/nginx.conf";; esac\nexec {BREW}/bin/nginx -e "{log}" -g "pid {run}/nginx.pid;" "$@"',
        }.items():
            (self.prefix / "bin" / name).write_text(f"#!/bin/bash\n{body}\n")
            (self.prefix / "bin" / name).chmod(0o755)
        deny = "".join(f'(literal "{p}")' for p in ("/bin/launchctl", "/usr/bin/security", "/usr/bin/sudo", "/opt/homebrew/bin/brew"))
        (self.base / "p.sb").write_text(f'(version 1)(allow default)(deny process-exec {deny})(deny file-write*)(allow file-write* (subpath "{self.base}")(subpath "/dev"))\n')
        self.panel = self.base / "panel-asli"
        go = ["mise", "exec", "--", "go"] if shutil.which("mise") else ["go"]
        subprocess.run([*go, "build", "-o", str(self.panel), "./cmd/panel"], cwd=REPO, check=True, capture_output=True)

    def localize(self, s, name):
        s = s.replace("/opt/homebrew", str(self.prefix)).replace("3306", str(self.db_port))
        s = s.replace("listen 80; listen [::]:80;", f"listen 127.0.0.1:{self.http};").replace("listen 443 ssl; listen [::]:443 ssl;", f"listen 127.0.0.1:{self.https} ssl;")
        if name == "nginx.conf":
            s = s.replace("listen 80 default_server; listen [::]:80 default_server;", f"listen 127.0.0.1:{self.http} default_server;")
            s = s.replace("listen 443 ssl default_server; listen [::]:443 ssl default_server;", f"listen 127.0.0.1:{self.https} ssl default_server;")
            tmp = "".join(f"    {k}_temp_path {self.prefix}/var/run/t/{k};\n" for k in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
            s = s.replace("http {\n", f"http {{\n    access_log off;\n{tmp}")
        if name == "restorerun.py":
            assert "{host}:443:127.0.0.1" in s and "https://{host}/" in s
            s = s.replace("{host}:443:127.0.0.1", f"{{host}}:{self.https}:127.0.0.1").replace("https://{host}/", f"https://{{host}}:{self.https}/")
        return s

    def policy_wrapper(self):
        """The panel's real program, with the sandbox prefix and ports put back to their original form before checking."""
        s = [f"s#{self.prefix}#/opt/homebrew#g", f"s/listen 127.0.0.1:{self.http};/listen 80; listen [::]:80;/", f"s/listen 127.0.0.1:{self.https} ssl;/listen 443 ssl; listen [::]:443 ssl;/"]
        return "#!/bin/bash\nsed " + " ".join(f"-e '{x}'" for x in s) + f' | {self.panel} "$@"\n'

    def start_db(self, mac):
        if self.db:
            sw.destroy_temp(self.db)
        self.db = sw.new_temp("mariadb", dbver.active("mariadb"))
        self.db.port = self.db_port
        sw.init_start(self.db)
        f = mac.cred / "db.env"
        f.write_text(f"MARIADB_ROOT_PASSWORD={self.db.rootpw}\n")
        f.chmod(0o600)

    def start_fpm(self):
        conf = self.base / "fpm.conf"
        conf.write_text(f"[global]\nerror_log={self.base}/fpm.log\ndaemonize=no\n[www]\nlisten={self.prefix}/var/run/php-fpm-dev-{PHP}.sock\npm=static\npm.max_children=2\n")
        self.procs.append(subprocess.Popen([str(BREW / f"opt/php@{PHP}/sbin/php-fpm"), "-n", "-F", "-y", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for _ in range(50):
            if (self.prefix / f"var/run/php-fpm-dev-{PHP}.sock").exists():
                return
            time.sleep(0.1)
        raise AssertionError((self.base / "fpm.log").read_text())

    def close(self):
        pid = self.prefix / "var/run/nginx.pid"
        if pid.exists():
            subprocess.run(["/bin/kill", pid.read_text().strip()])
        for p in self.procs:
            p.terminate()
            p.wait(20)
        if self.db:
            sw.destroy_temp(self.db)
        shutil.rmtree(self.base, ignore_errors=True)


@pytest.fixture
def box():
    b = Box()
    try:
        yield b
    finally:
        b.close()


def node_site(d, build):
    d.mkdir()
    pkg = {"name": d.name, "version": "1.0.0", "scripts": {"build": build}}
    (d / "package.json").write_text(json.dumps(pkg))
    (d / "package-lock.json").write_text(json.dumps({"name": d.name, "version": "1.0.0", "lockfileVersion": 3, "requires": True, "packages": {"": {"name": d.name, "version": "1.0.0"}}}))
    (d / "server.js").write_text(SERVER_JS)


def old_mac(box):
    """The contents of the old Mac, made with the same `lab` commands the panel uses, then the real backup.sh."""
    a = Mac(box, "ali", "lab")
    box.start_db(a)
    a.nginx()
    www = a.root / "wwwroot"
    (www / "toko/public").mkdir(parents=True)
    (www / "toko/public/index.php").write_text(INDEX_PHP)
    (www / "toko/storage").mkdir()
    (www / "toko/public/storage").symlink_to(www / "toko/storage")
    a.lab("db", "create", "toko", "--engine", "mariadb", "--env", www / "toko/.env")
    with open(www / "toko/.env", "a") as f:
        f.write(f"APP_URL=https://toko.lab\nCATATAN={www}/toko/storage\n")
    sw.my_cli(box.db, "CREATE TABLE toko.barang(id INT PRIMARY KEY, nama TEXT); INSERT INTO toko.barang VALUES (1,'satu'),(2,'dua');")
    a.lab("db", "create", "arsip", "--engine", "mariadb")
    a.lab("site", "add", "toko", www / "toko/public", "--php", PHP)
    conf = a.root / "server/nginx/sites/toko.conf"
    conf.write_text(conf.read_text().replace("    index index.php", "    add_header X-Toko khusus;\n    index index.php"))
    box.app_port = free_port()
    node_site(www / "kabar", "mkdir -p dist && echo kabar baik > dist/halaman.txt")
    a.run("/bin/bash", "-c", f"cd {www}/kabar && mkdir -p dist node_modules/x && echo lama > dist/halaman.txt")
    a.lab("site", "add", "kabar", str(box.app_port))
    a.lab("worker", "add", "kabar", "--dir", www / "kabar", "--type", "node", "--cmd", "node server.js", "--env", f"PORT={box.app_port}")
    a.lab("job", "add", "bersih", "--dir", www / "toko", "--type", "shell", "--every", "5m", "--script-stdin", inp=f"date >> {www}/toko/storage/catatan\n")
    node_site(www / "rusak", "test -f perbaikan && mkdir -p dist && echo pulih > dist/index.html")
    (www / "rusak/dist").mkdir()
    a.lab("site", "add", "rusak", www / "rusak/dist")
    (www / "bentrok").mkdir()
    (www / "bentrok/index.html").write_text("dari backup")
    a.lab("site", "add", "bentrok", www / "bentrok")
    (www / "tertutup").mkdir()
    (www / "tertutup/index.html").write_text("isi tertutup")
    a.run(a.scripts / "addsite.sh", "tertutup", www / "tertutup", "--wildcard")
    auth = a.root / "server/nginx/auth/tertutup.htpasswd"
    auth.parent.mkdir(mode=0o700)
    auth.write_text("tamu:{PLAIN}sandi-uji\n")
    conf = a.root / "server/nginx/sites/tertutup.conf"
    lock = f"    include {a.root}/server/nginx/snippets/tailnet_only.conf;\n"
    assert lock in conf.read_text()
    conf.write_text(conf.read_text().replace(lock, f'{lock}    auth_basic "Terbatas";\n    auth_basic_user_file {auth};\n'))
    (auth.parent / "toko.htpasswd").write_text("klien:{PLAIN}sandi-uji\n")
    a.lab("public", "auth", "toko", "on")
    keyfile = subprocess.run([str(BREW / "bin/age-keygen")], capture_output=True, text=True, check=True).stdout
    (a.cred / "backup-dest.conf").write_text(f"BACKUP_DIR=\nOFFSITE_DIR=\nAGE_RECIPIENT={keyfile.split('public key: ')[1].split()[0]}\n")
    out = a.run("/bin/bash", a.scripts / "backup.sh", BACKUP_FORCE="1").stdout
    assert "secrets.tar.gz.age OK" in out, out
    src = next((a.root / "backup/staging").glob("20*"))
    dst = box.base / "disk/macmini-backup" / src.name
    dst.parent.mkdir(parents=True)
    shutil.copytree(src, dst)
    a.nginx("-s", "stop")
    shutil.rmtree(a.home)  # the old Mac is gone
    for f in (box.prefix / "etc/nginx/certs").iterdir():
        f.unlink()
    return dst, keyfile


def test_moving_to_a_new_mac_with_another_home_and_domain(box):
    box.start_fpm()
    backup, key = old_mac(box)
    b = Mac(box, "budi", "test")
    box.start_db(b)
    time.sleep(0.5)
    b.nginx()
    www = b.root / "wwwroot"
    (www / "bentrok").mkdir()
    (www / "bentrok/index.html").write_text("milik Mac baru")
    sw.my_cli(box.db, "CREATE DATABASE arsip; CREATE TABLE arsip.asli(x INT); INSERT INTO arsip.asli VALUES (9);")

    # without the key: the contents can still be read, and database pairs are not guessed
    b.lab("restore", "check", backup)
    p = b.show(backup)
    d = next(d for d in p["databases"] if d["name"] == "toko")
    assert (d["how"], d["sites"], d["hint"]) == ("unknown", [], "toko")
    # with the wrong key: refused with the reason
    other = subprocess.run([str(BREW / "bin/age-keygen")], capture_output=True, text=True).stdout
    assert "bukan pasangan backup ini" in b.lab("restore", "check", backup, "--key-stdin", inp=other, ok=False).stderr
    b.lab("restore", "check", backup, "--key-stdin", inp=key)
    p = b.show(backup)
    by = {s["id"]: s for s in p["sites"]}
    assert set(by) == {"toko", "kabar", "rusak", "bentrok", "tertutup"} and by["kabar"]["folder"] == "kabar" and by["kabar"]["steps"] == ["npm", "build"]
    assert by["toko"]["dbs"] == ["mariadb:toko"] and by["toko"]["envs"] == [".env"] and not by["toko"]["blocked"]
    assert by["bentrok"]["exists"] and "di luar panel" in next(d for d in p["databases"] if d["name"] == "arsip")["blocked"]
    assert {k["id"] for k in p["tasks"]} == {"com.lab.worker.kabar", "com.lab.job.bersih"}
    assert b.lab("restore", "apply", backup, "--sites", "bentrok", "--yes", ok=False).returncode == 1

    # a plan without --yes changes nothing
    before = sorted(www.rglob("*"))
    r = b.lab("restore", "apply", backup, "--sites", "all", "--dbs", "all", "--tasks", "all", "--key-stdin", inp=key)
    assert "Belum ada yang diubah" in r.stdout and "kode proyek" in r.stdout and sorted(www.rglob("*")) == before

    r = b.lab("restore", "apply", backup, "--sites", "all", "--dbs", "all", "--tasks", "all", "--key-stdin", "--yes", inp=key, ok=False)
    assert r.returncode == 3, r.stdout + r.stderr
    assert "GAGAL di build" in r.stdout
    st = b.show(backup)
    res = {s["id"]: s["result"] for s in st["sites"]}
    assert res["toko"]["status"] == "ok" and res["rusak"]["status"] == "fail" and res["rusak"]["step"] == "build" and res["rusak"]["fix"], res

    # the PHP site answers with the data and .env from the backup, paths and domain are those of the new Mac, the custom header of the old conf comes along
    page = b.get("toko", header=True)
    assert f"barang: 2 {www}/toko/storage https://toko.test" in page and "x-toko: khusus" in page.lower(), page + r.stdout
    assert (www / "toko/.env").stat().st_mode & 0o777 == 0o600 and os.readlink(www / "toko/public/storage") == "../storage"
    assert "disesuaikan dengan Mac ini: APP_URL, CATATAN" in r.stdout and str(b.home.parent / "ali") not in (www / "toko/.env").read_text()
    # the site with a password and a wildcard uses its old configuration: it stays locked, and the subdomain gets the new suffix
    assert res["tertutup"]["status"] == "ok" and not any("standar" in n["text"] for n in res["tertutup"]["notes"]), r.stdout
    assert "401" in b.get("tertutup", header=True) and "401" in b.get("cabang.tertutup", header=True)
    assert b.get("tertutup", user="tamu:sandi-uji") == "isi tertutup"
    assert (b.root / "server/nginx/auth/tertutup.htpasswd").stat().st_mode & 0o777 == 0o600
    # only the public address of this one asked for a password: it will again, and the site itself still does not
    asks = json.loads((b.root / "server/nginx/guard/guard.json").read_text())["public"]
    assert {n for n, v in asks.items() if v["auth"]} == {"toko"} and (b.root / "server/nginx/auth/toko.htpasswd").read_text() == "klien:{PLAIN}sandi-uji\n"
    assert any("alamat publiknya meminta kata sandi" in n["text"] for n in res["toko"]["notes"]), res["toko"]
    # what already existed is untouched
    assert (www / "bentrok/index.html").read_text() == "milik Mac baru" and not (b.root / "server/nginx/sites/bentrok.conf").exists()
    assert sw.my_cli(box.db, "SELECT x FROM arsip.asli").stdout.strip() == "9"
    # worker and cron are saved turned off; launchd is never asked for anything
    assert not list((b.home / "Library/LaunchAgents").iterdir()) and "bootstrap" not in b.launchctl()
    assert "nonaktif" in b.lab("worker", "list").stdout and "nonaktif" in b.lab("job", "list").stdout
    assert res["kabar"]["status"] == "todo" and "Nyalakan worker kabar" in res["kabar"]["notes"][-1]["text"]
    assert (www / "kabar/dist/halaman.txt").read_text() == "kabar baik\n" and not list(www.glob(".pulih-*"))

    # continuing: only what failed is done
    (www / "rusak/perbaikan").touch()
    ino = (www / "rusak").stat().st_ino
    r = b.lab("restore", "apply", backup, "--sites", "rusak,toko", "--key-stdin", "--yes", inp=key)
    assert "[toko]" not in r.stdout and "node_install" not in r.stdout and (www / "rusak").stat().st_ino == ino and "pulih" in b.get("rusak")

    # starting the worker is a separate action, and after that its app opens
    b.lab("worker", "enable", "kabar")
    b.lab("job", "enable", "bersih")
    assert "bootstrap" in b.launchctl() and (b.root / "server/tasks/bersih.sh").read_text() == f"date >> {www}/toko/storage/catatan\n"
    env = b.env(PORT=str(box.app_port))
    box.procs.append(subprocess.Popen([NODE, "server.js"], cwd=www / "kabar", env=env))
    time.sleep(1)
    assert b.get("kabar") == "kabar baik\n"

    # the key and the password are not left behind anywhere
    secret = next(ln for ln in key.splitlines() if ln.startswith("AGE-SECRET"))
    pw = next(ln for ln in (www / "toko/.env").read_text().splitlines() if ln.startswith("DB_PASSWORD=")).split("=", 1)[1]
    text = "".join(box.outputs) + (box.base / "age.log").read_text()
    assert secret not in text and pw not in text
    for f in [*b.home.rglob("*"), *(box.base / "tmp").rglob("*")]:
        if f.is_file() and not f.is_symlink():
            assert secret.encode() not in f.read_bytes(), f
    assert pw not in next((b.cred / "restore").glob("*.json")).read_text()


def test_one_site_goes_back_to_its_backup_on_the_same_mac(box):
    """Broken code and lost data: the site returns to the backup without the key, and the broken version can be put back too."""
    box.start_fpm()
    backup, key = old_mac(box)
    b = Mac(box, "budi", "test")
    box.start_db(b)
    time.sleep(0.5)
    b.nginx()
    www = b.root / "wwwroot"
    b.lab("restore", "apply", backup, "--sites", "toko,kabar", "--dbs", "mariadb:toko", "--tasks", "all", "--key-stdin", "--yes", inp=key)
    b.lab("job", "enable", "bersih")
    good = b.get("toko")
    assert "barang: 2" in good
    conf, env = (b.root / "server/nginx/sites/toko.conf").read_text() + "    # milik pengguna\n", (www / "toko/.env").read_text() + "BARU=1\n"
    (b.root / "server/nginx/sites/toko.conf").write_text(conf)
    (www / "toko/.env").write_text(env)
    (www / "toko/public/index.php").write_text("<?php echo 'rusak';")
    (www / "toko/unggahan.txt").write_text("sesudah backup")
    sw.my_cli(box.db, "DROP TABLE toko.barang; CREATE TABLE toko.sampah(x INT); INSERT INTO toko.sampah VALUES (1);")
    assert b.get("toko") == "rusak"

    b.lab("restore", "check", backup)
    site = next(s for s in b.show(backup)["sites"] if s["id"] == "toko")
    assert site["exists"] and not site["blocked"]
    pick = ["--sites", "toko", "--dbs", "mariadb:toko", "--pair", "mariadb:toko=toko", "--yes"]
    r = b.lab("restore", "apply", backup, *pick)
    assert "--replace toko,mariadb:toko" in r.stdout and b.get("toko") == "rusak", "asking twice for the same thing changes nothing"
    r = b.lab("restore", "apply", backup, *pick, "--replace", "toko,mariadb:toko")
    assert b.get("toko") == good, r.stdout + r.stderr
    assert (www / "toko/.env").read_text() == env and not (www / "toko/unggahan.txt").exists()
    assert (b.root / "server/nginx/sites/toko.conf").read_text() == conf, "address and settings stay"
    assert "nonaktif" not in b.lab("job", "list").stdout and "bootout" in b.launchctl()
    kept = json.loads(b.lab("restore", "list").stdout)["kept"]
    assert [(k["name"], k["what"], k["stopped"], k["dbs"][0]["ok"]) for k in kept] == [("toko", "before", False, True)]
    assert oct((b.root / "backup/replaced").stat().st_mode)[-3:] == "700"

    b.lab("restore", "undo", kept[0]["id"])
    assert b.get("toko") == "rusak" and (www / "toko/unggahan.txt").exists() and sw.my_cli(box.db, "SELECT x FROM toko.sampah").stdout.strip() == "1"
    b.lab("restore", "undo", kept[0]["id"])
    assert b.get("toko") == good

    # an app that is built: when its build fails, the site that ran before is back
    (www / "kabar/dist/halaman.txt").write_text("versi sekarang\n")
    (www / "kabar/server.js").write_text("// sekarang\n" + SERVER_JS)
    npm = box.prefix / "bin/npm"
    r = b.lab("restore", "apply", backup, "--sites", "kabar", "--replace", "kabar", "--yes", ok=False, npm_config_registry="http://127.0.0.1:9", PATH_TO_NPM=str(npm))
    assert (www / "kabar/dist/halaman.txt").read_text() == "kabar baik\n" and r.returncode == 0, r.stdout + r.stderr
    (www / "kabar/dist/halaman.txt").write_text("versi sekarang\n")
    b.lab("restore", "forget", json.loads(b.lab("restore", "list").stdout)["kept"][0]["id"])
    assert len(json.loads(b.lab("restore", "list").stdout)["kept"]) == 1
    left = [d.name for d in (b.root / "backup/replaced").iterdir()]
    assert len(left) == 1 and left[0].startswith("toko.") and not list(www.glob(".pulih-*"))


def test_a_damaged_backup_changes_nothing(box):
    box.start_fpm()
    backup, key = old_mac(box)
    b = Mac(box, "budi", "test")
    f = backup / "developer.tar.gz"
    f.write_bytes(f.read_bytes()[:-50])
    r = b.lab("restore", "apply", backup, "--sites", "all", "--dbs", "all", "--key-stdin", "--yes", inp=key, ok=False)
    assert r.returncode == 1 and "rusak atau tidak lengkap: developer.tar.gz" in r.stderr
    assert not list((b.root / "wwwroot").iterdir())
