"""Test copies with a database: real MariaDB, MySQL and PostgreSQL servers in temporary folders with their own sockets and free ports, a PHP app that talks to
them from its closed box, and a stand-in for artisan that runs the migrations of the project. The databases of this machine are not touched.

Run: MACPANEL_DB_INTEGRATION=1 pytest cli/tests/test_preview_db.py
"""

import contextlib
import json
import subprocess
import tempfile

import pytest
from labcli import dbswitch as sw
from labcli import dbver
from previewkit import FPM, Kit
from test_restoredb import REAL_DB

pytestmark = [pytest.mark.macos, REAL_DB, pytest.mark.skipif(not FPM.exists(), reason="needs PHP 8.4 from Homebrew")]

LIB = r"""<?php
$env = [];
foreach (file(__DIR__ . '/.env') as $l) if (preg_match('/^(\w+)=(.*)$/', trim($l), $m)) $env[$m[1]] = trim($m[2], '"');
$d = $env['DB_CONNECTION'] === 'pgsql' ? 'pgsql' : 'mysql';
$pdo = new PDO("$d:host={$env['DB_HOST']};port={$env['DB_PORT']};dbname={$env['DB_DATABASE']}", $env['DB_USERNAME'], $env['DB_PASSWORD'], [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
"""
ARTISAN = r"""<?php
require __DIR__ . '/lib.php';
if ($argv[1] === 'storage:link' || !str_starts_with($argv[1], 'migrate')) exit(0);
$pdo->exec('CREATE TABLE IF NOT EXISTS migrations(name varchar(50))');
$done = $pdo->query('SELECT name FROM migrations')->fetchAll(PDO::FETCH_COLUMN);
foreach (glob(__DIR__ . '/migrations/*.sql') as $f) {
  $n = basename($f);
  if ($argv[1] === 'migrate:status') { echo "  $n ........ ", in_array($n, $done) ? "[1] Ran\n" : "Pending\n"; continue; }
  if (in_array($n, $done)) continue;
  foreach (array_filter(array_map('trim', explode(';', file_get_contents($f)))) as $q) $pdo->exec($q);
  $pdo->exec("INSERT INTO migrations VALUES ('$n')");
  echo "$n DONE\n";
}
"""
INDEX = r"""<?php
require dirname(__DIR__) . '/lib.php';
$try = function ($name) use ($env, $d) { try { new PDO("$d:host=127.0.0.1;port={$env['DB_PORT']};dbname=$name", $env['DB_USERNAME'], $env['DB_PASSWORD']); return 'masuk'; } catch (PDOException $e) { return 'ditolak'; } };
echo json_encode(['versi' => 'V1', 'db' => $env['DB_DATABASE'], 'nama' => $pdo->query('SELECT nama FROM pelanggan ORDER BY id')->fetchAll(PDO::FETCH_COLUMN), 'induk' => $try('toko'), 'kunci' => $env['STRIPE_SECRET'] ?? null]);
"""
DATA = "CREATE TABLE pelanggan(id int primary key, nama varchar(50)); INSERT INTO pelanggan VALUES (1, 'Budi'), (2, 'Sari'); CREATE TABLE jobs(id int); INSERT INTO jobs VALUES (1);"
BAD = "DROP TABLE pelanggan; CREATE TABLE sisa(n int); BUKAN SQL"


