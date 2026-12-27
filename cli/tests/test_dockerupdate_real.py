"""An update of a Docker app with real containers, volumes and git. Only runs with MACPANEL_LIVE=1. Everything it makes has a random name and is removed."""

import os
import shutil
import socket
import subprocess
import sys
import types
import uuid
from pathlib import Path

import pytest
from labcli import docker as dkr
from labcli import dockerapps as da
from labcli import dockerupdate as du

pytestmark = pytest.mark.live

COMPOSE = """services:
  web:
    build: .
    image: {id}:local
    ports: ["127.0.0.1:{port}:80"]
    volumes: ["data:/data", "./files:/files"]
volumes:
  data:
"""
# Every start changes the data, like a migration does.
DOCKERFILE = """FROM busybox:1.37
RUN mkdir -p /www && echo {v} > /www/index.html
CMD echo {v} >> /data/log; echo {v} >> /files/log; {serve}
"""
SERVE = "exec httpd -f -p 80 -h /www"


@pytest.fixture
def app(monkeypatch):
    if sys.platform != "darwin":  # GitHub: Docker of the system instead of Colima
        monkeypatch.setattr(dkr, "DOCKER", shutil.which("docker"))
        monkeypatch.setattr(dkr, "DOCKER_ENV", dict(os.environ))
        monkeypatch.setattr(dkr, "SOCK", Path("/var/run/docker.sock"))
    da.www().mkdir(parents=True, exist_ok=True)
    # The folder must be one that the Docker VM can see.
    root = da.www() / f"mp-test-{uuid.uuid4().hex[:8]}"
    name = root.name
    up, d = root.parent / f"{name}-up", root
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    m = dict(id=name, name="Uji", kind="git", dir=name, site=name, port=port, repo=str(up), branch="main", tag_re=r"^v\d+\.\d+\.\d+$", verified=True, min_free_gb=0, wait_tries=5, env=[])
    g = lambda cwd, *x: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *x], cwd=cwd, check=True, capture_output=True)  # noqa: E731
    up.mkdir()
    g(up, "init", "-q", "-b", "main")

    def release(v, serve=SERVE):
        (up / "docker-compose.yml").write_text(COMPOSE.format(id=name, port=port))
        (up / "Dockerfile").write_text(DOCKERFILE.format(v=v, serve=serve))
        (up / ".gitignore").write_text(".env\nfiles\n.macpanel-app.json\n")
        g(up, "add", "-A")
        g(up, "commit", "-q", "-m", v)
        g(up, "tag", v)

    release("v1.0.0")
    g(root.parent, "clone", "-q", "--branch", "v1.0.0", str(up), str(d))
    (d / "files").mkdir()
    da.write_marker(d, id=name, ref="v1.0.0", state="installed")
    monkeypatch.setattr(da, "manifests", lambda: {name: m})
    monkeypatch.setattr(da.time, "sleep", lambda s, real=da.time.sleep: real(min(s, 1)))
    base = da.compose_base(d, d / "docker-compose.yml")
    volume = lambda: subprocess.run([dkr.DOCKER, "run", "--rm", "-v", f"{name}_data:/d", "busybox:1.37", "cat", "/d/log"], env=dkr.DOCKER_ENV, capture_output=True, text=True).stdout.split()  # noqa: E731
    x = types.SimpleNamespace(d=d, release=release, volume=volume, ref=lambda: da.marker(d)["ref"], files=lambda: (d / "files/log").read_text().split())
    x.page = lambda: subprocess.run(["curl", "-s", f"http://127.0.0.1:{port}/"], capture_output=True, text=True).stdout.strip()
    x.update = lambda: du.apply(types.SimpleNamespace(dry_run=False, allow_major=False), name)
    try:
        assert dkr.dk(*base, "up", "-d", "--build", stream=True) == 0 and da.wait_http(port, 10)
        yield x
    finally:
        dkr.dk(*base, "down", "-v", stream=True)
        dkr.dk("image", "rm", "-f", f"{name}:local", f"{name}:{du.OLD}")
        for p in (d, up):
            subprocess.run(["rm", "-rf", str(p)], check=False)
        for p in du.DIR.glob(f"{name}-*"):
            subprocess.run(["rm", "-rf", str(p)], check=False)


def test_update_failure_and_update_again(app):
    app.release("v1.1.0")
    app.update()
    assert (app.page(), app.ref(), app.volume(), app.files()) == ("v1.1.0", "v1.1.0", ["v1.0.0", "v1.1.0"], ["v1.0.0", "v1.1.0"])
    app.release("v1.2.0", serve="exit 1")  # changes its data, then does not start
    with pytest.raises(SystemExit):
        app.update()
    # The old version starts again on the copy: what v1.2.0 wrote is gone.
    assert (app.page(), app.ref()) == ("v1.1.0", "v1.1.0")
    assert app.volume() == app.files() == ["v1.0.0", "v1.1.0", "v1.1.0"]
    app.release("v1.3.0")
    app.update()
    assert (app.page(), app.ref()) == ("v1.3.0", "v1.3.0")
