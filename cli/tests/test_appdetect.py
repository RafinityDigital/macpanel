"""`macpanel site app-check`: what it makes of a folder. Only files are read; mise is a stand-in with the real form of its answers."""

import json
import subprocess

import pytest
from labcli import appdetect, detect, previewrec, projects, siteroots

HAVE = {"node": ["22.23.5", "24.22.3", "26.15.1"], "go": ["1.27.5"], "python": ["3.13.18", "3.14.11"]}
NOW = {"node": "24.22.3", "go": "1.27.5", "python": "3.13.18"}


@pytest.fixture
def www(tmp_path, monkeypatch):

    def mise(*a):
        out = json.dumps([{"version": v, "installed": True} for v in HAVE[a[-1]]]) if a[0] == "ls" else NOW.get(a[-1], "") if a[0] == "current" else "/x"
        return subprocess.CompletedProcess(a, 0, out + "\n", "")

    d = tmp_path.resolve() / "wwwroot"
    d.mkdir()
    fake = tmp_path / "mise"
    fake.touch()
    for mod in (appdetect, projects, previewrec):
        monkeypatch.setattr(mod, "APPS_DIR", d, raising=False)
    monkeypatch.setattr(appdetect, "MISE", str(fake))
    monkeypatch.setattr(projects, "mise", mise)
    monkeypatch.setattr(projects, "apps", list)
    monkeypatch.setattr(siteroots, "every", list)
    monkeypatch.setattr(siteroots, "names", list)
    monkeypatch.setattr(previewrec, "owner", lambda d: "")
    return d


def look(www, files, folder="toko", kind=""):
    for f, text in files.items():
        p = www / folder / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text if isinstance(text, str) else json.dumps(text))
    return appdetect.look(folder, kind)


def node(deps=(), dev=(), **more):
    return {"package.json": {"dependencies": dict.fromkeys(deps, "1"), "devDependencies": dict.fromkeys(dev, "1")} | more, "package-lock.json": "{}"}


START = {"start": "node server.js"}
FASTAPI = "from fastapi import FastAPI\n\napp = FastAPI()\n"
FLASK = "from flask import Flask\n\n\ndef create_app():\n    return Flask(__name__)\n"
MANAGE = "import os\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'inti.settings.local')\n"
MAIN = "package main\n\nfunc main() {\n"


@pytest.mark.parametrize(
    ("files", "kind", "framework", "build", "run"),
    [
        (node(["express"], scripts=START), "node", "express", "", "npm start"),
        (node(["express"], main="src/index.js") | {"src/index.js": "x"}, "node", "express", "", "node src/index.js"),
        (node(["@nestjs/core", "express"], scripts={"build": "nest build", "start": "nest start", "start:prod": "node dist/main"}), "node", "nest", "npm run build", "npm run start:prod"),
        (node(["nuxt"], scripts={"build": "nuxt build", "start": "nuxt start"}), "node", "nuxt", "npm run build", "node .output/server/index.mjs"),
        (node(scripts={"start": "node x.js"}), "node", "", "", "npm start"),
        (node(["next"], scripts={"build": "next build", "start": "next start"}), "nextjs", "next", "npm run build", "npm start -- -H 127.0.0.1 -p {port}"),
        (node(["next"], scripts={"build": "next build", "start": "next start -p 3000"}), "nextjs", "next", "npm run build", "next start -H 127.0.0.1 -p {port}"),
        (node(["next"], scripts={"build": "next build", "start": "node server.js"}), "nextjs", "next", "npm run build", "npm start"),
        ({"go.mod": "module contoh/api\n\ngo 1.22\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.10.0\n)\n", "main.go": MAIN}, "go", "gin", "go build -o bin/app .", "bin/app"),
        ({"requirements.txt": "fastapi\nuvicorn[standard]>=0.30\n", "app/main.py": FASTAPI}, "python", "fastapi", "", "uvicorn app.main:app --host 127.0.0.1 --port {port}"),
        (
            {"pyproject.toml": '[project]\ndependencies = [\n  "fastapi[standard]>=0.115",  # web\n]\n', "src/toko/main.py": FASTAPI},
            "python",
            "fastapi",
            "",
            "uvicorn toko.main:app --app-dir src --host 127.0.0.1 --port {port}",
        ),
        ({"requirements.txt": "Flask==3.0\ngunicorn\n", "toko/__init__.py": FLASK}, "python", "flask", "", "gunicorn 'toko:create_app()' --bind 127.0.0.1:{port}"),
        ({"requirements.txt": "flask\n", "app.py": "from flask import Flask\napp = Flask(__name__)\n"}, "python", "flask", "", "flask --app app run --host 127.0.0.1 --port {port}"),
        ({"requirements.txt": "Django>=5\ngunicorn\n", "manage.py": MANAGE, "inti/wsgi.py": ""}, "python", "django", "", "gunicorn inti.wsgi:application --bind 127.0.0.1:{port}"),
        ({"requirements.txt": "Django>=5\n", "manage.py": MANAGE, "inti/wsgi.py": ""}, "python", "django", "", "python manage.py runserver --noreload 127.0.0.1:{port}"),
        ({"requirements.txt": "", "server.py": "if __name__ == '__main__': pass\n"}, "python", "", "", "python server.py"),
    ],
)
def test_kind_and_commands(www, files, kind, framework, build, run):
    got = look(www, files)
    assert (got["ok"], got["why"], got["kind"], got["framework"], got["build"], got["run"]) == (True, "", kind, framework, build, run), got["text"]
    projects.split_command(got["run"])  # what is proposed is accepted
    projects.split_command(got["build"])