class Shop(Kit):
    """A Laravel-like site "toko" with a database on a server of its own."""

    def __init__(self, engine, server):
        self.engine, self.server = engine, server
        super().__init__(tempfile.mkdtemp(prefix="m"), ports={engine: server.port}, keys={sw.ROOT_KEY[engine]: server.rootpw})
        self.ok("db", "create", "toko", "--engine", engine)
        cred = dict(x.split("=", 1) for x in (self.cred / f"projects/toko.{engine}.env").read_text().split() if "=" in x)
        self.password = cred["DB_PASSWORD"].strip("'\"")
        self.sql(DATA, "toko")
        env = f"APP_NAME=Toko\nAPP_ENV=production\nAPP_KEY=base64:tetap\nDB_CONNECTION={'pgsql' if engine == 'pgsql' else 'mysql'}\nDB_HOST=127.0.0.1\nDB_PORT={server.port}\n"
        env += f"DB_DATABASE=toko\nDB_USERNAME={cred['DB_USERNAME']}\nDB_PASSWORD={self.password}\nSTRIPE_SECRET=sk_live_1\n"
        files = {"artisan": ARTISAN, "lib.php": LIB, "public/index.php": INDEX, "migrations/1.sql": "CREATE TABLE satu(n int)", ".gitignore": ".env\nstorage/app\n"}
        self.work = self.parent(files, root="public", untracked={".env": env, "storage/app/foto.txt": "foto", "storage/logs/laravel.log": "log lama"})

    def sql(self, q, db=""):
        if self.engine == "pgsql":
            cmd = [f"{self.server.bin}psql", "-h", "127.0.0.1", "-p", str(self.server.port), "-U", "dev", "-d", db or "postgres", "-At", "-v", "ON_ERROR_STOP=1"]
            r = subprocess.run(cmd, input=q, env={"PGPASSWORD": self.server.rootpw}, capture_output=True, text=True)
        else:
            exe = "mariadb" if self.engine == "mariadb" else "mysql"
            cmd = [f"{self.server.bin}{exe}", "-h127.0.0.1", f"-P{self.server.port}", "-uroot", "-N", *([db] if db else [])]
            r = subprocess.run(cmd, input=q, env={"MYSQL_PWD": self.server.rootpw}, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.split()

    def databases(self):
        q = "SELECT datname FROM pg_database" if self.engine == "pgsql" else "SHOW DATABASES"
        return {x for x in self.sql(q) if x.startswith("toko")}

    def users(self):
        q = "SELECT rolname FROM pg_roles" if self.engine == "pgsql" else "SELECT user FROM mysql.user"
        return {x for x in self.sql(q) if x.startswith("toko")}

    def json(self, name):
        code, body = self.page(name)
        assert code == 200, body
        return json.loads(body)

    def whole(self):
        """Everything of the parent that a copy could change."""
        rows = [self.sql(f"SELECT * FROM {t}", "toko") for t in ("pelanggan", "jobs")]
        return self.tree(self.www / "toko"), rows, (self.sites / "toko.conf").read_text(), (self.cred / f"projects/toko.{self.engine}.env").read_text()

    def nothing_left(self, name="toko-b"):
        assert self.traces(name) == []
        assert self.databases() == {"toko"} and self.users() == {"toko"}
        assert self.record()["copies"] == {}


@contextlib.contextmanager
def running(engine):
    i = sw.new_temp(engine, dbver.active(engine))
    assert i.port not in (3306, 3307, 5432)
    k = None
    try:
        sw.init_start(i)
        k = Shop(engine, i)
        yield k
    finally:
        if k:
            k.close()
        sw.destroy_temp(i)


@pytest.fixture
def shop():
    with running("mariadb") as k:
        yield k


def create(k, branch="b", data="copy", *more):
    k.ok("preview", "create", "toko", "--branch", branch, "--data", data, *more)
    return next(n for n, c in k.record()["copies"].items() if c["branch"] == branch)


V2 = {"public/index.php": INDEX.replace("V1", "V2"), "migrations/2.sql": "INSERT INTO pelanggan VALUES (3, 'Baru')"}


@pytest.mark.parametrize("engine", ["mariadb", "mysql", "pgsql"])
def test_a_copy_has_its_own_database_and_leaves_the_parent_alone(engine):
    with running(engine) as k:
        k.branch(k.work, "b", V2)
        before = k.whole()
        name = create(k)
        seen = k.json(name)
        assert seen == {"versi": "V2", "db": "toko_b", "nama": ["Budi", "Sari", "Baru"], "induk": "ditolak", "kunci": ""}
        assert k.sql("SELECT COUNT(*) FROM jobs", "toko_b") == ["0"], "work that waits for the parent must not run twice"
        env = (k.www / name / ".env").read_text()
        assert "APP_KEY=base64:tetap" in env and "APP_ENV=staging" in env and k.password not in env and "sk_live_1" not in env
        assert not (k.www / name / "storage/app/foto.txt").exists() and not (k.www / name / "storage/logs/laravel.log").exists()
        assert not list((k.root / "backup/db").glob("*")), "no dump with customers may stay behind"
        assert k.whole() == before
        k.ok("preview", "remove", name)
        k.nothing_left()
        assert k.whole() == before


def test_an_update_takes_code_and_migrations_and_keeps_its_own_changes_out(shop):
    k = shop
    k.branch(k.work, "b", {"public/index.php": INDEX.replace("V1", "V2")})
    name = create(k)
    (k.www / name / "public/tulis.txt").write_text("dari aplikasi")
    k.push(k.work, {"public/index.php": INDEX.replace("V1", "V3"), "migrations/2.sql": V2["migrations/2.sql"], ".env.testing": f"DB_PASSWORD={k.password}\n"})
    before = k.whole()
    k.ok("preview", "update", name)
    assert k.out.splitlines()[-1].startswith(f"OK: {name} diperbarui ke ")
    seen = k.json(name)
    assert (seen["versi"], seen["nama"]) == ("V3", ["Budi", "Sari", "Baru"])
    assert k.password not in (k.www / name / ".env.testing").read_text(), "git brings settings along, and they have to be emptied again"
    assert not list((k.root / "backup/db").glob("*")) and not list(k.www.glob(".toko-b.*"))
    assert k.copy(name)["state"] == "ok" and k.whole() == before
    k.ok("preview", "update", name)
    assert "sudah di versi terbaru" in k.out


def test_an_update_follows_a_branch_that_was_written_anew(shop):
    k = shop
    k.branch(k.work, "b", {"public/index.php": INDEX.replace("V1", "V2")})
    name = create(k)
    k.git(k.work, "checkout", "-q", "main")
    k.git(k.work, "checkout", "-q", "-B", "b")
    (k.work / "public/index.php").write_text(INDEX.replace("V1", "V9"))
    k.git(k.work, "commit", "-qam", "tulis ulang")
    k.git(k.work, "push", "-qf", "origin", "b")
    k.ok("preview", "update", name)
    assert k.json(name)["versi"] == "V9"


def test_a_failed_migration_brings_code_and_database_back(shop):
    k = shop
    k.branch(k.work, "b", {"public/index.php": INDEX.replace("V1", "V2")})
    name = create(k)
    k.sql("INSERT INTO pelanggan VALUES (7, 'Coba')", "toko_b")
    commit, before = k.copy(name)["commit"], k.whole()
    k.push(k.work, {"public/index.php": INDEX.replace("V1", "V3"), "migrations/2.sql": BAD})
    out = k.bad("preview", "update", name)
    assert "berhenti di langkah 'artisan_migrate'" in out and "salinan ini sudah kembali ke versi sebelumnya" in out
    seen = k.json(name)
    assert (seen["versi"], seen["nama"]) == ("V2", ["Budi", "Sari", "Coba"])
    assert k.sql("SHOW TABLES", "toko_b") == ["jobs", "migrations", "pelanggan", "satu"]
    c = k.copy(name)
    assert (c["state"], c["commit"]) == ("failed", commit) and "artisan_migrate" in c["error"]
    assert not list((k.root / "backup/db").glob("*")) and k.whole() == before
    k.push(k.work, {"migrations/2.sql": V2["migrations/2.sql"]})
    k.ok("preview", "update", name)
    assert k.json(name)["nama"] == ["Budi", "Sari", "Baru", "Coba"] and k.copy(name)["error"] == ""


def test_an_update_that_answers_with_an_error_goes_back(shop):
    k = shop
    k.branch(k.work, "b", {"public/index.php": INDEX.replace("V1", "V2")})
    name = create(k)
    k.push(k.work, {"public/index.php": "<?php http_response_code(500);", "migrations/2.sql": V2["migrations/2.sql"]})
    k.bad("preview", "update", name)
    seen = k.json(name)
    assert (seen["versi"], seen["nama"]) == ("V2", ["Budi", "Sari"]), "the migration that went well has to be undone too"


def test_refill_takes_the_contents_of_now(shop):
    k = shop
    k.branch(k.work, "b", V2)
    name = create(k, "b", "copy", "--uploads")
    assert (k.www / name / "storage/app/foto.txt").read_text() == "foto"
    k.sql("DELETE FROM pelanggan; CREATE TABLE coba(n int)", "toko_b")
    k.sql("INSERT INTO pelanggan VALUES (9, 'Tina')", "toko")
    (k.www / "toko/storage/app/foto.txt").write_text("foto baru")
    before = k.whole()
    k.ok("preview", "refill", name)
    assert k.json(name)["nama"] == ["Budi", "Sari", "Baru", "Tina"], "the migration of the branch runs again"
    assert "coba" not in k.sql("SHOW TABLES", "toko_b")
    assert (k.www / name / "storage/app/foto.txt").read_text() == "foto baru" and k.whole() == before
    k.sql("CREATE VIEW rusak AS SELECT nama FROM pelanggan; ALTER TABLE pelanggan CHANGE nama nama2 varchar(50)", "toko")
    k.bad("preview", "refill", name)
    assert k.json(name)["nama"] == ["Budi", "Sari", "Baru", "Tina"], "a refill that fails leaves the old contents"


def test_an_operator_copies_only_the_database_that_was_picked(shop):
    """`gudang` is a database of somebody else on the same server; the operator writes its name in .env."""
    k = shop
    k.ok("db", "create", "gudang", "--engine", "mariadb")
    k.sql(DATA.replace("Budi", "Rahasia"), "gudang")
    k.branch(k.work, "b", V2)
    env = k.www / "toko/.env"
    own = env.read_text()
    picked = ("--only-db", "mariadb/toko")
    env.write_text(own.replace("DB_DATABASE=toko", "DB_DATABASE=gudang"))
    assert "database gudang (mariadb) belum dipilihkan" in k.bad("preview", "create", "toko", "--branch", "b", "--data", "copy", *picked)
    k.nothing_left()
    k.ok("preview", "check", "toko", "--json", *picked)
    assert json.loads(k.out)["db"]["bytes"] == 0, "its size is not told either"
    env.write_text(own)
    name = create(k, "b", "copy", *picked)
    assert k.json(name)["nama"] == ["Budi", "Sari", "Baru"]
    k.ok("preview", "refill", name, *picked)
    assert "database toko (mariadb) belum dipilihkan" in k.bad("preview", "refill", name, "--only-db", "mariadb/gudang")
    assert k.json(name)["nama"] == ["Budi", "Sari", "Baru"] and not list((k.root / "backup/db").glob("*"))
    k.ok("preview", "remove", name)
    env.write_text(own.replace("DB_DATABASE=toko", "DB_DATABASE=gudang"))
    k.git(k.work, "checkout", "-q", "main")
    k.branch(k.work, "b2", {"public/index.php": INDEX.replace("SELECT nama FROM pelanggan ORDER BY id", "SELECT 1 FROM satu"), "public/x": "1"})
    assert k.json(create(k, "b2", "empty", *picked))["nama"] == [], "a copy that starts empty reads nothing of it"


def test_an_operator_deploys_migrations_of_a_database_that_the_project_opens_itself(shop):
    k = shop
    k.ok("db", "create", "gudang", "--engine", "mariadb")
    k.sql("CREATE TABLE rahasia(n int)", "gudang")
    env = k.www / "toko/.env"
    own = env.read_text()
    dumps = lambda: sorted(p.name.split("-")[0] for p in (k.root / "backup/db").glob("*.sql.gz"))
    (k.tmp / "answer").write_text("200")
    env.write_text(own.replace("DB_DATABASE=toko", "DB_DATABASE=gudang"))
    out = k.bad("deploy", "run", "toko", "artisan_migrate", "--only-db", "")
    assert "database gudang (mariadb) belum dipilihkan" in out and k.password not in out and dumps() == [] and k.sql("SHOW TABLES", "gudang") == ["rahasia"]
    env.write_text(own.replace(k.password, "salah"))
    assert "database toko (mariadb) belum dipilihkan" in k.bad("deploy", "run", "toko", "artisan_migrate", "--only-db", "") and dumps() == []
    env.write_text(own)
    k.ok("deploy", "run", "toko", "artisan_migrate", "--only-db", "")
    assert dumps() == ["toko"] and "satu" in k.sql("SHOW TABLES", "toko") and k.password not in k.out
    k.ok("deploy", "history", "toko", "--json")
    run = json.loads(k.out)["runs"][0]["id"]
    assert "database toko (mariadb) belum dipilihkan" in k.bad("deploy", "restore-db", "toko", run, "--only-db", "mariadb/gudang")
    assert "satu" in k.sql("SHOW TABLES", "toko")
    k.ok("deploy", "restore-db", "toko", run, "--only-db", "mariadb/toko")
    assert "satu" not in k.sql("SHOW TABLES", "toko")


def test_schedules_of_the_parent_never_run_in_the_copy(shop):
    k = shop
    k.sql("SET GLOBAL event_scheduler=ON; CREATE TABLE kirim(n int); CREATE EVENT tagih ON SCHEDULE EVERY 1 SECOND DO INSERT INTO kirim VALUES (1)", "toko")
    k.branch(k.work, "b", V2)
    create(k)
    ask = "SELECT status FROM information_schema.events WHERE event_schema='{}'"
    assert k.sql(ask.format("toko_b")) == ["DISABLED"] and k.sql(ask.format("toko")) == ["ENABLED"]


def test_an_empty_copy_has_no_customers(shop):
    k = shop
    k.branch(k.work, "b", {"public/index.php": INDEX.replace("SELECT nama FROM pelanggan ORDER BY id", "SELECT 1 FROM satu"), "public/x": "1"})
    name = create(k, data="empty")
    assert k.json(name)["nama"] == [] and k.sql("SHOW TABLES", "toko_b") == ["migrations", "satu"]
    assert "dimulai kosong" in k.bad("preview", "refill", name)


WP_INDEX = r"""<?php
require __DIR__ . '/wp-config.php';
[$h, $p] = explode(':', DB_HOST . ':3306');
$pdo = new PDO("mysql:host=$h;port=$p;dbname=" . DB_NAME, DB_USER, DB_PASSWORD, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
echo json_encode(['versi' => 'V1', 'db' => DB_NAME, 'nama' => $pdo->query('SELECT nama FROM pelanggan ORDER BY id')->fetchAll(PDO::FETCH_COLUMN), 'home' => WP_HOME, 'cron' => DISABLE_WP_CRON, 'smtp' => WPMS_SMTP_PASS]);
"""


def test_a_wordpress_site_with_its_config_in_git(shop):
    """Then every checkout brings the password of the parent back, and it has to be replaced again before anything runs."""
    k = shop
    cred = dict(x.split("=", 1) for x in (k.cred / "projects/toko.mariadb.env").read_text().split() if "=" in x)
    kv = {"DB_NAME": "toko", "DB_USER": cred["DB_USERNAME"], "DB_PASSWORD": k.password, "DB_HOST": f"127.0.0.1:{k.server.port}", "WPMS_SMTP_PASS": "rahasia-smtp"}
    config = "<?php\n" + "".join(f"define( '{a}', '{b}' );\n" for a, b in kv.items()) + "$table_prefix = 'wp_';\n"
    work = k.parent(
        {"index.php": WP_INDEX, "wp-config.php": config, "wp-includes/version.php": "<?php", ".gitignore": "wp-content/uploads\n"},
        name="blog",
        extra=("--wordpress",),
        untracked={"wp-content/uploads/a.jpg": "foto"},
    )
    k.branch(work, "b", {"index.php": WP_INDEX.replace("V1", "V2")})
    before = k.whole(), k.tree(k.www / "blog")
    k.ok("preview", "create", "blog", "--branch", "b", "--data", "copy")
    c = k.copy("blog-b")
    seen = k.json("blog-b")
    assert c["kind"] == "wordpress" and seen == {"versi": "V2", "db": "blog_b", "nama": ["Budi", "Sari"], "home": "https://blog-b.lab", "cron": True, "smtp": ""}
    assert not list((k.www / "blog-b/wp-content/uploads").iterdir()) and "WPMS_SMTP_PASS" in c["blank"]
    k.push(work, {"index.php": WP_INDEX.replace("V1", "V3"), "wp-config.php": config + "// baru\n"})
    k.ok("preview", "update", "blog-b")
    text = (k.www / "blog-b/wp-config.php").read_text()
    assert k.json("blog-b")["db"] == "blog_b" and k.password not in text and "// baru" in text
    k.push(work, {"index.php": WP_INDEX.replace("V1", "V4")})
    k.cut("previewenv.apply", "kill")
    assert k.lab("preview", "update", "blog-b") != 0
    assert k.password in (k.www / "blog-b/wp-config.php").read_text(), "this is the moment that it is about"
    assert k.run([k.ops / "scripts/macpanel", "preview", "_serve", "blog-b"], timeout=20) == 75 and "belum selesai diganti" in k.out, "as launchd does when this Mac starts"
    with pytest.raises(OSError):
        k.page("blog-b")
    k.ok("preview", "remove", "blog-b")
    assert k.traces("blog-b") == [] and (k.whole(), k.tree(k.www / "blog")) == before and k.databases() == {"toko"}


@pytest.mark.parametrize("engine", ["mariadb", "mysql", "pgsql"])
def test_the_options_of_the_backup_leave_a_copy_out(engine):
    """backup.sh is tested with stand-ins; here the real programs get what it passes on."""
    with running(engine) as k:
        k.ok("db", "create", "toko_b", "--engine", engine)
        k.sql(DATA.replace("Budi", "Salinan"), "toko_b")
        s = k.server
        if engine == "pgsql":
            cmd, env = [f"{s.bin}pg_dumpall", "--no-role-passwords", "-h", "127.0.0.1", "-p", s.port, "-U", "dev", "--exclude-database=toko_b"], {"PGPASSWORD": s.rootpw}
        else:
            pick = ["--all-databases", "--ignore-database=toko_b"] if engine == "mariadb" else ["--no-tablespaces", "--databases", "mysql", "toko"]
            cmd, env = (
                [f"{s.bin}{'mariadb-dump' if engine == 'mariadb' else 'mysqldump'}", "-h127.0.0.1", f"-P{s.port}", "-uroot", "--single-transaction", "--routines", "--events", *pick],
                {"MYSQL_PWD": s.rootpw},
            )
        r = subprocess.run(list(map(str, cmd)), env=env, capture_output=True, text=True, errors="replace")
        assert r.returncode == 0, r.stderr
        assert "Budi" in r.stdout and "Salinan" not in r.stdout


def test_the_password_of_the_parent_in_code_stops_the_copy(shop):
    k = shop
    k.branch(k.work, "b", {**V2, "config/lama.php": f"<?php $sandi = '{k.password}';"})
    out = k.bad("preview", "create", "toko", "--branch", "b", "--data", "copy")
    assert "kata sandi database situs induk masih tertulis di config/lama.php" in out and k.password not in out
    k.nothing_left()


# Every function that changes something, in the order in which `create` calls them. Killed there, the process gets no chance to clean up.
CREATE_STEPS = (
    "preview.reserve:after",
    "preview.build",
    "previewbox.folders:after",
    "previewrun.clone:after",
    "previewrun.make_folder:after",
    "previewrun.git",
    "previewrun.checkout:after",
    "db.dump:after",
    "restoredb.disable_events",
    "previewrun.fill:after",
    "previewrun.step",
    "previewbox.start",
    "previewbox.start:after",
    "preview.add_site",
    "preview.add_site:after",
    "preview.settled",
)
REMOVE_STEPS = (
    "previewbox.forget",
    "previewbox.forget:after",
    "preview.drop_database",
    "db.cleanup:after",
    "preview.drop_database:after",
    "deployhist.forget",
    "previewrec.drop_state",
    "previewrec.drop_state:after",
)


def test_killed_anywhere_while_it_is_made_remove_cleans_up(shop):
    k = shop
    k.branch(k.work, "b", V2)
    before = k.whole()
    for where in CREATE_STEPS:
        for how in ("kill", "term", "error"):
            k.cut(where, how)
            assert k.lab("preview", "create", "toko", "--branch", "b", "--data", "copy") != 0, f"{where} was never reached\n{k.out}"
            assert not (k.tmp / "cut").exists(), f"{where} was never reached"
            if how == "kill" and k.record()["copies"]:
                k.ok("preview", "list", "--json")
                assert [c["state"] for c in json.loads(k.out)["copies"]] == ["stuck"]
                k.ok("preview", "remove", "toko-b")
            try:
                k.nothing_left()
            except AssertionError as e:
                raise AssertionError(f"{where} {how}\n{k.out}") from e
    assert k.whole() == before
    name = create(k)
    assert k.json(name)["versi"] == "V2"


def test_killed_anywhere_while_it_is_removed_it_can_be_removed_again(shop):
    k = shop
    k.branch(k.work, "b", V2)
    before = k.whole()
    for where in REMOVE_STEPS:
        name = create(k)
        k.cut(where, "kill")
        assert k.lab("preview", "remove", name) != 0 and not (k.tmp / "cut").exists(), where
        k.ok("preview", "remove", name)
        k.nothing_left()
    name = create(k)
    k.cut("preview.drop_database", "kill")
    k.lab("preview", "remove", name)
    assert create(k) == name, "making it again cleans up by itself"
    assert k.whole() == before


UPDATE_STEPS = ("previewbox.stop:after", "previewrun.git", "previewrun.checkout:after", "previewrun.step", "previewrun.step:after", "previewbox.start", "previewbox.start:after")


def test_killed_anywhere_while_it_is_updated_the_next_one_repairs_it(shop):
    k = shop
    k.branch(k.work, "b", {"public/index.php": INDEX.replace("V1", "V2")})
    name = create(k)
    before = k.whole()
    for i, where in enumerate(UPDATE_STEPS):
        k.push(k.work, {"public/index.php": INDEX.replace("V1", f"U{i}"), f"migrations/3{i}.sql": f"INSERT INTO pelanggan VALUES ({100 + i}, 'U{i}')"})
        k.cut(where, "kill")
        assert k.lab("preview", "update", name) != 0 and not (k.tmp / "cut").exists(), where
        k.ok("preview", "update", name)
        seen = k.json(name)
        assert seen["versi"] == f"U{i}" and seen["nama"].count(f"U{i}") == 1, where
        assert not list((k.root / "backup/db").glob("*")) and not list(k.www.glob(".toko-b.*")), where
    k.push(k.work, {"migrations/4.sql": BAD})
    k.cut("previewrun.step", "kill")
    k.lab("preview", "update", name)
    k.ok("preview", "remove", name)
    k.nothing_left()
    assert k.whole() == before
