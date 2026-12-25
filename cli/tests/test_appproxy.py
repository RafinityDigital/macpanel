"""Tests of the WARP proxy for Docker apps: value validation (against SQL injection), save/restore the old proxy, WARP requirements, restart. Fake Docker."""

import re
import subprocess

import pytest
from labcli import appproxy as A
from labcli.warp import WarpError

M = {"id": "scopeweaver", "name": "ScopeWeaver", "dir": "scopeweaver", "proxy": {"kind": "pg_setting", "service": "postgres", "app_service": "scopeweaver", "key": "global_proxy"}}


class FakeDocker:
    def __init__(self, value="", running=True, pg_state="running", reachable=True):
        self.value, self.pg_state, self.reachable_ok = value, pg_state, reachable
        self.sql, self.restarts, self.calls = [], [], []
        self.docker_up = running

    def __call__(self, args, input=None, timeout=30):
        self.calls.append(args)
        ok = lambda out="", rc=0: subprocess.CompletedProcess(args, rc, out, "")  # noqa: E731
        if args[0] == "ps":
            svc = next(a for a in args if a.startswith("label=com.docker.compose.service=")).split("=", 2)[2]
            return ok(f"{M['dir']}-{svc}-1|{self.pg_state if svc == 'postgres' else 'running'}\n")
        if args[0] == "exec":
            self.sql.append(input)
            if input.startswith("SELECT"):
                return ok(self.value + "\n")
            mt = re.search(r"VALUES \('global_proxy', '([^']*)'\)", input)
            self.value = mt.group(1)
            return ok("INSERT 0 1\n")
        if args[0] == "inspect":
            return ok("postgres:16\n")
        if args[0] == "run":
            return ok("", 0 if self.reachable_ok else 1)
        if args[0] == "restart":
            self.restarts.append(args[1])
            return ok(args[1])
        raise AssertionError(f"perintah docker tak terduga: {args}")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    f = FakeDocker()
    monkeypatch.setattr(A, "_dk", f)
    monkeypatch.setattr(A, "STATE", tmp_path / "apps.json")
    monkeypatch.setattr(A.da, "manifest", lambda i: M)
    monkeypatch.setattr(A.da, "manifests", lambda: {"scopeweaver": M})
    monkeypatch.setattr(A.da, "app_dir", lambda m: tmp_path)
    monkeypatch.setattr(A.da, "status", lambda m: {"state": "running"})
    monkeypatch.setattr(A.dkr, "running", lambda: f.docker_up)
    (tmp_path / ".env").write_text("POSTGRES_USER=scopeweaver\nPOSTGRES_DB=scopeweaver\nPOSTGRES_PASSWORD=rahasia-jangan-bocor\n")
    warp = {"proxy_alive": True, "proxy_port": 40000}
    monkeypatch.setattr(A, "egress_info", lambda *a, **k: warp)
    return f, warp, tmp_path


def test_spec_only_accepts_a_wellformed_pg_setting():
    assert A.spec(M)
    for bad in (
        {},
        {"proxy": "x"},
        {"proxy": {"kind": "env"}},
        {"proxy": {"kind": "pg_setting", "service": "pg;drop", "app_service": "a", "key": "k"}},
        {"proxy": {"kind": "pg_setting", "service": "postgres", "app_service": "a"}},
    ):
        assert A.spec({**M, **bad} if "proxy" not in bad else {**M, "proxy": bad["proxy"]}) is None or bad == {}
    assert A.spec({"id": "x"}) is None


def test_mask_never_shows_credentials():
    m = A.mask("socks5://user:p4ss@proxy.example:1080")
    assert m == {"shown": "socks5://proxy.example:1080", "login": True} and "p4ss" not in str(m) and "user" not in m["shown"]
    assert A.mask("") == {"shown": "", "login": False}


