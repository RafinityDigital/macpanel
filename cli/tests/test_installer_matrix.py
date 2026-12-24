"""Pemasang satu klik dan kloning situs di kotak pasir (sitebox.py): install.py, projects.py, worker.py, site.py, dan addsite.sh yang ASLI.
Database, composer, curl, mise, dan launchctl tiruan; aturan nama database memakai yang asli."""

import json
import os
import re
import signal
import subprocess

import pytest
from sitebox import Box

pytestmark = pytest.mark.macos
KINDS = ("laravel", "wordpress", "go", "python", "nextjs")


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def dbs(box):
    return sorted(str(p.relative_to(box.stub / "db")) for p in (box.stub / "db").rglob("*") if p.is_file())


def workers(box):
    return sorted(p.name.split(".")[3] for p in (box.home / "Library/LaunchAgents").glob("com.lab.worker.*.plist"))


def state(box):
    """Semua yang bisa tertinggal setelah pemasangan gagal: situs, sertifikat, folder proyek (juga yang kosong), database, dump, dan worker."""
    dumps = sorted(p.name for p in (box.root / "backup").rglob("*.sql.gz"))
    return box.tree(), sorted(p.name for p in box.www.iterdir()), dbs(box), dumps, workers(box), sorted(p.name for p in (box.tmp / "t").iterdir())


# ---------------------------------------------------------------- pasang


def test_every_kind_installs_and_is_reachable(box):
    for kind in KINDS:
        out = box.ok("appinstall", kind, "app-" + kind)
        assert f"https://app-{kind}.lab" in out
        assert (box.sites / f"app-{kind}.conf").exists() and (box.www / f"app-{kind}").is_dir()
    assert dbs(box) == ["mariadb/app_laravel", "mariadb/app_wordpress"]
    assert workers(box) == ["app-go", "app-nextjs", "app-python"]
    env = (box.www / "app-laravel/.env").read_text()
    assert "\nDB_DATABASE=app_laravel\n" in env and "\nDB_PASSWORD=sandi-app_laravel" in env and "APP_URL=https://app-laravel.lab\n" in env
    assert "location ~ \\.php$ {\n" in (box.sites / "app-wordpress.conf").read_text(), "WordPress menjalankan semua .php"


@pytest.mark.parametrize(("name", "db"), [("toko-online", "toko_online"), ("1toko", "db_1toko"), ("admin", "db_admin"), ("a" * 30, "a" * 30), ("9" * 30, "db_" + "9" * 29)])
def test_every_valid_site_name_gets_a_valid_database(box, name, db):
    """Aturan nama database lebih sempit daripada nama situs: dulu "toko-online" selalu gagal di langkah pertama."""
    box.ok("appinstall", "laravel", name)
    assert dbs(box) == ["mariadb/" + db] and f"DB_DATABASE={db}\n" in (box.www / name / ".env").read_text()


def test_wordpress_on_mysql_talks_to_mysql_not_mariadb(box):
    """MySQL berjalan di 3307; DB_HOST tanpa port berarti 3306, yaitu MariaDB."""
    box.ok("appinstall", "wordpress", "blog", "--db", "mysql")
    assert "define( 'DB_HOST', '127.0.0.1:3307' );" in (box.www / "blog/wp-config.php").read_text()
    box.ok("appinstall", "wordpress", "blog2")
    assert "define( 'DB_HOST', '127.0.0.1' );" in (box.www / "blog2/wp-config.php").read_text()


FAILS = {
    "laravel": ("fail-db-create", "fail-db-creds", "composer-fail", "composer-noenv", "migrate-fail", "mkcert-fail", "nginx-t-fail"),
    "wordpress": ("fail-db-create", "fail-db-creds", "curl-fail", "mkcert-fail"),
    "go": ("build-fail", "fail-worker-add", "app-down", "mkcert-fail", "reload-fail"),
    "python": ("build-fail", "app-down"),
    "nextjs": ("build-fail", "app-down"),
}


@pytest.mark.parametrize(("kind", "fail"), [(k, f) for k, fs in FAILS.items() for f in fs])
def test_install_that_fails_at_any_step_leaves_nothing_and_can_be_retried(box, kind, fail):
    before = state(box)
    box.flag(fail)
    out = box.bad("appinstall", kind, "toko")
    assert "dibatalkan" in out and "Traceback" not in out, out
    assert state(box) == before
    box.flag(fail, False)
    box.ok("appinstall", kind, "toko")


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP], ids=["TERM", "INT", "HUP"])
def test_install_stopped_halfway_leaves_nothing(box, sig):
    before = state(box)
    box.flag("composer-slow")
    p = box.start("appinstall", "laravel", "toko")
    box.wait_call("php ")
    assert dbs(box) == ["mariadb/toko"]
    os.killpg(p.pid, sig)
    out, _ = p.communicate(timeout=60)
    assert p.returncode != 0 and "dibatalkan" in out, out
    assert state(box) == before


