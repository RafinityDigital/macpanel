"""One-click installers and site cloning in the sandbox (sitebox.py): the REAL install.py, projects.py, worker.py, site.py and addsite.sh.
The database, composer, curl, mise and launchctl are fakes; the rules for database names are the real ones."""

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
    """Everything a failed installation can leave behind: site, certificate, project folder (also an empty one), database, dump and worker."""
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
    assert "location ~ \\.php$ {\n" in (box.sites / "app-wordpress.conf").read_text(), "WordPress must run every .php"


@pytest.mark.parametrize(("name", "db"), [("toko-online", "toko_online"), ("1toko", "db_1toko"), ("admin", "db_admin"), ("a" * 30, "a" * 30), ("9" * 30, "db_" + "9" * 29)])
def test_every_valid_site_name_gets_a_valid_database(box, name, db):
    """The rules for database names are narrower than those for site names: "toko-online" used to fail at the first step every time."""
    box.ok("appinstall", "laravel", name)
    assert dbs(box) == ["mariadb/" + db] and f"DB_DATABASE={db}\n" in (box.www / name / ".env").read_text()


def test_wordpress_on_mysql_talks_to_mysql_not_mariadb(box):
    """MySQL runs on 3307; DB_HOST without a port means 3306, which is MariaDB."""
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
    box.wait_call("composer-slow")
    assert dbs(box) == ["mariadb/toko"]
    os.killpg(p.pid, sig)
    out, _ = p.communicate(timeout=60)
    assert p.returncode != 0 and "dibatalkan" in out, out
    assert state(box) == before


def test_install_never_touches_an_existing_database(box):
    """The derived database name can already exist (another project, or made by hand): the installation is refused, and that database stays intact."""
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
    """The workers "api" and "api-2" are two projects. "api" used to be refused while "api-2" existed, and removing the site "api" whose worker was already
    gone stopped the worker "api-2"."""
    box.ok("appinstall", "go", "api-2")
    box.ok("appinstall", "go", "api")
    assert workers(box) == ["api", "api-2"]
    box.ok("worker", "remove", "api")
    box.ok("site", "remove", "api")
    assert workers(box) == ["api-2"]


# ---------------------------------------------------------------- cloning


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


def test_the_password_of_the_public_address_comes_along(box):
    laravel(box)
    users = box.ops / "nginx/auth/toko.htpasswd"
    users.parent.mkdir()
    users.write_text("tim:{PLAIN}sandi\n")
    box.flag("public-real")
    box.ok("siteclone", "toko", "terbuka")
    box.ok("public", "auth", "toko", "on")
    box.ok("waf", "body", "allow", "toko", "--page", "/hook/*")
    assert "OK: alamat publik salinan meminta kata sandi" in box.ok("siteclone", "toko", "salinan")
    guard = json.loads((box.ops / "nginx/guard/guard.json").read_text())
    asks, forms = guard["public"], guard["body"]["sites"]
    assert forms["salinan"] == forms["toko"] == {"allow": [{"rule": 0, "page": "/hook/*", "field": ""}]}, "the same forms are mistaken for an attack in the copy"
    assert {n for n, v in asks.items() if v["auth"]} == {"toko", "salinan"}
    assert (box.ops / "nginx/auth/salinan.htpasswd").read_text() == users.read_text() and not (box.ops / "nginx/auth/terbuka.htpasswd").exists()


def test_clone_has_its_own_database_even_with_a_commented_example_above(box):
    """phpdotenv uses the LAST active line. The first matching line used to be replaced even when it was only a commented example, so the copy wrote to its
    source database."""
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
    """`php artisan optimize` (a Deploy step) stores the source's credentials and paths in bootstrap/cache/config.php; while it exists, .env is ignored."""
    d = laravel(box)
    (d / "bootstrap/cache").mkdir(parents=True)
    for f in ("config.php", "routes-v7.php", "packages.php", ".gitignore"):
        (d / "bootstrap/cache" / f).write_text("<?php")
    (d / "public/hot").write_text("http://127.0.0.1:5173")
    box.ok("siteclone", "toko", "salinan")
    assert [p.name for p in (box.www / "salinan/bootstrap/cache").iterdir()] == [".gitignore"]
    assert not (box.www / "salinan/public/hot").exists()


