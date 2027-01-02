"""macpanel public check: what is told before a site is opened to the internet. It reads and asks, and never runs or changes anything of the project."""

import json
import os
import plistlib
import re
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from guardbox import HIDDEN, STATIC, box, real  # noqa: F401 - fixture
from labcli import cli, core, publiccheck, taskhist, waf, worker

PHP = "root %(root)s; location / { try_files $uri $uri/ =404; } "
LARAVEL = PHP + HIDDEN + r"location ~ ^/index\.php(/|$) { fastcgi_pass unix:/x/php-fpm-dev-8.4.sock; } location ~ \.php$ { return 404; }"
WORDPRESS = PHP + HIDDEN + r"location ~ \.php$ { try_files $uri =404; fastcgi_pass unix:/x/php-fpm-dev-8.4.sock; }"
ORDER = ["debug", "env_local", "dbadmin", "unreadable", "files", "hot", "waf", "auto", "login", "isolate"]


@pytest.fixture
def web(box, monkeypatch):  # noqa: F811
    """Sites as nginx has them, without an nginx that answers: w.opens says what it would. Projects are in w.www/<site>."""
    monkeypatch.setattr(core, "SITES", box.dir / "sites")
    monkeypatch.setattr(core, "APPS_DIR", box.tmp / "www")
    w = SimpleNamespace(box=box, www=box.tmp / "www", asked=[], answers={}, off=False)

    def ask(host, path, agent="", **headers):
        w.asked.append((host, path))
        if w.off:
            raise ConnectionRefusedError
        return w.answers.get(path, (404, "text/html", b"<h1>404</h1>"))

    monkeypatch.setattr(waf, "ask", ask)

    def site(serve=STATIC, name="toko", public=False, **k):
        root = box.add(name, serve=serve.replace("%(root)s", "%(root)s/public") if public else serve, **k)
        (root / "public").mkdir(exist_ok=True) if public else None
        waf.install()
        return root

    w.site = site
    return w


def check(capsys, name="toko"):
    capsys.readouterr()
    cli.HANDLERS["public"](cli.build_parser().parse_args(["public", "check", name, "--json"]))
    d = json.loads(capsys.readouterr().out)
    assert [*d] == ["items"] and [x["id"] for x in d["items"]] == [i for i in ORDER if i in {x["id"] for x in d["items"]}], "always in this order"
    return {x["id"]: (x["level"], x["detail"]) for x in d["items"]}


def test_a_site_that_is_in_order(web, capsys):
    web.site(own='auth_basic "Tim"; auth_basic_user_file /x;')
    waf.set_site(SimpleNamespace(name="toko", mode="block", rate=None, login=None))
    assert check(capsys) == {**{i: ("ok", "") for i in ORDER if i != "dbadmin"}, "waf": ("ok", "block"), "isolate": ("ok", "static")}, "it has no database"


def test_what_is_only_a_warning(web, capsys):
    web.site()
    got = check(capsys)
    assert (got["waf"], got["auto"], got["login"]) == (("warn", "log"), ("ok", ""), ("warn", ""))
    waf.set_site(SimpleNamespace(name="toko", mode="off", rate=None, login=None))
    waf.auto(SimpleNamespace(do="set", on=False, limit=None, home=None))
    got = check(capsys)
    assert (got["waf"], got["auto"]) == (("warn", "off"), ("warn", ""))


def test_a_site_that_the_waf_does_not_see_is_not_called_protected(web, capsys):
    waf.install()
    (web.box.dir / "snippets/devices.conf").write_text("allow 127.0.0.1;\ndeny all;\n")
    web.box.add("toko", serve=STATIC, guard="include %(d)s/snippets/devices.conf;")
    waf.set_site(SimpleNamespace(name="toko", mode="block", rate=None, login=None))
    assert check(capsys)["waf"] == ("ok", "block"), "that very change put the guard in"
    web.box.add("toko", serve=STATIC, guard="include %(d)s/snippets/devices.conf;")
    got = check(capsys)
    assert (got["waf"], got["auto"]) == (("warn", "off"), ("warn", ""))