def test_install_never_touches_an_existing_database(box):
    """Nama database hasil turunan bisa sudah ada (proyek lain, atau dibuat sendiri): pemasangan ditolak, database itu tetap utuh."""
    p = box.stub / "db/mariadb/toko_online"
    p.parent.mkdir(parents=True)
    p.write_text("data penting")
    assert "sudah ada" in box.bad("appinstall", "laravel", "toko-online")
    assert p.read_text() == "data penting" and not (box.www / "toko-online").exists()


@pytest.mark.parametrize("name", ["home", "nginx", "db", "kuma", "stats", "hello", "panel", "mariadb", "mysql", "postgres", "root", "dev"])
def test_system_names_are_refused(box, name):
    before = state(box)
    box.project("sumber", "static")
    box.ok("site", "add", "sumber", box.www / "sumber")
    for args in (("appinstall", "laravel", name), ("appinstall", "go", name), ("siteclone", "sumber", name)):
        assert "dicadangkan" in box.bad(*args), args
    assert dbs(box) == before[2] and not (box.www / name).exists()


def test_names_that_share_a_prefix_do_not_collide(box):
    """Worker "api" dan "api-2" adalah dua proyek. Dulu "api" ditolak selama "api-2" ada, dan menghapus situs "api" yang workernya sudah tidak ada
    menghentikan worker "api-2"."""
    box.ok("appinstall", "go", "api-2")
    box.ok("appinstall", "go", "api")
    assert workers(box) == ["api", "api-2"]
    box.ok("worker", "remove", "api")
    box.ok("site", "remove", "api")
    assert workers(box) == ["api-2"]


# ---------------------------------------------------------------- kloning


def laravel(box, name="toko", eng="mariadb"):
    box.ok("appinstall", "laravel", name, "--db", eng)
    d = box.www / name
    db = name.replace("-", "_")
    (box.stub / "db" / eng / db).write_text("isi " + name)
    return d


def test_clone_name_may_contain_a_hyphen(box):
    laravel(box)
    box.ok("siteclone", "toko", "toko-uji", "--with-db")
    assert dbs(box) == ["mariadb/toko", "mariadb/toko_uji"]


def test_clone_has_its_own_database_even_with_a_commented_example_above(box):
    """phpdotenv memakai baris aktif TERAKHIR. Dulu baris pertama yang cocok diganti walau hanya contoh yang dikomentari, jadi salinan menulis ke
    database sumbernya."""
    d = laravel(box)
    env = (d / ".env").read_text()
    (d / ".env").write_text("# DB_DATABASE=contoh\n#DB_PASSWORD=contoh\n\n" + env + "DB_URL=mysql://toko:sandi@127.0.0.1/toko\nDB_DATABASE=toko\n")
    src = (d / ".env").read_bytes()
    box.ok("siteclone", "toko", "salinan")
    env = (box.www / "salinan/.env").read_text()
    active = dict(ln.split("=", 1) for ln in env.splitlines() if re.match(r"[A-Z]", ln))
    assert active["DB_DATABASE"] == active["DB_USERNAME"] == "salinan" and active["DB_PASSWORD"] == "sandi-salinan" and active["APP_URL"] == "https://salinan.lab"
    assert not re.search(r"^[^#\n]*(=toko$|sandi-toko$|sandi@)", env, re.M), "masih menunjuk ke sumber:\n" + env
    assert (d / ".env").read_bytes() == src and dbs(box) == ["mariadb/salinan", "mariadb/toko"]
    assert (box.www / "salinan/.env").stat().st_mode & 0o777 == 0o600


def test_clone_does_not_run_on_the_cached_config_of_its_source(box):
    """`php artisan optimize` (langkah Deploy) menyimpan kredensial dan jalur sumber di bootstrap/cache/config.php; selama berkas itu ada, .env diabaikan."""
    d = laravel(box)
    (d / "bootstrap/cache").mkdir(parents=True)
    for f in ("config.php", "routes-v7.php", "packages.php", ".gitignore"):
        (d / "bootstrap/cache" / f).write_text("<?php")
    (d / "public/hot").write_text("http://127.0.0.1:5173")
    box.ok("siteclone", "toko", "salinan")
    assert [p.name for p in (box.www / "salinan/bootstrap/cache").iterdir()] == [".gitignore"]
    assert not (box.www / "salinan/public/hot").exists()