def test_clone_links_point_into_the_clone(box):
    """`php artisan storage:link` makes an absolute symlink: before, uploads in the copy never showed up because public/storage pointed to the source."""
    d = laravel(box)
    (d / "storage/app/public").mkdir(parents=True)
    (d / "public/storage").symlink_to(d / "storage/app/public")
    (d / "public/rel").symlink_to("../storage")
    (d / "public/luar").symlink_to("/usr/share")
    box.ok("siteclone", "toko", "salinan")
    c = box.www / "salinan"
    assert os.readlink(c / "public/storage") == str(c / "storage/app/public")
    assert os.readlink(c / "public/rel") == "../storage" and os.readlink(c / "public/luar") == "/usr/share"


SCRUB = re.compile(r"((?:pass(?:word)?|token|secret|key)\s*[=:]\s*)\S+|(Bearer\s+)\S+|[A-Za-z0-9_\-]{40,}", re.I)  # = scrubRE in internal/core/runner.go

LIVE = {  # name: a value that must not leave the source; none of them looks like a real key
    "MAIL_HOST": "smtp.rhs-0.example",
    "MAIL_PASSWORD": "rhs-1",
    "MIDTRANS_SERVER_KEY": "rhs-2",
    "XENDIT_SECRET_KEY": "rhs-3",
    "STRIPE_SECRET": "rhs-4",
    "AWS_SECRET_ACCESS_KEY": "rhs-5",
    "FONNTE_TOKEN": "rhs-6",
    "FCM_SERVER_KEY": "rhs-7",
}


def holds(box, needle, *but):
    """Every file in the whole sandbox that holds this text, apart from those below `but`."""
    found = [p for p in box.tmp.rglob("*") if p.is_file() and not p.is_symlink() and needle.encode() in p.read_bytes()]
    return [str(p.relative_to(box.tmp)) for p in found if not any(b in p.parents for b in but)]


def test_clone_does_not_carry_the_keys_that_send_email_and_bill_customers(box):
    """The copy used to have every key of its source, so trying it out could email or charge real customers."""
    d = laravel(box)
    own = 'APP_KEY=base64:c2VuZGlyaQ==\nJWT_SECRET=milik-sendiri\nGUDANG_NOMOR=7\nMIDTRANS_IS_PRODUCTION=true\nGOOGLE_CLIENT_SECRET=rhs-8\nMAIL_MAILER=smtp\nMAIL_FROM_NAME="Toko Kita"\n'
    with (d / ".env").open("a") as f:
        f.write(own + "".join(f"{k}={v}\n" for k, v in LIVE.items()))
    src, when = (d / ".env").read_bytes(), (d / ".env").stat().st_mtime_ns
    out = box.ok("siteclone", "toko", "salinan", "--with-db")
    env = (box.www / "salinan/.env").read_text().splitlines()
    assert [ln for ln in env if ln.split("=")[0] in LIVE] == [f"{k}=" for k in LIVE]
    assert "MAIL_MAILER=log" in env and "MAIL_MAILER=smtp" not in env
    assert [ln for ln in own.splitlines() if ln not in env] == ["MAIL_MAILER=smtp"], "the app's own secrets and ordinary values stay"
    assert "DB_DATABASE=salinan" in env and "DB_PASSWORD=sandi-salinan" in env
    assert ((d / ".env").read_bytes(), (d / ".env").stat().st_mtime_ns) == (src, when), "the source must not be touched"
    assert f"dikosongkan di .env: {', '.join(LIVE)}\n" in out and "dimatikan di .env: MAIL_MAILER\n" in out
    assert "PERINGATAN: kunci ini tidak dikenali kegunaannya dan masih aktif di .env: GOOGLE_CLIENT_SECRET. " in out
    assert "rhs-" not in out and "milik-sendiri" not in out and "c2VuZGlyaQ" not in out, "a value was printed"
    assert holds(box, "rhs-", d) == ["home/MacPanel/wwwroot/salinan/.env"], "only the unknown one is still in the copy"
    assert "rhs-8" in (box.www / "salinan/.env").read_text()


