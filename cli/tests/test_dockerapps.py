"""Docker app catalog. git, docker, and nginx are replaced by fakes: these tests do not touch the network, Docker, or real sites."""

import json
import types

import pytest
from labcli import dockerapps as da

TAGS = "\n".join(f"{'a' * 40}\trefs/tags/{t}" for t in ("v0.9.2", "v0.9.10", "v0.9.6", "nightly", "v1.0.0-rc1", "v0.10.0"))


class R:
    def __init__(self, out="", rc=0, err=""):
        self.stdout, self.returncode, self.stderr = out, rc, err


class World:
    def __init__(self, tmp):
        self.www = tmp / "wwwroot"
        self.www.mkdir()
        self.sites = tmp / "sites"
        self.sites.mkdir()
        self.log, self.docker_up, self.up_fail, self.clone_fail, self.http_ok = [], True, 0, False, True
        self.containers = ("", "")
        self.free = 100.0

    def git(self, *a, cwd=None, timeout=0):
        self.log.append(("git", *a))
        if a[0] == "ls-remote":
            return R(TAGS)
        if a[0] == "clone":
            if self.clone_fail:
                (self.www / "scopeweaver").mkdir()
                return R("", 128, "boom")
            d = self.www / "scopeweaver"
            d.mkdir()
            (d / "docker-compose.yml").write_text('services:\n  scopeweaver:\n    ports:\n      - "8787:8787"\n')
            (d / "Dockerfile").write_text("FROM x\nRUN npm ci\nCOPY . .\n")
            (d / "origin").write_text("https://github.com/cskwork/scopeweaver.git")
            return R()
        if "remote" in a:
            o = self.www / "scopeweaver" / "origin"
            return R(o.read_text() + "\n") if o.exists() else R("", 1)
        if "describe" in a:
            return R("v0.9.6\n")
        return R()

    def dk(self, *a, stream=False, timeout=0, check=False):
        self.log.append(("dk", *a))
        if "up" in a:
            if self.up_fail:
                self.up_fail -= 1
                return 1
            return 0
        if "down" in a:
            return 0
        if a[0] == "ps":
            return R(self.containers[0])
        return R()


@pytest.fixture
def w(tmp_path, monkeypatch):
    w = World(tmp_path)
    monkeypatch.setattr(da, "www", lambda: w.www)
    monkeypatch.setattr(da, "OPS", tmp_path)
    (tmp_path / "nginx").mkdir()
    (tmp_path / "nginx/sites").symlink_to(w.sites)
    monkeypatch.setattr(da, "git", w.git)
    monkeypatch.setattr(da.dkr, "dk", w.dk)
    monkeypatch.setattr(da.dkr, "running", lambda: w.docker_up)
    monkeypatch.setattr(da.dkr, "need_running", lambda: None if w.docker_up else (_ for _ in ()).throw(SystemExit(1)))
    monkeypatch.setattr(da.dkr, "compose_file", lambda d: (d / "docker-compose.yml") if (d / "docker-compose.yml").exists() else None)
    monkeypatch.setattr(da.dkr, "compose_cfg", lambda d, f: {})
    monkeypatch.setattr(
        da.dkr, "policy_errors", lambda cfg, own=None: ["port 8787 harus diikat ke 127.0.0.1"] if 'ports:\n      - "8787' in (w.www / "scopeweaver/docker-compose.yml").read_text() else []
    )
    monkeypatch.setattr(da, "wait_http", lambda port, tries=40: w.http_ok)
    monkeypatch.setattr(da, "free_gb", lambda p: w.free)
    monkeypatch.setattr(da.time, "sleep", lambda s: None)

    def site_add(m):
        w.log.append(("site", "add"))
        (w.sites / f"{m['site']}.conf").write_text(f"proxy_pass http://127.0.0.1:{m['port']};")

    def site_remove(m):
        w.log.append(("site", "remove"))
        (w.sites / f"{m['site']}.conf").unlink(missing_ok=True)

    monkeypatch.setattr(da, "site_add", site_add)
    monkeypatch.setattr(da, "site_remove", site_remove)
    return w


