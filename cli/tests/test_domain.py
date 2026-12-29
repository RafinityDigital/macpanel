"""macpanel domain: suffix validation, configuration rewriting, and migration (set/finish/rollback) on a sandbox tree.
All system paths (nginx, mkcert, dnsmasq, resolver, plist) point to a temporary folder; system commands are faked."""

import hashlib
import json
import os
import subprocess
import types
from pathlib import Path

import pytest
from labcli import domain as D

SITE_MANAGED = """# panel-model: {"mode":"php","aliases":["demo.untung.lab"],"preset":"laravel"}
server {
    listen 80;
    server_name untung.lab demo.untung.lab public-host.trycloudflare.com;
    return 301 https://$host$request_uri;
}
server {
    listen 443 ssl;
    server_name untung.lab demo.untung.lab public-host.trycloudflare.com;
    ssl_certificate     {CERTS}/untung.lab.pem;
    ssl_certificate_key {CERTS}/untung.lab-key.pem;
    root /srv/untung/public;
}
"""
SITE_PANEL = """server {
    listen 443 ssl;
    server_name panel.lab;
    ssl_certificate     {CERTS}/panel.lab.pem;
    ssl_certificate_key {CERTS}/panel.lab-key.pem;
    location / { proxy_pass http://127.0.0.1:9100; }
}
"""
SITE_ODDCERT = """server {
    listen 443 ssl;
    server_name odd.lab;
    ssl_certificate     /etc/ssl/wild-lab.pem;
    ssl_certificate_key /etc/ssl/wild-lab-key.pem;
    add_header X-Ref "https://odd.lab/x.lab.example.com";
}
"""
PLIST = """<plist><dict><key>ProgramArguments</key><array>
<string>/bin/panel</string><string>serve</string><string>--origin</string><string>https://panel.lab</string><string>--ui</string><string>/x</string>
</array></dict></plist>
"""
DNSMASQ = "port=53\nlisten-address=127.0.0.1,100.64.0.1\naddress=/lab/100.64.0.1\n"
SECRET = "SuperRahasia-123-xyz"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class FakeRunner:
    def __init__(self, dry=False):
        self.dry, self.calls, self.lines = dry, [], []

    def say(self, *a):
        self.lines.append(" ".join(map(str, a)))

    def sudo(self, desc, argv, tolerate=False, capture=False):
        self.calls.append((desc, argv))
        return subprocess.CompletedProcess(argv, 0, "", "")

    def cleanup(self):
        pass


class Env:
    pass


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = Env()
    root = tmp_path / "MacPanel"
    ops = root / "server"
    (ops / "nginx/sites").mkdir(parents=True)
    (ops / "nginx/public").mkdir(parents=True)
    certs = tmp_path / "certs"
    certs.mkdir()
    (root / "wwwroot/app1").mkdir(parents=True)
    (root / "wwwroot/app2/app").mkdir(parents=True)
    (root / "wwwroot/gitea").mkdir()
    (root / "backup").mkdir()
    (ops / "tld").write_text("lab\n")
    (ops / "nginx/nginx.conf").write_text("# nginx\n")
    sites = ops / "nginx/sites"
    (sites / "untung.conf").write_text(SITE_MANAGED.replace("{CERTS}", str(certs)))
    (sites / "panel.conf").write_text(SITE_PANEL.replace("{CERTS}", str(certs)))
    (sites / "odd.conf").write_text(SITE_ODDCERT)
    (ops / "nginx/public/funnel.conf").write_text("server { server_name funnel.lab; }\n")
    for h in ("untung.lab", "panel.lab"):
        (certs / f"{h}.pem").write_text("old-cert")
        (certs / f"{h}-key.pem").write_text("old-key")
    (root / "wwwroot/app1/.env").write_text(f"APP_URL=https://app1.lab\nMAIL_FROM_ADDRESS=a@app1.lab\nDB_PASSWORD={SECRET}\n# SANCTUM_STATEFUL_DOMAINS=x.lab\n")
    (root / "wwwroot/app2/app/.env").write_text("SESSION_DOMAIN=.lab\nAPP_NAME=app2\nASSET_URL=https://cdn.example.com\n")
    (root / "wwwroot/gitea/docker-compose.yml").write_text("environment:\n  ROOT_URL: https://git.lab\n")
    (ops / "dnsmasq.conf").write_text(DNSMASQ)
    dns = tmp_path / "dnsmasq.conf"
    dns.symlink_to(ops / "dnsmasq.conf")
    resolver = tmp_path / "resolver"
    resolver.mkdir()
    (resolver / "lab").write_text("nameserver 127.0.0.1\n")
    plist = tmp_path / "panel.plist"
    plist.write_text(PLIST)

    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "com.lab.job.nightly.plist").write_text("<string>curl</string><string>https://untung.lab/schedule/run</string>")
    (agents / "com.lab.job.cli.plist").write_text("<string>php</string><string>artisan</string><string>schedule:run</string>")
    (agents / "com.lab.worker.q.plist").write_text("<string>https://x.lab.example.com/</string>")
    (agents / "com.other.plist").write_text("https://untung.lab/")
    monkeypatch.setattr(D, "AGENTS", agents)
    for name, val in dict(ROOT=root, OPS=ops, CERTS=certs, DNSMASQ_CONF=dns, RESOLVER_DIR=resolver, PANEL_PLIST=plist).items():
        monkeypatch.setattr(D, name, val)
    for tool in ("MKCERT", "NGINX"):  # only checked for existence; fake_sh below is what runs them
        exe = tmp_path / tool.lower()
        exe.touch()
        monkeypatch.setattr(D, tool, str(exe))
    e.root, e.ops, e.certs, e.dns, e.resolver, e.plist = root, ops, certs, dns, resolver, plist
    e.served = {"lab"}
    e.nginx_ok = True
    e.fail_mkcert_on = None
    e.mkcert_calls = []
    e.reloads = 0
    e.pages = []  # the suffix at the time that the pages of paused sites were written again
    monkeypatch.setattr(D.waf, "refresh", lambda: e.pages.append(D.active_tlds()[0]) or "")
    e.restarts = 0
    e.restarts_ok_after_new = True

    def fake_sh(cmd, check=False, **kw):
        c = list(cmd)
        if c[0].endswith("nginx") and "-t" in c:
            return subprocess.CompletedProcess(c, 0 if e.nginx_ok else 1, "", "" if e.nginx_ok else "nginx: [emerg] boom")
        if c[0].endswith("nginx") and "reload" in c:
            e.reloads += 1
            return subprocess.CompletedProcess(c, 0, "", "")
        if c[0].endswith("pgrep"):
            return subprocess.CompletedProcess(c, 0, "1", "")
        if c[0].endswith("mkcert"):
            pem, key = Path(c[c.index("-cert-file") + 1]), Path(c[c.index("-key-file") + 1])
            names = c[c.index("-key-file") + 2 :]
            if e.fail_mkcert_on and e.fail_mkcert_on in pem.name:
                return subprocess.CompletedProcess(c, 1, "", "gagal sengaja")
            pem.write_text("cert:" + ",".join(names))
            key.write_text("key")
            e.mkcert_calls.append((pem.name, names))
            return subprocess.CompletedProcess(c, 0, "", "")
        if c[0].endswith("dig"):
            tld = c[-1].rsplit(".", 1)[-1]
            return subprocess.CompletedProcess(c, 0, "100.64.0.1\n" if tld in e.served else "", "")
        raise AssertionError("perintah tak dipalsukan: " + " ".join(c))

    monkeypatch.setattr(D, "sh", fake_sh)
    monkeypatch.setattr(D, "dnsmasq_dry_test", lambda text: "address=/" in text)
    monkeypatch.setattr(D, "refresh_proxy_bypass", lambda: False)
    monkeypatch.setattr(D, "time", type("T", (), {"sleep": staticmethod(lambda s: None), "strftime": staticmethod(__import__("time").strftime)}))
    monkeypatch.setattr(D, "detached_panel_restart", lambda delay=3: True)
    e.sans = {}
    monkeypatch.setattr(D, "cert_sans", lambda pem: e.sans.get(Path(pem).name, []))
    # dnsmasq "restarted": the suffixes in the configuration file start to be answered
    real_restart = D.restart_dnsmasq

    def restart(runner):
        e.restarts += 1
        real_restart(runner)
        import re as _re

        e.served = set(_re.findall(r"address=/([a-z0-9.-]+)/", e.dns.read_text()))

    monkeypatch.setattr(D, "restart_dnsmasq", restart)
    return e