def test_the_answer_has_the_form_of_the_contract(www):
    files = node(["express", "mysql2"], scripts=START | {"build": "tsc"}) | {
        ".env.example": "SESSION_SECRET=\nDB_HOST=localhost\nDB_DATABASE=toko\nPORT=3000\n",
        "server.js": "app.listen(process.env.PORT)",
    }
    assert look(www, files) == {
        "ok": True, "why": "", "text": "", "kind": "node", "framework": "express", "runtime": "24", "versions": HAVE["node"], "build": "npm run build", "run": "npm start", "targets": [], "lock": "npm",
        "env": {"exists": False, "example": ".env.example", "missing": [], "keys": [
            {"key": "SESSION_SECRET", "value": "", "secret": True, "make": True},
            {"key": "DB_HOST", "value": "localhost", "secret": False, "make": False},
            {"key": "DB_DATABASE", "value": "toko", "secret": False, "make": False}]},
        "db": {"suggest": "mariadb", "keys": ["DB_HOST", "DB_DATABASE"]}, "warn": ["binds_all"],
    }  # fmt: skip


@pytest.mark.parametrize(
    ("files", "why"),
    [
        ({"index.html": "x"}, "not_app"),
        ({"README.md": "x"}, "not_app"),
        ({"go.mod": "module contoh/pustaka\n", "a.go": "package pustaka\n"}, "not_app"),
        ({"Gemfile": "x"}, "unsupported"),
        ({"Cargo.toml": "x"}, "unsupported"),
        (node(["express"]), "no_start"),
        ({"requirements.txt": "fastapi\n", "main.py": FASTAPI}, "no_start"),
        (node(["express"], scripts=START, engines={"node": ">=30"}), "no_runtime"),
        ({"go.mod": "module x\n\ngo 1.99\n", "main.go": MAIN}, "no_runtime"),
        ({"requirements.txt": "flask", "app.py": "x", ".python-version": "3.9\n"}, "no_runtime"),
        ({"package.json": {"dependencies": {"express": "1"}, "scripts": START}, "yarn.lock": ""}, "pm"),
        ({"package.json": {"dependencies": {"express": "1"}, "scripts": START}, "bun.lockb": ""}, "pm"),
    ],
)
def test_reasons(www, files, why):
    got = look(www, files)
    assert got["why"] == why and got["text"] and got["ok"] == (why == "no_start")


def test_the_text_names_the_missing_version(www):
    assert "Node.js >=30" in look(www, node(["express"], scripts=START, engines={"node": ">=30"}))["text"]


@pytest.mark.parametrize(
    ("files", "want"),
    [
        (node(["express"], scripts=START), "24"),
        (node(["express"], scripts=START, engines={"node": ">=26"}), "26"),
        (node(["express"], scripts=START, engines={"node": "22.4.0"}), "22"),
        (node(["express"], scripts=START) | {".nvmrc": "v22.1.0\n"}, "22"),
        (node(["express"], scripts=START) | {".nvmrc": "lts/jod\n"}, "22"),
        (node(["express"], scripts=START) | {".node-version": "26\n"}, "26"),
        ({"requirements.txt": "flask", "app.py": "__main__", ".python-version": "3.14.2\n"}, "3.14"),
        ({"requirements.txt": "flask", "app.py": "__main__", "runtime.txt": "python-3.14.0\n"}, "3.14"),
        ({"pyproject.toml": '[project]\nrequires-python = ">=3.14"\ndependencies = ["flask"]\n', "app.py": "__main__"}, "3.14"),
        ({"pyproject.toml": '[project]\nrequires-python = "~=3.10"\ndependencies = ["flask"]\n', "app.py": "__main__"}, "3.13"),
        ({"go.mod": "module x\n\ngo 1.22.3\n", "main.go": MAIN}, "1.27"),
    ],
)
def test_the_version_that_the_project_asks_for(www, files, want):
    assert look(www, files)["runtime"] == want


