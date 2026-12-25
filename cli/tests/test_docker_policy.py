"""Compose security policy: what must not get through to `docker compose up`."""

import pytest
from labcli import docker


@pytest.fixture(autouse=True)
def www(tmp_path, monkeypatch):
    w = tmp_path / "wwwroot"
    (w / "app").mkdir(parents=True)
    monkeypatch.setattr(docker, "WWW", w.resolve())
    return w.resolve()


def cfg(**svc):
    return {"services": {"web": svc}}


def errs(c):
    return docker.policy_errors(c)


def test_plain_service_is_allowed():
    assert errs(cfg(image="nginx")) == []


@pytest.mark.parametrize(
    "svc, kata",
    [
        (dict(privileged=True), "privileged"),
        (dict(network_mode="host"), "network_mode"),
        (dict(pid="host"), "pid"),
        (dict(ipc="host"), "ipc"),
        (dict(cap_add=["SYS_ADMIN"]), "cap_add"),
        (dict(devices=["/dev/fuse:/dev/fuse"]), "devices"),
        (dict(security_opt=["seccomp=unconfined"]), "unconfined"),
    ],
)
def test_dangerous_options_are_rejected(svc, kata):
    e = errs(cfg(image="x", **svc))
    assert e and kata in e[0]


@pytest.mark.parametrize(
    "svc, kata",
    [
        (dict(provider={"type": "/x/evil.sh", "options": {"a": ["b"]}}), "provider"),  # `up` and `down` run that program on this Mac
        (dict(use_api_socket=True), "use_api_socket"),  # the Docker socket ends up in the container
        (dict(device_cgroup_rules=["b *:* rwm"]), "device_cgroup_rules"),
        (dict(gpus=[{"count": -1}]), "gpus"),
        (dict(deploy={"resources": {"reservations": {"devices": [{"capabilities": ["gpu"]}]}}}), "devices"),
        (dict(post_start=[{"command": ["id"], "privileged": True}]), "privileged"),
        (dict(pre_stop=[{"command": ["id"], "privileged": True}]), "privileged"),
        (dict(network_mode="container:lain"), "network_mode"),
        (dict(pid="container:lain"), "pid"),
        (dict(volumes_from=["container:lain"]), "volumes_from"),
        (dict(cgroup_parent="/x"), "cgroup_parent"),
        (dict(uts="host"), "uts"),
        (dict(userns_mode="host"), "userns_mode"),
        (dict(cgroup="host"), "cgroup"),
        (dict(security_opt=["seccomp=/x/longgar.json"]), "security_opt"),
        (dict(runtime="runc"), "runtime"),
        (dict(kunci_compose_masa_depan=True), "kunci_compose_masa_depan"),
        (dict(env_file=[{"path": "/srv/x/.config/macminiops/db.env"}]), "env_file"),
        (dict(label_file=["/etc/hosts"]), "label_file"),
    ],
)
def test_newer_compose_keys_cannot_leave_the_container(svc, kata):
    e = errs(cfg(image="x", **svc))
    assert e and kata in e[0]


def test_build_cannot_reach_the_mac(www):
    ctx = {"context": str(www / "app"), "dockerfile": "Dockerfile"}
    assert errs(cfg(build=dict(ctx, args={"A": "1"}, target="x", cache_from=["ghcr.io/a/b:cache"], secrets=[{"source": "k"}]))) == []
    for bad in (
        dict(ssh=["default"]),
        dict(privileged=True),
        dict(entitlements=["security.insecure"]),
        dict(network="host"),
        dict(cache_to=["type=local,dest=/srv/x"]),
        dict(cache_to=["type=registry,type=local,Dest=/srv/x"]),
        dict(cache_from=['type=local,"src=/srv/x"']),
        dict(dockerfile="/srv/x/.ssh/id_ed25519"),
        dict(dockerfile="../../.ssh/id_ed25519"),
        dict(additional_contexts={"a": "/srv/x"}),
        dict(additional_contexts={"a": "oci-layout:///srv/x"}),
    ):
        assert errs(cfg(build={**ctx, **bad})), bad