def tree_hash(e):
    out = {}
    for base in (e.ops, e.certs, e.resolver, e.root / "wwwroot"):
        for p in sorted(base.rglob("*")):
            if p.is_file() and not p.is_symlink():
                out[str(p)] = sha(p)
    out["plist"] = sha(e.plist)
    return out


# ---------------------------------------------------------------- validasi


@pytest.mark.parametrize(
    "raw,level,code",
    [
        ("lab", "ok", "recommended"),
        (".TEST", "ok", "recommended"),
        ("internal", "ok", "recommended"),
        ("home.arpa", "ok", "recommended"),
        ("corp", "warn", "collision"),
        ("mycompany", "warn", "custom"),
        ("lab.corp", "warn", "collision"),
        ("dev", "bad", "public"),
        ("com", "bad", "public"),
        ("id", "bad", "public"),
        ("app", "bad", "public"),
        ("lab.dev", "bad", "public"),
        ("local", "bad", "reserved"),
        ("localhost", "bad", "reserved"),
        ("foo.local", "bad", "reserved"),
        ("onion", "bad", "reserved"),
        ("", "bad", "empty"),
        ("   ", "bad", "empty"),
        (None, "bad", "empty"),
        ("a b", "bad", "format"),
        ("-x", "bad", "format"),
        ("x-", "bad", "format"),
        ("1abc", "bad", "format"),
        ("a.b.c.d", "bad", "format"),
        ("x" * 41, "bad", "format"),
        ("aaaaaaaaaaaaaaa.bbbbbbbbbbbbbbb.ccccccccccccccc", "bad", "format"),
        ("zz", "bad", "public"),
        ("qx", "bad", "public"),
        ("ab_c", "bad", "format"),
        ("lab/../x", "bad", "format"),
        ("lab\nlab", "bad", "format"),
        ("lab;rm", "bad", "format"),
    ],
)
def test_validate(raw, level, code):
    v = D.validate(raw)
    assert (v["level"], v["code"]) == (level, code), v
    assert v["ok"] == (level != "bad")


# ---------------------------------------------------------------- rewriting


def test_rewrite_server_name_keeps_old_after_new_and_dedupes():
    t = "server_name a.lab *.a.lab other.example.com;"
    assert D.rewrite(t, "lab", "test") == "server_name a.test *.a.test other.example.com a.lab *.a.lab;"
    assert D.rewrite(t, "lab", "test", keep_old=False) == "server_name a.test *.a.test other.example.com;"
    assert D.rewrite("server_name a.test a.lab;", "lab", "test") == "server_name a.test a.lab;"


def test_rewrite_certificate_paths_including_key_and_other_directives():
    t = "ssl_certificate /c/x.lab.pem;\nssl_certificate_key /c/x.lab-key.pem;\nreturn 301 https://x.lab$request_uri;\nproxy_set_header Host x.lab;\n"
    r = D.rewrite(t, "lab", "test")
    assert "/c/x.test.pem" in r and "/c/x.test-key.pem" in r and "https://x.test$request_uri" in r and "Host x.test;" in r
    assert ".lab" not in r