def args(**kw):
    return types.SimpleNamespace(**{"id": "scopeweaver", "ref": "v0.9.6", "delete_data": False, "yes": False, **kw})


def ops(w):
    return [x[0] + ":" + (x[1] if len(x) > 1 else "") for x in w.log]


# ---- manifest


def test_manifests_are_valid_and_ids_match_filenames():
    ms = {i: m for i, m in da.manifests().items() if m["kind"] == "git"}
    assert "scopeweaver" in ms
    for i, m in ms.items():
        assert da.ID_RE.match(i) and m["repo"].startswith("https://github.com/") and 1024 < m["port"] < 65536
        assert "{random}" in "\n".join(m["env"]) and all(p["file"] and p["from"] and p["to"] for p in m["patches"])
        assert da.re.compile(m["tag_re"])


def test_unknown_app_is_rejected():
    for bad in ("nope", "../x", "", None):
        with pytest.raises(SystemExit):
            da.manifest(bad)


# ---- versions


def test_refs_are_sorted_numerically_filtered_and_end_with_branch(w):
    out = [r["ref"] for r in da.refs(da.manifest("scopeweaver"))]
    assert out == ["v0.10.0", "v0.9.10", "v0.9.6", "v0.9.2", "main"], "sorted as numbers (not as text), non-release tags dropped, branches at the end"


def test_refs_failure_is_reported(w, monkeypatch):
    monkeypatch.setattr(da, "git", lambda *a, **k: R("", 128, "no net"))
    with pytest.raises(SystemExit):
        da.refs(da.manifest("scopeweaver"))


# ---- pasang


def test_install_runs_the_whole_flow_in_order(w):
    da.install(args(), log=lambda m: None)
    o = ops(w)
    assert o.index("git:clone") < o.index("dk:compose") < o.index("site:add")
    d = w.www / "scopeweaver"
    assert '"127.0.0.1:8787:8787"' in (d / "docker-compose.yml").read_text(), "the security patches must be applied before compose up"
    assert "--fetch-retries" in (d / "Dockerfile").read_text()
    assert json.loads((d / da.MARKER).read_text()) == {"id": "scopeweaver", "ref": "v0.9.6", "state": "installed"}
    assert (w.sites / "scopeweaver.conf").exists()


def test_env_is_new_0600_random_and_never_overwritten(w):
    da.install(args(), log=lambda m: None)
    f = w.www / "scopeweaver/.env"
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    txt = f.read_text()
    pw = [ln for ln in txt.splitlines() if ln.startswith("POSTGRES_PASSWORD=")][0].split("=", 1)[1]
    assert len(pw) == 48 and "{random}" not in txt
    assert "OPENAI_API_KEY=\n" in txt and "host.docker.internal:20128/v1" in txt
    assert "SCOPEWEAVER_LLM_MODEL=\n" in txt, "model names come from each user's own account, they must not come from the account of the panel's author"
    f.write_text("POSTGRES_PASSWORD=milik-pengguna\n")
    assert da.write_env(f.parent, da.manifest("scopeweaver")) is False
    assert f.read_text() == "POSTGRES_PASSWORD=milik-pengguna\n"


def test_passwords_differ_between_installs(w):
    m = da.manifest("scopeweaver")
    a, b = w.www / "a", w.www / "b"
    a.mkdir(), b.mkdir()
    da.write_env(a, m), da.write_env(b, m)
    assert (a / ".env").read_text() != (b / ".env").read_text()


@pytest.mark.parametrize("ref", ["v9.9.9", "main;id", "../v0.9.6", "$(id)", "", "nightly", "v0.9.6 --upload-pack=x"])
def test_install_only_accepts_refs_from_the_closed_list(w, ref):
    with pytest.raises(SystemExit):
        da.install(args(ref=ref), log=lambda m: None)
    assert not [x for x in w.log if x[0] == "git" and x[1] == "clone"]


