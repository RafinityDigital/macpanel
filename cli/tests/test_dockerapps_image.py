"""Docker app catalog, kind `image` (built-in compose, ready-made images). Docker, nginx, and the network are replaced by fakes."""

import json
import re
import types
from pathlib import Path

import pytest
from labcli import dockerapps as da
from labcli.catalogsrc import CATEGORIES, ENV_RE, REF_RE

IMAGE_IDS = sorted(i for i, m in da.builtin_manifests().items() if m["kind"] == "image")


class R:
    def __init__(self, out="", rc=0, err=""):
        self.stdout, self.returncode, self.stderr = out, rc, err


class World:
    def __init__(self, tmp):
        self.www = tmp / "wwwroot"
        self.www.mkdir()
        self.sites = tmp / "sites"
        self.sites.mkdir()
        self.log, self.up_fail, self.http_ok, self.policy = [], 0, True, []
        self.free, self.running = 100.0, 0

    def dk(self, *a, stream=False, timeout=0, check=False):
        self.log.append(("dk", *a))
        if "up" in a:
            if self.up_fail:
                self.up_fail -= 1
                return 1
            self.running = 1
            return 0
        if "down" in a:
            self.running = 0
            return 0
        if a[0] == "ps":
            return R("running\n" * self.running)
        return R()


@pytest.fixture
def w(tmp_path, monkeypatch):
    w = World(tmp_path)
    monkeypatch.setattr(da, "www", lambda: w.www)
    monkeypatch.setattr(da, "OPS", tmp_path)
    (tmp_path / "nginx").mkdir()
    (tmp_path / "nginx/sites").symlink_to(w.sites)
    monkeypatch.setattr(da.dkr, "dk", w.dk)
    monkeypatch.setattr(da.dkr, "running", lambda: True)
    monkeypatch.setattr(da.dkr, "need_running", lambda: None)
    monkeypatch.setattr(da.dkr, "compose_cfg", lambda d, f: {})
    monkeypatch.setattr(da.dkr, "policy_errors", lambda cfg, own=None: list(w.policy))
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


def a(**kw):
    return types.SimpleNamespace(**{"id": "mailpit", "ref": "v1.34.1", "delete_data": False, "yes": False, "accept_unverified": False, **kw})


# ---- contents of the built-in catalog: rules that must hold for ALL apps


def test_catalog_has_the_planned_apps():
    assert {"uptime-kuma", "gitea", "mailpit", "pgadmin", "phpmyadmin", "redisinsight", "vaultwarden", "n8n", "adguard-home", "rustfs"} <= set(IMAGE_IDS)


@pytest.mark.parametrize("i", IMAGE_IDS)
def test_every_image_manifest_is_wellformed(i):
    m = da.builtin_manifests()[i]
    assert m["id"] == i and m["dir"] == i and m["site"] and 1024 <= m["port"] <= 65535
    assert m["category"] in CATEGORIES and m["ram_mb"] > 0 and m["desc"].strip() and m["name"].strip()
    assert m["tags"] and all(REF_RE.match(t) for t in m["tags"])
    assert all(ln.startswith("#") or ENV_RE.match(ln) for ln in m["env"])
    assert m["verified"] is True and m["source"] == "builtin"
    assert re.fullmatch(r"(/[A-Za-z0-9._~/-]{0,100})?", m.get("open_path", "")) and ".." not in m.get("open_path", "")
    assert (Path(m["_dir"]) / f"{i}.compose.yml").is_file()


def test_ports_and_sites_are_unique_across_the_catalog():
    ms = [m for m in da.builtin_manifests().values() if m["kind"] == "image"]
    assert len({m["port"] for m in ms}) == len(ms)
    assert len({m["site"] for m in ms}) == len(ms)
    assert len({m["dir"] for m in ms}) == len(ms)


