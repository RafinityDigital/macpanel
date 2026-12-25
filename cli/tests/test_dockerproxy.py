"""Tests of the WARP proxy for any Compose project: discovery from labels, the extra file, restoring, path safety. Docker is a fake."""

import subprocess

import pytest
from labcli import dockerproxy as D
from labcli.warp import WarpError


def ctr(project, svc, state="running", env=None, wd="", files="", image="img:1"):
    return {
        "Config": {
            "Image": image,
            "Env": [f"{k}={v}" for k, v in (env or {}).items()],
            "Labels": {"com.docker.compose.project": project, "com.docker.compose.service": svc, "com.docker.compose.project.working_dir": wd, "com.docker.compose.project.config_files": files},
        },
        "State": {"Status": state},
    }


class Fake:
    def __init__(self, items):
        self.items, self.calls, self.up_rc, self.reach_rc = items, [], 0, 0

    def __call__(self, args, timeout=30):
        self.calls.append(args)
        ok = lambda out="", rc=0, err="": subprocess.CompletedProcess(args, rc, out, err)  # noqa: E731
        if args[:3] == ["ps", "-a", "-q"]:
            return ok("\n".join(f"{i:012x}" for i in range(len(self.items))))
        if args[0] == "inspect":
            import json

            return ok(json.dumps(self.items))
        if args[0] == "run":
            return ok("", self.reach_rc)
        if args[0] == "compose":
            return ok("", self.up_rc, "boom" if self.up_rc else "")
        raise AssertionError(args)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    proj = home / "proj"
    proj.mkdir(parents=True)
    (proj / "compose.yaml").write_text("services: {}\n")
    monkeypatch.setattr(D, "HOME", home)
    monkeypatch.setattr(D, "OVERRIDE_DIR", home / ".config" / "warp-compose")
    f = Fake([ctr("proj", "web", wd=str(proj), files=str(proj / "compose.yaml")), ctr("proj", "db", wd=str(proj), files=str(proj / "compose.yaml"))])
    monkeypatch.setattr(D, "_dk", f)
    monkeypatch.setattr(D.dkr, "running", lambda: True)
    monkeypatch.setattr(D.dkr, "WWW", home / "wwwroot")
    warp = {"proxy_alive": True, "proxy_port": 40000}
    monkeypatch.setattr(D, "egress_info", lambda *a, **k: warp)
    return f, warp, home, proj


def test_projects_are_discovered_from_labels_and_non_compose_ignored(env):
    f, _, _, proj = env
    f.items.append({"Config": {"Image": "x", "Env": [], "Labels": {}}, "State": {"Status": "running"}})
    f.items.append(ctr("Bad Name", "web"))
    f.items.append(ctr("ok", "bad svc!"))
    ps = D.projects()
    assert set(ps) == {"proj"} and D.running_services(ps["proj"]) == ["db", "web"]


def test_status_marks_external_and_proxy_state(env):
    f, _, home, _ = env
    s = D.status()
    assert s[0]["id"] == "proj" and s[0]["external"] and s[0]["available"] and not s[0]["uses_warp"] and not s[0]["other"] and s[0]["reachable"] is True
    (home / "wwwroot" / "proj").mkdir(parents=True)
    assert D.status()[0]["external"] is False, "a folder in wwwroot should make it a panel project"
    for c in f.items:
        c["Config"]["Env"] = ["HTTP_PROXY=http://host.docker.internal:40000"]
    assert D.status()[0]["uses_warp"]
    env[1].update(proxy_port=0, proxy_alive=False, source=None)
    assert D.status()[0]["uses_warp"], "should still show as on although its connection was changed or removed"
    f.items[0]["Config"]["Env"] = ["HTTP_PROXY=http://kantor:3128"]
    s = D.status()[0]
    assert s["other"] and not s["uses_warp"] and s["value"] == "", "mixed proxies must not show as a single value"


def test_status_excludes_catalog_projects_and_is_empty_without_docker(env, monkeypatch):
    assert D.status(exclude={"proj"}) == []
    monkeypatch.setattr(D.dkr, "running", lambda: False)
    assert D.status() == []


def test_stopped_project_is_unavailable_and_cannot_be_turned_on(env):
    f, _, _, _ = env
    for c in f.items:
        c["State"]["Status"] = "exited"
    assert D.status()[0]["available"] is False
    with pytest.raises(WarpError, match="tidak ada container yang berjalan"):
        D.set_project("proj", True)


def test_override_contains_only_our_values_and_validated_service_names():
    y = D.build_override(["web", "db"])
    assert y.startswith(D.MARK) and "HTTP_PROXY: http://host.docker.internal:40000" in y and "ALL_PROXY: socks5h://host.docker.internal:40000" in y
    assert "host.docker.internal" in y.split("NO_PROXY:")[1].splitlines()[0] and "db,web" in y
    for bad in ("a\nb", "x: {y}", "a b", "", "-x", "a" * 70):
        with pytest.raises(WarpError):
            D.build_override([bad])