@pytest.mark.parametrize(
    "evil",
    [
        "socks5://host.docker.internal:40000'; DROP TABLE settings;--",
        "socks5://evil.example:40000",
        "http://host.docker.internal:40000",
        "socks5://host.docker.internal:",
        "socks5://host.docker.internal:40000\n",
        "socks5://host.docker.internal:40000 ",
        "x' OR '1'='1",
    ],
)
def test_write_value_rejects_anything_but_the_exact_pattern(env, evil):
    f, _, _ = env
    with pytest.raises(WarpError):
        A.write_value(M, "scopeweaver-postgres-1", evil)
    assert f.sql == [], "an invalid value must not reach the database"


def test_restore_value_only_returns_sql_safe_previous_values():
    assert A.restore_value({"prev": "http://proxy.kantor:8080"}) == "http://proxy.kantor:8080"
    assert A.restore_value({"prev": "socks5://u:p@h:1"}) == "socks5://u:p@h:1"
    for bad in ("http://x'; DROP--", "ftp://x", "http://a b", "http://x\\y", "http://x;y", "", None):
        assert A.restore_value({"prev": bad}) == ""
    assert A.restore_value(None) == "" and A.restore_value({}) == ""


def test_on_writes_exact_value_then_restarts_app_container(env):
    f, _, _ = env
    assert A.app_set("scopeweaver", True) == "menyala"
    assert f.value == "socks5://host.docker.internal:40000" and f.restarts == ["scopeweaver-scopeweaver-1"]
    last = f.sql[-1]
    assert "INSERT INTO settings(key, value) VALUES ('global_proxy', 'socks5://host.docker.internal:40000') ON CONFLICT (key) DO UPDATE" in last


def test_on_requires_live_warp_proxy_and_container_reachability_before_touching_anything(env):
    f, warp, _ = env
    warp["proxy_alive"] = False
    with pytest.raises(WarpError, match="belum melayani"):
        A.app_set("scopeweaver", True)
    warp["proxy_alive"], f.reachable_ok = True, False
    with pytest.raises(WarpError, match="tidak terjangkau"):
        A.app_set("scopeweaver", True)
    assert f.value == "" and f.restarts == [] and not [s for s in f.sql if s.startswith("INSERT")]


def test_on_requires_docker_and_database_running(env):
    f, _, _ = env
    f.docker_up = False
    with pytest.raises(WarpError, match="Docker belum berjalan"):
        A.app_set("scopeweaver", True)
    f.docker_up, f.pg_state = True, "exited"
    with pytest.raises(WarpError, match="database aplikasi belum berjalan"):
        A.app_set("scopeweaver", True)


def test_on_twice_is_idempotent_and_does_not_restart_again(env):
    f, _, _ = env
    A.app_set("scopeweaver", True)
    assert A.app_set("scopeweaver", True) == "sudah menyala" and len(f.restarts) == 1


def test_users_own_proxy_is_saved_and_restored_on_off(env):
    f, _, _ = env
    f.value = "http://proxy.kantor:8080"
    A.app_set("scopeweaver", True)
    assert f.value.startswith("socks5://host.docker.internal")
    A.app_set("scopeweaver", False)
    assert f.value == "http://proxy.kantor:8080", "the user's own proxy must come back exactly as it was"
    assert A.load_state() == {}


def test_off_without_ours_never_touches_a_foreign_proxy(env):
    f, _, _ = env
    f.value = "http://proxy.kantor:8080"
    assert A.app_set("scopeweaver", False) == "tidak ada yang perlu dikembalikan"
    assert f.value == "http://proxy.kantor:8080" and f.restarts == []


def test_app_turned_on_under_another_connection_is_still_ours_and_can_be_turned_off(env):
    """Regression: after the active connection changed, the app was taken to use 'another proxy' and could not be turned off from the panel."""
    f, act, _ = env
    f.value = "http://proxy.kantor:8080"
    A.app_set("scopeweaver", True)
    act["proxy_port"] = 40100
    s = A.app_status(M, probe=False)
    assert s["uses_warp"] and not s["other"] and s["reachable"] is None
    A.app_set("scopeweaver", True)
    assert f.value.endswith(":40100") and A.load_state()["scopeweaver"]["prev"] == "http://proxy.kantor:8080", "the panel's value is not the user's old proxy"
    act.update(proxy_port=0, proxy_alive=False, source=None)
    with pytest.raises(WarpError, match="belum ada koneksi yang dipilih"):
        A.app_set("scopeweaver", True)
    assert A.app_set("scopeweaver", False) == "dimatikan" and f.value == "http://proxy.kantor:8080"