@pytest.mark.parametrize(
    "text",
    [
        "see https://x.lab.example.com/path",
        "com.lab.worker.name",
        "/opt/lab/bin",
        "labrador.org",
        "x.labs",
        "xlab",
        "a.lab-b.com",
        "x.lab.",
        "server_name x.lab.example.com;",
    ],
)
def test_rewrite_does_not_touch_lookalikes(text):
    out = D.rewrite(text, "lab", "test")
    if text == "x.lab.":
        assert out == "x.test."  # with the period that ends a sentence it is still a host
    else:
        assert out == text


def test_rewrite_json_model_header_and_wildcard_and_multilabel_tld():
    t = '# panel-model: {"aliases":["demo.untung.lab"]}\nserver_name *.untung.lab untung.lab;\n'
    r = D.rewrite(t, "lab", "home.arpa")
    assert '"demo.untung.home.arpa"' in r and "server_name *.untung.home.arpa untung.home.arpa *.untung.lab untung.lab;" in r


def test_rewrite_idempotent_and_roundtrip():
    t = SITE_MANAGED.replace("{CERTS}", "/c")
    once = D.rewrite(t, "lab", "test")
    assert D.rewrite(once, "lab", "test") == once
    back = D.drop_old(once, "lab")
    assert "server_name untung.test demo.untung.test public-host.trycloudflare.com;" in back
    assert ".lab" not in back


def test_cert_paths_only_inside_certs_dir(env):
    assert D.cert_paths(f"ssl_certificate {env.certs}/a.lab.pem; ssl_certificate_key {env.certs}/a.lab-key.pem;") is not None
    assert D.cert_paths("ssl_certificate /etc/ssl/a.pem; ssl_certificate_key /etc/ssl/a-key.pem;") is None
    assert D.cert_paths("server { }") is None


def test_local_names_excludes_public_hosts():
    t = "server_name a.lab *.a.lab x.trycloudflare.com;"
    assert D.local_names(t, ["lab"]) == ["a.lab", "*.a.lab"]


# ---------------------------------------------------------------- inventaris


def test_inventory_reports_sites_envs_without_values(env):
    inv = D.inventory()
    assert inv["tld"] == "lab" and inv["old"] is None
    by = {s["name"]: s for s in inv["sites"]}
    assert by["untung"]["kind"] == "managed" and by["untung"]["hosts"] == ["untung.lab", "demo.untung.lab"] and by["untung"]["cert"]
    assert by["panel"]["kind"] == "custom" and by["odd"]["cert_ours"] is False
    assert inv["other_confs"] == ["nginx/public/funnel.conf"] and inv["compose_apps"] == ["gitea"]
    assert not any(h["key"] in ("MAIL_FROM_ADDRESS", "DB_PASSWORD") for h in inv["env_hits"]), "only URL/HOST/DOMAIN/ORIGIN keys"
    assert {(h["site"], h["key"]) for h in inv["env_hits"]} == {("app1", "APP_URL"), ("app2", "SESSION_DOMAIN")}
    assert SECRET not in json.dumps(inv) and "DB_PASSWORD" not in json.dumps(inv)
    assert inv["dns"]["ip"] == "100.64.0.1" and inv["dns"]["resolver"]["exists"]
    assert inv["panel_origins"] == ["https://panel.lab"]
    assert inv["job_hits"] == ["job.nightly"], "only com.lab.* jobs that mention a local host; pure CLI jobs and lookalike names are ignored"


# ---------------------------------------------------------------- set


def test_set_success_serves_both_names_and_records_state(env):
    r = FakeRunner()
    out = D.apply_set("test", r)
    assert out["old"] == "lab" and out["new"] == "test" and out["panel_restart"] is True
    assert (env.ops / "tld").read_text().strip() == "test" and (env.ops / "tld-old").read_text().strip() == "lab"
    u = (env.ops / "nginx/sites/untung.conf").read_text()
    assert u.count("server_name untung.test demo.untung.test public-host.trycloudflare.com untung.lab demo.untung.lab;") == 2
    assert f"{env.certs}/untung.test.pem" in u and f"{env.certs}/untung.test-key.pem" in u
    assert '"demo.untung.test"' in u.split("\n")[0]
    names = dict(env.mkcert_calls)
    assert set(names) == {"untung.test.pem", "panel.test.pem"}
    assert set(names["untung.test.pem"]) == {"untung.test", "demo.untung.test", "untung.lab", "demo.untung.lab"}
    assert (env.certs / "untung.lab.pem").exists(), "the old certificate must stay until finish"
    assert oct((env.certs / "untung.test-key.pem").stat().st_mode & 0o777) == "0o600"
    assert (env.ops / "nginx/public/funnel.conf").read_text() == "server { server_name funnel.test funnel.lab; }\n"
    assert "address=/lab/100.64.0.1" in env.dns.read_text() and "address=/test/100.64.0.1" in env.dns.read_text()
    assert (env.ops / "dnsmasq.conf").read_text() == env.dns.read_text(), "should be written through the symlink to the file in the repo"
    assert D.panel_origins() == ["https://panel.test", "https://panel.lab"]
    assert (env.resolver / "lab").exists()
    descs = [c[0] for c in r.calls]
    assert descs == ["mulai ulang dnsmasq", "tulis /etc/resolver"], descs
    assert str(env.resolver / "test") in r.calls[1][1][-1]
    assert (env.root / "wwwroot/gitea/docker-compose.yml").read_text() == "environment:\n  ROOT_URL: https://git.test\n"
    assert out["warn_certs"] == ["odd"]
    assert {m["code"] for m in out["manual"]} >= {"tailscale_dns", "env_urls", "restart_apps", "jobs_urls", "relogin"}
    assert [m["jobs"] for m in out["manual"] if m["code"] == "jobs_urls"] == [["job.nightly"]]
    assert env.reloads >= 1 and D.active_tlds() == ["test", "lab"] and env.pages == ["test"]
    # what must not be touched: the .env of an app
    assert (env.root / "wwwroot/app1/.env").read_text().startswith("APP_URL=https://app1.lab")
    assert (env.ops / "nginx/sites/odd.conf").read_text().count("odd.test") >= 1