@pytest.mark.parametrize("fail", ["fail-db-creds", "fail-db-restore", "nginx-t-fail"])
def test_a_clone_that_fails_says_no_value_and_leaves_no_key_behind(box, fail):
    d = laravel(box)
    (d / ".env.production").write_text("STRIPE_SECRET=rhs-1\n")
    with (d / ".env").open("a") as f:
        f.write("MIDTRANS_SERVER_KEY=rhs-2\nGOOGLE_CLIENT_SECRET=rhs-3\n")
    before = state(box)
    box.flag(fail)
    assert "rhs-" not in box.bad("siteclone", "toko", "salinan", "--with-db")
    assert state(box) == before and holds(box, "rhs-", d) == []


def test_the_names_in_the_output_survive_the_filter_for_secrets_of_the_panel(box):
    """The panel masks what looks like a secret in the output of a job. The names of the keys have to come through, or the owner cannot check them."""
    d, long = laravel(box), "MIDTRANS_SERVER_KEY_FOR_THE_SECOND_SHOP_IN_BANDUNG"
    with (d / ".env").open("a") as f:
        f.write(f"STRIPE_SECRET=rhs-1\nSTRIPE_KEY=rhs-2\n{long}=rhs-3\nGOOGLE_CLIENT_SECRET=rhs-4\nSENTRY_TOKEN=rhs-5\n")
    out = box.ok("siteclone", "toko", "salinan", "--with-db")
    said = [ln for ln in out.splitlines() if "kunci" in ln]
    assert len(said) == 2 and not any(SCRUB.search(ln) for ln in said), said
    assert "STRIPE_SECRET, STRIPE_KEY, MIDTRANS_SERVER_KEY_…_SHOP_IN_BANDUNG" in out and "GOOGLE_CLIENT_SECRET, SENTRY_TOKEN. " in out


def test_clone_treats_every_env_file_the_same_way(box):
    """Symfony and Vite read .env.local and .env.production on top of .env."""
    d = laravel(box)
    (d / "api").mkdir()
    (d / "vendor/paket").mkdir(parents=True)
    given = {
        ".env.production": "APP_URL=https://toko.lab\nSTRIPE_SECRET=rhs-1\nVITE_JUDUL=Toko\nDB_DATABASE=toko\nDB_PASSWORD=sandi-toko\nDATABASE_URL=mysql://toko:sandi-toko@127.0.0.1/toko\n",
        ".env.local": "MAILER_DSN=smtp://a:rhs-2@smtp.contoh.example\n",
        ".env.example": "MIDTRANS_SERVER_KEY=rhs-3\nDB_DATABASE=laravel\n",
        "api/.env": f"XENDIT_SECRET_KEY=rhs-4\nBERKAS={d}/x\n",
        ".env.testing": "DB_DATABASE=toko_uji\n",
        ".env.lama": "NAMA=caf\udce9\nFONNTE_TOKEN=rhs-5\n",
        ".env.staging": "VITE_JUDUL=Coba\n",
        ".env.antrean": "QUEUE_CONNECTION=redis\nREDIS_PREFIX=toko_\n",
        ".env.local.php": "<?php return ['STRIPE_SECRET' => 'rhs-6'];",
        "vendor/paket/.env": "STRIPE_SECRET=contoh-paket\n",
    }
    for name, text in given.items():
        (d / name).write_bytes(text.encode("utf-8", "surrogateescape"))
    before = {n: (d / n).read_bytes() for n in given}
    out = box.ok("siteclone", "toko", "salinan")
    c = box.www / "salinan"
    got = {n: (c / n).read_bytes().decode("utf-8", "surrogateescape") if (c / n).exists() else None for n in given}
    assert got[".env.production"] == (
        "APP_URL=https://salinan.lab\nSTRIPE_SECRET=\nVITE_JUDUL=Toko\nDB_DATABASE=salinan\nDB_PASSWORD=sandi-salinan\n# turned off while cloning: it pointed at the database of the source\n"
    )
    assert got[".env.local"] == "MAILER_DSN=null://null\n" and got[".env.example"] == "MIDTRANS_SERVER_KEY=\nDB_DATABASE=laravel\n"
    assert got["api/.env"] == f"XENDIT_SECRET_KEY=\nBERKAS={c}/x\n" and got[".env.lama"] == "NAMA=caf\udce9\nFONNTE_TOKEN=\n"
    assert got[".env.antrean"] == "QUEUE_CONNECTION=redis\nREDIS_PREFIX=salinan_\nCACHE_PREFIX=salinan_cache_\n", "the worker of the source would run the jobs of the copy"
    assert got[".env.local.php"] is None, "Symfony writes this one from the others, and reads nothing else while it is there"
    assert all(got[n] == given[n] for n in (".env.testing", ".env.staging", "vendor/paket/.env"))
    for line in ("dikosongkan di .env.production: STRIPE_SECRET\n", "dimatikan di .env.local: MAILER_DSN\n", "dikosongkan di api/.env: XENDIT_SECRET_KEY\n"):
        assert line in out
    assert "PERINGATAN: pengaturan database di .env.testing tidak diubah" in out, "the tests of the copy would empty the test database of the source"
    assert "rhs-" not in out and holds(box, "rhs-", d) == []
    assert {n: (d / n).read_bytes() for n in given} == before