@pytest.mark.parametrize("i", IMAGE_IDS)
def test_every_compose_template_obeys_the_security_policy_statically(i):
    m = da.builtin_manifests()[i]
    text = da.render_compose(m, m["tags"][0])
    assert not re.search(r"\{(tag|port|tld|tz)\}", text), "all placeholders must be filled in"
    assert "image:" in text and m["tags"][0] in text
    ports = re.findall(r"^\s*-\s*\"([^\"]+)\"\s*$", text, re.M)
    published = [p for p in ports if re.match(r"^[0-9a-fA-F.:]*\d+:\d+", p)]
    assert published, "an app without a port cannot be opened through a site"
    assert all(p.startswith("127.0.0.1:") for p in published), f"port harus diikat ke 127.0.0.1: {published}"
    assert str(m["port"]) in " ".join(published)
    for bad in ("privileged", "docker.sock", "network_mode", "cap_add", "devices:", "pid:", "0.0.0.0", "unconfined"):
        assert bad not in text, bad
    assert not re.search(r"^\s*-\s*(/|~|\.\.)[^:]*:", text, re.M), "there must be no bind mount outside wwwroot"
    assert "restart: unless-stopped" in text


@pytest.mark.parametrize("zone", ["Europe/Berlin", "America/Argentina/Ushuaia", "UTC"])
def test_scheduled_apps_follow_the_time_zone_of_this_mac(zone, tmp_path, monkeypatch):
    link = tmp_path / "localtime"
    link.symlink_to(f"/var/db/timezone/zoneinfo/{zone}")
    monkeypatch.setattr(da, "LOCALTIME", str(link))
    text = da.render_compose(da.manifest("n8n"), "1.114.4")
    assert f"GENERIC_TIMEZONE={zone}\n" in text and f" TZ={zone}\n" in text


def test_unreadable_time_zone_falls_back_to_utc(tmp_path, monkeypatch):
    monkeypatch.setattr(da, "LOCALTIME", str(tmp_path / "tidak-ada"))
    assert da.mac_tz() == "UTC"


@pytest.mark.parametrize("i", IMAGE_IDS)
def test_no_catalog_app_carries_a_fixed_time_zone(i):
    text = (da.MANIFESTS / f"{i}.compose.yml").read_text() + "\n".join(da.builtin_manifests()[i]["env"])
    assert not re.search(r"(TZ|TIMEZONE)\s*[=:]\s*[\"']?[A-Z]", text), "use {tz}: schedules in that app follow the clock of the user's Mac"


@pytest.mark.parametrize("i", IMAGE_IDS)
def test_secrets_are_random_and_never_hardcoded(i):
    m = da.builtin_manifests()[i]
    for ln in m["env"]:
        k = ln.split("=", 1)[0].upper() if "=" in ln else ""
        is_id = "ACCESS_KEY" in k or k.endswith("_USER") or k.endswith("_EMAIL")  # account identifiers, not secrets
        if not is_id and any(x in k for x in ("PASSWORD", "TOKEN", "KEY", "SECRET")):
            assert ln.split("=", 1)[1] == "{random}", f"{i}: {k} harus acak"


# ---- pasang


def test_install_writes_rendered_compose_env_site_and_marker(w):
    da.install(a())
    d = w.www / "mailpit"
    comp = (d / "docker-compose.yml").read_text()
    assert "axllent/mailpit:v1.34.1" in comp and "127.0.0.1:8803:8025" in comp and "{tag}" not in comp
    assert (d / ".macpanel-app.json").exists() and json.loads((d / ".macpanel-app.json").read_text())["state"] == "installed"
    assert (w.sites / "mail.conf").exists()
    assert ("dk", "compose") == w.log[0][:2] and "up" in w.log[0] and "--pull" in w.log[0]
    assert da.status(da.manifest("mailpit"))["state"] == "running"


def test_env_secrets_are_random_per_install_and_private(w):
    da.install(a(id="rustfs", ref="1.0.7"))
    env = (w.www / "rustfs" / ".env").read_text()
    pw = re.search(r"RUSTFS_SECRET_KEY=(\w+)", env).group(1)
    assert len(pw) >= 32 and "{random}" not in env
    assert oct((w.www / "rustfs" / ".env").stat().st_mode & 0o777) == "0o600"
    da.remove(a(id="rustfs", ref="1.0.7"))
    da.remove(a(id="rustfs", ref="1.0.7", delete_data=True, yes=True))
    da.install(a(id="rustfs", ref="1.0.7"))
    assert re.search(r"RUSTFS_SECRET_KEY=(\w+)", (w.www / "rustfs" / ".env").read_text()).group(1) != pw