@pytest.mark.parametrize(
    "own,level", [("", "warn"), ('auth_basic "Tim"; auth_basic_user_file /x;', "ok"), ("auth_basic off;", "warn"), ("# auth_basic x;\n", "warn"), ("location /a { auth_basic x; }", "warn")]
)
def test_the_password_of_the_whole_site_counts(web, capsys, own, level):
    web.site(own=own)
    assert check(capsys)["login"][0] == level


def test_a_password_at_the_public_address_only_counts_too(web, capsys, monkeypatch):
    web.site()
    s = waf.load()
    monkeypatch.setattr(waf, "load", lambda: s | {"public": {"toko": {"https": True, "auth": True}}})
    assert check(capsys)["login"][0] == "ok"


# ---------------------------------------------------------------- debug


@pytest.mark.parametrize(
    "line,on",
    [
        ("APP_DEBUG=true", True), ("APP_DEBUG=TRUE  # sementara", True), ("export APP_DEBUG='(true)'", True), ("APP_DEBUG=1", True), ("APP_DEBUG=on", True), ("APP_DEBUG=false\nAPP_DEBUG=true", True),
        ("APP_DEBUG=false", False), ("APP_DEBUG=", False), ('APP_DEBUG="0"', False), ("APP_DEBUG=null", False), ("# APP_DEBUG=true", False), ("APP_DEBUG=true\nAPP_DEBUG=false", False), ("APP_DEBUGGER=true", False),
        ("DEBUG=true", False), ("", False),
    ],
)  # fmt: skip
def test_debug_of_laravel(web, capsys, line, on):
    d = web.site(LARAVEL, public=True)
    (d / "artisan").write_text("")
    (d / ".env").write_text(f"APP_NAME=Toko\n{line}\n")
    assert check(capsys)["debug"] == (("bad", "APP_DEBUG") if on else ("ok", ""))


CACHED = """<?php return array (
  'app' =>
  array (
    'name' => 'Toko',
    'env' => '%s',
    'debug' => %s,
    'url' => 'https://toko.lab',
  ),
  'debugbar' => array ( 'debug' => true, ),
);
"""


def test_laravel_goes_by_its_stored_settings_when_it_has_them(web, capsys):
    """.env was corrected, and the site goes on showing its errors until the settings are stored again."""
    d = web.site(LARAVEL, public=True)
    (d / "artisan").write_text("")
    (d / "bootstrap/cache").mkdir(parents=True)
    (d / ".env").write_text("APP_ENV=production\nAPP_DEBUG=false\n")
    for env, debug, want in (("production", "false", ("ok", "")), ("local", "true", ("bad", "bootstrap/cache/config.php"))):
        (d / "bootstrap/cache/config.php").write_text(CACHED % (env, debug))
        assert check(capsys)["debug"] == want
    assert check(capsys)["env_local"] == ("warn", "bootstrap/cache/config.php")
    (d / ".env").write_text("APP_ENV=local\nAPP_DEBUG=true\n")
    got = check(capsys)
    assert (got["debug"], got["env_local"]) == (("bad", "APP_DEBUG"), ("warn", "local"))


@pytest.mark.parametrize("env,want", [("local", ("warn", "local")), ("dev", ("warn", "dev")), ("Development", ("warn", "Development")), ("production", ("ok", "")), ("staging", ("ok", ""))])
def test_the_environment(web, capsys, env, want):
    d = web.site(LARAVEL, public=True)
    (d / ".env").write_text(f"APP_ENV={env}\n")
    assert check(capsys)["env_local"] == want