def test_the_main_package_that_serves_comes_first(www):
    got = look(
        www,
        {
            "go.mod": "module contoh/toko\n",
            "cmd/alat/main.go": MAIN,
            "cmd/api/main.go": MAIN + "http.ListenAndServe(addr, nil)\n",
            "examples/x/main.go": MAIN,
            "cmd/buat/gen.go": "//go:build ignore\n\n" + MAIN,
        },
    )
    assert got["targets"] == ["./cmd/api", "./cmd/alat"] and got["build"] == "go build -o bin/app ./cmd/api"


@pytest.mark.parametrize(
    ("files", "wide"),
    [
        (node(["express"], scripts=START) | {"server.js": "app.listen(PORT)"}, True),
        (node(["express"], scripts=START) | {"server.js": "app.listen(process.env.PORT || 3000, () => {})"}, True),
        (node(["express"], scripts=START) | {"server.js": "app.listen(port, '0.0.0.0')"}, True),
        (node(["express"], scripts=START) | {"server.js": "app.listen(port, process.env.HOST, () => {})"}, False),
        (node(["express"], scripts=START) | {"server.js": "app.listen(port, '127.0.0.1')"}, False),
        (node(["fastify"], scripts=START) | {"server.js": "app.listen({ port, host: process.env.HOST })"}, False),
        ({"go.mod": "module x\n", "main.go": MAIN + 'http.ListenAndServe(":8080", nil)'}, True),
        ({"go.mod": "module x\n", "main.go": MAIN + "r.Run()"}, True),
        ({"go.mod": "module x\n", "main.go": MAIN + 'http.ListenAndServe(host+":"+port, nil)'}, False),
        ({"requirements.txt": "flask", "app.py": "if __name__ == '__main__': app.run(host='0.0.0.0')"}, True),
    ],
)
def test_an_app_that_listens_everywhere_is_noted(www, files, wide):
    assert ("binds_all" in look(www, files)["warn"]) == wide


def test_no_lockfile_and_a_server_for_development_are_noted(www):
    files = node(["express"], scripts={"start": "nodemon x.js"})
    del files["package-lock.json"]
    assert look(www, files)["warn"] == ["dev_server", "no_lock"]
    assert look(www, {"requirements.txt": "django", "manage.py": MANAGE}, "lain")["warn"] == ["dev_server"]


# ---------------------------------------------------------------- .env


def test_only_names_of_an_existing_env_are_told(www):
    got = look(www, node(["express"], scripts=START) | {".env.example": "A=1\nB=contoh\nAPI_KEY=\n", ".env": "A=" + "ab" * 6 + "\nRAHASIA=" + "cd" * 6 + "\n"})
    assert got["env"]["exists"] and got["env"]["missing"] == ["B", "API_KEY"]
    assert "ab" * 6 not in json.dumps(got) and "cd" * 6 not in json.dumps(got) and "RAHASIA" not in json.dumps(got)


@pytest.mark.parametrize(
    ("name", "secret", "make"),
    [
        ("SESSION_SECRET", True, True),
        ("SECRET_KEY", True, True),
        ("DJANGO_SECRET_KEY", True, True),
        ("COOKIE_SECRET", True, True),
        ("BETTER_AUTH_SECRET", True, True),
        ("STRIPE_SECRET", True, False),
        ("API_TOKEN", True, False),
        ("DB_PASSWORD", True, False),
        ("APP_NAME", False, False),
        ("TOKEN_TTL", False, False),
    ],
)
def test_secret_and_make(www, name, secret, make):
    got = look(www, node(["express"], scripts=START) | {".env.example": f"{name}=\n"})
    assert got["env"]["keys"] == [{"key": name, "value": "", "secret": secret, "make": make}]