def test_existing_env_is_never_overwritten(w):
    da.install(a())
    (w.www / "mailpit" / ".env").write_text("KEEP=1\n")
    da.remove(a())
    da.install(a())
    assert (w.www / "mailpit" / ".env").read_text() == "KEEP=1\n"


def test_ref_must_be_in_the_manifest_list(w):
    for bad in ("latest", "v9.9.9", "main", "../x", "", "v1.34.1; rm -rf /"):
        with pytest.raises(SystemExit):
            da.install(a(ref=bad))
    assert not (w.www / "mailpit").exists() and w.log == []


def test_each_listed_tag_is_installable_and_refs_come_from_the_manifest(w):
    m = da.manifest("mailpit")
    assert [r["ref"] for r in da.refs(m)] == m["tags"]
    assert all(r["kind"] == "tag" for r in da.refs(m))
    assert not any(x[0] == "git" for x in w.log)


def test_policy_violation_blocks_the_start(w):
    w.policy = ["port 1025 harus diikat ke 127.0.0.1"]
    with pytest.raises(SystemExit):
        da.install(a())
    assert not any("up" in x for x in w.log if x[0] == "dk")


def test_failed_pull_is_retried_then_succeeds(w):
    w.up_fail = 2
    da.install(a())
    assert sum(1 for x in w.log if x[0] == "dk" and "up" in x) == 3


def test_pull_failing_every_time_gives_up_with_a_clear_error(w):
    w.up_fail = 99
    with pytest.raises(SystemExit):
        da.install(a())
    assert sum(1 for x in w.log if x[0] == "dk" and "up" in x) == da.RETRIES


def test_app_not_answering_is_reported_as_failure(w):
    w.http_ok = False
    with pytest.raises(SystemExit):
        da.install(a())


def test_foreign_nonempty_folder_is_not_overwritten(w):
    d = w.www / "mailpit"
    d.mkdir()
    (d / "milik-orang-lain.txt").write_text("jangan disentuh")
    with pytest.raises(SystemExit):
        da.install(a())
    assert (d / "milik-orang-lain.txt").read_text() == "jangan disentuh" and not (d / "docker-compose.yml").exists()


def test_installing_twice_is_refused(w):
    da.install(a())
    with pytest.raises(SystemExit):
        da.install(a())


def test_low_disk_is_refused_before_anything_is_written(w):
    w.free = 0.5
    with pytest.raises(SystemExit):
        da.install(a())
    assert not (w.www / "mailpit").exists()


def test_unverified_app_needs_explicit_acceptance(w, monkeypatch):
    m = dict(da.manifest("mailpit"), verified=False, source="komunitas")
    monkeypatch.setattr(da, "manifest", lambda i: m)
    with pytest.raises(SystemExit):
        da.install(a())
    assert not (w.www / "mailpit").exists()
    da.install(a(accept_unverified=True))
    assert (w.www / "mailpit" / "docker-compose.yml").exists()


def test_verified_app_ignores_the_unverified_flag_requirement(w):
    da.install(a(accept_unverified=False))
    assert da.status(da.manifest("mailpit"))["state"] == "running"


# ---- status and removal


def test_open_path_is_exposed_for_apps_whose_root_is_not_the_ui(w):
    assert da.status(da.manifest("rustfs"))["open_path"] == "/rustfs/console/index.html"
    assert da.status(da.manifest("gitea"))["open_path"] == ""


def test_status_exposes_catalog_fields_for_the_ui(w):
    s = da.status(da.manifest("n8n"))
    assert s["kind"] == "image" and s["category"] == "productivity" and s["ram_mb"] > 0 and s["verified"] is True and s["source"] == "builtin" and s["notes"]
    assert s["state"] == "not_installed" and s["site"] == "" and s["ref"] == ""


def test_remove_keeps_data_by_default(w):
    da.install(a())
    da.remove(a())
    down = [x for x in w.log if x[0] == "dk" and "down" in x][-1]
    assert "-v" not in down and "--rmi" not in down
    assert da.status(da.manifest("mailpit"))["state"] == "removed" and (w.www / "mailpit").is_dir()
    assert not (w.sites / "mail.conf").exists()


def test_remove_with_data_deletes_volumes_images_and_folder(w):
    da.install(a())
    da.remove(a(delete_data=True, yes=True))
    down = [x for x in w.log if x[0] == "dk" and "down" in x][-1]
    assert "-v" in down and "--rmi" in down and "all" in down
    assert not (w.www / "mailpit").exists()