def app(web, monkeypatch, tmp_path, kind="python", port=3107, dotenv=True, env=None, name="toko"):
    """An app of MacPanel: the definition of its worker, and a site that forwards to it."""
    d = web.site(f"location / {{ proxy_pass http://127.0.0.1:{port}; }}", name=name)
    p = {
        "WorkingDirectory": str(d), "ProgramArguments": ["/usr/bin/true"], "EnvironmentVariables": {"PORT": str(port), "HOST": "127.0.0.1", **(env or {})},
        taskhist.APP: {"kind": kind, "runtime": "3.13", "build": "", "target": "", "start": "", "dotenv": dotenv},
    }  # fmt: skip
    worker.AGENTS.mkdir(parents=True, exist_ok=True)
    worker.plist_path("worker", name).write_bytes(plistlib.dumps(p))
    return d


SETTINGS = [
    ("DEBUG = True", "", True), ("DEBUG = False", "", False), ("DEBUG = True  # nanti dimatikan\n\nDEBUG = False", "", False), ("DEBUG: bool = True", "", True), ("# DEBUG = True", "", False),
    ("DEBUG = os.environ.get('DEBUG', 'False') == 'True'", "", False), ("DEBUG = os.environ.get('DEBUG', 'False') == 'True'", "DEBUG=True", True), ("DEBUG = env.bool('DJANGO_DEBUG', default=True)", "", True),
    ("DEBUG = env.bool('DJANGO_DEBUG', default=True)", "DJANGO_DEBUG=off", False), ("DEBUG = env('DEBUG')", "DEBUG=1", True), ("DEBUG = config('DEBUG', cast=bool)", "DEBUG=False", False),
    ("DEBUG = int(os.getenv('DEBUG', 0))", "", False), ("DEBUG_TOOLBAR = True\nDEBUG = False", "DEBUG=true", False),
]  # fmt: skip


@pytest.mark.parametrize("text,env,on", SETTINGS, ids=range(len(SETTINGS)))
def test_debug_of_django(web, capsys, monkeypatch, tmp_path, text, env, on):
    d = app(web, monkeypatch, tmp_path)
    (d / "manage.py").write_text('os.environ.setdefault("DJANGO_SETTINGS_MODULE", "inti.settings")\n')
    (d / "inti").mkdir()
    (d / "inti/settings.py").write_text(f"import os\n{text}\n")
    (d / ".env").write_text(env + "\n")
    assert check(capsys)["debug"] == (("bad", "DEBUG") if on else ("ok", ""))


def test_the_settings_that_django_really_uses(web, capsys, monkeypatch, tmp_path):
    d = app(web, monkeypatch, tmp_path, env={"DJANGO_SETTINGS_MODULE": "inti.settings.produksi"})
    (d / "manage.py").write_text('os.environ.setdefault("DJANGO_SETTINGS_MODULE", "inti.settings.lokal")\n')
    (d / "inti/settings").mkdir(parents=True)
    (d / "inti/settings/lokal.py").write_text("DEBUG = True\n")
    (d / "inti/settings/produksi.py").write_text("DEBUG = False\n")
    assert check(capsys)["debug"] == ("ok", "")
    (d / "inti/settings/produksi.py").write_text("DEBUG = not PRODUKSI\n")
    assert "debug" not in check(capsys), "it cannot be read from the text, so it is not called safe"
    (d / "inti/settings/produksi.py").write_text("raise SystemExit(open('dijalankan', 'w').close())\nDEBUG = True\n")
    assert check(capsys)["debug"] == ("bad", "DEBUG") and not (d / "dijalankan").exists(), "read, never run"


def test_debug_of_other_python_apps(web, capsys, monkeypatch, tmp_path):
    d = app(web, monkeypatch, tmp_path)
    assert check(capsys)["debug"] == ("ok", "")
    for line, want in (("DEBUG=true", ("bad", "DEBUG")), ("FLASK_DEBUG=1", ("bad", "FLASK_DEBUG")), ("DEBUG=0", ("ok", ""))):
        (d / ".env").write_text(line + "\n")
        assert check(capsys)["debug"] == want