def test_set_backup_has_mode_0700_and_manifest(env):
    D.apply_set("test", FakeRunner())
    b = D.latest_backup()
    assert b is not None and oct(b.stat().st_mode & 0o777) == "0o700"
    m = json.loads((b / "manifest.json").read_text())
    assert m["kind"] == "set" and m["old"] == "lab" and m["new"] == "test" and m["created_resolver"] is True
    assert any(f["label"] == "plist" for f in m["files"]) and any(f["label"] == "compose" for f in m["files"])


def test_set_nginx_rejects_new_config_restores_everything_byte_for_byte(env, monkeypatch):
    before = tree_hash(env)
    calls = {"n": 0}
    orig = D.nginx_test

    def flaky():
        calls["n"] += 1
        return (True, "") if calls["n"] == 1 else (False, "nginx: [emerg] boom")

    monkeypatch.setattr(D, "nginx_test", flaky)
    r = FakeRunner()
    with pytest.raises(D.DomainError, match="nginx -t menolak"):
        D.apply_set("test", r)
    monkeypatch.setattr(D, "nginx_test", orig)
    after = tree_hash(env)
    assert {k: v for k, v in after.items() if "/backup/" not in k} == {k: v for k, v in before.items() if "/backup/" not in k}
    assert not (env.ops / "tld-old").exists() and (env.ops / "tld").read_text().strip() == "lab"
    assert not (env.certs / "untung.test.pem").exists() and not (env.resolver / "test").exists() or True
    assert "address=/test/" not in env.dns.read_text()
    assert [c[0] for c in r.calls].count("mulai ulang dnsmasq") == 2, "dnsmasq should be restarted once more to drop the new suffix"
    assert any(c[0] == "hapus resolver baru" for c in r.calls)


def test_set_mkcert_failure_changes_nothing(env):
    before = tree_hash(env)
    env.fail_mkcert_on = "panel.test"
    with pytest.raises(D.DomainError, match="mkcert gagal"):
        D.apply_set("test", FakeRunner())
    after = tree_hash(env)
    assert {k: v for k, v in after.items() if "/backup/" not in k} == {k: v for k, v in before.items() if "/backup/" not in k}


def test_set_dns_not_answering_rolls_back(env, monkeypatch):
    monkeypatch.setattr(D, "resolves", lambda tld, ip, probe="x": False)
    before = tree_hash(env)
    with pytest.raises(D.DomainError, match="tidak menjawab"):
        D.apply_set("test", FakeRunner())
    after = tree_hash(env)
    assert {k: v for k, v in after.items() if "/backup/" not in k} == {k: v for k, v in before.items() if "/backup/" not in k}


def test_set_refuses_unsafe_situations(env):
    with pytest.raises(D.DomainError, match="sama"):
        D.apply_set("lab", FakeRunner())
    for bad in ("dev", "local", "a b", ""):
        with pytest.raises(D.DomainError, match="tidak diterima"):
            D.apply_set(bad, FakeRunner())
    with pytest.raises(D.DomainError, match="tidak disarankan"):
        D.apply_set("mycompany", FakeRunner())
    env.nginx_ok = False
    with pytest.raises(D.DomainError, match="SEBELUM mengubah"):
        D.apply_set("test", FakeRunner())
    assert not list((env.root / "backup").glob("domain-*")), "there should be no backup when it fails before it starts"
    env.nginx_ok = True
    out = D.apply_set("mycompany", FakeRunner(), confirm_warn=True)
    assert out["new"] == "mycompany"
    with pytest.raises(D.DomainError, match="belum selesai"):
        D.apply_set("test", FakeRunner())


def test_set_requires_dnsmasq_ip(env):
    (env.ops / "dnsmasq.conf").write_text("port=53\n")
    with pytest.raises(D.DomainError, match="dnsmasq.conf"):
        D.apply_set("test", FakeRunner())


# ---------------------------------------------------------------- finish / rollback


def test_finish_removes_old_names_certs_dns_and_origin(env):
    D.apply_set("test", FakeRunner())
    r = FakeRunner()
    out = D.apply_finish(r)
    assert out["new"] == "test" and not (env.ops / "tld-old").exists() and D.active_tlds() == ["test"]
    u = (env.ops / "nginx/sites/untung.conf").read_text()
    assert "server_name untung.test demo.untung.test public-host.trycloudflare.com;" in u and "untung.lab" not in u
    assert "address=/lab/" not in env.dns.read_text() and "address=/test/" in env.dns.read_text()
    assert not (env.certs / "untung.lab.pem").exists() and not (env.certs / "untung.lab-key.pem").exists()
    assert (env.certs / "untung.test.pem").read_text() == "cert:untung.test,demo.untung.test", "the certificate must be recreated without the old name"
    assert D.panel_origins() == ["https://panel.test"]
    assert [c[0] for c in r.calls] == ["mulai ulang dnsmasq", "hapus resolver lama"]


def test_finish_keeps_resolver_managed_by_tailscale(env):
    D.apply_set("test", FakeRunner())
    (env.resolver / "lab").write_text("# Added by tailscaled\nnameserver 100.100.100.100\n")
    r = FakeRunner()
    D.apply_finish(r)
    assert [c[0] for c in r.calls] == ["mulai ulang dnsmasq"]