def test_clone_links_point_into_the_clone(box):
    """`php artisan storage:link` membuat symlink absolut: dulu unggahan di salinan tidak pernah tampil karena public/storage menunjuk ke sumber."""
    d = laravel(box)
    (d / "storage/app/public").mkdir(parents=True)
    (d / "public/storage").symlink_to(d / "storage/app/public")
    (d / "public/rel").symlink_to("../storage")
    (d / "public/luar").symlink_to("/usr/share")
    box.ok("siteclone", "toko", "salinan")
    c = box.www / "salinan"
    assert os.readlink(c / "public/storage") == str(c / "storage/app/public")
    assert os.readlink(c / "public/rel") == "../storage" and os.readlink(c / "public/luar") == "/usr/share"


@pytest.mark.parametrize("eng", ["mariadb", "mysql"])
def test_clone_with_data_copies_the_source_database(box, eng):
    laravel(box, "toko-online", eng)
    out = box.ok("siteclone", "toko-online", "coba", "--with-db")
    assert (box.stub / "db" / eng / "coba").read_text() == "isi toko-online", out
    assert not list((box.root / "backup").rglob("*.sql.gz")), "dump perantara dibersihkan"


@pytest.mark.parametrize("line", ['DATABASE_URL="mysql://app:x@127.0.0.1/app"', "DB_NAME=bedrock", "database.default.database = ci4"])
def test_clone_never_claims_a_separate_database_it_did_not_make(box, line):
    """Symfony, Bedrock, dan CodeIgniter menamai pengaturannya lain; salinannya masih memakai database sumber dan itu harus dikatakan."""
    pub = box.project("ap")
    (box.www / "ap/.env").write_text(line + "\n")
    box.ok("site", "add", "ap", pub, "--php", "8.3")
    out = box.ok("siteclone", "ap", "salinan")
    assert "masih memakai database SUMBER" in out and "terpisah" not in out


@pytest.mark.parametrize("line", ["LOG_DB_DATABASE=toko_log", "ARSIP_DATABASE_URL=mysql://toko@127.0.0.1/toko_arsip", "DB_DATABASE_TENANT=toko_tenant"])
def test_clone_names_the_other_connections_that_still_use_the_source(box, line):
    """Hanya database utama yang dibuatkan salinannya. Dulu pesannya "terpisah", padahal koneksi kedua tetap menulis ke database sumber."""
    d = laravel(box)
    with (d / ".env").open("a") as f:
        f.write(line + '\nREDIS_DB=2\nREDIS_DATABASE=2\nKOSONG_DB_DATABASE=""\n# LAIN_DB_DATABASE=contoh\n')
    out = box.ok("siteclone", "toko", "salinan")
    assert f"tetapi {line.split('=')[0]} di .env masih menunjuk ke database SUMBER" in out and "terpisah" not in out


def test_wordpress_clone_has_its_own_object_cache(box):
    """Redis dipakai bersama semua situs. Dengan awalan yang sama, salinan membaca dan menimpa pengaturan sumber yang tersimpan di cache."""
    box.ok("appinstall", "wordpress", "blog", "--db", "mariadb")
    wc = box.www / "blog/wp-config.php"
    wc.write_text(wc.read_text().replace("<?php", "<?php\ndefine( 'WP_CACHE_KEY_SALT', 'blog.lab' );", 1))
    box.ok("siteclone", "blog", "jurnal")
    new = (box.www / "jurnal/wp-config.php").read_text()
    for key in ("WP_CACHE_KEY_SALT", "WP_REDIS_PREFIX"):
        assert re.findall(rf"define\(\s*'{key}',\s*'([^']*)'", new) == ["jurnal_"], new