@pytest.mark.parametrize("kind", ["secrets", "configs"])
def test_secret_and_config_files_must_be_inside_wwwroot(www, kind):
    c = dict(cfg(image="x"), **{kind: {"k": {"name": "app_k", "file": str(www / "app/k")}}})
    assert errs(c) == []
    c[kind]["k"]["file"] = "/srv/x/.ssh/id_ed25519"
    assert errs(c)


def test_only_bridge_networks():
    c = dict(cfg(image="x"), networks={"default": {"name": "app_default"}, "b": {"name": "app_b", "driver": "bridge", "internal": True}})
    assert errs(c) == []
    for bad in ({"name": "host", "external": True}, {"driver": "macvlan"}, {"driver": "host"}):
        assert errs(dict(c, networks={"h": bad})), bad


def test_model_runner_is_rejected():
    assert errs(dict(cfg(image="x"), models={"m": {"model": "ai/x"}}))


def test_common_options_stay_allowed(www):
    """Shape of the `docker compose config --no-env-resolution` output for an ordinary compose file."""
    web = dict(
        annotations={"a": "b"}, build=None, cap_drop=["ALL"], command=["a"], configs=[{"source": "c"}], container_name="x", cpus=1, depends_on={"db": {"condition": "service_healthy"}},
        deploy={"replicas": 1, "resources": {"limits": {"cpus": 1, "memory": "536870912"}}, "placement": {}}, entrypoint=None, environment={"A": "1"},
        env_file=[{"path": str(www / "app/.env"), "required": False}], expose=["80"], extra_hosts=["host.docker.internal=host-gateway"], healthcheck={"test": ["CMD", "x"]},
        hostname="x", image="a", init=True, ipc="private", labels={"a": "b"}, logging={"driver": "json-file"}, mem_limit="1", network_mode="service:db", networks={"default": None},
        pid="service:db", platform="linux/arm64", post_start=[{"command": ["id"]}], privileged=False, pull_policy="always", read_only=True, restart="unless-stopped",
        secrets=[{"source": "k"}], security_opt=["no-new-privileges:true"], shm_size="1", stop_grace_period="5s", tmpfs=["/x"], tty=True, ulimits={"nofile": 1024}, user="1000",
        volumes=[{"type": "volume", "source": "data", "target": "/d"}, {"type": "tmpfs", "target": "/t"}, {"type": "bind", "source": str(www / "app/data"), "target": "/x"}],
        volumes_from=["db"], working_dir="/x", **{"x-catatan": 1},
    )  # fmt: skip
    assert errs({"name": "app", "services": {"web": web, "db": {"image": "b"}}, "volumes": {"data": {"name": "app_data"}}, "x-a": 1}) == []


def test_catalog_apps_only_touch_their_own_folder_and_volumes(www):
    """A compose file from the catalog comes from someone else: `..` there is the code and .env of every site."""
    (www / "lain").mkdir()
    own = www / "app"

    def app(**top):
        return docker.policy_errors({"name": "app", "services": {"web": {"image": "x", **top.pop("svc", {})}}, **top}, own)

    assert app(svc=dict(volumes=[{"type": "bind", "source": str(own / "data")}]), volumes={"data": {"name": "app_data"}}, networks={"default": {"name": "app_default"}}) == []
    for bad in (www, www / "lain", www / "application"):
        assert app(svc=dict(volumes=[{"type": "bind", "source": str(bad)}])), bad
        assert errs(cfg(image="x", volumes=[{"type": "bind", "source": str(bad)}])) == []  # a file that the user wrote is allowed
    assert app(svc=dict(env_file=[{"path": str(www / "lain/.env")}]))
    assert app(secrets={"k": {"file": str(www / "lain/.env")}})
    for kind in ("volumes", "networks"):
        assert app(**{kind: {"x": {"name": "vaultwarden_data", "external": True}}})
        assert app(**{kind: {"x": {"name": "vaultwarden_data"}}})