def test_off_restores_to_empty_when_there_was_nothing_before(env):
    f, _, _ = env
    A.app_set("scopeweaver", True)
    A.app_set("scopeweaver", False)
    assert f.value == "" and len(f.restarts) == 2


def test_status_reports_masked_value_and_flags(env):
    f, _, _ = env
    s = A.app_status(M)
    assert s["available"] and not s["uses_warp"] and not s["other"] and s["reachable"] is True and s["value"] == ""
    f.value = "socks5://u:pw@x.example:1080"
    s = A.app_status(M)
    assert s["other"] and not s["uses_warp"] and s["login"] and "pw" not in str(s)
    f.value = "socks5://host.docker.internal:40000"
    assert A.app_status(M)["uses_warp"]


def test_status_degrades_gracefully(env):
    f, warp, _ = env
    f.docker_up = False
    s = A.app_status(M)
    assert s["available"] is False and "Docker" in s["reason"]
    f.docker_up, warp["proxy_alive"] = True, False
    assert A.app_status(M)["reachable"] is None, "without the WARP proxy there is nothing to test"


def test_db_identifiers_must_look_like_identifiers(env):
    _, _, d = env
    (d / ".env").write_text("POSTGRES_USER=a;b\nPOSTGRES_DB=x\n")
    with pytest.raises(WarpError, match=".env"):
        A.read_value(M)


def test_unsupported_app_is_refused(env, monkeypatch):
    monkeypatch.setattr(A.da, "manifests", lambda: {"lain": {"id": "lain", "name": "Lain", "dir": "lain"}})
    with pytest.raises(WarpError, match="tidak mendukung"):
        A.app_set("lain", True)


# ---------------------------------------------------------------- the app's container refuses to restart


def no_restart(f, monkeypatch):
    """The value in the database has changed, but the app still runs with the old value: it only reads it at start."""

    def dk(args, input=None, timeout=30):
        if args[0] == "restart":
            return subprocess.CompletedProcess(args, 1, "", "Cannot restart container")
        return f(args, input, timeout)

    monkeypatch.setattr(A, "_dk", dk)


@pytest.mark.parametrize("before", ["", "http://proxy.kantor:8080"])
def test_a_failed_restart_when_turning_on_is_not_remembered_as_on(env, monkeypatch, before):
    """The next attempt used to answer "already on" without a restart, although the app still contacted its targets directly, with the real IP."""
    f, _, _ = env
    f.value = before
    with monkeypatch.context() as m:
        no_restart(f, m)
        with pytest.raises(WarpError, match="restart"):
            A.app_set("scopeweaver", True)
    assert f.value == before and A.load_state() == {}
    assert A.app_set("scopeweaver", True) == "menyala" and f.restarts
    A.app_set("scopeweaver", False)
    assert f.value == before


def test_a_failed_restart_when_turning_off_can_be_tried_again(env, monkeypatch):
    f, _, _ = env
    f.value = "http://proxy.kantor:8080"
    A.app_set("scopeweaver", True)
    with monkeypatch.context() as m:
        no_restart(f, m)
        with pytest.raises(WarpError, match="restart"):
            A.app_set("scopeweaver", False)
    assert A.app_status(M, probe=False)["uses_warp"], "the app really does still use the proxy"
    n = len(f.restarts)
    assert A.app_set("scopeweaver", False) == "dimatikan" and len(f.restarts) == n + 1
    assert f.value == "http://proxy.kantor:8080"


def test_a_proxy_that_cannot_be_put_back_is_never_replaced(env):
    """The user's proxy password has characters outside the pattern: the value used to be overwritten, and turning the proxy off then silently emptied it."""
    f, _, _ = env
    f.value = "http://andi:p$w#1@proxy.kantor:8080"
    with pytest.raises(WarpError, match="tidak bisa dikembalikan"):
        A.app_set("scopeweaver", True)
    assert f.value == "http://andi:p$w#1@proxy.kantor:8080" and f.restarts == []