def test_clone_env_values_that_name_the_source_follow_the_clone(box):
    d = laravel(box)
    with (d / ".env").open("a") as f:
        f.write("SESSION_DOMAIN=.toko.lab\nSANCTUM_STATEFUL_DOMAINS=toko.lab,my-toko.lab,toko.lab.example.com\nCACHE_STORE=redis\nKEY_FILE=%s/kunci.json\nLAIN=%s-lama/x\n" % (d, d))
    box.ok("siteclone", "toko", "salinan")
    env = (box.www / "salinan/.env").read_text()
    c = box.www / "salinan"
    for line in (
        "SESSION_DOMAIN=.salinan.lab",
        "SANCTUM_STATEFUL_DOMAINS=salinan.lab,my-toko.lab,toko.lab.example.com",
        f"KEY_FILE={c}/kunci.json",
        f"LAIN={d}-lama/x",
        "REDIS_PREFIX=salinan_",
        "CACHE_PREFIX=salinan_cache_",
    ):
        assert line in env.splitlines(), (line, env)


def test_clone_of_a_sqlite_project_uses_its_own_file(box):
    d = laravel(box)
    (d / "database").mkdir()
    (d / "database/database.sqlite").write_text("isi")
    (d / ".env").write_text(f"APP_URL=https://toko.lab\nDB_CONNECTION=sqlite\nDB_DATABASE={d}/database/database.sqlite\n")
    out = box.ok("siteclone", "toko", "salinan")
    c = box.www / "salinan"
    assert f"DB_DATABASE={c}/database/database.sqlite\n" in (c / ".env").read_text() and (c / "database/database.sqlite").read_text() == "isi"
    assert dbs(box) == ["mariadb/toko"], out


@pytest.mark.parametrize("eng", ["mariadb", "mysql"])
def test_wordpress_clone_is_separate_from_its_source(box, eng):
    """Dulu wp-config.php disalin apa adanya: salinan membaca dan MENULIS database sumber sambil mengaku terpisah, dan wp-admin-nya 404."""
    box.ok("appinstall", "wordpress", "blog", "--db", eng)
    (box.stub / "db" / eng / "blog").write_text("isi blog")
    src = (box.www / "blog/wp-config.php").read_bytes()
    out = box.ok("siteclone", "blog", "jurnal", "--with-db")
    wc = (box.www / "jurnal/wp-config.php").read_text()
    for key, val in (
        ("DB_NAME", "jurnal"),
        ("DB_USER", "jurnal"),
        ("DB_PASSWORD", "sandi-jurnal"),
        ("DB_HOST", "127.0.0.1:3307" if eng == "mysql" else "127.0.0.1"),
        ("WP_HOME", "https://jurnal.lab"),
        ("WP_SITEURL", "https://jurnal.lab"),
    ):
        assert re.findall(rf"define\(\s*'{key}',\s*'([^']*)'", wc) == [val], (key, wc)
    assert wc.startswith("<?php\n") and (box.www / "jurnal/wp-config.php").stat().st_mode & 0o777 == 0o600
    assert (box.stub / "db" / eng / "jurnal").read_text() == "isi blog" and (box.www / "blog/wp-config.php").read_bytes() == src
    assert "location ~ \\.php$ {\n" in (box.sites / "jurnal.conf").read_text()
    assert "terpisah" in out


def test_clone_keeps_the_kind_folder_and_php_of_its_source(box):
    d = box.project("situs", "static")  # punya folder public/, tetapi akar situsnya folder proyek
    box.ok("site", "add", "situs", d)
    box.ok("siteclone", "situs", "situs-2")
    assert f"root {box.www}/situs-2;" in (box.sites / "situs-2.conf").read_text()
    pub = box.project("ap")
    box.ok("site", "add", "ap", pub, "--php", "8.3", "--apache")
    out = box.ok("siteclone", "ap", "ap-2")
    vh = (box.vhosts / "ap-2.conf").read_text()
    assert f'DocumentRoot "{box.www}/ap-2/public"' in vh and "php-fpm-dev-8.3.sock" in vh
    assert "terpisah" not in out and "masih memakai" in out, "tanpa .env dan wp-config.php tidak boleh mengaku terpisah"


def test_clone_tells_which_protection_was_not_copied(box):
    d = box.project("rahasia", "static")
    box.ok("site", "add", "rahasia", d)
    f = box.sites / "rahasia.conf"
    f.write_text(f.read_text().replace("    location / {", '    auth_basic "Restricted";\n    location / {'))
    assert "kata sandi dasar" in box.ok("siteclone", "rahasia", "rahasia-2")


@pytest.mark.parametrize("kind", ["go", "python", "nextjs"])
def test_app_projects_are_not_cloned_into_a_public_copy_of_their_source_code(box, kind):
    """Dulu "kloning" proyek aplikasi menjadi situs STATIS yang menyajikan kode sumbernya, tanpa aplikasi yang berjalan."""
    box.ok("appinstall", kind, "api")
    before = state(box)
    assert "belum bisa dikloning" in box.bad("siteclone", "api", "api-2")
    assert state(box) == before