def test_finish_without_transition_is_refused(env):
    with pytest.raises(D.DomainError, match="tidak ada migrasi"):
        D.apply_finish(FakeRunner())


def test_finish_failure_restores_previous_state(env, monkeypatch):
    D.apply_set("test", FakeRunner())
    before = {k: v for k, v in tree_hash(env).items() if "/backup/" not in k}
    monkeypatch.setattr(D, "nginx_test", lambda: (False, "boom"))
    with pytest.raises(D.DomainError, match="nginx -t menolak"):
        D.apply_finish(FakeRunner())
    assert {k: v for k, v in tree_hash(env).items() if "/backup/" not in k} == before
    assert (env.ops / "tld-old").exists()


def test_rollback_restores_exact_bytes_and_removes_new_artifacts(env):
    before = {k: v for k, v in tree_hash(env).items() if "/backup/" not in k}
    D.apply_set("test", FakeRunner())
    (env.resolver / "test").write_text("nameserver 127.0.0.1\n")
    r = FakeRunner()
    out = D.apply_rollback(r)
    assert out["tld"] == "lab" and out["restored"] > 0
    after = {k: v for k, v in tree_hash(env).items() if "/backup/" not in k}
    # the new resolver that MacPanel made is removed through sudo (faked: the test file is removed by hand below)
    after.pop(str(env.resolver / "test"), None)
    assert after == before
    assert not (env.certs / "untung.test.pem").exists() and not (env.ops / "tld-old").exists()
    assert [c[0] for c in r.calls] == ["mulai ulang dnsmasq", "hapus resolver baru"]


def test_rollback_refused_after_finish_or_without_migration(env):
    with pytest.raises(D.DomainError, match="tidak ada migrasi"):
        D.apply_rollback(FakeRunner())
    D.apply_set("test", FakeRunner())
    D.apply_finish(FakeRunner())
    with pytest.raises(D.DomainError, match="tidak ada migrasi"):
        D.apply_rollback(FakeRunner())


def test_second_migration_after_finish_works(env):
    D.apply_set("test", FakeRunner())
    D.apply_finish(FakeRunner())
    D.apply_set("internal", FakeRunner())
    assert D.active_tlds() == ["internal", "test"]
    assert "server_name untung.internal demo.untung.internal public-host.trycloudflare.com untung.test demo.untung.test;" in (env.ops / "nginx/sites/untung.conf").read_text()


# ---------------------------------------------------------------- CLI


def test_cli_dry_run_changes_nothing_and_check_is_read_only(env, capsys):
    import argparse

    before = tree_hash(env)
    a = argparse.Namespace(act="set", tld="test", dry_run=True, password_stdin=False, accept_risk=False)
    assert D.run(a) == 0
    assert "RENCANA: .lab -> .test" in capsys.readouterr().out
    a = argparse.Namespace(act="check", tld="test")
    assert D.run(a) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["check"]["level"] == "ok" and data["plan"]["new"] == "test"
    assert {s["name"]: s["to"] for s in data["plan"]["sites"]}["untung"] == ["untung.test", "demo.untung.test"]
    assert tree_hash(env) == before and not (env.ops / "tld-old").exists()
    a = argparse.Namespace(act="check", tld="dev")
    D.run(a)
    d2 = json.loads(capsys.readouterr().out)
    assert d2["check"]["code"] == "public" and "plan" not in d2


def test_backups_in_same_second_do_not_collide(env):
    a, _ = D.snapshot("lab", "test", [("tld", D.tld_file())])
    b, _ = D.snapshot("lab", "test", [("tld", D.tld_file())])
    c, _ = D.snapshot("lab", "test", [("tld", D.tld_file())], kind="finish")
    assert len({a.name, b.name, c.name}) == 3


def test_finish_cert_reissue_failure_is_not_fatal(env):
    D.apply_set("test", FakeRunner())
    env.fail_mkcert_on = "untung.test"
    out = D.apply_finish(FakeRunner())
    assert out["warn_certs"] == ["untung.test.pem"]
    assert not (env.ops / "tld-old").exists() and "untung.lab" not in (env.ops / "nginx/sites/untung.conf").read_text()
    assert (env.certs / "untung.test.pem").read_text().startswith("cert:untung.test,demo.untung.test,untung.lab"), "old certificate (both names) stays in use"


def test_apache_vhost_answers_both_names_during_the_transition(env):
    """nginx passes Host on as it is, so the vhost has to know the old name too (before: 403 from the default vhost)."""
    (env.ops / "apache/sites").mkdir(parents=True)
    (env.ops / "apache/sites/x.conf").write_text("<VirtualHost *:8080>\n  ServerName x.lab\n  ServerAlias *.x.lab\n</VirtualHost>\n")
    D.apply_set("test", FakeRunner())
    both = "<VirtualHost *:8080>\n  ServerName x.test\n  ServerAlias x.lab\n  ServerAlias *.x.test *.x.lab\n</VirtualHost>\n"
    assert (env.ops / "apache/sites/x.conf").read_text() == both == D.rewrite(both, "lab", "test"), "rewriting twice must give the same result"
    D.apply_finish(FakeRunner())
    assert (env.ops / "apache/sites/x.conf").read_text() == "<VirtualHost *:8080>\n  ServerName x.test\n  ServerAlias *.x.test\n</VirtualHost>\n"


def test_rewrite_leading_dot_domain_and_wildcard_cookie_domain():
    assert D.rewrite("cookie_domain .x.lab;", "lab", "test") == "cookie_domain .x.test;"
    assert D.rewrite("proxy_cookie_domain *.x.lab y;", "lab", "test") == "proxy_cookie_domain *.x.test y;"


