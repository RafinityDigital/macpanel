"""Taking a deploy back: real git repositories and real copies; the steps, the database server and the site itself are stand-ins."""

import json
import shutil
import sqlite3
import subprocess
from types import SimpleNamespace

import pytest
from labcli import deploy, deployhist, deployrun, laravelsetup

A = SimpleNamespace


@pytest.fixture
def app(tmp_path, monkeypatch):
    """A site "toko" cloned from a bare repository. app.build decides what the build step does; app.code is what the site answers."""
    g = lambda cwd, *x: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *x], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
    up, d = tmp_path / "up", tmp_path / "toko"
    up.mkdir()
    g(up, "init", "-q", "-b", "main")
    (up / ".gitignore").write_text("node_modules\npublic/build\n.env\n*.sqlite\n")
    x = A(d=d, up=up, g=g, code=200, codes=[], ran=[], build=None, migrate=None)

    def push(text):
        (up / "index.txt").write_text(text)
        g(up, "add", "-A")
        g(up, "commit", "-q", "-m", text)

    x.push = push
    push("satu")
    g(tmp_path, "clone", "-q", str(up), str(d))
    (d / "public/build").mkdir(parents=True)
    (d / "public/build/app.js").write_text("satu")
    monkeypatch.setattr(deploy, "project", lambda n: (d, None))
    monkeypatch.setattr(deploy, "available", lambda *_: [(s, s) for s in ("git_pull", "node_install", "node_build", "artisan_migrate", "app_restart")])
    monkeypatch.setattr(deployrun, "answers", lambda n: x.codes.pop(0) if x.codes else x.code)
    monkeypatch.setattr(deployrun, "PAUSE", 0)
    monkeypatch.setattr(laravelsetup, "migrations", lambda *_: "todo")

    def step(s, folder, v, run=None):
        x.ran.append(s)
        if s == "git_pull":
            g(d, "pull", "-q", "--ff-only")
        elif s == "node_build":
            (d / "public/build/app.js").write_text((d / "index.txt").read_text())
            (d / "dist").mkdir(exist_ok=True)
            return x.build() if x.build else True
        elif s == "artisan_migrate" and x.migrate:
            return x.migrate()
        return True

    monkeypatch.setattr(deploy, "run_step", step)
    x.run = lambda steps="git_pull,node_build": deployrun.deploy_cmd(A(act="run", site="toko", steps=steps))
    x.rows = lambda: deployrun.settled(deployhist.load("toko", d))
    x.state = lambda: ((d / "index.txt").read_text(), (d / "public/build/app.js").read_text(), (d / "dist").exists())
    x.back = lambda i: deployrun.deploy_cmd(A(act="rollback", site="toko", id=i))
    return x


def fail(app, f):
    with pytest.raises(SystemExit):
        f()


def test_a_failed_build_puts_code_and_build_back(app):
    app.push("dua")
    app.build = lambda: False
    fail(app, lambda: app.run("git_pull,node_build,app_restart"))
    assert app.state() == ("satu", "satu", False) and app.ran[-1] == "app_restart", "the old code is started again"
    assert [r["status"] for r in app.rows()] == ["undone"] and not any(p.is_dir() for p in (deployhist.DIR / "toko").iterdir())
    app.build = None
    app.run()
    assert app.state() == ("dua", "dua", True)


def test_a_site_that_stops_answering_counts_as_failed(app, capsys):
    app.push("dua")
    app.codes = [200] + [502] * deployrun.TRIES
    fail(app, app.run)
    assert app.state()[0] == "satu" and "HTTP 502" in capsys.readouterr().out
    app.codes = [200, 0, 0, 200]
    app.run()
    assert app.state()[0] == "dua", "slow to start is not broken"
    app.push("tiga")
    app.codes = [500, 500]
    app.run()
    assert app.state()[0] == "tiga", "it was broken before this deploy"


def test_taken_back_is_only_said_to_be_fine_once_the_site_answers_again(app, capsys):
    app.push("dua")
    app.build = lambda: False
    app.codes = [200, 502, 502, 200]
    fail(app, app.run)
    out = capsys.readouterr().out
    assert not app.codes, "the app that was started again gets the time to come up"
    assert "sudah kembali" in out and "PERINGATAN" not in out
    app.codes = [200] + [502] * deployrun.TRIES
    fail(app, app.run)
    out = capsys.readouterr().out
    assert "PERINGATAN: situs masih menjawab HTTP 502" in out and app.rows()[-1]["status"] == "undone"
    app.codes = [502, 502]
    fail(app, app.run)
    assert app.codes == [502] and "PERINGATAN" not in capsys.readouterr().out, "it was broken before this deploy"


def test_local_changes_survive_and_a_clash_changes_nothing(app, capsys):
    (app.d / "catatan.txt").write_text("milik saya")
    app.push("dua")
    app.build = lambda: False
    fail(app, app.run)
    assert app.state()[0] == "satu" and (app.d / "catatan.txt").read_text() == "milik saya"

    def clash():
        (app.d / "index.txt").write_text("diubah saat deploy")
        return False

    app.build = clash
    fail(app, app.run)
    assert app.state()[0] == "diubah saat deploy" and app.rows()[-1]["status"] == "stuck" and "TIDAK dikembalikan" in capsys.readouterr().out


