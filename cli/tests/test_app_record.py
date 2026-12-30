"""What MacPanel knows of an app comes from the definition of its worker, never from .macpanel.json: that file can come along with a repository. And with that
knowledge the Deploy tab, `site remove`, and the check on runtimes work for every kind. The same sandbox as test_site_app.py."""

import json
import time

import appkit
import pytest
from appkit import ask, check, install, make, plist, port
from sitebox import Box
from test_site_app import state

HTTPS = "https://git.contoh.example/"

pytestmark = pytest.mark.macos


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    b.flag("real-workers")
    yield b
    b.stop_workers()


def foreign(box):
    """What a stranger, or another Mac, could have written in the file."""
    return json.dumps(dict(kind="go", port=4321, runtime="23", run=f"/usr/bin/touch {box.tmp}/DIJALANKAN", build=f"/usr/bin/touch {box.tmp}/DIJALANKAN", target="./jahat", start="bin/jahat"))


def steps(box, site):
    return {s["id"]: s for s in json.loads(box.ok("deploy", "info", site))["steps"]}


# ---------------------------------------------------------------- .macpanel.json of somebody else


def test_the_file_of_a_repository_decides_nothing(box):
    files = appkit.KINDS["node"] | {".macpanel.json": foreign(box), "mise.toml": f"[env]\nX = \"{{{{ exec(command='touch {box.tmp}/DIJALANKAN') }}}}\"\n"}
    box.repo("tim/api.git", files)
    assert box.lab("site", "clone", "api", HTTPS + "tim/api.git") == 3
    assert box.out.strip().splitlines()[-1] == "LANJUT: api" and "macpanel site app api --folder api" in box.out, box.out
    got = check(box, "api")
    assert (got["ok"], got["kind"], got["runtime"], got["run"], got["build"]) == (True, "node", "24", "npm start", "npm run build")
    install(box, "api")
    assert plist(box, "api")["LabApp"] == dict(kind="node", runtime="24", build="npm run build", target="", start="npm start", dotenv=True)
    assert port(box, "api") != 4321 and steps(box, "api")["node_build"]["label"] == "npm run build"
    box.ok("deploy", "run", "api", "node_install,node_build,app_restart")
    assert (box.www / "api/.macpanel.json").read_text() == foreign(box), "it is tracked, so changing it would stop the next pull"
    assert box.git(box.www / "api", "status", "--porcelain") == ""
    assert not (box.tmp / "DIJALANKAN").exists()


def test_a_folder_with_the_file_but_without_an_app_is_no_app(box):
    """The code was only copied to wwwroot. Before, that was enough for the Deploy tab, a test copy, and `site remove` to believe it."""
    d = make(box, "toko", "node", **{".macpanel.json": foreign(box)})
    (d / "index.html").write_text("halo")
    box.ok("site", "add", "toko", d)
    assert set(steps(box, "toko")) & {"go_build", "app_restart", "app_migrate"} == set()
    assert "tidak tersedia" in box.bad("deploy", "run", "toko", "go_build")
    box.ok("worker", "add", "toko", "--dir", str(d), "--cmd", "/bin/sleep 60")
    box.ok("site", "remove", "toko")
    assert state(box)[2] == ["com.lab.worker.toko.plist"], "a worker that only has the same name is not the app of this site"
    assert not (box.tmp / "DIJALANKAN").exists()


def test_a_pull_brings_the_file_when_the_repository_gets_one(box):
    work = box.repo("tim/api.git", appkit.KINDS["node"])
    box.lab("site", "clone", "api", HTTPS + "tim/api.git")
    install(box, "api")
    d = box.www / "api"
    assert json.loads((d / ".macpanel.json").read_text())["start"] == "npm start"
    assert box.git(d, "status", "--porcelain") == "", "nothing of MacPanel turns up as a change"
    box.push(work, {".macpanel.json": foreign(box), "baru.txt": "x"})
    box.ok("deploy", "run", "api", "git_pull,node_build,app_restart")
    assert (d / "baru.txt").exists() and (d / ".macpanel.json").read_text() == foreign(box)
    box.push(work, {".macpanel.json": "{}"})
    box.ok("deploy", "run", "api", "git_pull")
    assert steps(box, "api")["node_build"]["label"] == "npm run build" and not (box.tmp / "DIJALANKAN").exists()