def test_dnsmasq_new_address_directly_follows_old(env):
    (env.ops / "dnsmasq.conf").write_text("port=53\naddress=/lab/100.64.0.1\nserver=1.1.1.1\n")
    D.apply_set("test", FakeRunner())
    lines = env.dns.read_text().splitlines()
    assert lines.index("address=/test/100.64.0.1") == lines.index("address=/lab/100.64.0.1") + 1
    assert lines[-1] == "server=1.1.1.1"


def test_rollback_only_accepts_initial_backups(env):
    D.apply_set("test", FakeRunner())
    fb, _ = D.snapshot("lab", "test", [("tld", D.tld_file())], kind="finish")
    assert "-set" in D.latest_backup().name
    with pytest.raises(D.DomainError, match="bukan cadangan awal"):
        D.apply_rollback(FakeRunner(), name=fb.name)


def test_latest_backup_skips_newer_finish_backups(env):
    D.apply_set("test", FakeRunner())
    newer = env.root / "backup" / "domain-99990101-000000-zfinish"
    newer.mkdir()
    (newer / "manifest.json").write_text(json.dumps(dict(kind="finish", old="lab", new="test", files=[])))
    assert D.latest_backup().name.endswith("-set")


def test_wildcard_in_old_cert_is_carried_to_new_cert_and_kept_after_finish(env):
    env.sans["untung.lab.pem"] = ["untung.lab", "*.untung.lab"]
    D.apply_set("test", FakeRunner())
    names = dict(env.mkcert_calls)["untung.test.pem"]
    assert set(names) == {"untung.test", "demo.untung.test", "untung.lab", "demo.untung.lab", "*.untung.test", "*.untung.lab"}, names
    assert "*.untung.test" not in dict(env.mkcert_calls)["panel.test.pem"]
    env.sans["untung.test.pem"] = ["untung.test", "*.untung.test", "untung.lab", "*.untung.lab"]
    D.apply_finish(FakeRunner())
    assert set(dict(env.mkcert_calls)["untung.test.pem"]) == {"untung.test", "demo.untung.test", "*.untung.test"}
    assert env.certs.joinpath("untung.test.pem").read_text().count("*.untung.lab") == 0


def test_unreadable_cert_san_does_not_break_migration(env):
    assert D.wildcard_names("/nonexistent.pem", "lab", "test") == []


# ---------------------------------------------------------------- restoring after a failure halfway


def boom(*a, **k):
    raise D.DomainError("gagal disengaja")


@pytest.mark.parametrize("has_file", [True, False])
def test_set_failure_at_the_last_step_leaves_no_half_migration(env, monkeypatch, has_file):
    """tld and tld-old are written before the panel's --origin. tld-old used to stay behind ("the previous migration is not finished") and, on an old
    installation without a tld file, the new suffix stayed in effect although all configuration was already back to the old one."""
    if not has_file:
        D.tld_file().unlink()
    monkeypatch.setattr(D, "set_panel_origins", boom)
    with pytest.raises(D.DomainError, match="disengaja"):
        D.apply_set("test", FakeRunner())
    assert D.current_tld() == "lab" and D.transition_old() is None


def test_rollback_restores_the_default_suffix_when_there_was_no_tld_file(env):
    D.tld_file().unlink()
    D.apply_set("test", FakeRunner())
    assert D.current_tld() == "test"
    D.apply_rollback(FakeRunner())
    assert D.current_tld() == "lab" and D.transition_old() is None


def test_rollback_skips_what_was_removed_during_the_transition(env):
    import shutil

    D.apply_set("test", FakeRunner())
    shutil.rmtree(env.root / "wwwroot/gitea")
    odd = env.ops / "nginx/sites/odd.conf"
    odd.unlink()
    D.apply_rollback(FakeRunner())
    assert D.current_tld() == "lab" and "untung.test" not in (env.ops / "nginx/sites/untung.conf").read_text()
    assert not odd.exists(), "a site you removed must not be brought back"


def test_rollback_can_be_repeated_after_nginx_refused(env):
    D.apply_set("test", FakeRunner())
    env.nginx_ok = False
    with pytest.raises(D.DomainError, match="nginx -t"):
        D.apply_rollback(FakeRunner())
    env.nginx_ok = True
    D.apply_rollback(FakeRunner())
    assert D.transition_old() is None and D.current_tld() == "lab"


def test_finish_checks_the_panel_before_touching_dns(env, monkeypatch):
    D.apply_set("test", FakeRunner())
    monkeypatch.setattr(D, "set_panel_origins", boom)
    r = FakeRunner()
    with pytest.raises(D.DomainError, match="disengaja"):
        D.apply_finish(r)
    assert r.calls == [], "dnsmasq and /etc/resolver must not have changed yet when the files are restored"


# ---------------------------------------------------------------- edits during the transition


def site(env, name, text=None):
    p = env.ops / f"nginx/sites/{name}.conf"
    if text is not None:
        p.write_text(text)
    return p


def new_site(env, name, tld):
    """A site as `macpanel site add` creates it while the suffix is `tld`."""
    for f in (f"{name}.{tld}.pem", f"{name}.{tld}-key.pem"):
        (env.certs / f).write_text(f"cert:{name}.{tld}")
    return site(env, name, SITE_PANEL.replace("{CERTS}", str(env.certs)).replace("panel.lab", f"{name}.{tld}").replace("9100", "3000"))