def test_back_over_several_deploys_and_forward_again(app):
    for t in ("dua", "tiga", "empat"):
        app.push(t)
        app.run()
    ids = [r["id"] for r in app.rows()]
    app.back(ids[1])
    assert app.state() == ("dua", "dua", True)
    app.back(ids[0])
    assert app.state() == ("satu", "satu", False)
    app.back(app.rows()[-1]["id"])
    assert app.state() == ("dua", "dua", True), "a rollback can be taken back as well"
    app.run()
    assert app.state() == ("empat", "empat", True)


def test_only_what_can_be_taken_back_is_offered(app, capsys):
    for t in ("dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan"):
        app.push(t)
        app.run()
    capsys.readouterr()
    look = lambda: (deployrun.deploy_cmd(A(act="history", site="toko", json=True)), json.loads(capsys.readouterr().out)["runs"])[1]
    rows = look()
    assert [r["can"] for r in rows] == [True] * 5 + [False] * 2 and rows[0]["after_title"].endswith("delapan")
    app.back(rows[4]["id"])
    assert app.state()[0] == "tiga", "the oldest one offered still has its copies while it is being used"
    app.g(app.d, "commit", "-q", "--allow-empty", "-m", "di luar panel")
    capsys.readouterr()
    assert not any(r["can"] for r in look())
    fail(app, lambda: app.back(app.rows()[-1]["id"]))
    fail(app, lambda: app.back("../../x"))


def test_a_killed_deploy_can_still_be_taken_back(app):
    app.push("dua")
    r = deployrun.Run("toko", app.d, None, ["git_pull", "node_build"])
    r.save(deployrun.TOUCHES["node_build"])
    deploy.run_step("git_pull", app.d, None)
    deploy.run_step("node_build", app.d, None)
    app.back(r.e["id"])
    assert app.state() == ("satu", "satu", False)


def test_a_disk_that_cannot_clone_runs_the_step_again(app, monkeypatch):
    monkeypatch.setattr(deployhist, "clone", lambda *_: False)
    app.push("dua")
    app.build = lambda: app.ran.count("node_build") > 1
    fail(app, app.run)
    assert app.state()[:2] == ("satu", "satu") and app.ran == ["git_pull", "node_build", "node_build"]


def test_the_database_is_copied_first_and_comes_back_only_when_asked(app, capsys):
    f = app.d / "db.sqlite"

    def con(q):
        c = sqlite3.connect(f)
        rows = c.execute(q).fetchall()
        c.commit()
        c.close()
        return rows

    con("CREATE TABLE a(x)")
    (app.d / ".env").write_text("DB_CONNECTION=sqlite\nDB_DATABASE=db.sqlite\n")

    def migrate():
        con("DROP TABLE a")
        con("CREATE TABLE b(x)")
        return False

    app.migrate = migrate
    app.push("dua")
    fail(app, lambda: app.run("git_pull,artisan_migrate"))
    names = lambda: [r[0] for r in con("SELECT name FROM sqlite_master")]
    assert app.state()[0] == "satu" and names() == ["b"] and "Database tidak ikut" in capsys.readouterr().out
    deployrun.deploy_cmd(A(act="restore-db", site="toko", id=app.rows()[-1]["id"]))
    assert names() == ["a"] and len(list(app.d.glob("db.sqlite.bak.*"))) == 1


def test_no_copy_no_migration(app, monkeypatch, capsys):
    (app.d / ".env").write_text("DB_CONNECTION=mysql\nDB_DATABASE=toko\n")
    monkeypatch.setattr(deployrun, "PROJ", app.d.parent)
    (app.d.parent / "toko.mariadb.env").write_text("")
    monkeypatch.setattr(deployrun.db, "dump", lambda *_: (_ for _ in ()).throw(SystemExit(1)))
    fail(app, lambda: app.run("artisan_migrate"))
    assert "artisan_migrate" not in app.ran
    monkeypatch.setattr(laravelsetup, "migrations", lambda *_: "done")
    app.run("artisan_migrate")
    assert app.ran[-1] == "artisan_migrate"
    monkeypatch.setattr(laravelsetup, "migrations", lambda *_: "todo")
    (app.d.parent / "toko.mariadb.env").unlink()
    app.run("artisan_migrate")
    assert "TIDAK disalin" in capsys.readouterr().out, "a database that was made without the panel must not stop a deploy"


def test_another_project_under_the_same_name_has_no_history(app, tmp_path):
    app.push("dua")
    app.run()
    assert deployhist.load("toko", tmp_path / "lain") == []
    deployhist.forget("toko")
    assert app.rows() == [] and not (deployhist.DIR / "toko").exists()
    deployhist.forget("../x")


@pytest.mark.macos
def test_a_copy_is_a_clone(tmp_path):
    src = tmp_path / "src"
    (src / "a").mkdir(parents=True)
    (src / "a/f").write_bytes(b"x" * (64 << 20))
    (src / "l").symlink_to("a/f")
    free = shutil.disk_usage(tmp_path).free
    assert deployhist.clone(src, tmp_path / "dst") and (tmp_path / "dst/l").is_symlink() and (tmp_path / "dst/a/f").stat().st_size == 64 << 20
    assert free - shutil.disk_usage(tmp_path).free < 40 << 20