def test_node_goes_by_what_the_process_got(web, capsys, monkeypatch, tmp_path):
    d = app(web, monkeypatch, tmp_path, kind="nextjs")
    now = {"env": None}
    monkeypatch.setattr(publiccheck, "node_env", lambda port: now["env"])
    assert "debug" not in check(capsys), "it does not run, and nothing is set: not known"
    (d / ".env").write_text("DEBUG=express:*\nNODE_ENV=development\n")
    assert check(capsys)["debug"] == ("bad", "NODE_ENV")
    now["env"] = "production"
    assert check(capsys)["debug"] == ("ok", "")
    now["env"] = ""
    assert check(capsys)["debug"] == ("ok", "")
    now["env"] = "development"
    assert check(capsys)["debug"] == ("bad", "NODE_ENV")


@pytest.mark.macos
def test_the_environment_of_a_real_process_is_read_and_nothing_else_of_it_is_told(tmp_path):
    code = "import socket, sys, time; s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(); print(s.getsockname()[1], flush=True); time.sleep(60)"
    for env, want in (({"NODE_ENV": "development"}, "development"), ({"NODE_ENV": "production", "X_NODE_ENV": "development"}, "production"), ({}, "")):
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env={"PATH": os.environ["PATH"], "RAHASIA": "contoh", **env})
        try:
            assert p.stdout is not None
            assert publiccheck.node_env(int(p.stdout.readline())) == want
        finally:
            p.kill()
            p.wait()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        assert publiccheck.node_env(s.getsockname()[1]) is None, "nobody listens there"


def test_a_site_whose_project_is_not_known_is_not_called_safe(web, capsys):
    web.site("location / { proxy_pass http://127.0.0.1:3999; }")
    got = check(capsys)
    assert not {"debug", "env_local", "files", "hot"} & {*got} and got["unreadable"] == ("ok", "")


def test_a_settings_file_outside_the_project_is_not_read(web, capsys, tmp_path):
    d = web.site(LARAVEL, public=True)
    (tmp_path / "lain").write_text("APP_DEBUG=true\nAPP_ENV=local\n")
    (d / ".env").symlink_to(tmp_path / "lain")
    got = check(capsys)
    assert "debug" not in got and "env_local" not in got
    (d / ".env").unlink()
    (d / ".env").symlink_to("env.server")
    (d / "env.server").write_text("APP_DEBUG=true\n")
    assert check(capsys)["debug"] == ("bad", "APP_DEBUG"), "a link inside the project is fine"


# ---------------------------------------------------------------- what lies in the served folder


def opens(web, *paths):
    for p in paths:
        web.answers[f"/{p}"] = (200, "application/octet-stream", b"isi")


def put(root, *paths):
    for p in paths:
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_text("")


LEFT = ["dump.sql", "a/b/Toko.SQL.GZ", "situs.zip", "x.tar", "x.tar.gz", "x.tgz", "index.html.bak", ".env.lama"]
FINE = ["index.html", "sql", "zip.html", "a.sqlx", "target.js", "x.target.css", "backup.html", "info.html", "env", "peta.sql.html"]


def test_files_that_do_not_belong_there(web, capsys):
    root = web.site()
    put(root, *FINE)
    assert check(capsys)["files"] == ("ok", "")
    for x in LEFT:
        put(root, x)
        opens(web, x)
        assert check(capsys)["files"] == ("bad", x), x
        (root / x).unlink()


MODEL = "asr/english-0.15.tar.gz"


@pytest.mark.parametrize(
    "page,text",
    [
        ("index.html", '<a href="/asr/english-0.15.tar.gz">Unduh</a>'),
        ("app/suara.mjs", "const model = `${base}/english-0.15.tar.gz`;"),
        ("a.js", 'load("../asr/english-0.15.tar.gz")'),
        ("a.js", 'x={url:"\\/asr\\/english-0.15.tar.gz"}'),
        ("gaya.css", "@import url(asr/english-0.15.tar.gz);"),
        ("index.html", "Ambil english-0.15.tar.gz. Lalu buka."),
    ],
)
def test_an_archive_that_the_site_itself_names_is_part_of_it(web, capsys, page, text):
    """A page that loads a speech model, for example. It was told as a file that somebody had forgotten."""
    root = web.site()
    put(root, MODEL, page)
    opens(web, MODEL)
    assert check(capsys)["files"] == ("bad", MODEL)
    (root / page).write_text(text)
    assert check(capsys)["files"] == ("ok", "")