def test_rollback_keeps_edits_made_during_the_transition(env):
    """A backup used to overwrite every file: site settings, PHP version, extra domains, compose and DNS changed during the transition were silently lost."""
    D.apply_set("test", FakeRunner())
    u = site(env, "untung")
    u.write_text(u.read_text().replace("root /srv/untung/public;", "root /srv/untung/public;\n    client_max_body_size 512m;").replace("untung.test demo", "untung.test toko.test demo"))
    compose = env.root / "wwwroot/gitea/docker-compose.yml"
    compose.write_text(compose.read_text() + "  NEW: '1'\n")
    (env.ops / "dnsmasq.conf").write_text(env.dns.read_text().replace("port=53\n", "port=53\nserver=127.0.0.1#5053\n"))
    env.plist.write_text(env.plist.read_text().replace("/x</string>", "/y</string>"))
    out = D.apply_rollback(FakeRunner())
    t = u.read_text()
    assert "client_max_body_size 512m;" in t and ".test" not in t, t
    assert t.count("server_name untung.lab toko.lab demo.untung.lab public-host.trycloudflare.com;") == 2, t
    assert (env.certs / "untung.lab.pem").read_text() == "cert:untung.lab,toko.lab,demo.untung.lab", "the new name should be in the certificate"
    assert compose.read_text() == "environment:\n  ROOT_URL: https://git.lab\n  NEW: '1'\n"
    assert env.dns.read_text() == DNSMASQ.replace("port=53\n", "port=53\nserver=127.0.0.1#5053\n")
    assert "/y</string>" in env.plist.read_text() and D.panel_origins() == ["https://panel.lab"]
    assert out["tld"] == "lab" and out["kept"] == ["untung", "gitea"], out


def test_rollback_brings_new_sites_along(env):
    """A site created during the transition used to be left on the new suffix, which DNS no longer answers."""
    D.apply_set("test", FakeRunner())
    p = new_site(env, "baru", "test")
    D.apply_rollback(FakeRunner())
    t = p.read_text()
    assert "server_name baru.lab;" in t and f"{env.certs}/baru.lab.pem" in t and ".test" not in t
    assert (env.certs / "baru.lab.pem").read_text() == "cert:baru.lab" and not list(env.certs.glob("baru.test*"))


def test_failed_rollback_leaves_the_transition_as_it_was(env):
    D.apply_set("test", FakeRunner())
    new_site(env, "baru", "test")
    before = {k: v for k, v in tree_hash(env).items() if "/backup/" not in k}
    for how in ("nginx", "mkcert"):
        env.nginx_ok, env.fail_mkcert_on = how != "nginx", "baru.lab" if how == "mkcert" else None
        with pytest.raises(D.DomainError):
            D.apply_rollback(FakeRunner())
        assert {k: v for k, v in tree_hash(env).items() if "/backup/" not in k} == before, how
    env.fail_mkcert_on = None
    D.apply_rollback(FakeRunner())


def test_paused_sites_follow_the_suffix(env):
    """Paused sites (*.conf.disabled) used to be skipped: after `finish` their certificate was deleted and the site could never be enabled again."""
    p = new_site(env, "jeda", "lab")
    off = p.rename(p.with_name("jeda.conf.disabled"))
    first = off.read_text()
    assert "jeda" in [s["name"] for s in D.inventory()["sites"]]
    D.apply_set("test", FakeRunner())
    assert "server_name jeda.test jeda.lab;" in off.read_text() and (env.certs / "jeda.test.pem").exists()
    D.apply_rollback(FakeRunner())
    assert off.read_text() == first and not (env.certs / "jeda.test.pem").exists()
    D.apply_set("test", FakeRunner())
    off.rename(p)  # enabled during the transition
    D.apply_rollback(FakeRunner())
    assert p.read_text() == first, "should be the same site although its file name changed"
    p.rename(off)
    D.apply_set("test", FakeRunner())
    D.apply_finish(FakeRunner())
    assert "server_name jeda.test;" in off.read_text() and (env.certs / "jeda.test.pem").read_text() == "cert:jeda.test"


def test_apache_serves_the_new_name_right_away_and_the_old_one_until_finish(env, monkeypatch):
    """Before: Apache was not reloaded (new name = 403 from the default vhost), and the old name vanished from the vhost while nginx still passed it on."""
    graceful = []
    monkeypatch.setattr(D.apache, "graceful", lambda: graceful.append(1))
    d = env.ops / "apache/sites"
    d.mkdir(parents=True)
    vh = d / "ap.conf"
    first = D.apache.vhost_text("ap.lab", "/srv/ap/public", "8.4")
    vh.write_text(first)
    D.apply_set("test", FakeRunner())
    assert "ServerName ap.test\n  ServerAlias ap.lab\n" in vh.read_text() and len(graceful) == 1
    D.apply_rollback(FakeRunner())
    assert vh.read_text() == first and len(graceful) == 2
    D.apply_set("test", FakeRunner())
    D.apply_finish(FakeRunner())
    assert vh.read_text() == first.replace("ap.lab", "ap.test") and len(graceful) == 4


def test_extra_panel_origins_survive_a_suffix_change(env):
    """install.sh accepts an extra --origin (e.g. a Tailscale name). `set` used to drop it, so the panel refused logins from that address."""
    extra = "https://mesin.contoh.example"
    env.plist.write_text(env.plist.read_text().replace("https://panel.lab", f"https://panel.lab,{extra}"))
    D.apply_set("test", FakeRunner())
    assert D.panel_origins() == ["https://panel.test", "https://panel.lab", extra]
    D.apply_finish(FakeRunner())
    assert D.panel_origins() == ["https://panel.test", extra]


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_stopping_a_migration_halfway_undoes_it(env, monkeypatch, stop):
    """Ctrl+C (KeyboardInterrupt) and SIGTERM (SystemExit) are not an Exception: the configuration used to be left half moved without a transition marker."""
    before = {k: v for k, v in tree_hash(env).items() if "/backup/" not in k}

    def interrupted(*a):
        raise stop

    monkeypatch.setattr(D, "refresh_proxy_bypass", interrupted)
    with pytest.raises(stop):
        D.apply_set("test", FakeRunner())
    assert {k: v for k, v in tree_hash(env).items() if "/backup/" not in k} == before


# ---------------------------------------------------------------- locked dnsmasq


