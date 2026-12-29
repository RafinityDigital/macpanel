"""`macpanel docker container|image|status`: output that is not UTF-8, a stuck Docker, and valid image names. The `docker` program is replaced by a script."""

import json
import os
import subprocess
import types

import pytest
from labcli import docker


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Script that replaces `docker`; its body can be changed per test."""
    f, sock = tmp_path / "docker", tmp_path / "docker.sock"
    sock.touch()
    monkeypatch.setattr(docker, "DOCKER", str(f))
    monkeypatch.setattr(docker, "SOCK", sock)

    def body(sh):
        f.write_text(f'#!/bin/sh\necho "$*" >> {tmp_path}/calls\n[ "$1" = version ] && {{ echo 29.0.0; exit 0; }}\n{sh}\n')
        os.chmod(f, 0o755)

    body("exit 0")
    return types.SimpleNamespace(body=body, calls=lambda: (tmp_path / "calls").read_text().splitlines())


def test_logs_that_are_not_utf8_can_be_read(fake, capsys):
    """A container log can be any bytes. A single Latin-1 byte used to make the log impossible to open (UnicodeDecodeError)."""
    fake.body("printf 'caf\\351\\nselesai\\n'")
    docker.cmd_container(types.SimpleNamespace(act="logs", target="web", n=10))
    out = capsys.readouterr().out
    assert "caf" in out and "selesai" in out


GOOD = ["nginx", "nginx:1.27", "minio/minio:RELEASE.2025-04-22T22-12-26Z", "ghcr.io/o/r:v1.2_A", "localhost:5000/a/b", "nginx@sha256:" + "a" * 64, "a1b2c3d4e5f6"]
BAD = ["", "-rf", "--all", "Nginx", "a b", "nginx:1\n", "a;b", "a:" + "x" * 300, "$(x)", ":x", "a:", "a@md5:x"]


@pytest.mark.parametrize("ref", GOOD)
def test_every_valid_image_name_can_be_pulled_and_removed(fake, ref):
    """Tags may have capital letters. They used to be refused, so images like minio could not be pulled, and existing ones not removed from the panel."""
    with pytest.raises(SystemExit) as e:
        docker.cmd_image(types.SimpleNamespace(act="pull", ref=ref))
    assert e.value.code == 0
    docker.cmd_image(types.SimpleNamespace(act="remove", ref=ref))
    assert fake.calls()[-1] == f"rmi {ref}"


@pytest.mark.parametrize("ref", BAD)
def test_bad_image_names_never_reach_docker(fake, ref):
    for act in ("pull", "remove"):
        with pytest.raises(SystemExit) as e:
            docker.cmd_image(types.SimpleNamespace(act=act, ref=ref))
        assert e.value.code
    assert all(c.startswith("version") for c in fake.calls())


@pytest.mark.parametrize("name", ["web\n", "web\n--all"])
def test_a_trailing_newline_is_not_part_of_a_name(fake, name):
    with pytest.raises(SystemExit):
        docker.cmd_container(types.SimpleNamespace(act="stop", target=name))
    with pytest.raises(SystemExit):
        docker.proj_dir(name)


def slow(monkeypatch, *, ping):
    """A `docker` that exceeds its time limit; `ping`: also for `docker version`."""
    real = subprocess.run

    def run(cmd, **kw):
        if ping or cmd[1] != "version":
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        return real(cmd, **kw)

    monkeypatch.setattr(docker, "subprocess", types.SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired))


@pytest.mark.parametrize(
    "call", [lambda: docker.status(), lambda: docker.need_running(), lambda: docker.cmd_image(types.SimpleNamespace(act="prune", ref=None))], ids=["status", "need_running", "prune"]
)
def test_a_docker_that_hangs_is_a_message(fake, monkeypatch, capsys, call):
    """A stuck Docker: its socket exists, but it does not answer. Every command used to end in a traceback."""
    slow(monkeypatch, ping=True)
    with pytest.raises(SystemExit) as e:
        call()
    assert e.value.code and "tidak menjawab" in capsys.readouterr().err


def test_a_slow_action_is_a_message(fake, monkeypatch, capsys):
    slow(monkeypatch, ping=False)
    with pytest.raises(SystemExit) as e:
        docker.cmd_container(types.SimpleNamespace(act="stop", target="web"))
    assert e.value.code and "belum selesai" in capsys.readouterr().err


def test_a_docker_that_hangs_does_not_hide_the_catalog(fake, monkeypatch, tmp_path):
    from labcli import dockerapps as da

    slow(monkeypatch, ping=True)
    monkeypatch.setattr(da, "www", lambda: tmp_path)
    (tmp_path / "gitea").mkdir()
    (tmp_path / "gitea/docker-compose.yml").write_text("services: {}\n")
    da.write_marker(tmp_path / "gitea", id="gitea", state="installed")
    assert da.status(da.manifest("gitea"))["state"] == "stopped"


def test_a_docker_that_hangs_is_not_off(fake, monkeypatch):
    """The VM still uses the data disk: moving its data or unmounting the disk now would damage the volumes."""
    from labcli import dockerloc, drives

    slow(monkeypatch, ping=True)
    with pytest.raises(OSError, match="tidak menjawab"):
        dockerloc._docker_running()
    assert drives._docker_running() is True


def test_status_still_counts(fake):
    fake.body('case "$1" in ps) echo "{\\"State\\":\\"running\\"}"; echo "{\\"State\\":\\"exited\\"}";; images) echo "{}";; esac')
    st = docker.status()
    assert st == dict(installed=True, running=True, version="29.0.0", containers=2, running_containers=1, images=1), json.dumps(st)