@pytest.mark.parametrize("name", ["a.zip", "a.tgz", "a.tar", "a.tar.gz", "a.tar.zst", "A.ZIP", "situs lama.zip"])
def test_every_kind_of_archive_can_be_named(web, capsys, name):
    root = web.site()
    put(root, name)
    opens(web, name, name.replace(" ", "%20"))
    (root / "index.html").write_text(f'<a href="{name.replace(" ", "%20")}">Unduh</a>')
    assert check(capsys)["files"] == ("ok", "")


@pytest.mark.parametrize(
    "name", ["dump.sql", "dump.sql.gz", "dump.sql.zip", "toko.sql.tar.gz", "Toko.SQL.tgz", "index.html.bak", "situs.bak.zip", ".env.lama", ".env.zip", "phpinfo.php", "adminer.php"]
)
def test_a_dump_a_backup_and_a_script_are_told_even_when_they_are_named(web, capsys, name):
    root = web.site(WORDPRESS)
    put(root, name)
    opens(web, name)
    (root / "index.html").write_text(f'<a href="/{name}">{name}</a>')
    assert check(capsys)["files"] == ("bad", name)


@pytest.mark.parametrize(
    "text",
    [
        "", "<a href='/asr/english-0.15.tar'>", "english-0.15.tar.gz.sig", "old-english-0.15.tar.gz", "/lama/english-0.15.tar.gz", "https://cdn.example.com/english-0.15.tar.gz", "english-0.15.tar.gz-lama",
        'const v="0.15"; get("/asr/english-" + v + ".tar.gz")',
    ],
)  # fmt: skip
def test_something_that_looks_like_the_name_is_not_enough(web, capsys, text):
    root = web.site()
    put(root, MODEL)
    opens(web, MODEL)
    (root / "index.html").write_text(text)
    assert check(capsys)["files"] == ("bad", MODEL)


def test_only_what_the_site_serves_can_name_an_archive(web, capsys, tmp_path):
    d = web.site(LARAVEL, public=True)
    put(d, "public/a.zip", "storage/app/public/unggahan.html")
    opens(web, "a.zip")
    for p in ("resources/js/app.js", "public/catatan.txt", "public/index.php", "public/node_modules/x/a.js", "public/.simpan/a.js", "storage/app/public/unggahan.html"):
        (d / p).parent.mkdir(parents=True, exist_ok=True)
        (d / p).write_text("a.zip")
    (tmp_path / "luar.js").write_text("a.zip")
    (d / "public/luar.js").symlink_to(tmp_path / "luar.js")
    (d / "public/app.js").symlink_to(d / "resources/js/app.js")
    (d / "public/storage").symlink_to(d / "storage/app/public")
    os.mkfifo(d / "public/pipa.js")  # reading one never ends
    assert check(capsys)["files"] == ("bad", "a.zip"), "not through a link that leads out of the served folder: uploads of visitors are there"
    (d / "public/asli.js").write_text("a.zip")
    assert check(capsys)["files"] == ("ok", "")


def test_archives_are_told_when_the_limits_are_reached_first(web, capsys, monkeypatch):
    root = web.site()
    put(root, "z/a.zip", "b.zip")
    opens(web, "z/a.zip", "b.zip")
    (root / "1.js").write_text("b.zip")
    (root / "2.js").write_text("a.zip")
    assert check(capsys)["files"] == ("ok", "")
    monkeypatch.setattr(publiccheck, "MAX_TEXTS", 1)
    assert check(capsys)["files"] == ("bad", "z/a.zip"), "what was read still counts"
    monkeypatch.setattr(publiccheck, "MAX_TEXTS", 9)
    monkeypatch.setattr(publiccheck, "MAX_TEXT", 4)
    assert check(capsys)["files"] == ("bad", "b.zip, z/a.zip")
    monkeypatch.setattr(publiccheck, "MAX_TEXT", 99)
    monkeypatch.setattr(publiccheck, "MAX_READ", 9)
    assert check(capsys)["files"] == ("bad", "z/a.zip")