def test_an_env_file_that_is_a_link_is_copied_and_never_written_through(box):
    d = laravel(box)
    shared = box.www / "bersama"
    shared.mkdir()
    (shared / "env").write_text((d / ".env").read_text() + "STRIPE_SECRET=rhs-1\n")
    (shared / "local").write_text("FONNTE_TOKEN=rhs-2\n")
    (d / ".env").unlink()
    (d / ".env").symlink_to(shared / "env")
    (d / ".env.local").symlink_to("../bersama/local")
    before = [(shared / n).read_bytes() for n in ("env", "local")]
    box.ok("siteclone", "toko", "salinan")
    assert [(shared / n).read_bytes() for n in ("env", "local")] == before
    for n in (".env", ".env.local"):
        assert not (box.www / "salinan" / n).is_symlink() and "rhs-" not in (box.www / "salinan" / n).read_text()


def test_clone_loads_the_schedules_of_the_database_switched_off(box):
    """An EVENT that sends invoices would otherwise run in the source and in the copy. What it does on a real server is in test_clone_events.py."""
    laravel(box)
    box.calls(clear=True)
    box.ok("siteclone", "toko", "salinan", "--with-db")
    assert [c for c in box.calls() if c.startswith("macpanel db restore") and c.endswith(" --events-off")]


WP_DATA = "plugin email dan pembayaran WordPress masih aktif"
NO_ENV = "tidak punya .env, jadi tidak ada kunci yang dikosongkan"


def test_wordpress_clone_warns_about_the_keys_in_its_database(box):
    box.ok("appinstall", "wordpress", "blog")
    wc = box.www / "blog/wp-config.php"
    wc.write_text(wc.read_text().replace("<?php", "<?php\ndefine( 'WPMS_SMTP_PASS', 'rhs-1' );\ndefine('RECAPTCHA_SECRET', \"rhs-2\");", 1))
    out = box.ok("siteclone", "blog", "jurnal", "--with-db")
    assert WP_DATA in out and "Jeda situs ini" in out and "wp-content/plugins" in out and NO_ENV not in out
    assert "masih aktif di wp-config.php: WPMS_SMTP_PASS, RECAPTCHA_SECRET. " in out and "AUTH_KEY" not in out and "rhs-" not in out
    out = box.ok("siteclone", "blog", "kosong")
    assert WP_DATA not in out, "without its contents, the new database holds no key"
    assert "Database itu kosong" in out and "WPMS_SMTP_PASS" in out
    (box.stub / "db/mariadb/blog").unlink()  # not a database that the panel knows: the copy starts empty although its contents were asked for
    out = box.ok("siteclone", "blog", "kosong-2", "--with-db")
    assert WP_DATA not in out and "Database itu kosong" in out and "Tautan di dalam" not in out


