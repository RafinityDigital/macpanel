"""Go/Python/Next.js projects and the validator for database users: pure logic that does not touch the machine."""

import io
import sys
from types import SimpleNamespace

import pytest
from labcli import dbusers, projects


def test_free_port_skips_ports_used_by_sites(tmp_path, monkeypatch):
    (tmp_path / "a.conf").write_text("location / { proxy_pass http://127.0.0.1:3100; }")
    (tmp_path / "b.conf.disabled").write_text("proxy_pass http://127.0.0.1:3101;")
    monkeypatch.setattr(projects, "SITES", tmp_path)
    busy = {3103}  # not the real ports of this Mac: other tests start apps on them at the same time

    class Port:
        def bind(self, address):
            if address[1] in busy:
                raise OSError("in use")

        def close(self):
            pass

    monkeypatch.setattr(projects.socket, "socket", Port)
    monkeypatch.setattr(projects, "LOCKS", tmp_path / "ports")
    monkeypatch.setattr(projects, "_held", [])
    assert projects.free_port() == 3102
    assert projects.free_port() == 3104, "3102 was given to an install that has not started its app yet"
    for f in projects._held:  # the commands that asked for them have ended
        f.close()
    assert projects.free_port({3102, None, 0}) == 3104  # 3102 is promised to another copy, 3103 is in use


def test_a_chosen_port_that_another_install_waits_for_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(projects, "LOCKS", tmp_path / "ports")
    monkeypatch.setattr(projects, "_held", [])
    monkeypatch.setattr(projects, "APPS_DIR", tmp_path / "www")
    monkeypatch.setattr(projects, "new_name", lambda *a, **kw: None)
    monkeypatch.setattr(projects, "has_worker", lambda n: False)
    monkeypatch.setattr(projects, "runtime_version", lambda kind, want: "1.27")
    with projects.socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert projects.claim(port)
    with pytest.raises(SystemExit):
        projects.app_project(SimpleNamespace(name="api", kind="go", runtime=None, port=port))
    assert f"port {port} sedang dipakai" in "".join(capsys.readouterr())
    assert not (tmp_path / "www").exists()


def app(kind, d, **own):
    return dict(name=d.name, dir=str(d), port=3105, kind=kind, runtime="24", known=True) | own


def test_project_commands_per_kind(tmp_path):
    def argv(kind, which):
        text = projects.COMMANDS[kind][which]
        return projects.command(app(kind, tmp_path), projects.split_command(text)) if text else None

    (tmp_path / ".venv/bin").mkdir(parents=True)
    (tmp_path / ".venv/bin/python").touch()
    assert argv("go", 0)[-5:] == ["go", "build", "-o", "bin/app", "."] and argv("go", 1) == [f"{tmp_path}/bin/app"]
    assert argv("python", 0) is None and argv("python", 1) == [f"{tmp_path}/.venv/bin/python", "app.py"]
    assert argv("nextjs", 0)[-3:] == ["pnpm", "run", "build"]
    assert argv("nextjs", 1)[-7:] == ["--", "pnpm", "start", "-p", "3105", "-H", "127.0.0.1"]  # always loopback


def test_a_command_is_split_like_a_shell_would_but_runs_without_one(tmp_path):
    assert projects.split_command("gunicorn 'toko:create_app()' --name \"a b\" --bind 127.0.0.1:{port}") == ["gunicorn", "toko:create_app()", "--name", "a b", "--bind", "127.0.0.1:{port}"]
    for bad, text in (("a && b", "&&"), ("a\nb", "tanpa shell"), ("a 'b", "tanda kutip"), ("A=1 b", ".env")):
        with pytest.raises(projects.BadCommand, match=text):
            projects.split_command(bad)
    (tmp_path / "node_modules/.bin").mkdir(parents=True)
    (tmp_path / "node_modules/.bin/next").touch()
    run = lambda text: projects.command(app("node", tmp_path), projects.split_command(text))[4:]
    assert run("next start -p {port}") == [f"{tmp_path}/node_modules/.bin/next", "start", "-p", "3105"], "its own program goes first"
    assert run("npm start") == ["npm", "start"] and run("./jalan.sh") == [f"{tmp_path}/jalan.sh"]
    with pytest.raises(projects.BadCommand, match="requirements.txt"):
        projects.command(app("python", tmp_path), ["gunicorn"])


@pytest.mark.parametrize("bad", ["24;rm", "../x", "v24", "1.2.3.4", "", "24 25", "$(id)"])
def test_runtime_version_rejects_junk(bad):
    if bad == "":
        pytest.skip("empty = use the default version")
    with pytest.raises(SystemExit):
        projects.runtime_version("go", bad)


def test_project_kinds_are_the_three_supported():
    assert set(projects.PROJ_KINDS) == {"go", "python", "nextjs"}


# ---------- user database ----------


@pytest.mark.parametrize("name", ["abc", "a_b", "reader01", "a" * 32])
def test_valid_db_usernames(name):
    assert dbusers.UNAME_RE.match(name)


@pytest.mark.parametrize("name", ["", "ab", "1ab", "Ab", "a-b", "a b", "a" * 33, "a;b", "root'--"])
def test_invalid_db_usernames(name):
    assert not dbusers.UNAME_RE.match(name)


def test_password_policy():
    ok = ["SandiPilihanSendiri-9876", "a" * 12, "Abc.def_ghi+1=2:3,4@5%6^7-8"]
    bad = ["pendek", "a" * 101, "ada spasi di sini1", "a'; drop table t;--", 'dengan"kutip12345', "sandi\\garis12345", "satu$dolar12345", "x`y12345678"]
    assert all(dbusers.PW_RE.match(p) for p in ok)
    assert not any(dbusers.PW_RE.match(p) for p in bad), [p for p in bad if dbusers.PW_RE.match(p)]


def test_generated_password_matches_policy_and_is_random():
    a, b = dbusers.new_pw(), dbusers.new_pw()
    assert dbusers.PW_RE.match(a) and a != b


def test_read_pw_from_stdin(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("SandiPilihanSendiri-9876\n"))
    assert dbusers.read_pw(SimpleNamespace(password_stdin=True)) == ("SandiPilihanSendiri-9876",) * 2
    monkeypatch.setattr(sys, "stdin", io.StringIO("pendek\n"))
    with pytest.raises(SystemExit):
        dbusers.read_pw(SimpleNamespace(password_stdin=True))
    pw, shown = dbusers.read_pw(SimpleNamespace(password_stdin=False))
    assert pw is None and dbusers.PW_RE.match(shown)


def test_scrub_pw_removes_password_from_text():
    assert "RAHASIA" not in dbusers.scrub_pw("gagal login dengan RAHASIA-123 ditolak", "RAHASIA-123")


def test_system_users_are_reserved():
    for u in ["root", "postgres", "mysql", "dev"]:
        assert u in dbusers.SYSTEM_USERS
    assert set(dbusers.PRIVS) == {"ro", "rw", "all"}