# ---------------------------------------------------------------- an app from before 1.13


def before_1_13(box, kind, **note):
    """As `macpanel appinstall` left it: a worker without a record, and the file in the folder."""
    d, p = make(box, "lama", kind, env=""), appkit.free()
    (d / "bin").mkdir(exist_ok=True)
    (d / "bin/app").write_text(f"#!/bin/sh\nexec {appkit.PY} {d}/serve.py\n")
    (d / "bin/app").chmod(0o755)
    (d / ".macpanel.json").write_text(json.dumps(dict(kind=kind, port=p, runtime="24.1.0", run=f"{d}/bin/app") | note))
    box.ok("worker", "add", "lama", "--dir", str(d), "--cmd", f"{d}/bin/app", "--env", f"PORT={p}", "--env", "HOST=127.0.0.1")
    box.ok("site", "add", "lama", p)
    return d


def test_an_older_app_keeps_its_deploy_tab(box):
    d = before_1_13(box, "go")
    got = steps(box, "lama")
    assert got["go_build"]["label"] == "go build -o bin/app ." and "app_restart" in got
    box.ok("deploy", "run", "lama", "go_build,app_restart")
    box.ok("site", "remove", "lama")
    assert state(box)[2] == [] and (d / "main.go").exists()


def test_the_file_of_an_older_app_gives_only_kind_and_version(box):
    evil = f"/usr/bin/touch {box.tmp}/DIJALANKAN"
    before_1_13(box, "go", run=evil, build=evil, start=evil, target="./jahat", port=4321)
    assert steps(box, "lama")["go_build"]["label"] == "go build -o bin/app ."
    box.ok("deploy", "run", "lama", "go_build,app_restart")
    assert not (box.tmp / "DIJALANKAN").exists() and ask(box, "lama")[0] == 200


def test_a_worker_beside_the_file_is_not_enough(box):
    """Its site has to forward to it: that is what `appinstall` made, and what code from somewhere else cannot bring along."""
    d = make(box, "toko", "go", env="", **{".macpanel.json": foreign(box), "index.html": "halo"})
    box.ok("worker", "add", "toko", "--dir", str(d), "--cmd", "/bin/sleep 60", "--env", f"PORT={appkit.free()}", "--env", "HOST=127.0.0.1")
    box.ok("site", "add", "toko", d)
    assert "go_build" not in steps(box, "toko") and "app_restart" not in steps(box, "toko")


@pytest.mark.parametrize("broken", ["{", "[]", '{"kind": "go"}', '{"kind": "ruby", "runtime": "24"}', '{"kind": "go", "runtime": "24;id"}'])
def test_a_damaged_file_is_no_app(box, broken):
    d = before_1_13(box, "go")
    (d / ".macpanel.json").write_text(broken)
    assert "tidak punya root" in box.bad("deploy", "info", "lama")


# ---------------------------------------------------------------- the Deploy tab