def test_wordpress_with_an_env_file_gets_both(box):
    """Bedrock: the settings are in .env, WordPress itself in web/wp."""
    d = box.project("bedrock")
    (box.www / "bedrock/artisan").unlink()
    (box.www / "bedrock/public/wp/wp-includes").mkdir(parents=True)
    (box.www / "bedrock/.env").write_text("DB_NAME=bedrock\nAUTH_KEY=rhs-1\nMAILGUN_API_KEY=rhs-2\n")
    box.ok("site", "add", "bedrock", d, "--php", "8.3")
    out = box.ok("siteclone", "bedrock", "salinan")
    assert WP_DATA in out and "dikosongkan di .env: MAILGUN_API_KEY\n" in out and "rhs-" not in out
    assert (box.www / "salinan/.env").read_text() == "DB_NAME=bedrock\nAUTH_KEY=rhs-1\nMAILGUN_API_KEY=\n"


def test_clone_without_env_says_that_nothing_was_emptied(box):
    box.ok("site", "add", "ap", box.project("ap"), "--php", "8.3")
    assert NO_ENV in box.ok("siteclone", "ap", "ap-2")
    (box.www / "ap/.env.local").write_text("STRIPE_SECRET=rhs-1\n")
    out = box.ok("siteclone", "ap", "ap-3")
    assert NO_ENV not in out and "dikosongkan di .env.local: STRIPE_SECRET\n" in out
    box.ok("site", "add", "brosur", box.project("brosur", "static"))
    assert "PERINGATAN" not in box.ok("siteclone", "brosur", "brosur-2"), "a static site has nothing that sends"


@pytest.mark.parametrize("eng", ["mariadb", "mysql"])
def test_clone_with_data_copies_the_source_database(box, eng):
    laravel(box, "toko-online", eng)
    out = box.ok("siteclone", "toko-online", "coba", "--with-db")
    assert (box.stub / "db" / eng / "coba").read_text() == "isi toko-online", out
    assert not list((box.root / "backup").rglob("*.sql.gz")), "the intermediate dump should be cleaned up"


@pytest.mark.parametrize("line", ['DATABASE_URL="mysql://app:x@127.0.0.1/app"', "DB_NAME=bedrock", "database.default.database = ci4"])
def test_clone_never_claims_a_separate_database_it_did_not_make(box, line):
    """Symfony, Bedrock and CodeIgniter name their settings differently; the copy still uses the source database, and that has to be said."""
    pub = box.project("ap")
    (box.www / "ap/.env").write_text(line + "\n")
    box.ok("site", "add", "ap", pub, "--php", "8.3")
    out = box.ok("siteclone", "ap", "salinan")
    assert "masih memakai database SUMBER" in out and "terpisah" not in out


@pytest.mark.parametrize("line", ["LOG_DB_DATABASE=toko_log", "ARSIP_DATABASE_URL=mysql://toko@127.0.0.1/toko_arsip", "DB_DATABASE_TENANT=toko_tenant"])
def test_clone_names_the_other_connections_that_still_use_the_source(box, line):
    """Only the main database gets a copy. The message used to say "terpisah", although the second connection still wrote to the source database."""
    d = laravel(box)
    with (d / ".env").open("a") as f:
        f.write(line + '\nREDIS_DB=2\nREDIS_DATABASE=2\nKOSONG_DB_DATABASE=""\n# LAIN_DB_DATABASE=contoh\n')
    out = box.ok("siteclone", "toko", "salinan")
    assert f"tetapi {line.split('=')[0]} di .env masih menunjuk ke database SUMBER" in out and "terpisah" not in out