def test_on_writes_override_0600_and_runs_compose_with_original_plus_override_only_for_running_services(env):
    f, _, home, proj = env
    f.items[1]["State"]["Status"] = "exited"  # db is stopped: it must not be started along with the rest
    assert D.set_project("proj", True) == "menyala"
    ov = D.OVERRIDE_DIR / "proj.yaml"
    assert ov.exists() and oct(ov.stat().st_mode & 0o777) == "0o600" and oct(D.OVERRIDE_DIR.stat().st_mode & 0o777) == "0o700"
    up = [c for c in f.calls if c[0] == "compose"][-1]
    assert up[-5:] == ["up", "-d", "--no-build", "--no-deps", "web"], "only the running services should be passed"
    assert up.count("-f") == 2 and str(proj / "compose.yaml") in up and str(ov) in up and up.index(str(ov)) > up.index(str(proj / "compose.yaml"))
    assert "db:" not in ov.read_text() and "web:" in ov.read_text()


def test_off_ignores_our_override_recorded_in_container_labels_regression(env):
    """Real bug: the config_files label of a recreated container includes MacPanel's extra file; turning off has to filter it out."""
    f, _, _, proj = env
    D.set_project("proj", True)
    lab = f"{proj / 'compose.yaml'},{D.OVERRIDE_DIR / 'proj.yaml'}"
    for c in f.items:
        c["Config"]["Labels"]["com.docker.compose.project.config_files"] = lab
        c["Config"]["Env"] = ["HTTP_PROXY=http://host.docker.internal:40000"]
    assert D.status()[0]["available"], "the extra file must not make the project count as unreadable"
    assert D.set_project("proj", False) == "dimatikan"
    up = [c for c in f.calls if c[0] == "compose"][-1]
    assert up.count("-f") == 1 and not any("warp-compose" in a for a in up), "compose off must use only the original files"
    assert not (D.OVERRIDE_DIR / "proj.yaml").exists()


def test_off_without_our_override_never_touches_the_project(env):
    f, _, _, _ = env
    n = len([c for c in f.calls if c[0] == "compose"])
    assert D.set_project("proj", False) == "tidak ada yang perlu dikembalikan"
    assert len([c for c in f.calls if c[0] == "compose"]) == n


def test_on_requires_warp_proxy_and_reachability(env):
    f, warp, _, _ = env
    warp["proxy_alive"] = False
    with pytest.raises(WarpError, match="belum melayani"):
        D.set_project("proj", True)
    warp["proxy_alive"], f.reach_rc = True, 1
    with pytest.raises(WarpError, match="tidak terjangkau"):
        D.set_project("proj", True)
    assert not (D.OVERRIDE_DIR / "proj.yaml").exists() and not [c for c in f.calls if c[0] == "compose"]


def test_failed_compose_up_leaves_no_override_behind(env):
    f, _, _, _ = env
    f.up_rc = 1
    with pytest.raises(WarpError, match="compose up gagal"):
        D.set_project("proj", True)
    assert not (D.OVERRIDE_DIR / "proj.yaml").exists()


def test_on_twice_is_idempotent(env):
    f, _, _, _ = env
    D.set_project("proj", True)
    for c in f.items:
        c["Config"]["Env"] = ["HTTP_PROXY=http://host.docker.internal:40000"]
    n = len([c for c in f.calls if c[0] == "compose"])
    assert D.set_project("proj", True) == "sudah menyala" and len([c for c in f.calls if c[0] == "compose"]) == n


def test_unknown_or_invalid_project_and_docker_down(env, monkeypatch):
    with pytest.raises(WarpError, match="tidak ditemukan"):
        D.set_project("tidak-ada", True)
    with pytest.raises(WarpError, match="tidak valid"):
        D.override_path("../x")
    monkeypatch.setattr(D.dkr, "running", lambda: False)
    with pytest.raises(WarpError, match="Docker belum berjalan"):
        D.set_project("proj", True)


@pytest.mark.parametrize("bad", ["relatif/x", "/etc/passwd", "/tmp/../etc/x", "/x\ny", ""])
def test_safe_path_rejects_outside_home_relative_and_control_chars(env, bad):
    assert D.safe_path(bad) is None


def test_safe_path_rejects_symlinks_and_missing(env):
    _, _, home, proj = env
    (home / "link.yaml").symlink_to(proj / "compose.yaml")
    assert D.safe_path(str(home / "link.yaml")) is None and D.safe_path(str(home / "tidak-ada")) is None
    assert D.safe_path(str(proj / "compose.yaml")) is not None