@pytest.mark.parametrize("fail", ["fail-db-create", "fail-db-creds", "fail-db-dump", "fail-db-restore", "mkcert-fail", "nginx-t-fail"])
def test_failed_clone_leaves_nothing(box, fail):
    laravel(box)
    before = state(box)
    box.flag(fail)
    out = box.bad("siteclone", "toko", "salinan", "--with-db")
    assert "dibatalkan" in out and "Traceback" not in out
    assert state(box) == before
    box.flag(fail, False)
    box.ok("siteclone", "toko", "salinan", "--with-db")


# ---------------------------------------------------------------- deploy


def test_deploy_info_and_steps_for_every_kind(box):
    want = {
        "laravel": {"composer_install", "artisan_migrate", "artisan_optimize", "fpm_restart"},
        "wordpress": {"fpm_restart"},
        "go": {"go_build", "app_restart"},
        "python": {"pip_install", "app_restart"},
        "nextjs": {"node_install", "node_build", "app_restart"},
    }
    for kind in KINDS:
        box.ok("appinstall", kind, "x-" + kind)
        info = json.loads(box.ok("deploy", "info", "x-" + kind))
        assert want[kind] <= {s["id"] for s in info["steps"]}, (kind, info)
    pub = box.project("ap")
    box.ok("site", "add", "ap", pub, "--php", "8.3", "--apache")
    assert "== fpm_restart ==" in box.ok("deploy", "run", "x-laravel", "fpm_restart")
    info = json.loads(box.ok("deploy", "info", "ap"))
    assert info["php"] == "8.3" and info["dir"] == str(box.www / "ap"), "situs Apache punya folder proyek yang sama seperti situs PHP lain"


def test_deploy_stops_at_the_failing_step_and_can_be_repeated(box):
    box.ok("appinstall", "laravel", "toko")
    box.flag("migrate-fail")
    box.calls(clear=True)
    out = box.bad("deploy", "run", "toko", "artisan_migrate,artisan_optimize")
    assert "berhenti di langkah 'artisan_migrate'" in out and "sengaja" in out and "OK: deploy selesai" not in out
    assert not any("artisan optimize" in c for c in box.calls()), "langkah sesudah yang gagal tidak dijalankan"
    box.flag("migrate-fail", False)
    assert "OK: deploy selesai" in box.ok("deploy", "run", "toko", "artisan_migrate,artisan_optimize")


def test_two_deploys_of_one_site_never_overlap(box):
    """Panel, webhook, dan terminal bisa bertabrakan; deploy yang ditinggal panel yang mati pun masih berjalan. Situs lain tidak ikut menunggu."""
    box.ok("appinstall", "laravel", "toko")
    box.ok("appinstall", "laravel", "toko2")
    box.calls(clear=True)
    box.flag("migrate-slow")
    p = box.start("deploy", "run", "toko", "artisan_migrate")
    box.wait_call("php artisan migrate")
    box.ok("deploy", "run", "toko2", "dump_autoload")
    assert "deploy lain" in box.bad("deploy", "run", "toko", "dump_autoload")
    os.killpg(p.pid, signal.SIGKILL)  # mati mendadak: kunci lepas sendiri
    p.communicate(timeout=30)
    box.ok("deploy", "run", "toko", "dump_autoload")


def test_deploy_info_json_survives_the_panel_secret_filter(box):
    """Runner panel menyamarkan `password: x` berikut tanda kutip sesudahnya: pesan commit seperti itu dulu merusak JSON dan tab Deploy gagal dibuka."""
    box.ok("appinstall", "laravel", "toko")
    d = box.www / "toko"
    git = ["/usr/bin/git", "-C", str(d), "-c", "user.name=a", "-c", "user.email=a@contoh.example"]
    msg = "reset password: x"
    subprocess.run([*git[:3], "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", msg], check=True)
    out = box.ok("deploy", "info", "toko")
    scrub = re.compile(r"((?:pass(?:word)?|token|secret|key)\s*[=:]\s*)\S+|(Bearer\s+)\S+|[A-Za-z0-9_\-]{40,}", re.I)  # sama dengan scrubRE di internal/core/runner.go
    assert not scrub.search(out), out
    assert json.loads(out)["git"]["commit"].endswith(msg)