def test_wordpress_clone_has_its_own_object_cache(box):
    """All sites share Redis. With the same prefix, the copy reads and overwrites the source's settings that are stored in the cache."""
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
    """wp-config.php used to be copied as it was: the copy read and WROTE the source database while claiming to be separate, and its wp-admin gave 404."""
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
    d = box.project("situs", "static")  # has a public/ folder, but the site root is the project folder
    box.ok("site", "add", "situs", d)
    box.ok("siteclone", "situs", "situs-2")
    assert f"root {box.www}/situs-2;" in (box.sites / "situs-2.conf").read_text()
    pub = box.project("ap")
    box.ok("site", "add", "ap", pub, "--php", "8.3", "--apache")
    out = box.ok("siteclone", "ap", "ap-2")
    vh = (box.vhosts / "ap-2.conf").read_text()
    assert f'DocumentRoot "{box.www}/ap-2/public"' in vh and "php-fpm-dev-8.3.sock" in vh
    assert "terpisah" not in out and "masih memakai" in out, "without .env and wp-config.php it must not claim to be separate"


def test_clone_tells_which_protection_was_not_copied(box):
    d = box.project("rahasia", "static")
    box.ok("site", "add", "rahasia", d)
    f = box.sites / "rahasia.conf"
    f.write_text(f.read_text().replace("    location / {", '    auth_basic "Restricted";\n    location / {'))
    assert "kata sandi dasar" in box.ok("siteclone", "rahasia", "rahasia-2")


@pytest.mark.parametrize("kind", ["go", "python", "nextjs"])
def test_app_projects_are_not_cloned_into_a_public_copy_of_their_source_code(box, kind):
    """A "clone" of an app project used to become a STATIC site that served its source code, without a running app."""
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
    assert info["php"] == "8.3" and info["dir"] == str(box.www / "ap"), "an Apache site should have the same project folder as other PHP sites"


def test_deploy_stops_at_the_failing_step_and_can_be_repeated(box):
    box.ok("appinstall", "laravel", "toko")
    box.flag("migrate-fail")
    box.calls(clear=True)
    out = box.bad("deploy", "run", "toko", "artisan_migrate,artisan_optimize")
    assert "berhenti di langkah 'artisan_migrate'" in out and "sengaja" in out and "OK: deploy selesai" not in out
    assert not any("artisan optimize" in c for c in box.calls()), "steps after the failed one must not run"
    box.flag("migrate-fail", False)
    assert "OK: deploy selesai" in box.ok("deploy", "run", "toko", "artisan_migrate,artisan_optimize")


def test_two_deploys_of_one_site_never_overlap(box):
    """The panel, a webhook and a terminal can collide; a deploy left behind by a dead panel still runs too. Other sites do not have to wait."""
    box.ok("appinstall", "laravel", "toko")
    box.ok("appinstall", "laravel", "toko2")
    box.calls(clear=True)
    box.flag("migrate-slow")
    p = box.start("deploy", "run", "toko", "artisan_migrate")
    box.wait_call("migrate-slow")
    box.ok("deploy", "run", "toko2", "dump_autoload")
    assert "deploy lain" in box.bad("deploy", "run", "toko", "dump_autoload")
    os.killpg(p.pid, signal.SIGKILL)  # sudden death: the lock releases itself
    p.communicate(timeout=30)
    box.ok("deploy", "run", "toko", "dump_autoload")


def test_deploy_info_json_survives_the_panel_secret_filter(box):
    """The panel's runner masks `password: x` and the quote after it: such a commit message used to break the JSON, and the Deploy tab failed to open."""
    box.ok("appinstall", "laravel", "toko")
    d = box.www / "toko"
    git = ["/usr/bin/git", "-C", str(d), "-c", "user.name=a", "-c", "user.email=a@contoh.example"]
    msg = "reset password: x"
    subprocess.run([*git[:3], "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", msg], check=True)
    out = box.ok("deploy", "info", "toko")
    assert not SCRUB.search(out), out
    assert json.loads(out)["git"]["commit"].endswith(msg)