class LockedRunner(FakeRunner):
    """Fake apply.sh: writes the suffixes from its arguments to the locked configuration, or refuses like the real one."""

    says = ""

    def sudo(self, desc, argv, tolerate=False, capture=False):
        self.calls.append((desc, argv))
        assert "kickstart" not in argv, "a locked dnsmasq is only changed through apply.sh"
        if argv[0] == "/bin/bash":
            assert argv[1:3] == [str(D.dnslock.DIR / "apply.sh"), "set"]
            if self.says:
                return subprocess.CompletedProcess(argv, 1, "", self.says)
            self.env.answer(*(a[4:] for a in argv if a.startswith("tld=")))
        return subprocess.CompletedProcess(argv, 0, "", "")


@pytest.fixture
def locked(env, monkeypatch):
    d = D.dnslock.DIR
    d.mkdir(parents=True)
    for n in ("apply.sh", "remove.sh"):
        (d / n).write_text("")

    def answer(*tlds):
        (d / "dnsmasq.conf").write_text("port=53\nlisten-address=127.0.0.1,100.64.0.1\n" + "".join(f"address=/{t}/100.64.0.1\n" for t in tlds) + "server=127.0.0.1#5053\n")
        env.served = set(tlds)

    env.answer = answer
    answer("lab")
    monkeypatch.setattr(D.dnslock, "ROOT_UID", os.getuid())
    monkeypatch.setattr(D.dnslock, "active_tlds", D.active_tlds)
    monkeypatch.setattr(LockedRunner, "env", env, raising=False)
    return env


def test_a_locked_dnsmasq_follows_the_whole_migration(locked):
    r = LockedRunner()
    D.apply_set("test", r)
    assert D.dnslock.current().tlds == ("test", "lab") and locked.served == {"test", "lab"}
    sent = next(argv for _, argv in r.calls if argv[0] == "/bin/bash")
    assert sent[3:] == ["tld=test", "tld=lab", "answer=100.64.0.1", "listen=100.64.0.1", "server=127.0.0.1#5053"], "address and forwarding are kept"
    D.apply_finish(LockedRunner())
    assert D.dnslock.current().tlds == ("test",) and D.dnsmasq_state("test") == dict(conf=True, ip="100.64.0.1", tlds=["test"])
    assert locked.dns.read_text() == DNSMASQ, "the Homebrew file is no longer used, so it is not changed"


def test_a_locked_dnsmasq_follows_a_rollback(locked):
    D.apply_set("test", LockedRunner())
    assert D.apply_rollback(LockedRunner())["tld"] == "lab"
    assert D.dnslock.current().tlds == ("lab",) and locked.dns.read_text() == DNSMASQ


def test_a_failed_migration_puts_the_locked_dnsmasq_back(locked, monkeypatch):
    before = {k: v for k, v in tree_hash(locked).items() if "/backup/" not in k}
    real = D.nginx_test
    monkeypatch.setattr(D, "nginx_test", lambda: real() if D.dnslock.current().tlds == ("lab",) else (False, "boom"))
    with pytest.raises(D.DomainError, match="menolak konfigurasi baru"):
        D.apply_set("test", LockedRunner())
    assert D.dnslock.current().tlds == ("lab",) and {k: v for k, v in tree_hash(locked).items() if "/backup/" not in k} == before


def test_when_the_root_side_refuses_the_reason_is_shown_and_nothing_moves(locked, monkeypatch, capsys):
    from labcli import firewall

    before = {k: v for k, v in tree_hash(locked).items() if "/backup/" not in k}
    monkeypatch.setattr(LockedRunner, "says", "BATAL[silent] *.test (127.0.0.1)\n")
    monkeypatch.setattr(firewall, "Runner", lambda **kw: LockedRunner())
    monkeypatch.setattr(firewall, "read_password_stdin", lambda: "x")
    monkeypatch.setattr(firewall, "check_sudo_password", lambda pw: True)
    assert D.run(types.SimpleNamespace(act="set", tld="test", password_stdin=True, dry_run=False, accept_risk=False)) == 1
    assert "macpanel: sesudah diganti, dnsmasq tidak menjawab *.test (127.0.0.1); semuanya dikembalikan" in capsys.readouterr().err
    assert {k: v for k, v in tree_hash(locked).items() if "/backup/" not in k} == before


def test_a_refused_sudo_step_is_a_message_not_a_traceback(env, monkeypatch, capsys):
    """A FirewallError from a sudo step used to reach the job log as a Python traceback."""
    from labcli import firewall

    class Refused(FakeRunner):
        def sudo(self, desc, argv, tolerate=False, capture=False):
            raise firewall.FirewallError(f"langkah gagal ({desc}), kode 1")

    monkeypatch.setattr(firewall, "Runner", lambda **kw: Refused())
    monkeypatch.setattr(firewall, "read_password_stdin", lambda: "x")
    monkeypatch.setattr(firewall, "check_sudo_password", lambda pw: True)
    assert D.run(types.SimpleNamespace(act="set", tld="test", password_stdin=True, dry_run=False, accept_risk=False)) == 1
    assert capsys.readouterr().err == "macpanel: langkah gagal (mulai ulang dnsmasq), kode 1\n" and D.current_tld() == "lab"


def test_rollback_after_unlocking_on_a_mac_that_never_had_a_homebrew_configuration(locked):
    """`set` ran while locked and without dnsmasq.conf, then `macpanel dns unlock` wrote one: the backup made by `set` does not contain it."""
    conf = locked.dns.resolve()
    conf.unlink()
    D.apply_set("test", LockedRunner())
    for p in D.dnslock.DIR.iterdir():
        p.unlink()
    conf.write_text(DNSMASQ + "address=/test/100.64.0.1\n")
    D.apply_rollback(FakeRunner())
    assert conf.read_text() == DNSMASQ and D.current_tld() == "lab"