def test_a_large_script_is_read_quickly(web, capsys):
    """A bundle holds long runs without a space (base64), which are a trap for a careless pattern."""
    root = web.site()
    put(root, "a.zip")
    opens(web, "a.zip")
    (root / "app.js").write_text("A" * 3_000_000 + '"a.zip"' + ".zip.tar" * 50_000)
    start = time.monotonic()
    assert check(capsys)["files"] == ("ok", "") and time.monotonic() - start < 5


def test_at_most_five_names_the_nearest_first(web, capsys):
    root = web.site()
    names = [f"a/{i}.zip" for i in range(9)] + ["z.zip", "y.sql"]
    put(root, *names)
    opens(web, *names)
    assert check(capsys)["files"] == ("bad", "y.sql, z.zip, a/0.zip, a/1.zip, a/2.zip")


def test_a_file_that_nginx_does_not_give_is_no_problem(web, capsys):
    root = web.site()
    put(root, "dump.sql", ".env.lama", "folder ku/a#b.zip")
    assert check(capsys)["files"] == ("ok", "")
    assert ("toko.lab", "/folder%20ku/a%23b.zip") in web.asked
    web.off = True
    assert check(capsys)["files"][0] == "bad", "without an answer the file counts: it is there"


SCRIPTS = ["phpinfo.php", "info.php", "adminer.php", "adminer-5.4.1.php", "alat/Adminer.php"]


@pytest.mark.parametrize("serve,runs", [(LARAVEL, False), (WORDPRESS, True), (STATIC, False)], ids=["laravel", "wordpress", "static"])
def test_scripts_count_only_where_they_would_run_and_are_never_opened(web, capsys, serve, runs):
    root = web.site(serve)
    put(root, *SCRIPTS, "index.php", "myinfo.php")
    got = check(capsys)["files"]
    assert got == (("bad", "adminer-5.4.1.php, adminer.php, info.php, phpinfo.php, alat/Adminer.php") if runs else ("ok", ""))
    assert not [p for _, p in web.asked if p.endswith(".php")], "opening one would run it"


def test_links_are_followed_inside_the_project_only(web, capsys, tmp_path):
    d = web.site(LARAVEL, public=True)
    put(d, "storage/app/public/cadangan.zip", "public/index.php")
    (tmp_path / "luar").mkdir()
    put(tmp_path / "luar", "rahasia.sql")
    (d / "public/storage").symlink_to(d / "storage/app/public")
    (d / "public/luar").symlink_to(tmp_path / "luar")
    (d / "public/lingkar").symlink_to(d / "public")
    opens(web, "storage/cadangan.zip", "luar/rahasia.sql")
    assert check(capsys)["files"] == ("bad", "storage/cadangan.zip")
    (d / "public/lain.sql").symlink_to(tmp_path / "luar/rahasia.sql")
    opens(web, "lain.sql")
    assert check(capsys)["files"] == ("bad", "lain.sql, storage/cadangan.zip"), "nginx would give it to anybody; only its name was looked at"


def test_a_very_large_folder_is_looked_at_in_part_and_that_is_told(web, capsys, monkeypatch):
    root = web.site()
    monkeypatch.setattr(publiccheck, "MAX_ENTRIES", 50)
    put(root, *[f"d{i}/{j}.html" for i in range(5) for j in range(20)])
    assert check(capsys)["files"] == ("ok", "partial")
    put(root, "a.zip")
    opens(web, "a.zip")
    assert check(capsys)["files"] == ("bad", "a.zip")


def test_packages_are_left_out(web, capsys):
    root = web.site()
    names = ["node_modules/x/tes.zip", "vendor/y/z.sql", ".git/a.zip"]
    put(root, *names)
    opens(web, *names)
    assert check(capsys)["files"] == ("ok", "")