def test_compose_with_files_outside_home_is_refused_not_run(env):
    f, _, _, proj = env
    for c in f.items:
        c["Config"]["Labels"]["com.docker.compose.project.config_files"] = "/etc/evil.yaml"
    assert D.status()[0]["available"] is False
    with pytest.raises(WarpError, match="di luar home"):
        D.set_project("proj", True)
    assert not [c for c in f.calls if c[0] == "compose"]


def test_reachability_is_unknown_when_no_image_has_shell_tools(env):
    f, _, _, _ = env
    f.reach_rc = 127
    assert D.reachable() is None


def test_apps_status_merges_catalog_and_compose(env, monkeypatch):
    from labcli import appproxy as A

    monkeypatch.setattr(A.da, "manifests", lambda: {})
    s = A.apps_status()
    assert [a["id"] for a in s["apps"]] == ["proj"] and s["apps"][0]["kind"] == "compose"


SPEC = {"kind": "pg_setting", "service": "postgres", "app_service": "app", "key": "egress_proxy"}


def test_apps_status_hides_catalog_apps_that_are_not_installed(env, monkeypatch):
    """A catalog app that was removed must not stay listed; installed ones (running or stopped) are listed, sorted by name."""
    from labcli import appproxy as A

    cat = {i: {"id": i, "name": i.title(), "dir": i, "proxy": SPEC} for i in ("zeta", "alpha", "gone")}
    states = {"zeta": "running", "alpha": "stopped", "gone": "not_installed"}
    monkeypatch.setattr(A.da, "manifests", lambda: cat)
    monkeypatch.setattr(A, "app_status", lambda m, probe=True: {"id": m["id"], "name": m["name"], "state": states[m["id"]], "supported": True})
    s = A.apps_status()
    assert [a["id"] for a in s["apps"]] == ["alpha", "proj", "zeta"]
    assert s["docker"] is True


def test_apps_status_reports_docker_down_with_an_empty_list(env, monkeypatch):
    from labcli import appproxy as A

    monkeypatch.setattr(A.da, "manifests", lambda: {"gone": {"id": "gone", "name": "Gone", "dir": "gone", "proxy": SPEC}})
    monkeypatch.setattr(A.da, "status", lambda m: {"state": "not_installed"})
    monkeypatch.setattr(A.dkr, "running", lambda: False)
    assert A.apps_status() == {"apps": [], "docker": False}


def test_app_set_routes_unknown_ids_to_compose_and_refuses_catalog_without_proxy(env, monkeypatch):
    from labcli import appproxy as A

    monkeypatch.setattr(A.da, "manifests", lambda: {"x": {"id": "x", "name": "X", "dir": "x"}})
    assert A.app_set("proj", True) == "menyala"
    with pytest.raises(WarpError, match="tidak mendukung"):
        A.app_set("x", True)


def test_safe_path_rejects_a_relative_path_even_if_it_exists_under_the_cwd(env, monkeypatch):
    _, _, _, proj = env
    monkeypatch.chdir(proj)
    assert (proj / "compose.yaml").exists() and D.safe_path("compose.yaml") is None


# ---------------------------------------------------------------- compose up fails halfway


@pytest.mark.parametrize("how", ["rc", "timeout"])
def test_a_failed_switch_puts_the_original_containers_back(env, monkeypatch, how):
    """`up` stops the old containers before it creates the new ones. If it fails in between, the site is down; only the extra file used to be discarded,
    and after a timeout even that file was left behind."""
    f, _, _, proj = env
    ups = []

    def dk(args, timeout=30):
        if args[0] == "compose":
            ups.append([a for a in args if a.endswith(".yaml")])
            if len(ups) == 1:
                if how == "timeout":
                    raise subprocess.TimeoutExpired(args, timeout)
                return subprocess.CompletedProcess(args, 1, "", "boom")
        return f(args, timeout)

    monkeypatch.setattr(D, "_dk", dk)
    with pytest.raises(WarpError, match="dikembalikan"):
        D.set_project("proj", True)
    assert len(ups) == 2 and ups[1] == [str(proj / "compose.yaml")], "the original containers must be started again from their original file"
    assert not (D.OVERRIDE_DIR / "proj.yaml").exists()


def test_it_says_so_when_the_original_does_not_come_back(env):
    f, _, _, _ = env
    f.up_rc = 1
    with pytest.raises(WarpError, match="BELUM berjalan"):
        D.set_project("proj", True)


def test_a_failed_turn_off_can_be_tried_again(env):
    f, _, _, _ = env
    D.set_project("proj", True)
    f.up_rc = 1
    with pytest.raises(WarpError):
        D.set_project("proj", False)
    f.up_rc = 0
    assert D.set_project("proj", False) == "dimatikan"