@pytest.mark.parametrize(
    ("kind", "own", "extra"),
    [
        ("go", {"go_build": "go build -o bin/app .", "app_restart": "Mulai ulang aplikasi (worker)"}, {}),
        ("python", {"pip_install": "pip install -r requirements.txt", "app_migrate": "alembic upgrade head"}, {"alembic.ini": "[alembic]\n"}),
        ("node", {"node_install": "npm install (sesuai lockfile)", "node_build": "npm run build"}, {}),
        ("nextjs", {"node_install": "pnpm install (sesuai lockfile)", "node_build": "pnpm run build"}, {}),
    ],
)
def test_every_kind_has_its_steps_and_a_deploy_brings_new_code(box, kind, own, extra):
    work = box.repo("tim/api.git", appkit.KINDS[kind] | extra)
    assert box.lab("site", "clone", "api", HTTPS + "tim/api.git") == 3, box.out
    install(box, "api")
    got = steps(box, "api")
    assert own.items() <= {k: s["label"] for k, s in got.items()}.items()
    assert all(s["on"] for k, s in got.items() if k != "app_migrate") and not got.get("app_migrate", {}).get("on")
    main = "app.py" if kind == "python" else "serve.py"
    box.push(work, {main: appkit.SERVE.replace("dict(os.environ)", 'dict(os.environ, VERSI="dua")') + "# __main__\n"})
    box.ok("deploy", "run", "api", ",".join(k for k, s in got.items() if s["on"]))
    assert ask(box, "api")[1]["VERSI"] == "dua"


def test_a_deploy_uses_the_record(box):
    """The folder that `go build` compiles, and the version of the runtime, are those that were chosen at the installation."""
    make(box, "toko", "go", **{"cmd/api/main.go": "package main\n", "cmd/api/serve.py": appkit.SERVE})
    install(box, "toko", target="./cmd/api", runtime="23")
    box.calls(clear=True)
    box.ok("deploy", "run", "toko", "go_build")
    assert "mise exec go@23 -- go build -o bin/app ./cmd/api" in box.calls()


def test_a_build_gets_the_values_of_env_but_the_packages_do_not(box):
    """NODE_ENV=production in .env would leave out the tools that the build needs."""
    make(box, "toko", "node", env="NODE_ENV=production\nGREETING=halo\n")
    install(box, "toko")
    got = {x[0][1]: x[1] for x in map(json.loads, (box.stub / "tools").read_text().splitlines())}
    assert "GREETING" not in got["ci"] and "NODE_ENV" not in got["ci"] and got["run"]["GREETING"] == "halo"
    box.ok("deploy", "run", "toko", "node_install,node_build")
    again = [json.loads(x) for x in (box.stub / "tools").read_text().splitlines()][-2:]
    assert [x[0][1] for x in again] == ["ci", "run"] and "NODE_ENV" not in again[0][1] and again[1][1]["NODE_ENV"] == "production"
    assert all(e["MISE_IGNORED_CONFIG_PATHS"] == str(box.www / "toko") for e in got.values()), "mise carries out commands in a mise.toml of the project"


def test_migrations_copy_the_database_first(box):
    env = "DB_HOST=\nDB_PORT=\nDB_NAME=\nDB_USER=\nDB_PASSWORD=\n"
    make(box, "toko", "node", env=env, **{"package.json": appkit.NODE.replace('"build"', '"db:migrate": "echo pindah", "build"')})
    install(box, "toko", db="mariadb")
    assert steps(box, "toko")["app_migrate"] == dict(id="app_migrate", label="npm run db:migrate", on=False)
    cred = box.home / ".config/macminiops/projects/toko.mariadb.env"  # `db create` leaves it; the stand-in for the databases does not
    cred.parent.mkdir(parents=True, exist_ok=True)
    cred.write_text("")
    out = box.ok("deploy", "run", "toko", "app_migrate")
    assert out.index("database toko disalin sebelum migrasi") < out.index("== app_migrate ==") < out.index("pindah")


@pytest.mark.parametrize("script", ["prisma migrate dev", "sequelize db:migrate:reset", "knex migrate:rollback --all && fresh"])
def test_a_script_that_empties_tables_is_not_offered(box, script):
    make(box, "toko", "node", **{"package.json": appkit.NODE.replace('"build"', f'"db:migrate": "{script}", "build"')})
    install(box, "toko")
    assert "app_migrate" not in steps(box, "toko")


# ---------------------------------------------------------------- others that ask