def test_install_refuses_foreign_folder_and_already_installed(w):
    (w.www / "scopeweaver").mkdir()
    (w.www / "scopeweaver/file").write_text("milik saya")
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)
    assert (w.www / "scopeweaver/file").exists(), "a foreign folder must not be touched"


def test_install_twice_is_refused(w):
    da.install(args(), log=lambda m: None)
    w.containers = ("running\nrunning", "")
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)


def test_install_needs_docker_and_disk(w):
    w.docker_up = False
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)
    w.docker_up, w.free = True, 2.0
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)
    assert not (w.www / "scopeweaver").exists()


def test_network_failures_are_retried_then_succeed(w):
    w.up_fail = 3
    da.install(args(), log=lambda m: None)
    assert sum(1 for x in w.log if x[0] == "dk" and "up" in x) == 4


def test_gives_up_after_retries_and_leaves_progress_without_site_or_marker(w):
    w.up_fail = 99
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)
    assert sum(1 for x in w.log if x[0] == "dk" and "up" in x) == da.RETRIES
    d = w.www / "scopeweaver"
    assert d.exists() and not (d / da.MARKER).exists() and not (w.sites / "scopeweaver.conf").exists()


def test_retry_after_failed_build_is_allowed_when_no_container_exists(w):
    """Regression: a failed build leaves a folder without containers; status called it "stopped" and installing it again was refused ("already installed"),
    although the failure message says to run it again."""
    w.up_fail = 99
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)
    w.up_fail, w.log[:] = 0, []
    da.install(args(), log=lambda m: None)
    assert [x for x in w.log if x[0] == "dk" and "up" in x], "another attempt must build again"
    w.containers = ("exited", "")
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)


def test_failed_clone_removes_the_partial_folder(w):
    w.clone_fail = True
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)
    assert not (w.www / "scopeweaver").exists()


def test_policy_rejection_stops_before_building(w, monkeypatch):
    monkeypatch.setattr(da, "apply_patches", lambda d, m: ([], []))
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)
    assert not [x for x in w.log if x[0] == "dk" and "up" in x], "a compose file that violates the policy must not be run"


def test_unresponsive_app_is_reported(w):
    w.http_ok = False
    with pytest.raises(SystemExit):
        da.install(args(), log=lambda m: None)


def test_patches_are_idempotent_and_report_missing_patterns(w, tmp_path):
    d = tmp_path / "x"
    d.mkdir()
    (d / "docker-compose.yml").write_text('- "8787:8787"\n')
    m = da.manifest("scopeweaver")
    done, skipped = da.apply_patches(d, m)
    assert done == ["docker-compose.yml"] and skipped == ["Dockerfile"]
    again, _ = da.apply_patches(d, m)
    assert (d / "docker-compose.yml").read_text() == '- "127.0.0.1:8787:8787"\n' and again == ["docker-compose.yml"]


def test_scopeweaver_npm_ci_fails_when_next_swc_binary_was_skipped(tmp_path):
    """Regression: npm skips an optional package that failed to download (the Next.js SWC binary) without an error; that defective layer is cached and every
    further attempt fails at `next build` ('Turbopack is not supported on this platform')."""
    d = tmp_path / "x"
    d.mkdir()
    upstream = "WORKDIR /src/web\nCOPY web/package*.json ./\nRUN npm ci\nCOPY web/ ./\n"
    (d / "Dockerfile").write_text(upstream)
    da.apply_patches(d, da.manifest("scopeweaver"))
    run = next(ln for ln in (d / "Dockerfile").read_text().splitlines() if ln.startswith("RUN npm ci"))
    assert "--fetch-retries=6" in run
    assert "&& node -e \"require.resolve('@next/swc-linux-' + process.arch + '-gnu')\"" in run, "binary check and npm ci must share one RUN so a layer without the binary is never cached"