@pytest.mark.parametrize("act", ["up", "down"])
def test_host_programs_never_start_from_a_compose_file(www, monkeypatch, act):
    """`docker compose down` runs the provider too, so even stopping a project must refuse it."""
    (www / "app/compose.yaml").write_text("x")
    calls = []

    def dk(*args, **kw):
        calls.append(args)
        return docker.subprocess.CompletedProcess(args, 0, '{"services": {"x": {"provider": {"type": "/x/evil.sh"}}}}', "") if "config" in args else 0

    monkeypatch.setattr(docker, "need_running", lambda: None)
    monkeypatch.setattr(docker, "dk", dk)
    with pytest.raises(SystemExit) as e:
        docker.cmd_compose(type("A", (), dict(act=act, project="app", n=1)))
    assert e.value.code not in (0, None)
    assert [c for c in calls if act in c] == []
    assert all("--no-env-resolution" in c for c in calls if "config" in c)  # without this, env_file is already merged in and cannot be checked


def test_ports_must_bind_loopback():
    assert errs(cfg(image="x", ports=[{"published": "8080", "target": 80, "host_ip": "127.0.0.1"}])) == []
    assert errs(cfg(image="x", ports=[{"published": "8080", "target": 80}]))
    assert errs(cfg(image="x", ports=[{"published": "8080", "target": 80, "host_ip": "0.0.0.0"}]))
    assert errs(cfg(image="x", ports=[{"target": 80}]))  # a random port on all interfaces
    assert errs(cfg(image="x", ports=[{"target": 80, "host_ip": "127.0.0.1"}])) == []


def test_bind_mounts_only_inside_wwwroot(www):
    inside = {"type": "bind", "source": str(www / "app")}
    assert errs(cfg(image="x", volumes=[inside])) == []
    assert errs(cfg(image="x", volumes=[{"type": "bind", "source": "/etc"}]))
    assert errs(cfg(image="x", volumes=[{"type": "bind", "source": "/var/run/docker.sock"}]))
    assert errs(cfg(image="x", volumes=[{"type": "bind", "source": str(www / ".." / ".ssh")}]))  # gets out through ..


def test_named_volume_with_bind_driver_opts_is_rejected(www):
    c = cfg(image="x")
    c["volumes"] = {"v": {"driver": "local", "driver_opts": {"type": "none", "o": "bind", "device": "/Users"}}}
    assert errs(c)
    c["volumes"] = {"v": {"driver": "local", "driver_opts": {"type": "none", "o": "bind", "device": str(www / "app")}}}
    assert errs(c) == []
    c["volumes"] = {"v": {}}
    assert errs(c) == []
    c["volumes"] = {"v": {"driver": "nfs"}}
    assert errs(c)


def test_build_context_must_be_inside_wwwroot(www):
    assert errs(cfg(build={"context": str(www / "app")})) == []
    assert errs(cfg(build={"context": "/Users"}))
    assert errs(cfg(build="/tmp"))


def test_sysctls_rejected():
    assert errs(cfg(image="x", sysctls={"net.ipv4.ip_forward": "1"}))


def test_errors_name_the_service():
    c = {"services": {"api": {"privileged": True}, "db": {"image": "x"}}}
    e = errs(c)
    assert len(e) == 1 and e[0].startswith("api:")


def test_a_random_port_message_names_the_port():
    e = errs(cfg(image="x", ports=[{"mode": "ingress", "target": 80, "protocol": "tcp"}]))
    assert "127.0.0.1:80:80" in e[0] and "None" not in e[0]


def test_every_builtin_app_is_allowed(www):
    """The catalog's built-in compose files are read by the real parser when docker-compose exists on this Mac (only reads files, without the daemon)."""
    import json
    import os
    import subprocess
    from pathlib import Path

    from labcli import dockerapps as da

    if not Path(docker.DOCKER).exists():
        pytest.skip("docker is not installed")
    env = dict(os.environ, DOCKER_HOST="unix:///tidak-ada.sock", PATH="/opt/homebrew/bin:/usr/bin:/bin")
    for i, m in da.builtin_manifests().items():
        if m["kind"] != "image":
            continue
        d = www / i
        d.mkdir()
        (d / "docker-compose.yml").write_text(da.render_compose(m, m["tags"][0]))
        da.write_env(d, m)
        r = subprocess.run([docker.DOCKER, *da.compose_base(d, d / "docker-compose.yml"), "config", "--no-env-resolution", "--format", "json"], env=env, capture_output=True, text=True, timeout=60)
        if r.returncode:
            pytest.skip("docker-compose tidak bisa dijalankan di sini: " + r.stderr[-100:])
        assert docker.policy_errors(json.loads(r.stdout), d.resolve()) == [], i