def test_remove_with_data_without_yes_is_refused(w):
    da.install(a())
    with pytest.raises(SystemExit):
        da.remove(a(delete_data=True))
    assert (w.www / "mailpit").is_dir() and not any("down" in x for x in w.log if x[0] == "dk")


def test_reinstall_after_remove_reuses_data_and_env(w):
    da.install(a(id="vaultwarden", ref="1.37.5"))
    env = (w.www / "vaultwarden" / ".env").read_text()
    da.remove(a(id="vaultwarden"))
    da.install(a(id="vaultwarden", ref="1.37.4"))
    assert (w.www / "vaultwarden" / ".env").read_text() == env
    assert "vaultwarden/server:1.37.4" in (w.www / "vaultwarden" / "docker-compose.yml").read_text()


# ---- tinjau


def test_inspect_summarises_what_will_run(w, monkeypatch):
    cfg = {"services": {"app": {"image": "axllent/mailpit:v1.34.1", "ports": [{"host_ip": "127.0.0.1", "published": "8803", "target": 8025}], "volumes": [{"source": "data", "target": "/data"}]}}}
    monkeypatch.setattr(da.dkr, "compose_cfg", lambda d, f: cfg)
    r = da.inspect_app(da.manifest("mailpit"))
    assert r["services"] == [{"name": "app", "image": "axllent/mailpit:v1.34.1", "ports": ["127.0.0.1:8803->8025"], "volumes": ["data:/data"]}]
    assert r["verified"] is True and r["policy_errors"] == [] and r["env_names"] == []


def test_policy_is_limited_to_the_app_folder(w, monkeypatch):
    """Without this folder, a compose file from the catalog could mount all of wwwroot, that is the code and .env of every site."""
    seen = []
    monkeypatch.setattr(da.dkr, "policy_errors", lambda cfg, own=None: seen.append(own) or [])
    da.inspect_app(da.manifest("mailpit"))
    d = w.www / "mailpit"
    d.mkdir()
    (d / "docker-compose.yml").write_text("x")
    da.compose_up_image(d, log=lambda s: None)
    da.compose_up(d, log=lambda s: None)
    assert seen[0] is not None and seen[0] != w.www and seen[1:] == [d.resolve(), d.resolve()]


def test_inspect_reports_policy_errors_and_env_names_not_values(w, monkeypatch):
    w.policy = ["x: privileged tidak diizinkan"]
    r = da.inspect_app(da.manifest("rustfs"))
    assert r["policy_errors"] == w.policy and r["env_names"] == ["RUSTFS_ACCESS_KEY", "RUSTFS_SECRET_KEY"]
    assert "{random}" not in json.dumps(r)


def test_install_can_be_repeated_after_a_failed_download(w):
    """The message is "run it again, the progress is kept", but a folder without a marker used to be taken for someone else's and refused forever."""
    w.up_fail = da.RETRIES
    with pytest.raises(SystemExit):
        da.install(a())
    env = (w.www / "mailpit/.env").read_text() if (w.www / "mailpit/.env").exists() else None
    da.install(a())
    assert da.status(da.manifest("mailpit"))["state"] == "running" and da.marker(w.www / "mailpit")["state"] == "installed"
    assert env is None or (w.www / "mailpit/.env").read_text() == env


def test_install_can_be_repeated_after_the_site_step_failed(w, monkeypatch):
    ok = da.site_add
    monkeypatch.setattr(da, "site_add", lambda m: da.die("nginx menolak"))
    with pytest.raises(SystemExit):
        da.install(a())
    monkeypatch.setattr(da, "site_add", ok)
    da.install(a())
    assert da.marker(w.www / "mailpit")["state"] == "installed"


def test_slow_git_is_a_normal_failure_not_a_crash(monkeypatch):
    from labcli import catalogsrc

    def slow(cmd, **kw):
        raise da.subprocess.TimeoutExpired(cmd, kw["timeout"])

    monkeypatch.setattr(da.subprocess, "run", slow)
    for g in (da.git, catalogsrc._git):
        r = g("clone", "x", timeout=5)
        assert r.returncode and "5 detik" in r.stderr