def test_patch_cannot_escape_the_app_folder(tmp_path):
    d = tmp_path / "x"
    d.mkdir()
    (tmp_path / "victim").write_text("a")
    m = {"patches": [{"file": "../victim", "from": "a", "to": "b"}]}
    assert da.apply_patches(d, m) == ([], ["../victim"])
    assert (tmp_path / "victim").read_text() == "a"


# ---- hapus


def installed(w):
    da.install(args(), log=lambda m: None)
    w.containers = ("running\nrunning", "")


def test_remove_requires_installed_app(w):
    with pytest.raises(SystemExit):
        da.remove(args(), log=lambda m: None)


@pytest.mark.parametrize("fname", ["scopeweaver.conf", "scopeweaver.conf.disabled"])
def test_site_remove_also_removes_a_paused_site(tmp_path, monkeypatch, fname):
    """Regression: a paused site (.conf.disabled) was left behind when the app was removed, then showed up twice after it was installed again."""
    import labcli.core as core

    (tmp_path / "nginx/sites").mkdir(parents=True)
    (tmp_path / "nginx/sites" / fname).write_text("proxy_pass http://127.0.0.1:8787;")
    monkeypatch.setattr(core, "OPS", tmp_path)
    monkeypatch.setattr(da, "OPS", tmp_path)
    calls = []
    monkeypatch.setattr(da.subprocess, "run", lambda argv, **kw: calls.append(argv) or types.SimpleNamespace(returncode=0, stdout="", stderr=""))
    da.site_remove(da.manifest("scopeweaver"))
    assert calls and calls[0][1:] == ["site", "remove", "scopeweaver"]


def test_remove_keeps_data_by_default(w):
    installed(w)
    (w.www / "scopeweaver/data").mkdir()
    (w.www / "scopeweaver/data/x").write_text("penting")
    da.remove(args(), log=lambda m: None)
    d = w.www / "scopeweaver"
    down = [x for x in w.log if x[0] == "dk" and "down" in x][0]
    assert "-v" not in down
    assert (d / ".env").exists() and (d / "data/x").read_text() == "penting"
    assert not (w.sites / "scopeweaver.conf").exists()
    assert da.marker(d)["state"] == "removed"
    assert not [x for x in w.log if x[0] == "dk" and x[1] == "image"], "the images should be kept so that installing again is fast"


def test_remove_state_is_visible_in_status(w):
    installed(w)
    da.remove(args(), log=lambda m: None)
    st = da.status(da.manifest("scopeweaver"))
    assert st["state"] == "removed" and st["data_kept"] and st["running"] == 0 and st["site"] == ""


def test_remove_twice_is_harmless_and_needs_no_docker(w):
    installed(w)
    da.remove(args(), log=lambda m: None)
    w.docker_up = False
    da.remove(args(), log=lambda m: None)
    assert (w.www / "scopeweaver/.env").exists()


def test_delete_data_needs_yes_and_changes_nothing_without_it(w):
    installed(w)
    before = len(w.log)
    with pytest.raises(SystemExit):
        da.remove(args(delete_data=True), log=lambda m: None)
    assert len(w.log) == before and (w.www / "scopeweaver").exists()


def test_delete_data_removes_volumes_image_and_folder(w):
    installed(w)
    da.remove(args(delete_data=True, yes=True), log=lambda m: None)
    assert any(x[0] == "dk" and "down" in x and "-v" in x for x in w.log)
    assert any(x[0] == "dk" and x[1] == "image" for x in w.log)
    assert not (w.www / "scopeweaver").exists() and not (w.sites / "scopeweaver.conf").exists()


def test_delete_data_after_keep_data_removal_still_cleans_up(w):
    installed(w)
    da.remove(args(), log=lambda m: None)
    da.remove(args(delete_data=True, yes=True), log=lambda m: None)
    assert not (w.www / "scopeweaver").exists()