@pytest.mark.parametrize(
    ("example", "deps", "suggest", "keys"),
    [
        ("DATABASE_URL=postgresql://u:p@localhost:5432/x\n", [], "pgsql", ["DATABASE_URL"]),
        ("DATABASE_URL=\n", ["pg"], "pgsql", ["DATABASE_URL"]),
        ("DATABASE_URL=mysql://root@localhost/x\nDIRECT_URL=mysql://root@localhost/x\n", [], "mariadb", ["DATABASE_URL", "DIRECT_URL"]),
        ("DB_CONNECTION=sqlite\nDB_DATABASE=x.db\n", ["mysql2"], "", ["DB_CONNECTION", "DB_DATABASE"]),
        ("PGHOST=\nPGDATABASE=\n", [], "pgsql", ["PGHOST", "PGDATABASE"]),
        ("REDIS_URL=redis://localhost\n", [], "", []),
        ("", ["mysql2"], "mariadb", []),
    ],
)
def test_the_database_that_is_proposed(www, example, deps, suggest, keys):
    got = look(www, node(["express", *deps], scripts=START) | {".env.example": example})
    assert got["db"] == {"suggest": suggest, "keys": keys}


# ---------------------------------------------------------------- somebody else's repository


def test_a_macpanel_json_from_the_repository_changes_nothing(www):
    files = node(["express"], scripts=START)
    clean = look(www, files)
    assert look(www, files | {".macpanel.json": {"kind": "go", "port": 1, "runtime": "1", "run": "x", "build": "y"}}) == clean
    assert detect.detect(www / "toko")["kind"] == "app"
    (www / "situs").mkdir()
    (www / "situs/index.html").write_text("x")
    (www / "situs/.macpanel.json").write_text('{"kind": "go"}')
    assert detect.detect(www / "situs")["mode"] == "statis"


def test_mise_is_asked_from_outside_the_project_and_starts_nothing(www, monkeypatch):
    seen = []
    monkeypatch.undo()
    monkeypatch.setattr(projects, "sh", lambda cmd, **kw: seen.append((cmd[1], kw)) or subprocess.CompletedProcess(cmd, 0, "[]", ""))
    projects.mise("ls", "--installed", "--json", "node")
    assert seen == [("ls", {"cwd": "/"})], "mise carries out commands in a mise.toml of the folder that it is started in"


@pytest.mark.parametrize("name", ["package.json", ".env", ".env.example", "node_modules", ".macpanel.json"])
def test_a_link_to_the_outside_is_refused(www, tmp_path, name):
    (tmp_path / "luar").write_text('{"scripts": {"start": "x"}}')
    files = {k: v for k, v in (node(["express"], scripts=START)).items() if k != name}
    look(www, files)
    (www / "toko" / name).symlink_to(tmp_path / "luar")
    got = appdetect.look("toko")
    assert got["why"] == "outside" and name in got["text"] and not got["ok"]


@pytest.mark.parametrize("folder", ["", "/etc", "../x", "toko/../..", "tidak-ada", "."])
def test_a_folder_that_is_not_in_wwwroot(www, folder):
    assert appdetect.look(folder)["why"] == "not_app"


def test_a_folder_that_is_a_link_to_the_outside(www, tmp_path):
    (tmp_path / "luar").mkdir()
    (www / "toko").symlink_to(tmp_path / "luar")
    assert appdetect.look("toko")["why"] == "outside"


@pytest.mark.parametrize("text", ["{", "[]", '"x"', '{"scripts": []}', '{"dependencies": 5, "scripts": {"start": 5}}', "[" * 100000, "\xff\xfe"])
def test_a_damaged_package_json_is_no_crash(www, text):
    assert look(www, {"package.json": text, "Gemfile": ""})["why"] in ("not_app", "unsupported")


def test_huge_and_endless_files_are_not_read(www):
    d = www / "toko"
    d.mkdir()
    (d / "package.json").write_text('{"scripts": {"start": "x"}, "x": "' + "x" * (2 << 20) + '"}')
    assert appdetect.look("toko")["why"] == "not_app"
    (d / "package.json").unlink()
    (d / "requirements.txt").symlink_to("/dev/zero")
    assert appdetect.look("toko")["why"] == "outside"


def test_another_kind_can_be_chosen(www):
    files = {"requirements.txt": "django\n", "manage.py": MANAGE, **node(scripts=START)}
    assert look(www, files)["kind"] == "python"
    assert (got := look(www, files, kind="node"))["kind"] == "node" and got["run"] == "npm start"
    assert look(www, files, kind="go")["why"] == "not_app"