def test_an_edit_on_the_worker_page_keeps_the_app(box):
    make(box, "toko", "node", env="GREETING=halo\n")
    install(box, "toko")
    before, p = plist(box, "toko")["LabApp"], port(box, "toko")
    box.ok("worker", "edit", "toko", "--env", f"PORT={p}", "--env", "HOST=127.0.0.1", "--env", "TAMBAHAN=1")
    box.wait_call("launchctl bootstrap")
    assert plist(box, "toko")["LabApp"] == before and {"node_build", "app_restart"} <= set(steps(box, "toko"))
    for _ in range(50):
        try:
            env = ask(box, "toko")[1]
            break
        except OSError:
            time.sleep(0.1)
    assert (env["GREETING"], env["TAMBAHAN"]) == ("halo", "1"), "its .env is still loaded"


def test_a_runtime_that_an_app_uses_is_named(box):
    make(box, "tim/api", "node")
    install(box, "toko", "tim/api", runtime="23")
    assert "masih dipakai proyek: toko" in box.bad("runtime", "remove", "node", "23.0.0")
    assert not [c for c in box.calls() if c.startswith("mise uninstall")]


# ---------------------------------------------------------------- restore


def test_a_restore_builds_with_the_record_of_the_worker(tmp_path, monkeypatch):
    """The worker itself comes back later, so the step gets the record from the backup, with the folder where the site is now."""
    from types import SimpleNamespace

    from labcli import deploy, launchd, projects, restoreplan, restorerun

    d = tmp_path / "toko"
    d.mkdir()
    (d / "go.mod").write_text("module x\n")
    loader = ["/usr/bin/python3", "-I", "/lama/.config/macminiops/" + launchd.LOADER, "/lama/toko/.env"]
    task = {"ProgramArguments": ["/bin/bash", "/lama/.config/macminiops/" + launchd.RUNNER, "worker.toko", "/lama/log", *loader, "/lama/toko/bin/app"], "WorkingDirectory": "/lama/toko"}
    task |= {
        "EnvironmentVariables": {"PORT": "3101", "HOST": "127.0.0.1"},
        "LabApp": dict(kind="go", runtime="1.27", build="go build -o bin/app ./cmd/api", target="./cmd/api", start="bin/app", dotenv=True),
    }
    assert launchd.plain(task)["ProgramArguments"] == ["/lama/toko/bin/app"], "restoreplan.py keeps the command as it was asked for"
    assert "LabApp" in restorerun.PLIST_KEYS, "otherwise the worker comes back as one that is no app"
    ran = []
    monkeypatch.setattr(restorerun, "run_limited", lambda cmd, **kw: ran.append((cmd, kw["cwd"])) or 0)
    me = SimpleNamespace(dir=lambda s: d, raw={"tasks": {"com.lab.worker.toko": launchd.plain(task)}}, paths=SimpleNamespace(deep=lambda v: v))
    me.app = lambda s, step: restorerun.Restore.app(me, s, step)
    restorerun.Restore.deploy_step(me, dict(name="toko", php=None), "go_build")
    assert ran == [(projects.mise_x("go", "1.27", "go", "build", "-o", "bin/app", "./cmd/api"), str(d))]

    me.raw["tasks"] = {}  # a backup from before 1.13
    monkeypatch.setattr(projects, "runtime_version", lambda kind, want: "1.27.5")
    restorerun.Restore.deploy_step(me, dict(name="toko", php=None), "go_build")
    assert ran[1][0][-1] == "." and deploy.run_step("go_build", d, None) is False, "without a record there is nothing to build"

    folder = lambda kind, *marks: {"marks": [".macpanel.json", *marks], "texts": {".macpanel.json": json.dumps({"kind": kind})}}
    assert "go" in restoreplan.package_plan(folder("go", "go.mod"), "") and "go" not in restoreplan.package_plan(folder("go"), "")