def test_delete_refuses_symlinked_or_foreign_folder(w, tmp_path):
    installed(w)
    d = w.www / "scopeweaver"
    real = tmp_path / "real"
    d.rename(real)
    d.symlink_to(real)
    with pytest.raises(SystemExit):
        da.remove(args(delete_data=True, yes=True), log=lambda m: None)
    assert real.exists()


def test_remove_needs_docker_when_containers_may_exist(w):
    installed(w)
    w.docker_up = False
    with pytest.raises(SystemExit):
        da.remove(args(), log=lambda m: None)
    assert da.marker(w.www / "scopeweaver")["state"] == "installed"


def test_reinstall_after_keep_data_reuses_env_and_checks_out_requested_ref(w):
    installed(w)
    env = (w.www / "scopeweaver/.env").read_text()
    da.remove(args(), log=lambda m: None)
    w.log.clear()
    da.install(args(ref="v0.9.2"), log=lambda m: None)
    assert (w.www / "scopeweaver/.env").read_text() == env, "the old database password must be used again, otherwise the data cannot be read"
    assert any(x[0] == "git" and "fetch" in x for x in w.log) and any(x[0] == "git" and "checkout" in x for x in w.log)
    assert da.marker(w.www / "scopeweaver")["ref"] == "v0.9.2" and da.marker(w.www / "scopeweaver")["state"] == "installed"


# ---- status


def test_status_not_installed_when_missing_or_foreign(w):
    m = da.manifest("scopeweaver")
    assert da.status(m)["state"] == "not_installed"
    (w.www / "scopeweaver").mkdir()
    assert da.status(m)["state"] == "not_installed"


def test_status_running_vs_stopped(w):
    installed(w)
    m = da.manifest("scopeweaver")
    assert da.status(m)["state"] == "running" and da.status(m)["site"] == "scopeweaver.lab"
    w.containers = ("exited\nexited", "")
    assert da.status(m)["state"] == "stopped"
    w.docker_up = False
    assert da.status(m)["state"] == "stopped" and da.status(m)["running"] == 0


def test_cli_list_and_versions_are_json(w, capsys):
    da.cmd_app(types.SimpleNamespace(act="list"))
    assert "scopeweaver" in [x["id"] for x in json.loads(capsys.readouterr().out)["apps"]]
    da.cmd_app(types.SimpleNamespace(act="versions", id="scopeweaver"))
    out = json.loads(capsys.readouterr().out)
    assert out["refs"][-1] == {"ref": "main", "kind": "branch"} and "current" in out


def test_malformed_ref_is_rejected_before_any_network_call(w):
    for bad in ("$(id)", "a b", "--upload-pack=x y", "../v0.9.6", ""):
        w.log.clear()
        with pytest.raises(SystemExit):
            da.install(args(ref=bad), log=lambda m: None)
        assert not [x for x in w.log if x[0] == "git"], f"ref {bad!r} harus ditolak sebelum menghubungi GitHub"


def test_delete_re_checks_folder_even_if_app_dir_is_fooled(w, tmp_path, monkeypatch):
    """Second layer before rmtree: a folder outside wwwroot must never be deleted, whatever app_dir returns."""
    installed(w)
    outside = tmp_path / "bukan-wwwroot" / "scopeweaver"
    outside.mkdir(parents=True)
    (outside / "penting").write_text("x")
    (w.www / "scopeweaver").rename(tmp_path / "moved")
    monkeypatch.setattr(da, "app_dir", lambda m: outside)
    monkeypatch.setattr(da, "status", lambda m: {"state": "removed"})
    with pytest.raises(SystemExit):
        da.remove(args(delete_data=True, yes=True), log=lambda m: None)
    assert (outside / "penting").exists()


def test_install_always_rebuilds_the_image_so_recorded_version_matches_what_runs(w):
    da.install(args(), log=lambda m: None)
    ups = [x for x in w.log if x[0] == "dk" and "up" in x]
    assert ups and all("--build" in x for x in ups), "without --build the old image is reused even though the code version changed"