def test_the_public_folder_of_a_node_app(web, capsys, monkeypatch, tmp_path):
    d = app(web, monkeypatch, tmp_path, kind="nextjs")
    put(d, "public/dump.sql", "dump2.sql")
    assert check(capsys)["files"] == ("bad", "dump.sql") and not [p for _, p in web.asked if p.endswith(".sql")], "the app itself is not asked"


def test_the_hot_file_of_vite(web, capsys):
    """Every visitor would load the scripts from port 5173 of his own computer, and see an empty page."""
    d = web.site(LARAVEL, public=True)
    assert check(capsys)["hot"] == ("ok", "")
    (d / "public/hot").write_text("http://[::1]:5173")
    assert check(capsys)["hot"] == ("bad", "")
    (d / "public/hot").write_text("panas")
    assert check(capsys)["hot"] == ("ok", ""), "some other file with this name"


# ---------------------------------------------------------------- .env and .git


def test_what_can_be_read_is_told_once(web, capsys):
    root = web.site()
    put(root, ".env")
    web.answers["/.env"] = (200, "application/octet-stream", b"APP_KEY=contoh\n")
    got = check(capsys)
    assert (got["unreadable"], got["files"]) == (("bad", "env"), ("ok", "")) and "contoh" not in str(got)
    web.answers["/.git/HEAD"] = (200, "application/octet-stream", b"ref: refs/heads/main\n")
    assert check(capsys)["unreadable"] == ("bad", "env, git")
    web.off = True
    assert "unreadable" not in check(capsys), "nobody answered, so nothing is known"


@real
def test_all_of_it_with_a_real_nginx(box, capsys, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, "SITES", box.dir / "sites")
    monkeypatch.setattr(core, "APPS_DIR", box.tmp / "www")
    root = box.add("toko", serve=STATIC)
    aman = box.add("aman", serve=HIDDEN + STATIC)
    for r in (root, aman):
        put(r, "cadangan/situs lama.zip", ".env.lama")
        (r / ".env").write_text("APP_KEY=contoh\n")
    box.start()
    waf.set_rule(SimpleNamespace(what="add", kind="path", value="/*.zip", only=False, note="", site=["aman"]))
    got = check(capsys)
    assert (got["unreadable"], got["files"]) == (("bad", "env"), ("bad", ".env.lama, cadangan/situs lama.zip"))
    got = check(capsys, "aman")
    assert (got["unreadable"], got["files"]) == (("ok", ""), ("ok", "")), "hidden files are refused, and the owner closed *.zip"
    assert box.lines() == [], "not a visit"


# ---------------------------------------------------------------- nothing changes


def everything(d):
    return {str(p.relative_to(d)): (p.lstat().st_mtime_ns, p.lstat().st_size) for p in d.rglob("*")}


def test_it_only_reads(web, capsys):
    d = web.site(LARAVEL, public=True)
    put(d, "artisan", ".env", "public/index.php", "public/a.zip")
    before = everything(web.box.tmp)
    time.sleep(0.01)
    check(capsys)
    assert everything(web.box.tmp) == before


def test_a_paused_or_unknown_site(web, capsys):
    web.site()
    f = web.box.dir / "sites/toko.conf"
    f.rename(f.with_name("toko.conf.disabled"))
    for name, text in (("toko", "sedang dijeda"), ("tiada", "tidak ada"), ("../x", "tidak ada")):
        with pytest.raises(SystemExit):
            publiccheck.check(SimpleNamespace(name=name, json=True))
        assert text in capsys.readouterr().err


def test_what_people_read_in_a_terminal(web, capsys):
    web.site()
    capsys.readouterr()
    publiccheck.check(SimpleNamespace(name="toko", json=False))
    out = capsys.readouterr().out
    assert re.search(r"^warn  waf +log$", out, re.M) and len(out.splitlines()) == len(ORDER) - 1  # it has no database
